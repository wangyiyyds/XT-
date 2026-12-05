import pytest

from app.services.content_marketing_contract import (
    ACTUAL_CITATION_FIELDS,
    CLIENT_OWNERSHIP_FIELDS,
    DEFINITION_TRANSITIONS,
    IMMUTABLE_VERSION_RESOURCES,
    KNOWLEDGE_SELECTION_FIELDS,
    PACKAGE_TRANSITIONS,
    REAL_PUBLISH_FIELDS,
    TASK_TRANSITIONS,
    ContentPackageStatus,
    ContentContractViolation,
    ContractErrorCode,
    DailyTaskStatus,
    DefinitionStatus,
    IdempotencyAction,
    assert_definition_transition,
    assert_package_transition,
    assert_task_transition,
    make_idempotency_scope,
    validate_actual_citations,
    validate_client_payload,
)


def test_task_contract_accepts_every_declared_transition():
    for current, targets in TASK_TRANSITIONS.items():
        for target in targets:
            assert_task_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (DailyTaskStatus.DRAFT, DailyTaskStatus.SUCCEEDED),
        (DailyTaskStatus.QUEUED, DailyTaskStatus.SUCCEEDED),
        (DailyTaskStatus.FAILED, DailyTaskStatus.SUCCEEDED),
        (DailyTaskStatus.SUCCEEDED, DailyTaskStatus.QUEUED),
        (DailyTaskStatus.CANCELLED, DailyTaskStatus.RUNNING),
    ],
)
def test_task_contract_rejects_skipped_or_terminal_transitions(current, target):
    with pytest.raises(ContentContractViolation) as error:
        assert_task_transition(current, target)

    assert error.value.code == ContractErrorCode.INVALID_TASK_TRANSITION


def test_unknown_task_status_has_stable_error_code():
    with pytest.raises(ContentContractViolation) as error:
        assert_task_transition("unknown", DailyTaskStatus.QUEUED)

    assert error.value.code == ContractErrorCode.UNKNOWN_STATUS


def test_package_contract_accepts_every_declared_transition():
    for current, targets in PACKAGE_TRANSITIONS.items():
        for target in targets:
            assert_package_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ContentPackageStatus.DRAFT, ContentPackageStatus.CONFIRMED),
        (ContentPackageStatus.CONFIRMED, ContentPackageStatus.DRAFT),
        (ContentPackageStatus.EVIDENCE_REQUIRED, ContentPackageStatus.CONFIRMED),
    ],
)
def test_package_contract_rejects_bypassing_review_or_terminal_transition(current, target):
    with pytest.raises(ContentContractViolation) as error:
        assert_package_transition(current, target)

    assert error.value.code == ContractErrorCode.INVALID_PACKAGE_TRANSITION


def test_definition_contract_accepts_every_declared_transition():
    for current, targets in DEFINITION_TRANSITIONS.items():
        for target in targets:
            assert_definition_transition(current, target)


def test_archived_definition_cannot_be_reactivated():
    with pytest.raises(ContentContractViolation) as error:
        assert_definition_transition(
            DefinitionStatus.ARCHIVED,
            DefinitionStatus.ACTIVE,
        )

    assert error.value.code == ContractErrorCode.INVALID_DEFINITION_TRANSITION


@pytest.mark.parametrize("field", sorted(CLIENT_OWNERSHIP_FIELDS))
def test_client_cannot_select_agent_ownership(field):
    with pytest.raises(ContentContractViolation) as error:
        validate_client_payload({field: 999})

    assert error.value.code == ContractErrorCode.CLIENT_OWNERSHIP_FIELD


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (
            {"delivery": {"auto_publish": True}},
            ContractErrorCode.REAL_PUBLISH_FIELD,
        ),
        (
            {"steps": [{"credentials": {"access_token": "not-stored"}}]},
            ContractErrorCode.REAL_PUBLISH_FIELD,
        ),
        (
            {"context": {"agent_id": 999}},
            ContractErrorCode.CLIENT_OWNERSHIP_FIELD,
        ),
    ],
)
def test_client_forbidden_fields_are_rejected_at_any_nesting_level(payload, expected_code):
    with pytest.raises(ContentContractViolation) as error:
        validate_client_payload(payload)

    assert error.value.code == expected_code


@pytest.mark.parametrize("field", sorted(REAL_PUBLISH_FIELDS))
def test_matrix_contract_cannot_trigger_real_publication(field):
    with pytest.raises(ContentContractViolation) as error:
        validate_client_payload({field: True})

    assert error.value.code == ContractErrorCode.REAL_PUBLISH_FIELD


def test_idempotency_scope_is_server_owned_and_action_specific():
    create_scope = make_idempotency_scope(
        authenticated_agent_id=7,
        action=IdempotencyAction.CREATE_TASK,
        idempotency_key=" request-001 ",
    )
    retry_scope = make_idempotency_scope(
        authenticated_agent_id=7,
        action=IdempotencyAction.RETRY_TASK,
        idempotency_key="request-001",
    )

    assert create_scope == "agent:7:create_task:request-001"
    assert retry_scope == "agent:7:retry_task:request-001"
    assert create_scope != retry_scope


def test_unknown_idempotency_action_has_stable_error_code():
    with pytest.raises(ContentContractViolation) as error:
        make_idempotency_scope(
            authenticated_agent_id=7,
            action="unknown",
            idempotency_key="request-001",
        )

    assert error.value.code == ContractErrorCode.UNKNOWN_ACTION


def test_selection_snapshot_and_actual_citation_are_distinct_contracts():
    assert set(KNOWLEDGE_SELECTION_FIELDS) == {"knowledge_base_id", "revision"}
    assert "generation_id" not in KNOWLEDGE_SELECTION_FIELDS
    assert "generation_id" in ACTUAL_CITATION_FIELDS
    assert "used_fragment_count" in ACTUAL_CITATION_FIELDS


def test_zero_used_fragments_cannot_be_saved_as_actual_citation():
    citation = {field: "value" for field in ACTUAL_CITATION_FIELDS}
    citation["matched_fragment_count"] = 2
    citation["used_fragment_count"] = 0

    with pytest.raises(ContentContractViolation) as error:
        validate_actual_citations([citation])

    assert error.value.code == ContractErrorCode.INVALID_CITATION


def test_complete_used_fragment_snapshot_is_an_actual_citation():
    citation = {field: "value" for field in ACTUAL_CITATION_FIELDS}
    citation["matched_fragment_count"] = 2
    citation["used_fragment_count"] = 1

    validate_actual_citations([citation])


def test_versioned_rules_and_identities_are_immutable_resources():
    assert IMMUTABLE_VERSION_RESOURCES == {
        "content_playbook_version",
        "matrix_identity_version",
    }
