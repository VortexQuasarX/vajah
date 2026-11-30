# CI/CD

Two GitHub Actions workflows in `.github/workflows/`.

## How it works

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | every pull request; push to `main` and `sesha` | **Backend tests** (`pytest -q` SQLite), **PostgreSQL integration** (`alembic upgrade head`, `alembic check`, and full `pytest -q` against Postgres 16), **Frontend checks** (`lint`, Vitest `test`, `build`, `tsc --noEmit`), and **Playwright E2E** (real Chromium end-to-end flow). |
| `docker-publish.yml` | push to `main`; tags `v*.*.*` (never PRs) | Runs `ci.yml` first; builds each image, scans for `HIGH,CRITICAL` CVEs and fails on fixable `CRITICAL` CVEs (`aquasecurity/trivy-action`), uploads CycloneDX SBOM artifacts, writes the summary table, and pushes both images to Docker Hub (`linux/amd64`). |

Pushes to `main` therefore run the tests once, inside `docker-publish.yml` (not twice).

## One-time setup

GitHub repo, Settings, Secrets and variables, Actions:

1. Secret `DOCKERHUB_USERNAME`: your Docker Hub username.
2. Secret `DOCKERHUB_TOKEN`: a Docker Hub **access token** with **Read & Write** scope (Docker Hub, Account settings, Personal access tokens). Do not use your password.
3. Optional repository **variable** (not secret) `NEXT_PUBLIC_API_URL`: the public URL of the backend as seen from the user's browser, e.g. `https://api.example.com`. Default if unset: `http://localhost:8001`.
4. Optional repository **variable** `NEXT_PUBLIC_DEMO_LOGINS`: set to `false` so the published frontend image hides the demo sign-ins. Default if unset: `true` (they are shown).

Recommended: Settings, Branches, add a protection rule for `main` requiring the checks "Backend tests" and "Frontend checks" and a PR before merging. Note that the repo remote `origin` is `the-seshasai/vajah`; the workflows run in whichever repo they are pushed to, and the secrets must be set there.

## Releasing

```
git tag v1.0.0
git push origin v1.0.0
```

## Releasing from your own machine (no GitHub needed)

`scripts/release.sh` runs the same checks as CI, builds both images, and can upload them with the account you are
logged into (`docker login`). Nothing is uploaded unless you pass `--push`.

```bash
scripts/release.sh                              # backend tests, frontend lint/build/type check, build both images
scripts/release.sh --push                       # ... and push to Docker Hub (needs a clean git tree)
scripts/release.sh --push --version v1.0.0      # also tag the images v1.0.0
NEXT_PUBLIC_API_URL=https://api.example.org scripts/release.sh --push   # frontend API URL baked into the image
```

Tags: `sha-<commit>` always, `<version>` with `--version`, and `latest` on the `main` branch (or with `--latest`).
The Docker Hub account is the one you are logged in as (override with `--user NAME`). The script never stores or prints
credentials. A local `docker login` is used only by this script; GitHub Actions cannot use it, so the automated pipeline
still needs the `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` repository secrets.

## Images and tags

`<DOCKERHUB_USERNAME>/vajah-backend` and `<DOCKERHUB_USERNAME>/vajah-frontend`

- push to `main`: `latest`, `sha-<short sha>`
- tag `v1.2.3`: `1.2.3`, `1.2`, `1` (the `1` tag is skipped for `v0.*`), plus `sha-<short sha>`

## Running the images

```
docker run -d -p 8001:8001 -v vajah_data:/data \
  -e JWT_SECRET=... -e AUDIO_ENCRYPTION_KEY=... \
  -e SARVAM_API_KEY=... -e GEMINI_API_KEY=... \
  -e COOKIE_SECURE=true -e PRIVILEGED_SIGNUP_CODE=... -e SEED_DEMO_DATA=false \
  -e CORS_ORIGINS=https://app.example.com \
  -e DATABASE_URL=sqlite:////data/vajah.db -e ENCRYPTED_AUDIO_DIR=/data/encrypted_audio \
  <user>/vajah-backend:latest

docker run -d -p 3000:3000 <user>/vajah-frontend:latest
```

Backend settings (authoritative list: `backend/app/config.py`): `JWT_SECRET` (32+ chars; if unset a random one is generated inside the container and sessions break on every recreate), `AUDIO_ENCRYPTION_KEY` (Fernet key; if unset a key is generated in the container and **previously stored audio becomes unreadable if the container is recreated**), `SARVAM_API_KEY`, `GEMINI_API_KEY`, optional `OPENAI_API_KEY`, `COOKIE_SECURE=true` behind HTTPS, `PRIVILEGED_SIGNUP_CODE` (empty disables ASHA/doctor self-signup), `SEED_DEMO_DATA=false` (default is true, which creates demo accounts with published passwords), `CORS_ORIGINS`, `DATABASE_URL`, `ENCRYPTED_AUDIO_DIR`. Generate a Fernet key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

`docker compose up --build` works locally and reads the same variables from your shell or a root `.env` (compose no longer hardcodes a JWT secret). Data lives in the `backend_data` volume mounted at `/data`.

## Frontend API URL is baked in at build time

`NEXT_PUBLIC_API_URL` is inlined into the JavaScript bundle by `next build`. Changing it at `docker run` has no effect; rebuild (change the repo variable and re-run the workflow, or `docker build --build-arg NEXT_PUBLIC_API_URL=...`). One published frontend image serves one backend URL.

`NEXT_PUBLIC_DEMO_LOGINS` works the same way: set it as a build argument (`false` hides the demo sign-ins). Docker Compose reads both values from your shell or the root `.env`. `scripts/release.sh` reads them from your shell only, for example `NEXT_PUBLIC_DEMO_LOGINS=false scripts/release.sh --push`.

## Limitations

- amd64 only. arm64 would need QEMU emulation, making the Next.js build several times slower; add `linux/arm64` to `platforms` if you need it (e.g. Apple Silicon servers).
- Multi-replica scaling requires PostgreSQL (`DATABASE_URL` + `alembic upgrade head`), S3-compatible audio storage (`AUDIO_STORAGE_BACKEND=s3`), and optional `REDIS_URL`; default Docker Compose uses SQLite + local disk for single-node quickstart.
- Optional R/`openVA`: `backend/Dockerfile` builds lean by default (`INSTALL_OPENVA=false`); pass `--build-arg INSTALL_OPENVA=true` to install `r-base-core` + `InterVA5`/`openVA` inside the container image.
- Trivy scans fail builds on fixable `CRITICAL` CVEs and attach CycloneDX SBOM artifacts, while fixable `HIGH` advisories are logged to workflow summaries; Cosign image signing is not yet configured.
- Branch protection on `main` requires `Backend tests` and `Frontend checks` status checks and blocks force-pushes and branch deletion.
- Forks' PRs run CI but never see Docker Hub secrets; publishing is skipped for them.
