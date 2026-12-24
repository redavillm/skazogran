from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

import httpx
import pytest

from backend.skazogran.config import Settings
from backend.skazogran.db import Database
from backend.skazogran.main import create_app
from backend.skazogran.services.memory import compact_context, filter_universe
from backend.skazogran.services.providers import GMResponse
from backend.skazogran.services.worlds import WorldPack, read_world_file


SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "worlds" / "ash_harbor.json"
HERO = {
    "name": "Торин", "ancestry": "dwarf", "character_class": "fighter",
    "background": "soldier", "goal": "Исследовать маяк",
    "abilities": {"str": 15, "dex": 10, "con": 14, "int": 8, "wis": 12, "cha": 13},
}


@pytest.fixture
async def world_client(tmp_path):
    settings = Settings(data_dir=tmp_path, llm_provider="mock", rate_limit_per_minute=1000)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            yield client, app, tmp_path


def sample_world() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_uploaded_world_drives_campaign_without_public_secrets(world_client, monkeypatch):
    client, app, data_dir = world_client
    world = sample_world()
    secret = world["gm_secret"]
    seen = []

    async def narrate(context):
        seen.append(context)
        return GMResponse(narration="Отряд замечает огонь маяка.", suggestions=["Пойти к причалу"])

    monkeypatch.setattr(app.state.provider, "narrate", narrate)
    created = await client.post("/api/lobbies", json={"name": "Портовая история", "world_pack": world})
    assert created.status_code == 201, created.text
    room = created.json()
    code = room["code"]
    host = {"Authorization": f"Bearer {room['host_token']}"}
    assert (data_dir / "worlds" / "ash_harbor.json").is_file()
    state = (await client.get(f"/api/lobbies/{code}", headers=host)).json()
    assert state["world_id"] == "ash_harbor" and state["world_title"] == world["title"]
    assert "Долина Межи" not in json.dumps(state, ensure_ascii=False)
    assert secret not in (await client.get("/api/worlds")).text
    assert (await client.get("/api/worlds/guide")).status_code == 200
    joined = (await client.post(f"/api/join/{code}", json={"name": "Игрок"})).json()
    guest = {"Authorization": f"Bearer {joined['player_token']}"}
    assert secret not in (await client.get(f"/api/lobbies/{code}", headers=guest)).text
    assert (await client.post(f"/api/lobbies/{code}/character", headers=host, json=HERO)).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/start", headers=host)).status_code == 200
    events = (await client.get(f"/api/lobbies/{code}/events", headers=host)).json()["events"]
    intro = next(event["payload"]["text"] for event in events if event["kind"] == "world_intro")
    assert "Пепельная Гавань" in intro and "Вейра" not in intro and secret not in intro
    assert "Вейра" not in (await client.get(f"/api/lobbies/{code}/map", headers=host)).text
    assert secret in (await client.get(f"/api/lobbies/{code}", headers=host)).json()["campaign"]["gm_truth"]
    assert secret not in (await client.get(f"/api/lobbies/{code}", headers=guest)).text
    assert secret not in (await client.get(f"/api/lobbies/{code}/events", headers=guest)).text
    assert len(seen[0]["universe"]["canon"]) <= 6
    assert "world_json" not in seen[0]
    await client.post(f"/api/lobbies/{code}/actions", headers=host, json={"text": "Осматриваю маяк", "idempotency_key": str(uuid.uuid4())})
    assert len(seen[-1]["universe"]["canon"]) <= 6


@pytest.mark.asyncio
async def test_folder_selection_and_conflicting_world_version(world_client):
    client, _, data_dir = world_client
    folder = data_dir / "worlds"
    path = folder / "ash_harbor.json"
    path.write_bytes(SAMPLE.read_bytes())
    listed = (await client.get("/api/worlds")).json()["worlds"]
    assert listed[0]["world_id"] == "ash_harbor" and "gm_secret" not in listed[0]
    first = await client.post("/api/lobbies", json={"name": "Первая история", "world_id": "ash_harbor"})
    assert first.status_code == 201, first.text
    second = await client.post("/api/lobbies", json={"name": "Вторая история", "world_pack": sample_world()})
    assert second.status_code == 201, second.text
    changed = sample_world()
    changed["public_intro"] += " Порт изменился."
    assert (await client.post("/api/lobbies", json={"name": "Третья история", "world_pack": changed})).status_code == 409
    path.write_text("{broken", encoding="utf-8")
    assert (await client.post("/api/lobbies", json={"name": "Третья история", "world_id": "ash_harbor"})).status_code == 422
    assert (await client.get(f"/api/lobbies/{first.json()['code']}", headers={"Authorization": f"Bearer {first.json()['host_token']}"})).json()["world_title"] == "Пепельная Гавань"
    path.write_bytes(b"\xff\xfe")
    assert (await client.post("/api/lobbies", json={"name": "Неверная кодировка", "world_id": "ash_harbor"})).status_code == 422
    assert (await client.post("/api/lobbies", json={"name": "Неверный путь", "world_id": "../outside"})).status_code == 422


