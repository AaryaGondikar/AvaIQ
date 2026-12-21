import json
import random
import re

from dotenv import load_dotenv

load_dotenv()  # must run before the modules below read the environment

from flask import Flask, jsonify, render_template, request  # noqa: E402

import db  # noqa: E402
from gemini_client import AIError  # noqa: E402
from piston_client import LANGUAGES, SandboxError, run_code  # noqa: E402
from judge import normalize, run_tests  # noqa: E402
from questions import (  # noqa: E402
    code_review, generate_code, generate_mcqs, generate_output, generate_written, grade_written,
)

MAX_CODE_CHARS = 20_000
MAX_TOPICS = 5
DIFFICULTIES = {"easy", "medium", "hard"}
FORMATS = {"mcq", "written", "code", "output"}
SANDBOX_LIMITS = {"code": 5, "output": 8}  # these formats run code, so keep them small
MIN_ANSWER_CHARS = 10
MAX_ANSWER_CHARS = 2000

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
db.init_db()


@app.get("/")
def quiz_page():
    return render_template("quiz.html")


@app.get("/code")
def code_page():
    return render_template("code.html")


def parse_topics(raw):
    """Accept a list or a comma/newline separated string. Returns (topics, error)."""
    if isinstance(raw, str):
        raw = re.split(r"[,\n]", raw)
    if not isinstance(raw, list):
        return None, "Enter at least one topic."
    topics = []
    for item in raw:
        if not isinstance(item, str):
            return None, "Topics must be text."
        item = " ".join(item.split())
        if item and item.lower() not in [t.lower() for t in topics]:
            topics.append(item)
    if not topics:
        return None, "Enter at least one topic."
    if len(topics) > MAX_TOPICS:
        return None, f"Use at most {MAX_TOPICS} topics at a time."
    if any(len(t) < 2 or len(t) > 80 for t in topics):
        return None, "Each topic must be 2 to 80 characters."
    return topics, None


@app.post("/generate")
def generate():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Send a JSON object."), 400

    topics, error = parse_topics(data.get("topics"))
    if error:
        return jsonify(error=error), 400
    difficulty = data.get("difficulty", "medium")
    count = data.get("count", 5)
    if difficulty not in DIFFICULTIES:
        return jsonify(error="Difficulty must be easy, medium or hard."), 400
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 15:
        return jsonify(error="Choose between 1 and 15 questions."), 400

    fmt = data.get("format", "mcq")
    if fmt not in FORMATS:
        return jsonify(error="Format must be mcq, written, code or output."), 400

    if fmt in SANDBOX_LIMITS and count > SANDBOX_LIMITS[fmt]:
        return jsonify(error=f"Choose between 1 and {SANDBOX_LIMITS[fmt]} questions for this format."), 400

    # Split the total across topics, one AI call per topic.
    base, extra = divmod(count, len(topics))
    shares = [base + (1 if i < extra else 0) for i in range(len(topics))]

    quiz, warnings = [], []
    conn = db.connect()
    try:
        for topic, share in zip(topics, shares):
            if share == 0:
                continue
            try:
                make = {"mcq": generate_mcqs, "written": generate_written, "code": generate_code,
                        "output": generate_output}[fmt]
                generated = make(topic, difficulty, share)
            except (AIError, SandboxError) as exc:
                warnings.append(str(exc))
                continue
            with conn:
                topic_id = db.get_or_create_topic(conn, topic)
                for q in generated:
                    # Answer keys and rubrics stay on the server until the student answers.
                    if fmt == "mcq":
                        qid = db.save_mcq(conn, topic_id, difficulty, q)
                        quiz.append({"id": qid, "topic": topic, "type": "mcq", "prompt": q["prompt"], "options": q["options"]})
                    elif fmt == "written":
                        qid = db.save_written(conn, topic_id, difficulty, q)
                        quiz.append({"id": qid, "topic": topic, "type": "written", "prompt": q["prompt"]})
                    elif fmt == "output":
                        qid = db.save_output(conn, topic_id, difficulty, q)
                        quiz.append({"id": qid, "topic": topic, "type": "output", "prompt": q["prompt"],
                                     "language": q["language"], "code": q["code"]})
                    else:
                        qid = db.save_code(conn, topic_id, difficulty, q)
                        quiz.append({"id": qid, "topic": topic, "type": "code", "prompt": q["prompt"],
                                     "examples": q["tests"][:2]})  # the other tests stay hidden
            if len(generated) < share:
                warnings.append(f'Only {len(generated)} of {share} questions for "{topic}" were usable.')
    finally:
        conn.close()

    if not quiz:
        return jsonify(error=warnings[0] if warnings else "No questions were generated."), 502
    random.shuffle(quiz)
    return jsonify(questions=quiz, warnings=warnings)


@app.post("/answer")
def answer():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Send a JSON object."), 400
    qid, choice = data.get("question_id"), data.get("choice")
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (qid, choice)) or not 0 <= choice <= 3:
        return jsonify(error="Invalid answer."), 400

    conn = db.connect()
    try:
        question = db.get_question(conn, qid)
        if question is None or question["type"] != "mcq":
            return jsonify(error="Question not found."), 404
        correct_index = int(question["answer"])
        is_correct = choice == correct_index
        with conn:
            db.record_attempt(conn, qid, choice, 1.0 if is_correct else 0.0)
        return jsonify(
            correct=is_correct,
            correct_index=correct_index,
            explanation=question["explanation"] or "",
            options=json.loads(question["options"]),
        )
    finally:
        conn.close()


