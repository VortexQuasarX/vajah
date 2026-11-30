import json
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import interva_service
from app.services.cause_engine import (
    UNDETERMINED,
    assess_evidence,
    compare_sources,
    rank_by_rules,
    sanitize_ai_result,
)

IDS = ["Id10019", "Id10077", "Id10078", "Id10104", "Id10147", "Id10148", "Id10154", "Id10155", "Id10159",
       "Id10174", "Id10181", "Id10188", "Id10197", "Id10209", "Id10214", "Id10221", "Id10225", "Id10234"]


def case(**yes):
    m = {i: "N" for i in IDS}
    m.update({k: "Y" for k in yes})
    return m


def codes(result):
    return [(c["icd10"], c["support"]) for c in result]


# ---- no data, no cause -------------------------------------------------------------------------------------
@pytest.mark.parametrize("answers", [case(), {i: "DK" for i in IDS}, {}, {i: "SKIPPED" for i in IDS}])
def test_nothing_reported_means_undetermined_never_a_guess(answers):
    result = rank_by_rules(answers, 55, "male")
    assert result == [UNDETERMINED] and result[0]["icd10"] == "R99" and result[0]["support"] == "none"


def test_no_cause_is_suggested_without_its_own_key_finding_and_lists_are_never_padded():
    result = rank_by_rules(case(Id10181=1, Id10188=1), 55, "male")  # diarrhoea + vomiting
    assert codes(result) == [("A09", "moderate")]  # no heart attack / pneumonia "filler"
    assert all(c["probability"] is None for c in result)  # no invented percentages


@pytest.mark.parametrize(
    "answers,age,sex,sens,expected_first",
    [
        (case(Id10174=1, Id10159=1), 60, "male", "none", ("I21", "strong")),
        (case(Id10174=1), 30, "male", "none", ("I21", "weak")),
        (case(Id10209=1), 50, "male", "none", ("K72", "moderate")),
        (case(Id10214=1), 62, "female", "none", ("I64", "strong")),
        (case(Id10104=1), 28, "female", "none", ("O95", "moderate")),
        ({**case(Id10077=1), "Id10078": "snake bite"}, 40, "male", "none", ("T63", "moderate")),
        (case(Id10077=1), 40, "male", "none", ("V89", "weak")),
        (case(Id10147=1), 40, "male", "none", ("R50", "weak")),
    ],
)
def test_screening_rules_vignettes(answers, age, sex, sens, expected_first):
    assert codes(rank_by_rules(answers, age, sex, sens))[0] == expected_first


def test_maternal_suggestion_needs_a_woman_of_childbearing_age():
    assert rank_by_rules(case(Id10104=1), 28, "male") == [UNDETERMINED]
    assert rank_by_rules(case(Id10104=1), 70, "female") == [UNDETERMINED]


def test_a_denied_typical_finding_lowers_support():
    cough_only = codes(rank_by_rules(case(Id10154=1), 50, "male"))[0]
    with_fever = codes(rank_by_rules(case(Id10154=1, Id10147=1, Id10148=1), 50, "male"))[0]
    assert cough_only == ("J18", "weak") and with_fever == ("J18", "strong")


def test_each_suggestion_shows_the_findings_behind_it_using_question_labels():
    labels = {"Id10174": "Chest Pain", "Id10159": "Difficulty Breathing"}
    top = rank_by_rules(case(Id10174=1, Id10159=1), 60, "male", labels=labels)[0]
    assert top["matched_findings"][:2] == ["Chest Pain", "Difficulty Breathing"] and "Age 60 (≥40)" in top["matched_findings"]


def test_self_harm_is_only_a_weak_flag_for_physician_review():
    result = rank_by_rules(case(), 30, "male", sensitivity_flag="suicide")
    assert codes(result) == [("X84", "weak")] and "medico-legal" in result[0]["rationale"]


# ---- evidence -----------------------------------------------------------------------------------------------
def _ans(status, value):
    return SimpleNamespace(status=status, normalized_value=value)


def test_evidence_levels():
    none = assess_evidence([_ans("answered", "N")] * 5 + [_ans("skipped", "SKIPPED")])
    assert (none.level, none.asked, none.answered, none.reported) == ("insufficient", 5, 5, 0)

    few = assess_evidence([_ans("answered", "Y"), _ans("answered", "N"), _ans("pending", None)])
    assert few.level == "limited" and few.asked == 3

    many_dk = assess_evidence([_ans("answered", "Y")] + [_ans("answered", "DK")] * 8)
    assert many_dk.level == "limited"

    good = assess_evidence([_ans("answered", "Y (3 days)")] + [_ans("answered", "N")] * 7)
    assert good.level == "adequate" and good.reported == 1 and "18-question" in good.coverage


