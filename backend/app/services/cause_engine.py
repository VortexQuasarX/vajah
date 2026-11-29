"""
Decision support for the cause-of-death card.

This module is deliberately modest. Vajah asks a short screening version of the WHO verbal-autopsy questionnaire
(18 questions, not the full instrument), so nothing here can estimate real probabilities. It therefore:

  * suggests a cause ONLY when a key finding was actually reported (no free baseline score for any cause);
  * reports "support" (strong / moderate / weak) and the findings behind it, never a made-up percentage;
  * says "undetermined" when there is not enough information, instead of guessing;
  * checks everything an AI model returns (ICD-10 format, verbatim family quotes) before it is shown;
  * compares the two sources honestly (full / partial / none / single source).

The rules are a transparent screening aid, NOT a validated model. A physician decides.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

UNDETERMINED = {
    "cause": "Undetermined — not enough information reported",
    "icd10": "R99",
    "probability": None,
    "support": "none",
    "matched_findings": [],
    "rationale": "None of the screening findings were reported, so no cause can be suggested. "
    "A physician should decide from the full history.",
}

SUPPORT_RANK = {"strong": 3, "moderate": 2, "weak": 1, "none": 0}
_LEVELS = ["weak", "moderate", "strong"]

ICD10_RE = re.compile(r"^[A-TV-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$")  # e.g. I21, A15, T63.0, R50.9 (U is reserved)


# ---------------------------------------------------------------------------------------------------------
# answers
# ---------------------------------------------------------------------------------------------------------
def answer_state(value: Optional[str]) -> str:
    """Y (reported), N (denied), DK (don't know), or U (not asked / skipped / unreadable)."""
    v = (value or "").strip()
    if v.upper().startswith("Y"):
        return "Y"
    if v.upper() == "N":
        return "N"
    if v.upper() == "DK":
        return "DK"
    return "U"


@dataclass
class Evidence:
    level: str  # 'insufficient' | 'limited' | 'adequate'
    asked: int  # questions that applied to this person (not skipped)
    answered: int
    reported: int  # answered Yes
    denied: int  # answered No
    unknown: int  # "don't know"
    note: str = ""
    coverage: str = "18-question screening version of the WHO form (not the full instrument)"

    def as_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


def assess_evidence(answers: Iterable[Any]) -> Evidence:
    """
    answers: objects with .status ('pending'|'answered'|'skipped') and .normalized_value.
    'insufficient' = nothing was reported, so no cause can be suggested.
    """
    asked = answered = reported = denied = unknown = 0
    for a in answers:
        if a.status == "skipped":
            continue
        asked += 1
        if a.status != "answered":
            continue
        answered += 1
        state = answer_state(a.normalized_value)
        reported += state == "Y"
        denied += state == "N"
        unknown += state == "DK"

    if reported == 0:
        level, note = "insufficient", "No symptom or event was reported, so a cause cannot be suggested."
    elif answered < 6 or (answered and unknown / answered > 0.5):
        level, note = "limited", "Few questions were answered or many were 'don't know'; treat suggestions with extra caution."
    else:
        level, note = "adequate", "Enough answers for a screening suggestion (still not a diagnosis)."
    return Evidence(level, asked, answered, reported, denied, unknown, note)


# ---------------------------------------------------------------------------------------------------------
# screening rules
# ---------------------------------------------------------------------------------------------------------
@dataclass
class Rule:
    cause: str
    icd10: str
    key: List[str]  # at least one of these must be reported for the cause to be suggested at all
    support: List[str] = field(default_factory=list)  # each reported one raises the support a level
    against: List[str] = field(default_factory=list)  # each one answered "No" lowers the support a level
    base: str = "weak"  # support when only a key finding is present
    min_age: Optional[int] = None  # age at or above this counts as one supporting finding
    note: str = ""


RULES: List[Rule] = [
    Rule("Acute myocardial infarction / Ischaemic heart disease", "I21", key=["Id10174"],
         support=["Id10159", "Id10234"], min_age=40,
         note="Chest pain; more likely with breathlessness, a known chronic illness, or age 40+."),
    Rule("Pneumonia / acute respiratory infection", "J18", key=["Id10154", "Id10159"],
         support=["Id10147", "Id10148"], against=["Id10147"],
         note="Cough or breathlessness, more likely with fever."),
    Rule("Pulmonary tuberculosis", "A15", key=["Id10155"], support=["Id10154", "Id10147"],
         note="Chronic cough / blood in sputum, more likely with cough and fever."),
    Rule("Stroke (cerebrovascular disease)", "I64", key=["Id10214"], support=["Id10225", "Id10234"], min_age=40,
         base="moderate", note="One-sided paralysis."),
    Rule("Acute gastroenteritis / diarrhoeal disease", "A09", key=["Id10181"], support=["Id10188", "Id10197"],
         note="Diarrhoea, more likely with vomiting or abdominal pain."),
    Rule("Liver disease / acute hepatitis", "K72", key=["Id10209"], support=["Id10197", "Id10234"],
         base="moderate", note="Yellow eyes / jaundice."),
    Rule("Convulsions / seizure disorder", "R56", key=["Id10221"], support=["Id10225", "Id10234"],
         note="Convulsions or fits; cause not determined by these questions."),
    Rule("Febrile illness, unspecified", "R50", key=["Id10147"], support=["Id10148"],
         note="Fever with no other localising finding reported."),
]

_SNAKE_WORDS = ("snake", "paambu", "pambu", "பாம்பு", "cobra", "viper", "krait")


def _bump(level: str, steps: int) -> str:
    i = max(0, min(len(_LEVELS) - 1, _LEVELS.index(level) + steps))
    return _LEVELS[i]


def rank_by_rules(
    who_map: Dict[str, str],
    age_years: int,
    sex: str,
    sensitivity_flag: str = "none",
    labels: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    Up to three suggestions that have at least one reported key finding, best supported first.
    Returns [UNDETERMINED] if nothing qualifies. Never padded with unsupported causes.
    """
    labels = labels or {}
    state = {qid: answer_state(v) for qid, v in who_map.items()}
    name = lambda q: labels.get(q, q)  # noqa: E731
    found: List[Dict[str, Any]] = []

    def add(cause, icd10, level, matched, rationale):
        found.append(
            {
                "cause": cause,
                "icd10": icd10,
                "probability": None,
                "support": level,
                "matched_findings": matched,
                "rationale": rationale,
            }
        )

    for r in RULES:
        key_hit = [q for q in r.key if state.get(q) == "Y"]
        if not key_hit:
            continue
        supporting = [q for q in r.support if state.get(q) == "Y" and q not in key_hit]
        age_hit = r.min_age is not None and age_years >= r.min_age
        against = [q for q in r.against if state.get(q) == "N"]
        level = _bump(r.base, len(supporting) + (1 if age_hit else 0) - len(against))
        matched = [name(q) for q in key_hit + supporting] + ([f"Age {age_years} (≥{r.min_age})"] if age_hit else [])
        why = r.note + (f" Counts against: {', '.join(name(q) + ': No' for q in against)}." if against else "")
        add(r.cause, r.icd10, level, matched, why)

    # external causes need their own logic (free text, sensitivity)
    if state.get("Id10077") == "Y":
        details = (who_map.get("Id10078") or "").lower()
        raw = " ".join(str(v) for v in who_map.values()).lower()
        if any(w in details or w in raw for w in _SNAKE_WORDS):
            add("Venomous snakebite / envenomation", "T63", "moderate", [name("Id10077"), "Snake mentioned"],
                "Injury reported, and a snake was mentioned.")
        else:
            add("Injury / accident (external cause)", "V89", "weak", [name("Id10077")],
                "An injury or accident was reported; the type of injury is not known from these questions.")
    if sensitivity_flag == "suicide":
        add("Possible intentional self-harm", "X84", "weak", ["Family mentioned self-harm or poisoning"],
            "Needs physician and medico-legal assessment; this is a flag, not a conclusion.")
    if sex == "female" and 12 <= age_years <= 55 and state.get("Id10104") == "Y":
        add("Obstetric death (cause not specified)", "O95", "moderate", [name("Id10104")],
            "Pregnancy or recent delivery was reported; the obstetric cause is not known from these questions.")

    found.sort(key=lambda c: (-SUPPORT_RANK[c["support"]], -len(c["matched_findings"]), c["icd10"]))
    return found[:3] or [dict(UNDETERMINED)]


def evidence_lines_from_answers(answers: Iterable[Any], limit: int = 4) -> List[Dict[str, str]]:
    """The family's own words behind each reported finding (taken from the answers, not free-picked turns)."""
    lines = []
    for a in answers:
        if a.status == "answered" and answer_state(a.normalized_value) == "Y" and a.raw_value and a.evidence_turn_id:
            lines.append({"turn_id": a.evidence_turn_id, "quote": a.raw_value, "supports": a.question_label})
    return lines[:limit]


# ---------------------------------------------------------------------------------------------------------
# AI output: never trust it as-is
# ---------------------------------------------------------------------------------------------------------
_CONFIDENCE_TO_SUPPORT = {"high": "strong", "medium": "moderate", "low": "weak"}


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def sanitize_ai_result(raw: Any, family_turns: List[Dict[str, str]]) -> Dict[str, Any]:
    """
    Keep only what can be defended: valid ICD-10 shapes, at most three causes, support levels (no invented
    numbers), and evidence quotes that really appear in the family's words.
    """
    if not isinstance(raw, dict):
        return {"top3": [], "evidence_lines": []}

    top3: List[Dict[str, Any]] = []
    seen = set()
    for item in raw.get("top3") or []:
        if not isinstance(item, dict):
            continue
        icd = str(item.get("icd10") or "").strip().upper()
        cause = str(item.get("cause") or "").strip()
        if not cause or not ICD10_RE.match(icd) or icd in seen:
            continue
        seen.add(icd)
        conf = str(item.get("confidence") or "").strip().lower()
        top3.append(
            {
                "cause": cause[:200],
                "icd10": icd,
                "probability": None,  # a language model's "probability" is not a probability
                "support": _CONFIDENCE_TO_SUPPORT.get(conf, "weak"),
                "matched_findings": [],
                "rationale": (str(item.get("rationale") or "")[:300]) or None,
            }
        )
        if len(top3) == 3:
            break

    turns = {t["id"]: _norm_text(t.get("text", "")) for t in family_turns if t.get("id")}
    evidence: List[Dict[str, str]] = []
    for ev in raw.get("evidence_lines") or []:
        if not isinstance(ev, dict):
            continue
        quote = str(ev.get("quote") or "").strip()
        tid = str(ev.get("turn_id") or "")
        if quote and tid in turns and _norm_text(quote) in turns[tid]:  # must be the family's actual words
            evidence.append({"turn_id": tid, "quote": quote, "supports": str(ev.get("supports") or "")[:200]})
        if len(evidence) == 4:
            break
    return {"top3": top3, "evidence_lines": evidence}


# ---------------------------------------------------------------------------------------------------------
# comparing the two sources
# ---------------------------------------------------------------------------------------------------------
def _family(icd: str) -> str:
    return (icd or "").split(".")[0].upper()


def compare_sources(rules_top: List[Dict[str, Any]], ai_top: List[Dict[str, Any]]) -> str:
    """
    'full'    both put the same cause first
    'partial' one source's first choice is among the other's suggestions
    'none'    no overlap in the leading suggestion
    'single'  only one source produced a suggestion (nothing to compare)
    'undetermined' neither could suggest a cause
    """
    real = lambda lst: [c for c in lst if c.get("icd10") != UNDETERMINED["icd10"] and c.get("icd10")]  # noqa: E731
    a, b = real(rules_top), real(ai_top)
    if not a and not b:
        return "undetermined"
    if not a or not b:
        return "single"
    if _family(a[0]["icd10"]) == _family(b[0]["icd10"]):
        return "full"
    if _family(a[0]["icd10"]) in {_family(c["icd10"]) for c in b} or _family(b[0]["icd10"]) in {_family(c["icd10"]) for c in a}:
        return "partial"
    return "none"
