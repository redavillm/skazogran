from __future__ import annotations

import asyncio
import json
import math
import secrets
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiosqlite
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
from .models import ActionCreate, CanonApproval, CharacterCreate, JoinRequest, LobbyControl, LobbyCreate, PlayerDecision
from .services.campaign import build_campaign, save_campaign
from .services.hub import ConnectionHub
from .services.providers import MockGMProvider, build_provider
from .services.memory import compact_context, load_universe, save_universe


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    db = Database(cfg)
    hub = ConnectionHub()
    provider = build_provider(cfg)
    universe_lock = asyncio.Lock()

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
        allow_methods=["GET", "POST"],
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

    async def public_state(lobby: dict[str, Any], principal: Principal) -> dict[str, Any]:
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
            "status": lobby["status"],
            "invite_open": bool(lobby["invite_open"]),
            "current_turn_player_id": lobby["current_turn_player_id"],
            "players": visible_players,
            "content": loads(lobby["content_json"], {}),
            "provider": cfg.llm_provider if principal.role == "host" else None,
        }
        if principal.role == "host":
            result["lore_secret"] = lobby["lore_secret"]
            result["campaign"] = loads(lobby["campaign_json"], None)
            result["invite_url"] = f"{cfg.public_url.rstrip('/')}/join/{lobby['code']}" if cfg.public_url else ""
        return result

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "app": "Сказогрань", "version": "0.1.0"}

    @app.post("/api/lobbies", status_code=201)
    async def create_lobby(payload: LobbyCreate, request: Request, x_creation_key: str | None = Header(default=None)):
        if cfg.creation_key and not secrets.compare_digest(x_creation_key or "", cfg.creation_key):
            raise HTTPException(status_code=403, detail="Неверный ключ создания кампании")
        lobby_id = str(uuid.uuid4())
        host_player_id = str(uuid.uuid4())
        host_token = new_token()
        created = utc_now()
        code = short_code()
        for _ in range(5):
            if not await db.fetchone("SELECT id FROM lobbies WHERE code=?", (code,)):
                break
            code = short_code()
        content = {"pvp_allowed": payload.pvp_allowed, "fade_to_black": payload.fade_to_black}
        conn = await db.transaction()
        try:
            await conn.execute(
                "INSERT INTO lobbies(id,code,name,description,max_players,difficulty,tone,lore_public,lore_secret,"
                "content_json,host_token_hash,password_hash,stop_word,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    lobby_id, code, payload.name, payload.description, payload.max_players,
                    payload.difficulty, payload.tone, payload.lore_public, payload.lore_secret,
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
            "proficiency_bonus": 2, "conditions": [], "inventory": ["Дорожный набор"],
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
        campaign = build_campaign(lobby, characters)
        save_campaign(safe_lobby_dir(cfg, lobby["id"]), campaign)
        now = utc_now()
        await db.execute(
            "UPDATE lobbies SET status='active',invite_open=0,current_turn_player_id=?,campaign_json=?,updated_at=? WHERE id=?",
            (ready[0]["id"], dumps(campaign), now, lobby["id"]),
        )
        await append_event(lobby["id"], "game_started", {"campaign_title": campaign["title"]})
        opening = await provider.narrate({"opening": True, "campaign": campaign["public_intro"], "gm_truth": campaign["gm_truth"], "universe": compact_context(load_universe(cfg.data_dir), campaign["public_intro"], []), "actor_name": "Ведущий", "action": "Начать сцену"})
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

    @app.post("/api/lobbies/{code}/actions")
    async def submit_action(
        code: str, payload: ActionCreate, principal: Principal = Depends(current_principal)
    ):
        lobby = await lobby_by_code(code)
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
        if lobby["current_turn_player_id"] != principal.player_id:
            raise HTTPException(status_code=409, detail="Сейчас ход другого игрока")
        character = loads(player["character_json"])
        roll = roll_for_action(payload.text, character, lobby["difficulty"])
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
        context = {
            "actor_name": character["name"], "action": payload.text, "roll": roll,
            "tone": lobby["tone"], "difficulty": lobby["difficulty"], "lore": lobby["lore_public"],
            "universe": compact_context(load_universe(cfg.data_dir), payload.text + " " + lobby["lore_public"], recent),
            "campaign_truth": loads(lobby["campaign_json"], {}).get("gm_truth", ""),
            "party": party,
        }
        try:
            gm = await provider.narrate(context)
        except Exception:
            gm = await MockGMProvider().narrate(context)
            await append_event(lobby["id"], "provider_warning", {"text": "Провайдер недоступен; использован локальный fallback."}, "host")
        narration_event = await append_event(
            lobby["id"], "narration", {"text": gm.narration, "suggestions": gm.suggestions, "npc_lines": gm.npc_lines}
        )
        ready = await db.fetchall(
            "SELECT id FROM players WHERE lobby_id=? AND status='ready' ORDER BY joined_at", (lobby["id"],)
        )
        ids = [row["id"] for row in ready]
        next_player = ids[(ids.index(player["id"]) + 1) % len(ids)] if ids else None
        await db.execute(
            "UPDATE lobbies SET current_turn_player_id=?,updated_at=? WHERE id=?",
            (next_player, utc_now(), lobby["id"]),
        )
        await append_event(lobby["id"], "turn_changed", {"player_id": next_player})
        return {"accepted": True, "event_id": narration_event, "action_event_id": action_event}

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
        return {"universe": load_universe(cfg.data_dir), "drafts": drafts}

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
                    "facts": payload.facts, "approved_at": utc_now(),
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
