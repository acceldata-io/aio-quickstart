"""AIO quality coverage: questions that make the agent read several tables, so the project's Quality coverage tab
has assets to list.

AIO links a query to a catalog asset only for a data source it can recognise from the connection, and ADOC has to
know that data source to show its policies and quality results. Per dataset: one question written to need four or
more tables, plus the BIRD questions whose reference query joins the most tables.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Targets where AIO ties a query to the table it read (a connector it knows). SQLite has none.
SUPPORTED = ("snowflake", "bigquery", "postgresql", "databricks")


@dataclass
class QCase:
    question: str
    tables: list[str] = field(default_factory=list)   # the tables the question reads
    evidence: str = ""                                # BIRD's hint for the question, passed to the agent
    id: str = ""


CUSTOM = {  # one question per dataset written to need as many tables as the schema allows; no column names
    "superhero": ("Which publisher has the most superheroes with the power Flight and a strength above 80, and what is their average height?",
                  ["superhero", "publisher", "hero_power", "superpower", "hero_attribute", "attribute"]),
    "student_club": ("Which events spent more than their budget, which member recorded the expense, and what is that member's major?",
                     ["expense", "budget", "event", "member", "major"]),
    "toxicology": ("For carcinogenic molecules, how many atoms of each element are there, and how many double bonds connect pairs of atoms?",
                   ["molecule", "atom", "bond", "connected"]),
    "thrombosis_prediction": ("Which patients with a thrombosis diagnosis also had an abnormal lab result, and what did their latest examination show?",
                              ["Patient", "Laboratory", "Examination"]),
    "california_schools": ("Which schools with the highest free-meal share also have the lowest average SAT scores, and in which county and district are they?",
                           ["schools", "frpm", "satscores"]),
    "formula_1": ("Which constructor scored the most points at circuits in Italy, and which of its drivers scored the most there?",
                  ["constructors", "results", "races", "circuits", "drivers"]),
    "debit_card_specializing": ("Which customer segment spent the most on which products at gas stations in each country?",
                                ["customers", "transactions_1k", "gasstations", "products"]),
    "financial": ("What is the average loan amount by district for female clients who own their account, and how many of them hold a card?",
                  ["loan", "account", "district", "disp", "client", "card"]),
    "card_games": ("For cards that are legal in commander, which sets have the most rulings, and what are the foreign-language names of those cards?",
                   ["cards", "sets", "legalities", "rulings", "foreign_data"]),
    "codebase_community": ("Which users with a badge wrote the posts that received the most comments and votes, and what is their reputation?",
                           ["users", "badges", "posts", "comments", "votes"]),
    "european_football_2": ("Which league and country had the most home goals last season, and which team scored the most in it?",
                            ["League", "Country", "Match", "Team"]),
    "synthea": ("For patients over 60 with diabetes, which medications, care plans and procedures did they have across their encounters?",
                ["patients", "conditions", "medications", "careplans", "procedures", "encounters"]),
    "retail_complains": ("Which regions have the most complaints, what product were they about, and how long did the related calls take?",
                         ["district", "client", "events", "callcenterlogs"]),
}


def _tables(sql: str) -> list[str]:
    seen: list[str] = []
    for t in re.findall(r"\b(?:from|join)\s+[`\"\[]?(\w+)", sql, re.I):
        if t.lower() not in {x.lower() for x in seen}:
            seen.append(t)
    return seen


def bird_cases(questions: list[dict], limit: int = 3) -> list[QCase]:
    """The dataset's own BIRD questions that need the most tables: real use cases, with a known-good reference
    query that joins several tables. Distinct table sets, shorter questions first."""
    ranked = sorted((q for q in questions if q.get("sql")),
                    key=lambda q: (-len(re.findall(r"\bjoin\b", q["sql"], re.I)), len(q["question"])))
    out, seen = [], set()
    for q in ranked:
        tables = _tables(q["sql"])
        key = frozenset(t.lower() for t in tables)
        if len(tables) < 2 or key in seen or len(q["question"]) > 260:
            continue
        seen.add(key)
        out.append(QCase(q["question"], tables, q.get("evidence", ""), q["id"]))
        if len(out) == limit:
            break
    return out


def cases(questions: list[dict], db: str) -> list[QCase]:
    """No database calls: the questions come from the BIRD files and the list above, so the panel opens at once
    (reading a remote schema on Snowflake or BigQuery takes seconds)."""
    out = [QCase(*CUSTOM[db])] if db in CUSTOM else []
    return out + bird_cases(questions)
