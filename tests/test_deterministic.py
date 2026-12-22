from linkage import cluster
from linkage.config import DeterministicConfig, DeterministicRule
from linkage.deterministic import link_deterministic, rule_sql, rule_table


def _pairs(records, rules=None):
    rules = rules or DeterministicConfig().rules
    out = link_deterministic(records, rules)
    return {(r.unique_id_l, r.unique_id_r): r.rule for r in out.itertuples()}


def test_rule_tiers_credit_first_matching_rule(records):
    pairs = _pairs(records)
    assert pairs[("a|1", "b|1")] == "D1_exact"
    assert pairs[("a|2", "b|2")] == "D2_nickname"
    assert pairs[("a|3", "b|3")] == "D5_swapped"


def test_missing_values_never_link(records):
    pairs = _pairs(records)
    assert not any("a|4" in k for k in pairs)


def test_each_pair_once_and_ordered(records):
    out = link_deterministic(records, DeterministicConfig().rules)
    assert (out["unique_id_l"] < out["unique_id_r"]).all()
    assert not out.duplicated(["unique_id_l", "unique_id_r"]).any()


def test_swap_rule_sql():
    rule = DeterministicRule(name="s", fields=["first_name", "last_name", "dob"], swap_names=True)
    sql = rule_sql(rule)
    assert "l.first_name = r.last_name" in sql and "l.last_name = r.first_name" in sql


def test_rule_table_documents_rules():
    t = rule_table(DeterministicConfig().rules)
    assert list(t["order"]) == [1, 2, 3, 4, 5]
    assert t.loc[0, "fields"] == "first_name, last_name, dob, sex"


def test_deterministic_then_cluster(records):
    out = link_deterministic(records, DeterministicConfig().rules)
    cl = cluster.connected_components(records["unique_id"], out)
    assert cl["cluster_id"].nunique() == 4  # Ann, William, Omar, and the dob-less Ann
