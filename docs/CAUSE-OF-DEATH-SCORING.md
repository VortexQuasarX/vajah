# Cause-of-death suggestions

The doctor's cause card shows suggestions from two sources, the **screening rules** and an **AI model (Gemini)**. This page
explains how they work, what changed, and, above all, what they can and cannot be trusted for.

> **Decision support only.** Vajah asks an 18-question screening version of the WHO verbal-autopsy form, not the full
> instrument. Nothing here estimates real probabilities or has been clinically validated. A physician decides.

Code: `backend/app/services/cause_engine.py` (rules, checks, comparison), `interva_service.py`, `gemini_service.py`,
`backend/app/routers/cases.py` (`/cause/compute`). Tests: `backend/tests/test_cause_engine.py`.

## What was wrong before

| Problem | Example |
|---|---|
| A guess from no data | nothing reported, all "no", all "don't know" or an empty form all returned *heart attack, 57%* |
| Free baseline scores | every cause started with a built-in score, so heart attack padded the list for diarrhoea, jaundice or paralysis |
| Fake percentages | the top three were rescaled to add up to 100%, which looks like a probability but is not |
| A fake second opinion | with no Gemini key, hard-coded cause lists were shown as "Gemini Clinical Assessment" |
| Irrelevant evidence | the first family remarks were shown as evidence, even "I need to stop, I am crying" |
| An unchecked real-model path | the InterVA5 R script's raw output has a different shape from what the code expected |

## How it works now

### 1. How much information is there?

Every card has an **evidence level**, computed from the answers (`assess_evidence`):

| Level | When | What the doctor sees |
|---|---|---|
| `insufficient` | no symptom or event was reported | red banner: "Not enough information to suggest a cause". No suggestion is made and the AI is not asked |
| `limited` | fewer than 6 questions answered, or more than half were "don't know" | amber banner: treat suggestions with extra caution |
| `adequate` | otherwise | neutral banner: screening suggestions, decision support only |

The banner also shows how many questions were answered, reported (yes), denied (no) and "don't know", and states that
this is the 18-question version of the form.

### 2. Screening rules (`rank_by_rules`)

A cause is suggested **only if at least one of its key findings was reported**. There are no baseline scores, the list
is never padded, and at most three suggestions are returned, best supported first. If nothing qualifies the result is
**"Undetermined — not enough information reported" (R99)**.

Each suggestion carries a **support level** and the findings behind it, instead of a percentage:

- it starts at the rule's *base* level (`weak`, or `moderate` for a few strong signs);
- each reported supporting finding, and each age condition met, raises it one level (up to `strong`);
- each typical finding the family *denied* lowers it one level (down to `weak`).

| Suggested cause | ICD-10 | Needs at least one of (key) | Each of these adds support | A "No" here lowers support | Starts at |
|---|---|---|---|---|---|
| Acute myocardial infarction / Ischaemic heart disease | I21 | Chest Pain | Difficulty Breathing, Known Chronic Illness; age ≥ 40 | — | weak |
| Pneumonia / acute respiratory infection | J18 | Cough, Difficulty Breathing | Fever, High Fever with Chills | Fever | weak |
| Pulmonary tuberculosis | A15 | Chronic Cough / Blood | Cough, Fever | — | weak |
| Stroke (cerebrovascular disease) | I64 | One-Sided Paralysis | Unconsciousness, Known Chronic Illness; age ≥ 40 | — | moderate |
| Acute gastroenteritis / diarrhoeal disease | A09 | Diarrhea / Loose Stools | Vomiting, Severe Abdominal Pain | — | weak |
| Liver disease / acute hepatitis | K72 | Yellow Eyes / Jaundice | Severe Abdominal Pain, Known Chronic Illness | — | moderate |
| Convulsions / seizure disorder | R56 | Convulsions / Fits | Unconsciousness, Known Chronic Illness | — | weak |
| Febrile illness, unspecified | R50 | Fever | High Fever with Chills | — | weak |

Rules with their own logic (not in the table):

