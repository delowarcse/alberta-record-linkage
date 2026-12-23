"""End-to-end run: load, separate, standardize, extract, link, cluster, write.

Outputs in ``output_dir`` (see docs/data-dictionary.md for every column):

- master_person_index.csv: person_key, source_dataset, record_id (no identifiers)
- linked_content/<source>.csv: each source's content columns plus person_key
- links_<method>.csv and clusters_<method>.csv for every method
- predictions_<method>.csv: scored pairs for probabilistic methods
- model_<method>.json and parameters_<method>.csv: the trained Splink model
- clerical_review_sample.csv: uncertain pairs for human review
- charts/*.json: Vega-Lite specs used by the HTML report
- run_log.json: config, versions, data quality, timings, model parameters,
  and (after ``linkage evaluate``) metrics
"""

from __future__ import annotations

import json
import platform
import subprocess
import time
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from linkage import __version__, cluster, deterministic, evaluate, extraction, privacy
from linkage import probabilistic as prob
from linkage.config import Config, DeterministicConfig, ProbabilisticConfig, SourceConfig
from linkage.io import read_source
from linkage.standardize import NicknameMap, quality_summary, standardize

PROBABILISTIC_METHODS = ("probabilistic", "probabilistic_extraction", "probabilistic_hmac")


@dataclass
class LoadedData:
    records: pd.DataFrame  # standardized identifiers, all sources
    notes: pd.Series  # free text by unique_id (identifier side only)
    content: dict[str, pd.DataFrame]  # per source, keyed by record_id
    quality: dict[str, dict]


@dataclass
class RunResult:
    output_dir: Path
    run_log: dict
    clusters: dict[str, pd.DataFrame] = field(default_factory=dict)
    predictions: dict[str, pd.DataFrame] = field(default_factory=dict)


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5
        )
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _versions() -> dict:
    out = {"alberta-record-linkage": __version__, "python": platform.python_version()}
    for pkg in ("splink", "duckdb", "pandas"):
        try:
            out[pkg] = version(pkg)
        except Exception:  # pragma: no cover
            out[pkg] = None
    return out


def load(cfg: Config) -> LoadedData:
    nick = (
        NicknameMap.from_csv(cfg.standardize.nickname_file)
        if cfg.standardize.nickname_file
        else NicknameMap.builtin()
    )
    frames, notes, content, quality = [], [], {}, {}
    for src in cfg.sources:
        raw = read_source(src)
        # Separation principle: identifiers and content part ways here.
        ids, cont = privacy.split_identifiers(raw, src)
        std = standardize(ids, src, cfg.standardize, nick)
        frames.append(std)
        content[src.name] = cont.rename(columns={src.id_column: "record_id"})
        quality[src.name] = {"records": len(std), "completeness": quality_summary(std)}
        if "notes" in src.columns:
            notes.append(pd.Series(ids[src.columns["notes"]].to_numpy(), index=std["unique_id"]))
    records = pd.concat(frames, ignore_index=True)
    note_series = pd.concat(notes) if notes else pd.Series(dtype=object)
    return LoadedData(records=records, notes=note_series, content=content, quality=quality)


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def _sample_waterfall_pairs(preds: pd.DataFrame, targets=(0.99, 0.9, 0.5, 0.2)) -> list[dict]:
    """A few pairs spread across the probability range, for waterfall charts."""
    picks = []
    for t in targets:
        if preds.empty:
            break
        i = (preds["match_probability"] - t).abs().idxmin()
        picks.append(preds.loc[i].to_dict())
    # JSON-safe values for Splink's chart code.
    return [{k: (None if pd.isna(v) else v) for k, v in p.items()} for p in picks]


