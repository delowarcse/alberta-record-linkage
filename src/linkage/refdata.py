"""Loaders for the reference tables shipped with the package.

The tables are small CSV files under ``linkage/data`` so users can read and
extend them without touching code. Each loader is cached because the tables
are read on every standardization call.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources


def _rows(filename: str) -> list[dict[str, str]]:
    with resources.files("linkage.data").joinpath(filename).open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@dataclass(frozen=True)
class Place:
    community: str
    fsas: tuple[str, ...]
    weight: float
    aliases: tuple[str, ...]


@lru_cache(maxsize=1)
def places() -> tuple[Place, ...]:
    out = []
    for row in _rows("alberta_places.csv"):
        out.append(
            Place(
                community=row["community"],
                fsas=tuple(row["fsas"].split("|")),
                weight=float(row["weight"]),
                aliases=tuple(a for a in row["aliases"].split("|") if a),
            )
        )
    return tuple(out)


@lru_cache(maxsize=1)
def nickname_rows() -> tuple[tuple[str, str, str], ...]:
    return tuple((r["canonical"], r["nickname"], r["sex"]) for r in _rows("nicknames.csv"))


@lru_cache(maxsize=1)
def preferred_names() -> tuple[str, ...]:
    return tuple(r["name"] for r in _rows("preferred_names.csv"))
