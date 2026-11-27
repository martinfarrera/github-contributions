# GitHub Contributions

A standard-library-only Python data-science pipeline for dated GitHub contribution counts. Validate observations, compute descriptive statistics, and generate a green SVG contribution calendar from the **same data**. Use a deterministic demo, a local CSV, or a public GitHub username without a token.

**Contribution activity is a descriptive signal, not a measure of productivity.** Counts do not measure quality, value, hours worked, or individual performance.

## Requirements and installation

- Python **3.10 or newer** (validated with Python 3.10.6).
- No third-party packages, package installation, build step, API token, or credentials are required. Run the Python script directly from this standalone repository.
- Demo and CSV modes work offline. Only `--username` requires network access.

All commands below run from the `github-contributions/` project directory, not its parent workspace. `-B` avoids writing Python bytecode caches.

## Quick start: offline demo

```sh
python3 -B src/github_contributions.py --demo --year 2024 --output data/generated/demo-2024
```

This generates a complete synthetic leap year (366 days). Open `data/generated/demo-2024/calendar.svg` in a browser or SVG viewer to see the calendar; no web server or replacement UI is needed.

The demo is deterministic for a chosen year. For zero-based day index `i`, its count is zero when `i % 5 == 0`, otherwise `(i * 17 + i // 7) % 13`. These are invented educational observations, **not any person's GitHub history**. Fix `--year` for reproducible runs.

## Local synthetic CSV example

```sh
python3 -B src/github_contributions.py --csv data/synthetic-sample.csv --output data/generated/csv-sample
```

The bundled `data/synthetic-sample.csv` contains **synthetic, manually chosen** daily counts for January 1–14, 2024. It has 14 observations totaling 42 contributions, with 9 active days. It was not downloaded from GitHub, is not associated with a username, and is independent of the demo generator. Its filename and this documentation establish its synthetic provenance; the CSV contains only the required schema, not comment lines.

### CSV contract

Use UTF-8 text with the exact header and column order:

```csv
date,count
2024-01-01,0
2024-01-02,2
2024-01-03,4
```

- `date`: a real calendar date in strict `YYYY-MM-DD` form.
- `count`: a nonnegative integer, including explicit zero for an observed inactive day. No negatives, decimals, or thousands separators in CSV.
- At least one observation is required. Each date must appear exactly once.
- Dates may arrive unsorted; the pipeline sorts them before analysis.
- Every day between the earliest and latest date must be present. Duplicates and gaps fail visibly; **missing dates are never filled with invented zeros**.
- Extra columns and invalid values are rejected. Do not add metadata or comment rows.
- CSV coverage is only its earliest-to-latest interval. It does not assert a full year or infer missing dates outside that interval. `--year` does not filter CSV input.

## Public username lookup (network required)

```sh
python3 -B src/github_contributions.py --username octocat --year 2024 --output data/generated/octocat-2024
```

This example performs a live request when you run it; it was **not executed during offline validation**. No token, login, credential file, or third-party chart service is used. GitHub receives the requested username and normal HTTP request information.

The implementation accepts 1–39 ASCII alphanumeric characters with single internal hyphens; leading, trailing, and consecutive hyphens are rejected. Invalid usernames fail before a request is made.

### Command-line options

| Option | Behavior |
| --- | --- |
| `--demo` | Generate deterministic synthetic observations for the selected calendar year. |
| `--csv PATH` | Read and validate a local `date,count` CSV. |
| `--username NAME` | Fetch publicly visible daily counts from GitHub profile HTML. |
| `--year YEAR` | Calendar year for demo or live lookup; defaults to the machine's current year. Ignored for CSV. Use Python-supported years 1–9999; future years are rejected for live lookup. |
| `--output DIRECTORY` | Required destination for the four generated files; created if absent. |
| `--help` | Show usage and source limitations without a network request. |

Choose exactly one of `--demo`, `--csv`, and `--username`. A past-year live request covers January 1–December 31; the current year covers January 1 through the machine's current date. The source must cover the entire requested interval. Network errors and unsupported or incomplete data fail visibly rather than producing a guessed calendar.

## Generated files

Each successful run writes these files into `--output`:

