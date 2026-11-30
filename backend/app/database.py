from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    """Base ORM class for Vajah SQLite / PostgreSQL tables."""
    pass


def get_db():
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _table_columns(table_name: str) -> set[str]:
    inspector = inspect(engine)
    if not inspector.has_table(table_name):
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def init_db() -> None:
    """Create all tables if they do not exist and apply dialect-safe column migrations."""
    import app.models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    is_sqlite = engine.dialect.name == "sqlite"
    ts_type = "DATETIME" if is_sqlite else "TIMESTAMP"

    with engine.connect() as conn:
        case_cols = _table_columns("cases")
        if case_cols:
            if "language_code" not in case_cols:
                conn.execute(text("ALTER TABLE cases ADD COLUMN language_code VARCHAR DEFAULT 'ta-IN' NOT NULL"))
            if "shared_with_user_id" not in case_cols:
                conn.execute(text("ALTER TABLE cases ADD COLUMN shared_with_user_id VARCHAR"))
            if "call_step" not in case_cols:
                conn.execute(text("ALTER TABLE cases ADD COLUMN call_step VARCHAR"))
            consent_cols = {
                "consent_status": "VARCHAR DEFAULT 'pending' NOT NULL",
                "consent_method": "VARCHAR",
                "consent_given_at": ts_type,
                "consent_withdrawn_at": ts_type,
                "consent_text_version": "VARCHAR",
                "consent_text": "TEXT",
            }
            for col, ddl in consent_cols.items():
                if col not in case_cols:
                    conn.execute(text(f"ALTER TABLE cases ADD COLUMN {col} {ddl}"))
            conn.execute(text(
                "UPDATE cases SET consent_status='given', consent_method='legacy' "
                "WHERE consent_given=TRUE AND consent_status='pending'"
                if not is_sqlite
                else "UPDATE cases SET consent_status='given', consent_method='legacy' "
                     "WHERE consent_given=1 AND consent_status='pending'"
            ))

        sig_cols = _table_columns("cause_signatures")
        if sig_cols:
            if "answers_digest" not in sig_cols:
                conn.execute(text("ALTER TABLE cause_signatures ADD COLUMN answers_digest VARCHAR"))
            if "answers_snapshot" not in sig_cols:
                conn.execute(text("ALTER TABLE cause_signatures ADD COLUMN answers_snapshot TEXT"))

        ca_cols = _table_columns("cause_assessments")
        if ca_cols and "gemini_status" not in ca_cols:
            conn.execute(text("ALTER TABLE cause_assessments ADD COLUMN gemini_status VARCHAR DEFAULT 'ok' NOT NULL"))

        user_cols = _table_columns("users")
        if user_cols:
            if "email" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR"))
            if "professional_id" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN professional_id VARCHAR"))
            if "last_active_at" not in user_cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN last_active_at {ts_type}"))

        invite_cols = _table_columns("case_invites")
        if invite_cols:
            if "expires_at" not in invite_cols:
                conn.execute(text(f"ALTER TABLE case_invites ADD COLUMN expires_at {ts_type}"))
            if "source" not in invite_cols:
                conn.execute(text("ALTER TABLE case_invites ADD COLUMN source VARCHAR DEFAULT 'manual' NOT NULL"))

        conn.commit()
