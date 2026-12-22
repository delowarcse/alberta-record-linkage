import pandas as pd
import pytest

from linkage import cluster, evaluate, probabilistic, synth
from linkage.config import ProbabilisticConfig, SourceConfig
from linkage.privacy import split_identifiers
from linkage.standardize import standardize


def _levels(comp):
    c = comp.get_comparison("duckdb")
    return [(lvl.label_for_charts, lvl.sql_condition) for lvl in c.comparison_levels]


def test_plain_comparisons_use_fuzzy_levels():
    labels = [lab for lab, _ in _levels(probabilistic.first_name_comparison(False, False))]
    assert labels[1] == "Exact match"
    assert any("JW" in lab for lab in labels)
    sql = " ".join(s for _, s in _levels(probabilistic.first_name_comparison(False, False)))
    assert "first_name_alias" not in sql


def test_alias_levels_only_with_extraction():
    sql = " ".join(s for _, s in _levels(probabilistic.first_name_comparison(True, False)))
    assert "first_name_alias_l" in sql
    last = [lab for lab, _ in _levels(probabilistic.last_name_comparison(True, False, True))]
    assert "Former or new surname match" in last
    loc = " ".join(s for _, s in _levels(probabilistic.location_comparison(True)))
    assert "prev_community_l" in loc


def test_hashed_comparisons_have_no_fuzzy_functions():
    comps = [
        probabilistic.first_name_comparison(False, True),
        probabilistic.last_name_comparison(False, True, True),
        probabilistic.dob_comparison(True),
    ]
    sql = " ".join(s for c in comps for _, s in _levels(c))
    for fn in ("jaro_winkler", "damerau_levenshtein", "substr", "string_split"):
        assert fn not in sql
    assert "dob_month_l = dob_day_r" in sql


def test_optional_comparisons_skipped_when_fields_absent():
    recs = pd.DataFrame({"first_name": ["a"], "sex": [None], "postal_code": [None]})
    names = [
        c.get_comparison("duckdb").output_column_name
        for c in probabilistic.build_comparisons(recs, False, False, True)
    ]
    assert names == ["first_name", "last_name", "dob"]


@pytest.fixture(scope="module")
def small_linkage():
    cfg = synth.SynthConfig(seed=3, population=500, sources=synth.default_sources(scale=0.03))
    tables, truth, _ = synth.generate(cfg)
    frames = []
    for spec in cfg.sources:
        src = SourceConfig(
            name=spec.name,
            path="unused.csv",
            columns=spec.columns,
            dob_format=spec.dob_format,
            sex_values={v.lower(): k for k, v in spec.sex_codes.items()},
        )
        ids, _ = split_identifiers(tables[spec.name], src)
        frames.append(standardize(ids, src))
    records = pd.concat(frames, ignore_index=True)
    truth = truth.assign(
        unique_id=truth["source"] + "|" + truth["record_id"],
        entity_id=truth["person_id"],
        flags=truth["error_flags"],
    )[["unique_id", "entity_id", "flags"]]
    result = probabilistic.run_probabilistic(records, ProbabilisticConfig(), seed=3)
    return records, truth, result


def test_model_trains_and_links_well(small_linkage):
    records, truth, result = small_linkage
    assert 0 < result.prior < 0.01
    assert result.blocking_counts and all(b["new_pairs"] >= 0 for b in result.blocking_counts)
    links = probabilistic.links_at(result.predictions, 0.9)
    m = evaluate.cluster_metrics(cluster.connected_components(records["unique_id"], links), truth)
    assert m.precision > 0.97 and m.recall > 0.9


def test_parameter_table_weights_are_ordered(small_linkage):
    _, _, result = small_linkage
    params = probabilistic.parameter_table(result.linker)
    dob = params[params.comparison == "dob"].set_index("level")
    # Exact agreement must be much stronger evidence than disagreement.
    assert dob.loc["Exact match", "match_weight"] > 5
    assert dob.loc["All other comparisons", "match_weight"] < 0
    assert set(params.comparison) == {"first_name", "last_name", "dob", "sex", "location"}
