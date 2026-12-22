# Contributing

Thank you for considering a contribution. Bug reports, questions, documentation fixes and code are all welcome.

## Set up

```bash
git clone https://github.com/delowarcse/alberta-record-linkage
cd alberta-record-linkage
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev,app]"
```

## Check your change

```bash
make lint      # ruff check and format check
make test      # pytest with coverage
make demo      # full pipeline on 8,000 synthetic records, about a minute
```

On Windows without `make`, run the commands from the Makefile directly, for example `python -m pytest --cov`.

The end-to-end tests train Splink models and take about two minutes. While iterating, run one file: `python -m pytest tests/test_standardize.py`.

## Submit

1. Open an issue first for anything larger than a small fix, so we can agree on the approach.
2. Create a branch, make focused commits with clear messages, and add or update tests.
3. Keep the rules of the project:
   - synthetic or public data only; never commit real personal information;
   - every number in the README or docs must come from running the code;
   - linkage must keep working fully offline; anything that calls an external service is opt-in;
   - plain ASCII in documentation.
4. Open a pull request and fill in the template. CI must pass.

## Good first issues

Issues labelled `good first issue` are small and self-contained, with pointers to the files involved. Comment on one to claim it.

## Releasing (maintainers)

1. Update `CHANGELOG.md` and the version in `pyproject.toml` and `src/linkage/__init__.py`.
2. Tag `vX.Y.Z` and publish a GitHub release. The release workflow builds the package and publishes it to PyPI through trusted publishing, and Zenodo archives the release with a DOI.
