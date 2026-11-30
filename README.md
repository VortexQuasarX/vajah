# Vajah · வஜா

**One gentle conversation gives a grieving family answers—and the government support they are owed.**

Vajah is a mobile-first voice agent (Tamil, Tanglish, and English) for health workers and grieving families in India. In one calm conversation, Vajah:
1. Opens with condolences, explains the right to pause or stop at any time, and captures spoken consent.
2. Runs the **WHO 2022 Adult Verbal Autopsy** interview with skip logic, multi-symptom extraction, client-side VAD silence/crying detection, and offline turn queuing.
3. Reads back a plain-language summary for voice correction.
4. Produces a **Doctor's Cause Card** comparing **openVA (`InterVA5`)** and **Gemini** top-3 causes, ICD-10 codes, transcript evidence quotes, and disagreement flags for physician sign-off.
5. Assesses eligibility (cautiously, *"may be eligible"*) and pre-fills forms + checklists for **NFBS (₹20,000)**, **PMJJBY (₹2,00,000)**, **PMSBY (₹2,00,000)**, and **Widow Pension**.

## Quick Start
1. Copy `.env.example` to `.env` and add `SARVAM_API_KEY` and `GEMINI_API_KEY` (optional: `OPENAI_API_KEY` for Whisper fallback).
2. Run the all-in-one launcher:
   ```powershell
   .\start_vajah.ps1
   ```
   - Frontend: `http://localhost:3000`
   - Backend API: `http://localhost:8001` (`http://localhost:8001/docs`)

## Demo Accounts
- **Health Worker**: `asha_rohtak` / `asha123`
- **Doctor**: `dr_rohtak` / `doctor123`

## Testing & Linting
```powershell
# Backend tests
cd backend; uv run pytest -v

# Frontend lint + build
cd frontend; npm run lint; npm run build
```

## Documentation
Details of the security safeguards, case workflow, cause-of-death suggestions, configuration and the CI/CD pipeline are in
[`docs/`](docs/README.md). The demo accounts above have published passwords: set `SEED_DEMO_DATA=false` for anything
other than local development.
