"""Run every check on a dataset and summarise each column."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .checks import ALL_CHECKS
from .models import SEVERITY_RANK, CheckContext, FileMeta, Issue
from .utils import ColumnInfo, analyze_column, display_name, format_number, missing_frame

KIND_LABELS = {"numeric": "number", "date": "date", "text": "text", "empty": "empty"}


@dataclass
class Profile:
    issues: list[Issue]
    columns: dict[str, ColumnInfo]

    def count(self, severity: str) -> int:
        return sum(1 for i in self.issues if i.severity == severity)


def profile(df: pd.DataFrame, meta: FileMeta) -> Profile:
    columns = {col: analyze_column(col, df[col]) for col in df.columns}
    # With a single column an empty row is just a missing value, so it's reported as one.
    if df.shape[1] > 1:
        empty = missing_frame(df).all(axis=1)
    else:
        empty = pd.Series(False, index=df.index)
    ctx = CheckContext(df=df, meta=meta, columns=columns, empty_rows=df.index[empty.to_numpy()])
    issues: list[Issue] = []
    for check in ALL_CHECKS:
        issues.extend(check(ctx))
    # Stable sort keeps the check order inside each severity.
    issues.sort(key=lambda i: SEVERITY_RANK[i.severity])
    _ensure_unique_ids(issues)
    return Profile(issues=issues, columns=columns)


def _ensure_unique_ids(issues: list[Issue]) -> None:
    seen: dict[str, int] = {}
    for issue in issues:
        if issue.id in seen:
            seen[issue.id] += 1
            issue.id = f"{issue.id}#{seen[issue.id]}"
        else:
            seen[issue.id] = 1


def column_summary(df: pd.DataFrame, columns: dict[str, ColumnInfo]) -> pd.DataFrame:
    rows = []
    for col, info in columns.items():
        present = df.loc[~df.index.isin(info.missing_index), col]
        examples = ", ".join(str(v) for v in pd.unique(present.str.strip())[:3])
        row = {
            "Column": display_name(col) or "(blank)",
            "Type": KIND_LABELS[info.kind],
            "Missing": f"{info.missing_count / info.total:.1%}" if info.total else "–",
            "Unique values": info.unique_count,
            "Examples": examples,
        }
        if info.kind == "numeric" and len(info.numbers):
            row["Min"] = format_number(info.numbers.min())
            row["Median"] = format_number(info.numbers.median())
            row["Max"] = format_number(info.numbers.max())
        else:
            row["Min"] = row["Median"] = row["Max"] = ""
        rows.append(row)
    return pd.DataFrame(rows)
