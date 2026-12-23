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


def compact_context(universe: dict[str, Any], query: str, recent: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "canon": [
            {"summary": entry.get("summary", "")[:500], "facts": [fact[:180] for fact in entry.get("facts", [])[:4]]}
            for entry in relevant_canon(universe, query)
        ],
        "recent_events": recent[-6:],
    }
