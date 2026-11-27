from typing import Any, Dict, List
from app.models import Case, WhoAnswer


def evaluate_benefits(
    case: Case,
    who_answers: List[WhoAnswer],
    is_main_earner: bool,
    has_bpl_card: bool,
    has_pmjjby: bool,
    has_pmsby: bool,
    has_widow: bool,
    bank_name: str = "",
) -> List[Dict[str, Any]]:
    """
    Evaluate eligibility for NFBS, PMJJBY, PMSBY, and Widow Pension.
    Uses cautious phrasing ('may be eligible') — never promises payout.
    """
    who_map = {w.who_question_id: (w.normalized_value or "") for w in who_answers}
    is_accidental = (
        case.sensitivity_flag == "accident"
        or str(who_map.get("Id10077", "")).startswith("Y")
    )

    base_form = {
        "deceased_name": case.deceased_name or "Not recorded",
        "age_years": case.age_years,
        "sex": case.sex,
        "claimant_relation": case.respondent_relation,
        "bank_name": bank_name or "To be verified from passbook",
    }

    claims: List[Dict[str, Any]] = []

    # 1. National Family Benefit Scheme (NFBS) — Rs 20,000
    if is_main_earner and has_bpl_card and 18 <= case.age_years <= 59:
        nfbs_status = "likely_eligible"
        nfbs_reason = "May be eligible: BPL household and primary breadwinner aged 18-59."
    elif is_main_earner and 18 <= case.age_years <= 59:
        nfbs_status = "needs_verification"
        nfbs_reason = "May be eligible if BPL/Antyodaya ration card is verified."
    else:
        nfbs_status = "not_eligible"
        nfbs_reason = "Requires BPL status and primary breadwinner aged 18-59."

    claims.append({
        "scheme_code": "NFBS",
        "scheme_name": "National Family Benefit Scheme (NFBS)",
        "amount_inr": 20000,
        "eligibility_status": nfbs_status,
        "eligibility_reason": nfbs_reason,
        "prefilled_form": {**base_form, "scheme": "NFBS", "bpl_card_holder": has_bpl_card},
        "required_docs": [
            {"doc": "Death Certificate (இறப்புச் சான்றிதழ்)", "checked": False},
            {"doc": "BPL / Family Ration Card (குடும்ப அட்டை / BPL)", "checked": False},
            {"doc": "Deceased Age Proof & Claimant Aadhaar", "checked": False},
            {"doc": "Claimant Bank Passbook", "checked": False},
        ],
    })

    # 2. PMJJBY — Rs 2,00,000 (Death from any cause)
    if has_pmjjby and 18 <= case.age_years <= 55:
        pmjjby_status = "likely_eligible"
        pmjjby_reason = "May be eligible: Enrolled in PMJJBY (covers death from any cause)."
    elif has_pmjjby:
        pmjjby_status = "needs_verification"
        pmjjby_reason = "Bank enrollment reported; verify policy active status."
    else:
        pmjjby_status = "needs_verification"
        pmjjby_reason = "Check bank passbook for ₹436 annual PMJJBY auto-debit."

    claims.append({
        "scheme_code": "PMJJBY",
        "scheme_name": "Pradhan Mantri Jeevan Jyoti Bima Yojana (PMJJBY)",
        "amount_inr": 200000,
        "eligibility_status": pmjjby_status,
        "eligibility_reason": pmjjby_reason,
        "prefilled_form": {**base_form, "scheme": "PMJJBY", "enrolled": has_pmjjby},
        "required_docs": [
            {"doc": "Death Certificate", "checked": False},
            {"doc": "Bank Passbook showing PMJJBY ₹436 debit", "checked": False},
            {"doc": "PMJJBY Claim Form & Discharge Receipt", "checked": False},
            {"doc": "Nominee Aadhaar & Bank Account", "checked": False},
        ],
    })

    # 3. PMSBY — Rs 2,00,000 (Accidental death)
    if has_pmsby and is_accidental and 18 <= case.age_years <= 70:
        pmsby_status = "likely_eligible"
        pmsby_reason = "May be eligible: Accidental death reported with PMSBY enrollment."
    elif is_accidental:
        pmsby_status = "needs_verification"
        pmsby_reason = "Accidental death reported; check bank passbook for ₹20 PMSBY debit."
    else:
        pmsby_status = "not_eligible"
        pmsby_reason = "Applies to accidental deaths only."

    claims.append({
        "scheme_code": "PMSBY",
        "scheme_name": "Pradhan Mantri Suraksha Bima Yojana (PMSBY)",
        "amount_inr": 200000,
        "eligibility_status": pmsby_status,
        "eligibility_reason": pmsby_reason,
        "prefilled_form": {**base_form, "scheme": "PMSBY", "accidental_death": is_accidental},
        "required_docs": [
            {"doc": "Death Certificate", "checked": False},
            {"doc": "FIR / Police Panchnama / Post-mortem Report", "checked": False},
            {"doc": "Bank Passbook showing PMSBY ₹20 debit", "checked": False},
            {"doc": "Nominee Aadhaar & Bank Details", "checked": False},
        ],
    })

    # 4. Widow Pension (Monthly)
    if has_widow:
        widow_status = "likely_eligible" if has_bpl_card else "needs_verification"
        widow_reason = "May be eligible for monthly state/central widow pension (subject to income verification)."
    else:
        widow_status = "not_eligible"
        widow_reason = "Applies when a surviving spouse (widow) is present."

    claims.append({
        "scheme_code": "WIDOW_PENSION",
        "scheme_name": "Widow Pension Scheme (விதவை ஓய்வூதியம்)",
        "amount_inr": 1500,
        "eligibility_status": widow_status,
        "eligibility_reason": widow_reason,
        "prefilled_form": {**base_form, "scheme": "WIDOW_PENSION", "has_widow": has_widow},
        "required_docs": [
            {"doc": "Husband's Death Certificate", "checked": False},
            {"doc": "Widow's Aadhaar & Age Proof", "checked": False},
            {"doc": "Income / BPL Certificate", "checked": False},
            {"doc": "Widow's Bank Passbook & Photo", "checked": False},
        ],
    })

    return claims
