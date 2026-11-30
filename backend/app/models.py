import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.crypto import EncryptedText
from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=_uuid)
    username = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)  # 'asha' | 'doctor'
    full_name = Column(String, nullable=False)
    district = Column(String, nullable=False, default="Rohtak")
    email = Column(String, nullable=True)
    last_active_at = Column(DateTime, nullable=True)
    professional_id = Column(String, nullable=True)  # NMC/SMC Reg No for Doctor, ASHA/ABHA Worker ID for Health Worker
    created_at = Column(DateTime, default=_utcnow)


class Case(Base):
    __tablename__ = "cases"

    id = Column(String, primary_key=True, default=_uuid)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    shared_with_user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    entry_mode = Column(String, nullable=False, default="asha")  # 'asha' | 'family'
    language_code = Column(String, nullable=False, default="ta-IN")  # 'ta-IN' | 'tanglish' | 'en-IN'
    deceased_name = Column(EncryptedText, nullable=True)
    age_years = Column(Integer, nullable=False)
    sex = Column(String, nullable=False)  # 'female' | 'male' | 'other'
    respondent_relation = Column(String, nullable=False, default="family_member")
    respondent_present_at_death = Column(Boolean, nullable=True)
    consent_given = Column(Boolean, nullable=False, default=False)  # True only while consent is in force
    consent_status = Column(String, nullable=False, default="pending")  # 'pending'|'given'|'declined'|'withdrawn'
    consent_method = Column(String, nullable=True)  # 'spoken' | 'typed' | 'seeded' | 'legacy'
    consent_given_at = Column(DateTime, nullable=True)
    consent_withdrawn_at = Column(DateTime, nullable=True)
    consent_text_version = Column(String, nullable=True)
    consent_text = Column(EncryptedText, nullable=True)  # the exact wording the family was shown/told
    consent_audio_path = Column(String, nullable=True)
    status = Column(String, nullable=False, default="in_progress")
    # Voice-call cases only: where the guided conversation is (see services/call_service.py). NULL = form-created case.
    call_step = Column(String, nullable=True)
    sensitivity_flag = Column(String, nullable=False, default="none")
    death_over_one_year = Column(Boolean, nullable=False, default=False)
    readback_summary_hi = Column(EncryptedText, nullable=True)
    readback_confirmed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    turns = relationship("InterviewTurn", back_populates="case", cascade="all, delete-orphan")
    who_answers = relationship("WhoAnswer", back_populates="case", cascade="all, delete-orphan")
    cause_assessment = relationship("CauseAssessment", back_populates="case", uselist=False, cascade="all, delete-orphan")
    benefit_claims = relationship("BenefitClaim", back_populates="case", cascade="all, delete-orphan")


class InterviewTurn(Base):
    __tablename__ = "interview_turns"

    id = Column(String, primary_key=True, default=_uuid)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    turn_index = Column(Integer, nullable=False)
    speaker = Column(String, nullable=False)  # 'vajah' | 'family'
    who_question_id = Column(String, nullable=True)
    prompt_text_hi = Column(Text, nullable=True)
    transcript_text = Column(EncryptedText, nullable=True)
    stt_provider = Column(String, nullable=True)  # 'sarvam' | 'whisper' | 'manual'
    audio_enc_path = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    is_unclear = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_utcnow)

    case = relationship("Case", back_populates="turns")


class WhoAnswer(Base):
    __tablename__ = "who_answers"
    __table_args__ = (UniqueConstraint("case_id", "who_question_id", name="uq_case_who_q"),)

    id = Column(String, primary_key=True, default=_uuid)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    who_question_id = Column(String, nullable=False)
    question_label = Column(String, nullable=False)
    raw_value = Column(EncryptedText, nullable=True)
    normalized_value = Column(String, nullable=True)  # 'Y' | 'N' | 'DK' | duration/text
    confidence = Column(Float, nullable=False, default=0.0)
    followup_count = Column(Integer, nullable=False, default=0)
    evidence_turn_id = Column(String, ForeignKey("interview_turns.id"), nullable=True)
    status = Column(String, nullable=False, default="pending")  # 'pending' | 'answered' | 'skipped'
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    case = relationship("Case", back_populates="who_answers")


