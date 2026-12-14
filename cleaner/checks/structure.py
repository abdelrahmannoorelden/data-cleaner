"""Checks about the shape of the table: broken rows, column names, empty rows, constant columns."""

from __future__ import annotations

import re

import pandas as pd

from .. import fixes
from ..models import (
    PHASE_RENAME,
    PHASE_STRUCTURE,
    CheckContext,
    FixOption,
    Issue,
)
from ..utils import (
    DUP_MARKER,
    column_label,
    display_name,
    plural,
    rename_all,
    rows_table,
    to_snake_case,
)


def check_ragged_rows(ctx: CheckContext) -> list[Issue]:
    ragged = {i: n for i, n in ctx.meta.ragged_rows.items() if i in ctx.df.index}
    if not ragged:
        return []
    expected = ctx.meta.expected_fields
    fewer = sum(1 for n in ragged.values() if n < expected)
    more = len(ragged) - fewer
    index = pd.Index(sorted(ragged))
    examples = rows_table(ctx.df, index)
    examples.insert(1, "Values found", [ragged[i] for i in index[: len(examples)]])
    delim = {"\t": "tab"}.get(ctx.meta.delimiter, f"'{ctx.meta.delimiter}'")
    return [
        Issue(
            id="ragged_rows",
            check="ragged_rows",
            title=f"Broken rows: {plural(len(ragged), 'row')} with the wrong number of values",
            severity="critical",
            description=(
                f"The header has **{expected}** columns, but some rows have a different "
                f"number of values: {plural(fewer, 'row')} with fewer, {plural(more, 'row')} with more. This usually means a "
                f"value is missing or a {delim} inside a value was not quoted, so values may have "
                "shifted into the wrong columns. If you keep these rows, short rows are padded with "
                "empty cells and extra values are joined into the last column."
            ),
            affected_rows=len(ragged),
            affected_index=index,
            examples=examples,
            options=[
                FixOption(
                    key="drop_rows",
                    label=f"Drop these {plural(len(ragged), 'row')}",
                    apply=fixes.drop_rows(index, "with the wrong number of values"),
                    phase=PHASE_STRUCTURE,
                ),
            ],
        )
    ]


def _dedupe_name(base: str, number: str) -> str:
    return f"{base}_{number}" if base else f"column_{number}"


def check_duplicate_columns(ctx: CheckContext) -> list[Issue]:
    df = ctx.df
    dups = [c for c in df.columns if DUP_MARKER in str(c)]
    if not dups:
        return []
    names = sorted({display_name(c) for c in dups})
    rows = []
    for col in dups:
        base = display_name(col)
        first = next(c for c in df.columns if display_name(c) == base)
        number = str(col).split(DUP_MARKER, 1)[1]
        rows.append(
            {
                "Column": base or "(blank)",
                "Copy #": int(number),
                "Same values as the first one?": "yes" if df[col].equals(df[first]) else "no",
                "Rename to": _dedupe_name(base, number),
            }
        )

    def fix(frame: pd.DataFrame):
        new = []
        existing = {str(c) for c in frame.columns}
        changed = 0
        for c in frame.columns:
            if DUP_MARKER in str(c):
                base, number = str(c).split(DUP_MARKER, 1)
                candidate, k = _dedupe_name(base, number), int(number)
                while candidate in existing:
                    k += 1
                    candidate = _dedupe_name(base, str(k))
                existing.add(candidate)
                new.append(candidate)
                changed += 1
            else:
                new.append(c)
        frame = frame.copy()
        frame.columns = new
        return frame, f"Renamed {changed} duplicate column names"

    first_dup = dups[0]
    example = _dedupe_name(display_name(first_dup), str(first_dup).split(DUP_MARKER, 1)[1])
    quoted = ", ".join(f"'{n}'" if n else "(blank)" for n in names)
    return [
        Issue(
            id="duplicate_columns",
            check="duplicate_columns",
            title=f"Duplicate column names: {quoted}",
            severity="critical",
            description=(
                f"{len(dups)} columns have the same name as another column. Most tools "
                "(pandas, SQL, Excel lookups) will silently rename, overwrite or pick the wrong one. "
                "Copies that hold exactly the same data are also reported separately, so you can "
                "drop them."
            ),
            affected_rows=0,
            examples=pd.DataFrame(rows),
            options=[
                FixOption(
                    key="rename",
                    label=f"Rename the copies (e.g. the second '{display_name(first_dup)}' becomes '{example}')",
                    apply=fix,
                    phase=PHASE_RENAME,
                    recommended=True,
                )
            ],
        )
    ]