# ---- AI output is checked, not trusted -----------------------------------------------------------------------
TURNS = [{"id": "t1", "text": "He had chest pain since Pongal and could not breathe"}, {"id": "t2", "text": "no fever"}]


def test_ai_output_keeps_only_valid_icd_codes_and_replaces_probabilities_with_confidence():
    raw = {
        "top3": [
            {"cause": "Heart attack", "icd10": "i21", "confidence": "high", "rationale": "Chest pain and breathlessness"},
            {"cause": "Made up", "icd10": "ZZ99", "confidence": "high"},        # not a valid ICD-10 shape
            {"cause": "Duplicate", "icd10": "I21.9", "confidence": "low"},      # same code family listed twice? kept distinct code
            {"cause": "Pneumonia", "icd10": "J18", "confidence": "banana", "probability": 0.99},
            {"cause": "Extra", "icd10": "A15", "confidence": "low"},
            {"cause": "Fourth", "icd10": "K72", "confidence": "low"},
        ]
    }
    clean = sanitize_ai_result(raw, TURNS)["top3"]
    assert [c["icd10"] for c in clean] == ["I21", "I21.9", "J18"]  # invalid dropped, capped at three
    assert clean[0]["support"] == "strong" and clean[2]["support"] == "weak"  # unknown confidence -> weak
    assert all(c["probability"] is None for c in clean)  # the model's number is never shown as a probability


def test_ai_quotes_must_appear_verbatim_in_the_family_transcript():
    raw = {
        "top3": [],
        "evidence_lines": [
            {"turn_id": "t1", "quote": "chest pain since Pongal", "supports": "Chest pain"},          # real
            {"turn_id": "t1", "quote": "  CHEST   pain since pongal ", "supports": "case/space ok"},  # same words, messy spacing
            {"turn_id": "t1", "quote": "he vomited blood", "supports": "invented"},                   # not said
            {"turn_id": "t2", "quote": "chest pain", "supports": "wrong turn"},                        # real words, wrong turn
            {"turn_id": "nope", "quote": "no fever", "supports": "unknown turn"},
        ],
    }
    lines = sanitize_ai_result(raw, TURNS)["evidence_lines"]
    assert [l["quote"].strip() for l in lines] == ["chest pain since Pongal", "CHEST   pain since pongal"]


@pytest.mark.parametrize("junk", [None, [], "text", {"top3": "x"}, {"top3": [None, 5, "a"]}, {"top3": [{"icd10": "I21"}]}])
def test_ai_junk_is_survivable(junk):
    assert sanitize_ai_result(junk, TURNS) == {"top3": [], "evidence_lines": []}


# ---- comparing sources ---------------------------------------------------------------------------------------
def c(icd):
    return {"icd10": icd, "cause": icd}


def test_comparing_sources():
    assert compare_sources([c("I21")], [c("I21.9"), c("J18")]) == "full"
    assert compare_sources([c("I21"), c("J18")], [c("J18.0")]) == "partial"
    assert compare_sources([c("A09")], [c("I21"), c("J18")]) == "none"
    assert compare_sources([c("A09")], []) == "single"
    assert compare_sources([UNDETERMINED], []) == "undetermined"
    assert compare_sources([UNDETERMINED], [c("I21")]) == "single"  # "can't tell" is not a disagreement


# ---- the real InterVA5 path cannot inject garbage -------------------------------------------------------------
GOOD_R = [{"cause": "Pneumonia", "icd10": "J18", "probability": 0.6}, {"cause": "TB", "icd10": "A15", "probability": 0.3}]


@pytest.mark.parametrize(
    "bad",
    [
        [{"cause": "x", "probability": 0.5}],                                   # no ICD-10
        [{"cause": "x", "icd10": "nonsense", "probability": 0.5}],
        [{"cause": "x", "icd10": "J18", "probability": 1.5}],                   # not a probability
        [{"cause": "x", "icd10": "J18", "probability": True}],
        [{"ID": "case1", "cause1": "Pneumonia", "likelihood1": 0.6}],           # the raw getTopCOD table
        "garbage", {}, [],
    ],
)
def test_malformed_r_output_is_rejected(bad):
    assert interva_service._validate_r_output(bad) == []


def _fake_r(monkeypatch, stdout=None, error=None):
    monkeypatch.setattr(interva_service.shutil, "which", lambda _: "/usr/bin/Rscript")

    def run(*a, **k):
        if error:
            raise error
        return SimpleNamespace(stdout=stdout)

    monkeypatch.setattr(interva_service.subprocess, "run", run)


def test_good_r_output_is_used_and_labelled(monkeypatch):
    _fake_r(monkeypatch, stdout=json.dumps(GOOD_R))
    top, mode = interva_service.run_interva5(case(Id10154=1), 50, "male")
    assert mode == "openva_r" and top[0]["icd10"] == "J18" and top[0]["probability"] == 0.6


