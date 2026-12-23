from __future__ import annotations

import json

import httpx
import pytest

from backend.skazogran.config import Settings
from backend.skazogran.services.providers import OpenAICompatibleProvider, ProviderResponseError


def test_gm_response_accepts_string_npc_lines_and_suggestions():
    response = OpenAICompatibleProvider._parse(json.dumps({
        "narration": "Тая закрывает дверь и отвечает на вопрос.",
        "npc_lines": ["Не спеши.", "Считай, что платил зря."],
        "suggestions": {"text": "Спросить о плате"},
        "surroundings": "Старый стол",
    }, ensure_ascii=False))
    assert response.narration == "Тая закрывает дверь и отвечает на вопрос."
    assert response.npc_lines == [
        {"speaker": "Персонаж", "text": "Не спеши."},
        {"speaker": "Персонаж", "text": "Считай, что платил зря."},
    ]
    assert response.suggestions == ["Спросить о плате"]
    assert response.surroundings == ["Старый стол"]


def test_gm_response_accepts_single_npc_object_and_wrapped_json():
    response = OpenAICompatibleProvider._parse('```json\n{"narration":"Ответ","npc_lines":{"speaker":"Тая","text":"Да"},"suggestions":"Уйти"}\n```')
    assert response.npc_lines == [{"speaker": "Тая", "text": "Да"}]
    assert response.suggestions == ["Уйти"]


@pytest.mark.asyncio
async def test_empty_model_content_keeps_finish_reason_and_error_type(monkeypatch, tmp_path):
    provider = OpenAICompatibleProvider(Settings(data_dir=tmp_path, llm_provider="openai_compatible"))
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "choices": [{"finish_reason": "length", "message": {"content": ""}}],
    }))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    with pytest.raises(ProviderResponseError) as caught:
        await provider.narrate({"actor_name": "Тая", "action": "Ответить"})
    assert caught.value.finish_reason == "length"
    assert caught.value.empty_content is True
