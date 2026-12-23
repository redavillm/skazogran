from __future__ import annotations

from collections import defaultdict

from fastapi import WebSocket


class ConnectionHub:
    def __init__(self) -> None:
        self.connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, lobby_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections[lobby_id].add(websocket)

    def disconnect(self, lobby_id: str, websocket: WebSocket) -> None:
        self.connections[lobby_id].discard(websocket)
        if not self.connections[lobby_id]:
            self.connections.pop(lobby_id, None)

    async def publish(self, lobby_id: str, event_id: int) -> None:
        dead: list[WebSocket] = []
        for websocket in list(self.connections.get(lobby_id, set())):
            try:
                await websocket.send_json({"type": "events_available", "event_id": event_id})
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(lobby_id, websocket)

