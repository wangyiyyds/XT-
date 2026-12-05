from __future__ import annotations

import os
from pathlib import Path
import sys

import uvicorn


candidate_root = Path(__file__).resolve().parent
log_root = candidate_root / ".local" / "logs"
log_root.mkdir(parents=True, exist_ok=True)
port = int(os.environ["LOCAL_TEST_PORT"])
if not 1024 <= port <= 65535:
    raise ValueError("LOCAL_TEST_PORT must be between 1024 and 65535")

with (log_root / "backend.stdout.log").open("a", encoding="utf-8", buffering=1) as stdout:
    with (log_root / "backend.stderr.log").open("a", encoding="utf-8", buffering=1) as stderr:
        sys.stdout = stdout
        sys.stderr = stderr
        uvicorn.run(
            "app.main:app",
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
        )
