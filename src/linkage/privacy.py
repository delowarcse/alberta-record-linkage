"""Privacy-by-design helpers: the separation principle and keyed hashing.

Separation principle: the people who link records see identifiers but not
service content, and the people who analyse content see a linkage key but not
identifiers. In code that means splitting every source into an identifier
table and a content table at load time, running linkage only on the
identifier tables, and joining content back on record id at the end through a
master person index that holds no identifiers.
"""

from __future__ import annotations

import hmac
import os

import pandas as pd

from linkage.config import ConfigError, PrivacyConfig, SourceConfig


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


# --------------------------------------------------------------------------
# Keyed hashing (HMAC-SHA256)
# --------------------------------------------------------------------------

# Fields that share a domain are hashed so they can be compared with each
# other: first and last name share "name" so a swapped-name check still works
# on hashes, and month and day share "md" so a day/month swap can be detected.
HASH_DOMAINS = {
    "first_name": "name",
    "last_name": "name",
    "first_name_canon": "name",
    "first_name_alias": "name",
    "last_name_alias": "name",
    "first_initial": "initial",
    "soundex_first": "soundex",
    "soundex_last": "soundex",
    "nysiis_first": "nysiis",
    "nysiis_last": "nysiis",
    "dmeta_first": "dmeta",
    "dmeta_last": "dmeta",
    "dob": "dob",
    "birth_year": "year",
    "dob_year": "year",
    "dob_month": "md",
    "dob_day": "md",
    "sex": "sex",
    "postal_code": "postal",
    "fsa": "fsa",
    "community": "community",
    "prev_community": "community",
}

DEMO_KEY = b"synthetic-demo-key-do-not-use-on-real-data"


def get_hmac_key(cfg: PrivacyConfig) -> tuple[bytes, bool]:
    """Return (key, is_demo_key). The key comes from an environment variable.

    The key must be shared only between the custodians that hash their data,
    never with whoever receives the hashed records: anyone with the key can
    hash a list of common names and reverse the hashes.
    """
    value = os.environ.get(cfg.hmac_key_env)
    if value:
        return value.encode("utf-8"), False
    if cfg.allow_demo_key:
        return DEMO_KEY, True
    raise ConfigError(
        f"Method 'probabilistic_hmac' needs a secret key in the environment variable "
        f"{cfg.hmac_key_env}. Generate one with: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )


def hmac_hash(value: str | None, key: bytes, domain: str) -> str | None:
    if value is None:
        return None
    msg = f"{domain}:{value}".encode()
    # 128 bits of the digest are plenty to make accidental collisions negligible.
    # hmac.digest is the one-shot C implementation: same output as hmac.new,
    # several times faster.
    return hmac.digest(key, msg, "sha256").hex()[:32]


def hash_records(records: pd.DataFrame, key: bytes) -> pd.DataFrame:
    """Replace every identifier with its keyed hash.

    Date of birth is split into year, month and day before hashing so the
    model can still give partial credit when one part is wrong. Fuzzy
    comparisons (Jaro-Winkler, edit distance) are impossible on hashes, which
    is the quality cost the run log measures.
    """
    out = records[["unique_id", "source_dataset", "record_id"]].copy()
    src = records.copy()
    dob = src["dob"]
    src["dob_year"] = dob.map(lambda d: d[:4] if isinstance(d, str) else None)
    src["dob_month"] = dob.map(lambda d: d[5:7] if isinstance(d, str) else None)
    src["dob_day"] = dob.map(lambda d: d[8:10] if isinstance(d, str) else None)
    for col, domain in HASH_DOMAINS.items():
        if col in src.columns:
            # Names, years and communities repeat, so hash each distinct value once.
            seen: dict[str, str | None] = {}
            hashed = []
            for v in src[col]:
                if not isinstance(v, str):
                    hashed.append(None)
                    continue
                if v not in seen:
                    seen[v] = hmac_hash(v, key, domain)
                hashed.append(seen[v])
            out[col] = pd.Series(hashed, index=src.index, dtype=object)
    return out
