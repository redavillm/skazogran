# Модель данных: пакет мира v1

Все строки очищаются от внешних пробелов; неизвестные поля запрещены. Кодировка UTF-8. Полный JSON не более 128 KiB.

## WorldPack

| Поле | Ограничение |
| --- | --- |
| `schema_version` | Ровно `1` |
| `world_id` | 3–48 символов, `[a-z0-9][a-z0-9_-]*` |
| `title` | 2–80 символов |
| `public_intro` | 20–2000 символов, известно игрокам |
| `gm_secret` | Необязательно, до 2000 символов, только Ведущему |
| `locations` | 1–20 `Location` |
| `characters` | 0–30 `WorldCharacter` |
| `factions` | 0–15 `Faction` |
| `history` | 0–100 `HistoryFact` |
| `scenarios` | 1–10 `Scenario` |

## Location

`id`: уникальный в locations slug 2–48; `name`: 2–80; `description`: 5–300; `secret`: до 500, необязательно. `x` и `y`: необязательные целые 5–95 для карты; если не заданы, сервер раскладывает значки. Секрет не попадает на карту.

## WorldCharacter

`id`: уникальный в characters slug 2–48; `name`: 2–80; `description`: 5–300; `secret`: до 500; `location_id`: необязательная ссылка на Location.id.

## Faction

`id`: уникальный в factions slug 2–48; `name`: 2–80; `description`: 5–300; `goal`: 5–300; `secret`: до 500.

## HistoryFact

`id`: уникальный в history slug 2–48; `text`: 5–400; `visibility`: `public` либо `gm`; `tags`: до 6 коротких поисковых слов 2–40 символов. Факты с `visibility=gm` видит только Ведущий.

## Scenario

`id`: уникальный в scenarios slug 2–48; `title`: 2–80; `location_id`: существующий Location.id; `npc_id`: необязательный существующий WorldCharacter.id; `opening_scene`: 20–800; `goal`: 10–300; `gm_secret`: до 800; `clues`: 0–8 строк до 200; `endings`: 1–6 строк до 200.

## Server storage

- `worlds.world_id`: первичный ключ, совпадает с `WorldPack.world_id`.
- `worlds.sha256`: хеш канонического JSON. Иной хеш при том же ID — конфликт.
- `worlds.world_json`: проверенный неизменный снимок, не выдаётся игрокам.
- `lobbies.world_id`: `default` для старых и встроенных комнат, иначе ссылка на worlds.
- `universe.entries[].world_id`: отсутствующее поле при чтении означает `default`.

## State and validation

Мир не меняется от игровых действий. Утверждённые итоги сцен добавляются отдельно в канон своего мира. Смена мира после создания комнаты не допускается. Ссылки сценария и персонажа проверяются до записи комнаты.
