# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [semantic versioning](https://semver.org/).

## [0.1.0] - Unreleased

### Added

- Seeded synthetic generator for three cross-sector sources (health visits, social services, housing supports) from one population, with documented error rates and a separate ground-truth file.
- Standardization of names, sex-aware nickname groups, dates of birth, Canadian postal codes and communities, with Soundex, NYSIIS and Double Metaphone keys.
- Deterministic linkage with an ordered, configurable rule table.
- Fellegi-Sunter probabilistic linkage with Splink on DuckDB, with explicit SQL comparison levels, EM training and blocking analysis.
- Free-text extraction of aliases and previous communities: an offline rule-based backend and an opt-in Claude backend.
- Keyed hashing (HMAC-SHA256) variant with measured quality cost.
- Separation of identifiers and content, a master person index with opaque keys, and content tables keyed by person.
- Confidence levels for every link and a clerical review sample of uncertain pairs.
- Evaluation against ground truth: pairwise precision, recall and F1, entity recovery, subgroup metrics, threshold curves, extraction scores.
- HTML linkage quality report, JSON run log, and the `linkage` command line tool.
- CSV, Parquet, DuckDB and SQLite sources configured through YAML.
- Streamlit web demo, in-memory Python API, Dockerfile and documentation site.
