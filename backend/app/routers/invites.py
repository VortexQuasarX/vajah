from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.access import get_accessible_case
from app.auth import get_current_user
from app.database import get_db
from app.models import CaseInvite, User
from app.schemas import CaseInviteOut, DoctorInviteOut, DoctorOptionOut, InviteCreateRequest
from app.services import assignment_service as assign
from app.services.notifications import notify_doctor_invite

router = APIRouter(prefix="/api", tags=["invites"])


def _owner_view(inv: CaseInvite) -> CaseInviteOut:
    return CaseInviteOut(
        id=inv.id,
        case_id=inv.case_id,
        doctor_username=inv.doctor.username,
        doctor_name=inv.doctor.full_name,
        status=inv.status,
        source=inv.source,
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        responded_at=inv.responded_at,
    )


def _doctor_view(inv: CaseInvite) -> DoctorInviteOut:
    return DoctorInviteOut(
        id=inv.id,
        case_id=inv.case_id,
        invited_by_name=inv.inviter.full_name,
        age_years=inv.case.age_years,
        sex=inv.case.sex,
        status=inv.status,
        created_at=inv.created_at,
        expires_at=inv.expires_at,
    )


@router.get("/cases/{case_id}/doctors", response_model=List[DoctorOptionOut])
def list_doctor_options(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Doctors the owner can choose from, best match first (same district, recently active, least busy)."""
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    owner = db.query(User).filter(User.id == case.created_by).first()
    invited = {i.doctor_id: i.status for i in db.query(CaseInvite).filter(CaseInvite.case_id == case.id).all()}
    return [
        DoctorOptionOut(
            username=e["user"].username,
            full_name=e["user"].full_name,
            district=e["user"].district,
            same_district=e["same_district"],
            active=e["active"],
            open_cases=e["open_cases"],
            invite_status=invited.get(e["user"].id),
        )
        for e in assign.rank_doctors(db, owner.district if owner else None)
    ]


@router.post("/cases/{case_id}/invites", response_model=CaseInviteOut, status_code=status.HTTP_201_CREATED)
def invite_doctor(
    case_id: str,
    body: InviteCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    doctor = (
        db.query(User)
        .filter(User.username == body.doctor_username.strip().lower(), User.role == "doctor")
        .first()
    )
    if not doctor:
        raise HTTPException(status_code=404, detail="No doctor found with that username")
    inv = assign.issue_invite(db, case, doctor, invited_by=current_user.id, source="manual")
    db.commit()
    db.refresh(inv)
    notify_doctor_invite(doctor, case, inv)
    return _owner_view(inv)


@router.post("/cases/{case_id}/invites/auto", response_model=CaseInviteOut, status_code=status.HTTP_201_CREATED)
def auto_assign_doctor(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Let the app choose the best available doctor. If one is already assigned or invited, return that invite."""
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    existing = assign.active_invite_for_case(db, case.id)
    if existing:
        return _owner_view(existing)
    inv = assign.auto_assign(db, case, source="auto")
    if inv is None:
        raise HTTPException(status_code=409, detail="No doctor is available to assign right now")
    db.commit()
    db.refresh(inv)
    notify_doctor_invite(inv.doctor, case, inv)
    return _owner_view(inv)


@router.get("/cases/{case_id}/invites", response_model=List[CaseInviteOut])
def list_case_invites(
    case_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    assign.expire_overdue_invites(db)
    rows = db.query(CaseInvite).filter(CaseInvite.case_id == case.id).order_by(CaseInvite.created_at).all()
    return [_owner_view(r) for r in rows]


@router.delete("/cases/{case_id}/invites/{invite_id}", response_model=CaseInviteOut)
def revoke_invite(
    case_id: str,
    invite_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = get_accessible_case(db, case_id, current_user, allow_doctor=False)
    inv = db.query(CaseInvite).filter(CaseInvite.id == invite_id, CaseInvite.case_id == case.id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invite not found")
    inv.status = "revoked"
    inv.responded_at = assign.now_utc()
    db.commit()
    db.refresh(inv)
    return _owner_view(inv)


def _require_doctor(user: User) -> None:
    if user.role != "doctor":
        raise HTTPException(status_code=403, detail="Only doctors have case invitations")


@router.get("/invites", response_model=List[DoctorInviteOut])
def list_my_invites(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    _require_doctor(current_user)
    assign.expire_overdue_invites(db)
    rows = (
        db.query(CaseInvite)
        .filter(CaseInvite.doctor_id == current_user.id, CaseInvite.status == "pending")
        .order_by(CaseInvite.created_at.desc())
        .all()
    )
    return [_doctor_view(r) for r in rows]


def _respond(invite_id: str, new_status: str, db: Session, user: User) -> DoctorInviteOut:
    _require_doctor(user)
    assign.expire_overdue_invites(db)
    inv = db.query(CaseInvite).filter(CaseInvite.id == invite_id, CaseInvite.doctor_id == user.id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invite not found")
    if inv.status != "pending":
        raise HTTPException(status_code=409, detail=f"Invite is already {inv.status}")
    inv.status = new_status
    inv.responded_at = assign.now_utc()
    db.flush()
    new_inv = None
    if new_status == "declined":
        new_inv = assign.escalate_case(db, inv.case)
    db.commit()
    db.refresh(inv)
    if new_inv is not None:
        doc = db.query(User).filter(User.id == new_inv.doctor_id).first()
        notify_doctor_invite(doc, inv.case, new_inv)
    return _doctor_view(inv)


@router.post("/invites/{invite_id}/accept", response_model=DoctorInviteOut)
def accept_invite(invite_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return _respond(invite_id, "accepted", db, current_user)


@router.post("/invites/{invite_id}/decline", response_model=DoctorInviteOut)
def decline_invite(invite_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return _respond(invite_id, "declined", db, current_user)