| File | Contents |
| --- | --- |
| `counts.csv` | Validated, chronologically sorted observations with `date,count` header; suitable for offline reruns. |
| `analysis.json` | Descriptive statistics, observed date bounds, monthly totals, and interpretation caveat. |
| `calendar.svg` | Standalone green contribution calendar with exact date/count tooltips and accessible text. |
| `provenance.json` | Source type and source-specific details: demo year, local CSV path, or GitHub username/requested interval. |

CSV provenance records a local path, not an inference about whether the data is real or synthetic; preserve the sample's documentation with derived outputs. Live provenance does not archive the original HTML or a fetch timestamp. Existing files with these names are overwritten, so use separate directories for independent runs. Writes are not transactional: an output I/O failure can leave partial files. Generated output folders are ignored by Git, while the bundled sample remains versionable.

## Interpreting the analysis and calendar

All statistics summarize **only the supplied complete observation interval**, including explicitly observed zero-count days:

- `start_date`, `end_date`, `days`: observed coverage and number of daily observations.
- `total`: sum of contribution counts.
- `active_days`, `active_fraction`: days with a positive count and their fraction of all observed days (0–1, not a percentage).
- `mean`, `median`: arithmetic daily average and middle daily count, including zeros.
- `population_stddev`: dispersion across the full observed daily population, not a sample estimate or confidence interval.
- `max_count`, `peak_dates`: largest daily count and every date tied for it. For an all-zero interval every date ties at zero.
- `longest_active_streak`: longest run of consecutive observed dates with positive counts, bounded by the observed interval.
- `monthly_totals`: counts grouped by calendar month. Boundary months can be partial; do not compare them as full months without checking coverage.
- `interpretation`: the explicit warning that activity is not productivity.

The calendar uses Sunday-first rows and successive week columns. It draws only observed dates, not fabricated padding days. Zero counts are gray; positive counts use four green bins relative to the maximum in this dataset. Colors are a local visualization scale, not GitHub's own thresholds or a reliable cross-person comparison. Hover over a cell for its exact date and count.

## Public source, evidence, and limitations

The live client uses Python `urllib` with a timeout, an English-language preference, and a bounded response size. It requests:

```text
https://github.com/users/{username}/contributions?from=YYYY-MM-DD&to=YYYY-MM-DD
```

This is an **undocumented GitHub HTML scraping interface, not a supported data API**. Community documentation describes daily `<td>` elements with `id` and `data-date`, with exact counts in separate `<tool-tip for="…">N contributions on ...</tool-tip>` elements. The parser links these by ID, handles English `No contributions` and grouped numeric counts, and also recognizes legacy `data-count` attributes. It never converts `data-level` color categories into invented counts. Unrecognized, conflicting, or incomplete observations are errors.

Evidence supports the **documented HTML shape and offline fixture compatibility**, not current live endpoint compatibility. Current markup, language, query-range handling, access controls, and rate limits can change; GitHub may reject a request or return a different fragment. The fixtures are constructed examples, not live response captures. No live requests were used to validate this project.

Publicly visible totals may include **anonymized private contribution counts** if the profile owner chooses to publicize them. Those counts do not expose private repository details and are not necessarily counts of public-repository commits. Eligibility and attribution are governed by GitHub's contribution rules. This pipeline does not recover private activity that is not publicly displayed.

References:

- [Community contribKit HTML parsing notes](https://github-wiki-see.page/m/fbuireu/contribKit/wiki/HTML-Parsing) — evidence for the endpoint and linked cell/tooltip shape; community material, not an official API contract.
- [GitHub profile contributions reference](https://docs.github.com/en/account-and-profile/reference/profile-contributions-reference) — official contribution semantics and public/private visibility context; not a guarantee about scraping markup.

## Tests

```sh
python3 -B -m unittest discover -s tests -v
```

The 17 tests use local constructed HTML/CSV fixtures and mocked HTTP responses, covering validation, documented tooltip linkage, descriptive statistics, calendar consistency, deterministic demo data, and CLI behavior. They do not contact GitHub or use credentials. The two offline quick-start commands above also exercise real output-file generation in separate ignored directories.

## Project layout and delivery

```text
README.md
.gitignore
src/github_contributions.py
tests/test_pipeline.py
data/synthetic-sample.csv
data/generated/                 # local outputs, ignored
```

This is prepared as the standalone `github-contributions` project for `martinfarrera`, with no dependencies on sibling projects. Local preparation does not imply that a remote repository exists or has been published. Remote creation and pushing require separate explicit destination and authentication-session authorization.
