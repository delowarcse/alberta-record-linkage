import pandas as pd
import pytest

from linkage.config import SourceConfig
from linkage.pipeline import link_in_memory

COLS = {"first_name": "fn", "last_name": "ln", "dob": "dob"}


def _tables():
    a = pd.DataFrame(
        {
            "record_id": ["1", "2"],
            "fn": ["Bill", "Ann"],
            "ln": ["Ng", "Lee"],
            "dob": ["1975-01-02", "1980-03-05"],
        }
    )
    b = pd.DataFrame({"record_id": ["9"], "fn": ["William"], "ln": ["Ng"], "dob": ["1975-01-02"]})
    return [
        (a, SourceConfig(name="a", path="a.csv", columns=COLS)),
        (b, SourceConfig(name="b", path="b.csv", columns=COLS)),
    ]


def test_deterministic_in_memory():
    res = link_in_memory(_tables(), method="deterministic")
    assert len(res.records) == 3
    assert {(r.unique_id_l, r.unique_id_r) for r in res.links.itertuples()} == {("a|1", "b|9")}


def test_probabilistic_on_tiny_data_gives_a_helpful_error():
    with pytest.raises(ValueError, match="deterministic"):
        link_in_memory(_tables(), method="probabilistic")


def test_unknown_method():
    with pytest.raises(ValueError, match="Unknown method"):
        link_in_memory(_tables(), method="magic")
