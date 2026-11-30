from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    """Base ORM class for Vajah SQLite tables."""
    pass


def get_db():
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables if they do not exist and apply lightweight column migrations."""
    import app.models  # noqa: F401
    from sqlalchemy import text
    Base.metadata.create_all(bind=engine)
    if settings.database_url.startswith("sqlite"):
        with engine.connect() as conn:
            cols = [row[1] for row in conn.execute(text("PRAGMA table_info(cases)")).fetchall()]
            if "language_code" not in cols:
                conn.execute(text("ALTER TABLE cases ADD COLUMN language_code VARCHAR DEFAULT 'ta-IN' NOT NULL"))
            if "call_step" not in cols:
                conn.execute(text("ALTER TABLE cases ADD COLUMN call_step VARCHAR"))
            consent_cols = {
                "consent_status": "VARCHAR DEFAULT 'pending' NOT NULL",
                "consent_method": "VARCHAR",
                "consent_given_at": "DATETIME",
                "consent_withdrawn_at": "DATETIME",
                "consent_text_version": "VARCHAR",
                "consent_text": "TEXT",
            }
            for col, ddl in consent_cols.items():
                if col not in cols:
                    conn.execute(text(f"ALTER TABLE cases ADD COLUMN {col} {ddl}"))
            # cases created before explicit consent tracking: keep them as given, labelled 'legacy'
            conn.execute(text(
                "UPDATE cases SET consent_status='given', consent_method='legacy' "
                "WHERE consent_given=1 AND consent_status='pending'"
            ))
            sig_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(cause_signatures)")).fetchall()]
            if sig_cols and "answers_digest" not in sig_cols:
                conn.execute(text("ALTER TABLE cause_signatures ADD COLUMN answers_digest VARCHAR"))
            if sig_cols and "answers_snapshot" not in sig_cols:
                conn.execute(text("ALTER TABLE cause_signatures ADD COLUMN answers_snapshot TEXT"))
            ca_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(cause_assessments)")).fetchall()]
            if ca_cols and "gemini_status" not in ca_cols:
                conn.execute(text("ALTER TABLE cause_assessments ADD COLUMN gemini_status VARCHAR DEFAULT 'ok' NOT NULL"))
            user_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()]
            if "email" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR"))
            if "professional_id" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN professional_id VARCHAR"))
            if "last_active_at" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN last_active_at DATETIME"))
            invite_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(case_invites)")).fetchall()]
            if invite_cols and "expires_at" not in invite_cols:
                conn.execute(text("ALTER TABLE case_invites ADD COLUMN expires_at DATETIME"))
            if invite_cols and "source" not in invite_cols:
                conn.execute(text("ALTER TABLE case_invites ADD COLUMN source VARCHAR DEFAULT 'manual' NOT NULL"))
            conn.commit()
