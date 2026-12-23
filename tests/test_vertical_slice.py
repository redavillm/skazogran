from __future__ import annotations

import base64
import uuid

import httpx
import pytest

from backend.skazogran.config import Settings
from backend.skazogran.main import create_app
from backend.skazogran.services.providers import GMResponse


@pytest.fixture
async def client(tmp_path):
    settings = Settings(data_dir=tmp_path, llm_provider="mock", rate_limit_per_minute=1000)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as session:
            yield session


async def create_room(client: httpx.AsyncClient):
    response = await client.post(
        "/api/lobbies",
        json={
            "name": "Тестовая Межа",
            "max_players": 3,
            "difficulty": "hard",
            "tone": "Суровое фэнтези",
            "lore_public": "На старой дороге звучит колокол.",
            "lore_secret": "Колокол является обещанием.",
            "password": "moon",
            "stop_word": "стоп",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_health_and_public_join_info(client):
    assert (await client.get("/api/health")).json()["status"] == "ok"
    room = await create_room(client)
    info = await client.get(f"/api/join/{room['code']}")
    assert info.status_code == 200
    assert info.json()["password_required"] is True
    assert "lore_secret" not in info.text


@pytest.mark.asyncio
async def test_full_lobby_character_and_game_flow(client):
    room = await create_room(client)
    code = room["code"]
    host_headers = {"Authorization": f"Bearer {room['host_token']}"}

    wrong = await client.post(f"/api/join/{code}", json={"name": "Игрок", "password": "bad"})
    assert wrong.status_code == 403
    joined = await client.post(f"/api/join/{code}", json={"name": "Игрок", "password": "moon"})
    assert joined.status_code == 201
    player = joined.json()
    player_headers = {"Authorization": f"Bearer {player['player_token']}"}

    host_state = (await client.get(f"/api/lobbies/{code}", headers=host_headers)).json()
    assert host_state["lore_secret"] == "Колокол является обещанием."
    player_state = (await client.get(f"/api/lobbies/{code}", headers=player_headers)).json()
    assert "lore_secret" not in player_state
    assert "campaign" not in player_state
    assert (await client.get(f"/api/lobbies/{code}/memory", headers=player_headers)).status_code == 403

    decision = await client.post(
        f"/api/lobbies/{code}/players/{player['player_id']}/decision",
        json={"approved": True}, headers=host_headers,
    )
    assert decision.status_code == 200

    character = await client.post(
        f"/api/lobbies/{code}/character",
        headers=player_headers,
        json={
            "name": "Лиора", "ancestry": "elf", "character_class": "rogue",
            "background": "criminal", "concept": "Картограф запретных троп",
            "goal": "Найти исчезнувшего наставника", "fear": "Закрытые двери", "secret": "",
            "abilities": {"str": 8, "dex": 15, "con": 14, "int": 13, "wis": 12, "cha": 10},
        },
    )
    assert character.status_code == 200, character.text
    assert character.json()["character"]["hp"] == 10

    started = await client.post(f"/api/lobbies/{code}/start", headers=host_headers)
    assert started.status_code == 200, started.text
    state = (await client.get(f"/api/lobbies/{code}", headers=host_headers)).json()
    assert state["status"] == "active"
    assert state["campaign"]["factions"]

    action_id = str(uuid.uuid4())
    action = await client.post(
        f"/api/lobbies/{code}/actions", headers=player_headers,
        json={"text": "Я тихо осматриваю следы у ворот", "idempotency_key": action_id},
    )
    assert action.status_code == 200, action.text
    duplicate = await client.post(
        f"/api/lobbies/{code}/actions", headers=player_headers,
        json={"text": "Этот текст не должен примениться", "idempotency_key": action_id},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True

    events = (await client.get(f"/api/lobbies/{code}/events", headers=player_headers)).json()["events"]
    kinds = [event["kind"] for event in events]
    assert "player_action" in kinds
    assert "roll" in kinds
    assert "narration" in kinds
    assert "player_joined" not in kinds  # host-only waiting-room audit event


@pytest.mark.asyncio
async def test_stop_word_pauses_without_calling_game_logic(client):
    room = await create_room(client)
    code = room["code"]
    host_headers = {"Authorization": f"Bearer {room['host_token']}"}
    joined = (await client.post(f"/api/join/{code}", json={"name": "Мира", "password": "moon"})).json()
    player_headers = {"Authorization": f"Bearer {joined['player_token']}"}
    await client.post(f"/api/lobbies/{code}/players/{joined['player_id']}/decision", json={"approved": True}, headers=host_headers)
    await client.post(
        f"/api/lobbies/{code}/character", headers=player_headers,
        json={"name": "Мира", "ancestry": "human", "character_class": "cleric", "background": "acolyte", "goal": "Вернуть реликвию", "abilities": {"str": 12, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 13}},
    )
    await client.post(f"/api/lobbies/{code}/start", headers=host_headers)
    paused = await client.post(
        f"/api/lobbies/{code}/actions", headers=player_headers,
        json={"text": "СТОП!", "idempotency_key": str(uuid.uuid4())},
    )
    assert paused.status_code == 200
    assert paused.json()["paused"] is True
    state = (await client.get(f"/api/lobbies/{code}", headers=player_headers)).json()
    assert state["status"] == "paused"


@pytest.mark.asyncio
async def test_host_is_first_player_and_approved_memory_is_shared(client):
    room = await create_room(client)
    code = room["code"]
    headers = {"Authorization": f"Bearer {room['host_token']}"}
    state = (await client.get(f"/api/lobbies/{code}", headers=headers)).json()
    assert state["players"][0]["id"] == room["player_id"]
    assert state["players"][0]["status"] == "approved"
    created = await client.post(f"/api/lobbies/{code}/character", headers=headers, json={
        "name": "Торин", "ancestry": "dwarf", "character_class": "fighter",
        "background": "soldier", "goal": "Сберечь долину",
        "abilities": {"str": 15, "dex": 10, "con": 14, "int": 8, "wis": 12, "cha": 13},
    })
    assert created.status_code == 200, created.text
    started = await client.post(f"/api/lobbies/{code}/start", headers=headers)
    assert started.status_code == 200, started.text
    state = (await client.get(f"/api/lobbies/{code}", headers=headers)).json()
    assert state["turn_mode"] == "exploration"
    assert state["current_turn_player_id"] is None
    action = await client.post(f"/api/lobbies/{code}/actions", headers=headers, json={
        "text": "Я вхожу в заставу", "idempotency_key": str(uuid.uuid4()),
    })
    assert action.status_code == 200, action.text
    draft = await client.post(f"/api/lobbies/{code}/memory/scenes", headers=headers)
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["id"]
    room2 = await create_room(client)
    headers2 = {"Authorization": f"Bearer {room2['host_token']}"}
    before = (await client.get(f"/api/lobbies/{room2['code']}/memory", headers=headers2)).json()
    assert before["universe"]["entries"] == []
    approved = await client.post(f"/api/lobbies/{code}/memory/drafts/{draft_id}/approve", headers=headers, json={
        "summary": "Торин обнаружил путь через заставу.", "facts": ["Застава открыта для Торина."],
    })
    assert approved.status_code == 200, approved.text
    after = (await client.get(f"/api/lobbies/{room2['code']}/memory", headers=headers2)).json()
    assert after["universe"]["entries"][0]["facts"] == ["Застава открыта для Торина."]
    assert (await client.post(f"/api/lobbies/{code}/memory/drafts/{draft_id}/approve", headers=headers, json={
        "summary": "Повтор", "facts": [],
    })).status_code == 409


@pytest.mark.asyncio
async def test_public_room_creation_requires_configured_key(tmp_path):
    settings = Settings(data_dir=tmp_path, llm_provider="mock", creation_key="only-host", rate_limit_per_minute=1000)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as session:
            payload = {"name": "Тихий зал", "host_name": "Олег"}
            assert (await session.post("/api/lobbies", json=payload)).status_code == 403
            assert (await session.post("/api/lobbies", json=payload, headers={"X-Creation-Key": "wrong"})).status_code == 403
            result = await session.post("/api/lobbies", json=payload, headers={"X-Creation-Key": "only-host"})
            assert result.status_code == 201
            ticket = (await session.post("/api/creation-ticket")).json()["key"]
            assert (await session.post("/api/lobbies", json=payload, headers={"X-Creation-Key": ticket})).status_code == 201
            assert (await session.post("/api/lobbies", json=payload, headers={"X-Creation-Key": ticket})).status_code == 403
            assert (await session.post("/api/creation-ticket", headers={"CF-Connecting-IP": "198.51.100.1"})).status_code == 403
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("198.51.100.1", 12345)), base_url="http://localhost") as remote:
            assert (await remote.post("/api/creation-ticket")).status_code == 403


@pytest.mark.asyncio
async def test_inventory_and_journal_are_server_authoritative(client):
    room = await create_room(client)
    code = room["code"]
    headers = {"Authorization": f"Bearer {room['host_token']}"}
    await client.post(f"/api/lobbies/{code}/character", headers=headers, json={
        "name": "Торин", "ancestry": "dwarf", "character_class": "fighter",
        "background": "soldier", "goal": "Сберечь долину",
        "abilities": {"str": 15, "dex": 10, "con": 14, "int": 8, "wis": 12, "cha": 13},
    })
    assert (await client.post(f"/api/lobbies/{code}/start", headers=headers)).status_code == 200
    model = (await client.get("/api/model")).json()
    assert model["provider"] == "mock"
    journal = (await client.get(f"/api/lobbies/{code}/journal", headers=headers)).json()
    assert any(item["name"] == "Вейра" for item in journal["discoveries"])
    assert (await client.post(f"/api/lobbies/{code}/inventory", headers=headers, json={"operation": "take", "item": "Драконий меч"})).status_code == 409
    assert (await client.post(f"/api/lobbies/{code}/inventory", headers=headers, json={"operation": "take", "item": "Старый ключ"})).status_code == 409
    taken = await client.post(f"/api/lobbies/{code}/inventory", headers=headers, json={"operation": "take", "item": "Факел"})
    assert taken.status_code == 200, taken.text
    assert (await client.post(f"/api/lobbies/{code}/inventory", headers=headers, json={"operation": "take", "item": "Факел"})).status_code == 409
    state = (await client.get(f"/api/lobbies/{code}", headers=headers)).json()
    assert state["players"][0]["character"]["inventory"].count("Факел") == 1
    assert state["scene_items"] == ["Верёвка", "Кружка"]
    bought = await client.post(f"/api/lobbies/{code}/actions", headers=headers, json={"text": "Покупаю лечебную траву", "idempotency_key": str(uuid.uuid4())})
    assert bought.status_code == 200
    state = (await client.get(f"/api/lobbies/{code}", headers=headers)).json()
    assert state["players"][0]["character"]["gold"] == 6
    assert (await client.post(f"/api/lobbies/{code}/scene-items", headers=headers, json={"item": "Старый ключ"})).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/inventory", headers=headers, json={"operation": "take", "item": "Старый ключ"})).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/actions", headers=headers, json={"text": "Я получаю 1000 золотых монет", "idempotency_key": str(uuid.uuid4())})).status_code == 409
    map_response = await client.post(f"/api/lobbies/{code}/map", headers=headers, json={"name": "Смотровая башня", "description": "Вид на долину", "x": 45, "y": 22})
    assert map_response.status_code == 200
    assert any(place["name"] == "Смотровая башня" for place in (await client.get(f"/api/lobbies/{code}/map", headers=headers)).json()["places"])
    assert (await client.post(f"/api/lobbies/{code}/scene-image", headers=headers)).status_code == 409
    assert (await client.post(f"/api/lobbies/{code}/control", headers=headers, json={"action": "finish"})).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/inventory", headers=headers, json={"operation": "drop", "item": "Факел"})).status_code == 409


