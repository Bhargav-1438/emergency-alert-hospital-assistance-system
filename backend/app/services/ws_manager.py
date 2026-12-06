"""In-process WebSocket connection manager (no Redis for prototype)."""

import asyncio
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect


class ConnectionManager:
    """Manages role-scoped WebSocket rooms in-process."""

    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def accept(self, websocket: WebSocket) -> None:
        """Accept the WebSocket upgrade before authentication."""
        await websocket.accept()

    async def join_rooms(self, websocket: WebSocket, rooms: list[str]) -> None:
        """Register an authenticated socket in its authorized rooms."""
        async with self._lock:
            for room in rooms:
                self._rooms[room].add(websocket)

    async def connect(self, websocket: WebSocket, rooms: list[str]) -> None:
        await self.accept(websocket)
        await self.join_rooms(websocket, rooms)

    async def disconnect(self, websocket: WebSocket, rooms: list[str]) -> None:
        async with self._lock:
            for room in rooms:
                sockets = self._rooms.get(room)
                if sockets is not None:
                    sockets.discard(websocket)
                    if not sockets:
                        self._rooms.pop(room, None)

    async def broadcast_to_rooms(
        self,
        rooms: list[str],
        event: str,
        case_id: uuid.UUID | str | None,
        data: dict[str, Any],
    ) -> int:
        """Broadcast a standard WS envelope to all unique sockets in the target rooms."""
        payload = {
            "event": event,
            "timestamp": datetime.now(UTC).isoformat(),
            "case_id": str(case_id) if case_id is not None else None,
            "data": data,
        }
        async with self._lock:
            targets: set[WebSocket] = set()
            for room in rooms:
                targets.update(self._rooms.get(room, set()))

        sent_count = 0
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
                sent_count += 1
            except (WebSocketDisconnect, RuntimeError, OSError):
                stale.append(ws)

        if stale:
            async with self._lock:
                for ws in stale:
                    for sockets in self._rooms.values():
                        sockets.discard(ws)
        return sent_count


ws_manager = ConnectionManager()
