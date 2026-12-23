# alberta-record-linkage

[![CI](https://github.com/delowarcse/alberta-record-linkage/actions/workflows/ci.yml/badge.svg)](https://github.com/delowarcse/alberta-record-linkage/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Docs](https://img.shields.io/badge/docs-mkdocs-blue.svg)](https://delowarcse.github.io/alberta-record-linkage/)

Links records about the same people across public-sector data sources that share no common identifier, measures how accurate the linkage is, and keeps personal identifiers apart from program data throughout.

**Try it online:** the hosted demo app is being deployed. Until it is, `make app` runs the same app locally on the committed sample data.

## Why this matters

Alberta's public programs keep separate records about the same people: a health visit, a social services file, a housing support. Questions that cut across programs, such as how many people use more than one service, or whether housing support changes emergency department use, need those records linked, and there is rarely a shared identifier to link them on. Linkage then rests on names, birth dates and addresses that each system spells, formats and updates differently. When it goes wrong, it goes wrong unevenly: people who changed their surname, use a preferred name or have incomplete records are the easiest to miss, so a careless linkage undercounts exactly the groups a cross-program question is often about. And a linkage process that copies identifiers to every analyst who needs the linked data creates privacy risk that the analysis never required.

## What it does

- **Reads each custodian's data as it is.** CSV, Parquet, DuckDB or SQLite sources with their own column names, date formats and codes, mapped through one YAML config.
- **Standardizes identifiers.** Accents, punctuation, titles, sex codes, postal codes and community spellings; nickname resolution within sex; Soundex, NYSIIS and Double Metaphone keys.
- **Links with two families of methods.** Ordered deterministic rules for transparent, high-confidence links, and a Fellegi-Sunter probabilistic model (Splink on DuckDB) trained without labelled data.
- **Reads case notes.** Extracts aliases, previous surnames and previous communities from free text, offline by default, with an optional Claude backend.
- **Builds a master person index.** Clusters links into persons and joins content back through an opaque person key, so analysts never need the identifiers.
- **Protects identifiers.** Separates identifiers from content as soon as data is read, and can link on keyed hashes (HMAC-SHA256) instead of raw identifiers, with the quality cost measured.
- **Measures quality.** Precision, recall and F1 against ground truth, overall and for subgroups such as people with a surname change, a threshold trade-off, and a clerical review sample for real data where the truth is unknown.
- **Documents every run.** An HTML quality report and a JSON run log with every count, setting and version needed to reproduce it.

## What the output looks like

The HTML quality report written by `linkage report` (screenshots from the full synthetic run):

![Summary table of linkage quality by method](docs/img/report_summary.png)

![Distribution of match weights for matching and non-matching pairs](docs/img/report_match_weights.png)

![Recall by subgroup for each method](docs/img/report_subgroups.png)

## Quick start

Python 3.10 or later.

```bash
git clone https://github.com/delowarcse/alberta-record-linkage
cd alberta-record-linkage
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
make demo
```

`make demo` generates 8,000 synthetic records in three sources, links them with all four methods, scores them against ground truth and writes `outputs/demo/report.html`. It takes about a minute on a 2015 quad-core desktop and needs no credentials or network. Without `make` (for example on Windows), run the steps directly:

```bash
python -m linkage synth --out data/synthetic/demo --population 3000 --scale 0.1
python -m linkage run --config configs/demo.yaml
python -m linkage evaluate --config configs/demo.yaml
python -m linkage report --config configs/demo.yaml
```

To link your own files, start from a config template and follow the [ten-minute tutorial](docs/tutorial-own-data.md):

```bash
linkage init --out linkage.yaml    # then edit the paths and column names
linkage run --config linkage.yaml
```

Other ways to run it: `pip install "git+https://github.com/delowarcse/alberta-record-linkage"` installs the package and the `linkage` command; `make app` starts the upload-two-CSVs web app (after `pip install -e ".[app]"`); and the `Dockerfile` runs the demo with no local Python. See [Getting started](docs/getting-started.md).

## Method

The pipeline, in order. [Linkage methods](docs/linkage-methods.md) explains each step in detail.

1. **Separate identifiers from content.** Each source is split as it is read. Linkage sees only names, birth dates, sex, postal codes, communities and case notes; content is joined back at the end through the master person index.
2. **Standardize.** Differences that say nothing about identity are removed. Nicknames are resolved to a canonical name within sex, and a nickname used by both sexes (Chris, Alex) is resolved only when sex is known, because guessing creates false matches.
3. **Deterministic rules.** Five ordered exact-match rules, from exact name and birth date to swapped first and last names. Each link records the rule that made it and a confidence level. Rules are easy to explain and rarely wrong, but they miss a pair when a typo combines with another difference, after a surname change, or when the birth date is missing.
4. **Probabilistic linkage.** A Fellegi-Sunter model scores how much each comparison (name similarity, birth date, sex, postal code, community) shifts the odds that two records belong to the same person. Splink estimates the parameters from the data itself, by random sampling and expectation maximization, so no labelled pairs are needed. Four blocking rules limit the comparisons to 489,785 of the 3.2 billion possible pairs in the full run. Pairs with match probability 0.9 or more become links.
5. **Extraction from notes.** Aliases and previous communities found in case notes become extra comparison levels, for example "this record's previous surname equals that record's surname".
6. **Clustering.** Links are resolved into persons by connected components, which also joins two records linked only through a third. The trade-off: one false link merges two people, so the evaluation counts merged clusters as well as pairs.
7. **Keyed hashing.** The same model can run on HMAC-SHA256 hashes of every identifier. Equality survives hashing, fuzzy similarity does not, and the cost is reported.
8. **Evaluation.** Pairwise precision and recall over every pair placed in the same person, by subgroup and across thresholds, plus a stratified clerical review sample of uncertain pairs (match probability 0.3 to 0.9 by default).

Design choices worth knowing: Splink on DuckDB runs on a laptop with no database server; the default threshold of 0.9 favours precision, while the best F1 on the synthetic data is at 0.5 to 0.6; and nothing was tuned on the evaluation data.

## Results

All numbers come from one run of the code on synthetic data with seed 42: 80,000 records of 27,420 people in three sources, with 107,863 true pairs. To reproduce them:

```bash
make full          # or the synth, run, evaluate and report commands with configs/default.yaml
```

| Method | Precision | Recall | F1 | Persons found (true: 27,420) | Seconds |
|---|---|---|---|---|---|
| Deterministic rules | 0.9999 | 0.8067 | 0.8930 | 34,791 | 2.42 |
| Probabilistic | 0.9987 | 0.9907 | 0.9947 | 27,848 | 22.44 |
| Probabilistic with extraction | 0.9987 | 0.9923 | 0.9955 | 27,783 | 20.98 |
| Probabilistic on keyed hashes | 0.9983 | 0.9790 | 0.9886 | 28,338 | 25.12 |

**The probabilistic model finds the people the rules miss.** Recall for the true pairs that involve each kind of difference:

| Subgroup | True pairs | Deterministic | Probabilistic | With extraction |
|---|---|---|---|---|
| Surname change | 4,435 | 0.1590 | 0.9272 | 0.9587 |
| Preferred name | 3,265 | 0.1455 | 0.9504 | 0.9645 |
| Birth date digits transposed | 5,771 | 0.2022 | 0.9615 | 0.9631 |
| Missing birth date | 2,080 | 0.0000 | 0.8692 | 0.8712 |
| Last name typo | 8,350 | 0.4180 | 0.9802 | 0.9818 |

**Extraction helps most where notes say what fields do not.** "With extraction" uses the offline `rules` backend, not an LLM. It adds 0.16 recall points overall, 3.15 for people with a surname change and 1.41 for people with a preferred name, with no loss of precision. Scored on its own, it recovered every alias the notes stated (precision 0.963 for first-name aliases, 1.000 for previous surnames and communities).

**Hashing costs 1.17 recall points.** Linking on keyed hashes instead of raw identifiers lowers recall from 0.9907 to 0.9790, most of all for transposed birth dates (0.9615 to 0.8369), because hashes can only be compared for equality.

The model's estimate of the share of record pairs that match (3.32e-05) is close to the true share (3.37e-05), a useful check on a model trained without labels. [Results](docs/results.md) has the full tables: person-level scores, the threshold curve, every subgroup, the rule tiers, the blocking counts, and the smaller demo and sample runs.

## Data

All data is synthetic and generated in this repository by `linkage synth`, which is seeded, so `--seed 42` always produces the same records. Nothing comes from a real person, and no external dataset is downloaded.

- **Names** come from the [Faker](https://github.com/joke2k/faker) library's Canadian locale (`en_CA`, MIT licence).
- **Communities and postal code prefixes** come from a small table compiled by hand for this project (`src/linkage/data/alberta_places.csv`): 30 Alberta communities with their forward sortation areas and rough population weights. Postal codes combine a real prefix with a random suffix, so they may match a real code by chance but point to no real address.
- **Errors** are added at documented rates: typos, nicknames, preferred names, surname changes, transposed birth dates, moves, missing values and swapped names. The [data dictionary](docs/data-dictionary.md) lists every field, error and rate.
- **Ground truth** (`ground_truth.csv`) records the true person behind each record and the errors applied, which is what makes the evaluation possible.
- **A small sample** of 1,600 records is committed in `data/sample/` for the web app and tests.

## Governance and privacy

The tool applies privacy by design in what it does by default:

- **Separation.** Identifiers and content are split when data is read. The master person index holds only an opaque person key and record ids, and the linked content tables carry no identifiers.
- **Data minimization.** Linkage uses only the identifying fields the config names; every other column stays in the content tables.
- **Offline by default.** Nothing leaves the machine unless the Claude extraction backend is switched on in the config, which sends case-note text to the Anthropic API. The backend used is recorded in the run log.
- **Keyed hashing.** The hashing key comes from an environment variable. The built-in demo key works only when the config explicitly allows it (`privacy.allow_demo_key`), as the synthetic-data configs do.
- **Documentation.** Every run writes a log of inputs, record counts, settings, versions and results, and a clerical review sample, so a linkage can be reviewed and reproduced.

In Alberta, public bodies collect, use and disclose personal information under the Protection of Privacy Act (POPA) and answer access requests under the Access to Information Act (ATIA); health information is governed by the Health Information Act. This tool does not make a linkage project compliant with any of them. Authority to link, privacy impact assessments, information sharing agreements and access controls are decisions for the organizations involved. [Privacy by design](docs/privacy.md) describes what the tool protects and what it does not.

## Limitations and next steps

- **Synthetic data is easier than real data.** The errors follow known rules at known rates. Real records have errors these rules do not produce, such as placeholder names and default birth dates, so expect lower scores and measure them with the clerical review sample.
- **The extraction results are optimistic.** The rule-based extractor was written knowing the phrasings the generator uses. The Claude backend (Claude Opus 5.5) was scored on the 1,053 demo notes for US$2.28: it matched the rules on previous surnames and communities but found 68 of 75 first-name aliases against 75 of 75, mostly missing legal names written as "Name on health card: ...", and linkage F1 was the same (0.9969). See [the results page](docs/results.md#claude-backend-on-the-demo-notes).
- **Keyed hashing is not full privacy-preserving record linkage.** Anyone with the key can hash candidate names and compare. Bloom filter encodings would allow fuzzy comparison without revealing identifiers, at the cost of more complex key management.
- **Connected components can chain errors.** In the full run, 17 of the 27,783 clusters from the primary method merge two or more people. Splitting clusters at weak links is a possible improvement.
- **Scale.** Tested up to 160,000 records (see [Performance](docs/performance.md)). Standardization runs row by row in Python, and the birth-date blocking rule grows quickly with data size; both need work before millions of records.
- **Not tested on real data.** It is a working tool and a reference implementation, not a validated production system.

## Documentation

The [documentation site](https://delowarcse.github.io/alberta-record-linkage/) covers [getting started](docs/getting-started.md), [linking your own data](docs/tutorial-own-data.md), the [configuration reference](docs/configuration.md), [linkage methods](docs/linkage-methods.md), [results](docs/results.md), [privacy by design](docs/privacy.md), the [data dictionary](docs/data-dictionary.md), [performance](docs/performance.md), the [FAQ](docs/faq.md) and the [adoption plan](docs/adoption.md).

## Contributing, citing and licence

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md), the [code of conduct](CODE_OF_CONDUCT.md) and the [security policy](SECURITY.md). To cite this software, use [CITATION.cff](CITATION.cff) or the "Cite this repository" button on GitHub. Released under the [MIT licence](LICENSE).

## Author

Delowar Hossain, PhD. [linkedin.com/in/delowar-hossain-phd-2bb479b9](https://www.linkedin.com/in/delowar-hossain-phd-2bb479b9)
