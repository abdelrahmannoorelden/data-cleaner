"""Outliers in number columns, found with the IQR rule.

IQR = Q3 - Q1 (the spread of the middle 50% of values). A value is an outlier
if it is more than 1.5 × IQR below Q1 or above Q3. Outliers are never
"recommended" for removal: they can be typos, or real and important.
"""

from __future__ import annotations

import math

import pandas as pd

from .. import fixes
from ..models import PHASE_DROP_ROWS, PHASE_VALUES, CheckContext, FixOption, Issue
from ..utils import (
    column_label,
    context_columns,
    format_number,
    normalize_number,
    plural,
    rows_table,
    to_snake_case,
)

IQR_FACTOR = 1.5
MIN_VALUES = 10
MIN_UNIQUE = 5
# Number columns where "outlier" makes no sense.
ID_WORDS = {"id", "code", "zip", "zipcode", "postal", "postcode", "phone", "tel", "mobile", "year"}


def _looks_like_identifier(col: str, numbers: pd.Series) -> bool:
    words = set(to_snake_case(column_label(col)).split("_"))
    if words & ID_WORDS:
        return True
    unique_ints = numbers.is_unique and bool((numbers % 1 == 0).all())
    return unique_ints and numbers.is_monotonic_increasing


def _cap(col: str, index: pd.Index, low: float, high: float, low_text: str, high_text: str):
    def transform(value: str) -> str:
        plain = normalize_number(value)
        if plain is None:
            return value
        x = float(plain)
        if x < low:
            return low_text
        if x > high:
            return high_text
        return value

    return fixes.map_values(col, index, transform, f"Capped outliers to {low_text}–{high_text}")


def check_outliers(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col, info in ctx.columns.items():
        numbers = info.numbers
        if info.kind != "numeric" or len(numbers) < MIN_VALUES or numbers.nunique() < MIN_UNIQUE:
            continue
        if _looks_like_identifier(str(col), numbers):
            continue
        q1, q3 = numbers.quantile(0.25), numbers.quantile(0.75)
        iqr = q3 - q1
        if iqr <= 0:
            continue
        low, high = q1 - IQR_FACTOR * iqr, q3 + IQR_FACTOR * iqr
        outliers = numbers[(numbers < low) | (numbers > high)]
        if outliers.empty:
            continue

        if info.integer_like:
            low_cap, high_cap = math.ceil(low), math.floor(high)
        else:
            low_cap, high_cap = low, high
        low_text, high_text = format_number(low_cap), format_number(high_cap)

        name = column_label(col)
        center = numbers.median()
        order = (outliers - center).abs().sort_values(ascending=False).index
        n = len(outliers)
        below, above = int((outliers < low).sum()), int((outliers > high).sum())
        issues.append(
            Issue(
                id=f"outliers:{col}",
                check="outliers",
                column=col,
                title=f"'{name}': {plural(n, 'possible outlier')}",
                severity="mid",
                description=(
                    f"Most values in '{name}' are between **{format_number(q1)}** and "
                    f"**{format_number(q3)}**. {plural(n, 'value')} fall outside the expected range "
                    f"{low_text} to {high_text} ({below:,} below, {above:,} above). "
                    "They may be typos, or real extreme values that matter — only you can tell, "
                    "so nothing is recommended here."
                ),
                affected_rows=n,
                affected_index=outliers.index,
                examples=rows_table(ctx.df, order, context_columns(ctx.df, col)),
                options=[
                    FixOption(
                        key="cap",
                        label=f"Cap them to the range {low_text} – {high_text}",
                        apply=_cap(col, outliers.index, low, high, low_text, high_text),
                        phase=PHASE_VALUES,
                        requires_columns=(col,),
                    ),
                    FixOption(
                        key="drop_rows",
                        label=f"Drop the {plural(n, 'row')} with outliers",
                        apply=fixes.drop_rows(outliers.index, f"with outliers in '{name}'"),
                        phase=PHASE_DROP_ROWS,
                        requires_columns=(col,),
                    ),
                ],
            )
        )
    return issues
