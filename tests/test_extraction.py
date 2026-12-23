import json
from types import SimpleNamespace

import pandas as pd
import pytest

from linkage import extraction as x
from linkage.config import ExtractionConfig

RULES = x.RuleBasedExtractor()


@pytest.mark.parametrize(
    "note, first, last",
    [
        ("Goes by Sunny.", ["Sunny"], []),
        ("Client says friends call her Kiki.", ["Kiki"], []),
        ("Known as Dee in the community.", ["Dee"], []),
        ("Legal first name is Sunita.", ["Sunita"], []),
        ("Name on health card: Robert Lee.", ["Robert"], []),
        ("Nee Okafor.", [], ["Okafor"]),
        ("Maiden name Tremblay.", [], ["Tremblay"]),
        ("Now uses married name Singh-Gill.", [], ["Singh-Gill"]),
        ("Surname changed to Nguyen in 2019.", [], ["Nguyen"]),
        ("Previously known as Zachary Cisneros.", ["Zachary"], ["Cisneros"]),
        ("Formerly Ann Smith.", ["Ann"], ["Smith"]),
    ],
)
def test_rules_extract_names(note, first, last):
    e = RULES.extract(note)
    assert e.alias_first_names == first
    assert e.alias_last_names == last


def test_rules_ignore_relatives_workers_and_lowercase():
    e = RULES.extract(
        "Lives with sister Chris. Referred by outreach worker Julia. Goes by bus to clinic."
    )
    assert e.alias_first_names == [] and e.alias_last_names == []


def test_rules_extract_places_without_running_into_next_sentence():
    e = RULES.extract(
        "Previously lived in St. Albert. Phone off. Moved from Red Deer in 2023. "
        "Relocated from Fort McMurray after job loss. Missed appointment on 2024-02-11."
    )
    assert sorted(e.previous_communities) == ["Fort McMurray", "Red Deer", "St. Albert"]
    assert e.dates == ["2024-02-11"]


def test_empty_note():
    assert RULES.extract("") == x.Extraction()


def test_add_alias_columns_keeps_only_new_values():
    records = pd.DataFrame(
        {
            "unique_id": ["s|1", "s|2", "h|1"],
            "first_name": ["sunny", "ann", "bob"],
            "last_name": ["lee", "smith", "ng"],
            "community": ["calgary", "edmonton", "calgary"],
        }
    )
    notes = pd.Series(
        ["Legal first name is Sunita. Moved from Calgary in 2020.", "Formerly Ann Jones.", ""],
        index=["s|1", "s|2", "h|1"],
    )
    out = x.add_alias_columns(records, x.extract_notes(notes, RULES))
    row1, row2, row3 = out.iloc[0], out.iloc[1], out.iloc[2]
    assert row1.first_name_alias == "sunita"
    assert row1.prev_community is None  # same as the current community
    assert row2.first_name_alias is None and row2.last_name_alias == "jones"
    assert row3.first_name_alias is None


def test_extract_notes_respects_max_notes():
    notes = pd.Series(["Goes by A.", "Goes by Bo.", "Goes by Cy."], index=["a", "b", "c"])
    assert len(x.extract_notes(notes, RULES, max_notes=2)) == 2


def test_score_extraction(tmp_path):
    truth = tmp_path / "t.csv"
    truth.write_text(
        "source,record_id,notes_alias_first,notes_alias_last,notes_prev_community\n"
        "s,1,Sunita,,\ns,2,,Jones,Red Deer\n",
        encoding="utf-8",
    )
    recs = pd.DataFrame(
        {
            "unique_id": ["s|1", "s|2"],
            "first_name_alias": ["sunita", "bob"],
            "last_name_alias": [None, "jones"],
            "prev_community": [None, None],
        }
    )
    sc = x.score_extraction(recs, truth).set_index("field")
    assert sc.loc["first_name_alias", "precision"] == 0.5
    assert sc.loc["first_name_alias", "recall"] == 1.0
    assert sc.loc["last_name_alias", "precision"] == 1.0
    assert sc.loc["prev_community", "recall"] == 0.0


def test_score_extraction_without_note_truth(tmp_path):
    truth = tmp_path / "t.csv"
    truth.write_text("source,record_id,person_id\ns,1,P1\n", encoding="utf-8")
    assert x.score_extraction(pd.DataFrame({"unique_id": ["s|1"]}), truth) is None


