import asyncio
import logging
import shutil
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.routers import auth, cases, claims, interview, invites
from app.seed import seed_default_users, seed_demo_cases
from app.services.assignment_service import expire_overdue_invites
from app.services.session_service import purge_old_sessions

logger = logging.getLogger(__name__)


def _sweep_overdue_invites() -> None:
    import app.main as _self  # resolved lazily so tests can swap SessionLocal

    db = _self.SessionLocal()
    try:
        expire_overdue_invites(db)
        purge_old_sessions(db)
    finally:
        db.close()


async def _invite_sweeper() -> None:
    """Periodically pass overdue doctor invites on to the next best doctor."""
    while True:
        await asyncio.sleep(settings.invite_sweep_seconds)
        try:
            await asyncio.to_thread(_sweep_overdue_invites)
        except Exception:  # keep the loop alive
            logger.exception("Invite sweep failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        if settings.seed_demo_data:
            logger.warning(
                "Demo accounts with publicly known passwords are enabled (SEED_DEMO_DATA). "
                "Set SEED_DEMO_DATA=false for any real deployment."
            )
            seed_default_users(db)
            seed_demo_cases(db)
    finally:
        db.close()
    sweeper = asyncio.create_task(_invite_sweeper())
    try:
        yield
    finally:
        sweeper.cancel()


app = FastAPI(
    title="Vajah API",
    description="Gentle Tamil, Tanglish, and English voice agent for WHO Verbal Autopsy & Death Benefits",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(interview.router)
app.include_router(claims.router)
app.include_router(invites.router)


@app.get("/api/health")
def health():
    db_ok = False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    sarvam_ok = bool(settings.sarvam_api_key and not settings.sarvam_api_key.startswith("your_"))
    gemini_ok = bool(settings.gemini_api_key and not settings.gemini_api_key.startswith("your_"))
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "vajah-backend",
        "version": "1.0.0",
        "database": "ok" if db_ok else "error",
        "capabilities": {
            "sarvam_voice": sarvam_ok,
            "gemini_nlu": gemini_ok,
            "whisper_fallback": bool(settings.openai_api_key),
            "openva_r": bool(shutil.which("Rscript")),
        },
    }
