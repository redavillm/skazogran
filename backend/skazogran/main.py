from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import math
import os
import re
import secrets
import shutil
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiosqlite
import httpx
from pydantic import ValidationError
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .auth import (
    Principal,
    expiry,
    hash_password,
    new_token,
    short_code,
    token_hash,
    utc_now,
    verify_password,
)
from .config import Settings, get_settings
from .db import Database, dumps, loads, safe_lobby_dir
from .models import ActionCreate, CanonApproval, CharacterCreate, InventoryAction, JoinRequest, LobbyControl, LobbyCreate, MapPlaceCreate, PlayerDecision, SceneItemCreate
from .services.campaign import build_campaign, save_campaign
from .services.hub import ConnectionHub
from .services.providers import MockGMProvider, ProviderResponseError, ProviderTransportError, build_provider
from .services.memory import compact_context, filter_universe, load_universe, save_universe
from .services.worlds import WorldPack, canonical_world_json, read_world_file, world_file, world_hash


logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    db = Database(cfg)
    hub = ConnectionHub()
    provider = build_provider(cfg)
    universe_lock = asyncio.Lock()
    world_lock = asyncio.Lock()
    action_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
    creation_tickets: set[str] = set()
    item_catalog = {
        "Дорожный набор": {"price": 5, "weight": 2},
        "Факел": {"price": 1, "weight": 1},
        "Верёвка": {"price": 3, "weight": 2},
        "Лечебная трава": {"price": 4, "weight": 1},
        "Старый ключ": {"price": 0, "weight": 1},
        "Кружка": {"price": 1, "weight": 1},
    }

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await db.initialize()
        yield

    app = FastAPI(title="Сказогрань", version="0.1.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.db = db
    app.state.hub = hub
    app.state.provider = provider
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    buckets: dict[str, deque[float]] = defaultdict(deque)

    @app.middleware("http")
    async def security_and_rate_limit(request: Request, call_next):
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = buckets[ip]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= cfg.rate_limit_per_minute and request.url.path != "/api/health":
            return JSONResponse(status_code=429, content={"detail": "Слишком много запросов"})
        bucket.append(now)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self' ws: wss:; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self'"
        )
        return response

    async def principal_from_token(raw_token: str) -> Principal:
        row = await db.fetchone(
            "SELECT role, lobby_id, player_id FROM sessions "
            "WHERE token_hash=? AND expires_at > ?",
            (token_hash(raw_token), utc_now()),
        )
        if not row:
            raise HTTPException(status_code=401, detail="Недействительный или истёкший токен")
        return Principal(row["role"], row["lobby_id"], row["player_id"])

    async def current_principal(authorization: str | None = Header(default=None)) -> Principal:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Требуется токен")
        return await principal_from_token(authorization[7:])

    def require_lobby(principal: Principal, lobby: dict[str, Any]) -> None:
        if principal.lobby_id != lobby["id"]:
            raise HTTPException(status_code=403, detail="Нет доступа к этой комнате")

    def require_host(principal: Principal) -> None:
        if principal.role != "host":
            raise HTTPException(status_code=403, detail="Требуются права хоста")

    async def lobby_by_code(code: str) -> dict[str, Any]:
        lobby = await db.fetchone("SELECT * FROM lobbies WHERE code=?", (code.upper(),))
        if not lobby:
            raise HTTPException(status_code=404, detail="Комната не найдена")
        return lobby

    async def world_for_lobby(lobby: dict[str, Any]) -> dict[str, Any] | None:
        if lobby.get("world_id", "default") == "default":
            return None
        row = await db.fetchone("SELECT world_json FROM worlds WHERE world_id=?", (lobby["world_id"],))
        if not row:
            raise RuntimeError(f"Мир {lobby['world_id']} отсутствует в реестре")
        return loads(row["world_json"], {})

    async def register_world(world: WorldPack) -> None:
        serialized = canonical_world_json(world)
        digest = world_hash(world)
        async with world_lock:
            row = await db.fetchone("SELECT sha256 FROM worlds WHERE world_id=?", (world.world_id,))
            if row and row["sha256"] != digest:
                raise HTTPException(status_code=409, detail="Этот world_id уже занят другим содержимым; задайте новую версию с новым ID")
            try:
                path = world_file(cfg.data_dir, world.world_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from None
            if path.exists():
                try:
                    existing = read_world_file(path)
                except (ValueError, ValidationError) as exc:
                    raise HTTPException(status_code=422, detail=f"Файл мира в папке повреждён: {exc}") from None
                if world_hash(existing) != digest:
                    raise HTTPException(status_code=409, detail="Файл с этим world_id в папке отличается от сохранённой версии")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                try:
                    temp.write_text(json.dumps(world.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
                    os.replace(temp, path)
                finally:
                    temp.unlink(missing_ok=True)
            if not row:
                await db.execute("INSERT INTO worlds(world_id,sha256,world_json,created_at) VALUES(?,?,?,?)", (world.world_id, digest, serialized, utc_now()))

    async def append_event(
        lobby_id: str,
        kind: str,
        payload: dict[str, Any],
        visibility: str = "public",
        recipient: str | None = None,
        idempotency_key: str | None = None,
    ) -> int:
        event_id = await db.execute(
            "INSERT INTO events(lobby_id,kind,visibility,recipient_player_id,payload_json,idempotency_key,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (lobby_id, kind, visibility, recipient, dumps(payload), idempotency_key, utc_now()),
        )
        await hub.publish(lobby_id, event_id)
        return event_id

    async def narrate_with_fallback(lobby_id: str, context: dict[str, Any]):
        try:
            return await provider.narrate(context)
        except ProviderResponseError as exc:
            logger.error(
                "GM response format failed: lobby=%s detail=%s finish_reason=%s empty_content=%s",
                lobby_id, exc, exc.finish_reason, exc.empty_content,
            )
            warning = "Ответ модели пришёл в неверном формате; использован резервный Ведущий. Это не остановка сцены."
        except ProviderTransportError as exc:
            logger.error("GM connection failed: lobby=%s detail=%s", lobby_id, exc)
            warning = "Не удалось связаться с моделью; использован резервный Ведущий."
        except Exception:
            logger.exception("Unexpected GM provider failure: lobby=%s", lobby_id)
            warning = "Ведущий временно недоступен; использован резервный ответ."
        await append_event(lobby_id, "provider_warning", {"text": warning}, "host")
        return await MockGMProvider().narrate(context)

    async def public_state(lobby: dict[str, Any], principal: Principal) -> dict[str, Any]:
        world_row = await db.fetchone("SELECT world_json FROM worlds WHERE world_id=?", (lobby.get("world_id", "default"),)) if lobby.get("world_id", "default") != "default" else None
        players = await db.fetchall(
            "SELECT id,name,status,character_json,joined_at FROM players WHERE lobby_id=? ORDER BY joined_at",
            (lobby["id"],),
        )
        visible_players = []
        for player in players:
            character = loads(player.pop("character_json"), None)
            if character:
                if principal.role == "host" or principal.player_id == player["id"]:
                    player["character"] = character
                else:
                    player["character"] = {
                        "name": character["name"],
                        "ancestry": character["ancestry"],
                        "character_class": character["character_class"],
                        "concept": character.get("concept", ""),
                        "level": character["level"],
                    }
            else:
                player["character"] = None
            visible_players.append(player)
        result = {
            "id": lobby["id"],
            "code": lobby["code"],
            "name": lobby["name"],
            "description": lobby["description"],
            "max_players": lobby["max_players"],
            "difficulty": lobby["difficulty"],
            "tone": lobby["tone"],
            "lore_public": lobby["lore_public"],
            "world_id": lobby.get("world_id", "default"),
            "world_title": loads(world_row["world_json"], {}).get("title") if world_row else "Встроенный мир",
            "status": lobby["status"],
            "invite_open": bool(lobby["invite_open"]),
            "current_turn_player_id": lobby["current_turn_player_id"],
            "turn_mode": loads(lobby["content_json"], {}).get("turn_mode", "exploration"),
            "submitted_player_ids": list(loads(lobby["content_json"], {}).get("round_actions", {})),
            "players": visible_players,
            "content": loads(lobby["content_json"], {}),
            "provider": cfg.llm_provider if principal.role == "host" else None,
            "scene_items": loads(lobby["content_json"], {}).get("scene_items", []),
            "merchant_present": loads(lobby["content_json"], {}).get("merchant_present", False),
            "shop_items": [name for name, info in item_catalog.items() if info["price"] > 0],
            "surroundings": loads(lobby["content_json"], {}).get("surroundings", []),
            "item_catalog": item_catalog,
        }
        if principal.role == "host":
            result["lore_secret"] = lobby["lore_secret"]
            result["campaign"] = loads(lobby["campaign_json"], None)
            result["invite_url"] = f"{cfg.public_url.rstrip('/')}/join/{lobby['code']}" if cfg.public_url else ""
        return result

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "app": "Сказогрань", "version": "0.1.0"}

    @app.get("/api/model")
    async def model_status():
        if cfg.llm_provider == "mock":
            return {"provider": "mock", "model": "Демонстрационный ведущий", "available": True}
        available = False
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                response = await client.get(f"{cfg.llm_base_url.rstrip('/')}/models")
                available = response.is_success
        except httpx.HTTPError:
            pass
        return {"provider": cfg.llm_provider, "model": cfg.llm_model, "available": available}

    @app.get("/api/worlds")
    async def list_worlds():
        worlds = []
        folder = cfg.data_dir / "worlds"
        if folder.is_symlink():
            return {"worlds": worlds}
        for path in sorted(folder.glob("*.json"))[:100]:
            try:
                world = read_world_file(path)
            except (ValueError, ValidationError, OSError):
                logger.warning("Skipping invalid world file: %s", path.name)
                continue
            worlds.append({"world_id": world.world_id, "title": world.title, "public_intro": world.public_intro[:300]})
        return {"worlds": worlds}

    @app.get("/api/worlds/guide")
    async def world_guide():
        path = Path(__file__).resolve().parents[2] / "docs" / "WORLD_PACK_RU.md"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Инструкция не найдена в установленном пакете")
        return FileResponse(path, media_type="text/markdown; charset=utf-8")

    @app.post("/api/lobbies", status_code=201)
    async def create_lobby(payload: LobbyCreate, request: Request, x_creation_key: str | None = Header(default=None)):
        ticket_hash = token_hash(x_creation_key or "")
        has_ticket = ticket_hash in creation_tickets
        if cfg.creation_key and not (secrets.compare_digest(x_creation_key or "", cfg.creation_key) or has_ticket):
            raise HTTPException(status_code=403, detail="Неверный ключ создания кампании")
        world = payload.world_pack
        if payload.world_id:
            try:
                world = read_world_file(world_file(cfg.data_dir, payload.world_id))
            except (ValueError, ValidationError, OSError) as exc:
                detail = str(exc)
                if isinstance(exc, ValidationError):
                    detail = "; ".join(f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}" for issue in exc.errors(include_input=False)[:4])
                raise HTTPException(status_code=422, detail=f"Файл мира: {detail}") from None
        if world:
            await register_world(world)
        creation_tickets.discard(ticket_hash)
        lobby_id = str(uuid.uuid4())
        host_player_id = str(uuid.uuid4())
        host_token = new_token()
        created = utc_now()
        code = short_code()
        for _ in range(5):
            if not await db.fetchone("SELECT id FROM lobbies WHERE code=?", (code,)):
                break
            code = short_code()
        content = {"pvp_allowed": payload.pvp_allowed, "fade_to_black": payload.fade_to_black, "scene_items": ["Факел", "Верёвка", "Кружка"], "surroundings": ["Стол", "Стулья", "Мох", "Кружки"], "merchant_present": True, "turn_mode": "exploration", "round_actions": {},
                   "map_places": [{"name": "Старая дорога", "description": "Путь к заставе", "x": 18, "y": 70}, {"name": "Закрытая застава", "description": "Начало приключения", "x": 39, "y": 52}, {"name": "Долина Межи", "description": "Пограничная земля", "x": 60, "y": 38}, {"name": "Вейра", "description": "Торговый город", "x": 83, "y": 61}, {"name": "Солёное озеро", "description": "След старого договора", "x": 75, "y": 20}]}
        if world:
            content["surroundings"] = []
            content["map_places"] = [
                {"name": place.name, "description": place.description, "x": place.x if place.x is not None else 15 + (index % 5) * 17, "y": place.y if place.y is not None else 20 + (index // 5) * 18}
                for index, place in enumerate(world.locations)
            ]
        lore_public = f"{world.public_intro}\n\n{payload.lore_public}".strip() if world and payload.lore_public else world.public_intro if world else payload.lore_public
        conn = await db.transaction()
        try:
            await conn.execute(
                "INSERT INTO lobbies(id,code,name,description,max_players,difficulty,tone,lore_public,lore_secret,world_id,"
                "content_json,host_token_hash,password_hash,stop_word,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    lobby_id, code, payload.name, payload.description, payload.max_players,
                    payload.difficulty, payload.tone, lore_public, payload.lore_secret, world.world_id if world else "default",
                    dumps(content), token_hash(host_token), hash_password(payload.password),
                    payload.stop_word.casefold(), created, created,
                ),
            )
            await conn.execute(
                "INSERT INTO sessions(token_hash,lobby_id,player_id,role,expires_at) VALUES(?,?,?,?,?)",
                (token_hash(host_token), lobby_id, host_player_id, "host", expiry(cfg.token_ttl_days)),
            )
            await conn.execute(
                "INSERT INTO players(id,lobby_id,name,status,token_hash,joined_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (host_player_id, lobby_id, payload.host_name, "approved", token_hash(host_token), created, created),
            )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise
        finally:
            await conn.close()
        folder = safe_lobby_dir(cfg, lobby_id)
        (folder / "lobby.json").write_text(
            json.dumps({"id": lobby_id, "code": code, "name": payload.name}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        base = cfg.public_url.rstrip("/") or str(request.base_url).rstrip("/")
        return {
            "host_token": host_token,
            "player_id": host_player_id,
            "code": code,
            "invite_url": f"{base}/join/{code}",
            "lobby": await public_state(await lobby_by_code(code), Principal("host", lobby_id)),
        }

    @app.post("/api/creation-ticket")
    async def create_creation_ticket(request: Request):
        proxied = any(header in request.headers for header in ("cf-connecting-ip", "x-forwarded-for", "forwarded", "x-real-ip"))
        if request.client is None or request.client.host not in ("127.0.0.1", "::1") or request.url.hostname not in ("127.0.0.1", "localhost") or proxied:
            raise HTTPException(status_code=403, detail="Ключ можно получить только с компьютера сервера")
        ticket = new_token()
        creation_tickets.add(token_hash(ticket))
        return {"key": ticket}

    @app.delete("/api/lobbies/{code}")
    async def delete_lobby(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        async with action_locks[lobby["id"]]:
            folder = safe_lobby_dir(cfg, lobby["id"])
            shutil.rmtree(folder)
            await db.execute("DELETE FROM lobbies WHERE id=?", (lobby["id"],))
        return {"deleted": True}

    @app.get("/api/join/{code}")
    async def join_info(code: str):
        lobby = await lobby_by_code(code)
        count = await db.fetchone(
            "SELECT COUNT(*) AS n FROM players WHERE lobby_id=? AND status NOT IN ('kicked','denied')",
            (lobby["id"],),
        )
        return {
            "code": lobby["code"], "name": lobby["name"], "description": lobby["description"],
            "difficulty": lobby["difficulty"], "tone": lobby["tone"],
            "players": count["n"], "max_players": lobby["max_players"],
            "invite_open": bool(lobby["invite_open"]), "password_required": bool(lobby["password_hash"]),
        }

    @app.post("/api/join/{code}", status_code=201)
    async def join_lobby(code: str, payload: JoinRequest):
        lobby = await lobby_by_code(code)
        if not lobby["invite_open"] or lobby["status"] not in ("waiting", "ready"):
            raise HTTPException(status_code=409, detail="Вход в комнату закрыт")
        if not verify_password(payload.password, lobby["password_hash"]):
            raise HTTPException(status_code=403, detail="Неверный пароль")
        count = await db.fetchone(
            "SELECT COUNT(*) AS n FROM players WHERE lobby_id=? AND status NOT IN ('kicked','denied')",
            (lobby["id"],),
        )
        if count["n"] >= lobby["max_players"]:
            raise HTTPException(status_code=409, detail="В комнате нет свободных мест")
        player_id = str(uuid.uuid4())
        player_token = new_token()
        now = utc_now()
        conn = await db.transaction()
        try:
            await conn.execute(
                "INSERT INTO players(id,lobby_id,name,status,token_hash,joined_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (player_id, lobby["id"], payload.name, "pending", token_hash(player_token), now, now),
            )
            await conn.execute(
                "INSERT INTO sessions(token_hash,lobby_id,player_id,role,expires_at) VALUES(?,?,?,?,?)",
                (token_hash(player_token), lobby["id"], player_id, "player", expiry(cfg.token_ttl_days)),
            )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise
        finally:
            await conn.close()
        await append_event(lobby["id"], "player_joined", {"player_id": player_id, "name": payload.name}, "host")
        return {"player_token": player_token, "player_id": player_id, "status": "pending"}

    @app.get("/api/lobbies/{code}")
    async def get_lobby(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        if principal.player_id:
            player = await db.fetchone("SELECT status FROM players WHERE id=?", (principal.player_id,))
            if not player or player["status"] in ("kicked", "denied"):
                raise HTTPException(status_code=403, detail="Доступ игрока отозван")
        return await public_state(lobby, principal)

    @app.post("/api/lobbies/{code}/players/{player_id}/decision")
    async def decide_player(
        code: str, player_id: str, payload: PlayerDecision,
        principal: Principal = Depends(current_principal),
    ):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        player = await db.fetchone("SELECT * FROM players WHERE id=? AND lobby_id=?", (player_id, lobby["id"]))
        if not player:
            raise HTTPException(status_code=404, detail="Игрок не найден")
        status = "approved" if payload.approved else "denied"
        await db.execute("UPDATE players SET status=?,updated_at=? WHERE id=?", (status, utc_now(), player_id))
        event_id = await append_event(
            lobby["id"], "player_decision", {"player_id": player_id, "status": status},
            "public" if payload.approved else "private", player_id if not payload.approved else None,
        )
        return {"status": status, "event_id": event_id}

    @app.post("/api/lobbies/{code}/character")
    async def create_character(
        code: str, payload: CharacterCreate,
        principal: Principal = Depends(current_principal),
    ):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        if principal.role not in ("player", "host") or not principal.player_id:
            raise HTTPException(status_code=403, detail="Персонажа создаёт участник")
        player = await db.fetchone("SELECT * FROM players WHERE id=?", (principal.player_id,))
        if not player or player["status"] not in ("approved", "ready"):
            raise HTTPException(status_code=409, detail="Сначала дождитесь одобрения хоста")
        class_data = {
            "fighter": (10, 16), "rogue": (8, 14), "cleric": (8, 16), "wizard": (6, 12)
        }[payload.character_class]
        con_mod = math.floor((payload.abilities["con"] - 10) / 2)
        character = payload.model_dump()
        character.update({
            "level": 1, "max_hp": max(1, class_data[0] + con_mod),
            "hp": max(1, class_data[0] + con_mod), "armor_class": class_data[1],
            "proficiency_bonus": 2, "conditions": [], "inventory": ["Дорожный набор"], "gold": 10,
        })
        await db.execute(
            "UPDATE players SET character_json=?,status='ready',updated_at=? WHERE id=?",
            (dumps(character), utc_now(), principal.player_id),
        )
        event_id = await append_event(
            lobby["id"], "character_ready",
            {"player_id": principal.player_id, "name": character["name"], "character_class": character["character_class"]},
        )
        return {"character": character, "event_id": event_id}

    @app.post("/api/lobbies/{code}/start")
    async def start_game(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        if lobby["status"] not in ("waiting", "ready"):
            raise HTTPException(status_code=409, detail="Кампания уже запущена")
        ready = await db.fetchall(
            "SELECT id,name,character_json FROM players WHERE lobby_id=? AND status='ready' ORDER BY joined_at",
            (lobby["id"],),
        )
        if not ready:
            raise HTTPException(status_code=409, detail="Нужен хотя бы один готовый персонаж")
        characters = [loads(player["character_json"]) for player in ready]
        world = await world_for_lobby(lobby)
        campaign = build_campaign(lobby, characters, world)
        save_campaign(safe_lobby_dir(cfg, lobby["id"]), campaign)
        now = utc_now()
        await db.execute(
            "UPDATE lobbies SET status='active',invite_open=0,current_turn_player_id=?,campaign_json=?,updated_at=? WHERE id=?",
            (None, dumps(campaign), now, lobby["id"]),
        )
        await append_event(lobby["id"], "game_started", {"campaign_title": campaign["title"]})
        if world:
            places_intro = "; ".join(f"{place['name']} — {place['description']}" for place in campaign["regions"][:4])
            factions_intro = "; ".join(f"{faction['name']} — {faction['goal']}" for faction in campaign["factions"][:3])
            intro = f"Мир: {campaign['public_intro']} Места: {places_intro}. "
            if factions_intro:
                intro += f"Силы: {factions_intro}. "
            intro += f"Сейчас: {campaign['opening_scene']} Цель: {campaign['logline']}"
            discoveries = [("place", place["name"], place["description"]) for place in campaign["regions"]]
            discoveries += [("person", npc["name"], npc["public_description"]) for npc in campaign["npcs"]]
        else:
            intro = (
                f"Мир: {campaign['public_intro']} "
                "Места: Долина Межи — пограничная земля; Вейра — торговый город; Солёное озеро — след старого договора. "
                "Силы: Смотрители Межи охраняют старый договор, Артель Рассвета ищет новый источник тепла. "
                f"Сейчас: {campaign['opening_scene']} Цель: {campaign['logline']}"
            )
            discoveries = [
                ("place", "Старая дорога", "Путь к заставе на границе долины."),
                ("place", "Закрытая застава", "Ворота, где начинается история."),
                ("place", "Долина Межи", "Пограничная земля за заставой."),
                ("place", "Вейра", "Торговый город, где Артель ищет редкие находки."),
                ("place", "Солёное озеро", "Высохшее озеро с памятью о старом договоре."),
                ("person", campaign["npcs"][0]["name"], campaign["npcs"][0]["public_description"]),
            ]
        await append_event(lobby["id"], "world_intro", {"text": intro})
        for kind, name, description in discoveries:
            await db.execute(
                "INSERT OR IGNORE INTO discoveries(lobby_id,kind,name,description,created_at) VALUES(?,?,?,?,?)",
                (lobby["id"], kind, name, description, utc_now()),
            )
        await append_event(lobby["id"], "gm_thinking", {"text": "Ведущий открывает сцену"})
        opening_context = {"opening": True, "campaign": campaign["public_intro"], "opening_scene": campaign["opening_scene"], "story_goal": campaign["logline"], "gm_truth": campaign["gm_truth"], "universe": compact_context(load_universe(cfg.data_dir), campaign["opening_scene"], [], world_id=lobby.get("world_id", "default"), world=world), "actor_name": "Ведущий", "action": "Начать сцену", "content": {"fade_to_black": loads(lobby["content_json"], {}).get("fade_to_black", True)}}
        opening = await narrate_with_fallback(lobby["id"], opening_context)
        if opening.combat or opening.surroundings is not None:
            content = loads(lobby["content_json"], {})
            if opening.combat:
                content["turn_mode"] = "combat"
            if opening.surroundings is not None:
                content["surroundings"] = opening.surroundings
            await db.execute("UPDATE lobbies SET current_turn_player_id=?,content_json=?,updated_at=? WHERE id=?", (ready[0]["id"] if opening.combat else None, dumps(content), utc_now(), lobby["id"]))
        event_id = await append_event(
            lobby["id"], "narration", {"text": opening.narration, "suggestions": opening.suggestions}
        )
        return {"status": "active", "event_id": event_id}

    @app.post("/api/lobbies/{code}/control")
    async def control_game(
        code: str, payload: LobbyControl, principal: Principal = Depends(current_principal)
    ):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        if payload.action == "pause":
            await db.execute("UPDATE lobbies SET status='paused',updated_at=? WHERE id=?", (utc_now(), lobby["id"]))
        elif payload.action == "resume":
            await db.execute("UPDATE lobbies SET status='active',updated_at=? WHERE id=?", (utc_now(), lobby["id"]))
        elif payload.action == "finish":
            if lobby["status"] not in ("active", "paused"):
                raise HTTPException(status_code=409, detail="Кампания не активна")
            await db.execute("UPDATE lobbies SET status='finished',updated_at=? WHERE id=?", (utc_now(), lobby["id"]))
            await append_event(lobby["id"], "game_finished", {"text": "Кампания завершена. Герои могут продолжить путь в новой истории той же вселенной."})
        elif payload.action == "close_invites":
            await db.execute("UPDATE lobbies SET invite_open=0,updated_at=? WHERE id=?", (utc_now(), lobby["id"]))
        elif payload.action == "open_invites":
            await db.execute("UPDATE lobbies SET invite_open=1,updated_at=? WHERE id=?", (utc_now(), lobby["id"]))
        event_id = await append_event(lobby["id"], "lobby_control", {"action": payload.action})
        return {"ok": True, "event_id": event_id}

    def roll_for_action(text: str, character: dict[str, Any], difficulty: str) -> dict[str, Any] | None:
        lowered = text.casefold()
        mapping = {
            "attack": ("str", ["атак", "удар", "рублю", "стреля"]),
            "investigation": ("int", ["ищу", "осматр", "изуч", "исслед"]),
            "persuasion": ("cha", ["убеж", "уговар", "лгу", "запуг"]),
            "stealth": ("dex", ["крад", "скрыт", "тихо", "незамет"]),
            "perception": ("wis", ["слуш", "наблюд", "замеч", "присматр"]),
        }
        selected = next(((name, ability) for name, (ability, words) in mapping.items() if any(w in lowered for w in words)), None)
        if not selected:
            return None
        check, ability = selected
        die = secrets.randbelow(20) + 1
        modifier = math.floor((character["abilities"][ability] - 10) / 2)
        dc = {"normal": 12, "hard": 15, "nightmare": 17}[difficulty]
        return {
            "check": check, "ability": ability, "die": die, "modifier": modifier,
            "total": die + modifier, "dc": dc, "success": die + modifier >= dc,
        }

    def inventory_intent(text: str) -> tuple[str, str] | None:
        lowered = text.casefold()
        verbs = (
            ("steal", r"\b(крад|укра|вору|воров)"),
            ("sell", r"\b(прода|продам|сбыва)"),
            ("buy", r"\b(покуп|куплю|купить|купи)"),
            ("drop", r"\b(выбрас|выкин|броса|оставля)"),
            ("take", r"\b(беру|возьм|взять|подбир|подним)"),
        )
        operation = next((name for name, pattern in verbs if re.search(pattern, lowered)), None)
        if not operation:
            return None
        for item in item_catalog:
            if all(word[:4].casefold() in lowered for word in item.split()):
                return operation, item
        raise HTTPException(status_code=409, detail="Назовите предмет из списка рядом, рюкзака или товаров")

    async def apply_inventory_intent(lobby: dict[str, Any], player_id: str, character: dict[str, Any], operation: str, item: str) -> dict[str, Any]:
        conn = await db.transaction()
        try:
            cursor = await conn.execute("SELECT content_json FROM lobbies WHERE id=?", (lobby["id"],))
            scene = loads((await cursor.fetchone())["content_json"], {})
            inventory = list(character.get("inventory", []))
            available = list(scene.get("scene_items", []))
            gold = int(character.get("gold", 10))
            price = item_catalog[item]["price"]
            weight = sum(item_catalog.get(name, {"weight": 1})["weight"] for name in inventory)
            if operation in ("take", "buy", "steal") and weight + item_catalog[item]["weight"] > 8:
                raise HTTPException(status_code=409, detail="В рюкзаке не хватает места")
            if operation == "take":
                if item not in available:
                    raise HTTPException(status_code=409, detail="Этого предмета нет рядом")
                available.remove(item)
                inventory.append(item)
            elif operation == "drop":
                if item not in inventory:
                    raise HTTPException(status_code=409, detail="Этого предмета нет в рюкзаке")
                inventory.remove(item)
                available.append(item)
            else:
                if not scene.get("merchant_present") or price <= 0:
                    raise HTTPException(status_code=409, detail="Здесь нельзя торговать этим предметом")
                if operation == "buy":
                    if gold < price:
                        raise HTTPException(status_code=409, detail="Не хватает монет")
                    gold -= price
                    inventory.append(item)
                elif operation == "sell":
                    if item not in inventory:
                        raise HTTPException(status_code=409, detail="Этого предмета нет в рюкзаке")
                    inventory.remove(item)
                    gold += max(1, price // 2)
                else:
                    die = secrets.randbelow(20) + 1
                    modifier = math.floor((character["abilities"]["dex"] - 10) / 2)
                    success = die + modifier >= 15
                    if success:
                        inventory.append(item)
            character["inventory"] = inventory
            character["gold"] = gold
            scene["scene_items"] = available
            await conn.execute("UPDATE players SET character_json=?,updated_at=? WHERE id=?", (dumps(character), utc_now(), player_id))
            await conn.execute("UPDATE lobbies SET content_json=?,updated_at=? WHERE id=?", (dumps(scene), utc_now(), lobby["id"]))
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise
        finally:
            await conn.close()
        result = {"player_id": player_id, "character_name": character["name"], "operation": operation, "item": item, "gold": gold}
        if operation == "steal":
            result.update({"die": die, "modifier": modifier, "dc": 15, "success": success})
        await append_event(lobby["id"], "inventory", result)
        return result

    @app.post("/api/lobbies/{code}/actions")
    async def submit_action(
        code: str, payload: ActionCreate, principal: Principal = Depends(current_principal)
    ):
        lobby = await lobby_by_code(code)
        async with action_locks[lobby["id"]]:
            return await submit_action_locked(lobby, payload, principal)

    async def submit_action_locked(lobby: dict[str, Any], payload: ActionCreate, principal: Principal):
        require_lobby(principal, lobby)
        if principal.role not in ("player", "host") or not principal.player_id:
            raise HTTPException(status_code=403, detail="Действие отправляет участник")
        duplicate = await db.fetchone(
            "SELECT id FROM events WHERE lobby_id=? AND idempotency_key=?",
            (lobby["id"], payload.idempotency_key),
        )
        if duplicate:
            return {"accepted": True, "duplicate": True, "event_id": duplicate["id"]}
        player = await db.fetchone("SELECT * FROM players WHERE id=?", (principal.player_id,))
        if not player or player["status"] != "ready":
            raise HTTPException(status_code=409, detail="Персонаж не готов")
        if payload.text.casefold().strip(" !.,") == lobby["stop_word"]:
            await db.execute("UPDATE lobbies SET status='paused',updated_at=? WHERE id=?", (utc_now(), lobby["id"]))
            event_id = await append_event(
                lobby["id"], "safety_pause",
                {"text": "Игра поставлена на паузу стоп-словом. Хост свяжется с группой."},
                idempotency_key=payload.idempotency_key,
            )
            return {"accepted": True, "paused": True, "event_id": event_id}
        if lobby["status"] != "active":
            raise HTTPException(status_code=409, detail="Игра сейчас не активна")
        scene = loads(lobby["content_json"], {})
        combat = scene.get("turn_mode") == "combat"
        pending = dict(scene.get("round_actions", {}))
        if combat and lobby["current_turn_player_id"] != principal.player_id:
            raise HTTPException(status_code=409, detail="Сейчас ход другого игрока")
        if not combat and principal.player_id in pending:
            raise HTTPException(status_code=409, detail="Ваше действие уже записано; ждём остальных")
        if re.search(r"\b(получаю|создаю|начисляю|добавляю)\b", payload.text.casefold()) and any(word in payload.text.casefold() for word in ("монет", "золот", "деньг")):
            raise HTTPException(status_code=409, detail="Монеты можно получить только через игровые события или торговлю")
        character = loads(player["character_json"])
        intent = inventory_intent(payload.text)
        roll = None if intent else roll_for_action(payload.text, character, lobby["difficulty"])
        inventory_result = None
        if intent:
            inventory_result = await apply_inventory_intent(lobby, player["id"], character, *intent)
            lobby = await lobby_by_code(lobby["code"])
            if intent[0] == "steal":
                roll = {"check": "stealth", "ability": "dex", "die": inventory_result["die"], "modifier": inventory_result["modifier"], "total": inventory_result["die"] + inventory_result["modifier"], "dc": inventory_result["dc"], "success": inventory_result["success"]}
        try:
            action_event = await append_event(
                lobby["id"], "player_action",
                {"player_id": player["id"], "player_name": player["name"], "character_name": character["name"], "text": payload.text},
                idempotency_key=payload.idempotency_key,
            )
        except aiosqlite.IntegrityError:
            duplicate = await db.fetchone(
                "SELECT id FROM events WHERE lobby_id=? AND idempotency_key=?", (lobby["id"], payload.idempotency_key)
            )
            return {"accepted": True, "duplicate": True, "event_id": duplicate["id"]}
        if roll:
            await append_event(lobby["id"], "roll", {"player_id": player["id"], **roll})
        if not combat:
            pending[player["id"]] = {"name": character["name"], "text": payload.text, "roll": roll, "inventory": inventory_result}
            ready_ids = [row["id"] for row in await db.fetchall("SELECT id FROM players WHERE lobby_id=? AND status='ready' ORDER BY joined_at", (lobby["id"],))]
            if not all(player_id in pending for player_id in ready_ids):
                scene = loads(lobby["content_json"], {})
                scene["round_actions"] = pending
                await db.execute("UPDATE lobbies SET content_json=?,updated_at=? WHERE id=?", (dumps(scene), utc_now(), lobby["id"]))
                await append_event(lobby["id"], "round_waiting", {"submitted": len(pending), "total": len(ready_ids)})
                return {"accepted": True, "waiting": True, "action_event_id": action_event}
            actions = [pending[player_id] for player_id in ready_ids]
        else:
            actions = [{"name": character["name"], "text": payload.text, "roll": roll, "inventory": inventory_result}]
        model_actions = [{**entry, "text": entry["text"][:1000]} for entry in actions]
        recent_rows = await db.fetchall(
            "SELECT kind,payload_json FROM events WHERE lobby_id=? AND kind IN ('player_action','narration') ORDER BY id DESC LIMIT 6",
            (lobby["id"],),
        )
        recent = [
            {"kind": row["kind"], "text": (
                (str(loads(row["payload_json"], {}).get("character_name", "")) + ": ")
                if row["kind"] == "player_action" else ""
            ) + str(loads(row["payload_json"], {}).get("text", ""))[:450]}
            for row in reversed(recent_rows)
        ]
        party_rows = await db.fetchall(
            "SELECT character_json FROM players WHERE lobby_id=? AND status='ready' ORDER BY joined_at",
            (lobby["id"],),
        )
        party = [
            {"name": hero["name"], "class": hero["character_class"], "goal": hero.get("goal", "")[:120]}
            for row in party_rows if (hero := loads(row["character_json"], None))
        ]
        world = await world_for_lobby(lobby)
        context = {
            "actor_name": character["name"] if combat else "Отряд", "action": payload.text[:1000] if combat else "\n".join(f"{a['name']}: {a['text'][:200]}" for a in actions), "roll": roll if combat else None,
            "actions": model_actions,
            "turn_mode": "combat" if combat else "exploration",
            "tone": lobby["tone"], "difficulty": lobby["difficulty"], "lore": lobby["lore_public"][:500],
            "universe": compact_context(load_universe(cfg.data_dir), payload.text + " " + lobby["lore_public"][:500], recent, world_id=lobby.get("world_id", "default"), world=world),
            "campaign_truth": loads(lobby["campaign_json"], {}).get("gm_truth", ""),
            "story_goal": loads(lobby["campaign_json"], {}).get("logline", ""),
            "arc": loads(lobby["campaign_json"], {}).get("arc", []),
            "party": party,
            "content": {"fade_to_black": loads(lobby["content_json"], {}).get("fade_to_black", True)},
            "scene": {"surroundings": loads(lobby["content_json"], {}).get("surroundings", []), "scene_items": loads(lobby["content_json"], {}).get("scene_items", [])},
        }
        await append_event(lobby["id"], "gm_thinking", {"text": "Ведущий обдумывает последствия"})
        gm = await narrate_with_fallback(lobby["id"], context)
        narration_event = await append_event(
            lobby["id"], "narration", {"text": gm.narration, "suggestions": gm.suggestions, "npc_lines": gm.npc_lines}
        )
        for discovery in gm.discoveries[:4]:
            kind = discovery.get("kind", "")
            name = discovery.get("name", "").strip()[:80]
            description = discovery.get("description", "").strip()[:300]
            if kind not in ("place", "person", "clue") or not name or not description:
                continue
            await db.execute(
                "INSERT OR IGNORE INTO discoveries(lobby_id,kind,name,description,created_at) VALUES(?,?,?,?,?)",
                (lobby["id"], kind, name, description, utc_now()),
            )
        ready = await db.fetchall(
            "SELECT id FROM players WHERE lobby_id=? AND status='ready' ORDER BY joined_at", (lobby["id"],)
        )
        ids = [row["id"] for row in ready]
        next_combat = gm.combat if gm.combat is not None else combat
        next_player = ids[(ids.index(player["id"]) + 1) % len(ids)] if next_combat and ids else None
        scene = loads(lobby["content_json"], {})
        scene["turn_mode"] = "combat" if next_combat else "exploration"
        scene["round_actions"] = {}
        if gm.surroundings is not None:
            scene["surroundings"] = gm.surroundings
        await db.execute(
            "UPDATE lobbies SET current_turn_player_id=?,content_json=?,updated_at=? WHERE id=?",
            (next_player, dumps(scene), utc_now(), lobby["id"]),
        )
        await append_event(lobby["id"], "turn_changed", {"player_id": next_player, "mode": scene["turn_mode"]})
        return {"accepted": True, "event_id": narration_event, "action_event_id": action_event}

    @app.post("/api/lobbies/{code}/round/skip")
    async def skip_absent_players(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        if lobby["status"] != "active":
            raise HTTPException(status_code=409, detail="Игра сейчас не активна")
        async with action_locks[lobby["id"]]:
            lobby = await lobby_by_code(code)
            scene = loads(lobby["content_json"], {})
            ready = await db.fetchall("SELECT id FROM players WHERE lobby_id=? AND status='ready' ORDER BY joined_at", (lobby["id"],))
            if scene.get("turn_mode") == "combat":
                missing = [lobby["current_turn_player_id"]] if lobby["current_turn_player_id"] else []
            else:
                pending = scene.get("round_actions", {})
                if not pending:
                    raise HTTPException(status_code=409, detail="Ещё никто не отправил действие")
                missing = [row["id"] for row in ready if row["id"] not in pending]
            result = None
            for player_id in missing:
                result = await submit_action_locked(
                    await lobby_by_code(code),
                    ActionCreate(text="Пропускаю ход по решению хоста", idempotency_key=str(uuid.uuid4())),
                    Principal("player", lobby["id"], player_id),
                )
            return result or {"accepted": True, "skipped": 0}

    @app.get("/api/lobbies/{code}/journal")
    async def journal(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        discoveries = await db.fetchall(
            "SELECT kind,name,description,created_at FROM discoveries WHERE lobby_id=? ORDER BY id",
            (lobby["id"],),
        )
        clues = [item for item in discoveries if item["kind"] == "clue"]
        approved = await db.fetchall("SELECT summary FROM scene_drafts WHERE lobby_id=? AND status='approved' ORDER BY approved_at DESC LIMIT 20", (lobby["id"],))
        return {"discoveries": discoveries, "clues": clues, "summaries": [row["summary"] for row in approved]}

    @app.get("/api/lobbies/{code}/map")
    async def get_map(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        return {"places": loads(lobby["content_json"], {}).get("map_places", [])}

    @app.post("/api/lobbies/{code}/map")
    async def add_map_place(code: str, payload: MapPlaceCreate, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        content = loads(lobby["content_json"], {})
        places = list(content.get("map_places", []))
        if len(places) >= 30 or any(place["name"].casefold() == payload.name.casefold() for place in places):
            raise HTTPException(status_code=409, detail="Место уже есть на карте или карта заполнена")
        place = payload.model_dump()
        places.append(place)
        content["map_places"] = places
        await db.execute("UPDATE lobbies SET content_json=?,updated_at=? WHERE id=?", (dumps(content), utc_now(), lobby["id"]))
        await db.execute(
            "INSERT OR IGNORE INTO discoveries(lobby_id,kind,name,description,created_at) VALUES(?,?,?,?,?)",
            (lobby["id"], "place", place["name"], place["description"], utc_now()),
        )
        await append_event(lobby["id"], "map_place", place)
        return place

    @app.post("/api/lobbies/{code}/inventory")
    async def inventory_action(code: str, payload: InventoryAction, principal: Principal = Depends(current_principal)):
        """Compatibility route; inventory changes now follow the normal text action flow."""
        lobby = await lobby_by_code(code)
        verbs = {"take": "Беру", "drop": "Выбрасываю", "buy": "Покупаю", "sell": "Продаю", "steal": "Краду"}
        action = ActionCreate(text=f"{verbs[payload.operation]} {payload.item}", idempotency_key=str(uuid.uuid4()))
        async with action_locks[lobby["id"]]:
            return await submit_action_locked(lobby, action, principal)

    @app.post("/api/lobbies/{code}/scene-items")
    async def place_scene_item(code: str, payload: SceneItemCreate, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        if payload.item not in item_catalog:
            raise HTTPException(status_code=404, detail="Такого предмета нет в правилах")
        content = loads(lobby["content_json"], {})
        items = list(content.get("scene_items", []))
        if len(items) >= 20:
            raise HTTPException(status_code=409, detail="Рядом уже слишком много предметов")
        items.append(payload.item)
        content["scene_items"] = items
        await db.execute("UPDATE lobbies SET content_json=?,updated_at=? WHERE id=?", (dumps(content), utc_now(), lobby["id"]))
        await append_event(lobby["id"], "scene_item", {"item": payload.item})
        return {"ok": True}

    @app.post("/api/lobbies/{code}/scene-image")
    async def generate_scene_image(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        if cfg.image_provider != "openai_compatible" or not cfg.image_base_url or not cfg.image_model:
            raise HTTPException(status_code=409, detail="Провайдер иллюстраций не настроен")
        last = await db.fetchone(
            "SELECT payload_json FROM events WHERE lobby_id=? AND kind='narration' ORDER BY id DESC LIMIT 1", (lobby["id"],)
        )
        if not last:
            raise HTTPException(status_code=409, detail="Сначала начните сцену")
        scene_text = str(loads(last["payload_json"], {}).get("text", ""))[:700]
        headers = {"Content-Type": "application/json"}
        if cfg.image_api_key:
            headers["Authorization"] = f"Bearer {cfg.image_api_key}"
        body = {"model": cfg.image_model, "prompt": f"Original dark cozy fantasy illustration, torchlit stone and aged parchment palette, atmospheric scene, no text or lettering. Scene: {scene_text}", "size": "1024x1024", "response_format": "b64_json", "n": 1}
        try:
            async with httpx.AsyncClient(timeout=cfg.image_timeout) as client:
                response = await client.post(f"{cfg.image_base_url.rstrip('/')}/images/generations", headers=headers, json=body)
                response.raise_for_status()
            encoded = response.json()["data"][0]["b64_json"]
            raw = base64.b64decode(encoded, validate=True)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, binascii.Error):
            raise HTTPException(status_code=502, detail="Не удалось получить иллюстрацию от провайдера")
        if len(raw) > 6_000_000:
            raise HTTPException(status_code=502, detail="Иллюстрация слишком большая")
        extension = ".png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else ".jpg" if raw.startswith(b"\xff\xd8\xff") else ""
        if not extension:
            raise HTTPException(status_code=502, detail="Провайдер вернул неизвестный формат изображения")
        image_id = str(uuid.uuid4())
        folder = safe_lobby_dir(cfg, lobby["id"]) / "images"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{image_id}{extension}").write_bytes(raw)
        await append_event(lobby["id"], "scene_image", {"image_id": image_id, "caption": scene_text[:160]})
        return {"image_id": image_id}

    @app.get("/api/lobbies/{code}/scene-image/{image_id}")
    async def read_scene_image(code: str, image_id: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        try:
            uuid.UUID(image_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Иллюстрация не найдена")
        folder = safe_lobby_dir(cfg, lobby["id"]) / "images"
        for extension in (".png", ".jpg"):
            path = folder / f"{image_id}{extension}"
            if path.is_file():
                return FileResponse(path)
        raise HTTPException(status_code=404, detail="Иллюстрация не найдена")

    @app.get("/api/lobbies/{code}/events")
    async def list_events(
        code: str, after: int = 0, principal: Principal = Depends(current_principal)
    ):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        rows = await db.fetchall(
            "SELECT id,kind,visibility,recipient_player_id,payload_json,created_at FROM events "
            "WHERE lobby_id=? AND id>? ORDER BY id LIMIT 300",
            (lobby["id"], max(0, after)),
        )
        events = []
        for row in rows:
            allowed = (
                row["visibility"] == "public"
                or principal.role == "host"
                or (row["visibility"] == "private" and row["recipient_player_id"] == principal.player_id)
            )
            if allowed:
                events.append({
                    "id": row["id"], "kind": row["kind"],
                    "payload": loads(row["payload_json"], {}), "created_at": row["created_at"],
                })
        return {"events": events, "last_id": rows[-1]["id"] if rows else after}

    @app.get("/api/lobbies/{code}/memory")
    async def get_memory(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        drafts = await db.fetchall(
            "SELECT id,summary,facts_json,status,created_at FROM scene_drafts WHERE lobby_id=? ORDER BY created_at DESC LIMIT 20",
            (lobby["id"],),
        )
        for draft in drafts:
            draft["facts"] = loads(draft.pop("facts_json"), [])
        return {"universe": filter_universe(load_universe(cfg.data_dir), lobby.get("world_id", "default")), "drafts": drafts}

    @app.post("/api/lobbies/{code}/memory/scenes")
    async def draft_scene(code: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        if lobby["status"] not in ("active", "paused"):
            raise HTTPException(status_code=409, detail="Кампания ещё не началась")
        previous = await db.fetchone(
            "SELECT MAX(to_event_id) AS last_id FROM scene_drafts WHERE lobby_id=?", (lobby["id"],)
        )
        after = previous["last_id"] or 0
        rows = await db.fetchall(
            "SELECT id,kind,payload_json FROM events WHERE lobby_id=? AND id>? AND kind IN ('player_action','narration') ORDER BY id",
            (lobby["id"], after),
        )
        if not any(row["kind"] == "player_action" for row in rows):
            raise HTTPException(status_code=409, detail="В этой сцене пока нет новых действий")
        events = [
            {"kind": row["kind"], "text": (
                (str(loads(row["payload_json"], {}).get("character_name", "")) + ": ")
                if row["kind"] == "player_action" else ""
            ) + str(loads(row["payload_json"], {}).get("text", ""))[:700]}
            for row in rows[-24:]
        ]
        try:
            result = await provider.summarize_scene(events)
        except Exception:
            result = await MockGMProvider().summarize_scene(events)
        draft_id = str(uuid.uuid4())
        summary = str(result["summary"])[:1800]
        facts = [str(f)[:400] for f in result.get("facts", [])[:12]]
        await db.execute(
            "INSERT INTO scene_drafts(id,lobby_id,summary,facts_json,from_event_id,to_event_id,created_at) VALUES(?,?,?,?,?,?,?)",
            (draft_id, lobby["id"], summary, dumps(facts), after + 1, rows[-1]["id"], utc_now()),
        )
        return {"id": draft_id, "summary": summary, "facts": facts, "status": "pending"}

    @app.post("/api/lobbies/{code}/memory/drafts/{draft_id}/approve")
    async def approve_scene(code: str, draft_id: str, payload: CanonApproval, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        draft = await db.fetchone(
            "SELECT * FROM scene_drafts WHERE id=? AND lobby_id=?", (draft_id, lobby["id"])
        )
        if not draft:
            raise HTTPException(status_code=404, detail="Черновик не найден")
        if draft["status"] != "pending":
            raise HTTPException(status_code=409, detail="Черновик уже обработан")
        async with universe_lock:
            universe = load_universe(cfg.data_dir)
            if not any(entry.get("id") == draft_id for entry in universe["entries"]):
                universe["entries"].append({
                    "id": draft_id, "campaign": lobby["name"], "summary": payload.summary.strip(),
                    "facts": payload.facts, "approved_at": utc_now(), "world_id": lobby.get("world_id", "default"),
                })
                save_universe(cfg.data_dir, universe)
            await db.execute(
                "UPDATE scene_drafts SET status='approved',summary=?,facts_json=?,approved_at=? WHERE id=?",
                (payload.summary.strip(), dumps(payload.facts), utc_now(), draft_id),
            )
        await append_event(lobby["id"], "canon_approved", {"summary": payload.summary.strip()}, "host")
        return {"ok": True}

    @app.post("/api/lobbies/{code}/memory/drafts/{draft_id}/reject")
    async def reject_scene(code: str, draft_id: str, principal: Principal = Depends(current_principal)):
        lobby = await lobby_by_code(code)
        require_lobby(principal, lobby)
        require_host(principal)
        draft = await db.fetchone("SELECT status FROM scene_drafts WHERE id=? AND lobby_id=?", (draft_id, lobby["id"]))
        if not draft:
            raise HTTPException(status_code=404, detail="Черновик не найден")
        if draft["status"] != "pending":
            raise HTTPException(status_code=409, detail="Черновик уже обработан")
        await db.execute("UPDATE scene_drafts SET status='rejected' WHERE id=?", (draft_id,))
        return {"ok": True}

    @app.websocket("/ws/{code}")
    async def websocket_endpoint(websocket: WebSocket, code: str, token: str):
        origin = websocket.headers.get("origin")
        host = websocket.headers.get("host", "").lower()
        parsed = urlsplit(origin) if origin else None
        same_host = bool(parsed and parsed.netloc.lower() == host and parsed.scheme in ("http", "https"))
        if origin and origin not in cfg.origins and origin.rstrip("/") != cfg.public_url.rstrip("/") and not same_host:
            await websocket.close(code=1008)
            return
        try:
            principal = await principal_from_token(token)
            lobby = await lobby_by_code(code)
            require_lobby(principal, lobby)
        except HTTPException:
            await websocket.close(code=1008)
            return
        await hub.connect(lobby["id"], websocket)
        try:
            while True:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=30)
                if len(message) > 200:
                    await websocket.close(code=1009)
                    return
                await websocket.send_json({"type": "pong"})
        except (WebSocketDisconnect, asyncio.TimeoutError):
            hub.disconnect(lobby["id"], websocket)

    frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend.exists():
        assets = frontend / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            candidate = (frontend / path).resolve()
            if frontend.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend / "index.html")

    return app


app = create_app()