@app.post("/grade")
def grade():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Send a JSON object."), 400
    qid, text = data.get("question_id"), data.get("response")
    if isinstance(qid, bool) or not isinstance(qid, int) or not isinstance(text, str):
        return jsonify(error="Invalid answer."), 400
    text = text.strip()
    if len(text) < MIN_ANSWER_CHARS:
        return jsonify(error="Write a little more before submitting."), 400
    if len(text) > MAX_ANSWER_CHARS:
        return jsonify(error=f"Keep the answer under {MAX_ANSWER_CHARS} characters."), 400

    conn = db.connect()
    try:
        question = db.get_question(conn, qid)
        if question is None or question["type"] != "written":
            return jsonify(error="Question not found."), 404
        key = json.loads(question["answer"])
        try:
            result = grade_written(question["prompt"], key["rubric"], key["model_answer"], text)
        except AIError as exc:
            return jsonify(error=str(exc)), 502
        with conn:
            db.record_attempt(conn, qid, text, result["score"], result["feedback"])
        points = [
            {"text": rubric_text, "met": got["met"], "comment": got["comment"]}
            for rubric_text, got in zip(key["rubric"], result["points"])
        ]
        return jsonify(score=result["score"], points=points, feedback=result["feedback"],
                       model_answer=key["model_answer"])
    finally:
        conn.close()


def parse_submission(data):
    """Shared checks for /submit and /code_feedback. Returns (qid, lang, code, error)."""
    if not isinstance(data, dict):
        return None, None, None, "Send a JSON object."
    qid, lang, code = data.get("question_id"), data.get("language"), data.get("code")
    if isinstance(qid, bool) or not isinstance(qid, int):
        return None, None, None, "Invalid question."
    if not isinstance(lang, str) or lang not in LANGUAGES:
        return None, None, None, "Unsupported language."
    if not isinstance(code, str) or not code.strip() or len(code) > MAX_CODE_CHARS:
        return None, None, None, "Write some code first (at most 20000 characters)."
    return qid, lang, code, None


@app.post("/submit")
def submit():
    qid, lang, code, error = parse_submission(request.get_json(silent=True))
    if error:
        return jsonify(error=error), 400

    conn = db.connect()
    try:
        question = db.get_question(conn, qid)
        if question is None or question["type"] != "code":
            return jsonify(error="Question not found."), 404
        tests = db.get_tests(conn, qid)
        try:
            outcome = run_tests(lang, code, tests)
        except SandboxError as exc:
            return jsonify(error=str(exc)), 502

        results = []
        for number, (test, got) in enumerate(zip(tests, outcome["results"]), start=1):
            item = {"index": number, "hidden": bool(test["hidden"]), "verdict": got["verdict"]}
            if not test["hidden"]:  # hidden tests never show their input or expected output
                item.update(input=test["input"], expected_output=test["expected_output"],
                            got=got["stdout"], stderr=got["stderr"])
            results.append(item)
        passed = sum(r["verdict"] == "passed" for r in results)
        score = passed / len(tests)
        summary = "Compile error" if outcome["compile_error"] else f"Passed {passed} of {len(tests)} tests"
        with conn:
            db.record_attempt(conn, qid, code, score, summary)
        return jsonify(score=score, passed=passed, total=len(tests), compile_error=outcome["compile_error"],
                       results=results, reference_solution=json.loads(question["answer"])["solution"])
    finally:
        conn.close()


@app.post("/code_feedback")
def code_feedback():
    data = request.get_json(silent=True)
    qid, lang, code, error = parse_submission(data)
    if error:
        return jsonify(error=error), 400
    outcome = data.get("outcome", "")
    if not isinstance(outcome, str):
        return jsonify(error="Invalid outcome."), 400

    conn = db.connect()
    try:
        question = db.get_question(conn, qid)
        if question is None or question["type"] != "code":
            return jsonify(error="Question not found."), 404
        try:
            return jsonify(feedback=code_review(question["prompt"], lang, code, outcome))
        except AIError as exc:
            return jsonify(error=str(exc)), 502
    finally:
        conn.close()


@app.post("/check_output")
def check_output():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Send a JSON object."), 400
    qid, text = data.get("question_id"), data.get("response")
    if isinstance(qid, bool) or not isinstance(qid, int) or not isinstance(text, str):
        return jsonify(error="Invalid answer."), 400
    if not text.strip():
        return jsonify(error="Type what you think it prints."), 400
    if len(text) > 1000:
        return jsonify(error="Keep the answer under 1000 characters."), 400

    conn = db.connect()
    try:
        question = db.get_question(conn, qid)
        if question is None or question["type"] != "output":
            return jsonify(error="Question not found."), 404
        correct = normalize(text) == normalize(question["answer"])
        with conn:
            db.record_attempt(conn, qid, text, 1.0 if correct else 0.0)
        return jsonify(correct=correct, expected_output=question["answer"],
                       explanation=question["explanation"] or "")
    finally:
        conn.close()


@app.get("/progress")
def progress():
    conn = db.connect()
    try:
        return jsonify(db.progress_by_topic(conn))
    finally:
        conn.close()


@app.post("/run")
def run():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Send a JSON object."), 400

    lang = data.get("language")
    code = data.get("code")
    stdin = data.get("stdin", "")

    if not isinstance(lang, str) or lang not in LANGUAGES:
        return jsonify(error="Unsupported language."), 400
    if not isinstance(code, str) or not code.strip():
        return jsonify(error="Write some code first."), 400
    if not isinstance(stdin, str) or len(code) > MAX_CODE_CHARS or len(stdin) > MAX_CODE_CHARS:
        return jsonify(error="Code or input is invalid or too long."), 400

    try:
        return jsonify(run_code(lang, code, stdin))
    except SandboxError as exc:
        return jsonify(error=str(exc)), 502


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
