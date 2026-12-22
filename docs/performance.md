# Performance

Measured sizes and run times, so you can judge whether the tool fits your data before you try it.

## Test machine

| | |
|---|---|
| Processor | Intel Core i7-6700 (2015), 4 cores, 8 threads, 3.4 GHz |
| Memory | 32 GB |
| Operating system | Windows 10 |
| Software | Python 3.12.7, Splink 4.0.17, DuckDB 2.0.1, pandas 3.1.2 |

Each figure is from a single run with nothing else running, on the synthetic data at seed 42. Seconds inside `run` come from `run_log.json` (`seconds` for each method, `total_seconds` for the whole step); whole-step times were measured from outside and include starting Python. Times vary between repeated runs: the demo's run step took 36.1 seconds in one run and 41.2 in the next, so treat differences of 15 percent or less as noise.

## Run times

| Data | Records | Command | Generate | Run | Evaluate | Report |
|---|---|---|---|---|---|---|
| Committed sample | 1,600 | `linkage run --config configs/sample.yaml` | (committed) | 26.8 s | 3.4 s | 2.2 s |
| Demo | 8,000 | `make demo` | 3.4 s | 44.1 s | 6.5 s | 2.6 s |
| Full | 80,000 | `make full` | 13.8 s | 89.7 s | 30.0 s | 3.4 s |
| Scale test | 160,000 | `make scale` | 32 s | 112 s | 57 s | not run |

The demo's four steps together took 57 seconds and the full run's four steps 137 seconds. The scale test runs three methods, without the keyed-hash method; its three steps took 201 seconds.

Seconds for each method inside the run step:

| Method | Sample (1,600) | Demo (8,000) | Full (80,000) | Scale (160,000) |
|---|---|---|---|---|
| Deterministic rules | 0.40 | 0.58 | 2.42 | 4.77 |
| Probabilistic | 9.08 | 13.21 | 22.44 | 34.40 |
| Probabilistic with extraction | 8.50 | 13.43 | 20.98 | 34.38 |
| Probabilistic on keyed hashes | 5.69 | 12.29 | 25.12 | not run |
| Extraction from notes (rules) | 0.08 | 0.36 | 3.19 | 7.25 |
| Whole run step | 24.19 | 41.23 | 86.85 | 106.62 |

At 80,000 records the rest of the run step, about 16 seconds, is extraction (3 seconds), reading and standardizing the sources (about 10 seconds, measured separately) and writing the outputs.

## What drives the time

- **Probabilistic training has a fixed cost.** Estimating the model (random sampling for u probabilities, two expectation maximization passes) takes several seconds even for 1,600 records, so small runs are not much faster than medium ones.
- **Blocking decides the rest.** The number of pairs the blocking rules generate grows faster than the number of records, because non-matching pairs within a block grow with the square of the block's size:

| Data | Records | Possible pairs | Pairs compared | Share compared |
|---|---|---|---|---|
| Sample | 1,600 | 1,279,200 | 3,608 | 0.28% |
| Demo | 8,000 | 31,996,000 | 14,530 | 0.045% |
| Full | 80,000 | 3,199,960,000 | 489,785 | 0.015% |
| Scale test | 160,000 | 12,799,920,000 | 1,758,539 | 0.014% |

Doubling the records from 80,000 to 160,000 multiplied the pairs compared by 3.6 but the probabilistic time only by 1.5, largely because part of that time is the fixed cost of training.

- **Keyed hashing adds a little.** The hashed method first hashes every identifier, each distinct value once: 2.4 seconds for 80,000 records.
- **Extraction with Claude is slower and billed.** The figures above use the offline `rules` backend, which handles about 3,000 notes a second. The Claude backend makes one API call per distinct note, so its time depends on the network and on API rate limits; results are cached in `extraction_cache.jsonl`, so a rerun on the same notes makes no calls.

## Quality does not degrade with size

| Data | Records | Deterministic F1 | Probabilistic F1 | With extraction F1 |
|---|---|---|---|---|
| Demo | 8,000 | 0.8917 | 0.9958 | 0.9969 |
| Full | 80,000 | 0.8930 | 0.9947 | 0.9955 |
| Scale test | 160,000 | 0.8950 | 0.9939 | 0.9949 |

At 160,000 records (54,722 people, 215,515 true pairs) the probabilistic model with extraction has precision 0.9987 and recall 0.9911. Reproduce with `make scale` (or `linkage synth --out data/synthetic/scale --population 60000 --scale 2.0`, then `run` and `evaluate` with `configs/scale.yaml`).

## Docker

The same demo inside the Docker image (`docker run --rm alberta-record-linkage`: Linux, Python 3.12.16, Docker Desktop on the same Windows machine) produced identical scores. Its run step took 30.2 seconds and the four steps 47 seconds including container start-up, faster than the native Windows run. A first container run, started just after Docker Desktop itself, took 59.7 seconds for the run step.

## Not measured

- **Memory.** Peak memory use was not measured. All runs above completed on the 32 GB machine described at the top.
- **More than 160,000 records.** Larger data has not been tested. Before linking millions of records, expect to tighten the birth date blocking rule (for example, birth date and first initial), and to replace the row-by-row Python standardization with vectorized code.
