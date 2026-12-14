"""Write the cleaned DataFrame back in the same format it came in.

CSV: same delimiter, encoding, BOM, quoting style and line endings.
Excel: the original workbook is reopened and only the cleaned sheet is rewritten,
so other sheets stay as they were.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pandas as pd

from .models import FileMeta
from .utils import display_name

CSV_MIME = "text/csv"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def cleaned_filename(filename: str) -> str:
    p = Path(filename)
    return f"{p.stem}_cleaned{p.suffix}"


def mime_type(meta: FileMeta) -> str:
    return XLSX_MIME if meta.file_type == "excel" else CSV_MIME


def export(df: pd.DataFrame, meta: FileMeta) -> tuple[bytes, list[str]]:
    """Return (file bytes, notes about anything that could not be kept identical)."""
    if meta.file_type == "excel":
        return _export_excel(df, meta)
    return _export_csv(df, meta)


def _export_csv(df: pd.DataFrame, meta: FileMeta) -> tuple[bytes, list[str]]:
    notes: list[str] = []
    buf = io.StringIO(newline="")
    writer = csv.writer(
        buf,
        delimiter=meta.delimiter,
        quotechar=meta.quotechar,
        lineterminator=meta.line_terminator,
        quoting=csv.QUOTE_ALL if meta.quote_all else csv.QUOTE_MINIMAL,
    )
    writer.writerow([display_name(c) for c in df.columns])
    writer.writerows(df.itertuples(index=False, name=None))
    text = buf.getvalue()
    if not meta.trailing_newline and text.endswith(meta.line_terminator):
        text = text[: -len(meta.line_terminator)]

    encoding = meta.encoding
    is_utf8 = encoding.lower().replace("_", "-") in {"utf-8", "utf8"}
    if meta.has_bom and is_utf8:
        encoding = "utf-8-sig"
    try:
        return text.encode(encoding), notes
    except (UnicodeEncodeError, LookupError):
        notes.append(
            f"Some new values can't be written in the original encoding ({meta.encoding}), "
            "so the file was saved as UTF-8."
        )
        return text.encode("utf-8"), notes


# --- Excel -------------------------------------------------------------------

_INT = re.compile(r"-?(?:0|[1-9]\d{0,14})")  # no leading zeros: "007" stays text
_FLOAT = re.compile(r"-?(?:0|[1-9]\d*)?\.\d+(?:[eE][+-]?\d+)?|-?(?:0|[1-9]\d*)[eE][+-]?\d+")
_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2}:\d{2})?")


def to_excel_value(value: str):
    """Text -> the cell type Excel would have used (number, date, bool or text)."""
    if value == "":
        return None
    if _INT.fullmatch(value):
        return int(value)
    if _FLOAT.fullmatch(value):
        return float(value)
    if value in ("True", "False"):
        return value == "True"
    if _DATETIME.fullmatch(value):
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            return value
        if len(value) == 10 or dt.time() == datetime.min.time():
            return date(dt.year, dt.month, dt.day)
        return dt
    return value


def _export_excel(df: pd.DataFrame, meta: FileMeta) -> tuple[bytes, list[str]]:
    notes: list[str] = []
    try:
        wb = openpyxl.load_workbook(io.BytesIO(meta.raw_bytes))
    except Exception:
        wb = openpyxl.Workbook()
        wb.active.title = meta.sheet_name or "Sheet1"
        notes.append("The original workbook could not be reopened, so a new one was created.")

    ws = wb[meta.sheet_name] if meta.sheet_name in wb.sheetnames else wb.worksheets[0]
    for merged in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(merged))
    if ws.tables:
        for name in list(ws.tables):
            del ws.tables[name]
        notes.append("Excel table formatting on the cleaned sheet was removed (the data is kept).")
    ws.auto_filter.ref = None
    if ws.max_row:
        ws.delete_rows(1, ws.max_row)

    ws.append([display_name(c) for c in df.columns])
    for row in df.itertuples(index=False, name=None):
        ws.append([to_excel_value(v) for v in row])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), notes
