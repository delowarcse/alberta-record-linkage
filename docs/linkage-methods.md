# Linkage methods

This page explains every step the pipeline takes, the scores it produces, and how to read them. The numbers quoted come from the full synthetic run (`make full`, seed 42, 80,000 records) and are reproduced in [Results](results.md).

```mermaid
flowchart LR
    A[Source files] --> B[Split identifiers and content]
    B --> C[Standardize identifiers]
    C --> D[Extract aliases from notes]
    C --> E[Deterministic rules]
    D --> F[Probabilistic model]
    C --> F
    C --> H[Keyed hashing] --> G[Probabilistic model on hashes]
    E --> I[Cluster into persons]
    F --> I
    G --> I
    I --> J[Master person index]
    B --> K[Content tables] --> L[Content joined to person key]
    J --> L
```

## 1. Separation of identifiers and content

Each source is split as soon as it is read into an identifier table (record id, name, date of birth, sex, postal code, community, free-text notes) and a content table (record id plus everything else, such as visit dates or program codes). Linkage only ever sees identifiers. Content is joined back at the end through the master person index, which holds an opaque person key and record ids, and no identifiers. See [Privacy by design](privacy.md).

## 2. Standardization

Custodians record the same facts differently. Standardization removes differences that say nothing about who the person is.

| Field | What happens | Example |
|---|---|---|
| Names | Unicode accents removed, lower case, apostrophes dropped, other punctuation and hyphens become spaces, titles and suffixes removed | `O'Brien-Smith, Jr.` -> `obrien smith` |
| First name key | Nicknames resolved to a canonical name within sex (see below) | `Bill` (M) -> `william` |
| Date of birth | Parsed with the source's configured format, or a fixed list of formats (day first); impossible or implausible dates become missing | `05/03/1980` -> `1980-03-05` |
| Sex | Source codes mapped to M, F or X through the config | `2` -> `F` |
| Postal code | Upper case, spaces and dashes removed, Canadian format checked; the first three characters (forward sortation area, FSA) kept as a separate key | `t2p 1j9` -> `T2P1J9`, FSA `T2P` |
| Community | Lower case, punctuation removed, known spellings mapped to one name | `Ft. McMurray` -> `fort mcmurray` |
| Phonetic keys | Soundex, NYSIIS and Double Metaphone of both names | `Catherine`, `Kathryn` -> `K0RN` |

**Nickname groups.** The nickname table (`src/linkage/data/nicknames.csv`) lists canonical,nickname,sex rows. Names linked through any shared nickname form one group per sex, so Steven, Stephen and Steve share a key. A nickname used by both sexes (Chris, Alex, Sam, Pat) is resolved only when sex is known; otherwise it is left alone, because guessing would create false matches. Users can supply their own table with `standardize.nickname_file`.

## 3. Deterministic linkage

An ordered list of exact-match rules. A pair links when every field of a rule is present and equal in both records; it is credited to the first rule that finds it. A missing value can never create a link, because `NULL = NULL` is not true in SQL.

| Order | Rule | Fields that must agree | Confidence |
|---|---|---|---|
| 1 | D1_exact | first name, last name, date of birth, sex | high |
| 2 | D2_nickname | nickname-resolved first name, last name, date of birth | high |
| 3 | D3_phonetic | Double Metaphone of first and last name, date of birth | medium |
| 4 | D4_no_dob | nickname-resolved first name, last name, birth year, postal code | medium |
| 5 | D5_swapped | first name equals the other record's last name and vice versa, date of birth | medium |

The rules live in the config, so a linkage unit can add, remove or reorder them without changing code. In the full run the rules made 85,667 links (D1 61,458; D2 12,947; D3 6,821; D5 2,697; D4 1,744), which clustering turned into 87,030 linked pairs, with precision 0.9999 but recall 0.8067: exact rules cannot see through a typo combined with another error, a changed surname, or a missing date of birth.

## 4. Probabilistic linkage (Fellegi-Sunter, Splink)

### The model

For each pair of records, each comparison (first name, last name, date of birth, sex, location) falls into exactly one *level*, from "exact match" down to "all other comparisons". For every level the model has two probabilities:

