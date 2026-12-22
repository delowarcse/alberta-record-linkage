"""Reading source tables with checks that produce actionable messages."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import duckdb
import pandas as pd

from linkage.config import ConfigError, SourceConfig

DATABASE_SUFFIXES = (".duckdb", ".db", ".sqlite", ".sqlite3")


def _read_table(source: SourceConfig, suffix: str) -> pd.DataFrame:
    """Read one table from a DuckDB or SQLite file, opened read-only.

    The table name is validated by the config (letters, digits, underscores and
    one optional schema dot), so it is safe to place in the query text.
    """
    if not source.table:
        raise ConfigError(
            f"Source '{source.name}': {source.path.name} is a database file; add "
            "'table: <table or view name>' to say which table to read."
        )
    query = f"SELECT * FROM {source.table}"
    try:
        if suffix == ".duckdb":
            with duckdb.connect(str(source.path), read_only=True) as con:
                df = con.sql(query).df()
        else:
            uri = f"file:{source.path.as_posix()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as con:
                df = pd.read_sql_query(query, con)
    except (duckdb.Error, sqlite3.Error, pd.errors.DatabaseError) as exc:
        raise ConfigError(
            f"Source '{source.name}': could not read table '{source.table}': {exc}"
        ) from exc
    # Match the CSV reader: everything as text, so ids and dates keep their form.
    return df.astype("string").astype(object)


def read_source(source: SourceConfig) -> pd.DataFrame:
    """Read a source file as text and check the mapped columns exist.

    Everything is read as strings: identifiers such as postal codes and dates
    must not be reinterpreted as numbers (a leading zero in a record id or a
    date like 19800305 would otherwise be mangled).
    """
    suffix = source.path.suffix.lower()
    if suffix in DATABASE_SUFFIXES:
        df = _read_table(source, suffix)
    elif suffix == ".parquet":
        df = pd.read_parquet(source.path).astype("string").astype(object)
    elif suffix in (".csv", ".txt", ".tsv"):
        df = pd.read_csv(
            source.path,
            dtype=str,
            keep_default_na=False,
            na_values=[""],
            sep=source.delimiter,
            encoding=source.encoding,
        )
    else:
        raise ConfigError(
            f"Source '{source.name}': unsupported file type '{suffix}'. Use .csv, .parquet, "
            f"or a database file ({', '.join(DATABASE_SUFFIXES)}) with a 'table' key."
        )
    df = df.astype(object).where(df.notna(), None)
    needed = [source.id_column, *source.columns.values()]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise ConfigError(
            f"Source '{source.name}' ({source.path.name}) has no column(s) {missing}. "
            f"Available columns: {list(df.columns)}. Fix the 'columns' or 'id_column' "
            "mapping in the config."
        )
    if df[source.id_column].isna().any():
        raise ConfigError(f"Source '{source.name}': id column '{source.id_column}' has blanks.")
    if df[source.id_column].duplicated().any():
        dupes = df.loc[df[source.id_column].duplicated(), source.id_column].head(3).tolist()
        raise ConfigError(
            f"Source '{source.name}': id column '{source.id_column}' is not unique "
            f"(for example {dupes})."
        )
    return df
