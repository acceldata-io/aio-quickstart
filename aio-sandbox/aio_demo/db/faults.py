"""Make the data bad on purpose, so answers go wrong and DQ has something to find."""

from __future__ import annotations

from sqlalchemy import Engine, MetaData, Table, select, text

# A random `percent`% of rows, per dialect.
SAMPLE = {
    "sqlite": "abs(random()) % 100 < :percent",
    "postgresql": "random() * 100 < :percent",
    "mysql": "rand() * 100 < :percent",
    "snowflake": "abs(random()) % 100 < :percent",
    "bigquery": "rand() * 100 < :percent",
}


def _sample(engine: Engine) -> str:
    try:
        return SAMPLE[engine.dialect.name]
    except KeyError:
        raise SystemExit(f"break is not supported on {engine.dialect.name} yet")


def _table(engine: Engine, name: str) -> Table:
    return Table(name, MetaData(), autoload_with=engine)


def nulls(engine: Engine, table: str, column: str, percent: int) -> int:
    t = _table(engine, table)
    stmt = t.update().where(text(_sample(engine))).values({column: None})
    with engine.begin() as c:
        return c.execute(stmt, {"percent": percent}).rowcount


def duplicates(engine: Engine, table: str, percent: int) -> int:
    t = _table(engine, table)
    stmt = t.insert().from_select(t.columns, select(t).where(text(_sample(engine))))
    with engine.begin() as c:
        return c.execute(stmt, {"percent": percent}).rowcount


# def drop_column(engine: Engine, table: str, column: str) -> None:
#     """Drop one column. Its queries fail, and so do joins that used it. Key columns are dropped too:
#     the loader copies no primary or foreign keys, so nothing stops them."""
#     _sample(engine)  # same supported-dialect check
#     q = engine.dialect.identifier_preparer.quote
#     with engine.begin() as c:
#         c.execute(text(f"ALTER TABLE {q(table)} DROP COLUMN {q(column)}"))


def apply(engine: Engine, kind: str, table: str, percent: int, column: str | None = None) -> tuple[int, str]:
    """Break `table` on purpose; returns (rows changed, description for the meta record)."""
    # if kind == "drop":
    #     if not column:
    #         raise SystemExit("drop needs a column")
    #     drop_column(engine, table, column)
    #     return 1, f"dropped column {table}.{column}"
    if kind == "nulls":
        if not column:
            raise SystemExit("nulls needs a column")
        n = nulls(engine, table, column, percent)
        return n, f"nulls in {table}.{column} ({percent}%, {n} rows)"
    n = duplicates(engine, table, percent)
    return n, f"duplicates in {table} ({percent}%, {n} rows)"
