"""Applying choices: only what the user chose, in a safe order, with a log."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import frame

from cleaner.applier import apply_choices, find_conflicts, selected_fixes
from cleaner.exporter import export
from cleaner.loader import load_file
from cleaner.models import KEEP, PHASE_VALUES, FileMeta, FixOption, Issue
from cleaner.profiler import profile

META = FileMeta(filename="t.csv", file_type="csv")
SAMPLES = Path(__file__).resolve().parent.parent / "sample_data"


def test_keep_everything_changes_nothing(messy):
    issues = profile(messy, META).issues
    result = apply_choices(messy, issues, {i.id: KEEP for i in issues})
    assert result.df.equals(messy)
    assert result.log == []
    assert result.cells_changed == 0


def test_only_chosen_fixes_are_applied(messy):
    issues = profile(messy, META).issues
    ws = next(i for i in issues if i.check == "whitespace" and i.column == "Customer Name")
    result = apply_choices(messy, issues, {ws.id: "trim"})
    assert result.df["Customer Name"].tolist()[0] == "Ana"
    assert result.df["Country"].equals(messy["Country"])  # untouched
    assert result.cells_changed == 2
    assert [r.status for r in result.log] == ["applied"]


def test_dropped_column_skips_other_fixes_on_it(messy):
    issues = profile(messy, META).issues
    missing = next(i for i in issues if i.check == "missing_values" and i.column == "Income")
    formatted = next(i for i in issues if i.check == "formatted_numbers")
    choices = {missing.id: "drop_column", formatted.id: "to_number"}
    assert find_conflicts(selected_fixes(issues, choices))
    result = apply_choices(messy, issues, choices)
    assert "Income" not in result.df.columns
    assert [r.status for r in result.log] == ["applied", "skipped"]


def test_renames_run_last_so_other_fixes_still_find_their_column(messy):
    issues = profile(messy, META).issues
    names = next(i for i in issues if i.check == "column_names")
    ws = next(i for i in issues if i.check == "whitespace" and i.column == "Customer Name")
    result = apply_choices(messy, issues, {names.id: "snake_case", ws.id: "trim"})
    assert "customer_name" in result.df.columns
    assert result.df["customer_name"].iloc[0] == "Ana"
    assert all(r.status == "applied" for r in result.log)
    assert list(result.changed_mask.columns) == list(result.df.columns)


def test_duplicates_are_recomputed_after_trimming():
    df = frame({"a": ["x", "x ", "y"], "b": ["1", "1", "2"]})
    issues = profile(df, META).issues
    choices = {i.id: i.recommended_key for i in issues}
    result = apply_choices(df, issues, choices)
    assert len(result.df) == 2


def test_one_failing_fix_does_not_stop_the_others(messy):
    def broken(_df):
        raise ValueError("boom")

    bad = Issue(
        id="bad", check="bad", title="Bad", severity="low", description="",
        options=[FixOption(key="x", label="x", apply=broken, phase=PHASE_VALUES)],
    )  # fmt: skip
    issues = [*profile(messy, META).issues, bad]
    ws = next(i for i in issues if i.check == "whitespace")
    result = apply_choices(messy, issues, {"bad": "x", ws.id: "trim"})
    statuses = {r.issue: r.status for r in result.log}
    assert statuses["Bad"] == "failed"
    assert "applied" in statuses.values()


def test_duplicate_column_names_kept_or_renamed():
    raw = b"a,a,b\n1,2,3\n"
    df, meta = load_file(raw, "x.csv")
    issues = profile(df, meta).issues
    dup = next(i for i in issues if i.check == "duplicate_columns")

    kept, _ = export(apply_choices(df, issues, {}).df, meta)
    assert kept.splitlines()[0] == b"a,a,b"

    renamed, _ = export(apply_choices(df, issues, {dup.id: "rename"}).df, meta)
    assert renamed.splitlines()[0] == b"a,a_2,b"


@pytest.mark.parametrize("name", ["messy_customers.csv", "messy_sales.xlsx"])
def test_samples_have_no_critical_issues_after_recommended_fixes(name):
    df, meta = load_file((SAMPLES / name).read_bytes(), name)
    issues = profile(df, meta).issues
    assert any(i.severity == "critical" for i in issues)

    choices = {i.id: i.recommended_key for i in issues}
    # The broken CSV row has no recommendation (the user must decide): drop it here.
    choices.update({i.id: "drop_rows" for i in issues if i.check == "ragged_rows"})
    result = apply_choices(df, issues, choices)
    assert all(r.status in {"applied", "skipped"} for r in result.log)

    out, _ = export(result.df, meta)
    df2, meta2 = load_file(out, name)
    remaining = profile(df2, meta2).issues
    assert not [i for i in remaining if i.severity == "critical"]
