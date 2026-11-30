"""Notification hooks (webhook / SMTP) for doctor assignment & timeout escalation.

Deliberately excludes transcripts, deceased names, or medical details from external alerts.
"""
import logging
import smtplib
from email.message import EmailMessage
from typing import Optional

import httpx

from app.config import settings
from app.models import Case, CaseInvite, User

logger = logging.getLogger(__name__)


def notify_doctor_invite(doctor: Optional[User], case: Optional[Case], invite: CaseInvite) -> bool:
    """Deliver a non-PII alert when a doctor is invited or auto-escalated. Returns True if sent externally."""
    if doctor is None or case is None:
        return False

    sent = False
    payload = {
        "event": "doctor_invite",
        "invite_id": invite.id,
        "case_id": case.id,
        "source": invite.source,
        "doctor_username": doctor.username,
        "district": doctor.district,
        "age_years": case.age_years,
        "sex": case.sex,
        "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
    }

    webhook = settings.notify_webhook_url.strip()
    if webhook:
        try:
            resp = httpx.post(webhook, json=payload, timeout=3.0)
            resp.raise_for_status()
            sent = True
        except Exception as exc:
            logger.warning("Doctor invite webhook notification failed: %s", exc)

    smtp_host = settings.smtp_host.strip()
    if smtp_host and doctor.email:
        try:
            msg = EmailMessage()
            msg["Subject"] = f"Vajah case review invitation ({case.age_years}y {case.sex}, {doctor.district})"
            msg["From"] = settings.smtp_from_email or "noreply@vajah.local"
            msg["To"] = doctor.email
            deadline_txt = invite.expires_at.strftime("%Y-%m-%d %H:%M UTC") if invite.expires_at else "soon"
            msg.set_content(
                f"Hello Dr. {doctor.full_name},\n\n"
                f"You have a new Vajah verbal-autopsy review invite (source: {invite.source}).\n"
                f"Case ID: {case.id}\nPlease respond before {deadline_txt} in the Vajah dashboard.\n"
            )
            with smtplib.SMTP(smtp_host, settings.smtp_port, timeout=5.0) as client:
                if settings.smtp_username:
                    client.starttls()
                    client.login(settings.smtp_username, settings.smtp_password)
                client.send_message(msg)
            sent = True
        except Exception as exc:
            logger.warning("Doctor invite SMTP notification failed: %s", exc)

    if not sent:
        logger.info("Doctor invite queued (%s -> %s, source=%s)", case.id, doctor.username, invite.source)
    return sent
