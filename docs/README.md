# Vajah documentation

| Page | What it covers |
|---|---|
| [SECURITY.md](SECURITY.md) | the safeguards: access control, passwords, sessions, consent, browser storage, locking signed records, and their limits |
| [CASE-WORKFLOW.md](CASE-WORKFLOW.md) | a case from consent to a signed cause of death: doctor assignment, signing, amending, the lock, endpoints, screens |
| [CAUSE-OF-DEATH-SCORING.md](CAUSE-OF-DEATH-SCORING.md) | how cause suggestions work, what was wrong before, and why they are decision support only |
| [CONFIGURATION.md](CONFIGURATION.md) | every environment variable, and a production checklist |
| [CI-CD.md](CI-CD.md) | the GitHub Actions pipeline, Docker Hub images, and the local release script |
| [user-workflows.drawio](user-workflows.drawio) | diagram: the user workflows, from sign-in to a signed cause of death (family member / ASHA, Vajah, doctor) |
| [technical-architecture.drawio](technical-architecture.drawio) | diagram: browser, backend, storage, external services, and the build and delivery pipeline |

## Diagrams

Editable files open at app.diagrams.net (or the VS Code "Draw.io Integration" extension). The SVG images below are exports
of the same diagrams. If you change a diagram, re-export it (File → Export as → SVG) over the file in `docs/img/`.

**User workflows**

![User workflows](img/user-workflows.svg)

**Technical architecture**

![Technical architecture](img/technical-architecture.svg)

## Summary of the changes

| # | Area | What changed | Main files |
|---|---|---|---|
| 1 | Sign-up | doctor and health-worker accounts need an invitation code (`PRIVILEGED_SIGNUP_CODE`); off when empty | `routers/auth.py`, `config.py` |
| 2 | Access control | each case is visible only to its creator and an assigned doctor; others get `404`; lists and metrics are scoped | `access.py` |
| 3 | Doctor invitations | the owner invites a doctor (chosen from a ranked list, or "assign for me"); the doctor accepts; access is limited to that case and can be revoked | `routers/invites.py`, `services/assignment_service.py` |
| 4 | Automatic hand-over | unanswered or declined invitations pass to the next best doctor after a time limit | `services/assignment_service.py`, background sweep in `main.py` |
| 5 | Signing | a cause can be signed only when the case is `ready_for_review` and the family confirmed the read-back | `routers/cases.py` |
| 6 | Amendments | signed causes change only through an explicit amendment with a reason; every version is kept | `models.CauseSignature`, `routers/cases.py` |
| 7 | Consent | consent is asked in the conversation, recorded with its wording, can be declined or withdrawn, and deletes audio | `services/consent_service.py`, `routers/interview.py` |
| 8 | Passwords | password rules for new accounts; failed-login lockout; no pre-filled sign-up | `password_policy.py`, `login_throttle.py` |
| 9 | Sessions | 15-minute access token in memory, rotating refresh cookie, server-side sessions, logout everywhere | `services/session_service.py`, `auth.py`, `frontend/src/lib/api.ts` |
| 10 | Offline queue | offline replies are encrypted in IndexedDB, wiped on logout, expiry, consent withdrawal | `frontend/src/lib/offlineQueue.ts` |
| 11 | Answer lock | answers and status freeze after signing; a fingerprint detects later changes | `access.py`, `services/answers_integrity.py` |
| 12 | Cause suggestions | transparent screening rules, "undetermined" when nothing is reported, checked AI output, honest comparison | `services/cause_engine.py` |
| 13 | CI/CD | tests on every push, Docker Hub publish from `main`/tags, hardened Dockerfiles and compose, local release script | `.github/workflows/`, `scripts/release.sh` |

## Checking everything

```bash
cd backend && uv run pytest -q                       # 192 tests across 18 test files
cd frontend && npm run lint && npm test && npm run build && npx tsc --noEmit
cd frontend && npm run test:e2e                      # Playwright Chromium end-to-end flow
scripts/release.sh                                   # builds Docker images locally after checks
```

The backend tests cover the rules above (including `EncryptedText` at-rest DB encryption, S3 storage, distributed login throttling & rate limiting, webhook notifications, Alembic migrations, Voice Call flow, STT/TTS circuit breaker & fallback, and Family ↔ Health Worker case handoff). Vitest covers 11 unit/component tests across benefits logic (`benefitsLogic.test.ts`), token refresh & share API helpers (`api.test.ts`), and React UI components (`components.test.tsx`), and Playwright (`frontend/e2e/vajah.spec.ts`) verifies live Chromium login, `/call` voice call entry, case creation, consent/interview turns, review handoff, claims UI, and PWA assets.

## Known limitations (also listed on each page)

- Cause suggestions are screening aids from 18 curated adult questions, not clinically validated; R/`openVA` is disabled by default in containers unless built with `INSTALL_OPENVA=true` or run on a host with `Rscript`.
- Doctors are not verified against NMR/ABDM registries; an invitation code controls who can sign up.
- Withdrawing consent deletes audio and blocks further processing; unsigned cases can be erased completely via `DELETE /api/cases/{id}` (signed death records remain legally locked).
- Family accounts can hand off cases to health workers (`POST/DELETE /api/cases/{id}/share`) while keeping consent withdrawal and deletion owner-only.
- Multi-replica horizontal scaling requires `DATABASE_URL` (PostgreSQL with Alembic migrations), `AUDIO_STORAGE_BACKEND=s3`, and optional `REDIS_URL` (`docker-compose.yml` defaults to single-node SQLite + local disk for one-command startup).
