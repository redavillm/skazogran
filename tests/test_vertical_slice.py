from __future__ import annotations

import uuid

import httpx
import pytest

from backend.skazogran.config import Settings
from backend.skazogran.main import create_app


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
    assert state["current_turn_player_id"] == room["player_id"]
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
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as session:
            payload = {"name": "Тихий зал", "host_name": "Олег"}
            assert (await session.post("/api/lobbies", json=payload)).status_code == 403
            assert (await session.post("/api/lobbies", json=payload, headers={"X-Creation-Key": "wrong"})).status_code == 403
            result = await session.post("/api/lobbies", json=payload, headers={"X-Creation-Key": "only-host"})
            assert result.status_code == 201

