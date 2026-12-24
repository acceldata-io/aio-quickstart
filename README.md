# AIO Quickstart

Sample applications instrumented with [Acceldata AIO](https://www.acceldata.io),
so you can see traces, cost and data protection working on a real workload. The
LangGraph applications use a stand-in model and need **no LLM API key**.

| Application | Start here to see |
|---|---|
| [`aio-base-langgraph`](aio-base-langgraph/) | Traces, spans and sessions, token cost, and rules |
| [`aio-redaction-langgraph`](aio-redaction-langgraph/) | How to keep personal and sensitive data out of AIO |
| [`aio-sandbox`](aio-sandbox/) | A text-to-SQL agent, with data quality problems introduced on purpose to see their impact |

New to AIO? Start with `aio-base-langgraph`.

## Run an app

You need Python 3.10 or newer, and a project in AIO.

```bash
cd aio-base-langgraph            # or aio-redaction-langgraph
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # fill in your AIO settings
set -a; source .env; set +a
python app.py tour
```

The commands above apply to the LangGraph applications. `aio-sandbox` has its own
setup. Each application's README covers its settings, scenarios and troubleshooting
