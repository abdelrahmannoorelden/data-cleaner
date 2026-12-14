"""Streamlit UI: upload → review issues → choose fixes → apply → download.

This file only handles the screen. All data logic lives in the `cleaner` package.
Run with:  streamlit run app.py
"""

from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from cleaner.applier import apply_choices, find_conflicts, selected_fixes
from cleaner.exporter import cleaned_filename, export, mime_type
from cleaner.loader import LoadError, load_file
from cleaner.models import KEEP, SEVERITIES
from cleaner.profiler import column_summary, profile
from cleaner.report import build_report
from cleaner.utils import for_display, row_number

SAMPLES = Path(__file__).parent / "sample_data"
SAMPLE_FILES = {
    "Try a sample CSV": "messy_customers.csv",
    "Try a sample Excel file": "messy_sales.xlsx",
}
ICON = {"critical": "🔴", "mid": "🟠", "low": "🟡"}
HELP = {
    "critical": "Data is broken or unusable as it is.",
    "mid": "Will distort analysis if ignored.",
    "low": "Cosmetic or minor.",
}
HIGHLIGHT = "background-color: rgba(37, 99, 235, 0.22)"

st.set_page_config(page_title="Data Cleaner", page_icon="🧹", layout="wide")


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------
# st.session_state keeps values between reruns (Streamlit reruns this whole
# script after every click). We store:
#   source  -> the uploaded file (name, bytes)
#   ds      -> the current dataset: df, meta, profile, version, round
#   result  -> the last applied result and the choices it was made with
# Every user choice is a radio widget keyed by "choice::<version>::<issue id>".


def choice_key(ds: dict, issue_id: str) -> str:
    return f"choice::{ds['version']}::{issue_id}"


def current_choices(ds: dict) -> dict[str, str]:
    return {i.id: st.session_state.get(choice_key(ds, i.id), KEEP) for i in ds["profile"].issues}


def set_dataset(df: pd.DataFrame, meta, round_number: int = 1) -> None:
    st.session_state.version = st.session_state.get("version", 0) + 1
    prof = profile(df, meta)
    st.session_state.ds = {
        "version": st.session_state.version,
        "df": df,
        "meta": meta,
        "profile": prof,
        "summary": column_summary(df, prof.columns),
        "round": round_number,
    }
    st.session_state.pop("result", None)
    st.session_state.pop("load_error", None)


def open_file(name: str, data: bytes, origin: str, sheet: str | None = None) -> None:
    st.session_state.source = {"name": name, "data": data, "origin": origin}
    try:
        df, meta = load_file(data, name, sheet)
    except LoadError as exc:
        st.session_state.pop("ds", None)
        st.session_state.pop("result", None)
        st.session_state.load_error = str(exc)
        return
    set_dataset(df, meta)


def open_sample(label: str) -> None:
    name = SAMPLE_FILES[label]
    open_file(name, (SAMPLES / name).read_bytes(), origin="sample")


def change_sheet(widget_key: str) -> None:
    src = st.session_state.source
    open_file(src["name"], src["data"], src["origin"], st.session_state[widget_key])


def set_all(to_recommended: bool) -> None:
    ds = st.session_state.ds
    for issue in ds["profile"].issues:
        st.session_state[choice_key(ds, issue.id)] = (
            issue.recommended_key if to_recommended else KEEP
        )


def run_apply() -> None:
    ds = st.session_state.ds
    choices = current_choices(ds)
    result = apply_choices(ds["df"], ds["profile"].issues, choices)
    data, notes = export(result.df, ds["meta"])
    st.session_state.result = {
        "version": ds["version"],
        "choices": choices,
        "res": result,
        "file": data,
        "notes": notes,
    }


def continue_cleaning() -> None:
    """Start a new round on the cleaned data (new issues can appear after fixes)."""
    ds, result = st.session_state.ds, st.session_state.result["res"]
    meta = dataclasses.replace(ds["meta"], ragged_rows={}, blank_lines_skipped=0)
    set_dataset(result.df.reset_index(drop=True), meta, ds["round"] + 1)


# ---------------------------------------------------------------------------
# Screen sections
# ---------------------------------------------------------------------------


def sidebar() -> None:
    with st.sidebar:
        st.header("How it works")
        st.markdown(
            "1. **Upload** a CSV or Excel file.\n"
            "2. **Review** every issue, grouped by severity.\n"
            "3. **Choose** what to do with each one. Everything starts as *Keep as is*.\n"
            "4. **Apply** and check the change log.\n"
            "5. **Download** the cleaned file in the same format."
        )
        st.divider()
        st.markdown("**Severity**")
        for sev in SEVERITIES:
            st.markdown(f"{ICON[sev]} **{sev.capitalize()}**: {HELP[sev]}")
        st.divider()
        st.caption(
            "Your file is processed in memory and never stored. Nothing changes unless you choose it."
        )


