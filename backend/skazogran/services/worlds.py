from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


MAX_WORLD_BYTES = 128 * 1024
WORLD_ID_PATTERN = r"^[a-z0-9][a-z0-9_-]{2,47}$"
EntityId = Annotated[str, Field(min_length=2, max_length=48, pattern=r"^[a-z0-9][a-z0-9_-]*$")]
ShortText = Annotated[str, Field(min_length=2, max_length=80)]


class WorldField(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Location(WorldField):
    id: EntityId
    name: ShortText
    description: str = Field(min_length=5, max_length=300)
    secret: str = Field(default="", max_length=500)
    x: int | None = Field(default=None, ge=5, le=95)
    y: int | None = Field(default=None, ge=5, le=95)

    @model_validator(mode="after")
    def paired_coordinates(self) -> Location:
        if (self.x is None) != (self.y is None):
            raise ValueError("Укажите обе координаты x и y либо не указывайте ни одну")
        return self


class WorldCharacter(WorldField):
    id: EntityId
    name: ShortText
    description: str = Field(min_length=5, max_length=300)
    secret: str = Field(default="", max_length=500)
    location_id: EntityId | None = None


class Faction(WorldField):
    id: EntityId
    name: ShortText
    description: str = Field(min_length=5, max_length=300)
    goal: str = Field(min_length=5, max_length=300)
    secret: str = Field(default="", max_length=500)


class HistoryFact(WorldField):
    id: EntityId
    text: str = Field(min_length=5, max_length=400)
    visibility: Literal["public", "gm"] = "public"
    tags: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(default_factory=list, max_length=6)


class Scenario(WorldField):
    id: EntityId
    title: ShortText
    location_id: EntityId
    npc_id: EntityId | None = None
    opening_scene: str = Field(min_length=20, max_length=800)
    goal: str = Field(min_length=10, max_length=300)
    gm_secret: str = Field(default="", max_length=800)
    clues: list[Annotated[str, Field(min_length=2, max_length=200)]] = Field(default_factory=list, max_length=8)
    endings: list[Annotated[str, Field(min_length=2, max_length=200)]] = Field(min_length=1, max_length=6)


class WorldPack(WorldField):
    schema_version: Literal[1]
    world_id: str = Field(min_length=3, max_length=48, pattern=WORLD_ID_PATTERN)
    title: ShortText
    public_intro: str = Field(min_length=20, max_length=2000)
    gm_secret: str = Field(default="", max_length=2000)
    locations: list[Location] = Field(min_length=1, max_length=20)
    characters: list[WorldCharacter] = Field(default_factory=list, max_length=30)
    factions: list[Faction] = Field(default_factory=list, max_length=15)
    history: list[HistoryFact] = Field(default_factory=list, max_length=100)
    scenarios: list[Scenario] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def references_and_size(self) -> WorldPack:
        if self.world_id == "default" or self.world_id in {"con", "prn", "aux", "nul"} or re.fullmatch(r"(?:com|lpt)[1-9]", self.world_id):
            raise ValueError("Этот world_id зарезервирован; выберите другой")
        for field in ("locations", "characters", "factions", "history", "scenarios"):
            ids = [entry.id for entry in getattr(self, field)]
            if len(ids) != len(set(ids)):
                raise ValueError(f"Повторяющийся id в {field}")
        location_ids = {item.id for item in self.locations}
        character_ids = {item.id for item in self.characters}
        for character in self.characters:
            if character.location_id and character.location_id not in location_ids:
                raise ValueError(f"Неизвестное место персонажа: {character.location_id}")
        for scenario in self.scenarios:
            if scenario.location_id not in location_ids:
                raise ValueError(f"Неизвестное место сценария: {scenario.location_id}")
            if scenario.npc_id and scenario.npc_id not in character_ids:
                raise ValueError(f"Неизвестный персонаж сценария: {scenario.npc_id}")
        if len(canonical_world_json(self).encode("utf-8")) > MAX_WORLD_BYTES:
            raise ValueError("Файл мира превышает 128 КиБ")
        return self


def canonical_world_json(world: WorldPack) -> str:
    return json.dumps(world.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def world_hash(world: WorldPack) -> str:
    return hashlib.sha256(canonical_world_json(world).encode("utf-8")).hexdigest()


def read_world_file(path: Path) -> WorldPack:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Файл мира не найден или является ссылкой")
    if path.stat().st_size > MAX_WORLD_BYTES:
        raise ValueError("Файл мира превышает 128 КиБ")
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Нужен корректный JSON в UTF-8") from exc
    if not isinstance(raw, dict):
        raise ValueError("Корень файла должен быть JSON-объектом")
    world = WorldPack.model_validate(raw)
    if path.stem != world.world_id:
        raise ValueError("Имя файла должно совпадать с world_id")
    return world


def world_file(data_dir: Path, world_id: str) -> Path:
    if not re.fullmatch(WORLD_ID_PATTERN, world_id):
        raise ValueError("Недопустимый world_id")
    folder = data_dir / "worlds"
    if folder.is_symlink():
        raise ValueError("Папка миров не должна быть файловой ссылкой")
    folder = folder.resolve()
    return folder / f"{world_id}.json"


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Проверка JSON мира для Сказограни")
    parser.add_argument("file", type=Path, help="Путь к файлу <world_id>.json")
    args = parser.parse_args()
    try:
        checked = read_world_file(args.file)
    except Exception as exc:
        if hasattr(exc, "errors"):
            details = "; ".join(f"{'.'.join(map(str, issue['loc']))}: {issue['msg']}" for issue in exc.errors(include_input=False)[:8])
        else:
            details = str(exc)
        print(f"Ошибка файла мира: {details}", file=sys.stderr)
        sys.exit(1)
    print(f"Мир «{checked.title}» ({checked.world_id}) корректен: {len(checked.locations)} мест, {len(checked.scenarios)} сценариев")
