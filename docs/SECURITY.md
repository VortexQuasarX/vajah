# Security and trust model

This page describes the safeguards added to Vajah and exactly how they behave. Vajah handles records about a death in
a family, so each safeguard answers a specific risk. Every claim below is covered by a backend test unless it says
"not automated".

Contents: [Roles and access](#1-roles-and-access) · [Accounts and passwords](#2-accounts-and-passwords) ·
[Sessions and tokens](#3-sessions-and-tokens) · [Consent](#4-consent) · [Data stored on the server](#5-data-stored-on-the-server) ·
[Data stored in the browser](#6-data-stored-in-the-browser) · [Signed records are frozen](#7-signed-records-are-frozen) ·
[What this does not protect against](#8-what-this-does-not-protect-against)

## 1. Roles and access

There are three roles: `user` (a family member), `asha` (a community health worker) and `doctor`.

**Who can do what**

| Action | Case owner (the account that created the case) | Shared helper (`asha` / family handoff) | Doctor *assigned* to the case | Anyone else |
|---|---|---|---|---|
| See the case, its answers, its cause card | yes | yes | yes | no (`404`) |
| Run the interview, read-back, change status | yes | no | no | no |
| Assess and update benefit claims | yes | yes | no (read-only list) | no |
| Delete audio, withdraw consent, erase unsigned case | yes | no | no | no |
| Share / revoke helper handoff, invite / revoke a doctor | yes | no | no | no |
| Compute the cause card | yes (owner can't sign) | no | yes | no |
| Sign or amend the cause of death | no | no | yes | no |
| Read the signature history | yes | yes | yes | no |

- A case a user is not allowed to see returns `404 Case not found`, the same as a case that does not exist, so case ids
  cannot be probed.
- Lists and the pilot metrics only include cases the user may see.
- A doctor **never** sees all cases. A doctor gets access to one case only after the owner invites them and they accept
  (see [CASE-WORKFLOW.md](CASE-WORKFLOW.md)). Revoking the invite removes access immediately.
- Code: `backend/app/access.py` (`get_accessible_case`, `visible_cases_query`). Tests: `tests/test_access_control.py`.

**Who may register as what.** Anyone can create a `user` account. Registering as `asha` or `doctor` requires the
invitation code in `PRIVILEGED_SIGNUP_CODE`; if that variable is empty, doctor and health-worker self-signup is off.
Tests: `tests/test_signup_roles.py`. The code does **not** verify a doctor's medical registration number
(see [limits](#8-what-this-does-not-protect-against)).

## 2. Accounts and passwords

**Password rules for new accounts** (`backend/app/password_policy.py`), checked by the server at signup:

- at least 8 characters and at most 72 bytes (bcrypt ignores anything longer), no leading or trailing space;
- not a common password or a common word plus digits (`password`, `Password1`, `asha123`, `doctor123`, `vajah123` …);
- not a repeated character or a keyboard/number run (`aaaaaaaa`, `12345678`, `qwertyui`);
- must not contain the username, the name, or the email name.

Passphrases with spaces and non-Latin text are fine. There are deliberately no "must contain a symbol" rules.

**Brute-force protection** (`backend/app/login_throttle.py`)

- 5 failed sign-ins for one username from one address lock that combination for 15 minutes, even if the next attempt
  uses the right password (`429`, with `Retry-After`).
- 20 failed sign-ins for one username across all addresses also locks it, so rotating addresses does not help.
- A stranger cannot lock the real owner out from another address (the 5-attempt rule is per address).
- Unknown usernames are throttled and answered the same way, and the response time does not reveal whether a username
  exists. Usernames are case-insensitive.
- The counters are kept in the server process's memory (reset on restart, not shared between processes).

**Demo accounts.** The seeded demo accounts have passwords published in the README. Set `SEED_DEMO_DATA=false` (backend)
and `NEXT_PUBLIC_DEMO_LOGINS=false` (frontend build) outside development. The sign-up form never pre-fills credentials.

Tests: `tests/test_passwords.py`.

## 3. Sessions and tokens

Before: a 24-hour token kept in the browser's `localStorage`, with no way to revoke it. Now:

| Item | Where it lives | Lifetime |
|---|---|---|
| **Access token** (JWT, carries a session id) | only in the page's memory, never in `localStorage` | 15 minutes (`ACCESS_TOKEN_MINUTES`) |
| **Refresh token** | `HttpOnly` cookie `vajah_refresh`, path `/api/auth`, `SameSite=Lax` (`Secure` when `COOKIE_SECURE=true`) | rotates on every use; idle limit 120 min, hard limit 12 h |
| **Session** | `auth_sessions` table | can be revoked at any time |

- An access token is valid only while its session is active, so logging out or ending a session kills it at once, even
  if it has minutes left.
- On a page reload, or when the token expires, the app calls `POST /api/auth/refresh`, which exchanges the cookie for a
  new access token and a new refresh cookie. This is why you stay signed in without the token being stored.
- **Theft detection.** If an *old* refresh token is presented again, the whole session is revoked and the user must sign
  in again. A 15-second allowance (`REFRESH_REUSE_GRACE_SECONDS`) stops two open browser tabs from triggering this.
- Endpoints: `POST /api/auth/login`, `/signup`, `/refresh`, `/logout`, `/logout-all` ("sign out of all devices").
  `/refresh` and `/logout` refuse requests whose `Origin` header is not in `CORS_ORIGINS`.
- Ended sessions older than 7 days are deleted by the background sweep.
- Code: `backend/app/services/session_service.py`, `backend/app/auth.py`, `frontend/src/lib/api.ts`.
  Tests: `tests/test_sessions.py`.

Notes: the cookie is sent only when the app and the API are on the same site and use the same host name
(`localhost` and `127.0.0.1` count as different). Logging out while offline wipes local data but cannot tell the server,
so that session lasts until it expires.

## 4. Consent

Before: any reply, even "okay" or crying, switched consent on, and nothing recorded what was agreed.

- Every case starts with `consent_status = pending`. The `consent_given` field in the create-case request is ignored.
- The interview opens with a spoken/written request in the family's language (Tamil, Tanglish or English) stating who
  Vajah is, why it asks, that the voice and words are processed by **Sarvam AI and Google** (OpenAI is named only when an
  OpenAI key is configured), that they can stop and have the audio deleted, and asking them to say yes or no.
  Code: `backend/app/services/consent_service.py` (version `2026-11-v1`).
- The reply is read conservatively. A clear yes counts (`yes`, `okay`, `sure`, `aam`, `சரி`, `ஆம்` …). A refusal wins
  (`no`, `stop`, `illa`, `இல்லை` …). Anything else, including "I don't know", "not sure", crying or noise, is *unclear*
  and Vajah asks again. The consent answer is never treated as a medical answer.
- **Recorded:** status, method (`typed` or `spoken`), time given, the wording version and the exact wording shown.
- **Declined:** the case is stopped, all its audio is deleted, and nothing more can be processed.
- **Withdrawn** (`POST /api/cases/{id}/consent/withdraw`, case owner only, with a confirmation in the app): processing
  stops and all recorded audio is deleted. An already-signed case keeps its signed status.
- After a decline or a withdrawal the server refuses (`409`) to start or continue the interview, generate or confirm a
  read-back, change the status, compute/sign/amend the cause card, or assess benefit claims.
- The text-to-speech limit note: each consent script is kept under 470 characters so it stays short to listen to (tested).
- Tests: `tests/test_consent.py`.

## 5. Data stored on the server

| Data | Protection |
|---|---|
| Interview audio | encrypted with Fernet (`AUDIO_ENCRYPTION_KEY`), 10 MB cap, path-traversal guards; deleted on decline/withdrawal or `DELETE /api/cases/{id}/audio` |
| Passwords | bcrypt hashes |
| Refresh tokens | only a SHA-256 hash is stored |
| Sensitive DB text fields (`deceased_name`, `consent_text`, transcripts, raw WHO values, read-back summary, evidence lines, pre-filled forms, signature answer snapshots) | application-layer Fernet encryption (`EncryptedText`, `enc::` prefix via `AUDIO_ENCRYPTION_KEY`) with seamless fallback for legacy plaintext rows |

## 6. Data stored in the browser

The offline reply queue (replies saved while the network is down) used to keep text and base64 audio in `localStorage`
in plain form. Now (`frontend/src/lib/offlineQueue.ts`):

- replies are encrypted with AES-GCM before being written to IndexedDB, with a **non-extractable** key held by the
  browser (the raw key can't be read or copied); each record is bound to its own id, case and user;
- if secure storage is unavailable (for example the page is served over plain HTTP from a non-`localhost` address, where
  WebCrypto is disabled) the reply is refused with a message. It is **never** saved in plain text;
- a reply is decrypted only when it is about to be sent, and deleted after it syncs;
- records are deleted after 24 hours, when the user logs out (the app warns first), when a different user signs in, and
  when consent for that case is withdrawn or declined;
- a record changed on disk fails its authentication check and is discarded, never sent;
- a plain-text queue left by an older version is encrypted into the new store, and the old copy is deleted.

`localStorage` now holds only the non-secret profile (`vajah_user`) and the chosen language (`vajah_lang`). Not automated: the frontend has no unit-test framework; these behaviours were checked with scripted
browser runs that are not part of the repository.

## 7. Signed records are frozen

Once a doctor signs, the recorded answers and the case status can no longer change (`ensure_answers_editable`).
Refused with `409` on a signed case: interview start/turn, read-back confirm or correction, status changes, recomputing
the cause card. See [CASE-WORKFLOW.md](CASE-WORKFLOW.md#4-signing-amending-and-the-lock) for what still works.

At signing, a fingerprint (SHA-256) and a copy of every answer are stored. The cause card reports `answers_intact`:
`true` (unchanged), `false` (answers differ from what was signed, shown as a red warning to doctors), or `null` (signed
before fingerprints existed). A later amendment carries the **original** fingerprint forward, so it cannot hide a change.
Tests: `tests/test_answer_lock.py`.

## 8. What this does not protect against

- **Doctor identity is not verified.** The invitation code controls who can sign up, but nobody checks a doctor's NMC /
  state-council registration. A future step is verification through India's national registries (NMR, ABDM HPR).
- **Scripts running inside the page.** Keeping the token in memory and the key non-extractable stops them from taking
  credentials away, but code running in the page while a user is signed in can still make requests and ask the browser to
  decrypt. Keep dependencies and any added scripts under control.
- **Sensitive narrative/form fields, names, consent wording, and audio are Fernet-encrypted on the server, while non-PII metadata and co-located keys share the app host.** `AUDIO_ENCRYPTION_KEY` encrypts audio blobs (locally or uploaded as ciphertext to S3 when `AUDIO_STORAGE_BACKEND=s3`) and sensitive DB text (`EncryptedText`), whereas structured metadata (age, sex, normalized categorical WHO codes, cause labels) stays queryable in SQL columns and anyone holding both the DB and `AUDIO_ENCRYPTION_KEY` can decrypt. Production deployments should store keys in a dedicated KMS / secret manager. Withdrawing consent stops processing and deletes audio; for **unsigned** cases, the owner can also erase the full case record (`DELETE /api/cases/{id}`). Signed death records remain locked and cannot be erased.
- **The consent wording has not been legally reviewed**, and nothing proves *who* answered yes.
- **Login lockout & API rate limits**: Login throttling uses Redis (`REDIS_URL`) or the shared database (`login_fail_events` table) across replicas, with in-memory fallback only if neither is reachable; optional per-IP API rate limiting (`API_RATE_LIMIT_PER_MINUTE`) uses Redis or process-local windows.
- **Detecting changes is not preventing them:** the answer fingerprint shows that something changed, not when or by whom,
  and someone with direct database access can still edit rows.
- **Family and health worker can't share one case.** Accounts are separate, so a case is visible only to its creator
  (plus an assigned doctor).