- **Injury / accident (V89)**, weak, when an injury or accident is reported. **Venomous snakebite (T63)**, moderate, when
  a snake is also mentioned.
- **Obstetric death, cause not specified (O95)**, moderate, only for a woman aged 12–55 when pregnancy or recent delivery
  is reported (the questions cannot tell the obstetric cause, so the code is deliberately general).
- **Possible intentional self-harm (X84)**, weak, only when the family mentioned self-harm or poisoning; the rationale
  says it needs physician and medico-legal assessment. It is a flag, not a conclusion.

Each suggestion also lists the matching findings ("Based on: Cough · Fever") and a one-line rationale.

### 3. The AI second opinion (Gemini)

- The prompt tells the model to use only the answers and transcript, to return an empty list rather than guess, to give a
  `high`/`medium`/`low` confidence (never a percentage), and to copy evidence quotes word for word.
- **Everything the model returns is checked** (`sanitize_ai_result`) before it is shown: ICD-10 codes must be valid in
  shape and unique, at most three causes are kept, the model's confidence becomes a support level (an unknown value
  becomes `weak`), the model's numbers are never displayed as probabilities, and an evidence quote is kept only if it
  appears **verbatim** (ignoring case and spacing) in that same turn of the family's words.
- **No API key or a failure means "AI unavailable"**, shown as such. Nothing is faked. The card also records why there is
  no AI result: `ok`, `no_suggestion`, `unavailable`, or `skipped` (not enough information).

### 4. Evidence quotes

When the rules are used, the quotes shown are the family's own words behind each *reported* finding (taken from the
stored answers), plus any quotes the AI returned that passed the verbatim check.

### 5. Comparing the two sources (`compare_sources`)

| Result | Meaning |
|---|---|
| `full` | both put the same cause first (same ICD-10 family, e.g. `I21` and `I21.9`) |
| `partial` | one source's first choice is among the other's suggestions |
| `none` | no overlap in the leading suggestion → the "The two sources disagree" banner and `disagreement_flag` |
| `single` | only one source produced a suggestion (nothing to compare; *not* a disagreement) |
| `undetermined` | neither could suggest a cause |

### 6. The real InterVA5 path (R + openVA)

If `Rscript` and `openVA` are installed, the backend tries InterVA5 first. Its output is accepted **only** if every
item has a cause name, a valid ICD-10 code and a probability between 0 and 1; anything else (including the raw table the
R script currently prints) is rejected and the screening rules are used, so a malformed result cannot crash the card or
reach a doctor. **This path has never been run end to end in this repository** (R is not installed here), and the script
`backend/app/r_scripts/run_interva5.R` still prints a table with no ICD-10 column, so in practice it always falls back.
Making it real needs R, the full WHO questionnaire as input, and a script that emits `{cause, icd10, probability}`.

`engine_mode` on the card is `rules`, `openva_r`, or `insufficient` (older records may say `fallback`, which means rules).

## What the doctor sees

- an evidence banner (level, counts, the 18-question note);
- the suggestions with a **support badge** (Strong / Moderate / Weak support) and "Based on: …", or a real probability
  when one exists (InterVA5 or older demo data);
- the AI panel with its suggestions, or a plain explanation of why there are none;
- the family's own words as evidence;
- "The two sources disagree" only when they truly do.

## How to extend or change the rules

Add or edit a `Rule` in `RULES` (`cause_engine.py`): the cause, ICD-10 code, `key` question ids, `support` ids, `against`
ids, `base` level and optional `min_age`. Then add a vignette to `tests/test_cause_engine.py`. Rules should be reviewed by
a clinician; the current set is a transparent starting point, not a reviewed protocol.

## Limits (read these)

- Not validated against real verbal-autopsy data; accuracy is unknown.
- Only 18 of the full instrument's questions are asked, so many causes cannot be distinguished at all.
- "Support" reflects how many typical findings were reported, not likelihood.
- The AI is an unvalidated language model; its checks guard format and quotes, not medical correctness.
- Older demo cases seeded with percentages still show them, because they were made before this change.
