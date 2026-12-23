"""Extract linkage evidence from free-text case notes.

Case workers write things like "goes by Sunny", "nee Okafor" or "moved from
Red Deer in 2023" that no structured field holds. Turning those into alias
fields lets the probabilistic model match a record that uses a preferred
name or a former surname to the same person's records elsewhere.

Two interchangeable backends sit behind one interface:

- ``rules`` (default): regular expressions for common phrasings. Runs offline,
  needs no key, and is fully deterministic.
- ``anthropic``: Claude reads each note and returns structured fields. This
  sends note text to an external API, so it is opt-in and must never be used
  on real personal data without a privacy impact assessment and an agreement
  that permits it. Results are cached by note hash so reruns cost nothing.

Notes are identifiers, not content: they stay on the linkage side of the
separation principle and are never written to any output.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Protocol

import pandas as pd
from pydantic import BaseModel, Field

from linkage.config import ExtractionConfig
from linkage.standardize import clean_community, clean_name


class Extraction(BaseModel):
    """What a note says about the person's other names and places."""

    alias_first_names: list[str] = Field(
        default_factory=list,
        description="Other first names the client uses or is legally known by.",
    )
    alias_last_names: list[str] = Field(
        default_factory=list,
        description="Former, maiden, married or new surnames of the client.",
    )
    previous_communities: list[str] = Field(
        default_factory=list, description="Towns or cities the client previously lived in."
    )
    dates: list[str] = Field(
        default_factory=list, description="Any dates mentioned, in YYYY-MM-DD format."
    )


class Extractor(Protocol):
    name: str

    def extract(self, text: str) -> Extraction: ...


# --------------------------------------------------------------------------
# Rule-based backend
# --------------------------------------------------------------------------

_NAME = r"([A-Z][a-z]+(?:[-'][A-Z][a-z]+)?)"
# Up to three capitalised words; a period is only allowed in St./Ft./Mt. so a
# match cannot run on into the next sentence.
_PLACE = r"((?:(?:St|Ft|Mt)\. )?[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+){0,2})"

# The trigger phrase is matched case-insensitively with (?i:...), the captured
# name is not: requiring a capital letter keeps "goes by bus" from becoming a
# name.
_FIRST_PATTERNS = [
    rf"(?i:goes by) {_NAME}",
    rf"(?i:prefers to be called) {_NAME}",
    rf"(?i:friends call) (?:her|him|them) {_NAME}",
    rf"(?<![Pp]reviously )(?i:known as) {_NAME}(?! [A-Z])",
    rf"(?i:legal first name is) {_NAME}",
    rf"(?i:ID shows first name) {_NAME}",
    rf"(?i:name on health card:) {_NAME} {_NAME}",
]
_LAST_PATTERNS = [
    rf"(?i:married name) {_NAME}",
    rf"(?i:surname changed to) {_NAME}",
    rf"(?i:has used the surname) {_NAME}",
    rf"(?i:nee|n\u00e9e) {_NAME}",
    rf"(?i:maiden name) {_NAME}",
    rf"(?i:formerly) {_NAME} {_NAME}",
    rf"(?i:previously known as) {_NAME} {_NAME}",
]
_PLACE_PATTERNS = [
    rf"(?i:moved from) {_PLACE}",
    rf"(?i:previously lived in) {_PLACE}",
    rf"(?i:relocated from) {_PLACE}",
]
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


class RuleBasedExtractor:
    name = "rules"

    def __init__(self):
        self._first = [re.compile(p) for p in _FIRST_PATTERNS]
        self._last = [re.compile(p) for p in _LAST_PATTERNS]
        self._place = [re.compile(p) for p in _PLACE_PATTERNS]

    def extract(self, text: str) -> Extraction:
        out = Extraction()
        if not text:
            return out
        for pat in self._first:
            for m in pat.finditer(text):
                out.alias_first_names.append(m.group(1))
        for pat in self._last:
            for m in pat.finditer(text):
                # Two-name patterns ("formerly Ann Smith") give first and last.
                if m.lastindex == 2:
                    out.alias_first_names.append(m.group(1))
                out.alias_last_names.append(m.group(m.lastindex))
        for pat in self._place:
            for m in pat.finditer(text):
                out.previous_communities.append(m.group(1))
        out.dates.extend(_DATE.findall(text))
        return out


