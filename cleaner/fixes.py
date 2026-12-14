"""Reusable fix builders.

Each builder returns a function `fix(df) -> (df, message)`. Fixes that target
specific rows remember the row labels found during analysis, so they change
exactly what the user saw in the report (rows already dropped by another choice
are simply skipped).
"""

from __future__ import annotations

import pandas as pd

from .models import FixFn
from .utils import column_label, missing_mask, plural, rename_all


def drop_column(col: str) -> FixFn:
    def fix(df: pd.DataFrame):
        return df.drop(columns=[col]), f"Dropped column '{column_label(col)}'"

    return fix


def drop_rows(index: pd.Index, reason: str) -> FixFn:
    def fix(df: pd.DataFrame):
        target = df.index.intersection(index)
        return df.drop(index=target), f"Dropped {plural(len(target), 'row')} {reason}"

    return fix


def fill_missing(col: str, index: pd.Index, value: str, how: str) -> FixFn:
    def fix(df: pd.DataFrame):
        target = df.index.intersection(index)
        still_missing = target[missing_mask(df.loc[target, col]).to_numpy()]
        df.loc[still_missing, col] = value
        return df, (
            f"Filled {len(still_missing):,} empty cells in '{column_label(col)}' with {how}"
        )

    return fix


def map_values(col: str, index: pd.Index | None, transform, what: str) -> FixFn:
    """Apply `transform(value) -> new value` to a column (or some of its rows)."""

    def fix(df: pd.DataFrame):
        target = df.index if index is None else df.index.intersection(index)
        before = df.loc[target, col]
        uniques = pd.unique(before)
        mapping = {v: transform(v) for v in uniques}
        after = before.map(mapping)
        changed = int((after != before).sum())
        df.loc[target, col] = after
        return df, f"{what} in '{column_label(col)}': {plural(changed, 'cell')} changed"

    return fix


def rename_columns(transform, what: str) -> FixFn:
    def fix(df: pd.DataFrame):
        new = rename_all(list(df.columns), transform)
        changed = sum(1 for a, b in zip(df.columns, new, strict=True) if a != b)
        df = df.copy()
        df.columns = new
        return df, f"{what}: {changed} column names changed"

    return fix
