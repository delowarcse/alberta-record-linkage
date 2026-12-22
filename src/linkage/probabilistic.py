"""Probabilistic linkage with Splink: a Fellegi-Sunter model on DuckDB.

How the model works, in brief:

- Each comparison (first name, last name, date of birth, sex, location) has
  ordered levels, from "exact match" down to "anything else". A pair of
  records falls into exactly one level per comparison.
- For every level the model learns m, the chance of seeing that level when
  the records truly match, and u, the chance when they do not. The match
  weight of a level is log2(m / u): positive when the level is evidence for a
  match, negative when it is evidence against.
- A pair's total weight is the prior weight plus the weights of its levels,
  converted to a match probability. Pairs above a threshold are links.
- u is estimated from random record pairs (almost all are non-matches). m is
  estimated with expectation maximisation (EM), which needs no labels: it is
  run on blocked pairs where some fields are held fixed, so the remaining
  fields can be learned.

Blocking rules decide which pairs are scored at all. Comparing every record
with every other is quadratic, so only pairs that agree on at least one
blocking key are scored. Recall lost to blocking is real and is measured by
the evaluation step, which counts true pairs blocking never generated.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import duckdb
import pandas as pd
import splink.comparison_level_library as cll
import splink.comparison_library as cl
from splink import DuckDBAPI, Linker, SettingsCreator, block_on
from splink.blocking_analysis import (
    cumulative_comparisons_to_be_scored_from_blocking_rules_data,
)

from linkage.config import ProbabilisticConfig


def _quiet_splink() -> None:
    """Keep Splink's training chatter out of the CLI output; warnings still show."""
    for name in list(logging.root.manager.loggerDict):
        if name == "splink" or name.startswith("splink."):
            logging.getLogger(name).setLevel(logging.WARNING)


ALIAS_COLUMNS = ("first_name_alias", "last_name_alias", "prev_community")


def _null(col: str) -> cll.CustomLevel:
    return cll.CustomLevel(f'"{col}_l" IS NULL OR "{col}_r" IS NULL', "Null").configure(
        is_null_level=True
    )


def _level(sql: str, label: str) -> cll.CustomLevel:
    return cll.CustomLevel(sql, label)


def first_name_comparison(use_aliases: bool, hashed: bool) -> cl.CustomComparison:
    canon = "first_name_canon_l = first_name_canon_r"
    if use_aliases:
        # An alias from case notes (legal name vs preferred name) counts the
        # same as a nickname: same person, different name in use.
        canon += (
            " OR first_name_alias_l = first_name_r OR first_name_l = first_name_alias_r"
            " OR first_name_alias_l = first_name_canon_r"
            " OR first_name_canon_l = first_name_alias_r"
        )
    levels = [
        _null("first_name"),
        _level("first_name_l = first_name_r", "Exact match"),
        _level(canon, "Nickname or alias match"),
    ]
    if not hashed:
        levels.append(
            _level("jaro_winkler_similarity(first_name_l, first_name_r) >= 0.92", "JW >= 0.92")
        )
    levels.append(_level("first_name_l = last_name_r", "Matches other record's last name"))
    levels.append(_level("dmeta_first_l = dmeta_first_r", "Double Metaphone match"))
    if not hashed:
        levels.append(
            _level("jaro_winkler_similarity(first_name_l, first_name_r) >= 0.80", "JW >= 0.80")
        )
    levels.append(cll.ElseLevel())
    return cl.CustomComparison(
        comparison_levels=levels,
        output_column_name="first_name",
        comparison_description="First name",
    )


