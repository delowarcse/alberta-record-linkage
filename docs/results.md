# Results

Every number on this page comes from running the code on synthetic data with seed 42. Nothing was tuned on the evaluation data: the threshold is the default 0.9, and the model and rules are the defaults in `configs/default.yaml`.

## Reproduce

```bash
make full
```

or, without `make`:

```bash
python -m linkage synth --out data/synthetic/full --population 30000 --scale 1.0
python -m linkage run --config configs/default.yaml
python -m linkage evaluate --config configs/default.yaml
python -m linkage report --config configs/default.yaml
```

The figures below are in `outputs/full/metrics.json`, `run_log.json`, `subgroup_metrics.csv`, `extraction_scores.csv` and `threshold_curve_<method>.csv`, and in the HTML report `outputs/full/report.html`. They were recorded with alberta-record-linkage 0.1.0 at commit `7ec1426`, Python 3.12.7, Splink 4.0.17, DuckDB 2.0.1 and pandas 3.1.2. The generator is seeded, so the same command produces the same records and the same scores: the demo gives identical scores on Windows and in the Linux Docker image.

## The data

80,000 records of 27,420 synthetic people in three sources: `health_visits` (50,000 records), `social_services` (20,000, with free-text case notes) and `housing_supports` (10,000). Each source has its own column names, date format and sex codes, and the generator adds the errors listed in the [data dictionary](data-dictionary.md): typos, nicknames, surname changes, transposed birth dates, moves, missing values and swapped first and last names.

There are 107,863 true pairs (two records of the same person): 56,532 across sources and 51,331 within one source.

## Linkage quality

Pairwise scores over every pair of records placed in the same person, including pairs joined only through a third record. A false match is a predicted pair of two different people; a missed match is a true pair that was not predicted.

| Method | Precision | Recall | F1 | Predicted pairs | Correct pairs | Links | Persons found | Seconds |
|---|---|---|---|---|---|---|---|---|
| Deterministic rules | 0.9999 | 0.8067 | 0.8930 | 87,030 | 87,017 | 85,667 | 34,791 | 2.42 |
| Probabilistic | 0.9987 | 0.9907 | 0.9947 | 107,001 | 106,863 | 105,112 | 27,848 | 22.44 |
| Probabilistic with extraction | 0.9987 | 0.9923 | 0.9955 | 107,175 | 107,037 | 105,429 | 27,783 | 20.98 |
| Probabilistic on keyed hashes | 0.9983 | 0.9790 | 0.9886 | 105,776 | 105,599 | 103,069 | 28,338 | 25.12 |

