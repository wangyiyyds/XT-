import os
import sqlite3
import subprocess
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "4a7d6e3c921b"
QUOTA_PREVIOUS_REVISION = "e31f4a7c902d"
MATRIX_TABLES = {
    "content_playbooks",
    "content_playbook_versions",
    "matrix_identities",
    "matrix_identity_versions",
    "daily_content_tasks",
    "daily_content_task_targets",
    "daily_task_knowledge_snapshots",
    "marketing_content_packages",
    "content_citations",
    "content_claim_evidence",
    "content_rotation_records",
    "content_idempotency_records",
}


def run_alembic(database_path: Path, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite+aiosqlite:///{database_path.resolve().as_posix()}"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(BACKEND_ROOT / "alembic.ini"),
            *arguments,
        ],
        cwd=BACKEND_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


def table_names(connection: sqlite3.Connection) -> set[str]:
    return {
        row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def column_names(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info('{table}')")}


def unique_indexes(connection: sqlite3.Connection, table: str) -> set[tuple[str, ...]]:
    result: set[tuple[str, ...]] = set()
    for index_row in connection.execute(f"PRAGMA index_list('{table}')"):
        if not index_row[2]:
            continue
        columns = tuple(
            row[2] for row in connection.execute(f"PRAGMA index_info('{index_row[1]}')")
        )
        result.add(columns)
    return result


def composite_foreign_keys(
    connection: sqlite3.Connection, table: str
) -> set[tuple[str, tuple[tuple[str, str], ...]]]:
    grouped: dict[tuple[int, str], list[tuple[int, str, str]]] = {}
    for row in connection.execute(f"PRAGMA foreign_key_list('{table}')"):
        grouped.setdefault((row[0], row[2]), []).append((row[1], row[3], row[4]))
    return {
        (
            referenced_table,
            tuple((source, target) for _, source, target in sorted(columns)),
        )
        for (_, referenced_table), columns in grouped.items()
    }


def test_empty_database_upgrade_downgrade_and_reupgrade(tmp_path):
    database_path = tmp_path / "matrix-migration.db"

    run_alembic(database_path, "upgrade", "head")
    run_alembic(database_path, "check")
    with sqlite3.connect(database_path) as connection:
        assert MATRIX_TABLES <= table_names(connection)
        assert "revision" in column_names(connection, "knowledge_bases")
        assert "auth_version" in column_names(connection, "agents")
        assert "attempt_count" in column_names(connection, "verification_codes")


def test_monthly_quota_migration_updates_only_the_former_default(tmp_path):
    database_path = tmp_path / "monthly-quota-migration.db"
    run_alembic(database_path, "upgrade", QUOTA_PREVIOUS_REVISION)

    with sqlite3.connect(database_path) as connection:
        connection.executemany(
            """
            INSERT INTO agents (
                phone, password_hash, nickname, plan_type, monthly_quota,
                used_quota, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "13800000991",
                    "hash",
                    "旧默认额度",
                    "free",
                    20,
                    0,
                    "active",
                    "2026-08-19 00:00:00",
                    "2026-08-19 00:00:00",
                ),
                (
                    "13800000992",
                    "hash",
                    "自定义额度",
                    "free",
                    80,
                    0,
                    "active",
                    "2026-08-19 00:00:00",
                    "2026-08-19 00:00:00",
                ),
            ],
        )
        connection.commit()

    run_alembic(database_path, "upgrade", "head")
    with sqlite3.connect(database_path) as connection:
        quotas = dict(connection.execute("SELECT phone, monthly_quota FROM agents"))
        assert quotas == {"13800000991": 200, "13800000992": 80}

    run_alembic(database_path, "downgrade", QUOTA_PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        quotas = dict(connection.execute("SELECT phone, monthly_quota FROM agents"))
        assert quotas == {"13800000991": 200, "13800000992": 80}
        assert "auth_version" not in column_names(connection, "agents")
        assert "attempt_count" not in column_names(connection, "verification_codes")
        assert all("agent_id" in column_names(connection, table) for table in MATRIX_TABLES)
        assert (
            "agent_id",
            "action",
            "idempotency_key",
        ) in unique_indexes(connection, "content_idempotency_records")
        assert (
            "content_playbook_versions",
            (
                ("playbook_version_id", "id"),
                ("agent_id", "agent_id"),
            ),
        ) in composite_foreign_keys(connection, "daily_content_tasks")
        assert (
            "matrix_identity_versions",
            (
                ("matrix_identity_version_id", "id"),
                ("agent_id", "agent_id"),
            ),
        ) in composite_foreign_keys(connection, "daily_content_task_targets")
        assert (
            "marketing_content_packages",
            (
                ("package_id", "id"),
                ("agent_id", "agent_id"),
            ),
        ) in composite_foreign_keys(connection, "content_citations")

    run_alembic(database_path, "downgrade", PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        assert MATRIX_TABLES.isdisjoint(table_names(connection))
        assert "revision" not in column_names(connection, "knowledge_bases")

    run_alembic(database_path, "upgrade", "head")
    run_alembic(database_path, "check")
    with sqlite3.connect(database_path) as connection:
        assert MATRIX_TABLES <= table_names(connection)
        assert "revision" in column_names(connection, "knowledge_bases")
