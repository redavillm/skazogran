from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


def load_universe(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "universe.json"
    if not path.exists():
        return {"version": 1, "entries": []}
    content = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(content, dict) or not isinstance(content.get("entries"), list):
        raise ValueError("Invalid universe file")
    return content


def save_universe(data_dir: Path, universe: dict[str, Any]) -> None:
    path = data_dir / "universe.json"
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(universe, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def relevant_canon(universe: dict[str, Any], query: str, limit: int = 6) -> list[dict[str, Any]]:
    words = set(re.findall(r"[\w-]{3,}", query.casefold()))
    entries = universe.get("entries", [])
    ranked = sorted(
        enumerate(entries),
        key=lambda pair: (
            len(words & set(re.findall(r"[\w-]{3,}", (pair[1].get("summary", "") + " " + " ".join(pair[1].get("facts", []))).casefold()))),
            pair[0],
        ),
        reverse=True,
    )
    return [entry for _, entry in ranked[:limit]]


def filter_universe(universe: dict[str, Any], world_id: str = "default") -> dict[str, Any]:
    return {"version": universe.get("version", 1), "entries": [entry for entry in universe.get("entries", []) if entry.get("world_id", "default") == world_id]}


def world_entries(world: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for location in world.get("locations", []):
        entries.append({"summary": f"Место {location['name']}: {location['description']}", "facts": [location["secret"]] if location.get("secret") else []})
    for person in world.get("characters", []):
        entries.append({"summary": f"Персонаж {person['name']}: {person['description']}", "facts": [person["secret"]] if person.get("secret") else []})
    for faction in world.get("factions", []):
        entries.append({"summary": f"Фракция {faction['name']}: {faction['description']}", "facts": [f"Цель: {faction['goal']}"] + ([f"Секрет: {faction['secret']}"] if faction.get("secret") else [])})
    for fact in world.get("history", []):
        entries.append({"summary": f"{' '.join(fact.get('tags', []))}: {fact['text']}", "facts": []})
    return entries


def compact_context(universe: dict[str, Any], query: str, recent: list[dict[str, Any]], *, world_id: str = "default", world: dict[str, Any] | None = None) -> dict[str, Any]:
    approved = filter_universe(universe, world_id)["entries"]
    choices = (world_entries(world) if world else []) + approved
    selected = relevant_canon({"entries": choices}, query, limit=5 if world else 6)
    canon = ([{"summary": world["public_intro"][:500], "facts": []}] if world else []) + [
        {"summary": entry.get("summary", "")[:500], "facts": [fact[:180] for fact in entry.get("facts", [])[:4]]}
        for entry in selected
    ]
    return {
        "canon": canon,
        "recent_events": recent[-6:],
    }
