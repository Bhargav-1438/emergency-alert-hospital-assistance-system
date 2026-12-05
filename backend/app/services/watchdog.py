"""Asyncio background watchdog for 60-second hospital response escalation."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models import ActorType, Case, CaseStatus
from app.services.dispatch_engine import escalate_or_decline_case
from app.services.ws_manager import ws_manager

logger = logging.getLogger(__name__)


async def escalate_timed_out_cases(
    db: AsyncSession,
    timeout_seconds: int | None = None,
) -> int:
    """Find HOSPITAL_NOTIFIED cases past timeout and escalate safely using FOR UPDATE SKIP LOCKED."""
    settings = get_settings()
    timeout = timeout_seconds or settings.HOSPITAL_ESCALATION_TIMEOUT_SECONDS
    cutoff = datetime.now(UTC) - timedelta(seconds=timeout)

    stmt = (
        select(Case)
        .where(
            Case.status == CaseStatus.HOSPITAL_NOTIFIED,
            Case.hospital_notified_at.is_not(None),
            Case.hospital_notified_at <= cutoff,
        )
        .with_for_update(skip_locked=True)
    )
    result = await db.execute(stmt)
    timed_out_cases = list(result.scalars().all())
    if not timed_out_cases:
        return 0

    all_ws_messages = []
    for case in timed_out_cases:
        updated_case, _next_hosp, ws_msgs = await escalate_or_decline_case(
            db,
            case,
            actor_type=ActorType.SYSTEM_WATCHDOG,
            actor_id=None,
            reason=f"{timeout}s response timeout",
            is_timeout=True,
        )
        all_ws_messages.append((updated_case.id, ws_msgs))

    await db.commit()

    for case_id, ws_msgs in all_ws_messages:
        for rooms, event_name, data in ws_msgs:
            await ws_manager.broadcast_to_rooms(rooms, event_name, case_id, data)

    return len(timed_out_cases)


async def watchdog_loop(stop_event: asyncio.Event, interval_seconds: float = 5.0) -> None:
    """Periodically check for timed-out hospital notifications until stop_event is set."""
    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                await escalate_timed_out_cases(db)
        except Exception:
            logger.exception("Watchdog tick failed")

        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
