"""Standardization and linkage key creation.

Raw identifiers differ between custodians for reasons that have nothing to do
with who the person is: case, accents, punctuation, date formats, postal code
spacing, sex codes, nicknames. This module removes those differences so the
linkage methods compare like with like. Each function handles one field and is
small enough to test on its own.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import jellyfish
import pandas as pd
from metaphone import doublemetaphone

from linkage import refdata
from linkage.config import SourceConfig, StandardizeConfig

# Titles and suffixes that clerks sometimes type into name fields.
_NAME_NOISE = {"mr", "mrs", "ms", "miss", "dr", "jr", "sr", "ii", "iii", "iv"}
_CA_POSTAL = re.compile(r"^[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z]\d[ABCEGHJ-NPRSTV-Z]\d$")
_AUTO_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y%m%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d %b %Y",
    "%b %d %Y",
    "%d %B %Y",
    "%B %d %Y",
)
_DEFAULT_SEX = {
    "m": "M",
    "male": "M",
    "man": "M",
    "f": "F",
    "female": "F",
    "woman": "F",
    "x": "X",
    "other": "X",
    "non-binary": "X",
    "nonbinary": "X",
}


def _blank(value: object) -> bool:
    return (
        value is None or (isinstance(value, float) and value != value) or str(value).strip() == ""
    )


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------


def clean_name(value: object) -> str | None:
    """Lower case, strip accents and punctuation, drop titles, collapse spaces.

    Hyphens become spaces so "Smith-Jones" and "Smith Jones" compare equal and
    each part of a double-barrelled surname can be compared on its own.
    """
    if _blank(value):
        return None
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = text.replace("'", "").replace("\u2019", "")
    text = re.sub(r"[^a-z\s-]", " ", text).replace("-", " ")
    tokens = [t for t in text.split() if t not in _NAME_NOISE]
    return " ".join(tokens) or None


class NicknameMap:
    """Resolve nicknames to a canonical form, using sex where it disambiguates.

    Names are grouped by following nickname links within each sex, so Steven,
    Stephen and Steve share one key. A nickname that belongs to both a male and
    a female group (Chris, Alex, Sam, Pat) is only resolved when sex is known;
    otherwise it is left as is, because guessing would create false matches.
    """

    def __init__(self, rows: list[tuple[str, str, str]]):
        # Union-find over names, one structure per sex.
        parent: dict[tuple[str, str], tuple[str, str]] = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

        canonicals: set[tuple[str, str]] = set()
        for canonical, nickname, sex in rows:
            c, n, s = canonical.strip().lower(), nickname.strip().lower(), sex.strip().upper()
            canonicals.add((s, c))
            union((s, c), (s, n))

        # The representative of a group is its alphabetically first formal name.
        members: dict[tuple[str, str], list[str]] = defaultdict(list)
        for node in list(parent):
            members[find(node)].append(node[1])
        rep: dict[tuple[str, str], str] = {}
        for root, names in members.items():
            formal = sorted(n for n in names if (root[0], n) in canonicals) or sorted(names)
            rep[root] = formal[0]

        self._by_sex: dict[tuple[str, str], str] = {node: rep[find(node)] for node in parent}
        any_sex: dict[str, set[str]] = defaultdict(set)
        for (_, name), key in self._by_sex.items():
            any_sex[name].add(key)
        self._unambiguous = {n: next(iter(k)) for n, k in any_sex.items() if len(k) == 1}

    @classmethod
    def builtin(cls) -> NicknameMap:
        return cls(list(refdata.nickname_rows()))

    @classmethod
    def from_csv(cls, path: str | Path) -> NicknameMap:
        with open(path, encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            need = {"canonical", "nickname", "sex"}
            if not need <= set(reader.fieldnames or []):
                raise ValueError(f"{path} must have columns {sorted(need)}")
            return cls([(r["canonical"], r["nickname"], r["sex"]) for r in reader])

    def canonical(self, first_name: str | None, sex: str | None = None) -> str | None:
        """Canonical key for the first token of an already cleaned first name."""
        if not first_name:
            return None
        token = first_name.split()[0]
        if sex in ("M", "F") and (sex, token) in self._by_sex:
            return self._by_sex[(sex, token)]
        return self._unambiguous.get(token, token)


# --------------------------------------------------------------------------
# Other fields
# --------------------------------------------------------------------------


def parse_dob(value: object, fmt: str | None = None, min_year: int = 1900) -> str | None:
    """Parse a date of birth to ISO format, or None if missing or implausible.

    With no format given, a fixed list of formats is tried in order. Day-first
    formats come before month-first ones, which suits Canadian data; set
    ``dob_format`` in the config whenever the format is known.
    """
    if _blank(value):
        return None
    text = str(value).strip()
    formats = (fmt,) if fmt else _AUTO_DATE_FORMATS
    for f in formats:
        try:
            d = datetime.strptime(text, f).date()
        except ValueError:
            continue
        if min_year <= d.year <= date.today().year:
            return d.isoformat()
        return None
    return None


def clean_postal(value: object, postal_format: str = "canada") -> str | None:
    if _blank(value):
        return None
    code = re.sub(r"[^A-Za-z0-9]", "", str(value)).upper()
    if postal_format == "canada":
        return code if _CA_POSTAL.match(code) else None
    return code or None


def _community_aliases() -> dict[str, str]:
    out = {}
    for p in refdata.places():
        key = _clean_place(p.community)
        out[key] = key
        for alias in p.aliases:
            out[_clean_place(alias)] = key
    return out


def _clean_place(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", text).split())


_COMMUNITY_ALIASES = _community_aliases()


def clean_community(value: object) -> str | None:
    if _blank(value):
        return None
    key = _clean_place(str(value))
    return _COMMUNITY_ALIASES.get(key, key) or None


def clean_sex(value: object, mapping: dict[str, str] | None = None) -> str | None:
    if _blank(value):
        return None
    key = str(value).strip().lower()
    if mapping and key in mapping:
        return mapping[key]
    return _DEFAULT_SEX.get(key)


# --------------------------------------------------------------------------
# Phonetic keys
# --------------------------------------------------------------------------


def _squash(name: str | None) -> str | None:
    return name.replace(" ", "") if name else None


def soundex(name: str | None) -> str | None:
    s = _squash(name)
    return jellyfish.soundex(s) if s else None


def nysiis(name: str | None) -> str | None:
    s = _squash(name)
    return jellyfish.nysiis(s) if s else None


def double_metaphone(name: str | None) -> str | None:
    """Primary Double Metaphone code. Uses the first token of the name."""
    if not name:
        return None
    return doublemetaphone(name.split()[0])[0] or None


# --------------------------------------------------------------------------
# Whole table
# --------------------------------------------------------------------------


def _apply(series: pd.Series, fn) -> pd.Series:
    """Apply ``fn`` element-wise and keep the result as Python objects.

    Series.map would let pandas infer a string dtype and turn None into NaN,
    which then breaks the next function in the chain and DuckDB's null checks.
    """
    values = [None if _blank(v) else fn(v) for v in series]
    return pd.Series(values, index=series.index, dtype=object)


STANDARD_COLUMNS = [
    "unique_id",
    "source_dataset",
    "record_id",
    "first_name",
    "last_name",
    "first_name_canon",
    "first_initial",
    "dob",
    "birth_year",
    "sex",
    "postal_code",
    "fsa",
    "community",
    "soundex_first",
    "soundex_last",
    "nysiis_first",
    "nysiis_last",
    "dmeta_first",
    "dmeta_last",
]


def standardize(
    identifiers: pd.DataFrame,
    source: SourceConfig,
    settings: StandardizeConfig | None = None,
    nicknames: NicknameMap | None = None,
) -> pd.DataFrame:
    """Turn one source's identifier columns into the standard linkage table.

    ``identifiers`` holds the record id plus the mapped identifier columns, as
    produced by ``privacy.split_identifiers``. The output uses the same column
    names for every source, which is what Splink and the deterministic rules
    expect.
    """
    settings = settings or StandardizeConfig()
    nicknames = nicknames or NicknameMap.builtin()
    cols = source.columns

    def col(field: str) -> pd.Series:
        if field in cols:
            return identifiers[cols[field]]
        return pd.Series([None] * len(identifiers), index=identifiers.index, dtype=object)

    out = pd.DataFrame(index=identifiers.index)
    out["record_id"] = identifiers[source.id_column].astype(str)
    out["source_dataset"] = source.name
    out["unique_id"] = source.name + "|" + out["record_id"]
    out["first_name"] = _apply(col("first_name"), clean_name)
    out["last_name"] = _apply(col("last_name"), clean_name)
    out["sex"] = _apply(col("sex"), lambda v: clean_sex(v, source.sex_values))
    out["first_name_canon"] = pd.Series(
        [nicknames.canonical(f, s) for f, s in zip(out["first_name"], out["sex"], strict=True)],
        index=out.index,
        dtype=object,
    )
    out["first_initial"] = _apply(out["first_name"], lambda n: n[0] if n else None)
    out["dob"] = _apply(
        col("dob"), lambda v: parse_dob(v, source.dob_format, settings.min_birth_year)
    )
    out["birth_year"] = _apply(out["dob"], lambda d: d[:4] if d else None)
    out["postal_code"] = _apply(
        col("postal_code"), lambda v: clean_postal(v, settings.postal_format)
    )
    out["fsa"] = _apply(out["postal_code"], lambda p: p[:3] if p else None)
    out["community"] = _apply(col("community"), clean_community)
    for key, fn in (("soundex", soundex), ("nysiis", nysiis), ("dmeta", double_metaphone)):
        out[f"{key}_first"] = _apply(out["first_name"], fn)
        out[f"{key}_last"] = _apply(out["last_name"], fn)
    return out[STANDARD_COLUMNS].astype(object).reset_index(drop=True)


def quality_summary(df: pd.DataFrame) -> dict[str, float]:
    """Share of records with a usable value in each key field, after cleaning."""
    fields = ["first_name", "last_name", "dob", "sex", "postal_code", "community"]
    return {f: round(float(df[f].notna().mean()), 4) for f in fields}