class CauseAssessment(Base):
    __tablename__ = "cause_assessments"

    id = Column(String, primary_key=True, default=_uuid)
    case_id = Column(String, ForeignKey("cases.id"), unique=True, nullable=False)
    interva_top3_json = Column(Text, nullable=False, default="[]")
    gemini_top3_json = Column(Text, nullable=False, default="[]")
    evidence_lines_json = Column(EncryptedText, nullable=False, default="[]")
    disagreement_flag = Column(Boolean, nullable=False, default=False)
    engine_mode = Column(String, nullable=False, default="fallback")
    gemini_status = Column(String, nullable=False, default="ok")  # ok | no_suggestion | unavailable | skipped
    final_cause = Column(String, nullable=True)
    final_icd10 = Column(String, nullable=True)
    doctor_override_note = Column(Text, nullable=True)
    signed_by = Column(String, ForeignKey("users.id"), nullable=True)
    signed_at = Column(DateTime, nullable=True)

    case = relationship("Case", back_populates="cause_assessment")


class BenefitClaim(Base):
    __tablename__ = "benefit_claims"

    id = Column(String, primary_key=True, default=_uuid)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    scheme_code = Column(String, nullable=False)  # 'NFBS' | 'PMJJBY' | 'PMSBY' | 'WIDOW_PENSION'
    scheme_name = Column(String, nullable=False)
    amount_inr = Column(Integer, nullable=False, default=0)
    eligibility_status = Column(String, nullable=False, default="needs_verification")
    eligibility_reason = Column(Text, nullable=True)
    prefilled_form_json = Column(EncryptedText, nullable=False, default="{}")
    required_docs_json = Column(Text, nullable=False, default="[]")
    claim_status = Column(String, nullable=False, default="drafted")  # 'drafted' | 'submitted' | 'paid'
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    case = relationship("Case", back_populates="benefit_claims")


class CaseInvite(Base):
    """A case owner's invitation for a specific doctor to review/sign one case."""

    __tablename__ = "case_invites"
    __table_args__ = (UniqueConstraint("case_id", "doctor_id", name="uq_case_doctor_invite"),)

    id = Column(String, primary_key=True, default=_uuid)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    doctor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    invited_by = Column(String, ForeignKey("users.id"), nullable=False)
    status = Column(String, nullable=False, default="pending")  # 'pending' | 'accepted' | 'declined' | 'revoked' | 'expired'
    created_at = Column(DateTime, default=_utcnow)
    responded_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    source = Column(String, nullable=False, default="manual")  # 'manual' | 'auto' | 'escalation'

    doctor = relationship("User", foreign_keys=[doctor_id])
    inviter = relationship("User", foreign_keys=[invited_by])
    case = relationship("Case")


class CauseSignature(Base):
    """Append-only history of every signature and amendment of a case's cause of death."""

    __tablename__ = "cause_signatures"
    __table_args__ = (UniqueConstraint("case_id", "version", name="uq_case_signature_version"),)

    id = Column(String, primary_key=True, default=_uuid)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False)  # 1 = original signature, 2+ = amendments
    action = Column(String, nullable=False)  # 'sign' | 'amend'
    final_cause = Column(String, nullable=False)
    final_icd10 = Column(String, nullable=False)
    doctor_override_note = Column(Text, nullable=True)
    amendment_reason = Column(Text, nullable=True)
    answers_digest = Column(String, nullable=True)  # sha256 of the WHO answers as the doctor saw them
    answers_snapshot = Column(EncryptedText, nullable=True)  # the same answers, so a change can be examined
    signed_by = Column(String, ForeignKey("users.id"), nullable=False)
    signed_at = Column(DateTime, default=_utcnow, nullable=False)

    signer = relationship("User", foreign_keys=[signed_by])


class AuthSession(Base):
    """One signed-in browser session. Access tokens are only valid while their session is active."""

    __tablename__ = "auth_sessions"

    id = Column(String, primary_key=True, default=_uuid)  # carried in the access token as 'sid'
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    refresh_hash = Column(String, nullable=False, index=True)  # sha256 of the current refresh token
    prev_refresh_hash = Column(String, nullable=True, index=True)  # the one before, to spot token reuse
    rotated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    last_used_at = Column(DateTime, default=_utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)  # absolute limit; sliding use never extends it
    revoked_at = Column(DateTime, nullable=True)
    revoked_reason = Column(String, nullable=True)
    ip = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)

    user = relationship("User", foreign_keys=[user_id])


class LoginFailEvent(Base):
    """Shared failed-login window across multi-replica deployments."""

    __tablename__ = "login_fail_events"

    id = Column(String, primary_key=True, default=_uuid)
    username = Column(String, nullable=False, index=True)
    client_ip = Column(String, nullable=False, index=True)
    failed_at = Column(Float, nullable=False, index=True)
