"""A fingerprint of the recorded WHO answers, taken when a doctor signs, so later changes are detectable."""
import hashlib
import json
from typing import Iterable, Tuple

from app.models import WhoAnswer


def snapshot_answers(answers: Iterable[WhoAnswer]) -> Tuple[str, str]:
    """Return (sha256 digest, canonical JSON snapshot) of every answer: id, status, value and the evidence text."""
    rows = sorted(
        ([a.who_question_id, a.status, a.normalized_value, a.raw_value] for a in answers),
        key=lambda r: r[0],
    )
    snapshot = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest(), snapshot
