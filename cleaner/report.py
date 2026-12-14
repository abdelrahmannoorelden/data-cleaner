"""A Markdown report of what was found, what the user decided and what changed."""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from .models import KEEP, SEVERITIES, ApplyResult, FileMeta, Issue

ICONS = {"critical": "🔴", "mid": "🟠", "low": "🟡"}


def _table(df: pd.DataFrame) -> str:
    if df is None or df.empty:
        return ""
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False, name=None):
        cells = [str(v).replace("|", "\\|").replace("\n", " ") for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def build_report(
    meta: FileMeta,
    rows: int,
    cols: int,
    issues: list[Issue],
    choices: dict[str, str],
    result: ApplyResult | None,
) -> str:
    out = [
        f"# Data quality report: {meta.filename}",
        "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- **Format:** {meta.format_label}",
        f"- **Size:** {rows:,} rows × {cols:,} columns",
        "- **Issues:** "
        + ", ".join(f"{sum(1 for i in issues if i.severity == s)} {s}" for s in SEVERITIES),
        "",
    ]
    for severity in SEVERITIES:
        group = [i for i in issues if i.severity == severity]
        if not group:
            continue
        out += [f"## {ICONS[severity]} {severity.capitalize()}", ""]
        for issue in group:
            key = choices.get(issue.id, KEEP)
            option = issue.option(key)
            decision = option.label if option else "Keep as is"
            out += [
                f"### {issue.title}",
                "",
                issue.description,
                "",
                f"**Decision:** {decision}",
                "",
            ]
    if result is not None:
        out += [
            "## Changes applied",
            "",
            f"- Rows: {result.rows_before:,} → {result.rows_after:,}",
            f"- Columns: {result.cols_before:,} → {result.cols_after:,}",
            f"- Cells changed: {result.cells_changed:,}",
            "",
        ]
        log = pd.DataFrame(
            [{"Status": r.status, "Decision": r.decision, "Result": r.result} for r in result.log]
        )
        out += [_table(log) if not log.empty else "No changes were selected.", ""]
    return "\n".join(out)
