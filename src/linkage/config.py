"""Run configuration: a YAML file validated into typed settings.

Everything a user changes to link their own data lives in the config: which
files to read, which of their columns hold the name, date of birth and so on,
which rules and thresholds to use. Validation errors are rewritten into plain
messages that say which key is wrong and what to put there instead.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

# Linkage fields the pipeline understands. Users map their own columns onto these.
REQUIRED_FIELDS = ("first_name", "last_name", "dob")
OPTIONAL_FIELDS = ("sex", "postal_code", "community", "notes")
ALL_FIELDS = REQUIRED_FIELDS + OPTIONAL_FIELDS

# Fields that deterministic rules and blocking rules may reference: the
# standardized columns created in standardize.py.
STANDARDIZED_COLUMNS = (
    "first_name",
    "last_name",
    "first_name_canon",
    "dob",
    "birth_year",
    "sex",
    "postal_code",
    "fsa",
    "community",
    "soundex_first",
    "soundex_last",
    "nysiis_first",
    "nysiis_last",
    "dmeta_first",
    "dmeta_last",
    "first_initial",
)

Method = Literal["deterministic", "probabilistic", "probabilistic_extraction", "probabilistic_hmac"]


class ConfigError(ValueError):
    """Raised with a message meant to be shown to the user as is."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceConfig(_Strict):
    name: str = Field(pattern=r"^[A-Za-z0-9_]+$")
    path: Path
    id_column: str = "record_id"
    columns: dict[str, str]
    dob_format: str | None = None
    sex_values: dict[str, str] = Field(default_factory=dict)
    delimiter: str = ","
    encoding: str = "utf-8"
    # Only for database files (.duckdb, .db, .sqlite, .sqlite3): the table or view to read.
    table: str | None = Field(None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")

    @field_validator("columns")
    @classmethod
    def _check_columns(cls, v: dict[str, str]) -> dict[str, str]:
        unknown = sorted(set(v) - set(ALL_FIELDS))
        if unknown:
            raise ValueError(
                f"unknown linkage field(s) {unknown}; allowed fields are {list(ALL_FIELDS)}"
            )
        missing = [f for f in REQUIRED_FIELDS if f not in v]
        if missing:
            raise ValueError(f"map a column for each required field; missing {missing}")
        return v

    @field_validator("sex_values")
    @classmethod
    def _check_sex(cls, v: dict[str, str]) -> dict[str, str]:
        bad = {k: x for k, x in v.items() if x not in ("M", "F", "X")}
        if bad:
            raise ValueError(f"sex_values must map to M, F or X; got {bad}")
        return {str(k).strip().lower(): x for k, x in v.items()}


class TruthConfig(_Strict):
    path: Path
    source_column: str = "source"
    id_column: str = "record_id"
    entity_column: str = "person_id"
    flags_column: str | None = "error_flags"


class StandardizeConfig(_Strict):
    nickname_file: Path | None = None
    postal_format: Literal["canada", "free"] = "canada"
    min_birth_year: int = 1900


class DeterministicRule(_Strict):
    name: str
    fields: list[str]
    description: str = ""
    swap_names: bool = False
    confidence: Literal["high", "medium", "low"] = "high"

    @field_validator("fields")
    @classmethod
    def _check_fields(cls, v: list[str]) -> list[str]:
        bad = [f for f in v if f not in STANDARDIZED_COLUMNS]
        if bad:
            raise ValueError(f"unknown field(s) {bad}; use any of {list(STANDARDIZED_COLUMNS)}")
        return v


def _default_rules() -> list[DeterministicRule]:
    return [
        DeterministicRule(
            name="D1_exact",
            fields=["first_name", "last_name", "dob", "sex"],
            description="Exact standardized first name, last name, date of birth and sex.",
        ),
        DeterministicRule(
            name="D2_nickname",
            fields=["first_name_canon", "last_name", "dob"],
            description="Nickname-resolved first name, last name and date of birth.",
        ),
        DeterministicRule(
            name="D3_phonetic",
            confidence="medium",
            fields=["dmeta_first", "dmeta_last", "dob"],
            description="Double Metaphone of both names and date of birth (catches spelling).",
        ),
        DeterministicRule(
            name="D4_no_dob",
            confidence="medium",
            fields=["first_name_canon", "last_name", "birth_year", "postal_code"],
            description="Names, birth year and postal code (catches date of birth errors).",
        ),
        DeterministicRule(
            name="D5_swapped",
            confidence="medium",
            fields=["first_name", "last_name", "dob"],
            swap_names=True,
            description="First and last name entered in each other's fields, same date of birth.",
        ),
    ]


class DeterministicConfig(_Strict):
    rules: list[DeterministicRule] = Field(default_factory=_default_rules)


class ProbabilisticConfig(_Strict):
    blocking_rules: list[list[str]] = Field(
        default_factory=lambda: [
            ["dob"],
            ["first_name_canon", "last_name"],
            ["soundex_last", "birth_year"],
            ["postal_code", "first_initial"],
        ]
    )
    em_training_blocks: list[list[str]] = Field(
        default_factory=lambda: [["first_name", "last_name"], ["dob"]]
    )
    threshold: float = Field(0.9, gt=0, lt=1)
    max_pairs_for_u: float = 2e6
    prior_recall: float = Field(0.7, gt=0, le=1)
    term_frequency_last_name: bool = True

    @field_validator("blocking_rules", "em_training_blocks")
    @classmethod
    def _check_blocks(cls, v: list[list[str]]) -> list[list[str]]:
        for rule in v:
            bad = [f for f in rule if f not in STANDARDIZED_COLUMNS]
            if bad:
                raise ValueError(f"unknown field(s) {bad}; use any of {list(STANDARDIZED_COLUMNS)}")
        if not v:
            raise ValueError("give at least one rule")
        return v


class ExtractionConfig(_Strict):
    backend: Literal["rules", "anthropic"] = "rules"
    model: str = "claude-opus-5-5"
    max_notes: int | None = None
    # Stop calling the API once this much has been spent on this output folder's
    # cache; the remaining notes use the offline rules.
    max_cost_usd: float | None = Field(None, gt=0)


class PrivacyConfig(_Strict):
    hmac_key_env: str = "LINKAGE_HMAC_KEY"
    allow_demo_key: bool = False


class EvaluationConfig(_Strict):
    thresholds: list[float] = Field(
        default_factory=lambda: [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]
    )
    clerical_sample_size: int = 100
    clerical_band: tuple[float, float] = (0.3, 0.9)
    subgroup_flags: list[str] | None = None


class Config(_Strict):
    run_name: str = "linkage_run"
    output_dir: Path = Path("outputs")
    seed: int = 42
    sources: list[SourceConfig]
    truth: TruthConfig | None = None
    methods: list[Method] = Field(
        default_factory=lambda: ["deterministic", "probabilistic", "probabilistic_extraction"]
    )
    primary_method: Method = "probabilistic_extraction"
    standardize: StandardizeConfig = Field(default_factory=StandardizeConfig)
    deterministic: DeterministicConfig = Field(default_factory=DeterministicConfig)
    probabilistic: ProbabilisticConfig = Field(default_factory=ProbabilisticConfig)
    extraction: ExtractionConfig = Field(default_factory=ExtractionConfig)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)

    @model_validator(mode="after")
    def _check(self) -> Config:
        names = [s.name for s in self.sources]
        if len(set(names)) != len(names):
            raise ValueError(f"source names must be unique; got {names}")
        if not self.sources:
            raise ValueError("list at least one source")
        if self.primary_method not in self.methods:
            raise ValueError(
                f"primary_method '{self.primary_method}' must also be listed in methods"
            )
        if "probabilistic_extraction" in self.methods and not any(
            "notes" in s.columns for s in self.sources
        ):
            raise ValueError(
                "method 'probabilistic_extraction' needs a 'notes' column in at least one source"
            )
        return self

    @property
    def link_type(self) -> str:
        return "dedupe_only" if len(self.sources) == 1 else "link_and_dedupe"


