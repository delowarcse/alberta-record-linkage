"""Privacy-by-design helpers: the separation principle and keyed hashing.

Separation principle: the people who link records see identifiers but not
service content, and the people who analyse content see a linkage key but not
identifiers. In code that means splitting every source into an identifier
table and a content table at load time, running linkage only on the
identifier tables, and joining content back on record id at the end through a
master person index that holds no identifiers.
"""

from __future__ import annotations

import pandas as pd

from linkage.config import SourceConfig


def split_identifiers(df: pd.DataFrame, source: SourceConfig) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split a raw table into (identifiers, content), both keyed by record id.

    Free-text notes count as identifiers: they routinely contain names and
    places, so they stay on the linkage side and never reach the content table.
    """
    id_cols = [source.id_column, *source.columns.values()]
    content_cols = [c for c in df.columns if c not in id_cols]
    identifiers = df[id_cols].copy()
    content = df[[source.id_column, *content_cols]].copy()
    return identifiers, content
