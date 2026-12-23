# Этап 0 — спецификация MVP «Сказогрань»

## Цель вертикального среза

Хост одной командой запускает локальный сервер, создаёт комнату и приглашает игроков по ссылке или коду. Игрок проходит ожидание одобрения, создаёт персонажа первого уровня и участвует в текстовой сцене. Сервер остаётся единственным источником истины: проверяет очередь, выполняет броски, сохраняет append-only события и рассылает только разрешённые данные. Без ключей доступен честно обозначенный mock-Ведущий; OpenAI-compatible сервис подключается через переменные окружения.

## Границы этапа

Включены: lobby lifecycle, host/player auth, waiting room, reconnect token, character builder, campaign draft, start/pause, turn queue, idempotent actions, server RNG, filtered event feed, WebSocket refresh, SQLite persistence, responsive RU UI, browser speech synthesis, health check, security headers and rate limits.

Следующие этапы: полный data-driven SRD 5.1 набор; подробная state machine боя; Campaign Bible editor и AI architect; layered memory/FTS5; tunnel manager; Piper/cloud TTS queue; host provider UI; snapshots/rollback; faction simulation.

## Основные состояния

- Lobby: `waiting -> ready -> active -> paused -> finished`.
- Player: `pending -> approved -> ready`; `kicked` является терминальным.
- Action: принимается только от approved/ready игрока, только в active lobby и только в его ход. `idempotency_key` защищает от повторного применения.
- Stop word: немедленно ставит lobby на паузу и создаёт публичное safety-событие без отправки текста модели.

## Доверительные границы

Клиент отправляет только намерение. Токены хранятся хешированными; host/player scopes различаются. Секреты кампании доступны только host scope. Публичный join раскрывает лишь имя комнаты и вместимость. Административные маршруты требуют host token и loopback request. Все сообщения ограничены по размеру.

## Критерии готовности этапа

1. Backend tests покрывают создание/вход/одобрение/персонажа/старт/action/idempotency/stop word/auth filtering.
2. Frontend успешно проходит TypeScript/Vite production build.
3. Приложение работает с нуля в mock-режиме без API-ключа.
4. README содержит воспроизводимый запуск и честный перечень ограничений.

