from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

from .config import Settings


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS lobbies (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    max_players INTEGER NOT NULL CHECK(max_players BETWEEN 1 AND 8),
    difficulty TEXT NOT NULL,
    tone TEXT NOT NULL,
    lore_public TEXT NOT NULL DEFAULT '',
    lore_secret TEXT NOT NULL DEFAULT '',
    world_id TEXT NOT NULL DEFAULT 'default',
    content_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'waiting',
    invite_open INTEGER NOT NULL DEFAULT 1,
    host_token_hash TEXT NOT NULL,
    password_hash TEXT NOT NULL DEFAULT '',
    stop_word TEXT NOT NULL DEFAULT 'стоп',
    current_turn_player_id TEXT,
    campaign_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    id TEXT PRIMARY KEY,
    lobby_id TEXT NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    token_hash TEXT NOT NULL UNIQUE,
    character_json TEXT,
    joined_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    lobby_id TEXT NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
    player_id TEXT,
    role TEXT NOT NULL CHECK(role IN ('host','player')),
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lobby_id TEXT NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'public',
    recipient_player_id TEXT,
    payload_json TEXT NOT NULL,
    idempotency_key TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(lobby_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_events_lobby_id ON events(lobby_id, id);
CREATE INDEX IF NOT EXISTS idx_players_lobby ON players(lobby_id, joined_at);

CREATE TABLE IF NOT EXISTS worlds (
    world_id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    world_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scene_drafts (
    id TEXT PRIMARY KEY,
    lobby_id TEXT NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    facts_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    from_event_id INTEGER NOT NULL,
    to_event_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    approved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_scene_drafts_lobby ON scene_drafts(lobby_id, created_at);

CREATE TABLE IF NOT EXISTS discoveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lobby_id TEXT NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(lobby_id, kind, name)
);
CREATE INDEX IF NOT EXISTS idx_discoveries_lobby ON discoveries(lobby_id, kind, name);
"""


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = settings.database_path

    async def initialize(self) -> None:
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "lobbies").mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "worlds").mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.path) as conn:
            await conn.executescript(SCHEMA)
            columns = {row[1] for row in await (await conn.execute("PRAGMA table_info(lobbies)")).fetchall()}
            if "world_id" not in columns:
                await conn.execute("ALTER TABLE lobbies ADD COLUMN world_id TEXT NOT NULL DEFAULT 'default'")
            await conn.commit()

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        conn = await aiosqlite.connect(self.path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
        finally:
            await conn.close()

    async def fetchone(self, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        async with self.connect() as conn:
            cursor = await conn.execute(query, params)
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def fetchall(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        async with self.connect() as conn:
            cursor = await conn.execute(query, params)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def execute(self, query: str, params: tuple[Any, ...] = ()) -> int:
        async with self.connect() as conn:
            cursor = await conn.execute(query, params)
            await conn.commit()
            return cursor.lastrowid

    async def transaction(self) -> aiosqlite.Connection:
        conn = await aiosqlite.connect(self.path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.execute("BEGIN IMMEDIATE")
        return conn


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    return json.loads(value)


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def safe_lobby_dir(settings: Settings, lobby_id: str) -> Path:
    base = (settings.data_dir / "lobbies").resolve()
    target = (base / lobby_id).resolve()
    if base not in target.parents:
        raise ValueError("unsafe lobby path")
    target.mkdir(parents=True, exist_ok=True)
    return target

