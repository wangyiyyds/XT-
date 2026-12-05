from __future__ import annotations

import sqlite3

from tests.test_content_marketing_migration import (
    column_names,
    run_alembic,
    table_names,
    unique_indexes,
)


PREVIOUS_REVISION = "c7d9e1f3a425"
PERSONA_TABLES = {"agent_personas", "agent_persona_versions"}


def test_founder_persona_migration_upgrade_downgrade_and_reupgrade(tmp_path):
    database_path = tmp_path / "founder-persona-migration.db"
    run_alembic(database_path, "upgrade", PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO agents (
                phone, password_hash, nickname, plan_type, monthly_quota, used_quota,
                status, runtime_enabled, auth_version, is_admin, role_key, role_title,
                role_description, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "13800000979",
                "hash",
                    "旧默认角色",
                    "free",
                    200,
                    0,
                    "active",
                    1,
                    0,
                    0,
                    "custom",
                "专业内容创作者",
                "以专业、真实、对受众有帮助的方式进行内容创作。",
                "2026-08-21 00:00:00",
                "2026-08-21 00:00:00",
            ),
        )
        connection.commit()

    run_alembic(database_path, "upgrade", "head")
    run_alembic(database_path, "check")
    with sqlite3.connect(database_path) as connection:
        assert PERSONA_TABLES <= table_names(connection)
        assert "persona_completed_at" in column_names(connection, "agents")
        assert "onboarding_step" in column_names(connection, "agent_personas")
        role = connection.execute(
            "SELECT role_title, role_description, persona_completed_at FROM agents "
            "WHERE phone = ?",
            ("13800000979",),
        ).fetchone()
        assert role == ("", "", None)
        assert ("agent_id",) in unique_indexes(connection, "agent_personas")
        assert ("persona_id", "version") in unique_indexes(
            connection, "agent_persona_versions"
        )

    run_alembic(database_path, "downgrade", PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        assert PERSONA_TABLES.isdisjoint(table_names(connection))
        assert "persona_completed_at" not in column_names(connection, "agents")

    run_alembic(database_path, "upgrade", "head")
    run_alembic(database_path, "check")
    with sqlite3.connect(database_path) as connection:
        assert PERSONA_TABLES <= table_names(connection)
        assert "onboarding_step" in column_names(connection, "agent_personas")
