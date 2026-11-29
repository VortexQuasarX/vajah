import csv
import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.services.cause_engine import ICD10_RE, rank_by_rules

logger = logging.getLogger(__name__)
R_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "r_scripts" / "run_interva5.R"


def _validate_r_output(parsed: Any) -> List[Dict[str, Any]]:
    """
    Accept the R script's output only if every item has a cause name, a valid ICD-10 code and a probability in
    [0, 1]. Anything else (including the raw getTopCOD table) is rejected so a malformed result can never reach
    a doctor's screen or crash the card. NOTE: run_interva5.R must emit {cause, icd10, probability} items; it has
    not been run end to end in this repository (R is not installed here).
    """
    if not isinstance(parsed, list) or not parsed:
        return []
    cleaned: List[Dict[str, Any]] = []
    for item in parsed[:3]:
        if not isinstance(item, dict):
            return []
        cause = str(item.get("cause") or "").strip()
        icd = str(item.get("icd10") or "").strip().upper()
        prob = item.get("probability")
        if not cause or not ICD10_RE.match(icd) or not isinstance(prob, (int, float)) or isinstance(prob, bool) or not 0 <= prob <= 1:
            return []
        cleaned.append(
            {"cause": cause, "icd10": icd, "probability": round(float(prob), 3), "support": None, "matched_findings": [], "rationale": None}
        )
    return cleaned


def run_interva5(
    who_map: Dict[str, str],
    age_years: int,
    sex: str,
    sensitivity_flag: str = "none",
    labels: Optional[Dict[str, str]] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Run openVA::InterVA5 via Rscript when R + openVA are installed and it returns a usable result; otherwise use
    the transparent screening rules. Returns (suggestions, engine_mode) where engine_mode is 'openva_r' or 'rules'.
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
            cleaned = _validate_r_output(json.loads(proc.stdout))
            if cleaned:
                return cleaned, "openva_r"
            logger.warning("Rscript InterVA5 returned an unusable result; using screening rules")
        except Exception as exc:
            logger.warning("Rscript InterVA5 failed, using screening rules: %s", exc)
        finally:
            if tmp_path:
                Path(tmp_path).unlink(missing_ok=True)

    return rank_by_rules(who_map, age_years, sex, sensitivity_flag=sensitivity_flag, labels=labels), "rules"
