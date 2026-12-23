from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def build_campaign(lobby: dict[str, Any], characters: list[dict[str, Any]]) -> dict[str, Any]:
    heroes = [c["name"] for c in characters]
    lore = lobby.get("lore_public") or "Пограничная земля переживает сезон без рассвета."
    return {
        "version": 1,
        "title": f"{lobby['name']}: Колокол без башни",
        "logline": "Герои ищут источник невозможного колокольного звона, пока две силы спорят о цене грядущего рассвета.",
        "tone": lobby["tone"],
        "public_intro": lore,
        "gm_truth": lobby.get("lore_secret") or (
            "Колокол — не предмет, а обещание, данное городом забытому хранителю. "
            "Разрушить договор безопаснее сейчас, но лишит долину защиты позже."
        ),
        "heroes": heroes,
        "factions": [
            {
                "name": "Смотрители Межи",
                "goal": "Сохранить старый договор любой ценой",
                "methods": "наблюдение, долги, подмена свидетельств",
                "clock": {"progress": 1, "max": 6, "outcome": "Застава навсегда закрывает дорогу"},
            },
            {
                "name": "Артель Рассвета",
                "goal": "Превратить феномен в источник тепла",
                "methods": "экспедиции, сделки, рискованные опыты",
                "clock": {"progress": 0, "max": 6, "outcome": "Первый опыт меняет небо над долиной"},
            },
        ],
        "npcs": [
            {
                "id": "courier-iren",
                "name": "Ирень, посыльная без герба",
                "voice": "короткие фразы, осторожные паузы",
                "goal": "Передать футляр тому, кто откажется от награды",
                "fear": "услышать третий удар колокола",
                "secret": "Она уже однажды открывала футляр",
                "knows": ["дорогу к старой заставе", "знак Смотрителей"],
            }
        ],
        "clues": [
            "На футляре осталась соль из высохшего озера",
            "Звон не слышат те, кто нарушил публичную клятву",
            "В счетах Артели упомянута перевозка бронзовой пыли",
        ],
        "fronts": ["Смотрители запирают заставу", "Артель запускает опыт"],
        "opening_scene": "Посыльная у закрытой заставы и звук колокола без башни.",
        "endings": ["восстановить договор", "разорвать его", "переписать условия с хранителем"],
    }


def save_campaign(folder: Path, campaign: dict[str, Any]) -> None:
    (folder / "campaign.json").write_text(
        json.dumps(campaign, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    public = (
        f"# {campaign['title']}\n\n{campaign['public_intro']}\n\n"
        f"## Герои\n\n" + "\n".join(f"- {name}" for name in campaign["heroes"]) + "\n"
    )
    gm = public + (
        f"\n## Скрытая правда\n\n{campaign['gm_truth']}\n\n## Фракции\n\n"
        + "\n".join(f"- **{f['name']}** — {f['goal']}" for f in campaign["factions"])
        + "\n"
    )
    (folder / "campaign-public.md").write_text(public, encoding="utf-8")
    (folder / "campaign-gm.md").write_text(gm, encoding="utf-8")