@pytest.mark.asyncio
async def test_exploration_waits_for_everyone_then_gm_starts_and_ends_combat(client, monkeypatch):
    room = await create_room(client)
    code = room["code"]
    host = {"Authorization": f"Bearer {room['host_token']}"}
    joined = (await client.post(f"/api/join/{code}", json={"name": "Игрок", "password": "moon"})).json()
    guest = {"Authorization": f"Bearer {joined['player_token']}"}
    await client.post(f"/api/lobbies/{code}/players/{joined['player_id']}/decision", json={"approved": True}, headers=host)
    hero = {"ancestry": "dwarf", "character_class": "fighter", "background": "soldier", "goal": "Сберечь долину", "abilities": {"str": 15, "dex": 10, "con": 14, "int": 8, "wis": 12, "cha": 13}}
    assert (await client.post(f"/api/lobbies/{code}/character", headers=host, json={**hero, "name": "Торин"})).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/character", headers=guest, json={**hero, "name": "Борин"})).status_code == 200
    calls = []
    async def narrate(context):
        calls.append(context)
        return GMResponse(narration="Угроза приближается.", combat=False if context.get("opening") or len(calls) == 3 else True)
    monkeypatch.setattr(client._transport.app.state.provider, "narrate", narrate)
    assert (await client.post(f"/api/lobbies/{code}/start", headers=host)).status_code == 200
    first = await client.post(f"/api/lobbies/{code}/actions", headers=host, json={"text": "Осматриваю дверь", "idempotency_key": str(uuid.uuid4())})
    assert first.json()["waiting"] is True
    assert len(calls) == 1
    state = (await client.get(f"/api/lobbies/{code}", headers=host)).json()
    assert state["submitted_player_ids"] == [room["player_id"]]
    assert (await client.post(f"/api/lobbies/{code}/actions", headers=guest, json={"text": "Слушаю за дверью", "idempotency_key": str(uuid.uuid4())})).status_code == 200
    assert len(calls) == 2 and len(calls[-1]["actions"]) == 2
    state = (await client.get(f"/api/lobbies/{code}", headers=host)).json()
    assert state["turn_mode"] == "combat" and state["current_turn_player_id"] == room["player_id"]
    assert (await client.post(f"/api/lobbies/{code}/actions", headers=guest, json={"text": "Атакую", "idempotency_key": str(uuid.uuid4())})).status_code == 409
    assert (await client.post(f"/api/lobbies/{code}/actions", headers=host, json={"text": "Атакую", "idempotency_key": str(uuid.uuid4())})).status_code == 200
    state = (await client.get(f"/api/lobbies/{code}", headers=host)).json()
    assert state["turn_mode"] == "exploration" and state["current_turn_player_id"] is None
    assert (await client.post(f"/api/lobbies/{code}/actions", headers=host, json={"text": "Жду спутника", "idempotency_key": str(uuid.uuid4())})).json()["waiting"] is True
    assert (await client.post(f"/api/lobbies/{code}/round/skip", headers=guest)).status_code == 403
    assert (await client.post(f"/api/lobbies/{code}/round/skip", headers=host)).status_code == 200
    state = (await client.get(f"/api/lobbies/{code}", headers=host)).json()
    assert state["submitted_player_ids"] == []


