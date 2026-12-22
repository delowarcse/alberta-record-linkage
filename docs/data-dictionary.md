# Data dictionary

Every input and output table, column by column. Inputs are the synthetic tables from `linkage synth`; your own tables can use any column names, mapped through the config.

## Inputs (synthetic)

All three sources hold records about people from one synthetic population. Column names, date formats, postal code style and sex codes differ on purpose, as they do between real systems.

### health_visits.csv (50,000 rows at full size)

| Column | Type | Description |
|---|---|---|
| record_id | text | Unique record id, `HV` plus 7 digits |
| given_name | text | First name as recorded (may be a nickname, preferred name or contain a typo) |
| surname | text | Last name as recorded (may be a former surname, part of a double-barrelled name, or contain a typo) |
| birth_date | text, `YYYY-MM-DD` | Date of birth; may be blank or contain a transposition |
| gender | text, `M` / `F` | Sex; may be blank |
| postal_code | text, `A1A 1A1` | Postal code; may be blank or an old address |
| community | text | Town or city, sometimes in upper case or an alternate spelling |
| visit_date | date | Content: date of the visit |
| zone | text | Content: health zone |
| visit_type | text | Content: emergency, primary_care, specialist or mental_health |

### social_services.csv (20,000 rows)

| Column | Type | Description |
|---|---|---|
| record_id | text | `SS` plus 7 digits |
| first_name, last_name | text | As above |
| dob | text, `DD/MM/YYYY` | Date of birth |
| sex | text, `Male` / `Female` | Sex |
| postal | text, `a1a1a1` | Postal code in lower case without a space |
| city | text | Community |
| notes | text | Free-text case note; about half of the records have one (9,988 of 20,000 at full size). May state a preferred or legal first name, a former or new surname, or a previous community, among unrelated sentences |
| case_open_date | date | Content |
| program | text | Content: income_support, disability_support, employment_training or child_care |

### housing_supports.csv (10,000 rows)

| Column | Type | Description |
|---|---|---|
| record_id | text | `HS` plus 7 digits |
| fname, lname | text | First and last name |
| date_of_birth | text, `YYYYMMDD` | Date of birth |
| sex_code | text, `1` / `2` | Sex, coded 1 = M, 2 = F |
| postcode | text, `A1A1A1` | Postal code |
| municipality | text | Community |
| start_date | date | Content |
| support_type | text | Content: rent_supplement, emergency_shelter, supportive_housing or transitional |

### ground_truth.csv (one row per record)

Exists only because the data is synthetic. Never used for training, only for evaluation.

| Column | Description |
|---|---|
| source | Source name (`health_visits`, `social_services`, `housing_supports`) |
| record_id | Record id within the source |
| person_id | The true synthetic person, `P` plus 6 digits |
| error_flags | Semicolon-separated errors injected into this record: `first_name_typo`, `last_name_typo`, `nickname`, `preferred_name`, `surname_change`, `hyphen_part_only`, `swapped_names`, `dob_transposition`, `dob_day_month_swap`, `missing_dob`, `missing_postal`, `old_address`, `missing_sex`, `sex_miscoded` |
| notes_alias_first | First name the record's note states as another name of the person, if any |
| notes_alias_last | Surname the note states, if any |
| notes_prev_community | Previous community the note states, if any |

Injected error rates per record: first and last name typo 4 percent each; nickname 12 percent (of names that have one); date of birth transposition 3 percent, day/month swap 2 percent, missing 1 percent; swapped names 2 percent; missing sex 1 percent, miscoded 0.5 percent; missing postal code 5, 15 and 8 percent in the three sources. Population traits: 6 percent have a preferred name, 8 percent a former surname, 4 percent a double-barrelled surname, 25 percent moved (half within their community). All rates are defined in `src/linkage/synth.py`.

## Standardized records (internal)

The table every method works on. Not written to disk by default.

| Column | Description |
|---|---|
| unique_id | `<source>|<record_id>`, unique across sources |
| source_dataset, record_id | Origin of the record |
| first_name, last_name | Cleaned names (lower case, no accents or punctuation, hyphens as spaces) |
| first_name_canon | Nickname-resolved first name key |
| first_initial | First letter of first_name |
| dob, birth_year | ISO date of birth and its year |
| sex | M, F or X |
| postal_code, fsa | Validated postal code and its first three characters |
| community | Standardized community name |
| soundex_first, soundex_last, nysiis_first, nysiis_last, dmeta_first, dmeta_last | Phonetic keys |
| first_name_alias, last_name_alias, prev_community | From free-text extraction (probabilistic_extraction only) |

## Outputs (in `output_dir`)

### master_person_index.csv

The main result. No identifiers.

| Column | Description |
|---|---|
| person_key | Opaque key, `MPI` plus digits, one per person found by the primary method |
| source_dataset | Source name |
| record_id | Record id within the source |

### linked_content/&lt;source&gt;.csv

Each source's content columns (everything that is not an identifier) with `person_key` added. This is what an analyst receives under the separation principle.

### links_&lt;method&gt;.csv

One row per linked pair, `unique_id_l < unique_id_r`.

| Column | Description |
|---|---|
| unique_id_l, unique_id_r | The two records |
| rule, rule_order | Deterministic only: the first rule that linked them |
| match_probability | Probabilistic only |
| confidence | high, medium or low (see [Linkage methods](linkage-methods.md#8-confidence-levels)) |

### clusters_&lt;method&gt;.csv

| Column | Description |
|---|---|
| unique_id | Record |
| cluster_id | Smallest unique_id in the record's cluster; equal ids mean the same person |

### predictions_&lt;method&gt;.csv

Every scored pair with match probability of at least 0.01, before the threshold is applied.

| Column | Description |
|---|---|
| unique_id_l, unique_id_r | The two records |
| match_weight | Total log2 Bayes factor |
| match_probability | 2^w / (1 + 2^w) |

### parameters_&lt;method&gt;.csv and model_&lt;method&gt;.json

The trained model: `comparison`, `level`, `m`, `u`, `match_weight` for every level, and the full Splink settings JSON (which can be loaded back into Splink).

### rule_table.csv

The deterministic rules: `order`, `rule`, `fields`, `swap_names`, `description`.

### clerical_review_sample.csv

Uncertain pairs (match probability 0.3 to 0.9 by default) sampled evenly across that band. Contains identifiers; keep inside the linkage unit.

| Column | Description |
|---|---|
| unique_id_l, unique_id_r, match_probability | The pair and its score |
| first_name_l, first_name_r, ... community_l, community_r | Standardized values side by side |
| reviewer_decision | Blank, for the reviewer: match, non-match or unsure |

### Evaluation outputs (after `linkage evaluate`)

| File | Contents |
|---|---|
| metrics.json | Per method: true_pairs, predicted_pairs, true_positives, precision, recall, f1, false_match_rate, missed_match_rate, entity summary, best F1 threshold, metrics at each threshold; extraction scores |
| subgroup_metrics.csv | method, subgroup, records, and the same metrics restricted to pairs involving that subgroup |
| threshold_curve_&lt;method&gt;.csv | threshold, true_pairs, predicted_pairs, true_positives, precision, recall, f1, false_match_rate, missed_match_rate |
| extraction_scores.csv | field, stated_in_notes, extracted, correct, precision, recall |

### run_log.json

One JSON document per run: run name, start time, git commit, package versions, the full validated config, seed, input record counts and field completeness, extraction summary, and per method the number of links and persons, runtime, blocking counts, prior, threshold and every model parameter. `linkage evaluate` adds an `evaluation` section with all metrics.

### report.html

The linkage quality report. See the screenshots in the README.
