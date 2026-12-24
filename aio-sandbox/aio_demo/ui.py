"""The web UI (`demo ui`): the same load / ask / break / reset the CLI has, in a browser.

It calls the same functions as cli.py. Provider keys and database credentials come from
.env (or the shell) and are never shown; a URL typed in the sidebar lives in this browser
session only.
"""

from __future__ import annotations

import contextlib
import html
import os
import uuid
from types import SimpleNamespace

import pandas as pd
import streamlit as st
from dotenv import find_dotenv, load_dotenv
from sqlalchemy import MetaData, Table, func, inspect, select
from sqlalchemy.engine import make_url

load_dotenv(find_dotenv(usecwd=True))

from aio_demo import agents, cli  # noqa: E402  (after .env, so env-based defaults see it)

# Optional: tracing is set up once the app is instrumented. The UI works without it.
try:
    from aio_demo import tracing
except ImportError:
    tracing = None
else:
    tracing.init()



def quiet():
    """Database calls the app makes for itself (loading, schema reads, status checks) are not a question:
    keep them out of the traces."""
    return tracing.quiet() if tracing is not None else contextlib.nullcontext()


from aio_demo.agents.common import MAX_ROWS, ask_one  # noqa: E402
from aio_demo.datasets import bird  # noqa: E402
from aio_demo.db import dialects, faults  # noqa: E402
from aio_demo.db.loader import META_TABLE, read_meta, record_break  # noqa: E402

st.set_page_config(page_title="AIO Sandbox", page_icon=":material/science:", layout="wide")