- **m**: how often this level is seen when the two records really are the same person;
- **u**: how often it is seen when they are not.

The **match weight** of a level is `log2(m / u)`. Agreement on a rare value is strong evidence (large positive weight); disagreement is evidence against (negative weight). A pair's total weight is the prior weight (from the probability that two random records match) plus the weight of each of its levels. The total converts to a **match probability**: `p = 2^w / (1 + 2^w)`.

### Comparisons and their learned weights

Levels are written as explicit SQL in `src/linkage/probabilistic.py`, so each one can be read and explained. Weights below are from the full run (method `probabilistic`).

| Comparison | Level | m | u | Weight |
|---|---|---|---|---|
| First name | Exact match | 0.735 | 0.0048 | 7.2 |
| | Nickname or alias match | 0.127 | 0.0015 | 6.4 |
| | Jaro-Winkler >= 0.92 | 0.053 | 0.0013 | 5.3 |
| | Equals the other record's last name | 0.033 | 0.0004 | 6.4 |
| | Double Metaphone match | 0.004 | 0.0009 | 2.1 |
| | Jaro-Winkler >= 0.80 | 0.010 | 0.0037 | 1.4 |
| | All other comparisons | 0.039 | 0.987 | -4.7 |
| Last name | Exact match (term frequency adjusted) | 0.838 | 0.0025 | 8.4 |
| | Shares a surname part (Smith vs Smith Jones) | 0.016 | 0.0003 | 5.7 |
| | Jaro-Winkler >= 0.92 | 0.056 | 0.0006 | 6.6 |
| | Equals the other record's first name | 0.033 | 0.0004 | 6.5 |
| | All other comparisons | 0.043 | 0.992 | -4.5 |
| Date of birth | Exact match | 0.932 | 0.00007 | 13.6 |
| | Transposed digits or day/month swap | 0.067 | 0.0012 | 5.8 |
| | Birth year within 1 | 0.0003 | 0.040 | -7.1 |
| | All other comparisons | 0.0006 | 0.959 | -10.7 |
| Sex | Exact match | 0.990 | 0.500 | 1.0 |
| | Mismatch | 0.010 | 0.500 | -5.6 |
| Location | Same postal code | 0.756 | 0.00004 | 14.3 |
| | Same forward sortation area | 0.015 | 0.025 | -0.7 |
| | Same community | 0.184 | 0.219 | -0.2 |
| | All other comparisons | 0.044 | 0.756 | -4.1 |

Two things worth noticing: agreement on sex is weak evidence (half of all random pairs agree), and "same community" is slightly *negative* evidence once postal code has been checked, because most true matches that live in the same community also share a postal code.

The full table for every run is written to `parameters_<method>.csv` and the run log.

### Training without labels

- **Prior**: the probability that two random records match is estimated from strict deterministic rules with an assumed recall of 0.7 (`probabilistic.prior_recall`).
- **u** is estimated from up to two million random record pairs, nearly all of which are non-matches (`max_pairs_for_u`, seeded).
- **m** is estimated with expectation maximisation (EM) on two training blocks: pairs that agree on first and last name (to learn the date of birth, sex and location levels) and pairs that agree on date of birth (to learn the name levels). A comparison cannot be trained on a block that fixes it, which is why two blocks are needed.

No ground truth is used for training. Ground truth is only used afterwards, to measure quality.

### Blocking

Scoring all 3.2 billion pairs of 80,000 records is unnecessary. Only pairs that agree on at least one blocking rule are scored:

| Blocking rule | New pairs (full run) |
|---|---|
| Same date of birth | 215,178 |
| Same nickname-resolved first name and last name | 67,738 |
| Same Soundex of last name and birth year | 203,265 |
| Same postal code and first initial | 3,604 |

About 490,000 pairs are scored instead of 3.2 billion. Rules are designed to overlap so that a record with an error in one field is still reached through another; recall lost to blocking is included in the measured recall.

### Threshold

Pairs with match probability at or above `probabilistic.threshold` (default 0.9) are links. The evaluation reports precision and recall across thresholds so the choice can be made for the use case: a research extract may accept a few more false links for fewer missed ones; a case-management merge should not.

