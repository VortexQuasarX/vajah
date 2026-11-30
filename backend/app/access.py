from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Query, Session

from app.models import Case, CaseInvite, User


def _accepted_case_ids(db: Session, doctor_id: str):
    return db.query(CaseInvite.case_id).filter(
        CaseInvite.doctor_id == doctor_id, CaseInvite.status == "accepted"
    )


def doctor_is_assigned(db: Session, case_id: str, user: User) -> bool:
    return (
        user.role == "doctor"
        and db.query(CaseInvite)
        .filter(
            CaseInvite.case_id == case_id,
            CaseInvite.doctor_id == user.id,
            CaseInvite.status == "accepted",
        )
        .first()
        is not None
    )


def visible_cases_query(db: Session, user: User) -> Query:
    """Cases this user may see: created, handed off to them, or (for doctors) accepted invite."""
    q = db.query(Case)
    if user.role == "doctor":
        return q.filter(
            (Case.created_by == user.id)
            | (Case.shared_with_user_id == user.id)
            | (Case.id.in_(_accepted_case_ids(db, user.id)))
        )
    return q.filter((Case.created_by == user.id) | (Case.shared_with_user_id == user.id))


def get_accessible_case(
    db: Session,
    case_id: str,
    user: User,
    *,
    allow_doctor: bool = False,
    allow_shared: bool = False,
) -> Case:
    """
    Load a case the user is allowed to act on, or raise 404.

    Owners always have access. Shared health workers/family helpers have access where
    allow_shared=True. Doctors have access where allow_doctor=True AND they accepted
    an invite for this specific case. 404 is returned for both missing and unauthorized.
    """
    case: Optional[Case] = db.query(Case).filter(Case.id == case_id).first()
    if case is not None:
        if case.created_by == user.id:
            return case
        if allow_shared and case.shared_with_user_id == user.id:
            return case
        if allow_doctor and doctor_is_assigned(db, case.id, user):
            return case
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")


def ensure_consent_active(case: Case) -> None:
    """Refuse to process a case whose family declined or withdrew consent."""
    if case.consent_status in {"declined", "withdrawn"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Consent was {case.consent_status} for this case, so it can no longer be processed",
        )


def ensure_answers_editable(case: Case) -> None:
    """Once a doctor has signed, the recorded answers (and the case status) are frozen."""
    if case.status == "signed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This case has been signed by a doctor, so the recorded answers can no longer be changed. "
            "If something is wrong, ask the doctor to amend the cause of death.",
        )
