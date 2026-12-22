# FAQ

## Do I need ground truth to use this?

No. Training is unsupervised: the model learns its parameters from the data itself. Ground truth is only needed to *measure* quality. On real data the usual substitute is clerical review: judge the pairs in `clerical_review_sample.csv`, and if your team builds a labelled sample of a few hundred records, give it to `linkage evaluate` as a `truth` file.

## Which method should I use?

Start with `probabilistic` as the primary method and keep `deterministic` alongside it as a baseline. On the synthetic data the deterministic rules made almost no false links but missed about one true pair in five; the probabilistic model missed about one in a hundred at a similar false match rate. Deterministic rules are still useful when a decision must be explained rule by rule, or when there is too little data to train a model.

Add `probabilistic_extraction` when a source has free-text notes that mention other names or previous addresses. Use `probabilistic_hmac` when governance requires that the linkage step never handle readable identifiers, and accept the measured drop in recall.

## Can it deduplicate a single table?

Yes. List one source. Links within a source and across sources are found the same way.

## My data has no date of birth. Will it work?

Date of birth is a required field because it is the strongest single identifier and the main blocking key. If you truly have none, map a column that is empty for every record: the date comparison then falls to its null level and contributes nothing, and the other blocking rules still generate pairs. Expect noticeably lower quality. In the synthetic data, recall for records with a missing date of birth is 0.87 with the probabilistic model, against 0.99 overall.

## How do I choose the threshold?

Look at the threshold curve in the report and at the clerical review sample. A threshold is a policy choice: for a research extract a few false links may be acceptable to gain recall; for merging case files, false links can put one person's information in another person's file, so set it higher and review the band below it. The report shows the threshold with the best F1, but that is a starting point, not a recommendation.

## What do the Splink warnings mean?

On small data you may see "Level ... not observed in dataset, unable to train m value". Some comparison level (for example a birth year that differs by one) never appeared among the pairs used for training, so Splink uses a default value for it. It is harmless on small files. On large files it can mean a level is too narrow for your data.

## Is my data sent anywhere?

Not by default. Everything runs locally. The only exception is the optional `anthropic` extraction backend, which sends case notes to the Claude API and must be switched on explicitly; see [Privacy by design](privacy.md). The HTML report loads its chart library from a public CDN when you open it in a browser, but sends no data.

## Does the hosted demo keep uploaded files?

No. The app reads uploads into memory for the current session and writes nothing to disk. Even so, only upload synthetic or de-identified data to a public demo.

## My postal codes are not Canadian.

Set `standardize.postal_format: free`. Codes are then upper-cased and stripped of spaces and punctuation without Canadian validation, and the first three characters still act as an area key.

## Can I use my own nickname list?

Yes: `standardize.nickname_file: my_nicknames.csv` with columns `canonical,nickname,sex` (sex is M or F). Names connected through shared nicknames are grouped automatically.

## Does it read databases?

It reads tables from DuckDB and SQLite files (`path` plus `table`). For PostgreSQL, SQL Server or Oracle, export the identifier columns to CSV or Parquet, or attach the database in DuckDB and save the table to a DuckDB file. Exporting only the columns you need is also good data minimization.

## How big can the data be?

See [Performance](performance.md) for measured sizes and run times. The practical limit is the number of pairs the blocking rules generate, which the run log reports.

## Can I load the trained model into Splink directly?

Yes. `model_<method>.json` is Splink's own settings format, so `Linker(df, "model_probabilistic.json", DuckDBAPI())` reuses it, for example to score new records without retraining.

## How do I cite it?

Use the "Cite this repository" button on GitHub (from `CITATION.cff`), or the DOI of the release you used once the repository is archived on Zenodo.