# --------------------------------------------------------------------------
# Claude backend (opt-in)
# --------------------------------------------------------------------------

_SYSTEM = (
    "You extract identity evidence from social services case notes for record linkage. "
    "Return only facts stated about the client themself: other first names they use or "
    "are legally known by, former or new surnames, towns they previously lived in, and "
    "dates. Ignore names of relatives, workers and other people. Return empty lists "
    "when a note states nothing of that kind. Do not guess."
)


# US dollars per million input and output tokens, for the spending cap.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
MAX_TOKENS = 2000
# Models whose refusals the API can retry on another model.
_SERVER_FALLBACK = ("claude-opus-", "claude-sonnet-", "claude-fable-")


class ClaudeExtractor:
    """Structured extraction with Claude, cached on disk by note hash.

    With ``max_cost_usd``, every call's cost is written to the cache beside its
    result, so the cap counts everything spent for that cache, across runs. A
    call is made only if the most it could cost still fits under the cap; the
    notes left over are read by the offline rules instead, and counted.
    """

    name = "anthropic"

    def __init__(
        self,
        model: str,
        cache_path: Path | None = None,
        client=None,
        max_cost_usd: float | None = None,
    ):
        if max_cost_usd is not None and model not in PRICES:
            raise ValueError(
                f"no prices known for {model!r}, so its spending cannot be capped; "
                f"use one of {sorted(PRICES)}"
            )
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise RuntimeError(
                "The anthropic backend needs the optional dependency: "
                "pip install 'alberta-record-linkage[anthropic]'"
            ) from exc
        self.model = model
        # The client reads ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = client or anthropic.Anthropic()
        self.cache_path = cache_path
        self.max_cost_usd = max_cost_usd
        self.spent_usd = 0.0
        self.notes_over_budget = 0
        self._cache: dict[str, dict] = {}
        if cache_path and cache_path.exists():
            for line in cache_path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self._cache[row["key"]] = row["extraction"]
                self.spent_usd += row.get("cost_usd", 0.0)

    def _cost(self, input_tokens: float, output_tokens: float) -> float:
        price_in, price_out = PRICES.get(self.model, (0.0, 0.0))
        return (input_tokens * price_in + output_tokens * price_out) / 1e6

    def _most_it_could_cost(self, text: str) -> float:
        # A token is rarely shorter than two characters, so this overestimates.
        input_tokens = (len(_SYSTEM) + len(text)) / 2 + 50
        return self._cost(input_tokens, MAX_TOKENS)

    def _cost_of(self, response) -> float:
        usage = getattr(response, "usage", None)
        if usage is None:
            return 0.0
        # Cache writes cost 1.25 times the input price and reads a tenth of it.
        input_tokens = (
            (getattr(usage, "input_tokens", 0) or 0)
            + 1.25 * (getattr(usage, "cache_creation_input_tokens", 0) or 0)
            + 0.1 * (getattr(usage, "cache_read_input_tokens", 0) or 0)
        )
        return self._cost(input_tokens, getattr(usage, "output_tokens", 0) or 0)

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}\n{text}".encode()).hexdigest()

    def extract(self, text: str) -> Extraction:
        if not text:
            return Extraction()
        key = self._key(text)
        if key in self._cache:
            return Extraction.model_validate(self._cache[key])
        if (
            self.max_cost_usd is not None
            and self.spent_usd + self._most_it_could_cost(text) > self.max_cost_usd
        ):
            # Not cached, so a later run with a higher cap can still send it.
            self.notes_over_budget += 1
            return RuleBasedExtractor().extract(text)
        kwargs = {}
        if self.model.startswith(_SERVER_FALLBACK):
            # If a safety classifier declines, the API retries on a fallback model.
            kwargs = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=_SYSTEM,
            messages=[{"role": "user", "content": f"Case note:\n{text}"}],
            output_format=Extraction,
            **kwargs,
        )
        cost = self._cost_of(response)
        self.spent_usd += cost
        if response.stop_reason == "refusal" or response.parsed_output is None:
            # Fall back to the offline rules rather than losing the note.
            result = RuleBasedExtractor().extract(text)
        else:
            result = response.parsed_output
        self._cache[key] = result.model_dump()
        if self.cache_path:
            row = {"key": key, "extraction": result.model_dump(), "cost_usd": round(cost, 6)}
            with self.cache_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
        return result


