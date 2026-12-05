"""WebSocket endpoint (/api/v1/ws) with JWT room auto-subscription."""

import asyncio
import contextlib
import uuid

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.security import decode_access_token
from app.models import Patient, User, UserRole
from app.services.ws_manager import ws_manager

router = APIRouter(tags=["websocket"])


async def _resolve_user_rooms(user_id: uuid.UUID) -> tuple[User | None, list[str]]:
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
        user = res.scalar_one_or_none()
        if user is None:
            return None, []

        rooms: list[str] = []
        if user.role == UserRole.PATIENT:
            pat_res = await db.execute(select(Patient.id).where(Patient.user_id == user.id))
            patient_id = pat_res.scalar_one_or_none()
            if patient_id is not None:
                rooms.append(f"patient:{patient_id}")
        elif user.role == UserRole.HOSPITAL and user.hospital_id is not None:
            rooms.append(f"hospital:{user.hospital_id}")
        elif user.role == UserRole.DRIVER:
            rooms.append(f"driver:{user.id}")
        elif user.role == UserRole.ADMIN:
            rooms.append("admin:all")

        return user, rooms


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str = Query(...),
) -> None:
    """Authenticate JWT and join authorized role-scoped WebSocket rooms."""
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user, rooms = await _resolve_user_rooms(user_id)
    if user is None or not rooms:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_manager.connect(websocket, rooms)

    async def _heartbeat() -> None:
        while True:
            await asyncio.sleep(25)
            await websocket.send_json({"event": "ping"})

    heartbeat_task = asyncio.create_task(_heartbeat())
    try:
        while True:
            # Keep connection alive and consume client pong/keepalive messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        heartbeat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat_task
        await ws_manager.disconnect(websocket, rooms)
