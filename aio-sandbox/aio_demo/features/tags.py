"""AIO tags: labels on traces and spans that let you slice traffic ("show me the gold tier", "only run_sql").

A tag is a plain "key:value" string (`aio.using_tags`), set from code and stamped on every span of a request. Here: the database name and its state, on every question.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TagCase:
    question: str
    level: str                      # where the tags are set: Application, Request or Tool call
    why: str
    spec: dict = field(default_factory=dict)   # unused: the tags come from the instrumented app, not from the case
    evidence: str = ""


def pick(questions: list[dict]) -> dict:
    """An existing question that is quick to answer: the one with the shortest reference SQL."""
    usable = [q for q in questions if q.get("sql") and len(q["question"]) <= 200]
    return min(usable or questions, key=lambda q: len(q.get("sql") or q["question"]))


def cases(questions: list[dict]) -> list[TagCase]:
    best = pick(questions)
    return [TagCase(best["question"], "Tags", "Filter traffic by db or data:clean in AIO.", {},
                    best.get("evidence", ""))]


def prompt() -> str:
    return (
        "Add AIO tags to this app's tracing, so every question asked has tags on "
        "every span of its trace (the model call, the tool call and the database calls): db:<name> for the "
        "database it is asked about, and data:clean or data:broken for the state of that database at that moment, "
        "both read from the record the app already keeps of it. Apply them only while the "
        "question runs. Read the SDK's tags section first (the reference project.setup returns) and use it to "
        "confirm how tags are set. Change nothing else and show me the change, then I will restart the app."
    )


def attribute_prompt() -> str:
    """A span attribute the SDK already sends, turned into a tag: no code change, covers every question."""
    return (
        "Using the AIO MCP server, turn the span attribute gen_ai.request.model into a tag in the AIO project this "
        "app reports to. Call attribute_tag.candidates first (the app has to have been asked a question for it to "
        "show up), then attribute_tag.list to skip it if it is already a tag, then attribute_tag.enable. Don't "
        "change any code. Show me what you enabled."
    )
