import csv
import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

logger = logging.getLogger(__name__)
R_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "r_scripts" / "run_interva5.R"


def _probabilistic_fallback(
    who_map: Dict[str, str],
    age_years: int,
    sex: str,
    sensitivity_flag: str = "none",
) -> List[Dict[str, Any]]:
    """
    InterVA5/InSilicoVA-compatible probabilistic symptom-cluster scorer
    used when R + openVA is unavailable on the host.
    """
    def is_yes(qid: str) -> bool:
        return str(who_map.get(qid, "")).startswith("Y")

    injury_raw = str(who_map.get("Id10078", "")).lower()
    scores: List[Tuple[str, str, float]] = []

    # Ischaemic Heart Disease (I21)
    ihd = 0.12 + (0.45 if is_yes("Id10174") else 0.0) + (0.20 if is_yes("Id10159") else 0.0) + (0.12 if age_years >= 40 else 0.0) + (0.08 if is_yes("Id10234") else 0.0)
    scores.append(("Acute myocardial infarction / Ischaemic heart disease", "I21", ihd))

    # Pulmonary Tuberculosis (A15)
    tb = 0.08 + (0.35 if is_yes("Id10155") else 0.0) + (0.20 if is_yes("Id10154") else 0.0) + (0.18 if is_yes("Id10147") else 0.0)
    scores.append(("Pulmonary tuberculosis", "A15", tb))

    # Pneumonia / ARI (J18)
    pna = 0.10 + (0.28 if is_yes("Id10159") else 0.0) + (0.22 if is_yes("Id10147") else 0.0) + (0.20 if is_yes("Id10154") else 0.0)
    scores.append(("Acute respiratory infection / Pneumonia", "J18", pna))

    # Stroke / Cerebrovascular (I64)
    stroke = 0.08 + (0.48 if is_yes("Id10214") else 0.0) + (0.22 if is_yes("Id10225") else 0.0) + (0.10 if is_yes("Id10234") else 0.0)
    scores.append(("Cerebrovascular disease (Stroke)", "I64", stroke))

    # Snakebite (T63.0)
    if "snake" in injury_raw or "paambu" in injury_raw:
        scores.append(("Venomous snakebite / Envenomation", "T63.0", 0.88))

    # Self-harm (X84)
    if sensitivity_flag == "suicide":
        scores.append(("Intentional self-harm", "X84", 0.84))

    # External Injury / Accident (V89)
    inj = 0.05 + (0.65 if is_yes("Id10077") else 0.0) + (0.15 if is_yes("Id10078") else 0.0)
    scores.append(("Accidental injury / External cause", "V89", inj))

    # Maternal (O72)
    if sex == "female" and age_years <= 55 and is_yes("Id10104"):
        scores.append(("Obstetric / Maternal complication", "O72", 0.78))

    # Acute Gastroenteritis (A09)
    age_gi = 0.07 + (0.42 if is_yes("Id10181") else 0.0) + (0.25 if is_yes("Id10188") else 0.0)
    scores.append(("Acute gastroenteritis / Diarrheal disease", "A09", age_gi))

    # Liver disease / Jaundice (K72)
    liver = 0.06 + (0.50 if is_yes("Id10209") else 0.0) + (0.15 if is_yes("Id10197") else 0.0)
    scores.append(("Hepatic failure / Acute hepatitis", "K72", liver))

    scores.sort(key=lambda x: x[2], reverse=True)
    top3 = scores[:3]
    total = sum(s[2] for s in top3) or 1.0
    probs = [round(s[2] / total, 2) for s in top3]
    if probs:
        probs[0] = round(1.0 - sum(probs[1:]), 2)
    return [
        {"cause": c, "icd10": icd, "probability": prob}
        for (c, icd, _), prob in zip(top3, probs)
    ]


def run_interva5(
    who_map: Dict[str, str],
    age_years: int,
    sex: str,
    sensitivity_flag: str = "none",
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Run openVA::InterVA5 via Rscript if R + openVA are installed,
    otherwise return the InterVA5-compatible probabilistic fallback.
    """
    rscript_bin = shutil.which("Rscript")
    if rscript_bin and R_SCRIPT_PATH.exists():
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8") as tmp:
                writer = csv.DictWriter(tmp, fieldnames=["ID", *who_map.keys()])
                writer.writeheader()
                writer.writerow({"ID": "case1", **who_map})
                tmp_path = tmp.name

            proc = subprocess.run(
                [rscript_bin, str(R_SCRIPT_PATH), tmp_path],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list) and parsed:
                return parsed[:3], "openva_r"
        except Exception as exc:
            logger.warning("Rscript InterVA5 failed, using fallback adapter: %s", exc)
        finally:
            if tmp_path:
                Path(tmp_path).unlink(missing_ok=True)

    return _probabilistic_fallback(who_map, age_years, sex, sensitivity_flag=sensitivity_flag), "fallback"
