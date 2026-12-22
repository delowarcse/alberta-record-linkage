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
