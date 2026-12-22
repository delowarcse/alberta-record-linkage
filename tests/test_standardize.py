import pandas as pd
import pytest

from linkage import standardize as st
from linkage.config import SourceConfig


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  JOSE ", "jose"),
        ("Jos\u00e9", "jose"),
        ("O'Brien", "obrien"),
        ("Smith-Jones", "smith jones"),
        ("Dr. Mary  Ann", "mary ann"),
        ("", None),
        (None, None),
        (float("nan"), None),
        ("123", None),
    ],
)
def test_clean_name(raw, expected):
    assert st.clean_name(raw) == expected


def test_nickname_resolves_within_sex():
    nm = st.NicknameMap.builtin()
    assert nm.canonical("bill", "M") == "william"
    assert nm.canonical("william", "M") == "william"
    assert nm.canonical("chris", "M") == "christopher"
    assert nm.canonical("chris", "F") == "christine"


def test_nickname_groups_are_transitive():
    nm = st.NicknameMap.builtin()
    # Steven and Stephen share the nickname Steve, so all three get one key.
    assert nm.canonical("steve", "M") == nm.canonical("steven", "M") == nm.canonical("stephen", "M")
    assert (
        nm.canonical("kate", "F")
        == nm.canonical("katherine", "F")
        == nm.canonical("catherine", "F")
    )


def test_ambiguous_nickname_without_sex_is_left_alone():
    nm = st.NicknameMap.builtin()
    assert nm.canonical("chris", None) == "chris"
    # Unambiguous nicknames resolve even when sex is missing.
    assert nm.canonical("bill", None) == "william"


def test_unknown_names_pass_through_and_use_first_token():
    nm = st.NicknameMap.builtin()
    assert nm.canonical("zephyrine", "F") == "zephyrine"
    assert nm.canonical("bill bob", "M") == "william"
    assert nm.canonical(None) is None


def test_nickname_map_from_csv(tmp_path):
    p = tmp_path / "nick.csv"
    p.write_text("canonical,nickname,sex\nsiobhan,shiv,F\n", encoding="utf-8")
    nm = st.NicknameMap.from_csv(p)
    assert nm.canonical("shiv", "F") == "siobhan"
    bad = tmp_path / "bad.csv"
    bad.write_text("name,alias\na,b\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must have columns"):
        st.NicknameMap.from_csv(bad)


@pytest.mark.parametrize(
    "raw, fmt, expected",
    [
        ("1980-03-05", "%Y-%m-%d", "1980-03-05"),
        ("05/03/1980", "%d/%m/%Y", "1980-03-05"),
        ("19800305", "%Y%m%d", "1980-03-05"),
        ("05/03/1980", None, "1980-03-05"),  # auto: day first
        ("5 Mar 1980", None, "1980-03-05"),
        ("1980-02-30", "%Y-%m-%d", None),  # impossible date
        ("1850-01-01", "%Y-%m-%d", None),  # implausible year
        ("2999-01-01", None, None),
        ("not a date", None, None),
        ("", None, None),
    ],
)
def test_parse_dob(raw, fmt, expected):
    assert st.parse_dob(raw, fmt) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("T2P 1J9", "T2P1J9"),
        ("t2p1j9", "T2P1J9"),
        ("T2P-1J9", "T2P1J9"),
        ("D2P1J9", None),
        ("", None),
    ],
)
def test_clean_postal_canada(raw, expected):
    assert st.clean_postal(raw) == expected


def test_clean_postal_free_format():
    assert st.clean_postal("sw1a 1aa", "free") == "SW1A1AA"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("St. Albert", "st albert"),
        ("saint albert", "st albert"),
        ("Ft. McMurray", "fort mcmurray"),
        ("CALGARY", "calgary"),
        ("Smallville", "smallville"),
        (None, None),
    ],
)
def test_clean_community(raw, expected):
    assert st.clean_community(raw) == expected


def test_clean_sex_default_and_custom_mapping():
    assert st.clean_sex("Female") == "F"
    assert st.clean_sex("m") == "M"
    assert st.clean_sex("1") is None
    assert st.clean_sex("1", {"1": "M"}) == "M"
    assert st.clean_sex("") is None


def test_phonetic_keys_group_spelling_variants():
    assert st.soundex("smith") == st.soundex("smyth")
    assert st.double_metaphone("catherine") == st.double_metaphone("kathryn")
    assert st.nysiis("mcdonald") == st.nysiis("macdonald")
    assert st.soundex(None) is None and st.double_metaphone("") is None


def test_standardize_table():
    raw = pd.DataFrame(
        {
            "rid": ["A1", "A2"],
            "fn": ["Bill", None],
            "ln": ["Smith-Jones", "Ng"],
            "bd": ["05/03/1980", "bad"],
            "sx": ["1", "2"],
            "pc": ["t2p 1j9", ""],
        }
    )
    src = SourceConfig(
        name="src_a",
        path="x.csv",
        id_column="rid",
        columns={
            "first_name": "fn",
            "last_name": "ln",
            "dob": "bd",
            "sex": "sx",
            "postal_code": "pc",
        },
        dob_format="%d/%m/%Y",
        sex_values={"1": "M", "2": "F"},
    )
    out = st.standardize(raw, src)
    assert list(out.columns) == st.STANDARD_COLUMNS
    first = out.iloc[0]
    assert first["unique_id"] == "src_a|A1"
    assert first["first_name_canon"] == "william"
    assert first["last_name"] == "smith jones"
    assert first["dob"] == "1980-03-05" and first["birth_year"] == "1980"
    assert first["postal_code"] == "T2P1J9" and first["fsa"] == "T2P"
    assert first["sex"] == "M"
    assert first["community"] is None  # not mapped
    second = out.iloc[1]
    assert second["first_name"] is None and second["dob"] is None and second["postal_code"] is None
    assert second["first_initial"] is None


def test_quality_summary():
    df = pd.DataFrame(
        {
            f: ["x", None]
            for f in ["first_name", "last_name", "dob", "sex", "postal_code", "community"]
        }
    )
    assert st.quality_summary(df)["dob"] == 0.5
