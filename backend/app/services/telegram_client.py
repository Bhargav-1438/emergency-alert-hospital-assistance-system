"""Non-blocking Telegram Bot API notifier for emergency contacts and hospital group."""

import logging
from dataclasses import dataclass

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TelegramDeliveryResult:
    chat_id: str
    status: str  # "DELIVERED" | "DRY_RUN" | "FAILED"
    detail: str | None = None


async def send_telegram_message(chat_id: str, text: str) -> TelegramDeliveryResult:
    """Send a single Telegram message, distinguishing dry-run, delivery, and failure."""
    settings = get_settings()
    token = settings.TELEGRAM_BOT_TOKEN.strip()
    if settings.TELEGRAM_DRY_RUN or not token:
        logger.info("Telegram dry-run (not delivered): chat_id=%s", chat_id)
        return TelegramDeliveryResult(
            chat_id=chat_id,
            status="DRY_RUN",
            detail="TELEGRAM_DRY_RUN enabled or TELEGRAM_BOT_TOKEN not configured",
        )

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(url, json={"chat_id": chat_id, "text": text})
            resp.raise_for_status()
            body = resp.json()
            if body.get("ok") is True:
                return TelegramDeliveryResult(chat_id=chat_id, status="DELIVERED")
            return TelegramDeliveryResult(
                chat_id=chat_id,
                status="FAILED",
                detail=str(body.get("description", "Telegram API returned ok=false")),
            )
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Telegram notification failed for chat_id=%s: %s", chat_id, exc)
        return TelegramDeliveryResult(chat_id=chat_id, status="FAILED", detail=str(exc))


async def notify_emergency_contacts_and_hospital(
    *,
    case_code: str,
    patient_name: str,
    hospital_name: str,
    incident_lat: float,
    incident_lng: float,
    contact_chat_ids: list[str],
    is_simulated_hospital: bool = True,
) -> list[TelegramDeliveryResult]:
    """Notify all configured Telegram emergency contacts and optional hospital group."""
    settings = get_settings()
    sim_tag = " [SIMULATED]" if is_simulated_hospital else ""
    msg = (
        f"CSP EMERGENCY ALERT ({case_code})\n"
        f"Patient: {patient_name}\n"
        f"Accepted Hospital: {hospital_name}{sim_tag}\n"
        f"Location: https://maps.google.com/?q={incident_lat:.5f},{incident_lng:.5f}"
    )

    targets = list(dict.fromkeys(cid.strip() for cid in contact_chat_ids if cid and cid.strip()))
    group_id = settings.TELEGRAM_HOSPITAL_CHAT_ID.strip()
    if group_id and group_id not in targets:
        targets.append(group_id)

    results: list[TelegramDeliveryResult] = []
    for chat_id in targets:
        results.append(await send_telegram_message(chat_id, msg))
    return results
