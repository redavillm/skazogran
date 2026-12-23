from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from importlib.resources import files
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from ..config import Settings


logger = logging.getLogger(__name__)


class ProviderTransportError(RuntimeError):
    """The model endpoint could not complete the request."""


class ProviderResponseError(RuntimeError):
    """The endpoint replied, but its GM response was unusable."""

    def __init__(self, detail: str, *, finish_reason: str | None = None, empty_content: bool = False):
        super().__init__(detail)
        self.finish_reason = finish_reason
        self.empty_content = empty_content


class GMResponse(BaseModel):
    narration: str = Field(min_length=1, max_length=6000)
    npc_lines: list[dict[str, str]] = []
    suggestions: list[str] = []
    discoveries: list[dict[str, str]] = []
    combat: bool | None = None
    surroundings: list[str] | None = None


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
            text = str(context.get("opening_scene") or "У старой заставы вас ждёт посыльная с важной вестью.")
            return GMResponse(narration=text, suggestions=["Осмотреть место", "Заговорить со свидетелем"])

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
            "max_tokens": min(1400, 800 + 100 * max(0, len(context.get("actions", [])) - 1)),
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
            ],
        }
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        last_error: ProviderTransportError | ProviderResponseError | None = None
        for attempt in range(1, 3):
            finish_reason: str | None = None
            empty_content = False
            try:
                async with httpx.AsyncClient(timeout=self.settings.llm_timeout) as client:
                    response = await client.post(url, headers=headers, json=body)
                    response.raise_for_status()
                try:
                    choice = response.json()["choices"][0]
                    finish_reason = str(choice.get("finish_reason")) if choice.get("finish_reason") is not None else None
                    content = choice["message"]["content"]
                    empty_content = not isinstance(content, str) or not content.strip()
                    if empty_content:
                        raise ValueError("empty content")
                    return self._parse(content)
                except (AttributeError, KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
                    if isinstance(exc, ValidationError):
                        detail = str(exc.errors(include_input=False))
                    else:
                        detail = f"{type(exc).__name__}: {exc}"
                    last_error = ProviderResponseError(detail, finish_reason=finish_reason, empty_content=empty_content)
            except httpx.HTTPStatusError as exc:
                last_error = ProviderTransportError(f"HTTP {exc.response.status_code}")
            except httpx.TimeoutException as exc:
                last_error = ProviderTransportError(f"timeout: {type(exc).__name__}")
            except httpx.RequestError as exc:
                last_error = ProviderTransportError(f"network: {type(exc).__name__}: {exc}")
            logger.warning(
                "GM provider attempt %s/2 failed: category=%s detail=%s finish_reason=%s empty_content=%s",
                attempt, "response_format" if isinstance(last_error, ProviderResponseError) else "transport",
                last_error, finish_reason, empty_content,
            )
        assert last_error is not None
        raise last_error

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
        decoder = json.JSONDecoder()
        payload: Any = None
        for start, char in enumerate(content):
            if char != "{":
                continue
            try:
                candidate, _ = decoder.raw_decode(content[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                payload = candidate
                break
        if payload is None:
            raise ValueError("no JSON object in content")

        def as_list(value: Any) -> list[Any]:
            if value is None:
                return []
            return value if isinstance(value, list) else [value]

        npc_lines: list[dict[str, str]] = []
        for line in as_list(payload.get("npc_lines")):
            if isinstance(line, str):
                if line.strip():
                    npc_lines.append({"speaker": "Персонаж", "text": line.strip()})
            elif isinstance(line, dict):
                text = line.get("text", line.get("line"))
                if isinstance(text, str) and text.strip():
                    speaker = line.get("speaker", line.get("name"))
                    npc_lines.append({"speaker": speaker.strip() if isinstance(speaker, str) and speaker.strip() else "Персонаж", "text": text.strip()})
        payload["npc_lines"] = npc_lines

        suggestions: list[str] = []
        for suggestion in as_list(payload.get("suggestions")):
            if isinstance(suggestion, dict):
                suggestion = suggestion.get("text", suggestion.get("suggestion"))
            if isinstance(suggestion, str) and suggestion.strip():
                suggestions.append(suggestion.strip())
        payload["suggestions"] = suggestions

        discoveries: list[dict[str, str]] = []
        for discovery in as_list(payload.get("discoveries")):
            if isinstance(discovery, dict):
                discoveries.append({key: value for key, value in discovery.items() if isinstance(key, str) and isinstance(value, str)})
        payload["discoveries"] = discoveries
        if "surroundings" in payload:
            payload["surroundings"] = [item.strip()[:60] for item in as_list(payload["surroundings"]) if isinstance(item, str) and item.strip()][:8]
        return GMResponse.model_validate(payload)


def build_provider(settings: Settings) -> GMProvider:
    if settings.llm_provider == "mock":
        return MockGMProvider()
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleProvider(settings)
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")

