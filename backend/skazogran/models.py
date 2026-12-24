from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .services.worlds import WorldPack, WORLD_ID_PATTERN


Difficulty = Literal["normal", "hard", "nightmare"]


class LobbyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    host_name: str = Field(default="Хост", min_length=2, max_length=40)
    description: str = Field(default="", max_length=500)
    max_players: int = Field(default=5, ge=1, le=8)
    difficulty: Difficulty = "hard"
    tone: str = Field(default="Мрачное героическое фэнтези", min_length=2, max_length=120)
    lore_public: str = Field(default="", max_length=12_000)
    lore_secret: str = Field(default="", max_length=12_000)
    password: str = Field(default="", max_length=128)
    stop_word: str = Field(default="стоп", min_length=2, max_length=30)
    pvp_allowed: bool = False
    fade_to_black: bool = True
    world_id: str | None = Field(default=None, pattern=WORLD_ID_PATTERN)
    world_pack: WorldPack | None = None

    @field_validator("name", "host_name", "tone", "stop_word")
    @classmethod
    def strip_required(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("field cannot be blank")
        return value.strip()

    @model_validator(mode="after")
    def one_world_source(self) -> LobbyCreate:
        if self.world_id and self.world_pack:
            raise ValueError("Выберите файл мира или мир из папки, не оба варианта")
        return self


class JoinRequest(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    password: str = Field(default="", max_length=128)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class CharacterCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    ancestry: Literal["human", "dwarf", "elf"]
    character_class: Literal["fighter", "rogue", "cleric", "wizard"]
    background: Literal["acolyte", "criminal", "folk_hero", "sage", "soldier"]
    concept: str = Field(default="", max_length=1000)
    goal: str = Field(min_length=2, max_length=300)
    fear: str = Field(default="", max_length=300)
    secret: str = Field(default="", max_length=500)
    abilities: dict[str, int]

    @field_validator("abilities")
    @classmethod
    def validate_abilities(cls, value: dict[str, int]) -> dict[str, int]:
        expected = {"str", "dex", "con", "int", "wis", "cha"}
        if set(value) != expected:
            raise ValueError("all six abilities are required")
        if sorted(value.values()) != [8, 10, 12, 13, 14, 15]:
            raise ValueError("use the standard array 15, 14, 13, 12, 10, 8")
        return value


class PlayerDecision(BaseModel):
    approved: bool


class ActionCreate(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    idempotency_key: str = Field(min_length=8, max_length=100)

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class LobbyControl(BaseModel):
    action: Literal["pause", "resume", "finish", "close_invites", "open_invites"]


class InventoryAction(BaseModel):
    operation: Literal["take", "drop", "buy", "sell", "steal"]
    item: str = Field(min_length=2, max_length=80)


class SceneItemCreate(BaseModel):
    item: str = Field(min_length=2, max_length=80)


class MapPlaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=300)
    x: int = Field(ge=5, le=95)
    y: int = Field(ge=5, le=95)


class ProviderCheck(BaseModel):
    base_url: str = Field(max_length=500)
    model: str = Field(max_length=200)
    api_key: str = Field(default="", max_length=500)


class CanonApproval(BaseModel):
    summary: str = Field(min_length=2, max_length=1800)
    facts: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("facts")
    @classmethod
    def validate_facts(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item.strip()]
        if any(len(item) > 400 for item in cleaned):
            raise ValueError("fact is too long")
        return cleaned

