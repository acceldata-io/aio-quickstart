"""demo load | questions | ask | break | reset | status — see README.md."""

from __future__ import annotations

import argparse
import os

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.exc import NoSuchModuleError

from . import agents
from .datasets import bird
from .db import dialects, faults
from .db.loader import copy_tables, drop_tables, has_meta, read_meta, record_break, write_meta


def _connect_args(url: str) -> dict:
    """Snowflake key-pair sign-in: the driver will not take a key file from the URL."""
    key = os.environ.get("SNOWFLAKE_PRIVATE_KEY_FILE")
    if not key or not url.startswith("snowflake"):
        return {}
    key = os.path.expanduser(key)
    args = {"authenticator": "SNOWFLAKE_JWT", "private_key_file": key}
    with open(key) as f:
        encrypted = "ENCRYPTED" in f.readline()
    if encrypted:  # an empty passphrase is a valid one; the driver needs it passed explicitly
        args["private_key_file_pwd"] = os.environ.get("SNOWFLAKE_PRIVATE_KEY_PASSWORD", "")
    return args


def _engine(args):
    try:
        return create_engine(args.url, connect_args=_connect_args(args.url))
    except (NoSuchModuleError, ModuleNotFoundError) as e:
        raise SystemExit(f"{e}\n{dialects.missing_driver_hint(args.url)}")


def _questions(engine):
    return bird.questions(read_meta(engine)["db"])


def _load(target, db):
    """Put a clean copy of database `db` into `target`, replacing what is there:
    the same database's tables, and the tables of a different database loaded before."""
    source = bird.source(db)
    print(f"Loading into {target.url.render_as_string(hide_password=True)} ...")
    if has_meta(target):
        previous = read_meta(target).get("db")
        if previous in bird.DATABASES and previous != db:
            print(f"  removing the tables of {previous}")
            drop_tables(bird.clean(previous), target)
    copy_tables(source, target)
    write_meta(target, db=db)
    print("Done.")


def cmd_load(args):
    _load(_engine(args), args.db)


def cmd_reset(args):
    target = _engine(args)
    _load(target, read_meta(target)["db"])  # raises a clear message if nothing was loaded


def cmd_status(args):
    target = _engine(args)
    print(f"Target:        {target.url.render_as_string(hide_password=True)}")
    if not has_meta(target):
        print("Nothing loaded by `demo load` yet.")
        return
    meta = read_meta(target)
    db = meta["db"]
    print(f"database: {db} ({bird.DATABASES[db][1]} part)")
    breaks = [b for b in meta.get("breaks", "").split("\n") if b]
    print("Data:          " + ("broken" if meta.get("state") == "broken" else "clean"))
    for b in breaks:
        print(f"  - {b}")


def cmd_databases(args):
    counts = bird.question_counts()
    print(f"{'database':<26}{'MB':>7}  {'part':<6}{'questions':>9}")
    for db, (mb, part) in bird.DATABASES.items():
        print(f"{db:<26}{mb:>7}  {part:<6}{counts.get(db, 0):>9}")


def cmd_providers(args):
    for name, a in agents.AGENTS.items():
        state = f"key set ({a['key']})" if agents.key_set(name) else f"set {a['key']}"
        model = (f"default model {a['model']}" if a["model"]
                 else f"no default model: give --model or {agents.model_var(name)}")
        print(f"{name:<12}{state:<34}{model}")
        if args.models and agents.key_set(name):
            try:
                ids = agents.list_models(name)
            except Exception as e:  # a bad key or no network should not stop the other providers
                print(f"            could not list models: {e}")
                continue
            print("\n".join(f"              {m}" for m in ids) or "            (typed, not listed)")
    print("\nlitellm reads each provider's own key (GEMINI_API_KEY for gemini/<model>).")


def cmd_dialects(args):
    for scheme, d in dialects.DIALECTS.items():
        status = [
            "driver installed" if dialects.installed(d) else f"pip install {d['package']}",
            "tested" if d["tested"] else "not tested yet",
            "break works" if scheme in faults.SAMPLE else "no break yet",
        ]
        print(f"{d['name']:<12}{' | '.join(status)}\n            {d['url']}")
    print(f"\nOther databases may work with their SQLAlchemy driver: {dialects.DOCS}")


def cmd_questions(args):
    for q in _questions(_engine(args)):
        print(f"{q['id']}: {q['question']}")


