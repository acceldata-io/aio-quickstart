"""A question-answering agent on LiteLLM.

The same agent as agents/openai.py (Chat Completions format, one tool,
`run_sql`, no observability code). Two ways to use it, decided in
agents/__init__.py by whether AIO_DEMO_LITELLM_BASE_URL is set:

- **Direct** (no base_url): the model id says which provider to call
  (`gemini/<model>`, `bedrock/...`, `azure/...`, `ollama/...`), and LiteLLM
  reads that provider's own key variable (GEMINI_API_KEY for gemini/...).
- **Through a gateway** (base_url set): a self-hosted LiteLLM *proxy server*
  (an internal "LLM gateway" is usually this) that exposes one OpenAI-style
  endpoint for whatever models it is configured with. The model id is
  whatever name the gateway uses for it, not a `provider/model` id, and the
  key is the gateway's own key, not a provider key.
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import litellm
from sqlalchemy import Engine

from .common import (MAX_TURNS, REQUEST_TIMEOUT, RUN_SQL_DESCRIPTION, RUN_SQL_PARAMETERS, note_reasoning,
                     run_sql, system_prompt, user_prompt)

RUN_SQL = {
    "type": "function",
    "function": {
        "name": "run_sql",
        "description": RUN_SQL_DESCRIPTION,
        "parameters": RUN_SQL_PARAMETERS,
    },
}


# Direct mode: which key variable unlocks which LiteLLM provider. Only providers whose key is
# set are listed (LiteLLM's own check, validate_environment, can start a browser login).
PROVIDER_KEYS = {
    "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
    "groq": "GROQ_API_KEY", "mistral": "MISTRAL_API_KEY", "deepseek": "DEEPSEEK_API_KEY",
    "xai": "XAI_API_KEY", "together_ai": "TOGETHERAI_API_KEY", "cohere_chat": "COHERE_API_KEY",
    "perplexity": "PERPLEXITYAI_API_KEY", "fireworks_ai": "FIREWORKS_AI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


BARE_IDS = {"openai", "anthropic", "cohere_chat"}


def models(api_key: str | None, base_url: str | None) -> list[str]:
    """Through a gateway: the models the gateway serves (its OpenAI-style /models).
    Direct: LiteLLM's own chat-model list for every provider whose key is set."""
    if base_url:
        from . import openai as openai_agent
        return openai_agent.models(api_key, base_url)
    found = set()
    for provider, key_var in PROVIDER_KEYS.items():
        if os.environ.get(key_var):
            # a bare id (gemini-...) can route to another provider (Vertex AI), so keep the "provider/" ids,
            # except for the providers LiteLLM routes by the bare name
            found.update(m for m in litellm.models_by_provider.get(provider, [])
                         if litellm.model_cost.get(m, {}).get("mode") == "chat"
                         and (m.startswith(provider + "/") or provider in BARE_IDS))
    return sorted(found)


class Agent:
    def __init__(self, engine: Engine, model: str, api_key: str | None = None, base_url: str | None = None):
        self.engine = engine
        # Through a gateway, the gateway speaks the OpenAI format. Without the "openai/"
        # prefix, LiteLLM picks a provider from the name (a "gemini-..." name goes to
        # Gemini's native API, which the gateway rejects with 405).
        if base_url and not model.startswith("openai/"):
            model = f"openai/{model}"
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        # the shared code prints and reports `client.base_url`
        self.client = SimpleNamespace(
            base_url=base_url or "LiteLLM, direct (the provider is the start of the model id)")
        self.system = system_prompt(engine)

    def ask(self, question: str, hint: str = "") -> tuple[str, list[tuple] | None]:
        """Returns the answer text and the rows of the last successful query."""
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": user_prompt(question, hint)},
        ]
        last_rows = None
        for _ in range(MAX_TURNS):
            response = litellm.completion(
                model=self.model, tools=[RUN_SQL], messages=messages,
                api_key=self.api_key, api_base=self.base_url,
                timeout=REQUEST_TIMEOUT, num_retries=1,
            )
            message = response.choices[0].message
            messages.append(message.model_dump(exclude_none=True))
            if not message.tool_calls:
                return message.content or "(no answer)", last_rows
            note_reasoning(getattr(message, "reasoning_content", None), message.content)
            for call in message.tool_calls:
                out, rows = run_sql(self.engine, json.loads(call.function.arguments)["query"])
                if rows is not None:
                    last_rows = rows
                messages.append({"role": "tool", "tool_call_id": call.id, "content": out})
        return "(gave up after too many steps)", last_rows