def run(cfg: Config, log=print) -> RunResult:
    started = time.perf_counter()
    out = Path(cfg.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "charts").mkdir(exist_ok=True)

    log(f"Loading {len(cfg.sources)} source(s)")
    data = load(cfg)
    records = data.records
    log(f"  {len(records):,} records standardized")

    run_log: dict = {
        "run_name": cfg.run_name,
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "versions": _versions(),
        "config": json.loads(cfg.model_dump_json()),
        "seed": cfg.seed,
        "inputs": data.quality,
        "methods": {},
    }

    needs_extraction = "probabilistic_extraction" in cfg.methods
    if needs_extraction:
        t0 = time.perf_counter()
        extractor = extraction.get_extractor(cfg.extraction, cache_dir=out)
        log(
            f"Extracting from {data.notes.notna().sum():,} notes "
            f"with the '{extractor.name}' backend"
        )
        extracted = extraction.extract_notes(data.notes, extractor, cfg.extraction.max_notes)
        with_alias = extraction.add_alias_columns(records, extracted)
        run_log["extraction"] = {
            "backend": extractor.name,
            "notes_processed": int(len(extracted)),
            "records_with_first_name_alias": int(with_alias["first_name_alias"].notna().sum()),
            "records_with_last_name_alias": int(with_alias["last_name_alias"].notna().sum()),
            "records_with_previous_community": int(with_alias["prev_community"].notna().sum()),
            "seconds": round(time.perf_counter() - t0, 2),
        }
        if isinstance(extractor, extraction.ClaudeExtractor):
            run_log["extraction"]["model"] = extractor.model
            run_log["extraction"]["spent_usd_for_this_cache"] = round(extractor.spent_usd, 4)
            run_log["extraction"]["notes_over_budget"] = extractor.notes_over_budget
            if extractor.notes_over_budget:
                log(f"{extractor.notes_over_budget:,} notes went over the spending cap "
                    "and were read by the offline rules")  # fmt: skip
    else:
        with_alias = None

    result = RunResult(output_dir=out, run_log=run_log)
    ids = records["unique_id"]
    for method in cfg.methods:
        t0 = time.perf_counter()
        info: dict = {}
        log(f"Running {method}")
        if method == "deterministic":
            links = deterministic.link_deterministic(records, cfg.deterministic.rules)
            info["links_by_rule"] = links["rule"].value_counts().sort_index().to_dict()
            _write_csv(deterministic.rule_table(cfg.deterministic.rules), out / "rule_table.csv")
        else:
            if method == "probabilistic_extraction":
                frame, aliases, hashed = with_alias, True, False
            elif method == "probabilistic_hmac":
                key, is_demo = privacy.get_hmac_key(cfg.privacy)
                if is_demo:
                    log("  WARNING: using the built-in demo key. Never do this with real data.")
                frame, aliases, hashed = privacy.hash_records(records, key), False, True
                info["demo_key"] = is_demo
            else:
                frame, aliases, hashed = records, False, False
            low = min([*cfg.evaluation.thresholds, cfg.probabilistic.threshold, 0.01])
            res = prob.run_probabilistic(
                frame, cfg.probabilistic, cfg.seed, aliases, hashed, min_probability=low
            )
            preds = res.predictions
            links = prob.links_at(preds, cfg.probabilistic.threshold)
            keep = ["unique_id_l", "unique_id_r", "match_weight", "match_probability"]
            _write_csv(preds[keep], out / f"predictions_{method}.csv")
            params = prob.parameter_table(res.linker)
            _write_csv(params, out / f"parameters_{method}.csv")
            (out / f"model_{method}.json").write_text(
                json.dumps(prob.model_json(res.linker), indent=2), encoding="utf-8"
            )
            info.update(
                {
                    "threshold": cfg.probabilistic.threshold,
                    "prior_probability_two_random_records_match": res.prior,
                    "blocking": res.blocking_counts,
                    "scored_pairs_above_min_probability": int(len(preds)),
                    "parameters": params.to_dict("records"),
                }
            )
            _save_charts(res, method, out, hashed)
            result.predictions[method] = preds[keep]
            if method == cfg.primary_method and not hashed:
                sample = evaluate.clerical_sample(
                    preds,
                    with_alias if aliases else records,
                    cfg.evaluation.clerical_band,
                    cfg.evaluation.clerical_sample_size,
                    cfg.seed,
                )
                _write_csv(sample, out / "clerical_review_sample.csv")
        links = add_confidence(links, cfg)
        info["links_by_confidence"] = links["confidence"].value_counts().sort_index().to_dict()
        clusters = cluster.connected_components(ids, links)
        _write_csv(links, out / f"links_{method}.csv")
        _write_csv(clusters, out / f"clusters_{method}.csv")
        result.clusters[method] = clusters
        info["links"] = int(len(links))
        info["clusters"] = int(clusters["cluster_id"].nunique())
        info["seconds"] = round(time.perf_counter() - t0, 2)
        run_log["methods"][method] = info
        log(f"  {info['links']:,} links, {info['clusters']:,} persons, {info['seconds']} s")

    # The master person index and linked content carry no identifiers.
    mpi = cluster.master_person_index(result.clusters[cfg.primary_method])
    _write_csv(mpi, out / "master_person_index.csv")
    for name, cont in data.content.items():
        keyed = mpi[mpi["source_dataset"] == name][["record_id", "person_key"]]
        _write_csv(
            keyed.merge(cont, on="record_id", how="right"), out / "linked_content" / f"{name}.csv"
        )

    run_log["primary_method"] = cfg.primary_method
    run_log["total_seconds"] = round(time.perf_counter() - started, 2)
    write_run_log(out, run_log)
    log(f"Done in {run_log['total_seconds']} s. Outputs in {out}")
    return result


