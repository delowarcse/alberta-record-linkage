"""Entity resolution: turn pairwise links into groups of records per person.

Links are treated as edges of a graph and each connected component becomes
one person. This is transitive: if A links to B and B links to C, all three
are one person even when A and C were never compared. That finds records a
pairwise method would miss, but one bad link can merge two people, so the
evaluation reports both pairwise and cluster-level quality.
"""

from __future__ import annotations

import pandas as pd


class UnionFind:
    def __init__(self, items):
        self.parent = {x: x for x in items}

    def find(self, x):
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:  # path compression keeps later finds fast
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Keep the smaller id as root so cluster ids do not depend on edge order.
            if rb < ra:
                ra, rb = rb, ra
            self.parent[rb] = ra


def connected_components(unique_ids, pairs: pd.DataFrame) -> pd.DataFrame:
    """Return unique_id -> cluster_id for every record, linked or not.

    ``pairs`` needs unique_id_l and unique_id_r columns. Records with no links
    become clusters of one. Cluster ids are the smallest unique_id in the
    cluster, so the result is stable across runs.
    """
    uf = UnionFind(unique_ids)
    for left, right in zip(pairs["unique_id_l"], pairs["unique_id_r"], strict=True):
        uf.union(left, right)
    ids = list(uf.parent)
    return pd.DataFrame({"unique_id": ids, "cluster_id": [uf.find(x) for x in ids]})


def master_person_index(clusters: pd.DataFrame, prefix: str = "MPI") -> pd.DataFrame:
    """Replace cluster ids with opaque person keys.

    The person key carries no identifying information, so the index can be
    shared with analysts who join service content to it (separation principle).
    """
    order = sorted(clusters["cluster_id"].unique())
    width = max(6, len(str(len(order))))
    key = {c: f"{prefix}{i:0{width}d}" for i, c in enumerate(order, start=1)}
    out = clusters.copy()
    out["person_key"] = out["cluster_id"].map(key)
    src_rec = out["unique_id"].str.split("|", n=1, expand=True)
    out["source_dataset"], out["record_id"] = src_rec[0], src_rec[1]
    return out[["person_key", "source_dataset", "record_id"]].sort_values(
        ["person_key", "source_dataset", "record_id"], ignore_index=True
    )
