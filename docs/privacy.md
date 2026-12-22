# Privacy by design

Record linkage exists to bring together information about people, so it carries more privacy risk than most analytics. This page explains how the tool is built to use as little identifiable information as possible, where it falls short, and what a real project still needs to do. It describes engineering practice, not legal advice.

## Data minimization

- **Only linkage fields are read as identifiers.** The config names the identifier columns (name, date of birth, sex, postal code, community, notes). Nothing else is standardized, compared or written to linkage outputs.
- **Optional fields stay optional.** The model only builds comparisons for fields that are supplied. If sex or postal code is not needed for acceptable quality, leave it out of the config and the data never enters the pipeline.
- **Outputs carry no identifiers by default.** The master person index holds an opaque person key, the source name and the record id. Links and clusters use record ids. The only output that contains identifiers is `clerical_review_sample.csv`, which exists for people inside the linkage unit to review uncertain pairs.
- **Free text never leaves the identifier side.** Case notes are treated as identifiers because they routinely contain names and places. They are read for extraction and are never written to any output.

## The separation principle

Linkage units in Canada and Australia commonly separate the people who see identifiers from the people who see content:

1. Custodians send identifiers to the linkage unit and content to the analysts, each keyed by a record id.
2. The linkage unit links identifiers and returns a key file (record id to person key) without content.
3. Analysts join content on record id to the person key. They never see a name or date of birth.

The tool follows the same split in code. `privacy.split_identifiers` divides every source into an identifier table and a content table at the moment it is read. Linkage only receives the identifier tables. At the end, `master_person_index.csv` (person key, source, record id) and `linked_content/<source>.csv` (person key plus the source's content columns) are written; neither contains identifiers. In a real deployment the two halves would run in different places, held by different people; the tool makes that split explicit so it is easy to keep.

## Keyed hashing (HMAC)

The `probabilistic_hmac` method replaces every identifier with an HMAC-SHA256 hash computed with a secret key before linkage, so the linkage step itself never handles a readable name or date.

How to use it:

```bash
# Generate a key once and share it only between the custodians that hash data.
python -c "import secrets; print(secrets.token_hex(32))"
export LINKAGE_HMAC_KEY=<the key>          # PowerShell: $env:LINKAGE_HMAC_KEY="<the key>"
linkage run --config my_config.yaml        # with probabilistic_hmac in methods
```

What it protects against:

- someone who obtains the hashed records but not the key cannot read them or confirm a guessed name, because the hash depends on the key;
- values hashed for different fields cannot be cross-matched by accident, because each field family has its own domain prefix.

What it does **not** protect against:

- anyone holding the key can hash a list of common names and dates and look them up (a dictionary attack). The key must never travel with the hashed data;
- frequency analysis: the most common hash in a surname column is probably the most common surname. Hashing is pseudonymization, not anonymization;
- anything about the person that can be inferred from the content data.

Methods built for stronger guarantees exist, such as Bloom filter encodings with hardening or secure multi-party computation; they are listed under next steps in the README.

**The quality cost, measured.** Hashing removes fuzzy comparisons (Jaro-Winkler, edit distance). On the full synthetic run, recall fell from 0.9907 (plain probabilistic) to 0.9790 (hashed), precision from 0.9987 to 0.9983, and the share of people recovered exactly from 0.9827 to 0.9654. Errors that fuzzy matching usually absorbs suffer most: date-of-birth digit transpositions (recall 0.9615 to 0.8369) and surname typos (0.9802 to 0.9257). That trade-off is a decision for the data governance owners, and the run log gives them the numbers to make it.

The built-in demo key (`privacy.allow_demo_key: true`) exists only so the synthetic demo runs without setup. The run prints a warning when it is used. Never enable it for real data.

## External services

By default the tool runs fully offline: standardization, extraction, model training and reporting need no network access, apart from the report loading its chart library from a CDN when opened (the tables work without it).

The only feature that sends data out is the optional `anthropic` extraction backend, which sends each case note to the Claude API. It is off unless `extraction.backend: anthropic` is set and the optional dependency is installed. Before turning it on for real data, a project would need, at minimum, a privacy impact assessment covering the disclosure, an agreement with the provider that permits it, and the approval of the custodian. For most real deployments the offline `rules` backend, extended with local phrasings, is the safer choice.

## Alberta context

Public bodies in Alberta handle personal information under the Protection of Privacy Act (POPA), and access requests under the Access to Information Act (ATIA). Linking records across programs is a use of personal information that a public body needs authority for. Health information held by custodians falls under the Health Information Act. A real linkage project built with this tool would still need, among other things:

- the authority to collect, use and disclose each source for the linkage purpose;
- a privacy impact assessment where one is required, and the approval of the privacy office;
- data sharing agreements between custodians and the linkage unit;
- access controls that keep identifiers and content in separate hands;
- retention and destruction rules for the identifier tables, key files and clerical review samples.

This repository uses only synthetic data and makes no claim about compliance of any particular deployment.

## Synthetic data only

Every person in this repository is fake. Names come from the Faker library's Canadian locale, dates of birth and postal codes are random, and the generator is seeded so the data can be recreated exactly. Postal codes use real Alberta forward sortation areas with random local delivery units; they may coincide with real codes by chance but are not linked to any real address or person.
