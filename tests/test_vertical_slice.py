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

