# Configuration reference

All settings are environment variables. The backend reads them (and a `.env` file at the repo root or in `backend/`) in
`backend/app/config.py`. The frontend reads the two `NEXT_PUBLIC_*` variables **at build time**.

> `.env.example` lists these settings with their defaults. This page explains them.

## Backend

### Secrets and keys

| Variable | Default | Notes |
|---|---|---|
| `JWT_SECRET` | generated into `LOCAL_SECRETS_DIR/.local_jwt_secret` | signs access tokens. **Set it in production.** A generated one is kept in `LOCAL_SECRETS_DIR` (the data volume in Docker). Generate: `python3 -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `AUDIO_ENCRYPTION_KEY` | generated into `LOCAL_SECRETS_DIR/.local_audio_key` | Fernet key for stored audio and sensitive database text. **Set it in production** and back it up: if it is lost or changed, existing data cannot be read. Generate: `python3 -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` |
| `ELEVENLABS_API_KEY` | empty | optional; when set, ElevenLabs is tried first for speech in both directions. Check it with `backend/scripts/check_elevenlabs.py` |
| `ELEVENLABS_VOICE_ID` / `ELEVENLABS_TTS_MODEL` / `ELEVENLABS_STT_MODEL` | account's first default voice / `eleven_flash_v2_5` / `scribe_v3` | Voice Library voices are not available through the API on the free plan |
| `SARVAM_API_KEY` | empty | speech-to-text and text-to-speech; without it the app falls back (browser speech, Gemini audio, Whisper) |
| `GEMINI_API_KEY` | empty | answer extraction, question wording, read-back, AI cause suggestions; without it keyword fallbacks are used and the AI panel says it is unavailable |
| `OPENAI_API_KEY` | empty | optional Whisper fallback; when set, the consent wording also names OpenAI |

### Accounts and sessions

| Variable | Default | Notes |
|---|---|---|
| `PRIVILEGED_SIGNUP_CODE` | empty | invitation code required to register as `asha` or `doctor`; empty turns that self-signup off |
| `SEED_DEMO_DATA` | `true` | creates demo accounts and cases whose passwords are published in the README. **Set `false` outside development** |
| `ACCESS_TOKEN_MINUTES` | `15` | access token lifetime |
| `SESSION_IDLE_MINUTES` | `120` | sign in again after this long without activity |
| `SESSION_MAX_HOURS` | `12` | hard limit on a session |
| `REFRESH_REUSE_GRACE_SECONDS` | `15` | tolerance for two tabs refreshing together |
| `REFRESH_COOKIE_NAME` | `vajah_refresh` | name of the HttpOnly refresh cookie |
| `COOKIE_SECURE` | `false` | **set `true` behind HTTPS** |
| `COOKIE_SAMESITE` | `lax` | use `none` (with `COOKIE_SECURE=true`) only if the app and API are on different sites |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | allowed browser origins; also the allow-list for the cookie endpoints |

### Doctor assignment

| Variable | Default | Notes |
|---|---|---|
| `INVITE_RESPONSE_HOURS` | `12` | how long a doctor has to answer before the case moves to the next doctor |
| `DOCTOR_ACTIVE_WINDOW_HOURS` | `48` | how recently a doctor must have used the app to count as "active" |
| `INVITE_MAX_ESCALATIONS` | `5` | automatic hand-over stops once this many invitations exist for a case |
| `INVITE_SWEEP_SECONDS` | `60` | how often the background check for overdue invitations runs |

### Storage and models

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `sqlite:///backend/vajah.db` | SQLite (single replica) or PostgreSQL (`postgresql+psycopg://...`, run `alembic upgrade head`). Docker Compose ignores it: use `DOCKER_DATABASE_URL` |
| `DOCKER_DATABASE_URL` | SQLite in the data volume | Docker Compose only: another database for the backend container |
| `LOCAL_SECRETS_DIR` | `backend/` (`/data` in Docker) | where generated keys are kept. It must last as long as the data they protect |
| `ENCRYPTED_AUDIO_DIR` | `backend/encrypted_audio` | where encrypted audio is kept when `AUDIO_STORAGE_BACKEND=local` |
| `AUDIO_STORAGE_BACKEND` | `local` | `local` or `s3` (Fernet-encrypted uploads via `AUDIO_S3_BUCKET` / `AUDIO_S3_ENDPOINT_URL`) |
| `REDIS_URL` | blank | optional Redis URL for shared login throttling and API rate limiting across replicas |
| `API_RATE_LIMIT_PER_MINUTE` | `0` | per-IP API cap when `> 0` (e.g. `120` in Docker Compose; `/api/health` exempt) |
| `NOTIFY_WEBHOOK_URL` / `SMTP_HOST` | blank | optional non-PII doctor invite & timeout-escalation notifications |
| `MAX_AUDIO_BYTES` | `10485760` | upload cap (10 MB) |
| `SARVAM_STT_MODEL` / `SARVAM_TTS_MODEL` / `SARVAM_TTS_SPEAKER` | `saaras:v3` / `bulbul:v3` / `kavitha` | speech models |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | language model (`gemini-2.5-flash`, now unavailable, is replaced automatically) |
| `GEMINI_TTS_MODEL` / `GEMINI_TTS_VOICE` | `gemini-3.8-flash-lite-tts` / `Kore` | spoken replies when Sarvam is unavailable. Google's free tier reported a limit of **10 requests per day** (seen 29 Nov 2026), too few for a call |
| `GEMINI_STT_MODEL` / `GEMINI_STT_BACKUP_MODEL` | `gemini-3.5-flash-lite` / `gemini-3.5-flash` | transcription when Sarvam is unavailable |