def _format_validation_error(err: ValidationError) -> str:
    lines = ["The config file has problems:"]
    for e in err.errors():
        where = ".".join(str(p) for p in e["loc"]) or "(top level)"
        msg = e["msg"].removeprefix("Value error, ")
        lines.append(f"  - {where}: {msg}")
    return "\n".join(lines)


def _resolve(base: Path, p: Path | None) -> Path | None:
    if p is None or p.is_absolute():
        return p
    return (base / p).resolve()


def load_config(path: str | Path, check_files: bool = True) -> Config:
    """Read and validate a YAML config.

    Relative paths inside the config are resolved against the config file's own
    folder, so a config works the same whichever directory the command runs in.
    """
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Could not parse {path} as YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a YAML mapping (key: value pairs)")
    return config_from_dict(raw, base_dir=path.parent, check_files=check_files)


def config_from_dict(raw: dict, base_dir: Path | None = None, check_files: bool = True) -> Config:
    try:
        cfg = Config.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(exc)) from None
    if base_dir is not None:
        base = Path(base_dir)
        cfg.output_dir = _resolve(base, cfg.output_dir)
        for s in cfg.sources:
            s.path = _resolve(base, s.path)
        if cfg.truth:
            cfg.truth.path = _resolve(base, cfg.truth.path)
        cfg.standardize.nickname_file = _resolve(base, cfg.standardize.nickname_file)
    if check_files:
        for s in cfg.sources:
            if not s.path.exists():
                raise ConfigError(f"Source '{s.name}': file not found: {s.path}")
        if cfg.truth and not cfg.truth.path.exists():
            raise ConfigError(f"Ground truth file not found: {cfg.truth.path}")
    return cfg
