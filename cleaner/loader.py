"""Read an uploaded file into a DataFrame of strings and remember its exact format.

Everything is read as text. Nothing is converted, so a value like "007" or
"2024-01-05" stays exactly as typed, and a column the user doesn't touch is
written back unchanged.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from pathlib import Path

import pandas as pd
from charset_normalizer import from_bytes

from .models import FileMeta
from .utils import make_unique

CSV_EXTENSIONS = {".csv", ".tsv", ".txt"}
EXCEL_EXTENSIONS = {".xlsx"}
SUPPORTED_EXTENSIONS = CSV_EXTENSIONS | EXCEL_EXTENSIONS
DELIMITERS = [",", ";", "\t", "|"]
UTF8_BOM = b"\xef\xbb\xbf"


class LoadError(Exception):
    """The file can't be read. The message is shown to the user as-is."""


def load_file(raw: bytes, filename: str, sheet: str | None = None) -> tuple[pd.DataFrame, FileMeta]:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise LoadError(
            f"'{ext or filename}' files are not supported. Upload a .csv, .tsv, .txt or .xlsx file."
        )
    if not raw or not raw.strip():
        raise LoadError("The file is empty.")
    if ext in EXCEL_EXTENSIONS:
        return _load_excel(raw, filename, sheet)
    return _load_csv(raw, filename)


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def _decode(raw: bytes) -> tuple[str, str, bool]:
    """Return (text, encoding, has_bom)."""
    if raw.startswith(UTF8_BOM):
        return raw[len(UTF8_BOM) :].decode("utf-8"), "utf-8", True
    try:
        return raw.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        pass
    best = from_bytes(raw).best()
    if best is not None and best.encoding:
        try:
            return raw.decode(best.encoding), best.encoding, False
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode("latin-1"), "latin-1", False


def _line_terminator(text: str) -> str:
    if "\r\n" in text:
        return "\r\n"
    if "\r" in text and "\n" not in text:
        return "\r"
    return "\n"


def _sniff_delimiter(text: str, filename: str) -> str:
    """Pick the delimiter that splits the first lines into the most consistent columns."""
    sample = "\n".join(text.splitlines()[:50])
    best, best_score = None, 0.0
    for delim in DELIMITERS:
        rows = [r for r in csv.reader(io.StringIO(sample, newline=""), delimiter=delim) if r]
        if not rows:
            continue
        counts = Counter(len(r) for r in rows)
        width, freq = counts.most_common(1)[0]
        if width < 2:
            continue
        score = freq / len(rows) + width / 1000  # consistency first, then more columns
        if score > best_score:
            best, best_score = delim, score
    if best:
        return best
    return "\t" if filename.lower().endswith(".tsv") else ","


def _quotes_everything(text: str, delimiter: str, quotechar: str) -> bool:
    lines = [ln for ln in text.splitlines()[:5] if ln.strip()]
    if not lines:
        return False
    for line in lines:
        fields = next(csv.reader([line], delimiter=delimiter, quotechar=quotechar), [])
        if not (line.startswith(quotechar) and line.endswith(quotechar)):
            return False
        if line.count(f"{quotechar}{delimiter}{quotechar}") != len(fields) - 1:
            return False
    return True


def _load_csv(raw: bytes, filename: str) -> tuple[pd.DataFrame, FileMeta]:
    text, encoding, has_bom = _decode(raw)
    if not text.strip():
        raise LoadError("The file is empty.")
    delimiter = _sniff_delimiter(text, filename)
    quotechar = '"'
    try:
        all_rows = list(
            csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, quotechar=quotechar)
        )
    except csv.Error as exc:
        raise LoadError(f"The file could not be parsed as CSV: {exc}") from exc

    rows = [r for r in all_rows if r]  # completely blank lines carry no data
    blank_lines = len(all_rows) - len(rows)
    header, data = rows[0], rows[1:]
    width = len(header)

    # Rows with too few or too many values are kept (and reported as a critical
    # issue): short rows are padded, extra values are joined into the last column.
    ragged: dict[int, int] = {}
    fixed = []
    for label, row in enumerate(data):
        if len(row) != width:
            ragged[label] = len(row)
            if len(row) < width:
                row = row + [""] * (width - len(row))
            else:
                row = row[: width - 1] + [delimiter.join(row[width - 1 :])]
        fixed.append(row)

    df = pd.DataFrame(fixed, columns=make_unique(header), dtype=str)
    if df.empty and not len(df.columns):
        raise LoadError("The file has no columns.")

    meta = FileMeta(
        filename=filename,
        file_type="csv",
        encoding=encoding,
        has_bom=has_bom,
        delimiter=delimiter,
        quotechar=quotechar,
        quote_all=_quotes_everything(text, delimiter, quotechar),
        line_terminator=_line_terminator(text),
        trailing_newline=text.endswith(("\n", "\r")),
        ragged_rows=ragged,
        expected_fields=width,
        blank_lines_skipped=blank_lines,
        raw_bytes=raw,
    )
    return df, meta


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------


def list_sheets(raw: bytes) -> list[str]:
    try:
        return pd.ExcelFile(io.BytesIO(raw), engine="openpyxl").sheet_names
    except Exception as exc:  # corrupted or not really an xlsx
        raise LoadError(f"The Excel file could not be opened: {exc}") from exc


def _load_excel(raw: bytes, filename: str, sheet: str | None) -> tuple[pd.DataFrame, FileMeta]:
    sheets = list_sheets(raw)
    if not sheets:
        raise LoadError("The workbook has no sheets.")
    sheet = sheet if sheet in sheets else sheets[0]
    try:
        grid = pd.read_excel(
            io.BytesIO(raw), sheet_name=sheet, header=None, dtype=str, keep_default_na=False
        )
    except Exception as exc:
        raise LoadError(f"Sheet '{sheet}' could not be read: {exc}") from exc
    if grid.empty:
        raise LoadError(f"Sheet '{sheet}' is empty.")

    grid = grid.fillna("").astype(str)
    header = [str(v) for v in grid.iloc[0].tolist()]
    df = pd.DataFrame(grid.iloc[1:].to_numpy(), columns=make_unique(header), dtype=str)

    meta = FileMeta(
        filename=filename,
        file_type="excel",
        sheet_name=sheet,
        sheet_names=sheets,
        expected_fields=len(header),
        raw_bytes=raw,
    )
    return df, meta
