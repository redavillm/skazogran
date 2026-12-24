# Tasks: Пользовательский JSON мира

**Input**: [spec.md](./spec.md), [plan.md](./plan.md), [data-model.md](./data-model.md), [contracts/world-pack.md](./contracts/world-pack.md)

## Phase 1: Setup

- [X] T001 Проверить текущее создание комнаты, старт кампании и канон в `backend/skazogran/main.py`, `backend/skazogran/services/campaign.py`, `backend/skazogran/services/memory.py`; не менять встроенный путь.

## Phase 2: Foundational

- [X] T002 Реализовать схему `WorldPack` в `backend/skazogran/services/worlds.py` по `data-model.md`: `WorldPack.schema_version`, `WorldPack.world_id`, `WorldPack.title`, `WorldPack.public_intro`, `WorldPack.gm_secret`, `WorldPack.locations`, `WorldPack.characters`, `WorldPack.factions`, `WorldPack.history`, `WorldPack.scenarios`; `Location.id`, `Location.name`, `Location.description`, `Location.secret`, `Location.x`, `Location.y`; `WorldCharacter.id`, `WorldCharacter.name`, `WorldCharacter.description`, `WorldCharacter.secret`, `WorldCharacter.location_id`; `Faction.id`, `Faction.name`, `Faction.description`, `Faction.goal`, `Faction.secret`; `HistoryFact.id`, `HistoryFact.text`, `HistoryFact.visibility`, `HistoryFact.tags`; `Scenario.id`, `Scenario.title`, `Scenario.location_id`, `Scenario.npc_id`, `Scenario.opening_scene`, `Scenario.goal`, `Scenario.gm_secret`, `Scenario.clues`, `Scenario.endings`.
- [X] T003 Добавить `worlds.world_id`, `worlds.sha256`, `worlds.world_json` и миграцию `lobbies.world_id` в `backend/skazogran/db.py` по `data-model.md`; проверить старую SQLite базу.
- [X] T004 Реализовать безопасное чтение `data/worlds/<world_id>.json`, лимит размера, проверку имени и иммутабельный реестр в `backend/skazogran/services/worlds.py` по `data-model.md`.

## Phase 3: User Story 1 — загрузить мир при создании (P1)

**Independent test**: загрузить пример через форму, создать комнату, начать в mock-режиме, увидеть только данные примера и не раскрыть секреты.

- [X] T005 [US1] Добавить `world_pack` в `LobbyCreate` и проверку конфликтующих источников в `backend/skazogran/models.py` по `contracts/world-pack.md`.
- [X] T006 [US1] Сохранять проверенный пакет и `lobbies.world_id` при POST `/api/lobbies` в `backend/skazogran/main.py`; возвращать `world_id` и `world_title` без секретов.
- [X] T007 [US1] Построить пользовательскую кампанию из сценария, мест, NPC и фракций в `backend/skazogran/services/campaign.py`; оставить прежнюю ветку без пакета.
- [X] T008 [US1] Сделать вводную, открытия и карту из пользовательского мира в `backend/skazogran/main.py`, не подмешивая встроенные имена.
- [X] T009 [US1] Добавить загрузку JSON в форме создания кампании и понятные ошибки в `frontend/src/App.tsx`, `frontend/src/api.ts`, `frontend/src/types.ts`.
- [X] T010 [US1] Добавить ASGI-проверки файла, сценария и отсутствия секретов в публичном API в `tests/test_world_packs.py`.

## Phase 4: User Story 2 — выбрать мир из папки (P2)

**Independent test**: положить валидный файл в `data/worlds/`, выбрать его из списка и начать кампанию.

- [X] T011 [US2] Добавить `world_id` к `LobbyCreate`, чтение файла и GET `/api/worlds` в `backend/skazogran/main.py` по `contracts/world-pack.md`.
- [X] T012 [US2] Добавить список доступных миров и выбор папочного файла в `frontend/src/App.tsx`, `frontend/src/api.ts`; показывать только публичное название.
- [X] T013 [US2] Проверить повторную валидацию файла, конфликт одинаковых ID и различного содержимого, недопустимое имя файла в `tests/test_world_packs.py`.

## Phase 5: User Story 3 — разделение и совместимость (P3)

**Independent test**: факт из мира A не виден миру B, а старая комната и новый запуск без файла используют встроенный мир.

- [X] T014 [US3] Добавить выборку не более шести записей мира и изоляцию `universe.entries[].world_id` в `backend/skazogran/services/memory.py` и вызовах `backend/skazogran/main.py` по `data-model.md`.
- [X] T015 [US3] Добавить фильтрацию хостовой памяти, запись world_id при утверждении сцены и поддержку старых записей без ID в `backend/skazogran/main.py`.
- [X] T016 [US3] Проверить контекст модели, раздельный канон и прежний mock-путь в `tests/test_world_packs.py` и существующих тестах.

## Phase 6: Documentation and validation

- [X] T017 Создать оригинальный `examples/worlds/ash_harbor.json` и русскую инструкцию `docs/WORLD_PACK_RU.md` с командами проверки, схемой, секретами и двумя способами выбора.
- [X] T018 Обновить `README.md` и `docs/limitations.md` в границах функции; не переписывать MVP-спецификацию.
- [X] T019 Пройти сценарий `specs/001-import-world-pack/quickstart.md`, `pytest -q`, `npm --prefix frontend run build` и просмотреть diff кода вместе с документами.

## Dependencies

T001 → T002–T004 → US1 (T005–T010) → US2 (T011–T013) → US3 (T014–T016) → T017–T019. Внутри истории изменения общих файлов выполняются последовательно.

## Implementation Strategy

Сначала проверенный JSON через создание комнаты, затем локальный список папки, затем изоляция канона и документация. Новый файл мира остаётся неизменной основой; развивающиеся события живут в существующем журнале и утверждённой памяти.
