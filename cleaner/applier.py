"""Apply only the fixes the user chose, in a safe order, and log every change."""

from __future__ import annotations

import pandas as pd

from .models import (
    KEEP,
    PHASE_RENAME,
    ApplyResult,
    ChangeRecord,
    FixOption,
    Issue,
)
from .utils import column_label


def selected_fixes(issues: list[Issue], choices: dict[str, str]) -> list[tuple[Issue, FixOption]]:
    """Pairs of (issue, chosen option) for every issue not left as 'keep'."""
    selected = []
    for issue in issues:
        key = choices.get(issue.id, KEEP)
        option = issue.option(key) if key != KEEP else None
        if option is not None:
            selected.append((issue, option))
    return selected


def find_conflicts(selected: list[tuple[Issue, FixOption]]) -> list[str]:
    """Warn when a column is dropped but other changes were also chosen for it."""
    dropped = {
        issue.column
        for issue, option in selected
        if option.key == "drop_column" and issue.column is not None
    }
    warnings = []
    for _issue, option in selected:
        if option.key == "drop_column":
            continue
        for col in option.requires_columns:
            if col in dropped:
                warnings.append(
                    f"'{column_label(col)}' will be dropped, so “{option.label}” will be skipped."
                )
    return warnings


def apply_choices(df: pd.DataFrame, issues: list[Issue], choices: dict[str, str]) -> ApplyResult:
    original = df
    work = df.copy()
    selected = selected_fixes(issues, choices)
    # Stable sort: phases first, then the report order inside a phase.
    selected.sort(key=lambda pair: pair[1].phase)

    log: list[ChangeRecord] = []
    mask: pd.DataFrame | None = None
    source_columns: list[str] = []
    for issue, option in selected:
        if option.phase == PHASE_RENAME and mask is None:
            mask = _changed_cells(original, work)
            source_columns = list(work.columns)
        record = ChangeRecord(
            severity=issue.severity, issue=issue.title, decision=option.label, result="", status=""
        )
        gone = [c for c in option.requires_columns if c not in work.columns]
        if gone:
            names = ", ".join(f"'{column_label(c)}'" for c in gone)
            record.status, record.result = "skipped", f"Skipped: {names} was already dropped"
        else:
            try:
                work, record.result = option.apply(work)
                record.status = "applied"
            except Exception as exc:  # one bad fix must not lose the others
                record.status, record.result = "failed", f"Failed: {exc}"
        log.append(record)

    if mask is None:
        mask = _changed_cells(original, work)
        source_columns = list(work.columns)
    mask = mask.loc[work.index]
    mask.columns = work.columns  # renames don't reorder columns

    return ApplyResult(
        df=work,
        log=log,
        rows_before=len(original),
        rows_after=len(work),
        cols_before=original.shape[1],
        cols_after=work.shape[1],
        cells_changed=int(mask.to_numpy().sum()),
        changed_mask=mask,
        source_columns=source_columns,
    )


def _changed_cells(original: pd.DataFrame, work: pd.DataFrame) -> pd.DataFrame:
    """True where a surviving cell has a different value than before."""
    cols = list(work.columns)
    before = original.loc[work.index, cols]
    return pd.DataFrame(before.to_numpy() != work[cols].to_numpy(), index=work.index, columns=cols)
