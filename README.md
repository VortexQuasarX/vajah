# Vajah · வஜா

[![CI](https://github.com/VortexQuasarX/vajah/actions/workflows/ci.yml/badge.svg)](https://github.com/VortexQuasarX/vajah/actions/workflows/ci.yml)
[![Docker publish](https://github.com/VortexQuasarX/vajah/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/VortexQuasarX/vajah/actions/workflows/docker-publish.yml)

**One gentle conversation gives a grieving family answers—and the government support they are owed.**

Vajah is a multilingual (Tamil, Tanglish, and English), mobile-first voice and PWA web application for community health workers (`asha`), grieving families (`user`), and reviewing physicians (`doctor`) across India.

---

## What Vajah Does

1. **Gentle Condolence & Spoken Consent**
   - Opens with culturally sensitive condolences in Tamil, Tanglish, or English, explains rights clearly, captures explicit spoken or typed consent with versioned wording, and allows stopping/withdrawing consent at any point (automatically purging audio and blocking further processing; unsigned cases can also be erased via `DELETE /api/cases/{id}`).
2. **Hands-Free Voice Call & WHO 2022 Verbal Autopsy Interview**
   - Supports both a **phone-call-style guided Voice Call (`/call`, `POST /api/cases/call`)**—where Vajah speaks first, pauses on ~2.2s silence, and completes intake, health questions, spoken summary, and doctor assignment—and the standard form flow (`/cases/new`) with skip logic, single-breath multi-symptom extraction, encrypted browser IndexedDB offline queuing, and PWA shell caching.
3. **Read-Back & Family ↔ Health Worker Handoff**
   - Generates a plain-language summary for voice or text correction and confirmation, and supports controlled **Family ↔ Health Worker (`asha`) case handoff** (`POST /api/cases/{id}/share` / `DELETE /api/cases/{id}/share`) so a local health worker can help assess benefits while consent withdrawal and erasure remain strictly owner-only.
4. **Doctor Discovery, Escalation & Cause Card**
   - Ranks and assigns doctors by district match, recent activity, and open caseload, automatically escalating unanswered invites after configurable timeouts and sending optional non-PII **webhook or SMTP email notifications**.
   - Produces a **Doctor's Cause Card** comparing **openVA (`InterVA5`)** and **Gemini** top-3 cause suggestions, ICD-10 codes, transcript evidence quotes, and disagreement flags, with frozen answers after signature, tamper-detection SHA-256 digests, and an append-only amendment history.
5. **Social-Benefit Eligibility & Document Pre-Fill**
   - Assesses household eligibility conservatively (*"May Be Eligible"*) via voice or form wizard and generates editable claim packets + document checklists + official portal links for **NFBS (₹20,000)**, **PMJJBY (₹2,00,000)**, **PMSBY (₹2,00,000)**, and **Widow Pension**.

---

## Architecture & Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2, Alembic, `uv` |
| **Database** | SQLite (single-node default) or PostgreSQL 16 (`psycopg[binary]`, multi-replica ready) |
| **Frontend & PWA** | Next.js 15 (App Router, standalone build), React 19, TypeScript, Tailwind CSS v4, Service Worker + WebCrypto IndexedDB queue |
| **Speech & NLU** | Sarvam AI (`saaras:v3` STT / `bulbul:v3` TTS), Google Gemini Audio STT/TTS fallbacks, optional OpenAI Whisper fallback, provider circuit breaker (`breaker.py`), honest offline rule fallback |
| **Cause Inference** | Optional `openVA::InterVA5` via `Rscript` + Gemini differential + rule-based screening fallback |
| **Security & Storage** | Short-lived in-memory JWT + rotating `HttpOnly` refresh cookie (`auth_sessions`), `EncryptedText` Fernet DB field encryption, Fernet-encrypted audio (`local` disk or S3-compatible bucket via `boto3`), Redis (`REDIS_URL`) or SQL (`login_fail_events`) shared login throttling & API rate limiting |

---

## Quick Start

### Option A: One-command local launch (Windows PowerShell)
1. Copy [`.env.example`](.env.example) to `.env` and optionally add `SARVAM_API_KEY`, `GEMINI_API_KEY` (and optional `OPENAI_API_KEY` for Whisper fallback). Built-in offline rule fallbacks work even without API keys.
2. Start both services:
   ```powershell
   .\start_vajah.ps1
   ```
   - **Frontend**: `http://localhost:3000`
   - **Backend API & Docs**: `http://localhost:8001` (`http://localhost:8001/docs`)

### Option B: Manual local development
```powershell
# Terminal 1 — Backend
cd backend
uv sync --frozen
uv run --frozen uvicorn app.main:app --host 127.0.0.1 --port 8001

# Terminal 2 — Frontend
cd frontend
npm ci
npm run dev
```

### Option C: Docker Compose
No `.env` file and no API keys are needed. From the whole repository (the images are built from `backend/` and
`frontend/`):
```bash
docker compose up
```
Then open **http://localhost:3000** (ports 3000 and 8001 must be free) and sign in with a
[demo account](#demo-accounts-local-development-only). The first start builds the images and takes a few minutes.
After changing the code, use `docker compose up --build`.

- Without a speech key the call screen says **"Speech key not set"**: Vajah's words are shown and you type your answers.
- To hear the call, copy [`.env.example`](.env.example) to `.env`, add your own key (for example `ELEVENLABS_API_KEY`),
  and run `docker compose up` again.
- The database, recordings and generated keys are kept in the `backend_data` volume. `docker compose down` keeps them;
  `docker compose down -v` deletes them.
- S3 and Redis are optional and not needed here. For another database use `DOCKER_DATABASE_URL`.
- To include `R` and `openVA::InterVA5` in the backend image:
  ```bash
  docker build --build-arg INSTALL_OPENVA=true -t vajah-backend ./backend
  ```

---

## Demo Accounts (Local Development Only)

When `SEED_DEMO_DATA=true` and `NEXT_PUBLIC_DEMO_LOGINS=true`:

| Role | Username | Password |
|---|---|---|
| **Family Member (`user`)** | `user_family` | `user123` |
| **Health Worker (`asha`)** | `asha_rohtak` | `asha123` |
| **Doctor (`doctor`)** | `dr_rohtak` | `doctor123` |

> **Before any production deployment:** set `SEED_DEMO_DATA=false`, `NEXT_PUBLIC_DEMO_LOGINS=false`, strong `JWT_SECRET` & `AUDIO_ENCRYPTION_KEY`, `PRIVILEGED_SIGNUP_CODE`, and `COOKIE_SECURE=true` over HTTPS.

---

## Database Migrations (Alembic)

```bash
cd backend
# Apply migrations (SQLite default or PostgreSQL via DATABASE_URL)
uv run --frozen alembic upgrade head
# Verify zero schema drift against SQLAlchemy models
uv run --frozen alembic check
```

---

## Verification & CI/CD

### Local Checks
```bash
# Backend (192 tests across 18 test files)
cd backend && uv run --frozen pytest -q

# Frontend lint, unit/component tests (11 Vitest tests across 3 files), build, typecheck
cd frontend && npm run lint && npm test && npm run build && npx tsc --noEmit

# Frontend end-to-end Chromium flow (Playwright)
cd frontend && npm run test:e2e

# Local release preflight + Docker image build
./scripts/release.sh
```

### GitHub Actions Workflows & Branch Protection
Branch protection on `main` requires all four checks in [`.github/workflows/ci.yml`](.github/workflows/ci.yml):
1. **Backend tests** (`pytest -q` on SQLite)
2. **PostgreSQL integration** (`alembic upgrade head`, `alembic check`, and full `pytest -q` against `postgres:16-alpine`)
3. **Frontend checks** (`npm run lint`, Vitest `npm test`, `npm run build`, `npx tsc --noEmit`)
4. **Playwright E2E** (headless Chromium end-to-end flow + PWA asset check)

On push to `main` or version tags, [`.github/workflows/docker-publish.yml`](.github/workflows/docker-publish.yml) gates on CI, scans both container images with **Trivy** (failing builds on any fixable `CRITICAL` CVE), uploads **CycloneDX SBOM** artifacts, posts CVE reports to the workflow summary, and publishes `vajah-backend` and `vajah-frontend` (`linux/amd64`) to Docker Hub.

---

## Documentation Index

Detailed engineering, trust-model, and operational docs live in [`docs/`](docs/README.md):
- [`docs/README.md`](docs/README.md) — Documentation hub & verification checklist
- [`docs/CASE-WORKFLOW.md`](docs/CASE-WORKFLOW.md) — Consent, interview, handoff, doctor assignment, and claim lifecycle
- [`docs/CAUSE-OF-DEATH-SCORING.md`](docs/CAUSE-OF-DEATH-SCORING.md) — InterVA5, Gemini, and honest rule-based fallback logic
- [`docs/SECURITY.md`](docs/SECURITY.md) — Threat model, RBAC matrix, encryption at rest (`EncryptedText` + Fernet/S3), and browser storage
- [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) — Environment variables and multi-replica configuration
- [`docs/CI-CD.md`](docs/CI-CD.md) — CI matrix, PostgreSQL testing, Trivy scans, SBOMs, and Docker Hub publishing

---

## Known Boundaries (Non-Code / Clinical / v2)
- Cause suggestions use 18 curated adult WHO 2022 VA items as physician screening aids (not clinically validated against gold-standard cohorts; full pediatric/neonatal WHO modules are future work).
- Doctor signup is gated by `PRIVILEGED_SIGNUP_CODE` rather than live NMR / ABDM HPR verification, and verbal consent text has not undergone formal legal counsel sign-off.
- Direct government/bank portal submissions (CRS, NFBS/PMJJBY/PMSBY APIs, DigiLocker, IVR/WhatsApp gateways) are manual assisted packets in v1.
