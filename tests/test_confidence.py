import pandas as pd
import pytest

from linkage.config import config_from_dict
from linkage.pipeline import add_confidence, confidence_level


@pytest.mark.parametrize(
    "p, level", [(0.999, "high"), (0.99, "high"), (0.95, "medium"), (0.9, "medium"), (0.6, "low")]
)
def test_confidence_bands(p, level):
    assert confidence_level(p) == level


def _cfg():
    src = {
        "name": "a",
        "path": "a.csv",
        "columns": {"first_name": "f", "last_name": "l", "dob": "d"},
    }
    return config_from_dict(
        {"sources": [src], "methods": ["deterministic"], "primary_method": "deterministic"},
        check_files=False,
    )


def test_deterministic_confidence_follows_rule_tier():
    links = pd.DataFrame(
        {
            "unique_id_l": ["a|1", "a|3"],
            "unique_id_r": ["a|2", "a|4"],
            "rule": ["D1_exact", "D3_phonetic"],
        }
    )
    assert add_confidence(links, _cfg())["confidence"].tolist() == ["high", "medium"]


def test_probabilistic_confidence_uses_probability():
    links = pd.DataFrame(
        {"unique_id_l": ["a|1"], "unique_id_r": ["a|2"], "match_probability": [0.995]}
    )
    assert add_confidence(links, _cfg())["confidence"].tolist() == ["high"]
