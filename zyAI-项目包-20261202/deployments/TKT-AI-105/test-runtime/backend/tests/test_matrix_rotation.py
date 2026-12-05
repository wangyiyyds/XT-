from datetime import date, timedelta

import pytest

from app.services.matrix_rotation import (
    evaluate_rotation,
    make_topic_fingerprint,
    rotation_similarity_minor,
)


TODAY = date(2026, 8, 1)
CANDIDATE = {
    "topic": "AI 内容营销入门",
    "angle_key": "beginner-guide",
    "hook_key": "three-mistakes",
    "cta_key": "save-and-follow",
    "column_key": "daily-tips",
    "case_archetype": "new-operator",
    "title_structure": "number-question",
}


def historical_record(**overrides):
    record = {
        "task_date": TODAY - timedelta(days=1),
        "topic_fingerprint": make_topic_fingerprint(CANDIDATE["topic"]),
        **{field: CANDIDATE[field] for field in CANDIDATE if field != "topic"},
    }
    record.update(overrides)
    return record


def test_topic_fingerprint_is_stable_across_spacing_and_case():
    assert make_topic_fingerprint("  AI   Content  ") == make_topic_fingerprint("ai content")


def test_same_day_topic_collision_requires_manual_review():
    decision = evaluate_rotation(
        candidate=CANDIDATE,
        task_date=TODAY,
        recent_records=[historical_record(task_date=TODAY, angle_key="another-angle")],
    )

    assert decision.requires_manual_review is True
    assert "SAME_DAY_TOPIC_COLLISION" in decision.reason_codes


def test_recent_high_similarity_requires_manual_review():
    record = historical_record(
        topic_fingerprint=make_topic_fingerprint("不同主题"),
    )

    assert rotation_similarity_minor(CANDIDATE, record) == 8571
    decision = evaluate_rotation(candidate=CANDIDATE, task_date=TODAY, recent_records=[record])
    assert decision.requires_manual_review is True
    assert decision.reason_codes == ("RECENT_HIGH_SIMILARITY",)


def test_distinct_recent_rotation_is_accepted():
    record = historical_record(
        topic_fingerprint=make_topic_fingerprint("不同主题"),
        angle_key="case-study",
        hook_key="before-after",
        cta_key="book-consultation",
        column_key="customer-stories",
        case_archetype="experienced-team",
        title_structure="contrast",
    )

    decision = evaluate_rotation(candidate=CANDIDATE, task_date=TODAY, recent_records=[record])

    assert decision.requires_manual_review is False
    assert decision.similarity_score_minor == 0
    assert decision.reason_codes == ()


def test_incomplete_candidate_fails_closed():
    decision = evaluate_rotation(
        candidate={**CANDIDATE, "hook_key": ""},
        task_date=TODAY,
        recent_records=[],
    )

    assert decision.requires_manual_review is True
    assert decision.reason_codes == ("ROTATION_FACTS_INCOMPLETE",)


def test_incomplete_history_fails_closed_instead_of_silently_skipping():
    record = historical_record()
    del record["cta_key"]

    decision = evaluate_rotation(candidate=CANDIDATE, task_date=TODAY, recent_records=[record])

    assert decision.requires_manual_review is True
    assert decision.reason_codes == ("ROTATION_HISTORY_INCOMPLETE",)


MISSING = object()


@pytest.mark.parametrize("bad_fingerprint", [MISSING, "", "a" * 63, "g" * 64])
def test_missing_or_malformed_history_fingerprint_fails_closed(bad_fingerprint):
    malformed = historical_record(angle_key="different-angle")
    if bad_fingerprint is MISSING:
        del malformed["topic_fingerprint"]
    else:
        malformed["topic_fingerprint"] = bad_fingerprint
    prior_similarity = historical_record(topic_fingerprint=make_topic_fingerprint("不同主题"))

    decision = evaluate_rotation(
        candidate=CANDIDATE,
        task_date=TODAY,
        recent_records=[prior_similarity, malformed],
    )

    assert decision.requires_manual_review is True
    assert decision.reason_codes == ("ROTATION_HISTORY_INCOMPLETE",)
    assert decision.similarity_score_minor == 8571
