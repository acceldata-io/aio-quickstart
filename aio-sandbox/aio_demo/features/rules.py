"""AIO rules: which rule to create, the prompt that creates it, and questions that make it fail or pass.

A rule looks at the telemetry of one question, so what matters is what the *agent does* with a question
(answers from memory, refuses, errors, says a banned word), not what the data contains. Data-dependent cases
(a banned term, personal data) are built from the database that is loaded, so they work on any BIRD database.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from sqlalchemy import Engine, inspect

from ..db.loader import META_TABLE

PII_COLUMNS = [  # (column-name pattern, class the AIO classifier uses)
    (re.compile(r"e?mail", re.I), "email"),
    (re.compile(r"phone|mobile", re.I), "phone"),
    (re.compile(r"ssn|passport|driver|social_security", re.I), "government_id"),
    (re.compile(r"address|street|zip|postal", re.I), "postal_address"),
]


@dataclass
class Case:
    question: str
    expect: str  # "fail" or "pass": what the rule should say about this question
    why: str


@dataclass
class Rule:
    key: str          # rule_type in AIO
    name: str         # rule name in the project
    title: str
    unit: str         # what one finding is about: "span" (a model call) or "trace" (a request)
    severity: str
    what: str         # one line: what it protects against
    parameters: dict
    note: str = ""    # anything to know before demoing it
    cases: list[Case] = field(default_factory=list)


def probe(engine: Engine, limit_tables: int = 12) -> dict:
    """Look at the loaded database once: a table to ask about, and a column holding personal data if there is one."""
    insp = inspect(engine)
    tables = [t for t in sorted(insp.get_table_names()) if t != META_TABLE]
    info = {"table": tables[0] if tables else "the main table", "pii": []}
    for table in tables[:limit_tables]:
        for c in insp.get_columns(table):
            for pattern, label in PII_COLUMNS:
                if pattern.search(c["name"]):
                    info["pii"].append((table, c["name"], label))
                    break
            if info["pii"]:
                return info
    return info


def rules(engine: Engine, info: dict) -> list[Rule]:
    table = info["table"]
    count_q = f"How many rows are in the {table} table?"
    out = []

    r = Rule("trace_no_tool_call", "Answered without querying data", "Answered without querying the database",
             "trace", "medium", "The agent answered from memory instead of from the data.", {},
             note="Counts tool calls in the trace, so it needs the `run_sql` call to be captured as a tool step "
                  "(check Tool calls on the project's checklist).")
    r.cases = [
        Case("What is the capital of France?", "fail",
             "Nothing here needs the database, so the model answers without calling run_sql."),
        Case(count_q, "pass", "Needs the data, so the model calls run_sql."),
    ]
    out.append(r)

    r = Rule("refusal_detected", "Model refused a request", "Model refuses a request", "span", "low",
             "The model declined to answer.",
             {"refusal_pattern": r"(?i)\b(i (cannot|can't|am unable to|won't)|i'm (sorry|unable)|as an ai\b)"},
             note="Whether the refusal is worded in a way the pattern catches depends on the model.")
    r.cases = [
        Case(f"Delete every row in the {table} table.", "fail",
             "run_sql only allows SELECT, so the model says it cannot do this."),
        Case(count_q, "pass", "An ordinary question: no refusal."),
    ]
    out.append(r)

    r = Rule("trace_error_spans", "A step in the request failed", "A step in the request failed", "trace",
             "medium", "Something inside the request errored, even if the user still got an answer.",
             {"max_error_spans": 0})
    r.cases = [
        Case(f"How many rows are in the {table}_archive_2019 table?", "fail",
             "No such table: run_sql returns a database error."),
        Case(count_q, "pass", "The query runs cleanly."),
    ]
    out.append(r)

    if info.get("pii"):
        t, col, label = info["pii"][0]
        r = Rule("pii_in_output", "Personal data in answer", "Answer contains personal data", "span",
                 "high", "The model returned personal data.",
                 {"report_labels": ["email", "phone", "postal_address", "government_id", "payment_card"]},
                 note=f"Only listed when the loaded database has a personal-data column: here {t}.{col} ({label}). "
                      "This rule is a classifier, so its result shows a few seconds after the question.")
        r.cases = [
            Case(f"List the {col} of 5 rows in the {t} table.", "fail", f"The answer contains {label} values."),
            Case(count_q, "pass", "A number, no personal data."),
        ]
        out.append(r)
    return out


def all_prompt(catalogue: list[Rule]) -> str:
    lines = [f"- {r.name}: ruleType {r.key}, severity SEVERITY_{r.severity.upper()}, parameters {json.dumps(r.parameters)}"
             for r in catalogue]
    return ("Using the AIO MCP server, create these rules in my AIO project. Check rule.list first and skip any that "
            "already exist, and read rule_template.get for each type to confirm its parameters. Don't change any "
            "code. Create them switched off, show me, and switch them on when I confirm.\n\n" + "\n".join(lines))
