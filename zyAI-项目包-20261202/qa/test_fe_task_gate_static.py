"""Static independent review of the frozen TKT-AI-101-FE task gate."""

from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
FRONTEND = PROJECT / "frontend" / "src"


def _read(relative: str) -> str:
    return (FRONTEND / relative).read_text(encoding="utf-8")


def test_real_task_paths_and_idempotency_headers_are_wired():
    api = _read("api/contentMarketing.ts")

    assert "`${BASE_PATH}/tasks`" in api
    assert "`${BASE_PATH}/tasks/${taskId}`" in api
    assert "`${BASE_PATH}/tasks/${taskId}/queue`" in api
    assert "`${BASE_PATH}/tasks/${taskId}/retry`" in api
    assert '"Idempotency-Key": idempotencyKey' in api


def test_store_clears_forbidden_data_and_rejects_stale_task_responses():
    store = _read("stores/contentMarketing.ts")

    assert 'return { status: "forbidden", data: null' in store
    assert "const request = ++taskRequest" in store
    assert "if (request === taskRequest) task.value" in store
    assert "const previous = task.value.data?.id === taskId ? task.value.data : null" in store


def test_status_actions_and_revision_citation_types_are_separate():
    create = _read("views/content/MatrixDailyCreateView.vue")
    task = _read("views/content/MatrixDailyTaskView.vue")
    types = _read("types/contentMarketing.ts")

    assert 'current.status !== "draft"' in create
    assert 'task.value?.status === "failed" || task.value?.status === "partial"' in task
    assert "knowledge_snapshots: DailyTaskKnowledgeSnapshot[]" in types
    assert "citations: ActualCitation[]" in types
    assert "actual_citation_count: number" in types
    assert 'capability: "matrix_worker_results"' in types


def test_current_ui_does_not_expose_placeholder_zero_as_a_real_citation_fact():
    create = _read("views/content/MatrixDailyCreateView.vue")
    task = _read("views/content/MatrixDailyTaskView.vue")

    assert "真实引用 {{ contentMarketing.task.data.actual_citation_count }} 条" not in create
    assert "实际引用：{{ task.actual_citation_count }} 条" not in task
    assert "实际引用尚未产生；选择快照不计作引用。" in create
    assert "本次未返回引用明细；选择快照不等于实际引用。" in task
    assert "结果能力仍受门禁保护" in create
    assert "生成结果暂不可用" in task


def test_unknown_result_idempotency_intent_uses_the_shared_persistent_store():
    create = _read("views/content/MatrixDailyCreateView.vue")
    task = _read("views/content/MatrixDailyTaskView.vue")
    combined = create + task

    assert create.count("getIdempotencyIntent(") == 2
    assert task.count("getIdempotencyIntent(") == 1
    assert create.count("clearIdempotencyIntent(") == 2
    assert task.count("clearIdempotencyIntent(") == 1
    assert "auth.user.id" in create
    assert "auth.user.id" in task
    assert "crypto.randomUUID()" not in combined
    assert "sessionStorage" not in combined
    assert "localStorage" not in combined


def test_responsive_source_guards_do_not_hide_overflow():
    create = _read("views/content/MatrixDailyCreateView.vue")
    task = _read("views/content/MatrixDailyTaskView.vue")

    assert "overflow-x: clip" not in create
    assert "overflow-x: clip" not in task
    assert ".van-cell__title" in create
    assert "overflow-wrap: anywhere" in create
    assert ".task-page > *" in task
    assert "min-width: 0" in create
    assert "min-width: 0" in task
    assert "@media (max-width: 389px)" in create
    assert "@media (max-width: 389px)" in task