def get_extractor(cfg: ExtractionConfig, cache_dir: Path | None = None) -> Extractor:
    if cfg.backend == "rules":
        return RuleBasedExtractor()
    cache = cache_dir / "extraction_cache.jsonl" if cache_dir else None
    return ClaudeExtractor(cfg.model, cache_path=cache, max_cost_usd=cfg.max_cost_usd)


# --------------------------------------------------------------------------
# Applying extraction to the linkage table
# --------------------------------------------------------------------------


def _first_different(values: list[str], own: str | None, clean) -> str | None:
    for v in values:
        c = clean(v)
        if c and c != own:
            return c
    return None


def extract_notes(
    notes: pd.Series, extractor: Extractor, max_notes: int | None = None
) -> pd.DataFrame:
    """Run the extractor over a Series of notes indexed by unique_id."""
    notes = notes.dropna()
    notes = notes[notes.str.strip() != ""]
    if max_notes is not None:
        notes = notes.head(max_notes)
    rows = []
    for uid, text in notes.items():
        e = extractor.extract(text)
        rows.append(
            {
                "unique_id": uid,
                "alias_first_names": e.alias_first_names,
                "alias_last_names": e.alias_last_names,
                "previous_communities": e.previous_communities,
            }
        )
    return pd.DataFrame(
        rows, columns=["unique_id", "alias_first_names", "alias_last_names", "previous_communities"]
    )


def add_alias_columns(records: pd.DataFrame, extracted: pd.DataFrame) -> pd.DataFrame:
    """Add first_name_alias, last_name_alias and prev_community to the records.

    Only one alias per field is kept, and only when it differs from the
    record's own value, because each alias becomes one extra comparison column.
    """
    out = records.copy()
    for col in ("first_name_alias", "last_name_alias", "prev_community"):
        out[col] = pd.Series([None] * len(out), index=out.index, dtype=object)
    if extracted.empty:
        return out
    pos = pd.Series(out.index, index=out["unique_id"])
    for row in extracted.itertuples():
        i = pos.get(row.unique_id)
        if i is None:
            continue
        rec = out.loc[i]
        out.at[i, "first_name_alias"] = _first_different(
            row.alias_first_names, rec["first_name"], clean_name
        )
        out.at[i, "last_name_alias"] = _first_different(
            row.alias_last_names, rec["last_name"], clean_name
        )
        out.at[i, "prev_community"] = _first_different(
            row.previous_communities, rec["community"], clean_community
        )
    return out


def score_extraction(
    records: pd.DataFrame,
    truth_path: Path,
    source_column: str = "source",
    id_column: str = "record_id",
) -> pd.DataFrame | None:
    """Field-level precision and recall of extraction, if truth has note facts.

    The synthetic ground truth records which alias each note states, so the
    extractor can be scored on its own, separately from its effect on linkage.
    """
    truth = pd.read_csv(truth_path, dtype=str, keep_default_na=False)
    fields = {
        "first_name_alias": ("notes_alias_first", clean_name),
        "last_name_alias": ("notes_alias_last", clean_name),
        "prev_community": ("notes_prev_community", clean_community),
    }
    if not all(c in truth.columns for c, _ in fields.values()):
        return None
    truth["unique_id"] = truth[source_column] + "|" + truth[id_column]
    df = records.merge(truth, on="unique_id", how="inner")
    rows = []
    for field, (tcol, clean) in fields.items():
        expected = df[tcol].map(lambda v, clean=clean: clean(v) if v else None)
        got = df[field]
        n_expected = int(expected.notna().sum())
        n_got = int(got.notna().sum())
        correct = int(((got == expected) & got.notna()).sum())
        rows.append(
            {
                "field": field,
                "stated_in_notes": n_expected,
                "extracted": n_got,
                "correct": correct,
                "precision": round(correct / n_got, 4) if n_got else 0.0,
                "recall": round(correct / n_expected, 4) if n_expected else 0.0,
            }
        )
    return pd.DataFrame(rows)
