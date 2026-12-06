"""WebSocket endpoint (/api/v1/ws) with first-message JWT authentication."""

import asyncio
import contextlib
import uuid

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.security import decode_access_token
from app.models import Patient, User, UserRole
from app.services.ws_manager import ws_manager

router = APIRouter(tags=["websocket"])

WS_AUTH_TIMEOUT_SECONDS = 5.0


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


async def _close_policy_violation(websocket: WebSocket) -> None:
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Accept WS, authenticate via first JSON frame within 5s, and join authorized rooms."""
    await ws_manager.accept(websocket)

    try:
        auth_msg = await asyncio.wait_for(
            websocket.receive_json(),
            timeout=WS_AUTH_TIMEOUT_SECONDS,
        )
    except (TimeoutError, WebSocketDisconnect, ValueError, RuntimeError):
        await _close_policy_violation(websocket)
        return

    if (
        not isinstance(auth_msg, dict)
        or auth_msg.get("type") != "auth"
        or not isinstance(auth_msg.get("token"), str)
        or not auth_msg["token"].strip()
    ):
        await _close_policy_violation(websocket)
        return

    try:
        payload = decode_access_token(auth_msg["token"])
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        await _close_policy_violation(websocket)
        return

    user, rooms = await _resolve_user_rooms(user_id)
    if user is None or not rooms:
        await _close_policy_violation(websocket)
        return

    await ws_manager.join_rooms(websocket, rooms)
    await websocket.send_json({"event": "auth.ok"})

    async def _heartbeat() -> None:
        while True:
            await asyncio.sleep(25)
            await websocket.send_json({"event": "ping"})

    heartbeat_task = asyncio.create_task(_heartbeat())
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        heartbeat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat_task
        await ws_manager.disconnect(websocket, rooms)