"Probabilistic with extraction" uses the offline `rules` extraction backend. The Claude backend was measured on the smaller demo set; see [Claude backend on the demo notes](#claude-backend-on-the-demo-notes).

### Persons

| Method | Persons found | Persons recovered exactly | Exact recovery rate | Persons split across clusters | Clusters that merge people |
|---|---|---|---|---|---|
| Deterministic rules | 34,791 | 20,948 | 0.7640 | 6,469 | 3 |
| Probabilistic | 27,848 | 26,947 | 0.9827 | 441 | 18 |
| Probabilistic with extraction | 27,783 | 27,014 | 0.9852 | 375 | 17 |
| Probabilistic on keyed hashes | 28,338 | 26,471 | 0.9654 | 916 | 18 |

A person is recovered exactly when one cluster holds all of their records and nothing else. The deterministic rules rarely merge two people but split nearly one person in four (6,469 of 27,420) across several clusters.

## Threshold trade-off

The threshold curve scores the scored pairs themselves at each threshold, before clustering joins pairs through third records. It is the curve to use when choosing a threshold.

| Threshold | Probabilistic P / R / F1 | With extraction P / R / F1 | Keyed hashes P / R / F1 |
|---|---|---|---|
| 0.5 | 0.9949 / 0.9878 / 0.9913 | 0.9948 / 0.9884 / 0.9916 | 0.9917 / 0.9767 / 0.9842 |
| 0.9 (default) | 0.9995 / 0.9740 / 0.9866 | 0.9996 / 0.9770 / 0.9882 | 0.9991 / 0.9547 / 0.9764 |
| 0.99 | 0.9999 / 0.9624 / 0.9808 | 0.9999 / 0.9668 / 0.9831 | 0.9999 / 0.9375 / 0.9677 |
| Best F1 at | 0.5 | 0.6 | 0.5 |

At the default threshold the clustered result has higher recall than the scored pairs (0.9907 against 0.9740 for the probabilistic model), because clustering also joins two records that were not linked directly when both are linked to a third. Its precision is slightly lower (0.9987 against 0.9995), because one false link joins two whole clusters.

## Quality by subgroup

Recall for the true pairs that involve at least one record with each generated error. Precision within each subgroup is 0.993 or higher for the three probabilistic methods, so recall is where the methods differ.

| Subgroup | True pairs | Deterministic | Probabilistic | With extraction | Keyed hashes |
|---|---|---|---|---|---|
| All records | 107,863 | 0.8067 | 0.9907 | 0.9923 | 0.9790 |
| Cross-source pairs | 56,532 | 0.8039 | 0.9898 | 0.9919 | 0.9771 |
| Within-source pairs | 51,331 | 0.8098 | 0.9918 | 0.9928 | 0.9811 |
| Surname change | 4,435 | 0.1590 | 0.9272 | 0.9587 | 0.9078 |
| Preferred name | 3,265 | 0.1455 | 0.9504 | 0.9645 | 0.9562 |
| Birth date digits transposed | 5,771 | 0.2022 | 0.9615 | 0.9631 | 0.8369 |
| Birth date day and month swapped | 1,592 | 0.6665 | 0.9642 | 0.9673 | 0.9560 |
| Missing birth date | 2,080 | 0.0000 | 0.8692 | 0.8712 | 0.8399 |
| First name typo | 8,499 | 0.4388 | 0.9849 | 0.9865 | 0.9556 |
| Last name typo | 8,350 | 0.4180 | 0.9802 | 0.9818 | 0.9257 |
| One part of a hyphenated surname | 2,235 | 0.3615 | 0.9727 | 0.9745 | 0.9177 |
| Nickname | 16,434 | 0.7732 | 0.9875 | 0.9883 | 0.9748 |
| First and last name swapped | 4,452 | 0.7024 | 0.9331 | 0.9344 | 0.9272 |
| Old address | 14,327 | 0.8052 | 0.9758 | 0.9802 | 0.9406 |
| Missing postal code | 16,093 | 0.8044 | 0.9672 | 0.9748 | 0.9233 |
| Missing sex | 2,296 | 0.7796 | 0.9874 | 0.9895 | 0.9682 |
| Sex miscoded | 1,119 | 0.8141 | 0.9866 | 0.9875 | 0.9768 |

The deterministic rules cannot link a record with no birth date, because every rule needs the birth date or at least the birth year, and they find few pairs after a surname change or under a preferred name. These are the people a rules-only linkage misses, and they are not a random sample: surname changes after marriage, preferred names and incomplete records are more common in some groups than others.

## Free-text extraction

Extraction scored on its own against the facts the generator wrote into 9,988 case notes:

| Field | Stated in notes | Extracted | Correct | Precision | Recall |
|---|---|---|---|---|---|
| First-name alias | 670 | 696 | 670 | 0.9626 | 1.0000 |
| Previous surname | 795 | 795 | 795 | 1.0000 | 1.0000 |
| Previous community | 543 | 543 | 543 | 1.0000 | 1.0000 |

The 26 extra first-name aliases come from surname notes such as "Formerly Angela Brown" on a record keyed "Anglea": the extracted name is the person's own given name, which ground truth does not label as an alias.

Effect on linkage (probabilistic with extraction minus probabilistic, in recall points): +0.16 overall, +3.15 for surname changes, +1.41 for preferred names, +0.76 for missing postal codes and +0.44 for old addresses, with no change in precision (0.9987 for both).

### Claude backend on the demo notes

The same scoring on the 1,053 case notes of the `make demo` set (630 distinct texts), once with the offline `rules` backend and once with Claude Opus 5.5 (`claude-opus-5-5`, structured output, run on 2026-12-23):

| Field | Stated in notes | Rules: extracted / correct | Rules P / R | Claude: extracted / correct | Claude P / R |
|---|---|---|---|---|---|
| First-name alias | 75 | 78 / 75 | 0.9615 / 1.0000 | 71 / 68 | 0.9577 / 0.9067 |
| Previous surname | 96 | 96 / 96 | 1.0000 / 1.0000 | 96 / 96 | 1.0000 / 1.0000 |
| Previous community | 49 | 49 / 49 | 1.0000 / 1.0000 | 49 / 49 | 1.0000 / 1.0000 |

Claude matched the rules on surnames and communities and missed 7 first-name aliases. Six of the seven are legal names written as "Name on health card: Kenneth Rivera." or "Legal first name is Gina.", which Claude did not return as another name the client uses, even though the prompt asks for names they are "legally known by". The seventh note names two first names ("Formerly Red Reyes. Legal first name is Paula.") and Claude listed them in the other order, so the first one kept was not the one ground truth expects. Two of its three extras are the correct spelling of a name that is misspelled on the record ("Previously known as Christopher Anderson." on a record keyed "Chrisotpher"), which ground truth does not count as an alias.

The linkage scores did not change: probabilistic with extraction gave precision 0.9994, recall 0.9944 and F1 0.9969 with either backend, because the missed aliases belonged to records that other fields already linked.

Extraction made 630 API calls in all, one of them an earlier single-note test, took 700 seconds in the main run and cost US$2.28 including that test by the token prices in `extraction.PRICES`, under the configured cap of US$5 (`extraction.max_cost_usd`); no note reached the cap. To reproduce it, set `ANTHROPIC_API_KEY` and run `make demo-claude`, which is `python -m linkage run --config configs/demo-claude.yaml` followed by `evaluate`. The results are cached in `outputs/demo-claude/extraction_cache.jsonl`, so a second run makes no calls. On these synthetic notes the rules backend is as good or better, as expected, since it was written for the generator's phrasings; the Claude backend is for real notes, whose wording no rule list anticipates.

## Cost of keyed hashing

Linking on HMAC-SHA256 hashes instead of the identifiers themselves costs 1.17 recall points (0.9907 to 0.9790) and 0.04 precision points (0.9987 to 0.9983). Hashes can only be compared for equality, so the hashed model loses the Jaro-Winkler name similarity levels, the one-digit birth date edit level, the one-year birth year tolerance and the term frequency adjustment for last names. A day and month swap can still be detected, because the year, month and day are hashed separately. The largest drops are for transposed birth dates (12.46 points), one part of a hyphenated surname (5.50), last name typos (5.45), missing postal codes (4.39) and old addresses (3.52). See [Privacy by design](privacy.md) for what hashing does and does not protect.

## Deterministic rule tiers

| Rule | What must agree exactly (after standardization) | Links | Confidence |
|---|---|---|---|
| D1_exact | First name, last name, birth date and sex | 61,458 | high |
| D2_nickname | Nickname-resolved first name, last name and birth date | 12,947 | high |
| D3_phonetic | Double Metaphone codes of both names, and birth date | 6,821 | medium |
| D4_no_dob | Nickname-resolved first name, last name, birth year and postal code | 1,744 | medium |
| D5_swapped | First and last name entered in each other's fields, same birth date | 2,697 | medium |

Each link is credited to the first rule that finds it. In total 74,405 links are high confidence and 11,262 medium.

## Blocking and the model

The probabilistic model compares only pairs that agree on at least one blocking rule: 489,785 pairs out of the 3,199,960,000 possible.

| Blocking rule | New pairs |
|---|---|
| Same birth date | 215,178 |
| Same canonical first name and last name | 67,738 |
| Same Soundex of last name and birth year | 203,265 |
| Same postal code and first initial | 3,604 |

The estimated probability that two random records match is 3.32e-05, close to the true share of matching pairs (107,863 / 3,199,960,000 = 3.37e-05). Of the probabilistic links at the 0.9 threshold, 103,821 have probability 0.99 or more (high confidence) and 1,291 fall between 0.9 and 0.99 (medium).

## Smaller runs

The same code on smaller synthetic sets (seed 42):

| Data | Records | Deterministic P / R / F1 | Probabilistic P / R / F1 | With extraction P / R / F1 | Keyed hashes P / R / F1 |
|---|---|---|---|---|---|
| `make demo` | 8,000 | 1.0000 / 0.8045 / 0.8917 | 0.9994 / 0.9921 / 0.9958 | 0.9994 / 0.9944 / 0.9969 | 0.9983 / 0.9882 / 0.9932 |
| `data/sample` (committed) | 1,600 | 1.0000 / 0.7992 / 0.8884 | 1.0000 / 0.9935 / 0.9967 | 1.0000 / 0.9941 / 0.9970 | 1.0000 / 0.9876 / 0.9937 |

The sample run is `python -m linkage run --config configs/sample.yaml` followed by `evaluate`. Results at twice the full size are in [Performance](performance.md).

## Limits of these results

- **The data is synthetic.** The errors follow the generator's rules at the rates in the data dictionary. Real administrative data has errors these rules do not produce, such as placeholder names, default birth dates and records entered by a different person, so expect lower scores on real data and measure them with clerical review.
- **Extraction is optimistic.** The `rules` extractor was written knowing the phrasings the generator uses for notes. Real case notes are more varied; this is what the optional Claude backend is for.
- **The Claude backend was measured on the demo set only.** Running it on all 9,988 full-size notes would cost more than the US$5 set aside for it, so it was scored on the 1,053 demo notes. One run, one model, one prompt.
- **One seed.** The scores come from one synthetic population. Different seeds give slightly different numbers.