def upload_section() -> None:
    uploaded = st.file_uploader(
        "Upload a data file", type=["csv", "tsv", "txt", "xlsx"], label_visibility="collapsed"
    )
    if uploaded is not None:
        data = uploaded.getvalue()
        key = f"{uploaded.name}:{hashlib.sha1(data).hexdigest()}"
        if st.session_state.get("last_upload") != key:  # a new file was dropped in
            st.session_state.last_upload = key
            open_file(uploaded.name, data, origin="upload")
    else:
        if st.session_state.pop("last_upload", None) is not None:
            src = st.session_state.get("source")
            if src and src["origin"] == "upload":  # the user removed their file
                for k in ("source", "ds", "result", "load_error"):
                    st.session_state.pop(k, None)

    cols = st.columns(len(SAMPLE_FILES) + 2)
    for col, label in zip(cols, SAMPLE_FILES, strict=False):
        col.button(label, on_click=open_sample, args=(label,), width="stretch")


def overview_section(ds: dict) -> None:
    df, meta, prof = ds["df"], ds["meta"], ds["profile"]
    round_note = f" · cleaning round {ds['round']}" if ds["round"] > 1 else ""
    st.subheader(f"1. File overview: {meta.filename}{round_note}")

    if meta.file_type == "excel" and len(meta.sheet_names) > 1 and ds["round"] == 1:
        st.selectbox(
            "Sheet to clean (other sheets are kept as they are)",
            meta.sheet_names,
            index=meta.sheet_names.index(meta.sheet_name),
            key=f"sheet::{ds['version']}",
            on_change=change_sheet,
            args=(f"sheet::{ds['version']}",),
        )

    c = st.columns(4)
    c[0].metric("Rows", f"{len(df):,}")
    c[1].metric("Columns", f"{df.shape[1]:,}")
    c[2].metric("Issues found", len(prof.issues))
    c[3].metric("Critical issues", prof.count("critical"))
    st.caption(f"Format detected: {meta.format_label}")
    if meta.blank_lines_skipped:
        st.caption(
            f"{meta.blank_lines_skipped:,} completely blank lines were skipped while reading."
        )
    if df.empty:
        st.warning("The file has a header but no data rows.")

    with st.expander("Column profile", expanded=True):
        st.dataframe(ds["summary"], hide_index=True)
    with st.expander("Preview the data (first 100 rows)"):
        preview = for_display(df.head(100))
        preview.insert(0, "Row #", [row_number(i) for i in preview.index], allow_duplicates=True)
        st.dataframe(for_display(preview), hide_index=True)


def render_issue(ds: dict, issue) -> None:
    with st.expander(issue.title, expanded=issue.severity == "critical"):
        st.markdown(issue.description)
        if issue.examples is not None and not issue.examples.empty:
            st.dataframe(for_display(issue.examples), hide_index=True)
        if not issue.options:
            st.info("Nothing can be changed automatically here. Review it yourself.")
            return
        labels = {KEEP: "Keep as is (no change)"}
        for option in issue.options:
            labels[option.key] = option.label + ("  ·  ✓ recommended" if option.recommended else "")
        st.radio(
            "What should happen?",
            list(labels),
            format_func=labels.__getitem__,
            key=choice_key(ds, issue.id),
        )


def issues_section(ds: dict) -> None:
    prof = ds["profile"]
    st.subheader("2. Issues found")
    if not prof.issues:
        st.success("No issues found. Your data looks clean! You can still download it below.")
        return

    c = st.columns(3)
    for col, sev in zip(c, SEVERITIES, strict=True):
        col.metric(f"{ICON[sev]} {sev.capitalize()}", prof.count(sev), help=HELP[sev])

    b = st.columns(3)
    b[0].button("Select all recommended fixes", on_click=set_all, args=(True,), width="stretch")
    b[1].button("Reset everything to keep", on_click=set_all, args=(False,), width="stretch")
    st.caption(
        "“Select all recommended” only fills in the choices for you. Review them before applying. "
        "Outliers are never recommended: only you can tell if they are real."
    )

    tabs = st.tabs([f"{ICON[s]} {s.capitalize()} ({prof.count(s)})" for s in SEVERITIES])
    for tab, sev in zip(tabs, SEVERITIES, strict=True):
        with tab:
            group = [i for i in prof.issues if i.severity == sev]
            if not group:
                st.write(f"No {sev} issues.")
            for issue in group:
                render_issue(ds, issue)