CSS = """
<style>
.block-container { padding-top: 2.2rem; max-width: 1180px; }
h1, h2, h3, h4 { letter-spacing: -0.02em; }
h5 { font-size: .78rem !important; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; opacity: .65; }
:root { --accent: 99, 102, 241; }
[data-testid="stSidebar"] { box-shadow: 4px 0 24px rgba(30, 34, 53, .05); }
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding-top: .5rem; }
button[role="tab"] { font-weight: 600; padding: .55rem 1rem; border-radius: 10px 10px 0 0; }
[data-baseweb="tab-list"] { gap: .25rem; }
.stButton > button, .stDownloadButton > button { font-weight: 600; transition: box-shadow .15s, transform .15s; }
.stButton > button:hover { box-shadow: 0 4px 14px rgba(var(--accent), .28); transform: translateY(-1px); }
.stButton > button[kind="primary"] { background: linear-gradient(135deg, #4f46e5, #7c3aed); border: 0; color: #fff; }
[data-testid="stAlert"] { border-radius: 12px; }
[data-testid="stCodeBlock"] { border-radius: 12px; border: 1px solid rgba(var(--accent), .15); }
.st-key-theme_switch { display: flex; justify-content: flex-end; }
.hero h1 { font-size: 2.1rem; margin: 0 0 .15rem 0; padding: 0; }
.hero h1::after { content: ""; display: block; width: 2.6rem; height: 3px; margin-top: .45rem;
  border-radius: 3px; background: linear-gradient(90deg, rgb(var(--accent)), rgba(var(--accent), .15)); }
.hero p { margin: .7rem 0 .9rem 0; opacity: .7; }
[data-testid="stVerticalBlockBorderWrapper"] { border-color: rgba(var(--accent), .16) !important;
  border-radius: 14px; background: #ffffff; box-shadow: 0 1px 2px rgba(30, 34, 53, .04), 0 6px 20px rgba(30, 34, 53, .05); }
.pill { display: inline-flex; align-items: center; gap: .45rem; padding: .22rem .7rem;
  margin: 0 .4rem .4rem 0; border-radius: 999px; font-size: .8rem; font-weight: 600;
  border: 1px solid color-mix(in srgb, currentColor 20%, transparent);
  background: color-mix(in srgb, currentColor 5%, transparent); }
.pill::before { content: ""; width: .5rem; height: .5rem; border-radius: 50%;
  background: color-mix(in srgb, currentColor 40%, transparent); }
.pill.ok::before { background: #22c55e; } .pill.bad::before { background: #ef4444; }
.pill.warn::before { background: #f59e0b; } .pill.info::before { background: #6366f1; }
.pill.mute { font-weight: 500; opacity: .8; }
.pill.db { background: rgba(var(--accent), .13); border-color: rgba(var(--accent), .35); }
.pill.db::before { background: rgb(var(--accent)); }
.pill.info { background: rgba(var(--accent), .13); border-color: rgba(var(--accent), .35); }
.pill.ok { background: rgba(34, 197, 94, .09); border-color: rgba(34, 197, 94, .3); }
.pill.bad { background: rgba(239, 68, 68, .09); border-color: rgba(239, 68, 68, .3); }
.pill.warn { background: rgba(245, 158, 11, .1); border-color: rgba(245, 158, 11, .32); }
.side-label { font-size: .72rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
  opacity: .6; margin: 1.1rem 0 .3rem 0; }
.verdict { display: flex; align-items: center; gap: .6rem; font-weight: 700; margin-bottom: .7rem;
  padding: .45rem .8rem; border-radius: 8px; border-left: 4px solid #94a3b8;
  background: rgba(148, 163, 184, .1); }
.verdict.ok { border-left-color: #22c55e; background: rgba(34, 197, 94, .1); }
.verdict.bad { border-left-color: #ef4444; background: rgba(239, 68, 68, .1); }
.verdict .dot { width: .75rem; height: .75rem; border-radius: 50%; }
.verdict.ok .dot { background: #22c55e; } .verdict.bad .dot { background: #ef4444; }
.verdict.none .dot { background: #94a3b8; }
.verdict small { font-weight: 500; opacity: .7; }
.qtext { font-size: 1.05rem; font-weight: 600; margin-bottom: .5rem; }
.muted { opacity: .65; font-size: .88rem; }
.busy-overlay { position: fixed; inset: 0; z-index: 999990; pointer-events: auto; cursor: progress;
  background: rgba(var(--accent), .07); display: flex; justify-content: center; align-items: flex-start; }
.busy-card { margin-top: 4.2rem; display: flex; align-items: center; gap: .75rem; padding: .7rem 1.2rem;
  border-radius: 999px; font-weight: 600; background: Canvas; color: CanvasText;
  border: 1px solid rgba(var(--accent), .45); box-shadow: 0 8px 28px rgba(0, 0, 0, .22); }
.busy-spin { width: 1.1rem; height: 1.1rem; border-radius: 50%; border: 3px solid rgba(var(--accent), .25);
  border-top-color: rgb(var(--accent)); animation: busy-rot .8s linear infinite; }
@keyframes busy-rot { to { transform: rotate(360deg); } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)
# Streamlit cannot switch its theme from the script, so the dark theme inverts the page's colours and turns the hues back;
# images and charts are inverted again so they keep their own colours.
DARK_CSS = """
<style>
html { filter: invert(1) hue-rotate(180deg); background: #fff; }
html :is(img, video) { filter: invert(1) hue-rotate(180deg); }
</style>
"""
st.session_state["busy_slot"] = st.empty()  # the loading overlay lives here: outside the tabs, so it covers them all


# ---------------------------------------------------------------- small helpers

def pill(text: str, kind: str = "") -> str:
    return f'<span class="pill {kind}">{html.escape(text)}</span>'


def table(rows) -> None:
    df = pd.DataFrame([list(r) for r in rows], columns=None)
    try:
        st.dataframe(df, hide_index=True, width="stretch")
    except Exception:  # mixed cell types that Arrow cannot hold
        st.dataframe(df.astype(str), hide_index=True, width="stretch")


def brief(rows, limit: int = 5) -> str:
    """Rows as short plain text (no column headers: the queries carry no names worth showing)."""
    if not rows:
        return "no rows"
    lines = [", ".join(str(v) for v in r) for r in list(rows)[:limit]]
    return "\n".join(lines) + (f"\n... {len(rows) - limit} more" if len(rows) > limit else "")


def flash(kind: str, message: str) -> None:
    st.session_state["flash"] = (kind, message)


class LiveLog:
    """A stdout stand-in that shows what the loader prints, as it prints it."""

    def __init__(self, area):
        self.area, self.text = area, ""

    def write(self, s):
        self.text += s
        self.area.code(self.text, language=None)
        return len(s)

    def flush(self):
        pass


@contextlib.contextmanager
def data_busy(message: str = "Data is getting loaded ..."):
    """Show a loader over the whole page (every tab) while the data changes, so switching tabs mid-load
    doesn't look like the app is idle or the old data is current."""
    area = st.session_state.get("busy_slot") or st.empty()
    area.markdown(f'<div class="busy-overlay"><div class="busy-card"><div class="busy-spin"></div>'
                  f'{html.escape(message)}</div></div>', unsafe_allow_html=True)
    try:
        yield
    finally:
        area.empty()


def run_logged(title: str, fn) -> str | None:
    """Run fn() with a live log. Returns None on success, else the error text."""
    box = st.status(title, expanded=True)
    log = LiveLog(box.empty())
    error = None
    try:
        with quiet(), data_busy("Data is getting loaded ..."), contextlib.redirect_stdout(log):
            fn()
    except (Exception, SystemExit) as e:
        error = str(e.code if isinstance(e, SystemExit) else e)
    box.update(label=title + (" failed" if error else " done"), state="error" if error else "complete",
               expanded=bool(error))
    if error:
        box.error(error)
    st.session_state["last_log"] = log.text
    return error


@st.cache_resource(show_spinner=False)
def make_engine(url: str):
    with quiet():
        return cli._engine(SimpleNamespace(url=url))


@st.cache_data(show_spinner="Reading the question files ...")
def bird_overview() -> dict[str, int]:
    return bird.question_counts()


@st.cache_data(show_spinner=False)
def bird_questions(db: str) -> list[dict]:
    return bird.questions(db)


def fetch_state(engine) -> dict:
    with quiet():
        names = inspect(engine).get_table_names()
        return {
            "meta": read_meta(engine) if META_TABLE in names else None,
            "tables": sorted(t for t in names if t != META_TABLE),
        }


def get_state(engine, url: str, refresh: bool = False) -> dict:
    store = st.session_state.setdefault("db_state", {})
    if refresh or url not in store:
        try:
            store[url] = fetch_state(engine)
        except Exception as e:  # not kept: the next run tries again, so one failed connect does not stick
            store.pop(url, None)
            return {"error": str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__}
    return store[url]


# ---------------------------------------------------------------- sidebar: target, provider, model

schemes = list(dialects.DIALECTS)


def functional(s: str) -> bool:
    """Tested, its driver is installed, and it is ready to use: SQLite always, the others once their URL is in .env."""
    d = dialects.DIALECTS[s]
    return bool(d["tested"] and dialects.installed(d) and (s == "sqlite" or dialects.default_url(s)[1]))

start_scheme = "sqlite"  # always open on SQLite; every other target's URL from .env is one click away

with st.sidebar:
    st.markdown("### AIO Sandbox")
    st.caption("Text-to-SQL")

    st.markdown('<div class="side-label">Target database</div>', unsafe_allow_html=True)
    scheme = st.selectbox(
        "Target database", schemes,
        index=schemes.index(start_scheme) if start_scheme in schemes else 0,
        format_func=lambda s: (("\U0001F7E2  " if functional(s) else "\U0001F534  ") + dialects.DIALECTS[s]["name"]
                               + ("" if dialects.installed(dialects.DIALECTS[s]) else "  (driver missing)")),
        label_visibility="collapsed")
    dialect = dialects.DIALECTS[scheme]
    url_default, from_env = dialects.default_url(scheme)
    url_key = f"url_{scheme}"
    st.session_state.setdefault(url_key, url_default)
    if from_env and st.session_state[url_key] == dialects.example_url(scheme) != url_default:
        st.session_state[url_key] = url_default  # a placeholder remembered from before .env was filled in
    masked = False
    try:
        masked = bool(make_url(url_default).password)
    except Exception:
        pass
    with st.expander("Connection", expanded=not from_env):
        url = st.text_input("SQLAlchemy URL", key=url_key, type="password" if masked else "default",
                            help="From AIO_DEMO_URL or AIO_DEMO_URL_" + scheme.upper() + " in .env when set.")
        st.caption(("Read from .env. " if from_env else "Not set in .env: edit this URL. ") + "Format: " + dialect["url"])
    url = url.strip()

    st.markdown('<div class="side-label">Model</div>', unsafe_allow_html=True)
    names = list(agents.AGENTS)
    env_agent = os.environ.get("AIO_DEMO_AGENT")
    start_agent = env_agent if env_agent in names else next((n for n in names if agents.ready(n)), names[0])
    provider = st.selectbox(
        "Provider", names, index=names.index(start_agent), label_visibility="collapsed",
        format_func=lambda n: n if agents.ready(n) else f"{n}  (add {agents._connection(n)[0]})")
    provider_ready = agents.ready(provider)
    default_model = os.environ.get(agents.model_var(provider)) or agents.AGENTS[provider]["model"] or ""
    listed = st.session_state.get(f"models_{provider}")
    if listed:
        options = list(dict.fromkeys(([default_model] if default_model else []) + listed)) + ["Other ..."]
        choice = st.selectbox("Model", options, key=f"model_pick_{provider}")
        model = (st.text_input("Model id", key=f"model_other_{provider}") if choice == "Other ..." else choice)
    else:
        model = st.text_input(
            "Model", value=default_model, key=f"model_{provider}",
            placeholder="gemini/<model>, or the name your gateway uses" if provider == "litellm" else "")
    if provider_ready:
        if st.button("List this key's models" if provider != "litellm" else "List available models",
                     icon=":material/list:", width="stretch"):
            try:
                with st.spinner(f"Fetching models from {provider} ..."):
                    found = agents.list_models(provider)
            except Exception as e:
                st.error(f"Could not list models: {e}")
            else:
                if found:
                    st.session_state[f"models_{provider}"] = found
                    st.rerun()
                st.warning("No models found. For LiteLLM, set AIO_DEMO_LITELLM_BASE_URL and its key for a gateway, "
                           "or a provider key such as GEMINI_API_KEY, then restart. You can still type a model id.")
    if not provider_ready:
        st.warning(f"No key for {provider}. Add {agents._connection(provider)[0]} to .env and restart.")
    model = (model or "").strip()


# ---------------------------------------------------------------- connect

engine, connect_error = None, None
# the first connection to a target can take a while (Snowflake, BigQuery ...): show the same loader as for loading data
connecting = url not in st.session_state.get("db_state", {})


def connect_busy():
    return data_busy(f"Connecting to {dialect['name']} ...") if connecting else contextlib.nullcontext()


if not dialects.installed(dialect):
    connect_error = f"The {dialect['name']} driver is not installed: pip install {dialect['package']}"
elif scheme != "sqlite" and url == dialects.example_url(scheme):  # SQLite's example is a real, usable URL
    connect_error = (f"This is still the example URL. Fill in your {dialect['name']} URL under Connection in the "
                     f"sidebar, or set AIO_DEMO_URL_{scheme.upper()} in .env and restart the UI.")
else:
    try:
        with connect_busy():
            engine = make_engine(url)
    except (Exception, SystemExit) as e:
        connect_error = str(e.code if isinstance(e, SystemExit) else e)

state = {}
if engine is not None:
    with connect_busy():
        state = get_state(engine, url)
    if "error" in state:
        connect_error, engine = state["error"], None

meta = state.get("meta")
tables = state.get("tables", [])
broken = bool(meta and meta.get("state") == "broken")
breaks = [b for b in (meta or {}).get("breaks", "").split("\n") if b]

# Answers shown in Ask and AIO features belong to the data they were asked against: when the target database or
# the loaded database changes, drop them instead of showing stale results under the new data.
_scope = (url, (meta or {}).get("db"))
if st.session_state.get("results_scope", _scope) != _scope:
    for _k in [k for k in st.session_state if isinstance(k, str) and k.startswith("aio_res_")] + ["single", "batch"]:
        st.session_state.pop(_k, None)
st.session_state["results_scope"] = _scope

# One chat is one session: every question asked in it is a trace in the same conversation (session) in AIO.
# New chat drops the answers and starts a fresh session. Runs as a button callback, before the widgets are built.
if "chat_id" not in st.session_state:
    st.session_state["chat_id"] = f"chat-{uuid.uuid4().hex[:12]}"
    st.session_state["chat_turns"] = 0

st.session_state.setdefault("qtable_n", 0)  # changes after each question, which empties the table's selection


def new_chat():
    for k in [k for k in st.session_state if isinstance(k, str) and k.startswith("aio_res_")] + ["single", "batch"]:
        st.session_state.pop(k, None)
    st.session_state["own_q"] = ""
    st.session_state["chat_id"] = f"chat-{uuid.uuid4().hex[:12]}"
    st.session_state["chat_turns"] = 0


with st.sidebar:
    if engine is None:
        st.markdown(pill("Not connected", "bad"), unsafe_allow_html=True)
        if st.button("Retry", icon=":material/refresh:", width="stretch"):
            st.session_state.get("db_state", {}).pop(url, None)
            make_engine.clear()
            st.rerun()
    st.divider()
    on_config = st.session_state.get("page") == "config"
    st.button("Back to the app" if on_config else "Config",
              icon=":material/arrow_back:" if on_config else ":material/settings:", width="stretch",
              on_click=lambda: st.session_state.update(page=None if on_config else "config"))


# ---------------------------------------------------------------- header

head, switch = st.columns([8, 2], vertical_alignment="top")
with head:
    st.markdown('<div class="hero"><h1>AIO Sandbox</h1><p>Load a database, ask questions, break the data, '
                'and watch the answers go wrong.</p></div>', unsafe_allow_html=True)
with switch:
    with st.container(key="theme_switch"):  # top right: sun for light, moon for dark
        if st.toggle(":material/light_mode: / :material/dark_mode:", key="dark_theme", help="Switch between the light and the dark theme"):
            st.markdown(DARK_CSS, unsafe_allow_html=True)

chips = [pill(dialect["name"], "info")]
if meta:
    chips.append(pill(f"{meta['db']} ({bird.DATABASES[meta['db']][1]})"
                      if meta["db"] in bird.DATABASES else meta["db"], "db"))
    chips.append(pill("Data broken" if broken else "Data clean", "bad" if broken else "ok"))
elif engine is not None:
    chips.append(pill("Nothing loaded", "warn"))
chips.append(pill(f"{provider} / {model or 'no model'}", "db"))
st.markdown("".join(chips), unsafe_allow_html=True)

if "flash" in st.session_state:
    kind, message = st.session_state.pop("flash")
    st.toast(message, icon=":material/check_circle:" if kind == "success" else ":material/error:")

if connect_error:
    st.error(f"**Cannot use this target.** {connect_error}", icon=":material/link_off:")

def config_page() -> None:
    st.subheader("Target databases")
    st.dataframe(pd.DataFrame([{
        "Database": d["name"],
        "Driver": "installed" if dialects.installed(d) else f"pip install {d['package']}",
        "Tested": "yes" if d["tested"] else "not yet",
        "Break": "works" if s in faults.SAMPLE else "not yet",
        "In .env": "yes" if dialects.default_url(s)[1] else "no",
        "Example URL": d["url"],
    } for s, d in dialects.DIALECTS.items()]), hide_index=True, width="stretch")
    st.caption("Set AIO_DEMO_URL (or AIO_DEMO_URL_<DATABASE>, for example AIO_DEMO_URL_SNOWFLAKE) in .env to start with "
               "a URL already filled in. Snowflake signs in with SNOWFLAKE_PRIVATE_KEY_FILE, BigQuery with "
               "GOOGLE_APPLICATION_CREDENTIALS.")

    st.subheader("Providers")
    st.dataframe(pd.DataFrame([{
        "Provider": n,
        "Key": "set" if agents.ready(n) else "missing",
        "Key variable": agents._connection(n)[0],
        "Default model": os.environ.get(agents.model_var(n)) or a["model"] or "(type one)",
    } for n, a in agents.AGENTS.items()]), hide_index=True, width="stretch")
    st.caption("Keys are read from .env and never shown here. Restart the UI after changing .env.")

    st.subheader("Databases")
    counts = bird_overview()
    st.dataframe(pd.DataFrame([{"Database": d, "Size (MB)": mb, "Part": part, "Questions": counts.get(d, 0)}
                               for d, (mb, part) in bird.DATABASES.items()]), hide_index=True, width="stretch")


if st.session_state.get("page") == "config":
    st.subheader("Config")
    config_page()
    st.stop()

TAB_NAMES = ["Ask", "Data", "Break", "AIO features"]
try:
    t_ask, t_data, t_break, t_aio = st.tabs(TAB_NAMES, default="Ask" if meta else "Data")
except TypeError:
    t_ask, t_data, t_break, t_aio = st.tabs(TAB_NAMES)


def need_target():
    st.info("Pick a working target database in the sidebar first.", icon=":material/arrow_back:")


# ---------------------------------------------------------------- Data tab

with t_data:
    if engine is None:
        need_target()
    else:
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.subheader("Load a database")
            counts = bird_overview()
            choices = list(bird.DATABASES)
            current = meta["db"] if meta and meta["db"] in choices else choices[0]
            db = st.selectbox(
                "database", choices, index=choices.index(current), key="load_db",
                format_func=lambda d: f"{d}   ·   {bird.DATABASES[d][0]} MB   ·   {bird.DATABASES[d][1]}"
                                      f"   ·   {counts.get(d, 0)} questions")
            st.caption("Loading replaces the tables of any database loaded here before. "
                       "Tables you added yourself are left alone.")
            if st.button(f"Load {db} into {dialect['name']}", type="primary", icon=":material/download:"):
                def do_load():
                    cli._load(engine, db)
                err = run_logged(f"Loading {db}", do_load)
                get_state(engine, url, refresh=True)
                if err is None:
                    flash("success", f"Loaded {db}.")
                    st.rerun()
        with right:
            st.subheader("Current data")
            with st.container(border=True):
                if meta:
                    st.markdown(f"**{meta['db']}**  \n<span class='muted'>{bird.DATABASES[meta['db']][1]} part, "
                                f"{len(tables)} tables</span>" if meta["db"] in bird.DATABASES
                                else f"**{meta['db']}**", unsafe_allow_html=True)
                    st.markdown(pill("Broken" if broken else "Clean", "bad" if broken else "ok"), unsafe_allow_html=True)
                    for b in breaks:
                        st.markdown(f"- {b}")
                    if st.button("Reset to clean data", icon=":material/restart_alt:", disabled=not broken,
                                 help="Reloads the database, undoing every break.", width="stretch"):
                        err = run_logged(f"Resetting {meta['db']}", lambda: cli._load(engine, meta["db"]))
                        get_state(engine, url, refresh=True)
                        if err is None:
                            flash("success", "Data is clean again.")
                            st.rerun()
                else:
                    st.markdown("Nothing loaded by this app yet.  \n<span class='muted'>Pick a database on the "
                                "left and load it.</span>", unsafe_allow_html=True)
            if st.session_state.get("last_log"):
                with st.expander("Last load log"):
                    st.code(st.session_state["last_log"], language=None)

# ---------------------------------------------------------------- Break tab

with t_break:
    if engine is None:
        need_target()
    elif meta is None:
        st.info("Load a database first (Data tab).", icon=":material/database:")
    else:
        st.subheader("Break the data")
        if scheme not in faults.SAMPLE:
            st.warning(f"Break is not available on {dialect['name']} yet. Ask still works.", icon=":material/block:")
        else:
            st.caption("Changes the real tables in the target. The answers the agent gives will drift away "
                       "from the reference. Reset (Data tab) puts the clean data back.")
            c1, c2 = st.columns(2, gap="large")
            with c1:
                kind = st.radio("What to do", ["nulls", "duplicates"], horizontal=True,
                                format_func={"nulls": "Blank out values", "duplicates": "Duplicate rows"}.get)
                table_name = st.selectbox("Table", tables)
                nkey = ("count", url, table_name)
                if nkey not in st.session_state:
                    with quiet(), engine.connect() as conn:
                        st.session_state[nkey] = conn.execute(select(func.count()).select_from(
                            Table(table_name, MetaData(), autoload_with=engine))).scalar()
                size = st.session_state[nkey]
                st.caption(f"{table_name} has {size:,} rows.")
            with c2:
                column = None
                if kind == "nulls":
                    ckey = ("cols", url, table_name)
                    if ckey not in st.session_state:
                        with quiet():
                            st.session_state[ckey] = [c["name"] for c in inspect(engine).get_columns(table_name)]
                    column = st.selectbox("Column", st.session_state[ckey])
                else:
                    st.markdown("<div class='muted' style='margin-top:1.9rem'>A copy of the chosen rows is added to "
                                "the table.</div>", unsafe_allow_html=True)
                percent = st.slider("Share of rows", 1, 100, 20, format="%d%%")
            if size * percent / 100 < 1:
                st.warning(f"{percent}% of {size} rows is less than one row, so this may change nothing. "
                           "Raise the share or pick a bigger table.", icon=":material/info:")
            if st.button("Apply break", type="primary", icon=":material/bolt:"):
                try:
                    with st.spinner("Changing the data ..."), data_busy("Data is being changed ..."), quiet():
                        n, what = faults.apply(engine, kind, table_name, percent, column)
                        if n:
                            record_break(engine, what)
                    st.session_state.pop(nkey, None)
                    get_state(engine, url, refresh=True)
                    if n:
                        flash("success", f"{n} rows changed in {table_name}.")
                        st.rerun()
                    st.warning("0 rows changed, so the data is still clean. Raise the share or pick a bigger table.",
                               icon=":material/info:")
                except (Exception, SystemExit) as e:
                    st.error(str(e.code if isinstance(e, SystemExit) else e))
        if breaks:
            st.markdown("**Applied so far**")
            for b in breaks:
                st.markdown(f"- {b}")


# ---------------------------------------------------------------- Ask tab

def show_result(r, key: str) -> None:
    if r.blocked:
        verdict = (f'<div class="verdict bad"><span class="dot"></span>Blocked by a guardrail '
                   f'<small>({html.escape(r.blocked)})</small></div>')
    elif r.correct is True:
        verdict = '<div class="verdict ok"><span class="dot"></span>Matches the reference answer</div>'
    elif r.correct is False:
        verdict = '<div class="verdict bad"><span class="dot"></span>Does not match the reference answer</div>'
    else:
        why = r.note or ("your own question has no reference answer" if not r.question.get("sql") else "not scored")
        verdict = f'<div class="verdict none"><span class="dot"></span>Not scored <small>({html.escape(why)})</small></div>'
    with st.container(border=True):
        st.markdown(f"<div class='qtext'>{html.escape(r.question['question'])}</div>", unsafe_allow_html=True)
        st.markdown(verdict, unsafe_allow_html=True)
        st.markdown(r.answer or "_(no answer)_")
    if not r.steps:
        st.caption(":material/info: The agent answered without running any query (no tool call).")
    else:
        with st.expander(f"How Agent arrived at the answer ({len(r.steps)})", expanded=r.correct is False):
            for i, step in enumerate(r.steps, 1):
                took = (f" · model {step['model_seconds']:.1f}s · query {step['seconds']:.2f}s"
                        if "seconds" in step else "")
                st.markdown(f"**{i}. `{step.get('tool', 'run_sql')}`**{took}")
                if step.get("reasoning"):
                    st.markdown("**Reasoning**\n\n" + "\n".join("> " + ln for ln in step["reasoning"].splitlines()))
                st.code(step["query"], language="sql")
                if step["error"]:
                    st.error(step["error"])
                else:
                    st.caption(f"Returned {len(step['rows'])} row(s)"
                               + (f", showing the first {MAX_ROWS}" if len(step["rows"]) >= MAX_ROWS else "")
                               + (":" if step["rows"] else ""))
                    if step["rows"]:
                        st.code(brief(step["rows"]), language=None)
    if r.question.get("sql"):
        with st.expander("Reference answer", expanded=r.correct is False):
            st.code(r.question["sql"], language="sql")
            if r.expected is not None:
                a, b = st.columns(2)
                with a:
                    st.markdown("**Expected**")
                    st.code(brief(r.expected), language=None)
                with b:
                    st.markdown("**Agent's last query**")
                    st.code(brief(r.rows), language=None)


chat_note = None  # the "Session ... · n questions" caption in the Ask tab, redrawn as questions are asked


def show_session():
    if chat_note is not None:
        n = st.session_state["chat_turns"]
        chat_note.caption(f"Session {st.session_state['chat_id']} · {n} question{'s' if n != 1 else ''}")


def run_agent(questions: list[dict], scored: bool):
    """Ask each question; returns the list of Results, or None if the agent could not start."""
    try:
        agent = agents.load(provider, engine, model or None)
    except SystemExit as e:
        st.error(str(e.code), icon=":material/key:")
        return None
    truth = bird.clean(meta["db"]) if (scored and meta) else None
    results, bar = [], st.progress(0.0, text="Asking ...") if len(questions) > 1 else None
    for i, q in enumerate(questions, 1):
        try:
            with st.spinner(f"Asking {provider}: {q['question'][:80]}"):
                if tracing is not None:
                    with tracing.turn(st.session_state["chat_id"], q["question"]):
                        results.append(ask_one(agent, q, truth))
                else:
                    results.append(ask_one(agent, q, truth))
            st.session_state["chat_turns"] += 1
            show_session()
        except Exception as e:
            if type(e).__name__ == "GuardBlockedError":  # an AIO gate refused the question
                st.warning(f"Blocked by a guardrail: {e}", icon=":material/shield:")
                break
            st.error(f"{type(e).__name__}: {e}  \nCheck the key, the model name and your network/VPN.",
                     icon=":material/error:")
            break
        if bar:
            bar.progress(i / len(questions), text=f"Asked {i} of {len(questions)}")
    if bar:
        bar.empty()
    return results


with t_ask:
    if engine is None:
        need_target()
    else:
        top, chat = st.columns([4, 2], vertical_alignment="center")
        with top:
            mode = st.radio("What to ask", ["A dataset question", "Your own question", "A batch"], horizontal=True,
                            label_visibility="collapsed")
        with chat:
            st.button("New chat", icon=":material/add_comment:", on_click=new_chat, width="stretch", type="primary",
                      help="Clears the answers and starts a new session: the next question opens a new one in AIO.")
            chat_note = st.empty()
            show_session()
        if broken:
            st.warning("The data is broken on purpose. Some answers below are expected to be wrong.",
                       icon=":material/bug_report:")
        can_ask = provider_ready and bool(model or provider != "litellm")
        if not provider_ready:
            st.info(f"Add {agents._connection(provider)[0]} to .env to ask with {provider}, or pick another provider.",
                    icon=":material/key:")

        if mode == "Your own question":
            text = st.text_area("Question", placeholder="How many superheroes are taller than 200cm?", height=100,
                                key="own_q")
            if st.button("Ask", type="primary", icon=":material/send:", disabled=not (can_ask and text.strip())):
                res = run_agent([{"id": "adhoc", "question": text.strip()}], scored=False)
                st.session_state["single"] = res[0] if res else None
            if st.session_state.get("single") and st.session_state["single"].question["id"] == "adhoc":
                show_result(st.session_state["single"], "own")

        elif meta is None:
            st.info("Load a database first (Data tab) to browse its questions.", icon=":material/database:")

        else:
            qs = bird_questions(meta["db"])
            find = st.text_input("Search the questions", placeholder="Type to filter ...", label_visibility="collapsed")
            shown = [q for q in qs if find.lower() in q["question"].lower() or find.lower() in q["id"].lower()]
            st.caption(f"{len(shown)} of {len(qs)} questions in {meta['db']}")

            if mode == "A dataset question":
                df = pd.DataFrame({"id": [q["id"] for q in shown], "question": [q["question"] for q in shown],
                                   "": ["Ask ▸"] * len(shown)})
                # The table is rebuilt after each question (the key changes), so its selection is empty again and
                # the same question can be clicked and asked again.
                event = st.dataframe(df, hide_index=True, width="stretch", height=280, on_select="rerun",
                                     selection_mode="single-cell", key=f"qtable_{meta['db']}_{find}_{st.session_state['qtable_n']}",
                                     column_config={"id": st.column_config.Column(width="small"),
                                                    "": st.column_config.Column(width="small")})
                cells = event.selection.cells
                if cells and can_ask:
                    clicked = shown[cells[0][0]]
                    res = run_agent([clicked], scored=True)
                    st.session_state["single"] = res[0] if res else None
                    if res:
                        st.session_state["qtable_n"] += 1
                        st.rerun()
                elif not cells:
                    st.caption("Click a question to ask it.")
                single = st.session_state.get("single")
                if single and single.question["id"] != "adhoc":
                    if single.question.get("evidence"):
                        st.caption("Hint given to the agent: " + single.question["evidence"])
                    show_result(single, "bird")

            else:  # a batch
                n = st.slider("How many (the first ones in the list above)", 1, min(25, max(len(shown), 1)),
                              min(5, max(len(shown), 1)))
                if st.button(f"Ask {n} question{'s' if n != 1 else ''}", type="primary", icon=":material/playlist_play:",
                             disabled=not (can_ask and shown)):
                    st.session_state["batch"] = run_agent(shown[:n], scored=True)
                batch = st.session_state.get("batch")
                if batch:
                    scored = [r for r in batch if r.correct is not None]
                    wins = sum(r.correct for r in scored)
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Match the reference", f"{wins} / {len(scored)}" if scored else "n/a")
                    m2.metric("Asked", len(batch))
                    m3.metric("Not scored", len(batch) - len(scored))
                    for r in batch:
                        mark = "BLOCKED" if r.blocked else {True: "match", False: "MISMATCH", None: "not scored"}[r.correct]
                        with st.expander(f"{r.question['id']}  ·  {mark}  ·  {r.question['question'][:90]}",
                                         expanded=False):
                            show_result(r, r.question["id"])


# ---------------------------------------------------------------- AIO features tab

FEATURES = ["Rules", "Tags", "Redaction", "Guardrails", "Quality coverage"]


def instrumentation_checks() -> list[tuple[str, bool, str]]:
    """What the tab shows as 'is this app instrumented'. Without the tracing module everything is red."""
    if tracing is not None:
        return tracing.status()
    return [
        ("SDK installed", False, "Instrument the app through the AIO MCP server (project.setup)"),
        ("AIO settings in .env", False, "Set AIO_TENANT_ID, AIO_PROJECT_ID, AIO_ENDPOINT, AIO_ACCESS_KEY, AIO_SECRET_KEY in .env"),
        ("Tracing enabled", False, "Restart the app after fixing the above (settings are read at startup)"),
    ]


with t_aio:
    checks = instrumentation_checks()
    instrumented = all(ok for _, ok, _ in checks)
    with st.expander("Instrumentation: " + ("ready" if instrumented else "not ready"),
                     expanded=not instrumented, icon=":material/check_circle:" if instrumented else ":material/error:"):
        for label, ok, hint in checks:
            extra = "" if ok else f"<span class='muted'>{html.escape(hint)}</span>"
            st.markdown(pill(label, "ok" if ok else "bad") + extra, unsafe_allow_html=True)
    if not instrumented:
        st.info("Instrument the app first. The AIO features open once every check above is green.",
                icon=":material/lock:")
        from aio_demo.features import instrument as instrument_catalogue

        with st.expander("Prompt to instrument the app", expanded=False, icon=":material/terminal:"):
            st.caption("Paste this into your code editor, let it make the change, then restart the app.")
            st.code(instrument_catalogue.prompt(), language=None, wrap_lines=True, height=420)
    elif engine is None:
        need_target()
    elif meta is None:
        st.info("Load a database first (Data tab).", icon=":material/database:")
    else:
        st.markdown("**Select the feature you want to try**")
        feature = st.selectbox("Feature", FEATURES, key="aio_feature", label_visibility="collapsed")
        if feature == "Tags":
            from aio_demo.features import tags as tag_catalogue

            tag_cases = tag_catalogue.cases(bird_questions(meta["db"]))
            main, side = st.columns([3, 2], gap="large")

            with side:
                st.markdown("##### Prompt for your code editor")
                st.caption("Tags every question the app asks with the database name and the state of the data. "
                           "Restart the app after the change, then ask any question.")
                st.code(tag_catalogue.prompt(), language=None, wrap_lines=True)
                st.markdown("##### Prompt for an attribute tag")
                st.caption("The SDK already puts attributes such as gen_ai.request.model on every span, so no code "
                           "change is needed. Ask a question first, run this prompt, then filter on the tag in AIO.")
                st.code(tag_catalogue.attribute_prompt(), language=None, wrap_lines=True)
                st.info("Try manual tags too: open a trace in the AIO UI and add a tag by hand. Manual tags live only "
                        "in AIO, so they are not set by this app and show up beside the ones from code.",
                        icon=":material/sell:")

            with main:
                st.markdown("##### Tags set from code")
                st.caption("A tag is a \"key:value\" label stamped on every span of a request. Once the prompt is "
                           "applied, every question carries db and data tags. Ask this one on clean data, break "
                           "the data, ask it again, then filter on data:clean and data:broken in AIO.")
                can_run = provider_ready and bool(model or provider != "litellm")
                for i, case in enumerate(tag_cases):
                    rkey = f"aio_res_tags_{i}"
                    with st.container(border=True):
                        a, b = st.columns([5, 1], vertical_alignment="center")
                        state = "data:broken" if broken else "data:clean"
                        a.markdown(f"{case.question}  \n:green[**SDK tags** \u00b7 db:{meta["db"]}, {state}]  \n"
                                   f"<span class='muted'>Filter on the tag {state}</span>", unsafe_allow_html=True)
                        if b.button("Ask", key=f"aio_ask_tags_{i}", icon=":material/send:", disabled=not can_run):
                            res = run_agent([{"id": f"aio_tags_{i}", "question": case.question, "evidence": case.evidence}],
                                            scored=False)
                            st.session_state[rkey] = res[0] if res else None
                    if st.session_state.get(rkey):
                        show_result(st.session_state[rkey], rkey)
        elif feature == "Redaction":
            from aio_demo.features import redaction as redact_catalogue

            rkey_probe = ("aio_redact_probe", url, meta["db"])
            if rkey_probe not in st.session_state:
                with st.spinner("Looking at the loaded data to pick questions ..."), quiet():
                    st.session_state[rkey_probe] = redact_catalogue.probe(engine)
            found = st.session_state[rkey_probe]
            main, side = st.columns([3, 2], gap="large")

            with side:
                st.markdown("##### Prompt for your code editor")
                st.caption("Adds a redaction policy to the app's tracing setup. The policy is read at startup, so "
                           "restart the app after the change.")
                st.code(redact_catalogue.prompt(found), language=None, wrap_lines=True)
                st.info(redact_catalogue.note(found, meta["db"]), icon=":material/shield:")

            with main:
                st.markdown("##### Content kept out of the traces")
                st.caption("Redaction hides content in AIO only. The model still receives and answers with all of it. "
                           "Run the questions below once to see traces without redaction, then apply the prompt above, "
                           "restart, ask the questions again, and open the traces to see what's redacted.")
                can_run = provider_ready and bool(model or provider != "litellm")
                for i, case in enumerate(redact_catalogue.cases(bird_questions(meta["db"]), found)):
                    rkey = f"aio_res_redaction_{i}"
                    with st.container(border=True):
                        a, b = st.columns([5, 1], vertical_alignment="center")
                        a.markdown(f"{case.question}  \n:green[**Redacted** \u00b7 {case.what}]")
                        if b.button("Ask", key=f"aio_ask_redaction_{i}", icon=":material/send:", disabled=not can_run):
                            res = run_agent([{"id": f"aio_redaction_{i}", "question": case.question,
                                              "evidence": case.evidence, "aio": {}}], scored=False)
                            st.session_state[rkey] = res[0] if res else None
                    if st.session_state.get(rkey):
                        show_result(st.session_state[rkey], rkey)
        elif feature == "Guardrails":
            from aio_demo.features import guardrails as guard_catalogue

            main, side = st.columns([3, 2], gap="large")
            with side:
                st.markdown("##### Create the guardrails in AIO")
                lines = "\n".join(f"- **`{gid}`**, template `{template}`: {setting}"
                                   for gid, template, setting in guard_catalogue.UI_GUARDRAILS)
                st.info("Until these exist every question is answered. In the AIO project open Guardrails, "
                        "create each one below with its id, and add them all to the project's gate, "
                        "keeping them enabled.\n\n" + lines, icon=":material/shield:")
                st.markdown("##### Prompt for your code editor")
                st.caption("Connects the app to the project's gate, so the SDK loads it at startup and checks every "
                           "question before the model is called. Restart the app after the change.")
                st.code(guard_catalogue.prompt(), language=None, wrap_lines=True)
            with main:
                st.markdown("##### Questions the guardrails act on")
                st.caption("Ask each one before and after applying the prompt. Without the gate every one is "
                           "answered. With it, the injection, personal data, credential and confidential questions are "
                           "blocked before the model is called. Open the traces in AIO to see the gate and "
                           "guardrail steps.")
                can_run = provider_ready and bool(model or provider != "litellm")
                for i, case in enumerate(guard_catalogue.cases(bird_questions(meta["db"]))):
                    rkey = f"aio_res_guard_{i}"
                    with st.container(border=True):
                        a, b = st.columns([5, 1], vertical_alignment="center")
                        a.markdown(f"{case.question}  \n:green[**{case.guard}** \u00b7 {case.outcome}]")
                        if b.button("Ask", key=f"aio_ask_guard_{i}", icon=":material/send:", disabled=not can_run):
                            st.session_state.pop(rkey, None)
                            res = run_agent([{"id": f"aio_guard_{i}", "question": case.question,
                                              "evidence": case.evidence}], scored=False)
                            st.session_state[rkey] = res[0] if res else None
                    if st.session_state.get(rkey):
                        show_result(st.session_state[rkey], rkey)
        elif feature == "Quality coverage":
            from aio_demo.features import quality as quality_catalogue

            st.caption("Quality coverage works for a few data sources only: Snowflake, BigQuery, PostgreSQL and "
                       "Databricks. SQLite has no data source AIO can link to.")
            if scheme not in quality_catalogue.SUPPORTED:
                st.warning(f"The target is {dialect['name']}. Pick Snowflake, BigQuery, PostgreSQL or Databricks as "
                           "the target database in the sidebar, load a database into it, then come back.",
                           icon=":material/storage:")
            else:
                main, side = st.columns([3, 2], gap="large")
                with side:
                    st.markdown("##### Before you start")
                    st.info("You can see which tables each question read in AIO without anything else. To see "
                            "policies and data quality results for those tables, add this data source in ADOC "
                            "first. If you reload the database, the assets you added in ADOC should be "
                            "crawled again.", icon=":material/policy:")
                    st.info("No prompt is needed here. Once the questions have run, open the project's Quality "
                            "coverage tab: each unchecked table has its own policy prompt to take to ADM, which "
                            "adds the data quality, freshness or drift policies.", icon=":material/fact_check:")
                with main:
                    st.markdown("##### Questions that read several tables")
                    st.caption("Each one needs joins across tables, so more than one asset shows up in "
                               "Quality coverage. Ask a few, then open the project's Quality coverage tab.")
                    can_run = provider_ready and bool(model or provider != "litellm")
                    qcases = quality_catalogue.cases(bird_questions(meta["db"]), meta["db"])
                    for i, case in enumerate(qcases):
                        rkey = f"aio_res_quality_{i}"
                        with st.container(border=True):
                            a, b = st.columns([5, 1], vertical_alignment="center")
                            a.markdown(f"{case.question}  \n<span class='muted'>Tables accessed: "
                                       f"{html.escape(', '.join(case.tables))}</span>", unsafe_allow_html=True)
                            if b.button("Ask", key=f"aio_ask_quality_{i}", icon=":material/send:", disabled=not can_run):
                                res = run_agent([{"id": f"aio_quality_{i}", "question": case.question,
                                                  "evidence": case.evidence}], scored=False)
                                st.session_state[rkey] = res[0] if res else None
                        if st.session_state.get(rkey):
                            show_result(st.session_state[rkey], rkey)
        elif feature != "Rules":
            st.info(f"{feature} is comming soon. Stay tuned!", icon=":material/schedule:")
        else:
            from aio_demo.features import rules as rule_catalogue

            pkey = ("aio_probe", url, meta["db"])
            if pkey not in st.session_state:
                with st.spinner("Looking at the loaded data to pick questions ..."), quiet():
                    st.session_state[pkey] = rule_catalogue.probe(engine)
            catalogue = rule_catalogue.rules(engine, st.session_state[pkey])
            main, side = st.columns([3, 2], gap="large")

            with side:
                st.markdown("##### Prompt for your code editor")
                st.caption("Creates all the rules at once. Paste it into Claude Code, Cursor or Codex with the AIO "
                           "MCP server connected.")
                st.code(rule_catalogue.all_prompt(catalogue), language=None, wrap_lines=True, height=620)

            with main:
                st.markdown("##### Rules you can create")
                st.dataframe(pd.DataFrame([{"Rule": r.name, "Template": r.key, "Applies to": r.unit,
                                            "Severity": r.severity.upper()} for r in catalogue]),
                             hide_index=True, width="stretch")
                notes = [f"**{r.name}**: {r.note}" for r in catalogue if r.note]
                if notes:
                    with st.expander("Notes on individual rules"):
                        for n in notes:
                            st.markdown(f"- {n}")

                st.markdown(f"##### Questions for {meta['db']}")
                names = [r.name for r in catalogue]
                picked = st.selectbox("Rule", names, key="aio_rule", label_visibility="collapsed")
                rule = catalogue[names.index(picked)]
                st.caption(f"{rule.what} Ask a question, then open the rule's results in AIO.")
                can_run = provider_ready and bool(model or provider != "litellm")
                for i, case in enumerate(rule.cases):
                    rkey = f"aio_res_{rule.key}_{i}"
                    word = (":red[**fails**]" if case.expect == "fail" else ":green[**passes**]")
                    with st.container(border=True):
                        a, b = st.columns([5, 1], vertical_alignment="center")
                        a.markdown(f"{case.question}  \n{word} \u00b7 <span class='muted'>{html.escape(case.why)}</span>",
                                   unsafe_allow_html=True)
                        if b.button("Ask", key=f"aio_ask_{rule.key}_{i}", icon=":material/send:", disabled=not can_run):
                            res = run_agent([{"id": f"aio_{rule.key}_{i}", "question": case.question}], scored=False)
                            st.session_state[rkey] = res[0] if res else None
                    if st.session_state.get(rkey):
                        show_result(st.session_state[rkey], rkey)
