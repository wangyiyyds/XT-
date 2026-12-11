import os
import sqlite3
import subprocess
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "b8d4f0e2a175"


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


def test_publish_preferences_migration(tmp_path):
    database_path = tmp_path / "publish-preferences-migration.db"
    run_alembic(database_path, "upgrade", PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        assert "publish_preferences" not in table_names(connection)

    run_alembic(database_path, "upgrade", "head")
    with sqlite3.connect(database_path) as connection:
        assert "publish_preferences" in table_names(connection)
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(publish_preferences)")
        }
        assert {"id", "agent_id", "platforms_json", "created_at", "updated_at"} <= columns
        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'publish_preferences'"
            )
        }
        assert "ix_publish_preferences_agent_id" in indexes

    run_alembic(database_path, "downgrade", PREVIOUS_REVISION)
    with sqlite3.connect(database_path) as connection:
        assert "publish_preferences" not in table_names(connection)
