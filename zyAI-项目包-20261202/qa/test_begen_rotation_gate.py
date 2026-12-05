"""Independent read-only gate for the frozen BE-GEN rotation service."""

from datetime import date, timedelta

from app.services.matrix_rotation import evaluate_rotation, make_topic_fingerprint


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


def _record(**overrides):
    record = {
        "task_date": TODAY - timedelta(days=1),
        "topic_fingerprint": make_topic_fingerprint(CANDIDATE["topic"]),
        **{key: value for key, value in CANDIDATE.items() if key != "topic"},
    }
    record.update(overrides)
    return record


def test_same_day_collision_and_recent_similarity_both_require_review():
    decision = evaluate_rotation(
        candidate=CANDIDATE,
        task_date=TODAY,
        recent_records=[_record(task_date=TODAY)],
    )

    assert decision.requires_manual_review is True
    assert decision.reason_codes == ("SAME_DAY_TOPIC_COLLISION", "RECENT_HIGH_SIMILARITY")


def test_candidate_and_history_missing_facts_fail_closed():
    candidate_result = evaluate_rotation(
        candidate={**CANDIDATE, "cta_key": ""}, task_date=TODAY, recent_records=[]
    )
    incomplete_history = _record()
    del incomplete_history["hook_key"]
    history_result = evaluate_rotation(
        candidate=CANDIDATE, task_date=TODAY, recent_records=[incomplete_history]
    )

    assert candidate_result.reason_codes == ("ROTATION_FACTS_INCOMPLETE",)
    assert history_result.reason_codes == ("ROTATION_HISTORY_INCOMPLETE",)
    assert candidate_result.requires_manual_review is True
    assert history_result.requires_manual_review is True


def test_agent_history_must_be_prefiltered_by_the_authenticated_caller():
    agent_a_records = [
        _record(
            topic_fingerprint=make_topic_fingerprint("不同主题"),
            angle_key="case-study",
            hook_key="before-after",
            cta_key="book-consultation",
            column_key="customer-stories",
            case_archetype="experienced-team",
            title_structure="contrast",
            agent_id="agent-a",
        )
    ]
    agent_b_collision = _record(task_date=TODAY, agent_id="agent-b")

    isolated = evaluate_rotation(
        candidate=CANDIDATE, task_date=TODAY, recent_records=agent_a_records
    )
    contaminated = evaluate_rotation(
        candidate=CANDIDATE,
        task_date=TODAY,
        recent_records=[*agent_a_records, agent_b_collision],
    )

    assert isolated.requires_manual_review is False
    assert contaminated.requires_manual_review is True
    assert "SAME_DAY_TOPIC_COLLISION" in contaminated.reason_codes
