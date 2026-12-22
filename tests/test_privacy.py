import hashlib
import hmac

import pandas as pd
import pytest

from linkage import privacy
from linkage.config import ConfigError, PrivacyConfig

KEY = b"test-key"


def test_hmac_is_keyed_and_domain_separated():
    a = privacy.hmac_hash("smith", KEY, "name")
    assert a == privacy.hmac_hash("smith", KEY, "name")
    assert a != privacy.hmac_hash("smith", b"other-key", "name")
    assert a != privacy.hmac_hash("smith", KEY, "community")
    assert len(a) == 32 and privacy.hmac_hash(None, KEY, "name") is None


def test_hmac_format_is_stable():
    # The format is part of the contract: two custodians hashing separately
    # must produce the same value, so it may never change between versions.
    expected = hmac.new(KEY, b"name:smith", hashlib.sha256).hexdigest()[:32]
    assert privacy.hmac_hash("smith", KEY, "name") == expected


def test_hash_records_hashes_repeated_values_consistently():
    recs = pd.DataFrame(
        {
            "unique_id": ["a|1", "a|2", "b|1"],
            "source_dataset": ["a", "a", "b"],
            "record_id": ["1", "2", "1"],
            "last_name": ["smith", "smith", None],
            "dob": ["1980-03-05", None, "1980-03-05"],
        }
    )
    out = privacy.hash_records(recs, KEY)
    assert (
        out.loc[0, "last_name"]
        == out.loc[1, "last_name"]
        == privacy.hmac_hash("smith", KEY, "name")
    )
    assert out.loc[2, "last_name"] is None and out.loc[1, "dob"] is None
    assert out.loc[0, "dob"] == out.loc[2, "dob"]


def test_hash_records_removes_plaintext_and_keeps_comparability():
    recs = pd.DataFrame(
        {
            "unique_id": ["a|1", "b|1"],
            "source_dataset": ["a", "b"],
            "record_id": ["1", "1"],
            "first_name": ["omar", "haddad"],
            "last_name": ["haddad", "omar"],
            "dob": ["1990-07-03", "1990-03-07"],
            "sex": ["M", None],
        }
    )
    h = privacy.hash_records(recs, KEY)
    flat = " ".join(
        str(v) for v in h.drop(columns=["unique_id", "source_dataset", "record_id"]).values.ravel()
    )
    for plain in ("omar", "haddad", "1990"):
        assert plain not in flat
    # Swapped names and swapped day/month remain detectable on hashes.
    assert h.loc[0, "first_name"] == h.loc[1, "last_name"]
    assert h.loc[0, "dob_month"] == h.loc[1, "dob_day"]
    assert h.loc[0, "dob_year"] == h.loc[1, "dob_year"]
    assert h.loc[1, "sex"] is None


def test_get_hmac_key(monkeypatch):
    monkeypatch.delenv("LINKAGE_HMAC_KEY", raising=False)
    with pytest.raises(ConfigError, match="secret key"):
        privacy.get_hmac_key(PrivacyConfig())
    assert privacy.get_hmac_key(PrivacyConfig(allow_demo_key=True)) == (privacy.DEMO_KEY, True)
    monkeypatch.setenv("LINKAGE_HMAC_KEY", "abc")
    assert privacy.get_hmac_key(PrivacyConfig()) == (b"abc", False)