@pytest.mark.parametrize("fault", ["badjson", "malformed", "crash", "timeout"])
def test_any_r_failure_falls_back_to_the_screening_rules(monkeypatch, fault):
    if fault == "badjson":
        _fake_r(monkeypatch, stdout="not json")
    elif fault == "malformed":
        _fake_r(monkeypatch, stdout=json.dumps([{"cause1": "x"}]))
    elif fault == "crash":
        _fake_r(monkeypatch, error=subprocess.CalledProcessError(1, "Rscript"))
    else:
        _fake_r(monkeypatch, error=subprocess.TimeoutExpired("Rscript", 30))
    top, mode = interva_service.run_interva5(case(Id10181=1), 50, "male")
    assert mode == "rules" and top[0]["icd10"] == "A09"


# ---- through the API ------------------------------------------------------------------------------------------
def _case_with_answers(client, owner, answers):
    cid = client.post("/api/cases", json={"entry_mode": "family", "language_code": "en-IN", "age_years": 55, "sex": "male"}, headers=owner).json()["id"]
    client.post(f"/api/interview/{cid}/start", headers=owner)
    client.post(f"/api/interview/{cid}/turn", headers=owner, data={"text_input": "yes"})
    for qid, text in answers:
        client.post(f"/api/interview/{cid}/turn", headers=owner, data={"text_input": text, "current_question_id": qid})
    return cid


def _owner_and_doctor(client, name):
    owner = {"Authorization": "Bearer " + client.post("/api/auth/signup", json={"username": name, "password": "a fine passphrase 1", "role": "user", "full_name": name}).json()["access_token"]}
    doctor = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"username": "dr_rohtak", "password": "doctor123"}).json()["access_token"]}
    return owner, doctor


def _assign(client, owner, doctor, cid):
    inv = client.post(f"/api/cases/{cid}/invites", json={"doctor_username": "dr_rohtak"}, headers=owner).json()["id"]
    client.post(f"/api/invites/{inv}/accept", headers=doctor)


def test_api_says_undetermined_when_nothing_was_reported():
    with TestClient(app) as client:
        owner, doctor = _owner_and_doctor(client, "eng_a")
        cid = _case_with_answers(client, owner, [("Id10019", "no, last week"), ("Id10077", "no injury")])
        _assign(client, owner, doctor, cid)
        card = client.post(f"/api/cases/{cid}/cause/compute", headers=doctor).json()
        assert card["interva_top3"][0]["icd10"] == "R99" and card["engine_mode"] == "insufficient"
        assert card["gemini_top3"] == [] and card["ai_status"] == "skipped"
        assert card["evidence"]["level"] == "insufficient" and card["agreement"] == "undetermined"
        assert card["disagreement_flag"] is False and card["evidence_lines"] == []


def test_api_with_symptoms_uses_rules_and_has_no_fake_second_opinion():
    with TestClient(app) as client:
        owner, doctor = _owner_and_doctor(client, "eng_b")
        cid = _case_with_answers(
            client, owner,
            [("Id10019", "no, last week"), ("Id10077", "no injury"), ("Id10147", "yes he had a fever"), ("Id10154", "yes a cough")],
        )
        _assign(client, owner, doctor, cid)
        card = client.post(f"/api/cases/{cid}/cause/compute", headers=doctor).json()
        assert card["engine_mode"] == "rules" and card["interva_top3"][0]["icd10"] == "J18"
        assert card["interva_top3"][0]["probability"] is None and card["interva_top3"][0]["matched_findings"]
        assert card["gemini_top3"] == [] and card["ai_status"] == "unavailable"  # no API key in tests: not faked
        assert card["agreement"] == "single" and card["disagreement_flag"] is False
        assert card["evidence"]["level"] == "limited" and card["evidence"]["reported"] == 2
        quotes = {l["quote"] for l in card["evidence_lines"]}
        assert quotes and all(q in ("yes he had a fever", "yes a cough") for q in quotes)  # the family's own words for reported findings
        assert "I need to stop" not in " ".join(quotes)


def test_validate_r_output_contract():
    from app.services.interva_service import _validate_r_output

    valid = _validate_r_output([
        {"cause": "Ischaemic heart disease", "icd10": "i21", "probability": 0.62},
        {"cause": "Acute respiratory infection", "icd10": "J18", "probability": 0.25},
    ])
    assert len(valid) == 2
    assert valid[0]["icd10"] == "I21"
    assert valid[0]["probability"] == 0.62

    # Raw getTopCOD output without valid ICD-10 / probability is cleanly rejected
    assert _validate_r_output([{"ID": "case1", "cause1": "Heart disease"}]) == []
    assert _validate_r_output([{"cause": "Heart", "icd10": "INVALID", "probability": 0.5}]) == []
