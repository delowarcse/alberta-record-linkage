# Getting started

## Install

Python 3.10 or later.

```bash
pip install alberta-record-linkage
```

Before the first PyPI release, or to get the latest code:

```bash
pip install "git+https://github.com/delowarcse/alberta-record-linkage"
```

Optional extras:

| Extra | Adds | Install |
|---|---|---|
| `app` | the upload-two-CSVs web app (Streamlit) | `pip install "alberta-record-linkage[app]"` |
| `anthropic` | the opt-in Claude extraction backend | `pip install "alberta-record-linkage[anthropic]"` |
| `docs` | MkDocs Material, to build this site | `pip install "alberta-record-linkage[docs]"` |

### From source (to run the demo and tests)

```bash
git clone https://github.com/delowarcse/alberta-record-linkage
cd alberta-record-linkage
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

### With Docker (no Python needed)

```bash
docker build -t alberta-record-linkage .
mkdir -p outputs
docker run --rm -v "$PWD/outputs:/app/outputs" alberta-record-linkage    # runs the demo
docker run --rm -v "$PWD:/work" -w /work alberta-record-linkage linkage run --config my_config.yaml
```

The first `docker run` writes the demo outputs, including `outputs/demo/report.html`, to the `outputs` folder. The second links your own data: it mounts the current folder at `/work`, so paths in the config work as they do on your machine. The container runs as an unprivileged user (uid 1000). On Linux, add `--user "$(id -u):$(id -g)"` after `--rm` so the files it writes belong to you.

## Run the demo

```bash
make demo
```

`make` is not installed on Windows by default; run the four steps directly instead:

```bash
python -m linkage synth --out data/synthetic/demo --population 3000 --scale 0.1
python -m linkage run --config configs/demo.yaml
python -m linkage evaluate --config configs/demo.yaml
python -m linkage report --config configs/demo.yaml
```

This generates 8,000 synthetic records in three sources, links them with all four methods, scores them against ground truth and writes `outputs/demo/report.html`. It takes about a minute on a 2015 quad-core desktop. The evaluate step prints:

```text
deterministic              precision 1.0000  recall 0.8045  f1 0.8917
probabilistic              precision 0.9994  recall 0.9921  f1 0.9958
probabilistic_extraction   precision 0.9994  recall 0.9944  f1 0.9969
probabilistic_hmac         precision 0.9983  recall 0.9882  f1 0.9932
```

`make full` does the same at full size (80,000 records) and produces the numbers in [Results](results.md).

## Commands

| Command | What it does |
|---|---|
| `linkage synth --out DIR [--seed N] [--population N] [--scale X]` | Generate seeded synthetic sources and ground truth |
| `linkage init [--out FILE]` | Write a commented config template for your own data |
| `linkage run --config FILE` | Standardize, extract, link, cluster and write outputs |
| `linkage evaluate --config FILE` | Score a finished run against ground truth |
| `linkage report --config FILE [--out FILE]` | Write the HTML quality report |

`python -m linkage ...` works the same as `linkage ...`.

## Use it from Python

```python
import pandas as pd
from linkage.config import SourceConfig
from linkage.pipeline import link_in_memory

a = pd.read_csv("program_a.csv", dtype=str)
b = pd.read_csv("program_b.csv", dtype=str)
cols_a = {"first_name": "first", "last_name": "last", "dob": "birth_date"}
cols_b = {"first_name": "given", "last_name": "family", "dob": "dob"}
result = link_in_memory(
    [
        (a, SourceConfig(name="a", path="a.csv", id_column="id", columns=cols_a)),
        (b, SourceConfig(name="b", path="b.csv", id_column="id", columns=cols_b,
                         dob_format="%d/%m/%Y")),
    ],
    method="probabilistic",
    threshold=0.9,
)
result.links      # linked pairs with match probability
result.clusters   # unique_id -> cluster_id
```

Nothing is written to disk. Next: [link your own data](tutorial-own-data.md).
