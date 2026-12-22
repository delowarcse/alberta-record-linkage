"""Web demo: upload two small CSV files and see which records match.

Everything happens in memory for the current browser session. Uploaded files
are never written to disk and nothing is kept after the session ends. Even
so, the public demo is meant for synthetic or de-identified data only.

Run locally with:  streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import streamlit as st

from linkage.config import SourceConfig
from linkage.evaluate import Metrics, cluster_metrics
from linkage.pipeline import link_in_memory

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
MAX_ROWS = 20_000
FIELDS = ["first_name", "last_name", "dob", "sex", "postal_code", "community"]
REQUIRED = {"first_name", "last_name", "dob"}
DATE_FORMATS = {
    "Detect automatically (day first)": None,
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "YYYYMMDD": "%Y%m%d",
}
# Column-name hints used to pre-select the mapping; the user can change any of them.
HINTS = {
    "first_name": ("first", "given", "fname", "forename"),
    "last_name": ("last", "surname", "lname", "family"),
    "dob": ("dob", "birth"),
    "sex": ("sex", "gender"),
    "postal_code": ("postal", "postcode", "zip"),
    "community": ("city", "community", "municipality", "town"),
}
NONE = "(not in this file)"

st.set_page_config(page_title="Record linkage demo", layout="wide")
st.title("Record linkage demo")
st.caption(
    "Privacy-by-design deterministic and probabilistic (Fellegi-Sunter, Splink) record "
    "linkage. Source: github.com/delowarcse/alberta-record-linkage"
)
st.info(
    "Files are processed in memory for this session only: nothing is saved or logged. "
    "Use synthetic or de-identified data on this public demo, never real personal information."
)


def _guess(columns: list[str], field: str) -> str:
    for col in columns:
        if any(h in col.lower() for h in HINTS[field]):
            return col
    return NONE


def _read(upload) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(upload.getvalue()), dtype=str, keep_default_na=False)
    return df.head(MAX_ROWS)


def _mapping_ui(label: str, df: pd.DataFrame, key: str) -> SourceConfig | None:
    cols = list(df.columns)
    st.markdown(f"**{label}**: {len(df):,} rows")
    id_default = next((c for c in cols if "id" in c.lower()), cols[0])
    id_col = st.selectbox("Record id column", cols, index=cols.index(id_default), key=f"{key}_id")
    mapping = {}
    for field in FIELDS:
        options = [NONE, *cols]
        guess = _guess(cols, field)
        choice = st.selectbox(
            field.replace("_", " ").capitalize() + (" (required)" if field in REQUIRED else ""),
            options,
            index=options.index(guess),
            key=f"{key}_{field}",
        )
        if choice != NONE:
            mapping[field] = choice
    fmt = st.selectbox("Date of birth format", list(DATE_FORMATS), key=f"{key}_fmt")
    sex_codes = st.text_input(
        "Sex codes, if numeric (for example 1=M,2=F)", value="", key=f"{key}_sexcodes"
    )
    missing = REQUIRED - set(mapping)
    if missing:
        st.warning(f"Map a column for: {', '.join(sorted(missing))}")
        return None
    if df[id_col].duplicated().any():
        st.warning(f"The id column '{id_col}' has duplicate values; pick a unique column.")
        return None
    sex_values = {}
    for part in filter(None, (p.strip() for p in sex_codes.split(","))):
        k, _, v = part.partition("=")
        if v.strip().upper() in ("M", "F", "X"):
            sex_values[k.strip()] = v.strip().upper()
    return SourceConfig(
        name=key,
        path=f"{key}.csv",
        id_column=id_col,
        columns=mapping,
        dob_format=DATE_FORMATS[fmt],
        sex_values=sex_values,
    )


with st.sidebar:
    st.header("1. Data")
    use_sample = st.radio(
        "Data", ["Synthetic sample", "Upload two CSV files"], label_visibility="collapsed"
    ).startswith("Synthetic")
    st.header("3. Method")
    method = st.radio(
        "Method",
        ["probabilistic", "deterministic"],
        format_func=lambda m: {
            "probabilistic": "Probabilistic (Splink)",
            "deterministic": "Deterministic rules",
        }[m],
    )
    threshold = st.slider(
        "Match probability threshold", 0.5, 0.99, 0.9, 0.01, disabled=method != "probabilistic"
    )

if use_sample:
    df_a = pd.read_csv(SAMPLE / "health_visits.csv", dtype=str, keep_default_na=False)
    df_b = pd.read_csv(SAMPLE / "housing_supports.csv", dtype=str, keep_default_na=False)
    names = ("health_visits", "housing_supports")
    st.write(
        "Two synthetic tables with different column names, date formats and sex codes. "
        "Every person and record is fake."
    )
else:
    c1, c2 = st.columns(2)
    up_a = c1.file_uploader("First CSV", type="csv")
    up_b = c2.file_uploader("Second CSV", type="csv")
    if not (up_a and up_b):
        st.stop()
    df_a, df_b = _read(up_a), _read(up_b)
    names = ("table_a", "table_b")

st.header("2. Map your columns")
left, right = st.columns(2)
with left:
    src_a = _mapping_ui(names[0], df_a, names[0])
with right:
    src_b = _mapping_ui(names[1], df_b, names[1])
if use_sample and src_b is not None:
    src_b.sex_values = {"1": "M", "2": "F"}

if not (src_a and src_b):
    st.stop()

if st.button("Link records", type="primary"):
    with st.spinner("Standardizing and linking..."):
        try:
            result = link_in_memory([(df_a, src_a), (df_b, src_b)], method, threshold)
        except ValueError as exc:
            st.error(str(exc))
            st.stop()
    recs, links, clusters = result.records, result.links, result.clusters
    cross = links[
        links["unique_id_l"].str.split("|").str[0] != links["unique_id_r"].str.split("|").str[0]
    ]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Records", f"{len(recs):,}")
    m2.metric("Linked pairs", f"{len(links):,}")
    m3.metric("Cross-table pairs", f"{len(cross):,}")
    m4.metric("Distinct people", f"{clusters['cluster_id'].nunique():,}")

    if use_sample:
        truth = pd.read_csv(SAMPLE / "ground_truth.csv", dtype=str, keep_default_na=False)
        truth = pd.DataFrame(
            {
                "unique_id": truth["source"] + "|" + truth["record_id"],
                "entity_id": truth["person_id"],
            }
        )
        m: Metrics = cluster_metrics(clusters, truth)
        st.success(
            f"Against the synthetic ground truth: precision {m.precision:.3f}, "
            f"recall {m.recall:.3f}, F1 {m.f1:.3f}."
        )

    st.subheader("Matched pairs, side by side (standardized values)")
    show = ["first_name", "last_name", "dob", "sex", "postal_code", "community"]
    r = recs.set_index("unique_id")[show]
    side = pd.concat(
        [
            links.reset_index(drop=True),
            r.reindex(links["unique_id_l"]).add_suffix(" (left)").reset_index(drop=True),
            r.reindex(links["unique_id_r"]).add_suffix(" (right)").reset_index(drop=True),
        ],
        axis=1,
    )
    if "match_probability" in side:
        side = side.sort_values("match_probability")
    st.dataframe(side, width="stretch", hide_index=True)
    st.download_button(
        "Download linked pairs (CSV)",
        links.to_csv(index=False).encode("utf-8"),
        file_name="linked_pairs.csv",
        mime="text/csv",
    )