def last_name_comparison(use_aliases: bool, hashed: bool, tf: bool) -> cl.CustomComparison:
    exact = cll.ExactMatchLevel("last_name", term_frequency_adjustments=tf and not hashed)
    levels = [_null("last_name"), exact]
    if use_aliases:
        levels.append(
            _level(
                "last_name_alias_l = last_name_r OR last_name_l = last_name_alias_r",
                "Former or new surname match",
            )
        )
    if not hashed:
        # One part of a double-barrelled surname, for example Smith vs Smith Jones.
        levels.append(
            _level(
                "list_has_any(string_split(last_name_l, ' '), string_split(last_name_r, ' '))",
                "Shares a surname part",
            )
        )
        levels.append(
            _level("jaro_winkler_similarity(last_name_l, last_name_r) >= 0.92", "JW >= 0.92")
        )
    levels.append(_level("last_name_l = first_name_r", "Matches other record's first name"))
    levels.append(_level("dmeta_last_l = dmeta_last_r", "Double Metaphone match"))
    if not hashed:
        levels.append(
            _level("jaro_winkler_similarity(last_name_l, last_name_r) >= 0.80", "JW >= 0.80")
        )
    levels.append(cll.ElseLevel())
    return cl.CustomComparison(
        comparison_levels=levels,
        output_column_name="last_name",
        comparison_description="Last name",
    )


def dob_comparison(hashed: bool) -> cl.CustomComparison:
    if hashed:
        # Hashed dates can only be compared part by part, so a transposed digit
        # inside the day or month is indistinguishable from a different date.
        swap = "dob_year_l = dob_year_r AND dob_month_l = dob_day_r AND dob_day_l = dob_month_r"
        ym = "dob_year_l = dob_year_r AND dob_month_l = dob_month_r"
        year = "dob_year_l = dob_year_r"
    else:
        swap = (
            "damerau_levenshtein(dob_l, dob_r) <= 1 OR ("
            "substr(dob_l, 1, 4) = substr(dob_r, 1, 4) "
            "AND substr(dob_l, 6, 2) = substr(dob_r, 9, 2) "
            "AND substr(dob_l, 9, 2) = substr(dob_r, 6, 2))"
        )
        year = "abs(CAST(birth_year_l AS INTEGER) - CAST(birth_year_r AS INTEGER)) <= 1"
    return cl.CustomComparison(
        comparison_levels=[
            _null("dob"),
            _level("dob_l = dob_r", "Exact match"),
            _level(swap, "Transposed digits or day/month swap"),
            *([_level(ym, "Same year and month")] if hashed else []),
            _level(year, "Same year" if hashed else "Birth year within 1"),
            cll.ElseLevel(),
        ],
        output_column_name="dob",
        comparison_description="Date of birth",
    )


def sex_comparison() -> cl.CustomComparison:
    return cl.CustomComparison(
        comparison_levels=[_null("sex"), _level("sex_l = sex_r", "Exact match"), cll.ElseLevel()],
        output_column_name="sex",
        comparison_description="Sex",
    )


def location_comparison(use_aliases: bool) -> cl.CustomComparison:
    community = "community_l = community_r"
    if use_aliases:
        community += " OR prev_community_l = community_r OR community_l = prev_community_r"
    null = cll.CustomLevel(
        "(postal_code_l IS NULL OR postal_code_r IS NULL) "
        "AND (community_l IS NULL OR community_r IS NULL)",
        "Null",
    ).configure(is_null_level=True)
    return cl.CustomComparison(
        comparison_levels=[
            null,
            _level("postal_code_l = postal_code_r", "Same postal code"),
            _level("fsa_l = fsa_r", "Same forward sortation area"),
            _level(community, "Same community" + (" (incl. previous)" if use_aliases else "")),
            cll.ElseLevel(),
        ],
        output_column_name="location",
        comparison_description="Postal code and community",
    )


def _has(records: pd.DataFrame, col: str) -> bool:
    return col in records.columns and records[col].notna().any()


def build_comparisons(
    records: pd.DataFrame, use_aliases: bool, hashed: bool, tf_last_name: bool
) -> list[cl.CustomComparison]:
    comps = [
        first_name_comparison(use_aliases, hashed),
        last_name_comparison(use_aliases, hashed, tf_last_name),
        dob_comparison(hashed),
    ]
    # Optional fields only get a comparison when some source supplied them.
    if _has(records, "sex"):
        comps.append(sex_comparison())
    if _has(records, "postal_code") or _has(records, "community"):
        comps.append(location_comparison(use_aliases))
    return comps


