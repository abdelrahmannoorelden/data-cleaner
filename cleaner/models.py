"""Data structures shared by every part of the app.

The whole design rests on one idea: every check returns `Issue` objects with the
same shape, and every issue offers a list of `FixOption`s. The UI only shows
issues and options, the applier only runs options. So a new check can be added
without touching the UI, the applier or the exporter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

SEVERITIES = ("critical", "mid", "low")
SEVERITY_RANK = {name: rank for rank, name in enumerate(SEVERITIES)}

# The choice every issue starts with. If the user never changes anything,
# the output file is the input file.
KEEP = "keep"

# Fixes run in phases so that one choice cannot break another.
# Example: "drop column X" runs before "fill missing values in X", so the fill is
# skipped instead of crashing. Renames run last, so every other fix can still find
# its column by its original name.
PHASE_STRUCTURE = 1  # drop columns, drop broken/empty rows
PHASE_CONVERT = 2  # number/type conversions
PHASE_NORMALIZE = 3  # trim spaces, unify spellings, reformat dates
PHASE_VALUES = 4  # fill missing values, cap outliers
PHASE_DROP_ROWS = 5  # drop duplicates and rows the user chose to remove
PHASE_RENAME = 6  # rename columns

# A fix receives the working DataFrame and returns the new DataFrame plus a
# one-line description of what it actually did (used in the change log).
FixFn = Callable[[pd.DataFrame], tuple[pd.DataFrame, str]]


@dataclass
class FixOption:
    key: str
    label: str
    apply: FixFn
    phase: int
    requires_columns: tuple[str, ...] = ()
    recommended: bool = False


@dataclass
class Issue:
    id: str
    check: str
    title: str
    severity: str
    description: str
    column: str | None = None
    affected_rows: int = 0
    options: list[FixOption] = field(default_factory=list)
    examples: pd.DataFrame | None = None
    # Row labels involved in the issue (used by tests and the evaluation script).
    affected_index: pd.Index | None = None

    def option(self, key: str) -> FixOption | None:
        return next((o for o in self.options if o.key == key), None)

    @property
    def recommended_key(self) -> str:
        return next((o.key for o in self.options if o.recommended), KEEP)


@dataclass
class FileMeta:
    """Everything needed to write the file back in exactly the same format."""

    filename: str
    file_type: str  # "csv" or "excel"
    encoding: str = "utf-8"
    has_bom: bool = False
    delimiter: str = ","
    quotechar: str = '"'
    quote_all: bool = False
    line_terminator: str = "\n"
    trailing_newline: bool = True
    sheet_name: str | None = None
    sheet_names: list[str] = field(default_factory=list)
    # Rows whose number of values did not match the header: row label -> values found
    ragged_rows: dict[int, int] = field(default_factory=dict)
    expected_fields: int = 0
    blank_lines_skipped: int = 0
    # Original upload, kept so an Excel workbook can be rewritten in place
    # (other sheets stay untouched).
    raw_bytes: bytes = b""

    @property
    def format_label(self) -> str:
        if self.file_type == "excel":
            return f"Excel workbook, sheet '{self.sheet_name}'"
        names = {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}
        delim = names.get(self.delimiter, repr(self.delimiter))
        endings = {"\r\n": "Windows (CRLF)", "\n": "Unix (LF)", "\r": "old Mac (CR)"}
        bom = " with BOM" if self.has_bom else ""
        return (
            f"CSV, {delim}-separated, {self.encoding}{bom}, "
            f"{endings.get(self.line_terminator, 'LF')} line endings"
        )


@dataclass
class CheckContext:
    """What every check receives."""

    df: pd.DataFrame
    meta: FileMeta
    columns: dict  # column name -> ColumnInfo (see utils.analyze_column)
    empty_rows: pd.Index | None = None  # rows with no values at all


@dataclass
class ChangeRecord:
    severity: str
    issue: str
    decision: str
    result: str
    status: str  # "applied", "skipped" or "failed"


@dataclass
class ApplyResult:
    df: pd.DataFrame
    log: list[ChangeRecord]
    rows_before: int
    rows_after: int
    cols_before: int
    cols_after: int
    cells_changed: int
    # True where a cell's value changed. Same index and columns as `df`.
    changed_mask: pd.DataFrame
    # The original name of each column of `df` (they may have been renamed).
    source_columns: list[str] = field(default_factory=list)

    @property
    def applied(self) -> list[ChangeRecord]:
        return [r for r in self.log if r.status == "applied"]