def apply_section(ds: dict) -> None:
    st.subheader("3. Review your choices and apply")
    choices = current_choices(ds)
    selected = selected_fixes(ds["profile"].issues, choices)
    if selected:
        table = pd.DataFrame(
            [
                {
                    "Severity": f"{ICON[i.severity]} {i.severity}",
                    "Issue": i.title,
                    "Change": o.label,
                }
                for i, o in selected
            ]
        )
        st.dataframe(table, hide_index=True)
        for warning in find_conflicts(selected):
            st.warning(warning)
        label = f"Apply {len(selected)} change{'s' if len(selected) != 1 else ''}"
    else:
        st.info("Nothing is selected, so the file will be kept exactly as it is.")
        label = "Create the output file (no changes)"
    st.button(label, type="primary", on_click=run_apply)


def changed_rows_view(ds: dict, res) -> None:
    changed = res.changed_mask.any(axis=1).to_numpy()
    idx = res.df.index[changed][:200]
    if len(idx) == 0:
        st.caption("No cell values changed (only rows, columns or names, if anything).")
        return
    after = for_display(res.df.loc[idx])
    mask = res.changed_mask.loc[idx].to_numpy()
    after.insert(0, "Row #", [row_number(i) for i in idx], allow_duplicates=True)
    styles = np.where(np.hstack([np.zeros((len(idx), 1), bool), mask]), HIGHLIGHT, "")
    styled = after.style.apply(
        lambda _: pd.DataFrame(styles, index=after.index, columns=after.columns), axis=None
    )
    before = ds["df"].loc[idx, res.source_columns].copy()
    before.columns = after.columns[1:]
    before.insert(0, "Row #", after["Row #"].to_numpy(), allow_duplicates=True)

    st.caption(
        f"{int(changed.sum()):,} rows have changed cells (showing up to 200). "
        "Row # is the row number in your original file."
    )
    t1, t2 = st.tabs(["After (changed cells highlighted)", "Before"])
    with t1:
        st.dataframe(styled, hide_index=True)
    with t2:
        st.dataframe(before, hide_index=True)


def results_section(ds: dict) -> None:
    saved = st.session_state.get("result")
    if not saved or saved["version"] != ds["version"]:
        return
    res, meta = saved["res"], ds["meta"]
    st.subheader("4. Results")
    if saved["choices"] != current_choices(ds):
        st.warning(
            "You changed your choices after applying. Click Apply again to update the result."
        )

    c = st.columns(3)
    c[0].metric("Rows", f"{res.rows_after:,}", delta=f"{res.rows_after - res.rows_before:,}")
    c[1].metric("Columns", f"{res.cols_after:,}", delta=f"{res.cols_after - res.cols_before:,}")
    c[2].metric("Cells changed", f"{res.cells_changed:,}")

    if res.log:
        status_icon = {"applied": "✅", "skipped": "⏭️", "failed": "❌"}
        log = pd.DataFrame(
            [
                {
                    "": status_icon[r.status],
                    "Issue": r.issue,
                    "What happened": r.result,
                }
                for r in res.log
            ]
        )
        st.markdown("**Change log**")
        st.dataframe(log, hide_index=True)
        changed_rows_view(ds, res)

    for note in saved["notes"]:
        st.info(note)

    report = build_report(
        meta, len(ds["df"]), ds["df"].shape[1], ds["profile"].issues, saved["choices"], res
    )
    st.markdown(f"**Your file:** `{cleaned_filename(meta.filename)}` (same format as the original)")
    d = st.columns(3)
    d[0].download_button(
        "⬇️ Download the cleaned file",
        data=saved["file"],
        file_name=cleaned_filename(meta.filename),
        mime=mime_type(meta),
        type="primary",
        on_click="ignore",
        width="stretch",
    )
    d[1].download_button(
        "⬇️ Download the report (.md)",
        data=report.encode("utf-8"),
        file_name=f"{Path(meta.filename).stem}_report.md",
        mime="text/markdown",
        on_click="ignore",
        width="stretch",
    )
    d[2].button(
        "🔁 Analyze the cleaned data again",
        on_click=continue_cleaning,
        width="stretch",
        help="Fixes can reveal new issues (for example, removing text leaves empty cells). "
        "This runs every check again on the cleaned data.",
    )


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


def main() -> None:
    sidebar()
    st.title("🧹 Data Cleaner")
    st.write(
        "Upload a CSV or Excel file to get a data quality report. You decide what changes, "
        "then download the cleaned file in the same format."
    )
    upload_section()

    if "load_error" in st.session_state:
        st.error(f"Couldn't read the file: {st.session_state.load_error}")
        return
    ds = st.session_state.get("ds")
    if ds is None:
        st.info("Upload a file or try one of the samples to get started.")
        return

    st.divider()
    overview_section(ds)
    st.divider()
    issues_section(ds)
    st.divider()
    apply_section(ds)
    results_section(ds)


main()
