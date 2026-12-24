"""The first-time instrumentation prompt: tracing only, no AIO feature (tags, redaction, quality coverage)."""

from __future__ import annotations

PROMPT = """Instrument this app with Acceldata AIO tracing for the first time. Install the latest version of the SDK in this project's environment first. Read the SDK setup (aio_read project.setup) and follow its option names. Don't read or print .env. Change only what is listed below.

1. Create aio_demo/tracing.py with:
   - init(): returns False without AIO_ACCESS_KEY and AIO_SECRET_KEY, or if acceldata_aio_tracer isn't installed, so the app still runs untraced. Otherwise it calls aio.init(service=os.environ.get("OTEL_SERVICE_NAME", "aio-demo")) once. Keep a module-level _started flag, because the Streamlit UI reruns the script on every interaction and the SDK can only be set up once per process. Keys, endpoint, tenant and project come from the AIO_* env vars.
   - turn(conversation_id, question): a context manager around aio.root_span(conversation_id=..., input_preview=question[:200], name="ask_question"). It groups the model, tool and database spans of one question into one trace. It is a nullcontext without the SDK.
   - tool_call(name, arguments): a context manager that starts a span named "execute_tool <name>" with tracer "acceldata_aio_tracer.instrumentation.tools" (use trace.get_tracer(...).start_as_current_span). That scope makes AIO show it as a tool step. Set gen_ai.operation.name="execute_tool", gen_ai.tool.name, gen_ai.tool.type="function" and gen_ai.tool.call.arguments (first 4000 chars). It yields an object with set_result(text, error=False) that sets gen_ai.tool.call.result (first 4000 chars) and, on error, an ERROR span status. If opentelemetry is missing, it yields a no-op.
   - quiet(): a context manager that attaches opentelemetry context with _SUPPRESS_INSTRUMENTATION_KEY set to True, and detaches it in a finally. It is a nullcontext if opentelemetry is missing.
   - status(): a list of (check, passed, what to do) for "SDK installed", "AIO settings in .env" (never show values) and "Tracing enabled".

2. Call tracing.init() once at startup, before any model client or database engine is built: in the CLI entry point and at the top of the Streamlit app.

3. In aio_demo/agents/common.py:
   - Wrap the body of run_sql in tracing.tool_call("run_sql", query). Call span.set_result(out, error=rows is None) with the text the model sees. The tool span must be created inside the question's turn so it lands in the same trace as the model call. A tool span outside a turn becomes a separate trace.
   - Wrap schema_text (the per-table schema lookups) and the reference-answer query in ask_one (the one on the `truth` database) in tracing.quiet(). They are setup and scoring plumbing, not part of the agent's work, and should not appear in the trace.
   - Import tracing lazily and fall back to a no-op if it can't be imported.

4. Wrap every place a question is asked (ask_one in the Streamlit run_agent and in the CLI's ask_and_score) in tracing.turn(conversation_id, q["question"]). In the Streamlit run_agent the conversation_id is st.session_state["chat_id"], so every question of one chat is a trace in the same session; in the CLI it is q["id"].

   Rule: a database call is traced only when it runs inside a tracing.turn(). Every other call must run inside tracing.quiet(). Wrap the following, at the function level, so callers don't need to remember:
   - aio_demo/agents/common.py: schema_text, default_schema, the inspect call inside system_prompt, and the reference query on `truth` in ask_one. run_sql's own run_query stays traced.
   - aio_demo/db/loader.py: every function that touches an engine (copy/load of the BIRD data, writing and reading the META_TABLE, has_table, marking the database broken).
   - aio_demo/db/faults.py: both break functions.
   - aio_demo/features/redaction.py probe and aio_demo/features/rules.py (table and column listing, value sampling).
   - aio_demo/ui.py: the table listing (inspect(...).get_table_names), the row count, the column listing, the data load, the "connecting" step and the "changing the data" step. Page-level code runs on every Streamlit rerun, so a missed call shows up as a stray trace.
   - aio_demo/cli.py: anything that connects or inspects outside a question.
   Then grep the package for engine.connect, engine.begin, inspect(, .execute( and read_sql, and wrap anything that is not run_sql and is not in the list above. Tell me which call sites you wrapped.

Ask one question, and check project.checklist in AIO. I expect one trace per question, with the model call and the run_sql tool call inside it.
"""


def prompt() -> str:
    return PROMPT