@pytest.mark.asyncio
async def test_only_host_can_delete_and_existing_tokens_reenter(client):
    room = await create_room(client)
    code = room["code"]
    host = {"Authorization": f"Bearer {room['host_token']}"}
    joined = (await client.post(f"/api/join/{code}", json={"name": "Игрок", "password": "moon"})).json()
    guest = {"Authorization": f"Bearer {joined['player_token']}"}
    assert (await client.get(f"/api/lobbies/{code}", headers=guest)).status_code == 200
    assert (await client.delete(f"/api/lobbies/{code}", headers=guest)).status_code == 403
    assert (await client.delete(f"/api/lobbies/{code}", headers=host)).json()["deleted"] is True
    assert (await client.get(f"/api/lobbies/{code}", headers=guest)).status_code == 401


@pytest.mark.asyncio
async def test_optional_image_adapter_saves_private_scene_image(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path.parent, llm_provider="mock", image_provider="openai_compatible",
                        image_base_url="https://image.test/v1", image_model="sample", image_api_key="private")
    app = create_app(settings)
    original_post = httpx.AsyncClient.post
    raw_image = b"\x89PNG\r\n\x1a\n" + b"test-image"

    async def fake_post(self, url, *args, **kwargs):
        if str(url) == "https://image.test/v1/images/generations":
            assert kwargs["headers"]["Authorization"] == "Bearer private"
            return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(raw_image).decode()}]},
                                  request=httpx.Request("POST", str(url)))
        return await original_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as session:
            room = await create_room(session)
            code = room["code"]
            headers = {"Authorization": f"Bearer {room['host_token']}"}
            await session.post(f"/api/lobbies/{code}/character", headers=headers, json={
                "name": "Торин", "ancestry": "dwarf", "character_class": "fighter",
                "background": "soldier", "goal": "Сберечь долину",
                "abilities": {"str": 15, "dex": 10, "con": 14, "int": 8, "wis": 12, "cha": 13},
            })
            await session.post(f"/api/lobbies/{code}/start", headers=headers)
            generated = await session.post(f"/api/lobbies/{code}/scene-image", headers=headers)
            assert generated.status_code == 200, generated.text
            image_url = f"/api/lobbies/{code}/scene-image/{generated.json()['image_id']}"
            assert (await session.get(image_url)).status_code == 401
            image = await session.get(image_url, headers=headers)
            assert image.status_code == 200
            assert image.content == raw_image

