from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any


def build_campaign(lobby: dict[str, Any], characters: list[dict[str, Any]], world: dict[str, Any] | None = None) -> dict[str, Any]:
    if world is not None:
        return build_world_campaign(lobby, characters, world)
    heroes = [c["name"] for c in characters]
    lore = lobby.get("lore_public") or "Пограничная земля переживает сезон без рассвета."
    stories = [
        {
            "title": "Колокол без башни",
            "logline": "Герои ищут источник невозможного звона, пока две силы спорят о цене грядущего рассвета.",
            "truth": "Колокол — не предмет, а обещание, данное городом забытому хранителю.",
            "npc": ("Ирень", "Посыльная без герба, которая ждёт у ворот."),
            "opening": "У закрытой заставы посыльная Ирень просит спрятать футляр до третьего удара невидимого колокола.",
            "clues": ["На футляре осталась соль из высохшего озера", "Звон не слышат те, кто нарушил публичную клятву"],
            "endings": ["восстановить договор", "разорвать его", "переписать условия с хранителем"],
        },
        {
            "title": "Фонари, которые помнят",
            "logline": "В Вейре фонари показывают прохожим чужие воспоминания. Герои должны найти того, кто продаёт их за тепло.",
            "truth": "Артель Рассвета питает фонари воспоминаниями людей, давших согласие только на опытный образец.",
            "npc": ("Марта", "Фонарщица Вейры, у которой исчезло воспоминание о брате."),
            "opening": "На рынке Вейры фонарь называет героя по имени и показывает ему чужую встречу. Фонарщица Марта просит помочь до ночи.",
            "clues": ["Одинаковые фонари появляются только у лавок Артели", "Записи о добровольцах подменены"],
            "endings": ["вернуть воспоминания владельцам", "погасить фонари", "найти честный источник тепла"],
        },
        {
            "title": "Письма со дна озера",
            "logline": "На высохшем Солёном озере появляются письма о завтрашнем дне. Не все предсказания должны сбыться.",
            "truth": "Письма — предупреждения от хранителя договора, который видит только возможные исходы.",
            "npc": ("Талия", "Следопыт, нашедшая письмо о собственном исчезновении."),
            "opening": "На дне Солёного озера следопыт Талия вручает героям сухое письмо. В нём точно описан их нынешний разговор.",
            "clues": ["Чернила на письмах не выцветают в воде", "Не все найденные письма сбылись"],
            "endings": ["предотвратить указанную беду", "найти автора писем", "изменить договор с хранителем"],
        },
    ]
    index = int(hashlib.sha256(lobby["id"].encode()).hexdigest()[:8], 16) % len(stories)
    story = stories[index]
    return {
        "version": 1,
        "title": f"{lobby['name']}: {story['title']}",
        "logline": story["logline"],
        "tone": lobby["tone"],
        "public_intro": lore,
        "regions": [
            {"name": "Долина Межи", "description": "Пограничная земля, где сумерки задерживаются дольше обычного."},
            {"name": "Вейра", "description": "Торговый город, где Артель скупает странные находки."},
            {"name": "Солёное озеро", "description": "Высохшее дно хранит следы старого договора."},
        ],
        "arc": [
            "Узнать, почему звон слышен там, где нет башни.",
            "Выбрать, кому доверить тайну футляра.",
            "Решить судьбу договора и долины.",
        ],
        "gm_truth": lobby.get("lore_secret") or story["truth"],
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
                "id": "opening-npc",
                "name": story["npc"][0],
                "public_description": story["npc"][1],
                "voice": "короткие фразы, осторожные паузы",
                "goal": "Найти помощь до того, как положение ухудшится",
                "fear": "Потерять последний шанс",
                "secret": story["truth"],
                "knows": ["дорогу к старой заставе", "знак Смотрителей"],
            }
        ],
        "clues": story["clues"],
        "fronts": ["Смотрители запирают заставу", "Артель запускает опыт"],
        "opening_scene": story["opening"],
        "endings": story["endings"],
    }


def build_world_campaign(lobby: dict[str, Any], characters: list[dict[str, Any]], world: dict[str, Any]) -> dict[str, Any]:
    index = int(hashlib.sha256(lobby["id"].encode()).hexdigest()[:8], 16) % len(world["scenarios"])
    scenario = world["scenarios"][index]
    places = {place["id"]: place for place in world["locations"]}
    people = {person["id"]: person for person in world.get("characters", [])}
    opening_npc = people.get(scenario.get("npc_id"))
    nearby = [person for person in world.get("characters", []) if person.get("location_id") == scenario["location_id"] and person != opening_npc]
    selected_people = ([opening_npc] if opening_npc else []) + nearby[:2]
    truths = [world.get("gm_secret", ""), scenario.get("gm_secret", ""), places[scenario["location_id"]].get("secret", ""), lobby.get("lore_secret", "")]
    return {
        "version": 1,
        "world_id": world["world_id"],
        "title": f"{lobby['name']}: {scenario['title']}",
        "logline": scenario["goal"],
        "tone": lobby["tone"],
        "public_intro": lobby["lore_public"] or world["public_intro"],
        "regions": [{"id": place["id"], "name": place["name"], "description": place["description"], "x": place.get("x"), "y": place.get("y")} for place in world["locations"]],
        "arc": scenario.get("clues", [])[:3] + [scenario["goal"]],
        "gm_truth": "\n".join(truth for truth in truths if truth),
        "heroes": [hero["name"] for hero in characters],
        "factions": [{"name": item["name"], "goal": item["goal"], "methods": item["description"], "clock": {"progress": 0, "max": 6, "outcome": item["goal"]}} for item in world.get("factions", [])],
        "npcs": [{"id": item["id"], "name": item["name"], "public_description": item["description"], "secret": item.get("secret", ""), "goal": "", "fear": "", "knows": []} for item in selected_people],
        "clues": scenario.get("clues", []),
        "fronts": [item["goal"] for item in world.get("factions", [])],
        "opening_scene": scenario["opening_scene"],
        "starting_location_id": scenario["location_id"],
        "endings": scenario["endings"],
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

