import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
import logging
import shutil
import threading
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

import app.database as database_mod
from app.config import settings
from app.routers import auth, cases, claims, interview, invites
from app.seed import seed_default_users, seed_demo_cases
from app.services import elevenlabs_service
from app.services.assignment_service import expire_overdue_invites
from app.services.session_service import purge_old_sessions

logger = logging.getLogger(__name__)

_rl_lock = threading.Lock()
_rl_buckets: dict[str, list[float]] = defaultdict(list)


def _check_rate_limit(client_key: str, limit: int) -> int:
    """Return 0 if under per-minute cap, else Retry-After seconds (Redis or memory)."""
    url = settings.redis_url.strip()
    if url:
        try:
            import redis

            r = redis.Redis.from_url(url, socket_timeout=1.0, decode_responses=True)
            window_key = f"vajah:rl:{client_key}:{int(time.time() // 60)}"
            count = r.incr(window_key)
            if count == 1:
                r.expire(window_key, 65)
            return 60 if count > limit else 0
        except Exception:
            pass

    now = time.time()
    cutoff = now - 60.0
    with _rl_lock:
        recent = [t for t in _rl_buckets[client_key] if t > cutoff]
        if len(recent) >= limit:
            _rl_buckets[client_key] = recent
            return max(1, int(60.0 - (now - recent[0])) + 1)
        recent.append(now)
        _rl_buckets[client_key] = recent
    return 0


def reset_rate_limit_for_tests() -> None:
    with _rl_lock:
        _rl_buckets.clear()


def _sweep_overdue_invites() -> None:
    db = database_mod.SessionLocal()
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
    database_mod.init_db()
    db = database_mod.SessionLocal()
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


@app.middleware("http")
async def api_rate_limit_middleware(request: Request, call_next):
    limit = settings.api_rate_limit_per_minute
    if limit > 0 and request.url.path.startswith("/api/") and request.url.path != "/api/health":
        client_host = request.client.host if request.client else "unknown"
        retry_after = _check_rate_limit(client_host, limit)
        if retry_after > 0:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please slow down."},
                headers={"Retry-After": str(retry_after)},
            )
    return await call_next(request)


app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(interview.router)
app.include_router(claims.router)
app.include_router(invites.router)


@app.get("/api/health")
def health():
    db_ok = False
    try:
        with database_mod.engine.connect() as conn:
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
            "elevenlabs_voice": elevenlabs_service.is_configured(),
            "sarvam_voice": sarvam_ok,
            "gemini_nlu": gemini_ok,
            "whisper_fallback": bool(settings.openai_api_key),
            "openva_r": bool(shutil.which("Rscript")),
            "audio_storage": settings.audio_storage_backend.strip().lower() or "local",
            "notifications_configured": bool(settings.notify_webhook_url.strip() or settings.smtp_host.strip()),
        },
    }
