"""Linkage quality assessment against ground truth.

Definitions used throughout (a "pair" is two records about the same person):

- precision = linked pairs that are true / all linked pairs
- recall = true pairs that were linked / all true pairs
- false match rate = 1 - precision (links that join two different people)
- missed match rate = 1 - recall (true pairs the method failed to link)

Pairwise counts are computed from cluster membership, so they measure the
final person groups, transitive links included. A separate function scores
raw model predictions at a range of thresholds, before clustering, to show
the precision and recall trade-off.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import duckdb
import pandas as pd

from linkage.config import TruthConfig


@dataclass(frozen=True)
class Metrics:
    true_pairs: int
    predicted_pairs: int
    true_positives: int
    precision: float
    recall: float
    f1: float
    false_match_rate: float
    missed_match_rate: float

    @classmethod
    def from_counts(cls, true_pairs: int, predicted_pairs: int, tp: int) -> Metrics:
        p = float(tp / predicted_pairs) if predicted_pairs else 0.0
        r = float(tp / true_pairs) if true_pairs else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        return cls(
            true_pairs=int(true_pairs),
            predicted_pairs=int(predicted_pairs),
            true_positives=int(tp),
            precision=round(p, 4),
            recall=round(r, 4),
            f1=round(f1, 4),
            false_match_rate=round(1 - p, 4) if predicted_pairs else 0.0,
            missed_match_rate=round(1 - r, 4) if true_pairs else 0.0,
        )

    def as_dict(self) -> dict:
        return asdict(self)


def load_truth(cfg: TruthConfig) -> pd.DataFrame:
    """Return unique_id, entity_id and flags from the ground-truth file."""
    df = pd.read_csv(cfg.path, dtype=str, keep_default_na=False)
    for col in (cfg.source_column, cfg.id_column, cfg.entity_column):
        if col not in df.columns:
            raise ValueError(f"Ground truth file has no column '{col}': {list(df.columns)}")
    out = pd.DataFrame(
        {
            "unique_id": df[cfg.source_column] + "|" + df[cfg.id_column],
            "entity_id": df[cfg.entity_column],
            "flags": df[cfg.flags_column] if cfg.flags_column in df.columns else "",
        }
    )
    return out


def _c2(n):
    return n * (n - 1) // 2


def cluster_metrics(clusters: pd.DataFrame, truth: pd.DataFrame) -> Metrics:
    """Pairwise precision and recall of a clustering, without listing pairs.

    Two records are a true positive when they share both a predicted cluster
    and a true entity, so TP is the sum of n-choose-2 over the cells of the
    cluster by entity contingency table. This scales to millions of records.
    """
    df = clusters.merge(truth[["unique_id", "entity_id"]], on="unique_id", how="inner")
    tp = _c2(df.groupby(["cluster_id", "entity_id"]).size()).sum()
    predicted = _c2(df.groupby("cluster_id").size()).sum()
    true = _c2(df.groupby("entity_id").size()).sum()
    return Metrics.from_counts(true, predicted, tp)


def entity_summary(clusters: pd.DataFrame, truth: pd.DataFrame) -> dict:
    """How many people were recovered exactly, split, or merged with others."""
    df = clusters.merge(truth[["unique_id", "entity_id"]], on="unique_id", how="inner")
    ent_per_cluster = df.groupby("cluster_id")["entity_id"].nunique()
    clu_per_entity = df.groupby("entity_id")["cluster_id"].nunique()
    # An entity is recovered exactly if it sits in one cluster holding nobody else.
    first_cluster = df.groupby("entity_id")["cluster_id"].first()
    exact = (clu_per_entity == 1) & (first_cluster.map(ent_per_cluster) == 1)
    return {
        "records": int(len(df)),
        "true_entities": int(df["entity_id"].nunique()),
        "predicted_clusters": int(df["cluster_id"].nunique()),
        "entities_recovered_exactly": int(exact.sum()),
        "exact_recovery_rate": round(float(exact.mean()), 4),
        "entities_split": int((clu_per_entity > 1).sum()),
        "clusters_with_merged_entities": int((ent_per_cluster > 1).sum()),
    }


def _pairs_sql(table: str, group_col: str) -> str:
    return f"""
        SELECT a.unique_id AS uid_l, b.unique_id AS uid_r
        FROM {table} a JOIN {table} b
          ON a.{group_col} = b.{group_col} AND a.unique_id < b.unique_id
    """


def subgroup_metrics(
    clusters: pd.DataFrame, truth: pd.DataFrame, flags: list[str] | None = None
) -> pd.DataFrame:
    """Precision and recall restricted to pairs that involve a flagged record.

    For flag f, a pair counts when at least one of its two records carries f.
    Rows are also added for within-source and cross-source pairs, because
    deduplication and cross-custodian linkage often perform differently.
    """
    df = clusters.merge(truth, on="unique_id", how="inner")
    df["source"] = df["unique_id"].str.split("|", n=1).str[0]
    if flags is None:
        all_flags = df["flags"].str.split(";").explode()
        flags = sorted(f for f in all_flags.dropna().unique() if f)

    con = duckdb.connect()
    con.register("t0", df[["unique_id", "cluster_id", "entity_id", "flags", "source"]])
    con.execute("CREATE TABLE t AS SELECT *, string_split(flags, ';') AS flag_list FROM t0")
    # Every pair that is either predicted or true, labelled with both facts.
    con.execute(
        f"""
        CREATE TABLE pairs AS
        WITH pred AS ({_pairs_sql("t", "cluster_id")}),
             tru AS ({_pairs_sql("t", "entity_id")}),
             p AS (
                SELECT uid_l, uid_r, max(is_pred) AS is_pred, max(is_true) AS is_true
                FROM (SELECT uid_l, uid_r, 1 AS is_pred, 0 AS is_true FROM pred
                      UNION ALL SELECT uid_l, uid_r, 0, 1 FROM tru)
                GROUP BY uid_l, uid_r
             )
        SELECT p.*, l.flag_list AS flags_l, r.flag_list AS flags_r,
               l.source = r.source AS within_source
        FROM p JOIN t l ON p.uid_l = l.unique_id JOIN t r ON p.uid_r = r.unique_id
        """
    )

    def _row(name: str, where: str, n_records: int) -> dict:
        true_n, pred_n, tp = con.execute(
            f"""SELECT coalesce(sum(is_true), 0), coalesce(sum(is_pred), 0),
                       coalesce(sum(is_true * is_pred), 0)
                FROM pairs WHERE {where}"""
        ).fetchone()
        m = Metrics.from_counts(int(true_n), int(pred_n), int(tp))
        return {"subgroup": name, "records": n_records, **m.as_dict()}

    rows = [
        _row("all records", "true", len(df)),
        _row("within-source pairs", "within_source", len(df)),
        _row("cross-source pairs", "NOT within_source", len(df)),
    ]
    for f in flags:
        lit = f.replace("'", "''")
        n = con.execute(f"SELECT count(*) FROM t WHERE list_contains(flag_list, '{lit}')")
        rows.append(
            _row(
                f"flag: {f}",
                f"list_contains(flags_l, '{lit}') OR list_contains(flags_r, '{lit}')",
                int(n.fetchone()[0]),
            )
        )
    con.close()
    return pd.DataFrame(rows)


def label_pairs(pairs: pd.DataFrame, truth: pd.DataFrame) -> pd.Series:
    """True where both records of a pair belong to the same entity."""
    ent = truth.set_index("unique_id")["entity_id"]
    left = pairs["unique_id_l"].map(ent)
    right = pairs["unique_id_r"].map(ent)
    return (left == right) & left.notna()


def total_true_pairs(truth: pd.DataFrame) -> int:
    return int(_c2(truth.groupby("entity_id").size()).sum())


def threshold_curve(
    predictions: pd.DataFrame, truth: pd.DataFrame, thresholds: list[float]
) -> pd.DataFrame:
    """Pairwise precision, recall and F1 of raw predictions at each threshold.

    Recall is measured against every true pair, including pairs that blocking
    never compared, so it is an honest end-to-end figure.
    """
    is_true = label_pairs(predictions, truth)
    total_true = total_true_pairs(truth)
    rows = []
    for t in thresholds:
        keep = predictions["match_probability"] >= t
        m = Metrics.from_counts(total_true, int(keep.sum()), int((keep & is_true).sum()))
        rows.append({"threshold": t, **m.as_dict()})
    return pd.DataFrame(rows)


def best_threshold(curve: pd.DataFrame) -> float:
    """Threshold with the highest F1 (ties go to the higher, more precise threshold)."""
    best = curve.sort_values(["f1", "threshold"], ascending=[False, False]).iloc[0]
    return float(best["threshold"])


def clerical_sample(
    predictions: pd.DataFrame,
    records: pd.DataFrame,
    band: tuple[float, float],
    size: int,
    seed: int,
    fields: list[str] | None = None,
) -> pd.DataFrame:
    """Sample uncertain pairs for human review, with both records side by side.

    Pairs are drawn evenly across the uncertain probability band so reviewers
    see the whole range, not just the most common scores. The decision column
    is left blank for the reviewer to fill in (match, non-match, unsure).
    """
    fields = fields or ["first_name", "last_name", "dob", "sex", "postal_code", "community"]
    lo, hi = band
    cand = predictions[
        (predictions["match_probability"] >= lo) & (predictions["match_probability"] < hi)
    ].copy()
    if cand.empty:
        return pd.DataFrame()
    cand["stratum"] = pd.cut(cand["match_probability"], bins=5, labels=False)
    per = max(1, size // 5)
    sample = (
        cand.groupby("stratum", group_keys=False)
        .apply(lambda g: g.sample(min(len(g), per), random_state=seed))
        .head(size)
    )
    rec = records.set_index("unique_id")[fields]
    left = rec.reindex(sample["unique_id_l"]).add_suffix("_l").reset_index(drop=True)
    right = rec.reindex(sample["unique_id_r"]).add_suffix("_r").reset_index(drop=True)
    base = sample[["unique_id_l", "unique_id_r", "match_probability"]].reset_index(drop=True)
    side = pd.concat([base, left, right], axis=1)
    ordered = ["unique_id_l", "unique_id_r", "match_probability"]
    for f in fields:
        ordered += [f"{f}_l", f"{f}_r"]
    side = side[ordered].sort_values("match_probability", ignore_index=True)
    side["reviewer_decision"] = ""
    return side
