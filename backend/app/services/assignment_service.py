"""Doctor discovery, ranking, auto-assignment and timeout hand-over for case invites."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Case, CaseInvite, User

logger = logging.getLogger(__name__)

ACTIVE_STATES = ("pending", "accepted")


def now_utc() -> datetime:
    """Naive UTC 'now' (SQLite returns naive datetimes, so compare naive to naive)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _norm(text: Optional[str]) -> str:
    return (text or "").strip().lower()


def same_district(a: Optional[str], b: Optional[str]) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    return na == nb or na in nb or nb in na


def is_active(doctor: User, now: Optional[datetime] = None) -> bool:
    if doctor.last_active_at is None:
        return False
    now = now or now_utc()
    return now - doctor.last_active_at <= timedelta(hours=settings.doctor_active_window_hours)


def open_case_counts(db: Session) -> Dict[str, int]:
    """Doctor id -> number of unsigned cases they hold (pending or accepted)."""
    rows = (
        db.query(CaseInvite.doctor_id, CaseInvite.id)
        .join(Case, Case.id == CaseInvite.case_id)
        .filter(CaseInvite.status.in_(ACTIVE_STATES), Case.status != "signed")
        .all()
    )
    counts: Dict[str, int] = {}
    for doctor_id, _ in rows:
        counts[doctor_id] = counts.get(doctor_id, 0) + 1
    return counts


def rank_doctors(db: Session, district: Optional[str], now: Optional[datetime] = None) -> List[dict]:
    """
    All doctors, best first: same district, then recently active, then fewest open cases,
    then most recently seen. Each entry carries the facts used so the UI can show them.
    """
    now = now or now_utc()
    counts = open_case_counts(db)
    entries = []
    for d in db.query(User).filter(User.role == "doctor").all():
        entries.append(
            {
                "user": d,
                "same_district": same_district(d.district, district),
                "active": is_active(d, now),
                "open_cases": counts.get(d.id, 0),
            }
        )
    entries.sort(
        key=lambda e: (
            not e["same_district"],
            not e["active"],
            e["open_cases"],
            -(e["user"].last_active_at.timestamp() if e["user"].last_active_at else 0),
            e["user"].username,
        )
    )
    return entries


def _previously_invited(db: Session, case_id: str) -> Set[str]:
    return {r[0] for r in db.query(CaseInvite.doctor_id).filter(CaseInvite.case_id == case_id).all()}


def issue_invite(db: Session, case: Case, doctor: User, invited_by: str, source: str) -> CaseInvite:
    """Create (or re-open) an invite with a response deadline. Returns an existing active invite unchanged."""
    now = now_utc()
    deadline = now + timedelta(hours=settings.invite_response_hours)
    inv = db.query(CaseInvite).filter(CaseInvite.case_id == case.id, CaseInvite.doctor_id == doctor.id).first()
    if inv and inv.status in ACTIVE_STATES:
        return inv
    if inv:
        inv.status = "pending"
        inv.invited_by = invited_by
        inv.responded_at = None
        inv.created_at = now
        inv.expires_at = deadline
        inv.source = source
    else:
        inv = CaseInvite(
            case_id=case.id,
            doctor_id=doctor.id,
            invited_by=invited_by,
            status="pending",
            created_at=now,
            expires_at=deadline,
            source=source,
        )
        db.add(inv)
    db.flush()
    return inv


def active_invite_for_case(db: Session, case_id: str) -> Optional[CaseInvite]:
    return (
        db.query(CaseInvite)
        .filter(CaseInvite.case_id == case_id, CaseInvite.status.in_(ACTIVE_STATES))
        .order_by(CaseInvite.created_at.desc())
        .first()
    )


def pick_best_doctor(db: Session, case: Case) -> Optional[User]:
    """Best doctor for this case who has not already been asked about it."""
    owner = db.query(User).filter(User.id == case.created_by).first()
    district = owner.district if owner else None
    skip = _previously_invited(db, case.id)
    for entry in rank_doctors(db, district):
        if entry["user"].id not in skip:
            return entry["user"]
    return None


def auto_assign(db: Session, case: Case, source: str = "auto") -> Optional[CaseInvite]:
    doctor = pick_best_doctor(db, case)
    if doctor is None:
        return None
    return issue_invite(db, case, doctor, invited_by=case.created_by, source=source)


def escalate_case(db: Session, case: Case) -> Optional[CaseInvite]:
    """
    Hand a case to the next best doctor after a decline or timeout. Does nothing if the case already
    has a pending/accepted invite, is signed, or has used up its automatic hand-overs.
    """
    if case.status == "signed" or active_invite_for_case(db, case.id):
        return None
    handovers = db.query(CaseInvite).filter(CaseInvite.case_id == case.id).count()
    if handovers >= settings.invite_max_escalations:
        logger.warning("Case %s used all %s automatic doctor assignments", case.id, handovers)
        return None
    return auto_assign(db, case, source="escalation")


def expire_overdue_invites(db: Session, now: Optional[datetime] = None) -> int:
    """Expire pending invites past their deadline and pass each case on. Returns how many expired."""
    now = now or now_utc()
    overdue = (
        db.query(CaseInvite)
        .filter(CaseInvite.status == "pending", CaseInvite.expires_at.isnot(None), CaseInvite.expires_at <= now)
        .all()
    )
    for inv in overdue:
        inv.status = "expired"
        inv.responded_at = now
    db.flush()
    escalated: List[tuple[Optional[User], Case, CaseInvite]] = []
    for inv in overdue:
        case = db.query(Case).filter(Case.id == inv.case_id).first()
        if case:
            new_inv = escalate_case(db, case)
            if new_inv is not None:
                doc = db.query(User).filter(User.id == new_inv.doctor_id).first()
                escalated.append((doc, case, new_inv))
    db.commit()
    if escalated:
        from app.services.notifications import notify_doctor_invite

        for doc, case, new_inv in escalated:
            notify_doctor_invite(doc, case, new_inv)
    return len(overdue)
