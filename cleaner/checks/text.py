"""Text problems: extra spaces, and the same value written in different ways."""

from __future__ import annotations

import re

import pandas as pd

from .. import fixes
from ..models import PHASE_NORMALIZE, CheckContext, FixOption, Issue
from ..utils import column_label, missing_mask, plural, row_number, show_spaces


def _collapse(value: str) -> str:
    return re.sub(r"\s{2,}", " ", value.strip())


def check_whitespace(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col in ctx.df.columns:
        s = ctx.df[col]
        stripped = s.str.strip()
        has_value = stripped != ""
        around = (s != stripped) & has_value
        inside = stripped.str.contains(r"\s{2,}", regex=True) & has_value
        if not (around.any() or inside.any()):
            continue
        name = column_label(col)
        n_around, n_inside = int(around.sum()), int(inside.sum())
        affected = around | inside
        idx = s.index[affected.to_numpy()]

        parts = []
        if n_around:
            parts.append(f"{plural(n_around, 'value')} with spaces at the start or end")
        if n_inside:
            parts.append(f"{plural(n_inside, 'value')} with repeated spaces inside")
        shown = s.loc[idx[:10]]
        examples = pd.DataFrame(
            {
                "Row #": [row_number(i) for i in shown.index],
                "Value (· = space)": [show_spaces(v) for v in shown],
                "Becomes": [_collapse(v) if n_inside else v.strip() for v in shown],
            }
        )

        options = []
        if n_around:
            options.append(
                FixOption(
                    key="trim",
                    label="Remove spaces at the start and end of values",
                    apply=fixes.map_values(col, None, str.strip, "Trimmed spaces"),
                    phase=PHASE_NORMALIZE,
                    requires_columns=(col,),
                    recommended=not n_inside,
                )
            )
        if n_inside:
            options.append(
                FixOption(
                    key="trim_collapse",
                    label="Remove spaces at the ends and collapse repeated spaces inside",
                    apply=fixes.map_values(col, None, _collapse, "Trimmed and collapsed spaces"),
                    phase=PHASE_NORMALIZE,
                    requires_columns=(col,),
                    recommended=True,
                )
            )
        issues.append(
            Issue(
                id=f"whitespace:{col}",
                check="whitespace",
                column=col,
                title=f"'{name}': extra spaces in {plural(len(idx), 'value')}",
                severity="low",
                description=(
                    f"In '{name}' there are {' and '.join(parts)}. Invisible spaces make 'Cairo' and "
                    "'Cairo ' count as different values in filters, joins and group-bys."
                ),
                affected_rows=len(idx),
                affected_index=idx,
                examples=examples,
                options=options,
            )
        )
    return issues


_ABBREVIATION = re.compile(r"(?:\w\.)+\w?\.?")  # u.s.a. / u.s / e.u.


def category_key(value: str) -> str:
    """Values with the same key are the same thing written differently."""
    key = value.strip().casefold()
    if _ABBREVIATION.fullmatch(key):
        key = key.replace(".", "")
    return re.sub(r"[\s_\-]+", " ", key).strip()


def _best_spelling(variants: list[tuple[str, int]]) -> str:
    """Most common spelling; on a tie prefer one that isn't all lower/upper case.
    Repeated spaces are always collapsed, since the grouping ignores them anyway."""

    def score(item: tuple[str, int]):
        value, count = item
        mixed_case = not (value.islower() or value.isupper())
        return (count, mixed_case)

    return _collapse(max(variants, key=score)[0])


def _unify(col: str, canonical: dict[str, str]):
    def transform(value: str) -> str:
        if not value.strip():
            return value
        return canonical.get(category_key(value), value)

    return fixes.map_values(col, None, transform, "Unified spellings")


def check_inconsistent_categories(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col, info in ctx.columns.items():
        if info.kind != "text":
            continue
        s = ctx.df[col]
        present = s[~missing_mask(s)].str.strip()
        counts = present.value_counts()  # most common first
        groups: dict[str, list[tuple[str, int]]] = {}
        for value, count in counts.items():
            groups.setdefault(category_key(value), []).append((value, int(count)))
        # Variants that differ only by repeated spaces are left to the whitespace check.
        groups = {k: v for k, v in groups.items() if len({_collapse(value) for value, _ in v}) > 1}
        if not groups:
            continue

        canonical = {k: _best_spelling(variants) for k, variants in groups.items()}
        rows = []
        affected = 0
        for key, variants in sorted(groups.items(), key=lambda kv: -sum(c for _, c in kv[1])):
            for value, count in variants:
                if _collapse(value) != canonical[key]:
                    rows.append({"Written as": value, "Rows": count, "Becomes": canonical[key]})
                    affected += count
        name = column_label(col)
        first = rows[0]
        target = {v: canonical.get(category_key(v), v) for v in pd.unique(present)}
        idx = present.index[(present.map(target) != present).to_numpy()]
        issues.append(
            Issue(
                id=f"categories:{col}",
                check="inconsistent_categories",
                column=col,
                title=f"'{name}': {plural(len(groups), 'value')} written in different ways",
                severity="mid",
                description=(
                    f"In '{name}', {plural(len(groups), 'value')} appear in several spellings that differ "
                    f"only in capitals, spaces, dots or dashes ({plural(affected, 'row')}). Each spelling "
                    "is counted as a separate category, which splits your groups and counts. "
                    "The fix uses the most common spelling of each value."
                ),
                affected_rows=affected,
                affected_index=idx,
                examples=pd.DataFrame(rows[:15]),
                options=[
                    FixOption(
                        key="unify",
                        label=(
                            "Use the most common spelling for each value "
                            f"(e.g. '{first['Written as']}' → '{first['Becomes']}')"
                        ),
                        apply=_unify(col, canonical),
                        phase=PHASE_NORMALIZE,
                        requires_columns=(col,),
                        recommended=True,
                    )
                ],
            )
        )
    return issues
