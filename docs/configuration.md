# Configuration reference

A run is described by one YAML file. `linkage init` writes a commented template. Unknown keys are rejected with a message naming them, so a typo cannot be silently ignored. Relative paths are resolved against the folder that contains the config file.

## Top level

| Key | Default | Description |
|---|---|---|
| `run_name` | `linkage_run` | Name shown in the report and run log |
| `output_dir` | `outputs` | Folder for all outputs; created if missing |
| `seed` | `42` | Seed for random sampling (u estimation, clerical sample) |
| `sources` | required | List of tables, see below. One source means deduplication only |
| `truth` | none | Ground truth for evaluation, see below |
| `methods` | `[deterministic, probabilistic, probabilistic_extraction]` | Any of `deterministic`, `probabilistic`, `probabilistic_extraction`, `probabilistic_hmac` |
| `primary_method` | `probabilistic_extraction` | Method whose clusters form the master person index; must be in `methods` |

## sources

| Key | Default | Description |
|---|---|---|
| `name` | required | Letters, digits and underscores; unique across sources |
| `path` | required | `.csv`, `.tsv`, `.txt`, `.parquet`, or a database file (`.duckdb`, `.db`, `.sqlite`, `.sqlite3`) |
| `table` | none | For database files: the table or view to read |
| `id_column` | `record_id` | Column with a unique, non-blank record id |
| `columns` | required | Mapping from linkage field to your column name (see below) |
| `dob_format` | auto | Python `strptime` format, for example `"%d/%m/%Y"`. Without it, a fixed list of formats is tried, day first |
| `sex_values` | `{}` | Extra codes mapped to `M`, `F` or `X`, for example `{"1": M, "2": F}`. `m`, `male`, `f`, `female`, `x` and similar are understood without it |
| `delimiter` | `,` | For CSV files |
| `encoding` | `utf-8` | For CSV files |

Linkage fields for `columns`:

| Field | Required | Used for |
|---|---|---|
| `first_name` | yes | Name comparisons, nickname and phonetic keys |
| `last_name` | yes | Name comparisons, phonetic keys |
| `dob` | yes | Date of birth comparisons and blocking |
| `sex` | no | Sex comparison |
| `postal_code` | no | Postal code and forward sortation area comparisons |
| `community` | no | Community comparison |
| `notes` | no | Free text read by `probabilistic_extraction`; never written to outputs |

## truth (optional)

| Key | Default | Description |
|---|---|---|
| `path` | required | CSV with one row per record whose true entity is known |
| `source_column` | `source` | Column holding the source `name` used in this config |
| `id_column` | `record_id` | Record id column |
| `entity_column` | `person_id` | True entity id; records with the same value are the same person |
| `flags_column` | `error_flags` | Optional semicolon-separated flags used for subgroup metrics |

Only records present in the run are scored, so a truth file may cover more records than the run.

## standardize

| Key | Default | Description |
|---|---|---|
| `nickname_file` | built in | CSV with columns `canonical,nickname,sex` to replace the built-in table |
| `postal_format` | `canada` | `canada` validates Canadian postal codes; `free` keeps any letters and digits |
| `min_birth_year` | `1900` | Dates of birth before this year are treated as missing |

## deterministic

| Key | Default | Description |
|---|---|---|
| `rules` | five rules, see [Linkage methods](linkage-methods.md#3-deterministic-linkage) | Ordered list; each pair is credited to the first rule that links it |

Each rule:

| Key | Description |
|---|---|
| `name` | Label written to `links_deterministic.csv` |
| `fields` | Standardized fields that must all be present and equal |
| `swap_names` | If true, `first_name` and `last_name` are compared crosswise |
| `confidence` | `high`, `medium` or `low`, written to every link the rule makes |
| `description` | Free text for the rule table |

Fields available to rules and blocking: `first_name`, `last_name`, `first_name_canon`, `first_initial`, `dob`, `birth_year`, `sex`, `postal_code`, `fsa`, `community`, `soundex_first`, `soundex_last`, `nysiis_first`, `nysiis_last`, `dmeta_first`, `dmeta_last`.

## probabilistic

| Key | Default | Description |
|---|---|---|
| `threshold` | `0.9` | Match probability needed to link a pair (between 0 and 1) |
| `blocking_rules` | `[[dob], [first_name_canon, last_name], [soundex_last, birth_year], [postal_code, first_initial]]` | Pairs are scored only if they agree on every field of at least one rule |
| `em_training_blocks` | `[[first_name, last_name], [dob]]` | Blocks used to estimate m with EM; each comparison must be free in at least one block |
| `max_pairs_for_u` | `2000000` | Random pairs used to estimate u |
| `prior_recall` | `0.7` | Assumed recall of the strict rules used to estimate the prior |
| `term_frequency_last_name` | `true` | Weight exact surname agreement by how common the surname is |

The run log records how many pairs each blocking rule generates. If a rule generates tens of millions of pairs, add a field to it.

## extraction

| Key | Default | Description |
|---|---|---|
| `backend` | `rules` | `rules` (offline regular expressions) or `anthropic` (sends notes to the Claude API; opt in only after a privacy review) |
| `model` | `claude-opus-5-5` | Model for the `anthropic` backend |
| `max_notes` | none | Process at most this many notes (useful to cap API cost while testing) |
| `max_cost_usd` | none | Stop calling the API once this many US dollars have been spent on this output folder's cache. Each call is made only if the most it could cost still fits, so the cap is never passed; notes past it are read by the offline rules and counted in the run log as `notes_over_budget`. Prices are known for `claude-opus-5-5`, `claude-sonnet-5-5` and `claude-haiku-5-5` |

The `anthropic` backend needs `pip install "alberta-record-linkage[anthropic]"` and credentials: an `ANTHROPIC_API_KEY` environment variable or a profile from `ant auth login`. Responses are cached in `output_dir/extraction_cache.jsonl`, keyed by a hash of the model and note text, so reruns do not repeat calls.

## privacy

| Key | Default | Description |
|---|---|---|
| `hmac_key_env` | `LINKAGE_HMAC_KEY` | Environment variable holding the secret key for `probabilistic_hmac` |
| `allow_demo_key` | `false` | Use a built-in key when the variable is unset. For synthetic data only |

## evaluation

| Key | Default | Description |
|---|---|---|
| `thresholds` | `[0.05, 0.1, 0.2, ..., 0.95, 0.99]` | Thresholds for the precision and recall curve |
| `clerical_sample_size` | `100` | Pairs in `clerical_review_sample.csv` |
| `clerical_band` | `[0.3, 0.9]` | Match probability band sampled for clerical review |
| `subgroup_flags` | all flags in truth | Restrict subgroup metrics to these flags |

## Error messages

Problems are reported in plain language before any work starts, for example:

```text
error: The config file has problems:
  - sources.0.columns: map a column for each required field; missing ['dob']
  - probabilistic.threshold: Input should be less than 1
```

```text
error: Source 'program_a' (program_a.csv) has no column(s) ['birth_date']. Available columns:
['client_id', 'given', 'family', 'dob']. Fix the 'columns' or 'id_column' mapping in the config.
```
