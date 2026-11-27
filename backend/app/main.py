import shutil
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal, engine, init_db
from app.routers import auth, cases, claims, interview
from app.seed import seed_default_users, seed_demo_cases


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_default_users(db)
        seed_demo_cases(db)
    finally:
        db.close()
    yield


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