@pytest.mark.asyncio
async def test_invalid_world_and_default_world_compatibility(world_client):
    client, _, data_dir = world_client
    invalid = sample_world()
    invalid["scenarios"][0]["location_id"] = "missing"
    assert (await client.post("/api/lobbies", json={"name": "Неверный мир", "world_pack": invalid})).status_code == 422
    assert (await client.post("/api/lobbies", json={"name": "Два источника", "world_pack": sample_world(), "world_id": "ash_harbor"})).status_code == 422
    invalid["world_id"] = "default"
    assert (await client.post("/api/lobbies", json={"name": "Зарезервировано", "world_pack": invalid})).status_code == 422
    assert not list((data_dir / "worlds").glob("*.json"))
    created = (await client.post("/api/lobbies", json={"name": "Старый путь"})).json()
    state = (await client.get(f"/api/lobbies/{created['code']}", headers={"Authorization": f"Bearer {created['host_token']}"})).json()
    assert state["world_id"] == "default" and "Вейра" in json.dumps(state["content"], ensure_ascii=False)


@pytest.mark.asyncio
async def test_minimal_world_without_npcs_or_factions_starts(world_client):
    client, _, _ = world_client
    world = sample_world()
    world["characters"] = []
    world["factions"] = []
    world["scenarios"] = [world["scenarios"][0]]
    world["scenarios"][0]["npc_id"] = None
    world["world_id"] = "quiet_harbor"
    created = (await client.post("/api/lobbies", json={"name": "Тихая гавань", "world_pack": world})).json()
    host = {"Authorization": f"Bearer {created['host_token']}"}
    assert (await client.post(f"/api/lobbies/{created['code']}/character", headers=host, json=HERO)).status_code == 200
    assert (await client.post(f"/api/lobbies/{created['code']}/start", headers=host)).status_code == 200


@pytest.mark.asyncio
async def test_approved_fact_stays_in_its_world(world_client):
    client, _, _ = world_client
    imported = (await client.post("/api/lobbies", json={"name": "Маяк", "world_pack": sample_world()})).json()
    second_world = sample_world()
    second_world["world_id"] = "ash_harbor_two"
    imported_other = (await client.post("/api/lobbies", json={"name": "Другой маяк", "world_pack": second_world})).json()
    built_in = (await client.post("/api/lobbies", json={"name": "Застава"})).json()
    host = {"Authorization": f"Bearer {imported['host_token']}"}
    other_host = {"Authorization": f"Bearer {built_in['host_token']}"}
    second_host = {"Authorization": f"Bearer {imported_other['host_token']}"}
    code = imported["code"]
    assert (await client.post(f"/api/lobbies/{code}/character", headers=host, json=HERO)).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/start", headers=host)).status_code == 200
    assert (await client.post(f"/api/lobbies/{code}/actions", headers=host, json={"text": "Осматриваю маяк", "idempotency_key": str(uuid.uuid4())})).status_code == 200
    draft = (await client.post(f"/api/lobbies/{code}/memory/scenes", headers=host)).json()
    approved = await client.post(f"/api/lobbies/{code}/memory/drafts/{draft['id']}/approve", headers=host, json={"summary": "Маяк зовёт корабли ночью.", "facts": ["Маяк горит без топлива."]})
    assert approved.status_code == 200
    own = (await client.get(f"/api/lobbies/{code}/memory", headers=host)).json()["universe"]["entries"]
    other = (await client.get(f"/api/lobbies/{built_in['code']}/memory", headers=other_host)).json()["universe"]["entries"]
    second = (await client.get(f"/api/lobbies/{imported_other['code']}/memory", headers=second_host)).json()["universe"]["entries"]
    assert own[0]["world_id"] == "ash_harbor" and other == [] and second == []


def test_world_isolation_in_compact_memory():
    world = sample_world()
    universe = {"version": 1, "entries": [
        {"summary": "Старый факт встроенного мира", "facts": [], "id": "old"},
        {"summary": "Пепельная Гавань помнит Иру", "facts": [], "id": "a", "world_id": "ash_harbor"},
        {"summary": "Чужой город", "facts": [], "id": "b", "world_id": "other_world"},
    ]}
    assert [entry["id"] for entry in filter_universe(universe, "default")["entries"]] == ["old"]
    assert [entry["id"] for entry in filter_universe(universe, "ash_harbor")["entries"]] == ["a"]
    context = compact_context(universe, "Пепельная Гавань", [], world_id="ash_harbor", world=world)
    serialized = json.dumps(context, ensure_ascii=False)
    assert "Чужой город" not in serialized and "Старый факт" not in serialized
    assert len(context["canon"]) <= 6


@pytest.mark.asyncio
async def test_existing_database_gets_default_world_id(tmp_path):
    settings = Settings(data_dir=tmp_path, llm_provider="mock")
    tmp_path.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(settings.database_path) as conn:
        conn.execute("CREATE TABLE lobbies (id TEXT PRIMARY KEY, code TEXT UNIQUE)")
        conn.execute("INSERT INTO lobbies(id,code) VALUES('legacy','LEGACY')")
    await Database(settings).initialize()
    with sqlite3.connect(settings.database_path) as conn:
        assert conn.execute("SELECT world_id FROM lobbies WHERE id='legacy'").fetchone()[0] == "default"


def test_example_file_passes_schema():
    world = read_world_file(SAMPLE)
    assert isinstance(world, WorldPack)
    assert len(world.scenarios) == 2
