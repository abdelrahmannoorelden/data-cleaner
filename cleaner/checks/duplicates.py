"""Duplicate rows: exact copies, and copies that differ only in capitals or spaces."""

from __future__ import annotations

import pandas as pd

from ..models import PHASE_DROP_ROWS, CheckContext, FixOption, Issue
from ..utils import missing_frame, plural, rows_table


def _loose(df: pd.DataFrame) -> pd.DataFrame:
    """Same table with capitals and extra spaces ignored."""
    return df.apply(lambda s: s.str.strip().str.casefold().str.replace(r"\s+", " ", regex=True))


def _duplicated(df: pd.DataFrame, loose: bool) -> pd.Series:
    empty = missing_frame(df).all(axis=1)  # empty rows are reported by their own check
    frame = _loose(df) if loose else df
    return frame.duplicated(keep="first") & ~empty


def _drop_duplicates(loose: bool):
    def fix(df: pd.DataFrame):
        # Recomputed at apply time: if another fix already removed the first copy,
        # the next copy becomes the "first" and is kept, so no row is lost entirely.
        dup = _duplicated(df, loose)
        kind = "near-duplicate" if loose else "duplicate"
        return df[
            ~dup.to_numpy()
        ], f"Dropped {plural(int(dup.sum()), kind + ' row')} (kept the first copy)"

    return fix


def check_duplicate_rows(ctx: CheckContext) -> list[Issue]:
    df = ctx.df
    if len(df) < 2 or df.shape[1] == 0:
        return []
    exact = _duplicated(df, loose=False)
    loose = _duplicated(df, loose=True)
    n_exact, n_loose = int(exact.sum()), int(loose.sum())
    if n_loose == 0:
        return []

    flagged = loose if n_exact == 0 else exact
    key = _loose(df) if n_exact == 0 else df
    involved = key.duplicated(keep=False) & ~missing_frame(df).all(axis=1)
    groups = df[involved.to_numpy()]
    order = key.loc[groups.index].sort_values(by=list(df.columns)).index
    examples = rows_table(df, order)

    options = []
    if n_exact:
        options.append(
            FixOption(
                key="drop_exact",
                label=f"Drop the {plural(n_exact, 'exact duplicate row')} (keep the first copy)",
                apply=_drop_duplicates(loose=False),
                phase=PHASE_DROP_ROWS,
                recommended=True,
            )
        )
    if n_loose > n_exact:
        options.append(
            FixOption(
                key="drop_loose",
                label=(
                    f"Drop {plural(n_loose, 'row')} that are duplicates when capitals and spaces are ignored"
                ),
                apply=_drop_duplicates(loose=True),
                phase=PHASE_DROP_ROWS,
                recommended=n_exact == 0,
            )
        )

    if n_exact:
        title = f"{plural(n_exact, 'duplicate row')}"
        description = f"**{n_exact:,}** rows are exact copies of an earlier row."
        if n_loose > n_exact:
            description += f" Another {n_loose - n_exact:,} become duplicates if you ignore capitals and spaces."
    else:
        title = f"{plural(n_loose, 'near-duplicate row')}"
        description = (
            f"**{n_loose:,}** rows are copies of an earlier row except for capitals or spaces."
        )
    description += " Duplicates inflate counts and give repeated records extra weight in models."

    return [
        Issue(
            id="duplicate_rows",
            check="duplicate_rows",
            title=title,
            severity="mid",
            description=description,
            affected_rows=int(flagged.sum()),
            affected_index=df.index[flagged.to_numpy()],
            examples=examples,
            options=options,
        )
    ]
