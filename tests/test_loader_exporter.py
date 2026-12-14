"""The most important promise: if you change nothing, you get your file back unchanged."""

from __future__ import annotations

import io
from datetime import datetime

import openpyxl
import pytest

from cleaner.applier import apply_choices
from cleaner.exporter import cleaned_filename, export
from cleaner.loader import LoadError, load_file
from cleaner.profiler import profile

UNCHANGED_CSVS = {
    "simple": b"a,b\n1,2\n3,4\n",
    "semicolon_crlf_bom_no_final_newline": b"\xef\xbb\xbfa;b\r\n1;2\r\nx;y",
    "quoted_fields": b'name,notes\n"Smith, John","said ""hi"""\nAna,"two\nlines"\n',
    "tabs": b"a\tb\tc\n1\t2\t3\n",
    "latin1": "name,city\nJosé,Málaga\nZoë,Köln\n".encode("latin-1"),
    "quote_all": b'"a","b"\n"1","2"\n',
    "leading_zeros_and_dates": b"id,date,price\n007,05/01/2024,1.50\n010,2024-01-05,2.00\n",
    "duplicate_header": b"a,a,b\n1,2,3\n4,5,6\n",
    "empty_cells": b"a,b,c\n1,,3\n,,\n",
    "pipe": b"a|b\nx|y\n",
}


@pytest.mark.parametrize("raw", UNCHANGED_CSVS.values(), ids=UNCHANGED_CSVS.keys())
def test_keep_everything_returns_identical_csv(raw: bytes):
    df, meta = load_file(raw, "data.csv")
    result = apply_choices(df, profile(df, meta).issues, choices={})
    out, notes = export(result.df, meta)
    assert out == raw
    assert notes == []


def test_detects_format_details():
    _, meta = load_file(UNCHANGED_CSVS["semicolon_crlf_bom_no_final_newline"], "x.csv")
    assert meta.delimiter == ";"
    assert meta.has_bom
    assert meta.line_terminator == "\r\n"
    assert not meta.trailing_newline


def test_values_are_read_as_text():
    df, _ = load_file(UNCHANGED_CSVS["leading_zeros_and_dates"], "x.csv")
    assert df["id"].tolist() == ["007", "010"]
    assert df["price"].tolist() == ["1.50", "2.00"]


def test_duplicate_header_is_kept_internally_unique():
    df, _ = load_file(UNCHANGED_CSVS["duplicate_header"], "x.csv")
    assert df.columns.is_unique
    assert len(df.columns) == 3


def test_ragged_rows_are_padded_or_merged():
    df, meta = load_file(b"a,b,c\n1,2\n1,2,3,4\n", "x.csv")
    assert meta.ragged_rows == {0: 2, 1: 4}
    assert df.iloc[0].tolist() == ["1", "2", ""]
    assert df.iloc[1].tolist() == ["1", "2", "3,4"]


@pytest.mark.parametrize(
    ("raw", "name"),
    [(b"", "x.csv"), (b"  \n \n", "x.csv"), (b"a,b\n1,2\n", "x.json"), (b"not excel", "x.xlsx")],
)
def test_bad_files_raise_a_readable_error(raw, name):
    with pytest.raises(LoadError):
        load_file(raw, name)


def _workbook() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["id", "code", "price", "when", "note"])
    ws.append([1, "007", 9.5, datetime(2024, 1, 5), None])
    ws.append([2, "010", 10, datetime(2024, 2, 6, 13, 30), "hello"])
    other = wb.create_sheet("Other")
    other.append(["untouched", 123])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_round_trip_keeps_values_types_and_other_sheets():
    raw = _workbook()
    df, meta = load_file(raw, "book.xlsx")
    assert meta.sheet_names == ["Data", "Other"]
    out, _ = export(df, meta)

    df2, _ = load_file(out, "book.xlsx")
    assert df2.equals(df)

    wb = openpyxl.load_workbook(io.BytesIO(out))
    ws = wb["Data"]
    assert ws["A2"].value == 1  # still a number
    assert ws["B2"].value == "007"  # still text
    assert ws["C2"].value == 9.5
    assert ws["D2"].value.year == 2024  # still a date
    assert ws["E2"].value is None  # still empty
    assert [c.value for c in wb["Other"][1]] == ["untouched", 123]


def test_excel_choose_sheet():
    df, meta = load_file(_workbook(), "book.xlsx", sheet="Other")
    assert meta.sheet_name == "Other"
    assert list(df.columns) == ["untouched", "123"]


def test_cleaned_filename_keeps_extension():
    assert cleaned_filename("sales 2024.xlsx") == "sales 2024_cleaned.xlsx"
    assert cleaned_filename("data.csv") == "data_cleaned.csv"
