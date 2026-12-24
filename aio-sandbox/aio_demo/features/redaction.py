"""AIO redaction: keep chosen content out of the traces, without changing what the model sees.

What can be redacted does not depend on the data: the system prompt (it carries the schema). Personal data is
different: the SDK matches patterns in text, so it only catches formatted values (emails, phone numbers). `probe` looks at the loaded
database for columns holding such values, so the demo only offers a personal-data case where it can work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import Engine, column, inspect, select, table

from ..db.loader import META_TABLE
from .tags import pick

# kind -> (column-name pattern, regex for the value; the same expressions the SDK's own PII guard uses)
KINDS = {
    "email": (re.compile(r"e?mail", re.I), r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z]{2,}"),
    "phone": (re.compile(r"phone|mobile", re.I),
              r"(?<!\d)(?:\+?1[-.\s\u2010-\u2015\u2212]?)?(?:\(?\d{3}\)?[-.\s\u2010-\u2015\u2212]?)\d{3}[-.\s\u2010-\u2015\u2212]?\d{4}(?!\d)"),
}
# models often write phone numbers with non-breaking hyphens (U+2011), so separators allow Unicode dashes
GOOD_DATA = "student_club or retail_complains"


@dataclass
class Finding:
    table: str
    column: str
    kind: str


@dataclass
class RCase:
    question: str
    what: str          # what gets redacted
    evidence: str = ""


@dataclass
class Probe:
    findings: list[Finding] = field(default_factory=list)   # columns whose values match a pattern


def probe(engine: Engine, sample: int = 50, max_columns: int = 8) -> Probe:
    """Find personal-data columns by name, then read a few values to see whether a pattern would catch them."""
    insp = inspect(engine)
    out, checked = Probe(), 0
    for t in sorted(insp.get_table_names()):
        if t == META_TABLE:
            continue
        for c in insp.get_columns(t):
            kind = next((k for k, (name, _) in KINDS.items() if name.search(c["name"])), None)
            if kind is None or checked >= max_columns:
                continue
            checked += 1
            col = column(c["name"])
            with engine.connect() as conn:
                values = [str(r[0]) for r in conn.execute(
                    select(col).select_from(table(t)).where(col.is_not(None)).limit(sample))]
            hits = sum(1 for v in values if re.search(KINDS[kind][1], v))
            if values and hits >= max(1, len(values) // 2):
                out.findings.append(Finding(t, c["name"], kind))
    return out


def cases(questions: list[dict], found: Probe) -> list[RCase]:
    base = pick(questions)
    out = [RCase(base["question"], "System prompt", base.get("evidence", ""))]
    seen = set()
    for f in found.findings:
        if f.kind not in seen:
            seen.add(f.kind)
            out.append(RCase(f"List the {f.column} of 5 rows in the {f.table} table.",
                             f"{f.kind.capitalize()} in the answer ({f.table}.{f.column})"))
    return out


def note(found: Probe, db: str) -> str:
    """Which data is worth trying for the personal-data part."""
    if found.findings:
        return f"{db} holds emails or phone numbers, so the personal-data questions below work on it."
    return (f"{db} has no emails or phone numbers, so there is no personal-data question here. To try personal-data "
            f"redaction, load {GOOD_DATA}.")


def prompt(found: Probe) -> str:
    lines = [
        "hide_system_instructions=True,",
    ]
    lines.append("patterns=[" + ", ".join(f'r"{regex}"' for _, regex in KINDS.values()) + "],  # email, phone")
    body = "\n    ".join(lines)
    return (
        "In this app's tracing setup (aio_demo/tracing.py), pass a redaction policy to the aio.init(...) call, so "
        "these stay out of the traces while the model still gets everything:\n\n"
        f"redaction=aio.redaction_policy(\n    {body}\n)\n\n"
        "The argument is named `redaction`, not `redact`. Read the SDK's Content redaction section first "
        "(the reference project.setup returns) and use it to confirm the option names. Change nothing else: "
        "no other code, and don't read or print .env. Show me the change, then I will restart the app."
    )
