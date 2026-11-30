# Case workflow: consent, doctor assignment, signing, amending

How one case moves from the first conversation to a signed cause of death, who can do what at each step, and the API
endpoints involved. For the safeguards behind these rules see [SECURITY.md](SECURITY.md).

The full picture, with who does what, is in [user-workflows.drawio](user-workflows.drawio) (image: [img/user-workflows.svg](img/user-workflows.svg)).

## Lifecycle

```
create case ──► consent asked in the interview ──► interview (18 screening questions)
   │                 │                                   │
   │                 └─ "no" ─► stopped (audio deleted)  ├─ pause / resume (distress, silence)
   │                                                     ▼
   │                                          ready_for_review ◄── family corrects answers in read-back
   │                                                     │
   │                                   family confirms the read-back
   │                                                     │
   │          owner invites a doctor (pick from list or "assign for me") ──► doctor accepts
   │                                                     │
   │                              doctor reviews the cause card and signs ──► signed (answers frozen)
   │                                                     │
   └─ withdraw consent at any time: audio deleted        └─ doctor may amend later (history kept)
```

**Case statuses:** `in_progress`, `paused`, `stopped`, `ready_for_review`, `signed`. `signed` can only be reached by a
doctor signing; it cannot be set through the status endpoint.

## The voice call (family members)

`/call` is a hands-free conversation: Vajah speaks, the microphone opens by itself, and a pause of about 2 seconds sends
the answer. The server decides the order (`cases.call_step`, `backend/app/services/call_service.py`):

consent → who was lost → name (optional) → age → sex (only if the relation did not tell it) → were you with them →
read the details back → health questions → spoken summary (confirm or correct) → "shall I send this to a doctor?"

- Nothing about the person who died is asked or stored before consent. An unclear age or relation is asked again, never
  guessed. Ages under 12 end the call (the questions are for ages 12 and over).
- Start with `POST /api/cases/call {language_code}`, then the usual `/api/interview/{id}/start` and `/turn`; replies
  carry `stage`. Starting again resumes at the same step.
- The call records audio and sends it to the server (Sarvam, falling back to Gemini). It does not use the browser's
  speech recognition. If no voice can be produced, the words are shown on screen and the call carries on.
- The form flow (`/cases/new`) is still available. Tests: `backend/tests/test_voice_call.py`.

## 1. Consent (first step of every interview)

`POST /api/interview/{id}/start` returns the consent request; the family's first reply is read as a yes, a no, or
"unclear" (asked again). Only a clear yes starts the medical questions. Details and what is recorded:
[SECURITY.md §4](SECURITY.md#4-consent).
`POST /api/cases/{id}/consent/withdraw` withdraws consent later.

## 2. Interview and read-back

Unchanged in structure: `POST /api/interview/{id}/turn` (typed text or audio), skip logic, gentle pausing, then
`POST /api/cases/{id}/readback` (a plain-language summary) and `POST /api/cases/{id}/readback/confirm` (confirm, or
correct by voice or text). A correction after confirmation sets `readback_confirmed` back to false. Signing is not
possible until the read-back is confirmed again.

## 3. Assigning a doctor

The case owner chooses a doctor, or lets the app choose. A doctor sees only age, sex and who invited them until they
accept.

| Endpoint | Who | What |
|---|---|---|
| `GET /api/cases/{id}/doctors` | owner | doctors ranked best first, with district match, "active recently" and open-case count |
| `POST /api/cases/{id}/invites` `{doctor_username}` | owner | invite a chosen doctor |
| `POST /api/cases/{id}/invites/auto` | owner | assign the best available doctor; returns the existing invite if one is already open |
| `GET /api/cases/{id}/invites` | owner | all invites for the case |
| `DELETE /api/cases/{id}/invites/{invite_id}` | owner | revoke (access ends immediately) |
| `GET /api/invites` | doctor | the doctor's pending invitations |
| `POST /api/invites/{id}/accept` / `/decline` | doctor | respond |

**Ranking** (`backend/app/services/assignment_service.py`), best first: doctor in the same district as the case owner
(free-text match, case-insensitive, either name containing the other) → active in the last 48 hours → fewest open
(pending or accepted, unsigned) cases → most recent activity. "Active" means the doctor used the app recently; if nobody
qualifies, the best of the rest is still chosen so a case is never left without a candidate.

**Hand-over.** An invitation expires after `INVITE_RESPONSE_HOURS` (default 12). When an invitation expires, or a doctor
declines, and no other invitation for the case is pending or accepted, the case is automatically invited to the next best
doctor who has not yet been asked (`source = escalation`). Automatic hand-over stops once `INVITE_MAX_ESCALATIONS`
(default 5) invitations have been issued for the case. Revoking an invite does not trigger a hand-over. A background
check runs every `INVITE_SWEEP_SECONDS` (default 60), and overdue invitations are also handled whenever a panel is
opened. The owner's panel and the doctor's inbox refresh themselves every 20 seconds.

Invite statuses: `pending`, `accepted`, `declined`, `revoked`, `expired`. Sources: `manual`, `auto`, `escalation`.
Tests: `tests/test_doctor_assignment.py`, `tests/test_access_control.py`.

## 4. Signing, amending, and the lock

**Signing** (`POST /api/cases/{id}/cause/sign`, assigned doctor only) is refused (`409`) unless the case status is
`ready_for_review` **and** the family has confirmed the read-back. It records version 1 in the signature history together
with the fingerprint of the answers.

**Amending** (`POST /api/cases/{id}/cause/amend`, assigned doctor only) replaces a signed cause. It needs a reason of
5–500 characters and must actually change the cause or ICD-10 code. The earlier signature stays on record: history is
append-only. Amendments after a signature carry the original answer fingerprint forward.

**History:** `GET /api/cases/{id}/cause/history` (owner or assigned doctor) lists every version with who signed it, when,
and the reason. Cases signed before history existed show their original signature as version 1; the first amendment records it.

**After signing, answers and status are frozen.** Refused with `409`: starting or continuing the interview, correcting
or confirming the read-back, changing the status, recomputing the cause card. Still allowed: reading everything
(including the stored read-back summary), amending the cause, editing benefit claims, deleting audio, and withdrawing
consent. If something is wrong, the family asks the doctor to amend the cause.

The cause card also reports `answers_intact` (see [SECURITY.md §7](SECURITY.md#7-signed-records-are-frozen)).

## 5. What the screens show

| Screen | Change |
|---|---|
| Sign-in / sign-up | no pre-filled credentials on sign-up; live password hint; invitation code for doctors; "Sign out of all devices" on the dashboard |
| New case | explains that consent is asked in the conversation (no pre-ticked consent box) |
| Interview | consent request first; transcript follows the newest message; pause menu offers "Withdraw consent & delete audio"; a closed case shows a clear end message; saved-offline replies are counted and synced |
| Read-back review | doctor panel (list or "assign for me", status of each invite); read-only with an explanation once signed; "Withdraw consent" |
| Doctor dashboard | "Case invitations" box (accept / decline, reply-by time) |
| Doctor cause card | signing locked with the reason until ready and confirmed; signature history and amend form; red warning if answers changed after signing; evidence banner and suggestion display, see [CAUSE-OF-DEATH-SCORING.md](CAUSE-OF-DEATH-SCORING.md) |

## Database additions

New tables: `case_invites`, `cause_signatures`, `auth_sessions`. New columns: `cases.consent_*` (status, method, given/
withdrawn time, wording version and text), `users.last_active_at`, `cause_assessments.gemini_status`. Existing SQLite
databases are upgraded in place at start-up (`init_db`); there is no separate migration tool.