def confidence_level(probability: float) -> str:
    """Confidence band of a probabilistic link (see docs/linkage-methods.md)."""
    if probability >= 0.99:
        return "high"
    if probability >= 0.9:
        return "medium"
    return "low"


def add_confidence(links: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Label every link high, medium or low so users can act on the weaker ones."""
    out = links.copy()
    if "rule" in out.columns:
        by_rule = {r.name: r.confidence for r in cfg.deterministic.rules}
        out["confidence"] = out["rule"].map(by_rule)
    else:
        out["confidence"] = out["match_probability"].map(confidence_level)
    return out


def _save_charts(res: prob.ProbabilisticResult, method: str, out: Path, hashed: bool) -> None:
    charts = out / "charts"
    warnings.filterwarnings("ignore", category=UserWarning, module="altair")
    try:
        mw = res.linker.visualisations.match_weights_chart()
        (charts / f"{method}_match_weights.json").write_text(json.dumps(mw.to_dict()), "utf-8")
        pairs = _sample_waterfall_pairs(res.predictions)
        if pairs and not hashed:
            wf = res.linker.visualisations.waterfall_chart(pairs, filter_nulls=False)
            (charts / f"{method}_waterfall.json").write_text(json.dumps(wf.to_dict()), "utf-8")
    except Exception as exc:  # charts are a nice-to-have; never fail a run over them
        (charts / f"{method}_chart_error.txt").write_text(str(exc), "utf-8")


def write_run_log(out: Path, run_log: dict) -> None:
    (out / "run_log.json").write_text(json.dumps(run_log, indent=2, default=str), "utf-8")


def read_run_log(out: Path) -> dict:
    p = out / "run_log.json"
    if not p.exists():
        raise FileNotFoundError(f"No run_log.json in {out}. Run `linkage run` first.")
    return json.loads(p.read_text("utf-8"))


def evaluate_run(cfg: Config, log=print) -> dict:
    """Score every method in a finished run against ground truth."""
    if cfg.truth is None:
        raise ValueError("Evaluation needs a 'truth' section in the config.")
    out = Path(cfg.output_dir)
    run_log = read_run_log(out)
    truth = evaluate.load_truth(cfg.truth)
    # Score only records that took part in this run: a truth file covering more
    # sources would otherwise inflate the number of true pairs and understate recall.
    first = next(iter(run_log["methods"]))
    run_ids = pd.read_csv(out / f"clusters_{first}.csv", dtype=str, usecols=["unique_id"])
    truth = truth[truth["unique_id"].isin(run_ids["unique_id"])]
    if truth.empty:
        raise ValueError(
            "No record in the ground truth file matches a record in this run. Check that "
            "truth.source_column holds the source names used in the config."
        )
    metrics: dict = {"methods": {}, "records_with_truth": int(len(truth))}
    subgroup_frames = []
    for method in run_log["methods"]:
        clusters = pd.read_csv(out / f"clusters_{method}.csv", dtype=str)
        m = evaluate.cluster_metrics(clusters, truth).as_dict()
        m["entities"] = evaluate.entity_summary(clusters, truth)
        sg = evaluate.subgroup_metrics(clusters, truth, cfg.evaluation.subgroup_flags)
        sg.insert(0, "method", method)
        subgroup_frames.append(sg)
        pred_path = out / f"predictions_{method}.csv"
        if method in PROBABILISTIC_METHODS and pred_path.exists():
            preds = pd.read_csv(pred_path, dtype={"unique_id_l": str, "unique_id_r": str})
            curve = evaluate.threshold_curve(preds, truth, cfg.evaluation.thresholds)
            curve.insert(0, "method", method)
            _write_csv(curve, out / f"threshold_curve_{method}.csv")
            m["best_f1_threshold"] = evaluate.best_threshold(curve)
            m["pairwise_at_threshold"] = curve.set_index("threshold").to_dict("index")
        metrics["methods"][method] = m
        log(
            f"{method:26s} precision {m['precision']:.4f}  "
            f"recall {m['recall']:.4f}  f1 {m['f1']:.4f}"
        )
    _write_csv(pd.concat(subgroup_frames, ignore_index=True), out / "subgroup_metrics.csv")

    if "probabilistic_extraction" in run_log["methods"]:
        data = load(cfg)
        extractor = extraction.get_extractor(cfg.extraction, cache_dir=out)
        extracted = extraction.extract_notes(data.notes, extractor, cfg.extraction.max_notes)
        recs = extraction.add_alias_columns(data.records, extracted)
        scores = extraction.score_extraction(
            recs, cfg.truth.path, cfg.truth.source_column, cfg.truth.id_column
        )
        if scores is not None:
            _write_csv(scores, out / "extraction_scores.csv")
            metrics["extraction"] = scores.to_dict("records")

    metrics["evaluated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_log["evaluation"] = metrics
    write_run_log(out, run_log)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str), "utf-8")
    return metrics


@dataclass
class InMemoryResult:
    records: pd.DataFrame
    links: pd.DataFrame
    clusters: pd.DataFrame


def link_in_memory(
    tables: list[tuple[pd.DataFrame, SourceConfig]],
    method: str = "probabilistic",
    threshold: float = 0.9,
    seed: int = 42,
) -> InMemoryResult:
    """Link DataFrames already in memory, writing nothing to disk.

    Used by the web demo and handy in notebooks. ``method`` is "deterministic"
    or "probabilistic". Small inputs can leave the probabilistic model with
    too few pairs to train; the error says so and suggests the rules instead.
    """
    frames = []
    for df, src in tables:
        df = df.astype(object).where(df.notna(), None)
        ids, _ = privacy.split_identifiers(df, src)
        frames.append(standardize(ids, src))
    records = pd.concat(frames, ignore_index=True)
    if method == "deterministic":
        links = deterministic.link_deterministic(records, DeterministicConfig().rules)
    elif method == "probabilistic":
        try:
            res = prob.run_probabilistic(records, ProbabilisticConfig(threshold=threshold), seed)
        except Exception as exc:
            raise ValueError(
                "The probabilistic model could not be trained on this data, usually because "
                "there are too few records or too few likely matches. Try the deterministic "
                f"rules instead. Details: {exc}"
            ) from exc
        links = prob.links_at(res.predictions, threshold)
    else:
        raise ValueError(f"Unknown method '{method}'; use 'deterministic' or 'probabilistic'.")
    clusters = cluster.connected_components(records["unique_id"], links)
    return InMemoryResult(records=records, links=links, clusters=clusters)
