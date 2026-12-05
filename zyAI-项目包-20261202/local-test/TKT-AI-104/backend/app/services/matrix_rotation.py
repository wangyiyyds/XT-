"""Pure, deterministic rotation checks for matrix content candidates."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from typing import Any


ROTATION_FIELDS = (
    "angle_key",
    "hook_key",
    "cta_key",
    "column_key",
    "case_archetype",
    "title_structure",
)
SIMILARITY_REVIEW_THRESHOLD_MINOR = 8000


@dataclass(frozen=True)
class RotationDecision:
    topic_fingerprint: str
    similarity_score_minor: int
    requires_manual_review: bool
    reason_codes: tuple[str, ...]


def normalize_rotation_value(value: Any) -> str:
    return " ".join(str(value).strip().casefold().split())


def make_topic_fingerprint(topic: str) -> str:
    normalized = normalize_rotation_value(topic)
    return sha256(normalized.encode("utf-8")).hexdigest() if normalized else ""


def rotation_similarity_minor(
    candidate: Mapping[str, Any],
    historical: Mapping[str, Any],
) -> int:
    """Score exact matches across the frozen topic and six rotation dimensions."""
    candidate_values = (
        make_topic_fingerprint(str(candidate.get("topic", ""))),
        *(normalize_rotation_value(candidate.get(field, "")) for field in ROTATION_FIELDS),
    )
    historical_values = (
        str(historical.get("topic_fingerprint", "")),
        *(normalize_rotation_value(historical.get(field, "")) for field in ROTATION_FIELDS),
    )
    matches = sum(left == right for left, right in zip(candidate_values, historical_values))
    return round(matches * 10000 / len(candidate_values))


def evaluate_rotation(
    *,
    candidate: Mapping[str, Any],
    task_date: date,
    recent_records: Sequence[Mapping[str, Any]],
    review_threshold_minor: int = SIMILARITY_REVIEW_THRESHOLD_MINOR,
) -> RotationDecision:
    """Fail closed on incomplete facts, same-day topics, or recent high similarity."""
    topic_fingerprint = make_topic_fingerprint(str(candidate.get("topic", "")))
    candidate_values = [
        normalize_rotation_value(candidate.get(field, "")) for field in ROTATION_FIELDS
    ]
    if not topic_fingerprint or any(not value for value in candidate_values):
        return RotationDecision("", 0, True, ("ROTATION_FACTS_INCOMPLETE",))
    if not isinstance(task_date, date) or not 0 <= review_threshold_minor <= 10000:
        return RotationDecision(topic_fingerprint, 0, True, ("ROTATION_INPUT_INVALID",))

    highest_similarity = 0
    reasons: list[str] = []
    for record in recent_records:
        record_date = record.get("task_date")
        record_fingerprint = record.get("topic_fingerprint")
        if (
            not isinstance(record_fingerprint, str)
            or len(record_fingerprint) != 64
            or any(character not in "0123456789abcdefABCDEF" for character in record_fingerprint)
            or not isinstance(record_date, date)
            or any(not normalize_rotation_value(record.get(field, "")) for field in ROTATION_FIELDS)
        ):
            return RotationDecision(
                topic_fingerprint,
                highest_similarity,
                True,
                ("ROTATION_HISTORY_INCOMPLETE",),
            )
        if record_date == task_date and record_fingerprint == topic_fingerprint:
            reasons.append("SAME_DAY_TOPIC_COLLISION")
        score = rotation_similarity_minor(candidate, record)
        highest_similarity = max(highest_similarity, score)

    if highest_similarity >= review_threshold_minor:
        reasons.append("RECENT_HIGH_SIMILARITY")
    return RotationDecision(
        topic_fingerprint,
        highest_similarity,
        bool(reasons),
        tuple(dict.fromkeys(reasons)),
    )
