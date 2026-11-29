import json
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models import BenefitClaim, Case, CauseAssessment, InterviewTurn, User, WhoAnswer
from app.services.dialogue_manager import load_who_questions


def seed_default_users(db: Session) -> None:
    """Seed one Family/User, one ASHA / Health Worker and one Doctor account for v1 if missing."""
    defaults = [
        {
            "username": "user_family",
            "password": "user123",
            "role": "user",
            "full_name": "Meena Sundaram (Family Member)",
            "district": "Chengalpattu / Pilot",
            "email": "meena.family@example.com",
            "professional_id": None,
        },
        {
            "username": "asha_rohtak",
            "password": "asha123",
            "role": "asha",
            "full_name": "Kalaivani R (Community Health Worker)",
            "district": "Chengalpattu / Pilot",
            "email": "asha.kalaivani@health.tn.gov.in",
            "professional_id": "ASHA-TN-CHP-0429",
        },
        {
            "username": "dr_rohtak",
            "password": "doctor123",
            "role": "doctor",
            "full_name": "Dr. Karthik Subramanian",
            "district": "Chengalpattu / Pilot",
            "email": "dr.karthik@health.tn.gov.in",
            "professional_id": "NMC-TN-2018-84291",
        },
    ]
    for item in defaults:
        exists = db.query(User).filter(User.username == item["username"]).first()
        if not exists:
            db.add(
                User(
                    username=item["username"],
                    password_hash=hash_password(item["password"]),
                    role=item["role"],
                    full_name=item["full_name"],
                    district=item["district"],
                    email=item.get("email"),
                    professional_id=item.get("professional_id"),
                )
            )
    db.commit()