class _FakeMessages:
    def __init__(self, result, stop_reason="end_turn"):
        self.calls = 0
        self.result, self.stop_reason = result, stop_reason

    def parse(self, **kwargs):
        self.calls += 1
        assert kwargs["output_format"] is x.Extraction
        return SimpleNamespace(parsed_output=self.result, stop_reason=self.stop_reason)


def _fake_client(result, stop_reason="end_turn"):
    return SimpleNamespace(beta=SimpleNamespace(messages=_FakeMessages(result, stop_reason)))


def test_claude_extractor_caches_by_note(tmp_path):
    pytest.importorskip("anthropic")
    client = _fake_client(x.Extraction(alias_first_names=["Sunny"]))
    cache = tmp_path / "cache.jsonl"
    ex = x.ClaudeExtractor("test-model", cache_path=cache, client=client)
    assert ex.extract("Goes by Sunny.").alias_first_names == ["Sunny"]
    ex.extract("Goes by Sunny.")
    assert client.beta.messages.calls == 1
    assert json.loads(cache.read_text().splitlines()[0])["extraction"]["alias_first_names"]
    # A new extractor reads the cache from disk instead of calling the API.
    client2 = _fake_client(x.Extraction())
    ex2 = x.ClaudeExtractor("test-model", cache_path=cache, client=client2)
    assert ex2.extract("Goes by Sunny.").alias_first_names == ["Sunny"]
    assert client2.beta.messages.calls == 0


def test_claude_extractor_falls_back_to_rules_on_refusal():
    pytest.importorskip("anthropic")
    ex = x.ClaudeExtractor("m", client=_fake_client(None, stop_reason="refusal"))
    assert ex.extract("Nee Okafor.").alias_last_names == ["Okafor"]


def test_get_extractor_default_is_offline():
    assert isinstance(x.get_extractor(ExtractionConfig()), x.RuleBasedExtractor)


class _BilledMessages(_FakeMessages):
    """Answers every call and bills it 1,000 input and 500 output tokens."""

    def parse(self, **kwargs):
        self.calls += 1
        self.kwargs = kwargs
        usage = SimpleNamespace(input_tokens=1000, output_tokens=500)
        return SimpleNamespace(parsed_output=self.result, stop_reason="end_turn", usage=usage)


def _billed_client():
    return SimpleNamespace(beta=SimpleNamespace(messages=_BilledMessages(x.Extraction())))


def test_spending_cap_stops_calls_and_counts_across_runs(tmp_path):
    pytest.importorskip("anthropic")
    cache = tmp_path / "cache.jsonl"
    # Each Opus call costs 1000 * 4 / 1e6 + 500 * 20 / 1e6 = $0.014, and the most
    # one could cost is about $0.04, so a $0.05 cap allows the first call only.
    client = _billed_client()
    ex = x.ClaudeExtractor("claude-opus-5-5", cache_path=cache, client=client, max_cost_usd=0.05)
    ex.extract("Note one.")
    assert ex.extract("Nee Okafor.").alias_last_names == ["Okafor"]  # the offline rules
    assert client.beta.messages.calls == 1
    assert ex.notes_over_budget == 1
    assert ex.spent_usd == pytest.approx(0.014)
    # A later run with the same cache starts from what was already spent.
    again = x.ClaudeExtractor("claude-opus-5-5", cache_path=cache, client=_billed_client(),
                              max_cost_usd=0.05)  # fmt: skip
    assert again.spent_usd == pytest.approx(0.014)
    again.extract("Note two.")
    assert again.notes_over_budget == 1


def test_spending_cap_needs_known_prices():
    pytest.importorskip("anthropic")
    with pytest.raises(ValueError, match="no prices known"):
        x.ClaudeExtractor("some-model", client=_billed_client(), max_cost_usd=1)


def test_server_fallback_only_where_the_api_offers_it():
    pytest.importorskip("anthropic")
    opus, haiku = _billed_client(), _billed_client()
    x.ClaudeExtractor("claude-opus-5-5", client=opus).extract("A note.")
    x.ClaudeExtractor("claude-haiku-5-5", client=haiku).extract("A note.")
    assert opus.beta.messages.kwargs["fallbacks"] == "default"
    assert "fallbacks" not in haiku.beta.messages.kwargs