def check_identical_columns(ctx: CheckContext) -> list[Issue]:
    """Columns whose values are exactly the same as an earlier column (any name)."""
    df = ctx.df
    if df.shape[1] < 2 or len(df) == 0:
        return []
    fingerprints: dict[int, list[str]] = {}
    copies: list[tuple[str, str]] = []  # (copy, original)
    for col in df.columns:
        fp = int(pd.util.hash_pandas_object(df[col], index=False).sum())
        match = next((c for c in fingerprints.get(fp, []) if df[c].equals(df[col])), None)
        if match is not None:
            copies.append((col, match))
        else:
            fingerprints.setdefault(fp, []).append(col)
    # An all-empty column "copying" another all-empty one is reported as missing data instead.
    copies = [(c, o) for c, o in copies if ctx.columns[c].non_missing > 0]
    if not copies:
        return []

    to_drop = [c for c, _ in copies]

    def fix(frame: pd.DataFrame):
        present = [c for c in to_drop if c in frame.columns]
        return frame.drop(columns=present), f"Dropped {plural(len(present), 'copied column')}"

    examples = pd.DataFrame(
        {
            "Column": [display_name(c) or "(blank)" for c, _ in copies],
            "Is an exact copy of": [display_name(o) or "(blank)" for _, o in copies],
        }
    )
    return [
        Issue(
            id="identical_columns",
            check="identical_columns",
            title=f"Copied columns: {plural(len(copies), 'column')} identical to another one",
            severity="mid",
            description=(
                f"{plural(len(copies), 'column')} contain exactly the same values as an earlier column. "
                "They add no information and can confuse analysis (and double-count a feature in "
                "a model)."
            ),
            examples=examples,
            options=[
                FixOption(
                    key="drop_copies",
                    label=f"Drop the copied {plural(len(copies), 'column')} (keep the first one of each)",
                    apply=fix,
                    phase=PHASE_STRUCTURE,
                    recommended=True,
                )
            ],
        )
    ]


def check_empty_rows(ctx: CheckContext) -> list[Issue]:
    df = ctx.df
    index = ctx.empty_rows if ctx.empty_rows is not None else df.index[:0]
    if len(index) == 0:
        return []
    return [
        Issue(
            id="empty_rows",
            check="empty_rows",
            title=f"{plural(len(index), 'completely empty row')}",
            severity="mid",
            description=(
                f"{plural(len(index), 'row')} with no values at all. They add nothing and inflate row counts."
            ),
            affected_rows=len(index),
            affected_index=index,
            examples=rows_table(df, index),
            options=[
                FixOption(
                    key="drop_rows",
                    label=f"Drop the {plural(len(index), 'empty row')}",
                    apply=fixes.drop_rows(index, "with no values"),
                    phase=PHASE_STRUCTURE,
                    recommended=True,
                )
            ],
        )
    ]


def _name_problems(name: str) -> list[str]:
    if name.strip() == "":
        return ["blank name"]
    problems = []
    if name != name.strip():
        problems.append("spaces at the start or end")
    if re.search(r"\s", name.strip()):
        problems.append("spaces inside")
    if re.search(r"[^\w\s]", name):
        problems.append("special characters")
    return problems


def check_column_names(ctx: CheckContext) -> list[Issue]:
    cols = list(ctx.df.columns)
    problems = [(c, _name_problems(display_name(c))) for c in cols]
    problems = [(c, p) for c, p in problems if p]
    if not problems:
        return []

    snake = dict(zip(cols, rename_all(cols, to_snake_case), strict=True))
    trimmed = dict(zip(cols, rename_all(cols, str.strip), strict=True))
    examples = pd.DataFrame(
        {
            "Column": [repr(display_name(c)) for c, _ in problems],
            "Problem": [", ".join(p) for _, p in problems],
            "As snake_case": [display_name(snake[c]) for c, _ in problems],
        }
    )
    first = problems[0][0]
    options = [
        FixOption(
            key="snake_case",
            label=(
                "Convert all column names to snake_case "
                f"(e.g. '{display_name(first)}' → '{display_name(snake[first])}')"
            ),
            apply=fixes.rename_columns(to_snake_case, "Converted column names to snake_case"),
            phase=PHASE_RENAME,
            recommended=True,
        )
    ]
    if any(trimmed[c] != c for c, _ in problems):
        options.append(
            FixOption(
                key="trim",
                label="Only remove spaces around names (blank names become column_N)",
                apply=fixes.rename_columns(str.strip, "Trimmed column names"),
                phase=PHASE_RENAME,
            )
        )
    return [
        Issue(
            id="column_names",
            check="column_names",
            title=f"Hard-to-use column names ({len(problems)})",
            severity="low",
            description=(
                "Column names with spaces, symbols or blank names make code and formulas fragile "
                "(for example `df.customer_name` won't work with 'Customer Name ')."
            ),
            examples=examples,
            options=options,
        )
    ]


def check_constant_columns(ctx: CheckContext) -> list[Issue]:
    issues = []
    if len(ctx.df) < 2:
        return issues
    for col, info in ctx.columns.items():
        if info.non_missing == 0 or info.unique_count != 1:
            continue
        value = ctx.df.loc[~ctx.df.index.isin(info.missing_index), col].iloc[0].strip()
        name = column_label(col)
        extra = f" ({plural(info.missing_count, 'row')} are empty)" if info.missing_count else ""
        issues.append(
            Issue(
                id=f"constant:{col}",
                check="constant_column",
                column=col,
                title=f"'{name}' has the same value in every row",
                severity="low",
                description=(
                    f"Every value in '{name}' is **'{value}'**{extra}. A column with a single value "
                    "carries no information for analysis or machine learning."
                ),
                options=[
                    FixOption(
                        key="drop_column",
                        label=f"Drop column '{name}'",
                        apply=fixes.drop_column(col),
                        phase=PHASE_STRUCTURE,
                        requires_columns=(col,),
                        recommended=True,
                    )
                ],
            )
        )
    return issues
