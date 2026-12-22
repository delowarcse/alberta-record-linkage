"""HTML linkage quality report built from a finished, evaluated run.

The report is one self-contained HTML file. Charts are Vega-Lite specs drawn
by vega-embed from a CDN; every chart also has a table with the same numbers,
so the report is still complete when opened offline or printed.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd

from linkage.config import Config
from linkage.pipeline import PROBABILISTIC_METHODS, read_run_log

# Categorical slots in fixed order (validated adjacent palette): a method keeps
# its colour in every chart, whichever methods a run includes.
METHOD_COLORS = {
    "deterministic": "#257de0",
    "probabilistic": "#f47230",
    "probabilistic_extraction": "#00b894",
    "probabilistic_hmac": "#f2a600",
}
METHOD_LABELS = {
    "deterministic": "Deterministic rules",
    "probabilistic": "Probabilistic",
    "probabilistic_extraction": "Probabilistic + extraction",
    "probabilistic_hmac": "Probabilistic, hashed (HMAC)",
}
MATCH_COLOR, NONMATCH_COLOR = "#257de0", "#9c9c9c"

_AXIS = {
    "gridColor": "#ececec",
    "domainColor": "#c8c8c8",
    "tickColor": "#c8c8c8",
    "labelColor": "#666666",
    "titleColor": "#666666",
    "labelFontSize": 11,
    "titleFontSize": 11,
    "titleFontWeight": "normal",
}
_CONFIG = {
    "axis": _AXIS,
    "view": {"stroke": None},
    "background": "#ffffff",
    "legend": {"labelColor": "#191919", "titleColor": "#666666", "orient": "top"},
    "font": "system-ui, -apple-system, Segoe UI, sans-serif",
}


def _method_scale(methods: list[str]) -> dict:
    return {
        "domain": [METHOD_LABELS[m] for m in methods],
        "range": [METHOD_COLORS[m] for m in methods],
    }


def _table(df: pd.DataFrame, pct: tuple[str, ...] = ()) -> str:
    def fmt(col, v):
        if pd.isna(v):
            return ""
        if col in pct and isinstance(v, (int, float)):
            return f"{v:.4f}"
        if isinstance(v, float):
            return f"{v:,.4g}" if abs(v) < 1000 else f"{v:,.0f}"
        if isinstance(v, int):
            return f"{v:,}"
        return html.escape(str(v))

    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = "".join(
        "<tr>"
        + "".join(f"<td>{fmt(c, v)}</td>" for c, v in zip(df.columns, r, strict=True))
        + "</tr>"
        for r in df.itertuples(index=False)
    )
    return (
        f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
    )


def _threshold_spec(curves: pd.DataFrame, methods: list[str]) -> dict:
    data = curves.assign(method=curves["method"].map(METHOD_LABELS)).melt(
        id_vars=["method", "threshold"], value_vars=["precision", "recall"], var_name="measure"
    )
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "data": {"values": data.to_dict("records")},
        "facet": {
            "column": {
                "field": "measure",
                "type": "nominal",
                "title": None,
                "header": {"labelFontSize": 13, "labelColor": "#191919"},
            }
        },
        "spec": {
            "width": 300,
            "height": 220,
            "layer": [
                {
                    "mark": {"type": "line", "strokeWidth": 2},
                    "encoding": {
                        "x": {
                            "field": "threshold",
                            "type": "quantitative",
                            "title": "Match probability threshold",
                            "scale": {"domain": [0, 1]},
                        },
                        "y": {
                            "field": "value",
                            "type": "quantitative",
                            "title": None,
                            "scale": {"zero": False},
                        },
                        "color": {
                            "field": "method",
                            "type": "nominal",
                            "title": "Method",
                            "scale": _method_scale(methods),
                        },
                    },
                },
                {
                    "mark": {
                        "type": "point",
                        "filled": True,
                        "size": 64,
                        "stroke": "#ffffff",
                        "strokeWidth": 2,
                    },
                    "encoding": {
                        "x": {"field": "threshold", "type": "quantitative"},
                        "y": {"field": "value", "type": "quantitative"},
                        "color": {
                            "field": "method",
                            "type": "nominal",
                            "scale": _method_scale(methods),
                            "title": "Method",
                        },
                        "tooltip": [
                            {"field": "method"},
                            {"field": "measure"},
                            {"field": "threshold"},
                            {"field": "value", "format": ".4f"},
                        ],
                    },
                },
            ],
        },
        "config": _CONFIG,
    }


def _weight_hist_spec(preds: pd.DataFrame, truth_ids: pd.Series | None) -> dict:
    df = preds[["unique_id_l", "unique_id_r", "match_weight"]].copy()
    if truth_ids is not None:
        same = df["unique_id_l"].map(truth_ids) == df["unique_id_r"].map(truth_ids)
        df["label"] = same.map({True: "True match", False: "Non-match"})
        domain, colors = ["True match", "Non-match"], [MATCH_COLOR, NONMATCH_COLOR]
    else:
        df["label"] = "Scored pair"
        domain, colors = ["Scored pair"], [MATCH_COLOR]
    df["bin_start"] = (df["match_weight"] // 2) * 2
    counts = df.groupby(["bin_start", "label"]).size().reset_index(name="pairs")
    counts["bin_end"] = counts["bin_start"] + 2
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "data": {"values": counts.to_dict("records")},
        "width": 640,
        "height": 220,
        "mark": {"type": "bar", "stroke": "#ffffff", "strokeWidth": 2},
        "encoding": {
            "x": {
                "field": "bin_start",
                "type": "quantitative",
                "bin": {"binned": True, "step": 2},
                "title": "Match weight (log2 Bayes factor), 2-unit bins",
            },
            "x2": {"field": "bin_end"},
            # Symlog keeps small non-match counts visible next to large match bins.
            "y": {
                "field": "pairs",
                "type": "quantitative",
                "stack": True,
                "title": "Pairs (symlog scale)",
                "scale": {"type": "symlog"},
            },
            "color": {
                "field": "label",
                "type": "nominal",
                "title": None,
                "scale": {"domain": domain, "range": colors},
            },
            "tooltip": [
                {"field": "label"},
                {"field": "bin_start", "title": "weight from"},
                {"field": "bin_end", "title": "weight to"},
                {"field": "pairs", "format": ","},
            ],
        },
        "config": _CONFIG,
    }


def _subgroup_spec(sg: pd.DataFrame, methods: list[str]) -> dict:
    data = sg.assign(method=sg["method"].map(METHOD_LABELS))
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v5.json",
        "data": {
            "values": data[["method", "subgroup", "recall", "precision", "records"]].to_dict(
                "records"
            )
        },
        "width": 520,
        "height": {"step": 22},
        "mark": {
            "type": "point",
            "filled": True,
            "size": 80,
            "stroke": "#ffffff",
            "strokeWidth": 2,
            "opacity": 1,
        },
        "encoding": {
            "y": {"field": "subgroup", "type": "nominal", "title": None, "sort": None},
            "x": {
                "field": "recall",
                "type": "quantitative",
                "title": "Recall",
                "scale": {"domain": [0, 1]},
            },
            "color": {
                "field": "method",
                "type": "nominal",
                "title": "Method",
                "scale": _method_scale(methods),
            },
            "tooltip": [
                {"field": "method"},
                {"field": "subgroup"},
                {"field": "recall", "format": ".4f"},
                {"field": "precision", "format": ".4f"},
                {"field": "records", "format": ","},
            ],
        },
        "config": _CONFIG,
    }


def build(cfg: Config, out_path: Path | None = None) -> Path:
    out = Path(cfg.output_dir)
    log = read_run_log(out)
    ev = log.get("evaluation")
    methods = list(log["methods"])
    prob_methods = [m for m in methods if m in PROBABILISTIC_METHODS]
    charts: dict[str, dict] = {}
    sections: list[str] = []

    # Summary
    rows = []
    for m in methods:
        info = log["methods"][m]
        row = {
            "Method": METHOD_LABELS[m],
            "Links": info["links"],
            "Persons found": info["clusters"],
            "Seconds": info["seconds"],
        }
        if ev:
            mm = ev["methods"][m]
            row.update(
                {
                    "Precision": mm["precision"],
                    "Recall": mm["recall"],
                    "F1": mm["f1"],
                    "False match rate": mm["false_match_rate"],
                    "Missed match rate": mm["missed_match_rate"],
                    "People recovered exactly": mm["entities"]["exact_recovery_rate"],
                }
            )
        rows.append(row)
    summary = pd.DataFrame(rows)
    intro = (
        f"<p>{sum(v['records'] for v in log['inputs'].values()):,} records from "
        f"{len(log['inputs'])} sources. Primary method: "
        f"<b>{METHOD_LABELS[log['primary_method']]}</b>, threshold "
        f"{cfg.probabilistic.threshold}. Seed {log['seed']}.</p>"
    )
    if ev:
        intro += (
            "<p>Pairwise metrics are computed on the final person clusters, so transitive "
            "links count. Precision = linked pairs that are true / all linked pairs; recall "
            "= true pairs linked / all true pairs.</p>"
        )
    else:
        intro += (
            "<p>No ground truth was evaluated; run <code>linkage evaluate</code> "
            "to add metrics.</p>"
        )
    pct = (
        "Precision",
        "Recall",
        "F1",
        "False match rate",
        "Missed match rate",
        "People recovered exactly",
    )
    sections.append(f"<h2>Summary</h2>{intro}{_table(summary, pct)}")

    # Threshold trade-off
    if ev and prob_methods:
        curves = pd.concat(
            [
                pd.read_csv(out / f"threshold_curve_{m}.csv")
                for m in prob_methods
                if (out / f"threshold_curve_{m}.csv").exists()
            ],
            ignore_index=True,
        )
        charts["threshold"] = _threshold_spec(curves, prob_methods)
        best = ", ".join(
            f"{METHOD_LABELS[m]} {ev['methods'][m]['best_f1_threshold']}" for m in prob_methods
        )
        tbl = curves[["method", "threshold", "precision", "recall", "f1", "predicted_pairs"]]
        sections.append(
            "<h2>Threshold trade-off</h2><p>Pairwise precision and recall of scored pairs "
            "before clustering, at each match probability threshold. Recall counts true pairs "
            f"that blocking never compared. Threshold with the best F1: {best}. Choose the "
            "threshold for the use case (false links can be worse than missed ones), not only "
            "by F1.</p><div id='threshold'></div>"
            "<details><summary>Table</summary>"
            f"{_table(tbl, ('precision', 'recall', 'f1'))}</details>"
        )

    # Match weight distribution
    primary = log["primary_method"]
    pred_path = out / f"predictions_{primary}.csv"
    if pred_path.exists():
        preds = pd.read_csv(pred_path, dtype={"unique_id_l": str, "unique_id_r": str})
        truth_ids = None
        if cfg.truth and Path(cfg.truth.path).exists():
            from linkage.evaluate import load_truth

            truth_ids = load_truth(cfg.truth).set_index("unique_id")["entity_id"]
        charts["weights"] = _weight_hist_spec(preds, truth_ids)
        sections.append(
            f"<h2>Match weight distribution ({METHOD_LABELS[primary]})</h2><p>Scored pairs by "
            "total match weight (pairs below match probability 0.01 are not kept). "
            "A clear valley between non-matches (left) and "
            "matches (right) means the threshold is not critical; overlap marks pairs that "
            "need clerical review.</p><div id='weights'></div>"
        )

    # Subgroups
    sg_path = out / "subgroup_metrics.csv"
    if ev and sg_path.exists():
        sg = pd.read_csv(sg_path)
        charts["subgroups"] = _subgroup_spec(sg, methods)
        wide = sg.pivot_table(index="subgroup", columns="method", values="recall", sort=False)
        wide = wide.rename(columns=METHOD_LABELS).reset_index()
        counts = sg.drop_duplicates("subgroup").set_index("subgroup")["records"]
        wide.insert(1, "records", wide["subgroup"].map(counts))
        sections.append(
            "<h2>Quality by subgroup</h2><p>Recall for pairs that involve at least one record "
            "with each injected error. Averages hide these: a method can look excellent "
            "overall and still miss most people who changed their surname.</p>"
            "<div id='subgroups'></div>"
            f"<details><summary>Recall table</summary>{_table(wide, tuple(wide.columns[2:]))}"
            "</details>"
        )

    # Extraction
    if ev and ev.get("extraction"):
        ex = pd.DataFrame(ev["extraction"])
        info = log.get("extraction", {})
        sections.append(
            f"<h2>Free-text extraction</h2><p>Backend: <b>{html.escape(info.get('backend', ''))}"
            f"</b>; {info.get('notes_processed', 0):,} notes. Scored against the facts each "
            "synthetic note states. Extra first-name aliases are often the correctly spelled "
            "own first name taken from a surname note, which ground truth does not label.</p>"
            + _table(ex, ("precision", "recall"))
        )

    # Splink model charts
    for m in prob_methods:
        for kind, title in (
            ("match_weights", "Model match weights"),
            ("waterfall", "Waterfall for sample pairs"),
        ):
            p = out / "charts" / f"{m}_{kind}.json"
            if p.exists():
                key = f"{m}_{kind}"
                charts[key] = json.loads(p.read_text("utf-8"))
                sections.append(f"<h3>{title}: {METHOD_LABELS[m]}</h3><div id='{key}'></div>")
        params = pd.read_csv(out / f"parameters_{m}.csv")
        sections.append(
            f"<details><summary>m, u and match weights: {METHOD_LABELS[m]}</summary>"
            f"{_table(params)}</details>"
        )

    # Deterministic rules and blocking
    rt = out / "rule_table.csv"
    if rt.exists():
        rules = pd.read_csv(rt)
        by_rule = log["methods"].get("deterministic", {}).get("links_by_rule", {})
        rules["links"] = rules["rule"].map(by_rule).fillna(0).astype(int)
        sections.append(
            "<h2>Deterministic rule tiers</h2><p>Each pair is credited to the first rule "
            "that finds it.</p>" + _table(rules)
        )
    for m in prob_methods:
        bl = pd.DataFrame(log["methods"][m]["blocking"])
        sections.append(
            f"<details><summary>Blocking: pairs generated per rule ({METHOD_LABELS[m]})"
            f"</summary>{_table(bl)}</details>"
        )

    # Inputs
    q = pd.DataFrame(
        [
            {"source": s, "records": v["records"], **v["completeness"]}
            for s, v in log["inputs"].items()
        ]
    )
    sections.append(
        "<h2>Input completeness</h2><p>Share of records with a usable value after "
        "standardization.</p>" + _table(q, tuple(q.columns[2:]))
    )
    sample = out / "clerical_review_sample.csv"
    if sample.exists():
        n = len(pd.read_csv(sample))
        sections.append(
            f"<h2>Clerical review</h2><p>{n} uncertain pairs (match probability "
            f"{cfg.evaluation.clerical_band[0]} to {cfg.evaluation.clerical_band[1]}) are in "
            "<code>clerical_review_sample.csv</code> with both records side by side and an "
            "empty reviewer_decision column. The file contains identifiers: keep it inside "
            "the linkage unit.</p>"
        )

    v = log["versions"]
    footer = (
        f"Generated by alberta-record-linkage {v['alberta-record-linkage']} "
        f"(Splink {v.get('splink')}, DuckDB {v.get('duckdb')}, Python {v['python']}), "
        f"run started {log['started_utc']}"
        + (f", commit {log['git_commit']}" if log.get("git_commit") else "")
        + ". Synthetic data only. Charts need an internet connection to load the Vega "
        "libraries; every number is also in a table."
    )
    page = _PAGE.format(
        title=html.escape(f"Linkage quality report: {log['run_name']}"),
        body="\n".join(sections),
        footer=html.escape(footer),
        charts=json.dumps(charts),
    )
    path = out_path or out / "report.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return path


_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/vega@5"></script>
<script src="https://cdn.jsdelivr.net/npm/vega-lite@5"></script>
<script src="https://cdn.jsdelivr.net/npm/vega-embed@6"></script>
<style>
:root {{ color-scheme: light; --text: #191919; --muted: #666666; --line: #e4e4e4; }}
body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--text);
       max-width: 1040px; margin: 2rem auto; padding: 0 1.25rem; line-height: 1.5;
       background: #ffffff; }}
h1 {{ font-size: 1.6rem; margin-bottom: .25rem; }}
h2 {{ font-size: 1.2rem; margin-top: 2.25rem; border-bottom: 1px solid var(--line);
     padding-bottom: .3rem; }}
h3 {{ font-size: 1rem; margin-top: 1.5rem; }}
p {{ max-width: 75ch; }}
.tbl {{ overflow-x: auto; }}
table {{ border-collapse: collapse; font-size: .85rem; margin: .5rem 0 1rem; }}
th, td {{ padding: .3rem .6rem; border-bottom: 1px solid var(--line); text-align: right; }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ color: var(--muted); font-weight: 600; }}
tbody tr:hover {{ background: #f6f6f6; }}
details {{ margin: .5rem 0; }} summary {{ cursor: pointer; color: var(--muted); }}
footer {{ margin-top: 3rem; color: var(--muted); font-size: .8rem; }}
code {{ background: #f3f3f3; padding: 0 .25rem; border-radius: 3px; }}
</style></head>
<body>
<h1>{title}</h1>
{body}
<footer>{footer}</footer>
<script>
const charts = {charts};
for (const [id, spec] of Object.entries(charts)) {{
  const el = document.getElementById(id);
  if (el && window.vegaEmbed) vegaEmbed(el, spec, {{actions: false}}).catch(console.error);
}}
</script>
</body></html>
"""
