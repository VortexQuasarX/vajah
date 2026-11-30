import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.call_service import parse_age, parse_name, parse_relation, parse_sex, parse_yes_no


# ---- reading spoken details ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "said,expected",
    [
        ("my father", ("child", "male")), ("I lost my mother", ("child", "female")), ("my grandfather", ("other", "male")),
        ("my wife passed", ("spouse", "female")), ("en appa", ("child", "male")), ("என் அம்மா", ("child", "female")),
        ("என் பெரியம்மா", ("other", "female")),  # aunt, although the word contains 'amma'
        ("எங்கள் சித்தப்பா", ("other", "male")), ("my grandson", None), ("a friend", ("other", None)),
        ("the person next door was very kind", None),  # 'person' must not be read as 'son'
    ],
)
def test_relation(said, expected):
    assert parse_relation(said) == expected


@pytest.mark.parametrize(
    "said,expected",
    [("65", 65), ("அவருக்கு 65 வயது", 65), ("he was sixty five years old", 65), ("seventy", 70), ("about 80 years", 80),
     ("65 or 66", None), ("I am not sure", None), ("six months", 0)],
)
def test_age_is_never_guessed(said, expected):
    assert parse_age(said) == expected


def test_sex_name_and_yes_no():
    assert (parse_sex("a woman"), parse_sex("ஆண்"), parse_sex("hmm")) == ("female", "male", None)
    assert parse_name("His name is Murugan.") == "Murugan"
    assert parse_name("அவர் பெயர் முருகன்") == "முருகன்"
    assert parse_name("skip") == "" and parse_name("தெரியாது") == ""
    assert parse_name("well he was a very good man who worked hard") is None
    assert (parse_yes_no("yes I was there"), parse_yes_no("I was not there"), parse_yes_no("hmm")) == (True, False, None)


# ---- the whole call -------------------------------------------------------------------------------------------
class Call:
    def __init__(self, client, name, lang="en-IN"):
        res = client.post("/api/auth/signup", json={"username": name, "password": "a fine passphrase 1", "role": "user", "full_name": name})
        self.client, self.h = client, {"Authorization": f"Bearer {res.json()['access_token']}"}
        self.id = client.post("/api/cases/call", json={"language_code": lang}, headers=self.h).json()["id"]

    def start(self):
        return self.client.post(f"/api/interview/{self.id}/start", headers=self.h).json()

    def say(self, text, qid=None):
        data = {"text_input": text, **({"current_question_id": qid} if qid else {})}
        res = self.client.post(f"/api/interview/{self.id}/turn", headers=self.h, data=data)
        assert res.status_code == 200, res.text
        return res.json()

    def case(self):
        return self.client.get(f"/api/cases/{self.id}", headers=self.h).json()


def test_consent_comes_first_then_details_then_health_questions_then_summary_then_doctor():
    with TestClient(app) as client:
        call = Call(client, "call_full")
        before = call.case()
        assert (before["age_years"], before["sex"], before["deceased_name"], before["consent_status"]) == (0, "unknown", None, "pending")

        first = call.start()
        assert first["stage"] == "consent" and "Do you agree" in first["vajah_text_hi"]

        # a detail offered before consent is treated only as a consent reply, and is not stored
        early = call.say("my father was 65")
        assert early["stage"] == "consent" and call.case()["age_years"] == 0

        r = call.say("yes")
        assert r["stage"] == "about" and "Who have you lost" in r["vajah_text_hi"]
        assert "How old" not in r["vajah_text_hi"]  # one question at a time
        assert "name" in call.say("my father")["vajah_text_hi"]
        assert "How old" in call.say("his name is Murugan")["vajah_text_hi"]
        assert "years, as a number" in call.say("he was quite old")["vajah_text_hi"]  # unclear -> asked again
        r = call.say("65")
        assert "with them" in r["vajah_text_hi"]  # sex already known from "father": not asked
        r = call.say("yes I was there")
        assert "your father, Murugan, 65 years old, a man" in r["vajah_text_hi"]
        assert r["stage"] == "about" and r["next_who_question_id"] is None

        r = call.say("yes")
        assert r["stage"] == "questions" and r["next_who_question_id"] == "Id10019"
        c = call.case()
        assert (c["age_years"], c["sex"], c["deceased_name"], c["respondent_relation"], c["respondent_present_at_death"]) == (65, "male", "Murugan", "child", True)

        qid, turns = r["next_who_question_id"], 0
        while r["stage"] == "questions":
            r = call.say("no", qid)
            qid, turns = r["next_who_question_id"], turns + 1
            assert turns < 40
        assert r["stage"] == "summary" and "Is this right" in r["vajah_text_hi"] and r["completed"] is False
        assert not any(w["who_question_id"] == "Id10104" and w["status"] == "answered" for w in r["who_answers"])  # pregnancy skipped for a man

        r = call.say("he did have a fever")  # a spoken correction, then the summary is read again
        assert r["stage"] == "summary" and call.case()["readback_confirmed"] is False
        r = call.say("yes")
        assert r["stage"] == "doctor" and call.case()["readback_confirmed"] is True
        r = call.say("yes")
        assert r["stage"] == "done" and r["completed"] is True and "I have sent it to" in r["vajah_text_hi"]
        invites = client.get(f"/api/cases/{call.id}/invites", headers=call.h).json()
        assert [i["status"] for i in invites] == ["pending"]


def test_saying_no_to_the_details_goes_through_them_again():
    with TestClient(app) as client:
        call = Call(client, "call_redo")
        call.start()
        for text in ("yes", "my aunt", "skip", "50", "yes"):  # 'aunt' already gives the sex
            r = call.say(text)
        assert "your relative, 50 years old, a woman" in r["vajah_text_hi"]
        r = call.say("no")
        assert "go through it again" in r["vajah_text_hi"] and "Who have you lost" in r["vajah_text_hi"]
        c = call.case()
        assert (c["age_years"], c["sex"], c["respondent_relation"]) == (0, "unknown", "family_member")


def test_sex_is_asked_when_the_relation_does_not_tell_it():
    with TestClient(app) as client:
        call = Call(client, "call_sex")
        call.start()
        for text in ("yes", "a friend", "skip"):
            call.say(text)
        assert "man or a woman" in call.say("44")["vajah_text_hi"]
        assert "with them" in call.say("a woman")["vajah_text_hi"]


def test_a_child_under_twelve_ends_the_call_gently():
    with TestClient(app) as client:
        call = Call(client, "call_child")
        call.start()
        for text in ("yes", "my son", "skip"):
            call.say(text)
        r = call.say("seven")
        assert "twelve or older" in r["vajah_text_hi"] and r["completed"] is True and call.case()["status"] == "stopped"


def test_declining_consent_ends_the_call_with_nothing_stored():
    with TestClient(app) as client:
        call = Call(client, "call_no")
        call.start()
        r = call.say("no")
        assert r["stage"] == "ended" and r["completed"] is True
        c = call.case()
        assert c["consent_status"] == "declined" and c["age_years"] == 0


def test_a_dropped_call_resumes_at_the_same_question():
    with TestClient(app) as client:
        call = Call(client, "call_resume", lang="ta-IN")
        call.start()
        call.say("ஆம்")
        call.say("என் அப்பா")
        again = call.start()
        assert again["stage"] == "about" and "பெயர்" in again["vajah_text_hi"]
