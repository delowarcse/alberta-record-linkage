"""Deterministic linkage: an ordered table of exact-match rules.

Each rule names standardized fields that must all be present and equal. Rules
run from strictest to most relaxed, and a pair is credited to the first rule
that finds it, so the output says how strong the evidence was for every link.
Deterministic rules are easy to explain and audit, which is why many linkage
units run them before, or instead of, a probabilistic model.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from linkage.config import DeterministicRule


def rule_sql(rule: DeterministicRule) -> str:
    """The join condition for one rule, comparing left (l) and right (r) records."""
    conds = []
    for f in rule.fields:
        if rule.swap_names and f in ("first_name", "last_name"):
            other = "last_name" if f == "first_name" else "first_name"
            conds.append(f"l.{f} = r.{other}")
        else:
            conds.append(f"l.{f} = r.{f}")
    if rule.swap_names:
        # A swap only counts when the names really differ; otherwise rule 1 applies.
        conds.append("l.first_name <> l.last_name")
    return " AND ".join(conds)


def link_deterministic(records: pd.DataFrame, rules: list[DeterministicRule]) -> pd.DataFrame:
    """Return linked pairs: unique_id_l, unique_id_r, rule, rule_order.

    Every pair is returned once with unique_id_l < unique_id_r. Equality in SQL
    is never true for NULL, so a missing field can never create a link.
    """
    con = duckdb.connect()
    con.register("records", records)
    parts = []
    for i, rule in enumerate(rules, start=1):
        cond = rule_sql(rule)
        # Swapped names are asymmetric, so test both orientations of each pair.
        parts.append(
            f"""
            SELECT LEAST(l.unique_id, r.unique_id) AS unique_id_l,
                   GREATEST(l.unique_id, r.unique_id) AS unique_id_r,
                   '{rule.name}' AS rule, {i} AS rule_order
            FROM records l JOIN records r ON {cond}
            WHERE l.unique_id <> r.unique_id
            """
        )
    sql = f"""
        SELECT unique_id_l, unique_id_r, arg_min(rule, rule_order) AS rule,
               min(rule_order) AS rule_order
        FROM ({" UNION ALL ".join(parts)})
        GROUP BY unique_id_l, unique_id_r
        ORDER BY unique_id_l, unique_id_r
    """
    out = con.sql(sql).df()
    con.close()
    return out


def rule_table(rules: list[DeterministicRule]) -> pd.DataFrame:
    """The rules as a documentation table, one row per tier."""
    return pd.DataFrame(
        [
            {
                "order": i,
                "rule": r.name,
                "fields": ", ".join(r.fields),
                "swap_names": r.swap_names,
                "description": r.description,
            }
            for i, r in enumerate(rules, start=1)
        ]
    )
