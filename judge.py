"""Runs code against test cases in the sandbox and compares the output."""
from concurrent.futures import ThreadPoolExecutor

from piston_client import run_code

MAX_SHOWN = 2000  # characters of program output sent back to the browser


def normalize(text):
    """Ignore trailing spaces on each line and blank lines at the end."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def run_one(lang, code, test):
    result = run_code(lang, code, test["input"])
    if result["status"] == "ok":
        same = normalize(result["stdout"]) == normalize(test["expected_output"])
        verdict = "passed" if same else "wrong_answer"
    elif result["status"] == "killed":
        verdict = "limit_exceeded"  # Piston kills programs that use too much time or memory
    else:
        verdict = result["status"]  # compile_error or runtime_error
    return {"verdict": verdict, "stdout": result["stdout"][:MAX_SHOWN], "stderr": result["stderr"][:MAX_SHOWN]}


def run_tests(lang, code, tests):
    """The first test also compiles the code. If it does not compile, stop there."""
    first = run_one(lang, code, tests[0])
    if first["verdict"] == "compile_error":
        return {"compile_error": first["stderr"] or first["stdout"], "results": []}
    with ThreadPoolExecutor(max_workers=4) as pool:
        rest = list(pool.map(lambda test: run_one(lang, code, test), tests[1:]))
    return {"compile_error": None, "results": [first] + rest}