def seed_demo_cases(db: Session) -> None:
    """Seed 10 realistic demo cases (including 45yo farmer with heart attack & PMJJBY) if DB has no cases."""
    if db.query(Case).count() > 0:
        return

    asha = db.query(User).filter(User.username == "asha_rohtak").first()
    doctor = db.query(User).filter(User.username == "dr_rohtak").first()
    if not asha or not doctor:
        return

    all_qs = {q["who_question_id"]: q["label"] for q in load_who_questions(phase1_only=False)}

    demo_specs = [
        {
            "name": "Murugan S (Farmer, PMJJBY)",
            "lang": "tanglish",
            "age": 45,
            "sex": "male",
            "relation": "spouse",
            "status": "ready_for_review",
            "sensitivity": "none",
            "quote": "Kaalaila vayal-la irundhu vandhappo nenju romba valichudhu, moochu vida kashtama irundhuchu. Bank-la PMJJBY insurance irundhuchu.",
            "answers": {"Id10077": "N", "Id10147": "N", "Id10154": "N", "Id10159": "Y (2 hours)", "Id10174": "Y (3 hours)", "Id10234": "Y"},
            "interva": [
                {"cause": "Acute myocardial infarction / Ischaemic heart disease", "icd10": "I21", "probability": 0.74},
                {"cause": "Acute respiratory infection / Pneumonia", "icd10": "J18", "probability": 0.16},
                {"cause": "Unspecified cardiac arrest", "icd10": "I46", "probability": 0.10},
            ],
            "gemini": [
                {"cause": "Acute myocardial infarction (Heart attack)", "icd10": "I21", "probability": 0.78, "rationale": "Sudden severe chest pain & dyspnea in 45yo male."},
                {"cause": "Acute coronary syndrome", "icd10": "I24", "probability": 0.14, "rationale": "Consistent with acute cardiac event."},
                {"cause": "Pulmonary embolism", "icd10": "I26", "probability": 0.08, "rationale": "Differential for acute dyspnea."},
            ],
            "disagree": False,
            "pmjjby": True,
        },
        {
            "name": "Selvamani K",
            "lang": "ta-IN",
            "age": 52,
            "sex": "male",
            "relation": "child",
            "status": "ready_for_review",
            "sensitivity": "none",
            "quote": "இரண்டு மாதமாக தொடர்ந்து இருமலும் சளியில் இரத்தமும் இருந்தது, காய்ச்சலும் இருந்தது.",
            "answers": {"Id10077": "N", "Id10147": "Y (2 months)", "Id10154": "Y (2 months)", "Id10155": "Y", "Id10159": "Y"},
            "interva": [
                {"cause": "Pulmonary tuberculosis", "icd10": "A15", "probability": 0.68},
                {"cause": "Acute respiratory infection / Pneumonia", "icd10": "J18", "probability": 0.22},
                {"cause": "Chronic obstructive pulmonary disease", "icd10": "J44", "probability": 0.10},
            ],
            "gemini": [
                {"cause": "Pulmonary tuberculosis", "icd10": "A15", "probability": 0.76, "rationale": "Chronic cough >3 weeks with hemoptysis."},
                {"cause": "Lung malignancy", "icd10": "C34", "probability": 0.14, "rationale": "Differential."},
                {"cause": "Bacterial pneumonia", "icd10": "J18", "probability": 0.10, "rationale": "Secondary infection."},
            ],
            "disagree": False,
        },
        {
            "name": "Kavitha M",
            "lang": "ta-IN",
            "age": 29,
            "sex": "female",
            "relation": "spouse",
            "status": "ready_for_review",
            "sensitivity": "maternal",
            "quote": "பிரசவத்திற்குப் பிறகு 3 நாட்களில் அதிக இரத்தப்போக்கு ஏற்பட்டு மயக்கமடைந்தார்.",
            "answers": {"Id10077": "N", "Id10104": "Y", "Id10225": "Y"},
            "interva": [
                {"cause": "Obstetric / Maternal hemorrhage", "icd10": "O72", "probability": 0.80},
                {"cause": "Puerperal sepsis", "icd10": "O85", "probability": 0.12},
                {"cause": "Eclampsia", "icd10": "O15", "probability": 0.08},
            ],
            "gemini": [
                {"cause": "Postpartum hemorrhage", "icd10": "O72", "probability": 0.85, "rationale": "Heavy bleeding & unconsciousness 3 days post-delivery."},
                {"cause": "Puerperal sepsis", "icd10": "O85", "probability": 0.10, "rationale": "Differential."},
                {"cause": "Amniotic fluid embolism", "icd10": "O88", "probability": 0.05, "rationale": "Rare differential."},
            ],
            "disagree": False,
        },
        {
            "name": "Aravind P",
            "lang": "en-IN",
            "age": 34,
            "sex": "male",
            "relation": "parent",
            "status": "signed",
            "sensitivity": "accident",
            "quote": "He met with a motorbike collision on the highway at night and suffered a severe head injury.",
            "answers": {"Id10077": "Y", "Id10078": "Y (road accident)", "Id10225": "Y"},
            "interva": [
                {"cause": "Road traffic accident", "icd10": "V89", "probability": 0.88},
                {"cause": "Traumatic brain injury", "icd10": "S06", "probability": 0.08},
                {"cause": "Internal hemorrhage", "icd10": "T79.4", "probability": 0.04},
            ],
            "gemini": [
                {"cause": "Road traffic accident / Head injury", "icd10": "V89", "probability": 0.90, "rationale": "Motorbike collision on highway."},
                {"cause": "Intracranial injury", "icd10": "S06", "probability": 0.07, "rationale": "Severe head trauma."},
                {"cause": "Hypovolemic shock", "icd10": "T79.4", "probability": 0.03, "rationale": "Secondary."},
            ],
            "disagree": False,
        },
        {
            "name": "Lakshmi N",
            "lang": "tanglish",
            "age": 64,
            "sex": "female",
            "relation": "child",
            "status": "ready_for_review",
            "sensitivity": "none",
            "quote": "Thideernu oru pakkam kai kaal marathu pochu, pesa mudiyama pochu; BP maathirai saapittu vandhaanga.",
            "answers": {"Id10077": "N", "Id10214": "Y", "Id10225": "Y", "Id10234": "Y"},
            "interva": [
                {"cause": "Cerebrovascular disease (Stroke)", "icd10": "I64", "probability": 0.72},
                {"cause": "Hypertensive heart disease", "icd10": "I11", "probability": 0.18},
                {"cause": "Unspecified neurological event", "icd10": "G98", "probability": 0.10},
            ],
            "gemini": [
                {"cause": "Acute ischaemic stroke", "icd10": "I64", "probability": 0.79, "rationale": "Sudden hemiparesis & aphasia with history of hypertension."},
                {"cause": "Intracerebral hemorrhage", "icd10": "I61", "probability": 0.15, "rationale": "Hypertensive bleed."},
                {"cause": "Transient ischaemic event", "icd10": "G45", "probability": 0.06, "rationale": "Less likely given fatal outcome."},
            ],
            "disagree": False,
        },
        {
            "name": "Raghavan T (Disagreement Demo)",
            "lang": "tanglish",
            "age": 38,
            "sex": "male",
            "relation": "spouse",
            "status": "ready_for_review",
            "sensitivity": "none",
            "quote": "High fever-oda moochu vida kashtama irundhuchu, apram nenjula konjam vali vandhuchu.",
            "answers": {"Id10077": "N", "Id10147": "Y (4 days)", "Id10148": "Y", "Id10159": "Y", "Id10174": "Y"},
            "interva": [
                {"cause": "Acute respiratory infection / Pneumonia", "icd10": "J18", "probability": 0.51},
                {"cause": "Acute myocardial infarction", "icd10": "I21", "probability": 0.34},
                {"cause": "Severe febrile illness", "icd10": "B54", "probability": 0.15},
            ],
            "gemini": [
                {"cause": "Acute myocardial infarction / Myocarditis", "icd10": "I21", "probability": 0.48, "rationale": "Chest pain + dyspnea highlighted by family."},
                {"cause": "Severe pneumonia / Sepsis", "icd10": "J18", "probability": 0.39, "rationale": "High fever with chills."},
                {"cause": "Dengue / Viral fever", "icd10": "A97", "probability": 0.13, "rationale": "Seasonal febrile differential."},
            ],
            "disagree": True,
        },
        {
            "name": "Perumal D",
            "lang": "ta-IN",
            "age": 57,
            "sex": "male",
            "relation": "spouse",
            "status": "signed",
            "sensitivity": "none",
            "quote": "கண்கள் முழுவதும் மஞ்சளாக மாறிவிட்டன, வயிற்றிலும் கடுமையான வலி இருந்தது.",
            "answers": {"Id10077": "N", "Id10197": "Y", "Id10209": "Y"},
            "interva": [
                {"cause": "Hepatic failure / Acute hepatitis", "icd10": "K72", "probability": 0.71},
                {"cause": "Chronic liver cirrhosis", "icd10": "K74", "probability": 0.20},
                {"cause": "Biliary obstruction", "icd10": "K83", "probability": 0.09},
            ],
            "gemini": [
                {"cause": "Acute hepatic failure / Viral hepatitis", "icd10": "K72", "probability": 0.74, "rationale": "Jaundice with abdominal pain."},
                {"cause": "Alcoholic liver disease", "icd10": "K70", "probability": 0.16, "rationale": "Differential."},
                {"cause": "Gallbladder sepsis", "icd10": "K81", "probability": 0.10, "rationale": "Differential."},
            ],
            "disagree": False,
        },
        {
            "name": "Senthil V",
            "lang": "tanglish",
            "age": 26,
            "sex": "male",
            "relation": "parent",
            "status": "ready_for_review",
            "sensitivity": "accident",
            "quote": "Night vayal-la paambu kadichudhu, hospital kootittu pogumbodhu mayakkam aayittaan.",
            "answers": {"Id10077": "Y", "Id10078": "Y (snakebite)", "Id10225": "Y"},
            "interva": [
                {"cause": "Venomous snakebite / Envenomation", "icd10": "T63.0", "probability": 0.86},
                {"cause": "Accidental poisoning", "icd10": "X20", "probability": 0.10},
                {"cause": "Respiratory paralysis", "icd10": "J96", "probability": 0.04},
            ],
            "gemini": [
                {"cause": "Snakebite envenomation", "icd10": "T63.0", "probability": 0.91, "rationale": "Bitten by snake in field at night."},
                {"cause": "Neurotoxic respiratory failure", "icd10": "J96", "probability": 0.06, "rationale": "Complication."},
                {"cause": "Anaphylactic shock", "icd10": "T78.2", "probability": 0.03, "rationale": "Differential."},
            ],
            "disagree": False,
        },
        {
            "name": "Meenakshi R",
            "lang": "en-IN",
            "age": 41,
            "sex": "female",
            "relation": "child",
            "status": "ready_for_review",
            "sensitivity": "none",
            "quote": "She had severe loose motion and repeated vomiting for two days and became very weak.",
            "answers": {"Id10077": "N", "Id10181": "Y (2 days)", "Id10188": "Y"},
            "interva": [
                {"cause": "Acute gastroenteritis / Diarrheal disease", "icd10": "A09", "probability": 0.77},
                {"cause": "Severe dehydration / Shock", "icd10": "E86", "probability": 0.15},
                {"cause": "Cholera", "icd10": "A00", "probability": 0.08},
            ],
            "gemini": [
                {"cause": "Acute gastroenteritis with severe dehydration", "icd10": "A09", "probability": 0.80, "rationale": "2-day profuse diarrhea and vomiting."},
                {"cause": "Hypovolemic shock", "icd10": "E86", "probability": 0.13, "rationale": "Fluid loss."},
                {"cause": "Enteric fever", "icd10": "A01", "probability": 0.07, "rationale": "Differential."},
            ],
            "disagree": False,
        },
        {
            "name": "Natarajan B (Paused)",
            "lang": "tanglish",
            "age": 60,
            "sex": "male",
            "relation": "spouse",
            "status": "paused",
            "sensitivity": "none",
            "quote": "Pongal apram udambu sari illama irundhuchu, aana ippo pesa mudiyala konjam apram pesalam.",
            "answers": {"Id10077": "N", "Id10147": "Y (after Pongal)"},
            "interva": [
                {"cause": "Unspecified febrile illness", "icd10": "R50.9", "probability": 0.55},
                {"cause": "Acute respiratory infection", "icd10": "J18", "probability": 0.25},
                {"cause": "Chronic illness complication", "icd10": "R99", "probability": 0.20},
            ],
            "gemini": [
                {"cause": "Incomplete interview — pending family readiness", "icd10": "R99", "probability": 0.60, "rationale": "Paused gently for family care."},
                {"cause": "Febrile illness", "icd10": "R50.9", "probability": 0.25, "rationale": "Reported fever."},
                {"cause": "Undetermined", "icd10": "R99", "probability": 0.15, "rationale": "More history needed."},
            ],
            "disagree": False,
        },
    ]

    for spec in demo_specs:
        case = Case(
            created_by=asha.id,
            entry_mode="asha",
            language_code=spec["lang"],
            deceased_name=spec["name"],
            age_years=spec["age"],
            sex=spec["sex"],
            respondent_relation=spec["relation"],
            respondent_present_at_death=True,
            consent_given=True,
            consent_status="given",
            consent_method="seeded",
            consent_text_version="demo",
            status=spec["status"],
            sensitivity_flag=spec["sensitivity"],
            readback_confirmed=(spec["status"] in {"ready_for_review", "signed"}),
        )
        db.add(case)
        db.flush()

        turn = InterviewTurn(
            case_id=case.id,
            turn_index=1,
            speaker="family",
            who_question_id="Id10174",
            transcript_text=spec["quote"],
            stt_provider="sarvam",
            confidence=0.92,
        )
        db.add(turn)
        db.flush()

        for qid, val in spec["answers"].items():
            db.add(
                WhoAnswer(
                    case_id=case.id,
                    who_question_id=qid,
                    question_label=all_qs.get(qid, qid),
                    raw_value=spec["quote"],
                    normalized_value=val,
                    confidence=0.9,
                    evidence_turn_id=turn.id,
                    status="answered",
                )
            )

        evidence = [{"turn_id": turn.id, "quote": spec["quote"], "supports": spec["gemini"][0]["cause"]}]
        db.add(
            CauseAssessment(
                case_id=case.id,
                interva_top3_json=json.dumps(spec["interva"]),
                gemini_top3_json=json.dumps(spec["gemini"]),
                evidence_lines_json=json.dumps(evidence),
                disagreement_flag=spec["disagree"],
                engine_mode="fallback",
                final_cause=spec["interva"][0]["cause"] if spec["status"] == "signed" else None,
                final_icd10=spec["interva"][0]["icd10"] if spec["status"] == "signed" else None,
                signed_by=doctor.id if spec["status"] == "signed" else None,
                signed_at=datetime.now(timezone.utc) if spec["status"] == "signed" else None,
            )
        )

        if spec.get("pmjjby"):
            db.add(
                BenefitClaim(
                    case_id=case.id,
                    scheme_code="PMJJBY",
                    scheme_name="Pradhan Mantri Jeevan Jyoti Bima Yojana (PMJJBY)",
                    amount_inr=200000,
                    eligibility_status="likely_eligible",
                    eligibility_reason="May be eligible: Enrolled bank account holder aged 18-50; covers death from any cause.",
                    prefilled_form_json=json.dumps({"deceased_name": spec["name"], "age": spec["age"], "claimant_relation": spec["relation"]}),
                    required_docs_json=json.dumps([
                        {"doc": "Death Certificate", "checked": False},
                        {"doc": "Bank Passbook / PMJJBY Enrollment Proof", "checked": False},
                        {"doc": "Nominee Aadhaar & Bank Details", "checked": False},
                    ]),
                    claim_status="drafted",
                )
            )

    db.commit()