## 5. Keyed hashing variant

`probabilistic_hmac` runs the same model on HMAC-SHA256 hashes of every identifier. Equality survives hashing, so exact, nickname, phonetic, swapped-name and partial date levels still work (the date is hashed as year, month and day separately, and month and day share a hash domain so a day/month swap is still visible). Fuzzy similarity does not survive: Jaro-Winkler and edit distance are impossible on hashes. The cost is measured: recall falls from 0.9907 to 0.9790 in the full run, most of all for date transpositions (0.9615 to 0.8369), double-barrelled surnames (0.9727 to 0.9177) and surname typos (0.9802 to 0.9257). See [Privacy by design](privacy.md) for what hashing does and does not protect.

## 6. Free-text extraction

Case notes often say what no structured field holds: "goes by Sunny", "nee Okafor", "moved from Red Deer in 2023". The extractor turns these into three extra fields: `first_name_alias`, `last_name_alias` and `prev_community`. The `probabilistic_extraction` model adds alias levels to the name and location comparisons, for example "this record's alias equals the other record's first name".

- The default `rules` backend uses regular expressions for common phrasings, runs offline and is deterministic. On the full run it recovered every alias the notes stated (precision 0.963, recall 1.000 for first names; 1.000 and 1.000 for surnames and previous communities). The 26 extra first-name aliases come from surname notes such as "Formerly Angela Brown" on a record keyed "Anglea": the extracted name is the person's own given name, which ground truth does not label as an alias (17 of these records carry a nickname, 5 a first-name typo and 4 swapped names). They help linkage rather than harm it.
- The `anthropic` backend sends each note to Claude and parses a structured response. It is off by default because it sends text to an external service; see [Privacy by design](privacy.md).

Overall recall rose from 0.9907 to 0.9923, and recall for people who changed surname rose from 0.9272 to 0.9587.

## 7. Entity resolution

Links become people by connected components (union-find): if A links to B and B links to C, A, B and C are one person. This recovers pairs no single comparison would find, and it deduplicates within a source at the same time as it links across sources. The cost is that one false link merges two people, so the evaluation reports both pairwise metrics and how many people were recovered exactly, split, or merged.

## 8. Confidence levels

Every link carries a `confidence` value:

| Method | high | medium | low |
|---|---|---|---|
| Deterministic | rules D1 and D2 | rules D3, D4 and D5 | set per rule in the config |
| Probabilistic | match probability >= 0.99 | 0.90 to 0.99 | below 0.90 (only when the threshold is set below 0.9) |

Pairs between 0.3 and 0.9 are not linked; a stratified sample of them is written to `clerical_review_sample.csv` for human review.

## 9. Quality assessment

When ground truth is available (always for the synthetic data, sometimes for real projects through a labelled sample), `linkage evaluate` reports:

- **Precision**: linked pairs that are true, over all linked pairs. **False match rate** = 1 - precision.
- **Recall**: true pairs that were linked, over all true pairs. **Missed match rate** = 1 - recall.
- **F1**: the harmonic mean of the two.
- **People recovered exactly**: share of true people whose records form exactly one cluster that contains nobody else.
- **Subgroup metrics**: the same measures restricted to pairs that involve a record with a given error (typo, nickname, surname change, missing postal code, and so on), plus within-source and cross-source pairs. Averages hide where a method fails; this table shows it.
- **Threshold curve**: pairwise precision and recall of the raw scored pairs at each threshold.
- **Clerical review sample**: uncertain pairs, side by side, for people to judge.

Pairwise counts come from the cluster-by-person contingency table (sum of n-choose-2 over cells), so they measure the final person groups and scale to millions of records without listing pairs.

## References

- Fellegi, I. P. and Sunter, A. B. (1969). A theory for record linkage. *Journal of the American Statistical Association*, 64(328), 1183-1210.
- Splink, Ministry of Justice (UK) Analytical Services. https://github.com/moj-analytical-services/splink
- Christen, P. (2012). *Data Matching*. Springer.
