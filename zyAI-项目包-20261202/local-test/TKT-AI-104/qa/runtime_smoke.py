import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


QA_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = QA_DIR.parents[2]
CANDIDATE_ROOT = QA_DIR.parent
BACKEND = CANDIDATE_ROOT / "backend"
FRONTEND = CANDIDATE_ROOT / "frontend"
PYTHON = PROJECT_ROOT / "backend/.venv/Scripts/python.exe"
RUNTIME = QA_DIR / "runtime/server-smoke"
EVIDENCE = QA_DIR / "evidence"
DATABASE = RUNTIME / "tkt-ai-104-final.db"
BACKEND_PORT = 8000
FRONTEND_PORT = 4173


def request(url, *, accept="application/json"):
    try:
        with urlopen(Request(url, headers={"Accept": accept}), timeout=3) as response:
            return response.status, response.read().decode("utf-8")
    except HTTPError as error:
        return error.code, error.read().decode("utf-8")


def is_listening(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def wait_for(url, expected, *, accept="application/json"):
    for _ in range(40):
        try:
            status, body = request(url, accept=accept)
            if status == expected:
                return body
        except OSError:
            pass
        time.sleep(0.25)
    raise AssertionError(f"timeout waiting for {url} -> {expected}")


def stop_process(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def wait_closed(port):
    for _ in range(30):
        if not is_listening(port):
            return True
        time.sleep(0.2)
    return False


def environment():
    env = os.environ.copy()
    env.update(
        {
            "ENVIRONMENT": "test",
            "DATABASE_URL": f"sqlite+aiosqlite:///{DATABASE.as_posix()}",
            "AUTO_CREATE_SCHEMA": "false",
            "TASK_MODE": "inline",
            "REDIS_URL": "redis://127.0.0.1:1/0",
            "CELERY_BROKER_URL": "redis://127.0.0.1:1/0",
            "CELERY_RESULT_BACKEND": "redis://127.0.0.1:1/1",
            "JWT_SECRET": "tkt-ai-104-runtime-local-secret-at-least-32-characters",
            "TOKEN_ENCRYPTION_KEY": "tkt-ai-104-runtime-local-encryption-key",
            "REFRESH_COOKIE_SECURE": "false",
            "FRONTEND_ORIGINS": "http://127.0.0.1:4173",
            "SMS_PROVIDER": "disabled",
            "LLM_PROVIDER": "disabled",
            "TTS_PROVIDER": "disabled",
            "STOCK_PROVIDER": "disabled",
            "STORAGE_PROVIDER": "local",
            "PUBLIC_BASE_URL": "http://127.0.0.1:8000",
            "VIDEO_WORK_ROOT": str((RUNTIME / "video-jobs").resolve()),
            "LOCAL_MEDIA_ROOT": str((RUNTIME / "media").resolve()),
            "WECHAT_PUBLISH_MODE": "manual",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
        }
    )
    return env


def run_cycle(number, env):
    if is_listening(BACKEND_PORT) or is_listening(FRONTEND_PORT):
        raise AssertionError("required loopback port already has a listener")

    migration = subprocess.run(
        [str(PYTHON), "-B", "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if migration.returncode != 0:
        raise AssertionError(migration.stderr or migration.stdout)

    backend_log = (EVIDENCE / f"backend-cycle-{number}.log").open("ab")
    frontend_log = (EVIDENCE / f"frontend-cycle-{number}.log").open("ab")
    backend_process = None
    frontend_process = None
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        backend_process = subprocess.Popen(
            [
                str(PYTHON),
                "-B",
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(BACKEND_PORT),
                "--log-level",
                "warning",
                "--no-access-log",
            ],
            cwd=BACKEND,
            env=env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        frontend_process = subprocess.Popen(
            [
                str(PYTHON),
                "-B",
                str(FRONTEND / "serve_frontend.py"),
                "--root",
                str(FRONTEND / "dist"),
                "--port",
                str(FRONTEND_PORT),
            ],
            cwd=FRONTEND,
            env=env,
            stdout=frontend_log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )

        health_body = wait_for("http://127.0.0.1:8000/api/v1/health", 200)
        openapi_body = wait_for("http://127.0.0.1:8000/openapi.json", 200)
        login_body = wait_for(
            "http://127.0.0.1:4173/auth/login", 200, accept="text/html"
        )
        product_body = wait_for(
            "http://127.0.0.1:4173/product", 200, accept="text/html"
        )
        topics_status, _ = request("http://127.0.0.1:8000/api/v1/topics")
        openapi = json.loads(openapi_body)
        assert json.loads(health_body)["status"] == "ok"
        assert topics_status == 401
        assert "/api/v1/content-marketing/tasks/{task_id}/packages/{package_id}/script-draft-handoff" in openapi["paths"]
        assert '<div id="app"></div>' in login_body
        assert '<div id="app"></div>' in product_body
        assert backend_process.poll() is None
        assert frontend_process.poll() is None
        return {
            "cycle": number,
            "migration_exit": migration.returncode,
            "health_status": 200,
            "openapi_status": 200,
            "unauthenticated_topics_status": topics_status,
            "frontend_login_status": 200,
            "frontend_product_status": 200,
            "backend_pid": backend_process.pid,
            "frontend_pid": frontend_process.pid,
        }
    finally:
        stop_process(frontend_process)
        stop_process(backend_process)
        backend_log.close()
        frontend_log.close()


def main():
    assert QA_DIR.resolve().is_relative_to(PROJECT_ROOT.resolve())
    assert DATABASE.resolve().is_relative_to(QA_DIR.resolve())
    assert DATABASE.resolve() != (PROJECT_ROOT / "backend/.local/test.db").resolve()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    env = environment()
    cycles = []
    for number in (1, 2):
        cycles.append(run_cycle(number, env))
        assert wait_closed(BACKEND_PORT)
        assert wait_closed(FRONTEND_PORT)

    result = {
        "ticket_id": "TKT-AI-104-QA",
        "status": "passed",
        "database": str(DATABASE),
        "database_bytes": DATABASE.stat().st_size,
        "cycles": cycles,
        "ports_closed": {
            "8000": not is_listening(BACKEND_PORT),
            "4173": not is_listening(FRONTEND_PORT),
        },
        "providers": {
            "sms": "disabled",
            "llm": "disabled",
            "tts": "disabled",
            "stock": "disabled",
            "redis": "127.0.0.1:1 unreachable sentinel",
        },
        "forbidden_paths_used": [],
    }
    output = EVIDENCE / "runtime-smoke.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
