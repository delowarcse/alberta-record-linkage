"""Reading source tables with checks that produce actionable messages."""

from __future__ import annotations

import pandas as pd

from linkage.config import ConfigError, SourceConfig


def read_source(source: SourceConfig) -> pd.DataFrame:
    """Read a source file as text and check the mapped columns exist.

    Everything is read as strings: identifiers such as postal codes and dates
    must not be reinterpreted as numbers (a leading zero in a record id or a
    date like 19800305 would otherwise be mangled).
    """
    suffix = source.path.suffix.lower()
    if suffix == ".parquet":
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
            f"Source '{source.name}': unsupported file type '{suffix}'. Use .csv or .parquet."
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
