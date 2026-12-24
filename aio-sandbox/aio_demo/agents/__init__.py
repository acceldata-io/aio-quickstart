"""The agents `demo ask` can run: which SDK each uses, and its key, endpoint and model.

Keys keep each provider's own variable names. Model ids differ by provider, so
each agent has its own model variable, AIO_DEMO_<NAME>_MODEL. Any other
OpenAI-compatible service (Groq, Together, a local Ollama or vLLM) is one more
row with sdk "openai" and its base_url.

`litellm` is the exception, and works two ways (see agents/litellm.py):

- **Direct** (default): its model id says which provider to call
  (`gemini/<model>`), and that provider's own key variable is read by
  LiteLLM itself; `key` here is just what `demo providers` shows as an
  example.
- **Through a gateway**: set AIO_DEMO_LITELLM_BASE_URL to a self-hosted
  LiteLLM proxy's URL, and AIO_DEMO_LITELLM_API_KEY to that gateway's own
  key. The model id is then whatever name the gateway uses, not a
  `provider/model` id.

It has no default model either way, because model ids get retired.
"""

from __future__ import annotations

import importlib
import os

AGENTS = {
    "anthropic": {"sdk": "anthropic", "key": "ANTHROPIC_API_KEY", "base_url": None,
                  "model": "claude-haiku-5-5"},
    "openai": {"sdk": "openai", "key": "OPENAI_API_KEY", "base_url": None,
               "model": "gpt-5.4-mini"},
    "openrouter": {"sdk": "openai", "key": "OPENROUTER_API_KEY", "base_url": "https://openrouter.ai/api/v1",
                   "model": "openai/gpt-5.4-mini"},
    "litellm": {"sdk": "litellm", "key": "GEMINI_API_KEY", "base_url": None, "model": None,
                "key_optional": True},
}


def model_var(name: str) -> str:
    return f"AIO_DEMO_{name.upper()}_MODEL"


def _connection(name: str) -> tuple[str, str | None, str | None]:
    """(key variable name, api key, base_url) for agent `name`.

    `litellm` is the only one that can change mode from the environment: set
    AIO_DEMO_LITELLM_BASE_URL to call a gateway instead of a provider directly.
    """
    a = AGENTS[name]
    if name == "litellm":
        gateway = os.environ.get("AIO_DEMO_LITELLM_BASE_URL")
        if gateway:
            return "AIO_DEMO_LITELLM_API_KEY", os.environ.get("AIO_DEMO_LITELLM_API_KEY"), gateway
    return a["key"], os.environ.get(a["key"]), a["base_url"]


def ready(name: str) -> bool:
    """Can agent `name` run with what is in the environment (the key it needs is set)?"""
    _, api_key, base_url = _connection(name)
    return bool(api_key) or bool(AGENTS[name].get("key_optional") and not base_url)


def key_set(name: str) -> bool:
    _, api_key, _ = _connection(name)
    return bool(api_key)


def list_models(name: str) -> list[str]:
    """The model ids this agent's provider says the key can use (empty if it cannot list)."""
    _, api_key, base_url = _connection(name)
    a = AGENTS[name]
    sdk = importlib.import_module(f".{a['sdk']}", __name__)
    return sdk.models(api_key, base_url)


def load(name: str, engine, model: str | None = None):
    """Build agent `name`; the model is `model`, else AIO_DEMO_<NAME>_MODEL, else its default."""
    if name not in AGENTS:
        raise SystemExit(f"Unknown agent {name!r}; pick one of: {', '.join(AGENTS)}")
    a = AGENTS[name]
    key_var, api_key, base_url = _connection(name)
    # key_optional covers direct mode (e.g. a local Ollama needs no key); a gateway's own
    # key is required, since a gateway almost always enforces it (as ours does: try it and see).
    if not ready(name):
        raise SystemExit(f"Set {key_var} (in .env or your shell) to use the {name} agent.")
    model = model or os.environ.get(model_var(name)) or a["model"]
    if not model:
        raise SystemExit(f"Give a model for the {name} agent: --model or {model_var(name)}"
                         + (" (for example gemini/<model>, or whatever name your gateway uses)."
                            if name == "litellm" else "."))
    sdk = importlib.import_module(f".{a['sdk']}", __name__)
    agent = sdk.Agent(engine, model, api_key=api_key, base_url=base_url)
    print(f"Using {model} via {name} at {agent.client.base_url}")
    return agent
