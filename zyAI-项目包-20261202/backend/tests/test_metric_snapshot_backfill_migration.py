import os
import sqlite3
import subprocess
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "d2f6a8c1b470"


def run_alembic(database_path: Path, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite+aiosqlite:///{database_path.resolve().as_posix()}"
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(BACKEND_ROOT / "alembic.ini"), *arguments],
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


def seed_publish_records(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        INSERT INTO agents (
            phone, password_hash, nickname, plan_type, monthly_quota, used_quota,
            status, created_at, updated_at
        ) VALUES ('13899220001', 'hash', '回填测试', 'free', 200, 0, 'active',
                  '2026-11-01 00:00:00', '2026-11-01 00:00:00')
        """
    )
    connection.executemany(
        """
        INSERT INTO publish_records (
            video_task_id, agent_id, platform, title, hashtags, status,
            retry_count, metrics_json, manual_handoff_json, published_at, created_at
        ) VALUES (?, 1, 'douyin', ?, '', 'published', 0, ?, '{}', ?, '2026-11-01 09:00:00')
        """,
        [
            # 有效指标 + last_synced_at → 应回填，captured_at 取 last_synced_at
            (
                1,
                "有同步时间",
                '{"views": 100, "likes": 5, "last_synced_at": "2026-11-20T08:30:00+00:00"}',
                "2026-11-02 10:00:00",
            ),
            # 空指标 → 跳过
            (2, "空指标", "{}", None),
            # 坏 JSON → 跳过且迁移不炸
            (3, "坏JSON", "garbage{", None),
            # 字符串指标值 + published_at 回退
            (4, "字符串指标", '{"shares": "12"}', "2026-10-05 07:00:00"),
        ],
    )
    connection.commit()


def test_backfill_migration(tmp_path):
    database_path = tmp_path / "snapshot-migration.db"
    run_alembic(database_path, "upgrade", PREVIOUS_REVISION)

    with sqlite3.connect(database_path) as connection:
        assert "publish_metric_snapshots" not in table_names(connection)
        seed_publish_records(connection)

    run_alembic(database_path, "upgrade", "head")
    with sqlite3.connect(database_path) as connection:
        assert "publish_metric_snapshots" in table_names(connection)
        rows = list(
            connection.execute(
                "SELECT publish_record_id, source, views, likes, comments, shares, captured_at "
                "FROM publish_metric_snapshots ORDER BY publish_record_id"
            )
        )
        assert len(rows) == 2, rows
        first = rows[0]
        assert first[1] == "backfill"
        assert (first[2], first[3], first[4], first[5]) == (100, 5, 0, 0)
        assert first[6].startswith("2026-11-20 08:30")
        second = rows[1]
        assert (second[2], second[3], second[4], second[5]) == (0, 0, 0, 12)
        assert second[6].startswith("2026-10-05 07:00")

    run_alembic(database_path, "downgrade", PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        assert "publish_metric_snapshots" not in table_names(connection)

    run_alembic(database_path, "upgrade", "head")
    run_alembic(database_path, "check")
    with sqlite3.connect(database_path) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM publish_metric_snapshots"
        ).fetchone()[0]
        assert count == 2