@dataclass
class ProbabilisticResult:
    linker: Linker
    predictions: pd.DataFrame
    blocking_counts: list[dict]
    prior: float


def _prior_rules(hashed: bool) -> list[str]:
    """Strict rules used to estimate how often two random records match."""
    return [
        "l.first_name = r.first_name AND l.last_name = r.last_name AND l.dob = r.dob",
        "l.first_name_canon = r.first_name_canon AND l.last_name = r.last_name AND l.dob = r.dob",
    ]


def run_probabilistic(
    records: pd.DataFrame,
    cfg: ProbabilisticConfig,
    seed: int,
    use_aliases: bool = False,
    hashed: bool = False,
    min_probability: float = 0.01,
) -> ProbabilisticResult:
    """Train the model and score all blocked pairs.

    All sources are passed as one table and deduplicated together, which is
    the same as linking and deduplicating them: every pair of records, within
    or across sources, is a candidate.
    """
    records = records.copy()
    for col in ALIAS_COLUMNS:
        if col not in records.columns:
            records[col] = None
    blocking = [block_on(*fields) for fields in cfg.blocking_rules]
    settings = SettingsCreator(
        link_type="dedupe_only",
        unique_id_column_name="unique_id",
        comparisons=build_comparisons(records, use_aliases, hashed, cfg.term_frequency_last_name),
        blocking_rules_to_generate_predictions=blocking,
        retain_intermediate_calculation_columns=True,
        retain_matching_columns=True,
    )
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    db_api = DuckDBAPI(connection=con)
    _quiet_splink()
    counts = cumulative_comparisons_to_be_scored_from_blocking_rules_data(
        table_or_tables=records,
        blocking_rules=blocking,
        link_type="dedupe_only",
        db_api=db_api,
        unique_id_column_name="unique_id",
    )
    blocking_counts = [
        {"rule": str(r["blocking_rule"]), "new_pairs": int(r["row_count"])}
        for r in counts.to_dict("records")
    ]

    linker = Linker(records, settings, db_api)
    _quiet_splink()  # Splink resets its log level when a Linker is created
    linker.training.estimate_probability_two_random_records_match(
        _prior_rules(hashed), recall=cfg.prior_recall
    )
    linker.training.estimate_u_using_random_sampling(max_pairs=cfg.max_pairs_for_u, seed=seed)
    for fields in cfg.em_training_blocks:
        linker.training.estimate_parameters_using_expectation_maximisation(
            block_on(*fields), estimate_without_term_frequencies=True
        )
    preds = linker.inference.predict(threshold_match_probability=min_probability)
    df = preds.as_pandas_dataframe()
    df = df.sort_values(["unique_id_l", "unique_id_r"], ignore_index=True)
    prior = float(model_json(linker)["probability_two_random_records_match"])
    return ProbabilisticResult(
        linker=linker, predictions=df, blocking_counts=blocking_counts, prior=prior
    )


def links_at(predictions: pd.DataFrame, threshold: float) -> pd.DataFrame:
    keep = predictions["match_probability"] >= threshold
    return predictions.loc[keep, ["unique_id_l", "unique_id_r", "match_probability"]]


def model_json(linker: Linker) -> dict:
    """The trained model as Splink's own JSON settings (public API)."""
    return linker.misc.save_model_to_json()


def parameter_table(linker: Linker) -> pd.DataFrame:
    """m, u and match weight for every comparison level, for the run log and docs."""
    rows = []
    for comp in model_json(linker)["comparisons"]:
        for lvl in comp["comparison_levels"]:
            if lvl.get("is_null_level"):
                continue
            m, u = lvl.get("m_probability"), lvl.get("u_probability")
            weight = math.log2(m / u) if m and u else None
            rows.append(
                {
                    "comparison": comp["output_column_name"],
                    "level": lvl.get("label_for_charts", ""),
                    "m": None if m is None else round(m, 6),
                    "u": None if u is None else round(u, 6),
                    "match_weight": None if weight is None else round(weight, 3),
                }
            )
    return pd.DataFrame(rows)
