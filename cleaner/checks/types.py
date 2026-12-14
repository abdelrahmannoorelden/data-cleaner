"""Type problems: text mixed into number columns, formatted numbers, mixed date formats."""

from __future__ import annotations

from collections import Counter

import pandas as pd

from .. import fixes
from ..models import (
    PHASE_CONVERT,
    PHASE_DROP_ROWS,
    PHASE_NORMALIZE,
    CheckContext,
    FixOption,
    Issue,
)
from ..utils import (
    column_label,
    date_shape,
    missing_mask,
    normalize_number,
    parse_date,
    plural,
)


def check_mixed_types(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col, info in ctx.columns.items():
        bad = info.non_numeric_index
        if info.kind != "numeric" or len(bad) == 0:
            continue
        name = column_label(col)
        values = ctx.df.loc[bad, col].value_counts()
        shown = ", ".join(f"'{v}'" for v in values.index[:3])

        def blank(value: str) -> str:
            if missing_mask(pd.Series([value])).iloc[0] or normalize_number(value) is not None:
                return value
            return ""

        issues.append(
            Issue(
                id=f"mixed_types:{col}",
                check="mixed_types",
                column=col,
                title=f"'{name}' mixes numbers and text ({plural(len(bad), 'text value')})",
                severity="critical",
                description=(
                    f"{info.numeric_ratio:.0%} of the values in '{name}' are numbers, but "
                    f"**{len(bad):,}** are not (for example {shown}). Calculations on this column "
                    "will fail, or silently skip these rows."
                ),
                affected_rows=len(bad),
                affected_index=bad,
                examples=pd.DataFrame(
                    {"Text value": values.index[:10], "Rows": values.to_numpy()[:10]}
                ),
                options=[
                    FixOption(
                        key="blank",
                        label=f"Replace the {plural(len(bad), 'text value')} with empty cells",
                        apply=fixes.map_values(
                            col, bad, blank, "Removed text from a number column"
                        ),
                        phase=PHASE_CONVERT,
                        requires_columns=(col,),
                        recommended=True,
                    ),
                    FixOption(
                        key="drop_rows",
                        label=f"Drop the {plural(len(bad), 'row')} with text values",
                        apply=fixes.drop_rows(bad, f"with text in '{name}'"),
                        phase=PHASE_DROP_ROWS,
                        requires_columns=(col,),
                    ),
                ],
            )
        )
    return issues


def check_formatted_numbers(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col, info in ctx.columns.items():
        idx = info.formatted_index
        if info.kind != "numeric" or len(idx) == 0:
            continue
        name = column_label(col)
        values = pd.unique(ctx.df.loc[idx, col])
        examples = pd.DataFrame(
            {"Written as": values[:10], "Becomes": [normalize_number(v) for v in values[:10]]}
        )
        has_percent = any("%" in v for v in values)
        note = " Percent signs are removed, so '15%' becomes 15." if has_percent else ""
        first = values[0]

        def strip(value: str) -> str:
            plain = normalize_number(value)
            return value if plain is None else plain

        issues.append(
            Issue(
                id=f"formatted_numbers:{col}",
                check="formatted_numbers",
                column=col,
                title=f"'{name}': {plural(len(idx), 'number')} stored with symbols or separators",
                severity="mid",
                description=(
                    f"**{len(idx):,}** values in '{name}' are numbers written with currency signs, "
                    "thousands separators or percent signs (for example "
                    f"'{first}'). Tools read these as text, so sums and averages ignore them.{note}"
                ),
                affected_rows=len(idx),
                affected_index=idx,
                examples=examples,
                options=[
                    FixOption(
                        key="to_number",
                        label=f"Convert to plain numbers (e.g. '{first}' → '{normalize_number(first)}')",
                        apply=fixes.map_values(col, idx, strip, "Converted formatted numbers"),
                        phase=PHASE_CONVERT,
                        requires_columns=(col,),
                        recommended=True,
                    )
                ],
            )
        )
    return issues


def _date_fix(col: str, dayfirst: bool, out_format: str):
    def transform(value: str) -> str:
        if date_shape(value) is None:
            return value
        parsed = parse_date(value, dayfirst=dayfirst)
        return value if parsed is None else parsed.strftime(out_format)

    return fixes.map_values(col, None, transform, "Standardized dates")


def _date_example(shapes: dict, dayfirst: bool, out_format: str) -> str:
    """'03/04/2024' → '2024-04-03': prefer an example that actually changes."""
    candidates = [v for v, s in shapes.items() if " or " in s.family]
    candidates += [v for v, s in shapes.items() if s.family != "YYYY-MM-DD"]
    v = candidates[0] if candidates else next(iter(shapes))
    parsed = parse_date(v, dayfirst=dayfirst)
    return f"'{v}' → '{parsed.strftime(out_format)}'" if parsed else ""


def check_mixed_dates(ctx: CheckContext) -> list[Issue]:
    issues = []
    for col, info in ctx.columns.items():
        if info.kind != "date" or not info.date_shapes:
            continue
        present = ctx.df.loc[~ctx.df.index.isin(info.missing_index), col]
        shapes = present.map(info.date_shapes)
        known = shapes.dropna()
        families = Counter(s.family for s in known)
        day_evidence = sum(1 for s in known if s.order == "dayfirst")
        month_evidence = sum(1 for s in known if s.order == "monthfirst")
        conflict = day_evidence > 0 and month_evidence > 0
        if len(families) < 2 and not conflict:
            continue

        name = column_label(col)
        out_format = "%Y-%m-%d %H:%M:%S" if any(s.has_time for s in known) else "%Y-%m-%d"
        out_label = "YYYY-MM-DD hh:mm:ss" if "%H" in out_format else "YYYY-MM-DD"
        example_by_family: dict[str, str] = {}
        for value in present:
            shape = info.date_shapes.get(value)
            if shape is not None:
                example_by_family.setdefault(shape.family, value)
        examples = pd.DataFrame(
            {
                "Format": list(families),
                "Rows": [families[f] for f in families],
                "Example": [example_by_family[f] for f in families],
            }
        )

        # "DD/MM/YYYY or MM/DD/YYYY" formats need the user to confirm the order.
        needs_order = any(" or " in f for f in families)
        if len(families) > 1:
            title = f"'{name}': dates in {len(families)} different formats"
            description = (
                f"Dates in '{name}' are written in **{len(families)} different formats**, so they "
                "can't be sorted, filtered or compared reliably."
            )
        else:
            title = f"'{name}': inconsistent day/month order"
            description = f"Dates in '{name}' don't use the same day/month order."

        def sample(dayfirst: bool, info=info, out_format=out_format) -> str:
            return _date_example(info.date_shapes, dayfirst, out_format)

        options = []
        if not needs_order:
            options.append(
                FixOption(
                    key="iso",
                    label=f"Convert all dates to {out_label} (e.g. {sample(True)})",
                    apply=_date_fix(col, True, out_format),
                    phase=PHASE_NORMALIZE,
                    requires_columns=(col,),
                    recommended=True,
                )
            )
        else:
            if conflict:
                description += (
                    f" Some values only make sense as day/month ({day_evidence:,}) and others only "
                    f"as month/day ({month_evidence:,}), so the order is inconsistent. Values that "
                    "can only be read one way are always read that way."
                )
            elif day_evidence:
                description += " Values like '25/03' show the order is day/month."
            elif month_evidence:
                description += " Values like '03/25' show the order is month/day."
            else:
                description += (
                    " Values like '03/04/2024' could be 3 April or March 4, and nothing in the "
                    "column settles it. Pick the order your data uses."
                )
            options.append(
                FixOption(
                    key="iso_dayfirst",
                    label=f"Convert to {out_label}, reading as day/month (e.g. {sample(True)})",
                    apply=_date_fix(col, True, out_format),
                    phase=PHASE_NORMALIZE,
                    requires_columns=(col,),
                    recommended=day_evidence > 0 and month_evidence == 0,
                )
            )
            options.append(
                FixOption(
                    key="iso_monthfirst",
                    label=f"Convert to {out_label}, reading as month/day (e.g. {sample(False)})",
                    apply=_date_fix(col, False, out_format),
                    phase=PHASE_NORMALIZE,
                    requires_columns=(col,),
                    recommended=month_evidence > 0 and day_evidence == 0,
                )
            )

        issues.append(
            Issue(
                id=f"mixed_dates:{col}",
                check="mixed_dates",
                column=col,
                title=title,
                severity="mid" if conflict else "low",
                description=description,
                affected_rows=len(known),
                affected_index=known.index,
                examples=examples,
                options=options,
            )
        )
    return issues