def cmd_ask(args):
    import anthropic
    import openai

    from .agents.common import ask_and_score

    engine = _engine(args)
    if args.question:
        qs = [{"id": "adhoc", "question": args.question}]
    else:
        qs = _questions(engine)
        if args.id:
            qs = [q for q in qs if q["id"] in args.id]
        qs = qs[: args.limit]
    agent = agents.load(args.agent, engine, args.model)  # also checks a bad AIO_DEMO_AGENT
    # expected answers come from BIRD's untouched copy, so a break shows as a wrong answer
    truth = None if args.question else bird.clean(read_meta(engine)["db"])
    try:
        scores = [ask_and_score(agent, q, truth) for q in qs]
    except (anthropic.AuthenticationError, openai.AuthenticationError) as e:
        raise SystemExit(f"{e.message}\nCheck {agents.AGENTS[args.agent]['key']}.")
    except (anthropic.NotFoundError, openai.NotFoundError) as e:
        raise SystemExit(f"{e.message}\nPick another model with --model or {agents.model_var(args.agent)}.")
    except (anthropic.APIConnectionError, openai.APIConnectionError) as e:
        raise SystemExit(f"Cannot reach {agent.client.base_url}: {e.__cause__ or e}\nCheck DNS and VPN/proxy.")
    scored = [s for s in scores if s is not None]
    if scored:
        print(f"\n{sum(scored)}/{len(scored)} answers match the reference.")


def cmd_break(args):
    engine = _engine(args)
    n, what = faults.apply(engine, args.kind, args.table, args.percent, args.column)
    if n:
        record_break(engine, what)
    print(f"{args.kind}: {n} rows changed in {args.table}"
          + ("" if n else " (nothing changed, so the data is still clean: use a bigger --percent or a bigger table)"))


def cmd_ui(args):
    import subprocess
    import sys

    ui = os.path.join(os.path.dirname(__file__), "ui.py")
    raise SystemExit(subprocess.call([
        sys.executable, "-m", "streamlit", "run", ui, "--server.port", str(args.port),
        "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal",
        "--theme.primaryColor", "#4f46e5",
    ]))


def main(argv=None):
    load_dotenv(find_dotenv(usecwd=True))  # .env in or above the current folder; real env vars win
    default_url = os.environ.get("AIO_DEMO_URL", "sqlite:///demo.db")
    p = argparse.ArgumentParser(prog="demo")
    sub = p.add_subparsers(required=True)

    def command(name, fn, help, example):
        s = sub.add_parser(name, help=help, epilog=f"example: {example}")
        s.add_argument("--url", default=default_url,
                       help="SQLAlchemy URL (default: AIO_DEMO_URL, else sqlite:///demo.db); `demo dialects` shows examples")
        s.set_defaults(fn=fn)
        return s

    sub.add_parser("dialects", help="databases you can load into: example URLs and drivers",
                   epilog="example: demo dialects").set_defaults(fn=cmd_dialects)
    sub.add_parser("databases", help="list the databases you can load",
                   epilog="example: demo databases").set_defaults(fn=cmd_databases)
    s = sub.add_parser("providers", help="the agents (model providers): is the key set, which model",
                       epilog="example: demo providers --models")
    s.add_argument("--models", action="store_true", help="also list the models each key can use")
    s.set_defaults(fn=cmd_providers)

    s = command("load", cmd_load, "download a database and load it", "demo load --db synthea")
    s.add_argument("--db", choices=bird.DATABASES, default="student_club")

    command("questions", cmd_questions, "list the loaded database's questions", "demo questions")
    command("status", cmd_status, "what is loaded, and whether the data is clean or broken", "demo status")
    command("reset", cmd_reset, "put the clean data back (reloads the database that was loaded)", "demo reset")

    s = command("ask", cmd_ask, "ask the agent questions and score the answers",
                "demo ask --agent litellm --model gemini/<model> --id synthea_3")
    s.add_argument("--question", help="ask this instead of the database's questions")
    s.add_argument("--id", nargs="*", help="only these question ids")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--agent", choices=agents.AGENTS, default=os.environ.get("AIO_DEMO_AGENT", "anthropic"),
                   help="which agent to run (default: AIO_DEMO_AGENT, else anthropic)")
    s.add_argument("--model", help="model id; overrides AIO_DEMO_<AGENT>_MODEL (defaults: "
                   + ", ".join(f"{n} {a['model']}" for n, a in agents.AGENTS.items() if a["model"])
                   + "; litellm has none, give it, for example gemini/<model>)")

    s = command("break", cmd_break, "make the data bad on purpose",
                "demo break nulls --table claims --column total --percent 20")
    s.add_argument("kind", choices=["nulls", "duplicates"])
    s.add_argument("--table", required=True)
    s.add_argument("--column", help="for nulls")
    s.add_argument("--percent", type=int, default=20)

    s = sub.add_parser("ui", help="open the web UI (everything above, in a browser)",
                       epilog="example: demo ui --port 8501")
    s.add_argument("--port", type=int, default=8501)
    s.set_defaults(fn=cmd_ui)

    args = p.parse_args(argv)
    args.fn(args)
