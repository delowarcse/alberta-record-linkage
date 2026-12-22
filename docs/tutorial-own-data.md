# Link your own data in 10 minutes

This walk-through links two tables that share people but no common id. It uses two files from the repository's synthetic sample as stand-ins for your own data, so every command below can be run as is. Replace the file names and column names with yours when you are ready.

You need Python 3.10 or later and about 10 minutes.

## 1. Install and make a working folder

```bash
pip install alberta-record-linkage
# Before the first PyPI release, install from GitHub instead:
# pip install "git+https://github.com/delowarcse/alberta-record-linkage"
mkdir my-linkage
cd my-linkage
mkdir data
```

Put your two files in `data/`. For this walk-through, download the sample files:

```bash
curl -L -o data/health_visits.csv https://raw.githubusercontent.com/delowarcse/alberta-record-linkage/main/data/sample/health_visits.csv
curl -L -o data/housing_supports.csv https://raw.githubusercontent.com/delowarcse/alberta-record-linkage/main/data/sample/housing_supports.csv
curl -L -o data/ground_truth.csv https://raw.githubusercontent.com/delowarcse/alberta-record-linkage/main/data/sample/ground_truth.csv
```

## 2. Look at your columns

Open each file and note which columns hold the first name, last name, date of birth and, if you have them, sex, postal code and community. Note the date format and any codes.

| | health_visits.csv | housing_supports.csv |
|---|---|---|
| id | record_id | record_id |
| first name | given_name | fname |
| last name | surname | lname |
| date of birth | birth_date, `1973-11-09` | date_of_birth, `19731109` |
| sex | gender, `M` / `F` | sex_code, `1` / `2` |
| postal code | postal_code | postcode |
| community | community | municipality |

## 3. Write the config

Create a template, then edit it:

```bash
linkage init --out linkage.yaml
```

Replace its contents with the mapping from step 2 (the template's comments explain every key):

```yaml
run_name: tutorial
output_dir: outputs
seed: 42

sources:
  - name: health_visits
    path: data/health_visits.csv
    id_column: record_id
    columns:
      first_name: given_name
      last_name: surname
      dob: birth_date
      sex: gender
      postal_code: postal_code
      community: community
    dob_format: "%Y-%m-%d"

  - name: housing_supports
    path: data/housing_supports.csv
    id_column: record_id
    columns:
      first_name: fname
      last_name: lname
      dob: date_of_birth
      sex: sex_code
      postal_code: postcode
      community: municipality
    dob_format: "%Y%m%d"
    sex_values: {"1": M, "2": F}

methods: [deterministic, probabilistic]
primary_method: probabilistic
```

Left of each colon is the linkage field the tool understands; right is your column name. Paths are relative to the config file. If a column or file is wrong, the next command stops with a message that names it and lists the columns it found.

## 4. Run

```bash
linkage run --config linkage.yaml
```

On the sample this takes about 15 seconds:

```text
Loading 2 source(s)
  1,200 records standardized
Running deterministic
  1,661 links, 444 persons, 0.47 s
Running probabilistic
  2,012 links, 334 persons, 10.78 s
Done in 11.65 s. Outputs in .../my-linkage/outputs
```

With small files Splink may print warnings such as "Level ... not observed in dataset, unable to train m value". They mean some rare situation (for example a birth year that differs by one) never occurred in the training pairs, so a default value is used for it. They are expected on small data; see the [FAQ](faq.md).

## 5. Read the results

In `outputs/`:

- `master_person_index.csv`: one row per record with the `person_key` it was assigned. Records with the same key are the same person. This file has no names or dates, so it can be shared with the people who analyse content.
- `links_probabilistic.csv`: every linked pair with its match probability and a `confidence` of high (probability of at least 0.99) or medium (0.9 to 0.99).
- `clerical_review_sample.csv`: pairs the model was unsure about (probability 0.3 to 0.9), side by side, with an empty `reviewer_decision` column. Reviewing these is the best way to check the result on real data.
- `linked_content/<source>.csv`: each source's other columns with the person key added.
- `run_log.json`: everything needed to reproduce and audit the run.

## 6. Check the threshold

Open `clerical_review_sample.csv` and judge 20 or 30 pairs. If most pairs just below 0.9 are true matches, the threshold can go down (set `probabilistic.threshold: 0.8`); if pairs above it look wrong, raise it. Rerun after each change.

If you have known true matches, for example a sample your team has checked, add a `truth` section and evaluate. The sample comes with one:

```yaml
truth:
  path: data/ground_truth.csv
```

```bash
linkage evaluate --config linkage.yaml
linkage report --config linkage.yaml
```

```text
deterministic              precision 1.0000  recall 0.8100  f1 0.8950
probabilistic              precision 1.0000  recall 0.9927  f1 0.9964
```

Then open `outputs/report.html` for the threshold trade-off, the match weight distribution and quality by subgroup.

## Next steps

- One table with duplicates? List a single source; the tool deduplicates it.
- Data in a database? Point `path` at a DuckDB or SQLite file and add `table:`.
- Free-text notes? Map a `notes` column and add `probabilistic_extraction` to `methods`.
- Different nicknames or a non-Canadian postal format? See the [configuration reference](configuration.md).
