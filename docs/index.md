# alberta-record-linkage

Privacy-by-design record linkage for cross-sector administrative data.

Public programs keep separate records about the same people: a health visit, a social services file, a housing support. Without a shared identifier, answering "how many people use more than one of these services?" means linking records on names, dates of birth and addresses that are spelled, formatted and kept up to date differently in each system. This tool does that linkage, measures how well it worked, and keeps identifiers away from everything else while it does.

## What it does

- Reads CSV, Parquet, DuckDB or SQLite sources, each with its own column names, date format and codes, mapped through one YAML config.
- Standardizes names, dates, sex codes, postal codes and communities, resolves nicknames and builds phonetic keys.
- Links records with ordered deterministic rules and with a Fellegi-Sunter probabilistic model (Splink on DuckDB), and resolves the links into a master person index.
- Extracts aliases and previous communities from free-text case notes, offline by default, with an optional Claude backend.
- Keeps identifiers and content apart, can link on keyed hashes instead of raw identifiers, and reports what that costs in quality.
- Scores linkage quality against ground truth: precision, recall and F1 overall and by subgroup, a threshold trade-off, and a clerical review sample for real data where the truth is unknown.
- Writes an HTML quality report and a JSON run log with every count, setting and version needed to reproduce a run.

## Results in brief

On 80,000 synthetic records of 27,420 people (seed 42), the probabilistic model with extraction reaches precision 0.9987 and recall 0.9923, against 0.9999 and 0.8067 for exact deterministic rules. [Results](results.md) has the full tables, the subgroup breakdown and the commands to reproduce them.

![Linkage quality report summary](img/report_summary.png)

## Where to start

- [Getting started](getting-started.md): install, run the demo, read the outputs.
- [Link your own data](tutorial-own-data.md): a ten-minute walk through a config for two files of your own.
- [Configuration](configuration.md): every setting, with defaults.
- [Linkage methods](linkage-methods.md): how each step works and how to read the scores.
- [Privacy by design](privacy.md): what the tool does to protect identifiers, and what it does not do.
- [Performance](performance.md): tested sizes and run times.
- [FAQ](faq.md).

All data in this project is synthetic. Nothing here comes from a real person.
