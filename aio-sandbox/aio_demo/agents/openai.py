"""A question-answering agent on the OpenAI SDK (Chat Completions).

The same agent as agents/anthropic.py: a plain tool loop with one tool,
`run_sql`, and no observability code. Chat Completions rather than the
Responses API so one loop serves OpenAI, OpenRouter and other
OpenAI-compatible services. Key, endpoint and model come from agents/__init__.py.
"""

from __future__ import annotations

import json

import openai
from sqlalchemy import Engine

from .common import (MAX_TURNS, REQUEST_TIMEOUT, RUN_SQL_DESCRIPTION, RUN_SQL_PARAMETERS, note_reasoning,
                     run_sql, system_prompt, user_prompt)

RUN_SQL = {
    "type": "function",
    "function": {
        "name": "run_sql",
        "description": RUN_SQL_DESCRIPTION,
        "parameters": RUN_SQL_PARAMETERS,
        "strict": True,
    },
}


def models(api_key: str | None, base_url: str | None) -> list[str]:
    """The model ids this key can use, from the provider's own list (it includes
    models that are not chat models, such as embeddings; the list is not filtered)."""
    client = openai.OpenAI(api_key=api_key, base_url=base_url)
    return sorted(m.id for m in client.models.list())


class Agent:
    def __init__(self, engine: Engine, model: str, api_key: str, base_url: str | None = None):
        self.engine = engine
        self.model = model
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url,
                                    timeout=REQUEST_TIMEOUT, max_retries=1)
        self.system = system_prompt(engine)

    def ask(self, question: str, hint: str = "") -> tuple[str, list[tuple] | None]:
        """Returns the answer text and the rows of the last successful query."""
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": user_prompt(question, hint)},
        ]
        last_rows = None
        for _ in range(MAX_TURNS):
            response = self.client.chat.completions.create(
                model=self.model,
                tools=[RUN_SQL],
                messages=messages,
            )
            message = response.choices[0].message
            messages.append(message)
            if not message.tool_calls:
                return message.content or message.refusal or "(no answer)", last_rows
            note_reasoning(getattr(message, "reasoning", None) or getattr(message, "reasoning_content", None),
                           message.content)
            for call in message.tool_calls:
                out, rows = run_sql(self.engine, json.loads(call.function.arguments)["query"])
                if rows is not None:
                    last_rows = rows
                messages.append({"role": "tool", "tool_call_id": call.id, "content": out})
        return "(gave up after too many steps)", last_rows
