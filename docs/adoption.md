# Adoption plan

This tool is only useful if people other than the author use it. This page names who it is for, what they would use it for, and how the author will put it in front of them and learn from them.

## Target users and use cases

### Data custodians and linkage units in health and social services

Examples: research data linkage units, provincial ministries, health research groups.

1. Link program records that share people but no common identifier, with documented linkage quality for each release.
2. Produce a master person index and content extracts under the separation principle, so analysts never receive identifiers.
3. Compare deterministic rules already in use against a probabilistic model on the same data, with subgroup metrics that show who each method misses.

### Nonprofits and municipalities

Examples: community agencies coordinating housing or income support, municipal social programs, food banks with several sites.

1. Deduplicate a client list built from several intake forms or sites.
2. Count unique people served across programs for funders, without exporting names.
3. Find clients registered twice under a nickname, preferred name or changed surname.

### Researchers and students

Examples: university groups that prepare linked datasets, students learning record linkage.

1. Prepare a linked analysis file with a reproducible run log for the methods section of a paper.
2. Teach Fellegi-Sunter linkage with synthetic data where the truth is known and every error type is labelled.
3. Benchmark a new comparison or blocking idea against the same seeded data.

## Announce

- A LinkedIn post with a 60-second screen recording: the web demo linking two files, then the quality report.
- Short posts in communities where linkage practitioners gather: the International Population Data Linkage Network, Alberta and Canadian open data and public-sector data groups, the Splink discussions on GitHub.
- One blog post that explains the method and the results on synthetic data, including where the model fails (missing dates of birth, swapped names).

## Offer it to real organizations

- Approach one or two organizations, for example a nonprofit that keeps client lists in spreadsheets and a university research group, and offer a free working session: run the tool on a sample of their de-identified or synthetic-equivalent data, on their own machine, with no data leaving their premises.
- Record what they needed and what got in the way as GitHub issues, tagged `user-feedback`.

## Track

| Signal | Where |
|---|---|
| Installs | PyPI download statistics |
| Interest | GitHub stars, forks, watchers |
| Use | Issues and discussions opened by people other than the author |
| Contribution | Pull requests from others; "good first issue" uptake |
| Citation | Zenodo DOI citations, mentions in reports and papers |

Review these monthly for the first six months and adjust the roadmap to what users ask for, not what is most interesting to build.
