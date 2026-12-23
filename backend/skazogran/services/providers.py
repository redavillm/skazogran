from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from importlib.resources import files
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..config import Settings


class GMResponse(BaseModel):
    narration: str = Field(min_length=1, max_length=6000)
    npc_lines: list[dict[str, str]] = []
    suggestions: list[str] = []


class GMProvider(ABC):
    @abstractmethod
    async def narrate(self, context: dict[str, Any]) -> GMResponse:
        raise NotImplementedError

    async def summarize_scene(self, events: list[dict[str, str]]) -> dict[str, Any]:
        lines = [item["text"] for item in events if item.get("text")]
        return {"summary": " ".join(lines)[-1800:] or "Сцена завершена.", "facts": []}


class MockGMProvider(GMProvider):
    async def narrate(self, context: dict[str, Any]) -> GMResponse:
        actor = context["actor_name"]
        action = context["action"]
        roll = context.get("roll")
        opening = context.get("opening", False)
        if opening:
            text = (
                "Над затихшей дорогой звенит колокол, хотя ближайшая башня давно лежит в руинах. "
                "В лужах отражается небо цвета старого серебра, а у запертой заставы вас уже ждёт посыльный без герба. "
                "Он прижимает к груди промокший футляр и явно боится не вас, а того, что идёт следом."
            )
            return GMResponse(narration=text, suggestions=["Осмотреть следы", "Заговорить с посыльным"])

        if roll:
            total = roll["total"]
            dc = roll["dc"]
            if roll["success"]:
                outcome = (
                    f"Проверка проходит: {roll['die']} {roll['modifier']:+d} = {total} против СЛ {dc}. "
                    "Замысел срабатывает, но мир отвечает новым осложнением."
                )
            else:
                outcome = (
                    f"Проверка не проходит: {roll['die']} {roll['modifier']:+d} = {total} против СЛ {dc}. "
                    "Неудача оставляет след: кто-то замечает попытку, и времени становится меньше."
                )
        else:
            outcome = "Действие не требует броска, и его непосредственный результат становится очевиден всем в сцене."
        return GMResponse(
            narration=(
                f"{actor} действует: «{action}». {outcome}\n\n"
                "Где-то рядом скрипит дерево, будто незримый наблюдатель переносит вес с ноги на ногу. "
                "Ситуация изменилась — и теперь у остальных есть мгновение, чтобы ответить."
            ),
            suggestions=["Осмотреться внимательнее", "Потребовать ответа"],
        )


class OpenAICompatibleProvider(GMProvider):
    def __init__(self, settings: Settings):
        self.settings = settings
        self.system_prompt = (
            files("backend.skazogran.prompts").joinpath("gm_v1.txt").read_text(encoding="utf-8")
        )

    async def narrate(self, context: dict[str, Any]) -> GMResponse:
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"
        body = {
            "model": self.settings.llm_model,
            "temperature": 0.75,
            "max_tokens": 800,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
        }
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        last_error: Exception | None = None
        for _ in range(2):
            try:
                async with httpx.AsyncClient(timeout=self.settings.llm_timeout) as client:
                    response = await client.post(url, headers=headers, json=body)
                    response.raise_for_status()
                    content = response.json()["choices"][0]["message"]["content"]
                    return self._parse(content)
            except (httpx.HTTPError, KeyError, IndexError, ValueError, ValidationError) as exc:
                last_error = exc
        raise RuntimeError(f"LLM provider failed: {type(last_error).__name__}")

    async def summarize_scene(self, events: list[dict[str, str]]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"
        body = {
            "model": self.settings.llm_model,
            "temperature": 0.2,
            "max_tokens": 650,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Сожми события игровой сцены. Верни только JSON: summary (до 1000 символов), facts (массив до 8 коротких устойчивых фактов о мире, героях и событиях). Не придумывай факты. Не включай временные детали, не влияющие на будущее."},
                {"role": "user", "content": json.dumps(events[-24:], ensure_ascii=False)},
            ],
        }
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("Invalid scene summary")
        summary = str(parsed.get("summary", "")).strip()[:1800]
        facts = parsed.get("facts", [])
        if not summary or not isinstance(facts, list):
            raise ValueError("Invalid scene summary")
        return {"summary": summary, "facts": [str(f).strip()[:400] for f in facts[:8] if str(f).strip()]}

    @staticmethod
    def _parse(content: str) -> GMResponse:
        try:
            return GMResponse.model_validate_json(content)
        except ValidationError:
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if not match:
                raise
            return GMResponse.model_validate_json(match.group(0))


def build_provider(settings: Settings) -> GMProvider:
    if settings.llm_provider == "mock":
        return MockGMProvider()
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleProvider(settings)
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")

