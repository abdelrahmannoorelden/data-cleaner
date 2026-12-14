# 🧹 Data Cleaner

A web app that reads a messy CSV or Excel file, reports every data quality problem by severity, **suggests fixes, and applies only the ones you approve**. You get the cleaned file back in exactly the same format, plus a change log and a report.

![Tests](https://github.com/abdelrahmannoorelden/data-cleaner/actions/workflows/tests.yml/badge.svg)

![Issues found, grouped by severity, with a choice for each one](docs/screenshot_issues.png)

## Why human-in-the-loop?

Data cleaning depends on what the data *means*. A value of `250` in an `age` column is probably a typo; a `$9,500,000` income might be real. Tools that "auto-clean" make those calls silently. This app does the opposite:

- Every issue starts as **Keep as is**. Nothing changes unless you choose it.
- If you change nothing, the output file is **byte-for-byte identical** to the input (this is tested).
- Every change is logged and highlighted, so you can see exactly what happened.

## What it checks

| Check | Severity | Fix options you can choose |
|---|---|---|
| Rows with the wrong number of values (CSV) | 🔴 Critical | Drop those rows |
| Duplicate column names | 🔴 Critical | Rename the copies (`email`, `email_2`) |
| Column more than 50% missing | 🔴 Critical | Drop column · fill · drop rows |
| Text inside a number column (`"unknown"` in `age`) | 🔴 Critical | Replace with empty · drop rows |
| Missing values 5–50% | 🟠 Mid | Median/mean · most common · `Unknown` · drop rows · drop column |
| Completely empty rows | 🟠 Mid | Drop them |
| Duplicate rows (exact, or ignoring capitals/spaces) | 🟠 Mid | Drop copies, keep the first |
| Columns that are exact copies of another | 🟠 Mid | Drop the copies |
| Numbers stored as text (`$1,200`, `15%`, `1.200,50`) | 🟠 Mid | Convert to plain numbers |
| Outliers (IQR rule) | 🟠 Mid | Cap to range · drop rows (never recommended) |
| Same value spelled differently (`USA`, `usa`, `U.S.A.`) | 🟠 Mid | Use the most common spelling |
| Missing values under 5% | 🟡 Low | Same as above |
| Mixed date formats (`2024-01-05`, `05/01/2024`, `Jan 5, 2024`) | 🟡 Low (🟠 if day/month order conflicts) | Convert to `YYYY-MM-DD`, you confirm day/month order |
| Extra spaces in values | 🟡 Low | Trim · trim and collapse |
| Messy column names | 🟡 Low | snake_case · trim only |
| Column with one constant value | 🟡 Low | Drop column |

Placeholders like `N/A`, `null`, `-` and `?` are treated as missing values.

## How it works

```mermaid
flowchart TD
    A[Upload CSV / Excel] --> B["Loader<br/>detects encoding, delimiter, line endings<br/>reads every value as text"]
    B --> C["Profiler<br/>runs every check → list of Issue objects"]
    C --> D["Report<br/>grouped critical / mid / low<br/>with examples"]
    D --> E{"You decide<br/>for each issue"}
    E -->|Keep as is| G
    E -->|Pick a fix| F["Applier<br/>runs chosen fixes in a safe order<br/>logs every change"]
    F --> G["Exporter<br/>writes the original format back"]
    G --> H[Cleaned file + report + change log]
```

### Design decisions

- **One shape for every check.** Each check returns `Issue` objects with a list of `FixOption`s. The UI only displays issues, the applier only runs options. Adding a check never touches the UI, the applier or the exporter.
- **Everything is read as text.** `007` stays `007`, dates are not reformatted, and columns you don't touch come out identical. Numbers and dates are *recognised*, never silently converted.
- **Fixes run in phases.** Drop columns → convert types → normalise text → fill values → drop rows → rename columns. So choosing "drop column X" and "fill X" can't crash (the fill is skipped and logged), and renames run last so every other fix still finds its column.
- **Row-based fixes remember their rows.** A fix changes exactly the rows you saw in the report. Duplicates are the exception: they are recomputed at apply time, so trimming spaces first doesn't leave hidden duplicates, and a row is never lost entirely.
- **Same format, really.** CSV keeps its delimiter, encoding, BOM, quoting and line endings. Excel files are reopened and only the cleaned sheet is rewritten, so other sheets stay as they were, and numbers and dates stay real Excel numbers and dates.
- **Recommendations are conservative.** Outliers are never recommended for removal, ID-like text columns (emails, codes) aren't filled with made-up values, and an ambiguous date order (`03/04/2024`) asks you instead of guessing.

## Evaluation

`scripts/evaluate.py` takes a clean 1,000-row dataset, injects known problems, applies every *recommended* fix, and measures the result:

| Problem injected | Cells | Detected | Restored exactly | Note |
|---|---:|---:|---:|---|
| extra spaces | 100 | 100% | 100% | |
| inconsistent capitals | 100 | 100% | 100% | |
| formatted numbers | 50 | 100% | 100% | |
| mixed date formats | 150 | 100% | 100% | |
| missing values | 40 | 100% | 8% | filled with the median (can't be restored exactly) |
| outliers | 10 | 100% | 0% | kept: outliers are never auto-recommended |
| duplicate rows | 30 rows | 100% | 100% removed | 0 original rows lost |

**Clean cells changed by mistake: 0 of 6,550.** It handles a 100,000-row file in about 2 seconds end to end.

![Results with the change log and changed cells highlighted](docs/screenshot_results.png)

## Run it locally

Requires Python 3.10+.

```bash
git clone https://github.com/abdelrahmannoorelden/data-cleaner.git
cd data-cleaner
python -m venv .venv
# Windows:    .venv\Scripts\activate
# Mac/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt

streamlit run app.py          # opens http://localhost:8501
pytest                        # 90 tests
python scripts/evaluate.py    # the evaluation above
```

No data file? Click **Try a sample CSV** or **Try a sample Excel file** in the app. The samples are generated by `scripts/make_sample_data.py`.

## Project structure

```
data-cleaner/
├── app.py                 # Streamlit UI only (no data logic)
├── cleaner/
│   ├── models.py          # Issue, FixOption, FileMeta, ApplyResult, fix phases
│   ├── utils.py           # number/date parsing, missing values, column analysis
│   ├── loader.py          # read CSV/Excel as text, detect the exact format
│   ├── profiler.py        # run all checks, column summary
│   ├── checks/            # one file per family of checks
│   │   ├── structure.py   #   broken rows, column names, empty rows, copies, constants
│   │   ├── missing.py     #   missing values and placeholders
│   │   ├── duplicates.py  #   duplicate rows
│   │   ├── types.py       #   text in number columns, formatted numbers, dates
│   │   ├── outliers.py    #   IQR outliers
│   │   └── text.py        #   spaces, inconsistent spellings
│   ├── fixes.py           # reusable fix builders (drop, fill, map, rename)
│   ├── applier.py         # apply chosen fixes in phase order, change log
│   ├── exporter.py        # write back in the original format
│   └── report.py          # Markdown report
├── tests/                 # pytest: checks, applier, round-trips, the app itself
├── scripts/
│   ├── make_sample_data.py
│   └── evaluate.py
├── sample_data/           # deliberately messy demo files
└── docs/                  # screenshots, evaluation results
```

## Adding a check

```python
# cleaner/checks/my_check.py
from ..models import PHASE_NORMALIZE, CheckContext, FixOption, Issue
from .. import fixes


def check_lowercase_emails(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col in ctx.df.columns:
        if "email" not in col.lower():
            continue
        bad = ctx.df.index[(ctx.df[col] != ctx.df[col].str.lower()).to_numpy()]
        if len(bad):
            issues.append(
                Issue(
                    id=f"email_case:{col}",
                    check="email_case",
                    column=col,
                    severity="low",
                    title=f"'{col}': {len(bad)} emails with capitals",
                    description="Emails are case-insensitive; mixed case breaks joins.",
                    affected_rows=len(bad),
                    options=[
                        FixOption(
                            key="lower",
                            label="Lowercase all emails",
                            phase=PHASE_NORMALIZE,
                            apply=fixes.map_values(col, bad, str.lower, "Lowercased emails"),
                            requires_columns=(col,),
                            recommended=True,
                        )
                    ],
                )
            )
    return issues
```

Then add it to `ALL_CHECKS` in `cleaner/checks/__init__.py`. It shows up in the UI automatically.

## Deploy (free)

Push to GitHub, go to [share.streamlit.io](https://share.streamlit.io), pick the repo and `app.py`. You get a public link to put in this README.

## Limitations

- Excel: only `.xlsx`. On the cleaned sheet, formulas are replaced by their values and cell styling is reset (other sheets are untouched).
- CSV: completely blank lines are skipped, and the quoting style is normalised (minimal quoting, or quote-everything if the original did).
- Spelling groups catch differences in capitals, spaces, dots and dashes, not synonyms (`USA` vs `United States`).
- Files are processed in memory (upload limit 50 MB, set in `.streamlit/config.toml`).

## Roadmap

- Fuzzy matching for near-identical categories (`rapidfuzz`)
- Model-based imputation (KNN) and Isolation Forest outliers (`scikit-learn`)
- Optional LLM summary that explains the report in plain language
- Export the chosen fixes as a reusable Python script

## License

MIT
