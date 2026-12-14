"""Missing values: empty cells and placeholders like 'N/A' or 'null'."""

from __future__ import annotations

from .. import fixes
from ..models import (
    PHASE_DROP_ROWS,
    PHASE_NORMALIZE,
    PHASE_STRUCTURE,
    PHASE_VALUES,
    CheckContext,
    FixOption,
    Issue,
)
from ..utils import (
    column_label,
    context_columns,
    format_number,
    placeholder_mask,
    plural,
    rows_table,
)

CRITICAL_RATIO = 0.50  # more than half missing
MID_RATIO = 0.05  # 5% or more


def _severity(ratio: float) -> str:
    if ratio > CRITICAL_RATIO:
        return "critical"
    if ratio >= MID_RATIO:
        return "mid"
    return "low"


def _clear_placeholders(col: str):
    def fix(df):
        mask = placeholder_mask(df[col])
        df.loc[mask, col] = ""
        return df, (
            f"Turned {plural(int(mask.sum()), 'placeholder value')} in '{column_label(col)}' into empty cells"
        )

    return fix


def check_missing(ctx: CheckContext) -> list[Issue]:
    df = ctx.df
    total = len(df)
    issues: list[Issue] = []
    if total == 0:
        return issues

    for col, info in ctx.columns.items():
        idx = info.missing_index
        if ctx.empty_rows is not None and len(ctx.empty_rows):
            idx = idx.difference(ctx.empty_rows)  # reported by the empty-rows check
        if len(idx) == 0:
            continue
        name = column_label(col)
        k = len(idx)
        ratio = k / total
        severity = _severity(ratio)
        req = (col,)

        description = f"**{k:,} of {total:,}** values in '{name}' are missing ({ratio:.1%})."
        if info.placeholder_count:
            shown = ", ".join(f"'{v}'" for v in info.placeholder_examples)
            description += (
                f" This includes {plural(info.placeholder_count, 'placeholder value')} ({shown}) "
                "that stand for missing data."
            )

        options: list[FixOption] = []
        if info.placeholder_count:
            options.append(
                FixOption(
                    key="clear_placeholders",
                    label=f"Only turn placeholders ({', '.join(info.placeholder_examples)}) into empty cells",
                    apply=_clear_placeholders(col),
                    phase=PHASE_NORMALIZE,
                    requires_columns=req,
                )
            )

        if info.non_missing > 0 and info.kind == "numeric" and len(info.numbers):
            median = format_number(info.numbers.median())
            mean = format_number(info.numbers.mean())
            options.append(
                FixOption(
                    key="fill_median",
                    label=f"Fill with the median ({median})",
                    apply=fixes.fill_missing(col, idx, median, f"the median ({median})"),
                    phase=PHASE_VALUES,
                    requires_columns=req,
                    recommended=severity != "critical",
                )
            )
            options.append(
                FixOption(
                    key="fill_mean",
                    label=f"Fill with the mean ({mean})",
                    apply=fixes.fill_missing(col, idx, mean, f"the mean ({mean})"),
                    phase=PHASE_VALUES,
                    requires_columns=req,
                )
            )
            description += " Median is usually safer than mean because it ignores extreme values."
        elif info.non_missing > 0:
            present = df.loc[~df.index.isin(idx), col].str.strip()
            counts = present.value_counts()
            mode = str(counts.index[0])
            categorical = info.unique_count <= 50 and info.unique_count <= 0.5 * info.non_missing
            if categorical:
                options.append(
                    FixOption(
                        key="fill_mode",
                        label=f"Fill with the most common value ('{mode}', {plural(int(counts.iloc[0]), 'row')})",
                        apply=fixes.fill_missing(
                            col, idx, mode, f"the most common value ('{mode}')"
                        ),
                        phase=PHASE_VALUES,
                        requires_columns=req,
                    )
                )
            if info.kind == "text":
                options.append(
                    FixOption(
                        key="fill_unknown",
                        label="Fill with 'Unknown'",
                        apply=fixes.fill_missing(col, idx, "Unknown", "'Unknown'"),
                        phase=PHASE_VALUES,
                        requires_columns=req,
                        # Safer than the most common value: it doesn't invent facts. Not
                        # recommended for ID-like columns (emails, codes) where every value
                        # is unique: there, leaving the gap is usually more honest.
                        recommended=severity != "critical"
                        and info.unique_count < 0.9 * info.non_missing,
                    )
                )

        if info.non_missing > 0:
            options.append(
                FixOption(
                    key="drop_rows",
                    label=f"Drop the {plural(k, 'row')} where '{name}' is missing",
                    apply=fixes.drop_rows(idx, f"with missing '{name}'"),
                    phase=PHASE_DROP_ROWS,
                    requires_columns=req,
                )
            )
        options.append(
            FixOption(
                key="drop_column",
                label=f"Drop the whole column '{name}'",
                apply=fixes.drop_column(col),
                phase=PHASE_STRUCTURE,
                requires_columns=req,
                recommended=severity == "critical",
            )
        )

        if info.non_missing == 0:
            title = f"'{name}' is completely empty"
        else:
            title = f"'{name}': {ratio:.1%} missing ({plural(k, 'row')})"

        issues.append(
            Issue(
                id=f"missing:{col}",
                check="missing_values",
                column=col,
                title=title,
                severity=severity,
                description=description,
                affected_rows=k,
                affected_index=idx,
                examples=rows_table(df, idx, context_columns(df, col)),
                options=options,
            )
        )
    return issues
