"""The only file that talks to Piston, so you can swap the sandbox later."""
import os

import requests

PISTON_URL = os.environ.get("PISTON_URL", "http://localhost:2000")

LANGUAGES = {
    "cpp": {"language": "c++", "filename": "main.cpp"},
    "python": {"language": "python", "filename": "main.py"},
}


class SandboxError(Exception):
    """Piston is unreachable or refused the request."""


def run_code(lang, source, stdin=""):
    """Run one program and return {status, stdout, stderr}."""
    spec = LANGUAGES[lang]
    payload = {
        "language": spec["language"],
        "version": "*",
        "files": [{"name": spec["filename"], "content": source}],
        "stdin": stdin,
        "compile_timeout": 10000,  # milliseconds
        "run_timeout": 3000,
    }
    try:
        response = requests.post(f"{PISTON_URL}/api/v2/execute", json=payload, timeout=30)
    except requests.RequestException as exc:
        raise SandboxError(f"Cannot reach Piston at {PISTON_URL}. Is the container running?") from exc
    if response.status_code != 200:
        raise SandboxError(f"Piston error {response.status_code}: {response.text[:300]}")

    data = response.json()

    compile_step = data.get("compile")
    if compile_step and (compile_step.get("code") != 0 or compile_step.get("signal")):
        return _result("compile_error", compile_step)

    run = data["run"]
    if run.get("signal"):
        # SIGKILL usually means the time or memory limit was hit
        status = "killed" if run["signal"] == "SIGKILL" else "runtime_error"
    elif run.get("code") != 0:
        status = "runtime_error"
    else:
        status = "ok"
    return _result(status, run)


def _result(status, step):
    return {
        "status": status,
        "stdout": step.get("stdout", ""),
        "stderr": step.get("stderr", ""),
    }
