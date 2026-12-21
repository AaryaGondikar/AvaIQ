"""SQLite setup and the small queries the app needs."""
import json
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("PRACTICE_DB", Path(__file__).with_name("practice.db")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    topic_id INTEGER NOT NULL REFERENCES topics(id),
    type TEXT NOT NULL CHECK (type IN ('mcq', 'written', 'code', 'output')),
    difficulty TEXT NOT NULL,
    prompt TEXT NOT NULL,
    options TEXT,            -- JSON list, multiple choice only
    answer TEXT              -- multiple choice: index of the correct option
);
CREATE TABLE IF NOT EXISTS test_cases (
    id INTEGER PRIMARY KEY,
    question_id INTEGER NOT NULL REFERENCES questions(id),
    input TEXT NOT NULL DEFAULT '',
    expected_output TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    question_id INTEGER NOT NULL REFERENCES questions(id),
    response TEXT NOT NULL,
    score REAL,
    feedback TEXT,
    time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = connect()
    with conn:
        conn.executescript(SCHEMA)
        # Later days add columns. This keeps a database from an earlier day working.
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(questions)")]
        for name in ("explanation", "language", "code"):
            if name not in columns:
                conn.execute(f"ALTER TABLE questions ADD COLUMN {name} TEXT")
    conn.close()


def get_or_create_topic(conn, name):
    row = conn.execute("SELECT id FROM topics WHERE lower(name) = lower(?)", (name,)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO topics (name) VALUES (?)", (name,)).lastrowid


def save_mcq(conn, topic_id, difficulty, q):
    return conn.execute(
        "INSERT INTO questions (topic_id, type, difficulty, prompt, options, answer, explanation) "
        "VALUES (?, 'mcq', ?, ?, ?, ?, ?)",
        (topic_id, difficulty, q["prompt"], json.dumps(q["options"]), str(q["correct_index"]), q["explanation"]),
    ).lastrowid


def save_written(conn, topic_id, difficulty, q):
    """The answer column holds the rubric and model answer as JSON. Never send it before marking."""
    key = json.dumps({"rubric": q["rubric"], "model_answer": q["model_answer"]})
    return conn.execute(
        "INSERT INTO questions (topic_id, type, difficulty, prompt, answer) VALUES (?, 'written', ?, ?, ?)",
        (topic_id, difficulty, q["prompt"], key),
    ).lastrowid


def save_code(conn, topic_id, difficulty, q):
    """The first two tests are shown to the student as examples. The rest stay hidden."""
    qid = conn.execute(
        "INSERT INTO questions (topic_id, type, difficulty, prompt, answer) VALUES (?, 'code', ?, ?, ?)",
        (topic_id, difficulty, q["prompt"], json.dumps({"solution": q["solution"]})),
    ).lastrowid
    for i, t in enumerate(q["tests"]):
        conn.execute(
            "INSERT INTO test_cases (question_id, input, expected_output, hidden) VALUES (?, ?, ?, ?)",
            (qid, t["input"], t["expected_output"], 0 if i < 2 else 1),
        )
    return qid


def save_output(conn, topic_id, difficulty, q):
    """answer holds the real output from the sandbox, not the AI's guess."""
    return conn.execute(
        "INSERT INTO questions (topic_id, type, difficulty, prompt, answer, explanation, language, code) "
        "VALUES (?, 'output', ?, ?, ?, ?, ?, ?)",
        (topic_id, difficulty, q["prompt"], q["output"], q["explanation"], q["language"], q["code"]),
    ).lastrowid


def get_tests(conn, question_id):
    return conn.execute("SELECT * FROM test_cases WHERE question_id = ? ORDER BY id", (question_id,)).fetchall()


def get_question(conn, question_id):
    return conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()


def record_attempt(conn, question_id, response, score, feedback=""):
    conn.execute(
        "INSERT INTO attempts (question_id, response, score, feedback) VALUES (?, ?, ?, ?)",
        (question_id, str(response), score, feedback),
    )


def progress_by_topic(conn):
    """Weakest topics first."""
    rows = conn.execute(
        "SELECT t.name AS topic, COUNT(a.id) AS attempted, COALESCE(SUM(a.score), 0) AS correct "
        "FROM topics t JOIN questions q ON q.topic_id = t.id JOIN attempts a ON a.question_id = q.id "
        "GROUP BY t.id"
    ).fetchall()
    result = [
        {"topic": r["topic"], "attempted": r["attempted"], "correct": round(r["correct"], 1),
         "percent": round(100 * r["correct"] / r["attempted"])}
        for r in rows
    ]
    return sorted(result, key=lambda r: r["percent"])
