"""Copy every table of one SQLAlchemy database into another.

Types are reduced to SQLAlchemy's generic types so the target dialect picks its
own spelling. Keys and constraints are not copied: BIRD's real-world data does
not always honour its own keys.
"""

from __future__ import annotations

import base64
import math
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import Column, Engine, MetaData, String, Table, delete, inspect, select

META_TABLE = "aio_demo_meta"
BATCH = 10_000
BIGQUERY_BATCH = 100_000  # rows per load job


def _generic(type_):
    try:
        return type_.as_generic()
    except NotImplementedError:
        return String()


def copy_tables(source: Engine, target: Engine) -> None:
    src_md = MetaData()
    src_md.reflect(source)
    dst_md = MetaData()
    pairs = [
        (t, Table(t.name, dst_md, *[Column(c.name, _generic(c.type)) for c in t.columns]))
        for t in src_md.sorted_tables
    ]
    dst_md.drop_all(target)
    dst_md.create_all(target)
    if target.dialect.name == "bigquery":
        _fill_bigquery(source, target, pairs)
        return
    with source.connect() as s, target.begin() as d:
        for src, dst in pairs:
            rows = s.execution_options(stream_results=True).execute(select(src))
            for batch in rows.partitions(BATCH):
                d.execute(dst.insert(), [dict(r._mapping) for r in batch])
            print(f"  {dst.name}")


def drop_tables(source: Engine, target: Engine) -> None:
    """Drop from `target` the tables that `source` has (only those that exist there)."""
    md = MetaData()
    md.reflect(source)
    md.drop_all(target)


def _json_value(v):
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (bytes, bytearray)):
        return base64.b64encode(v).decode()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def _fill_bigquery(source: Engine, target: Engine, pairs) -> None:
    """One load job per batch of rows. The driver's own executemany runs one query job per
    row (hours for a few thousand rows, and BigQuery caps table-changing statements per day)."""
    from google.cloud import bigquery

    raw = target.raw_connection()
    try:
        client = raw.dbapi_connection._client
        project, dataset = target.url.host or client.project, target.url.database
        if not dataset:
            raise SystemExit("Add the dataset to the BigQuery URL: bigquery://PROJECT/DATASET")
        config = bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
                                        write_disposition=bigquery.WriteDisposition.WRITE_APPEND)
        with source.connect() as s:
            for src, dst in pairs:
                rows = s.execution_options(stream_results=True).execute(select(src))
                total = 0
                for batch in rows.partitions(BIGQUERY_BATCH):
                    records = [{k: _json_value(v) for k, v in r._mapping.items()} for r in batch]
                    client.load_table_from_json(records, f"{project}.{dataset}.{dst.name}",
                                                job_config=config).result()
                    total += len(records)
                print(f"  {dst.name} ({total} rows)")
    finally:
        raw.close()


def _meta_table(md: MetaData) -> Table:
    return Table(META_TABLE, md, Column("name", String(64)), Column("value", String(512)))


def write_meta(target: Engine, **values) -> None:
    """Start the record afresh: the data is clean."""
    values = {"state": "clean", "breaks": "", **values}
    md = MetaData()
    meta = _meta_table(md)
    md.drop_all(target)
    md.create_all(target)
    with target.begin() as c:
        c.execute(meta.insert(), [{"name": k, "value": str(v)} for k, v in values.items()])


def has_meta(target: Engine) -> bool:
    return inspect(target).has_table(META_TABLE)


def read_meta(target: Engine) -> dict[str, str]:
    """What `load` recorded: `db` (the BIRD database), `state` ("clean" or "broken")
    and `breaks` (what was done to it, one entry per line)."""
    if not has_meta(target):
        raise SystemExit("This database was not loaded by `demo load`; run that first.")
    meta = _meta_table(MetaData())
    with target.connect() as c:
        return dict(c.execute(select(meta.c.name, meta.c.value)).all())


def record_break(target: Engine, description: str) -> None:
    """Mark the data broken and add `description` to the list of breaks.
    Does nothing for a database `demo load` did not create."""
    if not has_meta(target):
        return
    meta = _meta_table(MetaData())
    breaks = [b for b in read_meta(target).get("breaks", "").split("\n") if b] + [description]
    with target.begin() as c:
        c.execute(delete(meta).where(meta.c.name.in_(["state", "breaks"])))
        c.execute(meta.insert(), [{"name": "state", "value": "broken"},
                                  {"name": "breaks", "value": "\n".join(breaks)[:512]}])