## Frontend (build time)

| Variable | Default | Notes |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8001` | public address of the backend as the browser sees it. Baked into the JS bundle and the Docker image |
| `NEXT_PUBLIC_DEMO_LOGINS` | on | set to `false` to hide the demo sign-ins and stop pre-filling the sign-in form. For Docker images it is a build argument (rebuild after changing it) |

## Docker and the pipeline

`docker compose up` needs no `.env` file. `docker-compose.yml` passes every setting above to the backend container; an
empty value or a `your_..._here` placeholder means "use the default". It sets `DATABASE_URL`, `ENCRYPTED_AUDIO_DIR` and
`LOCAL_SECRETS_DIR` itself, so the SQLite database, audio and generated keys stay together in the `backend_data` volume
(`/data`). `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_DEMO_LOGINS` are passed to the frontend image build. No S3 or Redis
server is included or needed.

**Upgrading a container started with an older Compose file:** its generated key was kept inside the container. Before
recreating it, copy the key into the volume:
`docker compose exec backend cp /app/.local_audio_key /data/` (skip this if you set `AUDIO_ENCRYPTION_KEY`). Also check
where its database was: if your `.env` set a relative `DATABASE_URL`, it is inside the container, not in the volume.

GitHub secrets and variables for publishing images are in [CI-CD.md](CI-CD.md).

## Production checklist

- [ ] `JWT_SECRET` and `AUDIO_ENCRYPTION_KEY` set to long random values and backed up
- [ ] `COOKIE_SECURE=true`, served over HTTPS, app and API on the same site and host name
- [ ] `SEED_DEMO_DATA=false` and `NEXT_PUBLIC_DEMO_LOGINS=false`
- [ ] `PRIVILEGED_SIGNUP_CODE` set to a private value (or left empty so health workers and doctors can't self-register)
- [ ] `CORS_ORIGINS` set to the real front-end address only
- [ ] API keys for Sarvam and Gemini set
- [ ] database and audio on a persistent, backed-up volume
- [ ] the consent wording reviewed by a lawyer; doctors verified some way other than the invitation code
