import pandas as pd
import pytest

from linkage import evaluate as ev


@pytest.fixture
def truth():
    # Entities: P1 has 3 records, P2 has 2, P3 has 1.
    return pd.DataFrame(
        {
            "unique_id": ["a|1", "b|1", "c|1", "a|2", "b|2", "a|3"],
            "entity_id": ["P1", "P1", "P1", "P2", "P2", "P3"],
            "flags": ["", "nickname", "", "surname_change", "", ""],
        }
    )


@pytest.fixture
def clusters():
    # P1 split into {a|1,b|1} and {c|1}; P2 wrongly merged with P3.
    return pd.DataFrame(
        {
            "unique_id": ["a|1", "b|1", "c|1", "a|2", "b|2", "a|3"],
            "cluster_id": ["k1", "k1", "k2", "k3", "k3", "k3"],
        }
    )


def test_metrics_from_counts():
    m = ev.Metrics.from_counts(true_pairs=10, predicted_pairs=8, tp=6)
    assert m.precision == 0.75 and m.recall == 0.6
    assert m.f1 == pytest.approx(2 * 0.75 * 0.6 / 1.35, abs=1e-4)
    assert m.false_match_rate == 0.25 and m.missed_match_rate == 0.4
    empty = ev.Metrics.from_counts(0, 0, 0)
    assert empty.precision == 0 and empty.f1 == 0


def test_cluster_metrics_by_hand(truth, clusters):
    # True pairs: P1 has 3, P2 has 1 -> 4. Predicted: k1 1, k3 3 -> 4.
    # True positives: (a|1,b|1) and (a|2,b|2) -> 2.
    m = ev.cluster_metrics(clusters, truth)
    assert (m.true_pairs, m.predicted_pairs, m.true_positives) == (4, 4, 2)
    assert m.precision == 0.5 and m.recall == 0.5


def test_entity_summary(truth, clusters):
    s = ev.entity_summary(clusters, truth)
    assert s["true_entities"] == 3 and s["predicted_clusters"] == 3
    assert s["entities_split"] == 1  # P1
    assert s["clusters_with_merged_entities"] == 1  # k3
    assert s["entities_recovered_exactly"] == 0


def test_subgroup_metrics(truth, clusters):
    sg = ev.subgroup_metrics(clusters, truth).set_index("subgroup")
    assert sg.loc["all records", "true_positives"] == 2
    # Pairs touching b|1 (nickname): true (a|1,b|1),(b|1,c|1); predicted (a|1,b|1).
    nick = sg.loc["flag: nickname"]
    assert (nick.true_pairs, nick.predicted_pairs, nick.true_positives) == (2, 1, 1)
    assert nick.records == 1
    # Pairs touching a|2: true (a|2,b|2); predicted (a|2,b|2),(a|2,a|3).
    sc = sg.loc["flag: surname_change"]
    assert (sc.true_pairs, sc.predicted_pairs, sc.true_positives) == (1, 2, 1)
    within = sg.loc["within-source pairs"]
    assert within.predicted_pairs == 1  # (a|2, a|3)


def test_threshold_curve_and_best(truth):
    preds = pd.DataFrame(
        {
            "unique_id_l": ["a|1", "a|1", "a|2", "a|2"],
            "unique_id_r": ["b|1", "c|1", "b|2", "a|3"],
            "match_probability": [0.99, 0.6, 0.8, 0.7],
        }
    )
    curve = ev.threshold_curve(preds, truth, [0.5, 0.75, 0.95]).set_index("threshold")
    assert curve.loc[0.5, "predicted_pairs"] == 4 and curve.loc[0.5, "true_positives"] == 3
    assert curve.loc[0.75, "precision"] == 1.0 and curve.loc[0.75, "recall"] == 0.5
    assert curve.loc[0.95, "true_positives"] == 1
    assert ev.best_threshold(curve.reset_index()) == 0.5


def test_label_pairs_handles_unknown_ids(truth):
    preds = pd.DataFrame({"unique_id_l": ["a|1", "zz|1"], "unique_id_r": ["b|1", "zz|2"]})
    assert ev.label_pairs(preds, truth).tolist() == [True, False]


def test_clerical_sample_side_by_side():
    preds = pd.DataFrame(
        {
            "unique_id_l": [f"a|{i}" for i in range(50)],
            "unique_id_r": [f"b|{i}" for i in range(50)],
            "match_probability": [i / 50 for i in range(50)],
        }
    )
    recs = pd.DataFrame(
        {"unique_id": [f"{s}|{i}" for s in "ab" for i in range(50)], "first_name": "x"}
    )
    out = ev.clerical_sample(preds, recs, (0.3, 0.9), 10, seed=1, fields=["first_name"])
    assert len(out) == 10
    assert out["match_probability"].between(0.3, 0.9).all()
    assert {"first_name_l", "first_name_r", "reviewer_decision"} <= set(out.columns)
    assert ev.clerical_sample(preds, recs, (0.991, 1.0), 10, seed=1, fields=["first_name"]).empty


def test_load_truth(tmp_path):
    from linkage.config import TruthConfig

    p = tmp_path / "t.csv"
    p.write_text("source,record_id,person_id\na,1,P1\n", encoding="utf-8")
    t = ev.load_truth(TruthConfig(path=p))
    assert t.loc[0, "unique_id"] == "a|1" and t.loc[0, "flags"] == ""
    with pytest.raises(ValueError, match="no column"):
        ev.load_truth(TruthConfig(path=p, entity_column="nope"))
