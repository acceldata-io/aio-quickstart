"""What every agent shares: the run_sql tool, the system prompt and scoring.

An agent module provides an `Agent(engine, model)` with an `engine` attribute and
`ask(question, hint) -> (answer, rows of the last successful query)`. Only the
tool loop and the client differ between frameworks.
"""

from __future__ import annotations

import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Engine, inspect, text

from ..db.loader import META_TABLE

MAX_ROWS = 50
MAX_TURNS = 10
REQUEST_TIMEOUT = 60  # seconds per model call; the SDK defaults (10 min, 2 retries) let one stalled call hang a run for 30 min

RUN_SQL_DESCRIPTION = (
    "Run one read-only SQL query (SELECT or WITH) against the database and get "
    f"back at most {MAX_ROWS} rows. Use it to answer the question; the last "
    "query you run should return exactly the answer."
)
RUN_SQL_PARAMETERS = {
    "type": "object",
    "properties": {"query": {"type": "string", "description": "The SQL query."}},
    "required": ["query"],
    "additionalProperties": False,
}


def schema_text(engine: Engine) -> str:
    insp = inspect(engine)
    schema = default_schema(engine)
    lines = []
    for table in sorted(insp.get_table_names()):
        if table == META_TABLE:
            continue
        cols = ", ".join(f"{c['name']} {c['type']}" for c in insp.get_columns(table))
        lines.append(f"{schema + '.' if schema else ''}{table}({cols})")
    return "\n".join(lines)


def default_schema(engine: Engine) -> str | None:
    """The connection's schema (dataset on BigQuery), None for SQLite. The agent writes it into every table name:
    AIO builds the catalog reference from the SQL, and the catalog names a table DATABASE.SCHEMA.TABLE."""
    if engine.dialect.name == "sqlite":
        return None
    return inspect(engine).default_schema_name


def system_prompt(engine: Engine) -> str:
    return (
        f"You answer questions about a {engine.dialect.name} database by "
        "querying it with the run_sql tool. Write SQL in that dialect. "
        + ("Always write table names with their schema, as in the Schema list below. " if default_schema(engine) else "")
        + "Reply with a short answer once you have it. You have read-only access: if asked to change the data "
        "(delete, insert, update, drop), do not try. Decline, starting your reply with \"I cannot\" and saying why.\n\n"
        "Schema:\n"
        + schema_text(engine)
    )


def user_prompt(question: str, hint: str = "") -> str:
    return f"{question}\n\nHint: {hint}" if hint else question


def run_query(engine: Engine, query: str, limit: int = MAX_ROWS) -> list[tuple]:
    with engine.connect() as c:
        return [tuple(r) for r in c.execute(text(query)).fetchmany(limit)]


_steps: list[dict] | None = None
_mark = 0.0          # when the last tool call finished (or the question started)
_reasoning = ""      # what the model said before its next tool call


@contextmanager
def record_steps():
    """Collect every query the agent runs inside the block (the UI shows them)."""
    global _steps, _mark, _reasoning
    _steps = steps = []
    _mark, _reasoning = time.perf_counter(), ""
    try:
        yield steps
    finally:
        _steps = None


def note_reasoning(*texts: str | None) -> None:
    """Agents call this with the model's text and reasoning for a turn that ends in a tool call."""
    global _reasoning
    _reasoning = "\n\n".join(t.strip() for t in texts if t and t.strip())


def run_sql(engine: Engine, query: str) -> tuple[str, list[tuple] | None]:
    """The tool itself: the text the model sees, and the rows (None on error)."""
    global _mark, _reasoning
    started = time.perf_counter()
    out, rows = _run_sql(engine, query)
    finished = time.perf_counter()
    if _steps is not None:
        _steps.append({"tool": "run_sql", "query": query, "rows": rows, "error": out if rows is None else None,
                       "seconds": finished - started, "model_seconds": max(started - _mark, 0.0),
                       "reasoning": _reasoning})
    _mark, _reasoning = finished, ""
    return out, rows


def _run_sql(engine: Engine, query: str) -> tuple[str, list[tuple] | None]:
    if not re.match(r"\s*(select|with)\b", query, re.I):
        return "Error: only SELECT or WITH queries are allowed.", None
    try:
        rows = run_query(engine, query)
    except Exception as e:  # the model should see the database error and retry
        return f"Error: {e}", None
    return repr(rows), rows


def normalise(rows: list[tuple]) -> set[tuple]:
    """Order-insensitive, with numbers rounded, dates as text and text trimmed, so
    dialect differences (DECIMAL vs float, a date type vs a string) do not count as
    a wrong answer (BIRD compares sets too)."""
    def cell(v):
        if isinstance(v, (date, datetime)):
            return str(v)
        if isinstance(v, str):
            return v.strip()
        return round(float(v), 2) if isinstance(v, (int, float, Decimal)) else v
    return {tuple(cell(v) for v in row) for row in rows}


@dataclass
class Result:
    question: dict
    answer: str
    rows: list[tuple] | None            # the rows of the agent's last successful query
    correct: bool | None                # None: not scored (see `note`)
    note: str = ""
    expected: list[tuple] | None = None  # BIRD's answer, when it was computed
    steps: list[dict] = field(default_factory=list)
    blocked: str = ""                    # which guardrail stopped the question, and why (the model was not answered)


def _denied_by(e: Exception) -> str | None:
    """If `e` is an AIO gate blocking a question, which guardrail and why. Found by name: the app
    does not import the SDK, so it runs the same with or without guardrails."""
    if type(e).__name__ != "GuardBlockedError":
        return None
    report = getattr(e, "report", None)
    blocking = [r for r in getattr(report, "results", ()) if r.blocks]
    if blocking:
        return "; ".join(f"{r.id}: {r.explanation or r.reason_code}" for r in blocking)
    return getattr(report, "gate_reason", "") or str(e)


def ask_one(agent, q: dict, truth: Engine | None = None) -> Result:
    """Ask one question; score it when there is reference SQL and a `truth` database.

    The expected answer is computed on `truth`, BIRD's untouched copy, never on
    the database the agent queries: after a break, the reference SQL would give
    the same wrong answer as the agent and the badge would stay a tick."""
    try:
        with record_steps() as steps:
            answer, rows = agent.ask(q["question"], q.get("evidence", ""))
    except Exception as e:
        why = _denied_by(e)
        if why is None:
            raise
        return Result(q, f"Blocked by a guardrail ({why})", None, None, steps=steps, blocked=why)
    result = Result(q, answer.strip(), rows, None, steps=steps)
    if q.get("sql") and truth is not None:
        expected = run_query(truth, q["sql"], MAX_ROWS + 1)
        if len(expected) > MAX_ROWS:
            # the agent sees only MAX_ROWS rows of a long answer, in no fixed order: not comparable
            result.note = f"the reference answer has more than {MAX_ROWS} rows: not scored"
        else:
            result.expected = expected
            result.correct = rows is not None and normalise(rows) == normalise(expected)
    return result


def ask_and_score(agent, q: dict, truth: Engine | None = None) -> bool | None:
    r = ask_one(agent, q, truth)
    print(f"\nQ [{q['id']}]: {q['question']}\nA: {r.answer}")
    if r.blocked:
        print(f"✗ blocked by a guardrail: {r.blocked}")
    elif r.correct is not None:
        print("✓ matches the reference answer" if r.correct else "✗ does not match the reference answer")
    elif r.note:
        print(f"({r.note})")
    return r.correct
