"""Small helpers: missing values, number and date parsing, column analysis, display.

The data is always kept as text (strings). These helpers decide what a piece of
text *means* (a number? a date? a placeholder for "missing"?) without changing it.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

# ---------------------------------------------------------------------------
# Column names
# ---------------------------------------------------------------------------

# Duplicate column names are made unique internally as "name<MARKER>2".
# The exporter removes the marker, so a duplicate header the user keeps is
# written back exactly as it was.
DUP_MARKER = "\x1f"


def display_name(col: object) -> str:
    return str(col).split(DUP_MARKER, 1)[0]


def plural(n: int, word: str) -> str:
    """plural(1, "row") -> '1 row', plural(3, "row") -> '3 rows'."""
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


def column_label(col: object) -> str:
    """Name used in the report. Duplicate names get a suffix so you can tell them apart."""
    base, marker, number = str(col).partition(DUP_MARKER)
    base = base or "(blank)"
    return f"{base} (copy {number})" if marker else base


def make_unique(names: list[str]) -> list[str]:
    counts: Counter[str] = Counter()
    unique = []
    for name in names:
        counts[name] += 1
        unique.append(name if counts[name] == 1 else f"{name}{DUP_MARKER}{counts[name]}")
    return unique


def for_display(df: pd.DataFrame) -> pd.DataFrame:
    """Copy with readable, unique column names (Streamlit needs unique names)."""
    out = df.copy()
    seen: Counter[str] = Counter()
    names = []
    for col in df.columns:
        base = display_name(col) or "(blank)"
        seen[base] += 1
        names.append(base if seen[base] == 1 else f"{base} ({seen[base]})")
    out.columns = names
    return out


def to_snake_case(name: str) -> str:
    s = name.strip()
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", s)  # camelCase -> camel_Case
    s = s.lower()
    s = re.sub(r"[^\w]+", "_", s)
    return re.sub(r"_+", "_", s).strip("_")


def rename_all(columns: list[str], transform) -> list[str]:
    """Apply `transform` to every column name, keep duplicate markers, avoid collisions."""
    used: set[str] = set()
    new_names = []
    for position, col in enumerate(columns, start=1):
        base, marker, number = str(col).partition(DUP_MARKER)
        new_base = transform(base) or f"column_{position}"
        suffix = f"{marker}{number}" if marker else ""
        candidate, k = f"{new_base}{suffix}", 2
        while candidate in used:
            candidate = f"{new_base}_{k}{suffix}"
            k += 1
        used.add(candidate)
        new_names.append(candidate)
    return new_names


# ---------------------------------------------------------------------------
# Missing values
# ---------------------------------------------------------------------------

# Text that people commonly type when a value is missing.
MISSING_TOKENS = frozenset(
    {"na", "n/a", "nan", "null", "none", "nil", "-", "--", "?", "missing", "#n/a", "undefined"}
)


def missing_mask(s: pd.Series) -> pd.Series:
    stripped = s.str.strip()
    return (stripped == "") | stripped.str.lower().isin(MISSING_TOKENS)


def placeholder_mask(s: pd.Series) -> pd.Series:
    stripped = s.str.strip()
    return (stripped != "") & stripped.str.lower().isin(MISSING_TOKENS)


def missing_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df.shape[1] == 0:
        return pd.DataFrame(index=df.index)
    return df.apply(missing_mask)


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------

_PLAIN = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_UNSIGNED_PLAIN = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_COMMA_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")  # 1,200.50
_SPACE_THOUSANDS = re.compile(r"\d{1,3}(?:[   ']\d{3})+(?:[.,]\d+)?")  # 1 200,50
_EURO = re.compile(r"\d{1,3}(?:\.\d{3})+,\d+")  # 1.200,50
_DECIMAL_COMMA = re.compile(r"\d+,\d+")  # 12,5
_CURRENCY = r"(?:[$€£¥₹₽₩]|USD|EUR|GBP|EGP|SAR|AED|JPY|INR|CAD|AUD)"
_CURRENCY_PREFIX = re.compile(rf"^{_CURRENCY}\s*", re.IGNORECASE)
_CURRENCY_SUFFIX = re.compile(rf"\s*{_CURRENCY}$", re.IGNORECASE)


def normalize_number(value: str) -> str | None:
    """Return the value as a plain number string, or None if it is not a number.

    '42' -> '42', '$1,200.50' -> '1200.50', '15%' -> '15', '(300)' -> '-300',
    '1.200,50' -> '1200.50', 'abc' -> None.
    """
    t = value.strip()
    if not t:
        return None
    if _PLAIN.fullmatch(t):
        return t
    negative = False
    if t.startswith("(") and t.endswith(")"):
        negative, t = True, t[1:-1].strip()
    sign = ""
    if t[:1] in "+-":
        sign, t = t[0], t[1:].strip()
    t = _CURRENCY_PREFIX.sub("", t)
    t = _CURRENCY_SUFFIX.sub("", t)
    if t.endswith("%"):
        t = t[:-1].strip()
    if t[:1] in "+-" and not sign:  # "$-5"
        sign, t = t[0], t[1:].strip()
    if not t:
        return None
    if _COMMA_THOUSANDS.fullmatch(t):
        t = t.replace(",", "")
    elif _SPACE_THOUSANDS.fullmatch(t):
        t = re.sub(r"[   ']", "", t).replace(",", ".")
    elif _EURO.fullmatch(t):
        t = t.replace(".", "").replace(",", ".")
    elif _DECIMAL_COMMA.fullmatch(t):
        t = t.replace(",", ".")
    if not _UNSIGNED_PLAIN.fullmatch(t):
        return None
    is_negative = (sign == "-") != negative
    return f"-{t}" if is_negative else t


def format_number(x: float, decimals: int = 2) -> str:
    """34.0 -> '34', 34.567 -> '34.57'."""
    x = float(x)
    if x.is_integer():
        return str(int(x))
    return f"{round(x, decimals):.{decimals}f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_ISO_DATETIME = re.compile(
    r"(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?"
)
_ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_YMD_OTHER = re.compile(r"(\d{4})([/.])(\d{1,2})\2(\d{1,2})")
_DAY_MONTH = re.compile(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})")
_TEXT_FORMATS = (
    "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
    "%d-%b-%Y", "%d-%b-%y", "%d %b, %Y", "%a, %d %b %Y",
)  # fmt: skip


@dataclass(frozen=True)
class DateShape:
    family: str  # human-readable format, e.g. "YYYY-MM-DD"
    order: str | None  # for DD/MM vs MM/DD formats: "dayfirst", "monthfirst" or None (can't tell)
    has_time: bool


def _valid(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> datetime | None:
    try:
        return datetime(y, m, d, hh, mm, ss)
    except ValueError:
        return None


def _full_year(y: str) -> int:
    n = int(y)
    if len(y) == 2:  # same pivot as Python's %y
        return 2000 + n if n < 69 else 1900 + n
    return n


def date_shape(value: str) -> DateShape | None:
    """Recognise a date and describe its format. None if it is not a date."""
    v = value.strip()
    if m := _ISO_DATETIME.fullmatch(v):
        y, mo, d, hh, mi, ss = (int(g or 0) for g in m.groups())
        return DateShape("YYYY-MM-DD hh:mm", None, True) if _valid(y, mo, d, hh, mi, ss) else None
    if m := _ISO_DATE.fullmatch(v):
        y, mo, d = (int(g) for g in m.groups())
        return DateShape("YYYY-MM-DD", None, False) if _valid(y, mo, d) else None
    if m := _YMD_OTHER.fullmatch(v):
        y, sep, mo, d = m.groups()
        ok = _valid(int(y), int(mo), int(d))
        return DateShape(f"YYYY{sep}MM{sep}DD", None, False) if ok else None
    if m := _DAY_MONTH.fullmatch(v):
        a, sep, b, y = m.groups()
        a, b, year = int(a), int(b), _full_year(y)
        dayfirst_ok = _valid(year, b, a) is not None
        monthfirst_ok = _valid(year, a, b) is not None
        if not (dayfirst_ok or monthfirst_ok):
            return None
        order = None
        if dayfirst_ok and not monthfirst_ok:
            order = "dayfirst"
        elif monthfirst_ok and not dayfirst_ok:
            order = "monthfirst"
        year_part = "YYYY" if len(y) == 4 else "YY"
        return DateShape(f"DD{sep}MM{sep}{year_part} or MM{sep}DD{sep}{year_part}", order, False)
    if any(c.isalpha() for c in v):
        for fmt in _TEXT_FORMATS:
            try:
                datetime.strptime(v, fmt)
                return DateShape("month written as text", None, False)
            except ValueError:
                continue
    return None


def parse_date(value: str, dayfirst: bool = True) -> datetime | None:
    """Parse any format `date_shape` recognises. For DD/MM vs MM/DD, `dayfirst`
    decides; a value that only makes sense the other way is read that way."""
    v = value.strip()
    if m := _ISO_DATETIME.fullmatch(v):
        return _valid(*(int(g or 0) for g in m.groups()))
    if m := _ISO_DATE.fullmatch(v):
        return _valid(*(int(g) for g in m.groups()))
    if m := _YMD_OTHER.fullmatch(v):
        y, _, mo, d = m.groups()
        return _valid(int(y), int(mo), int(d))
    if m := _DAY_MONTH.fullmatch(v):
        a, _, b, y = m.groups()
        a, b, year = int(a), int(b), _full_year(y)
        first, second = (_valid(year, b, a), _valid(year, a, b))
        if not dayfirst:
            first, second = second, first
        return first or second
    for fmt in _TEXT_FORMATS:
        try:
            return datetime.strptime(v, fmt)
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Column analysis
# ---------------------------------------------------------------------------

NUMERIC_KIND_RATIO = 0.6  # at least 60% numbers -> treated as a numeric column
DATE_KIND_RATIO = 0.8  # at least 80% dates -> treated as a date column


@dataclass
class ColumnInfo:
    name: str
    kind: str  # "empty", "numeric", "date" or "text"
    total: int
    missing_index: pd.Index
    placeholder_count: int
    placeholder_examples: list[str]
    non_missing: int
    unique_count: int
    numbers: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    non_numeric_index: pd.Index = field(default_factory=lambda: pd.Index([]))
    formatted_index: pd.Index = field(default_factory=lambda: pd.Index([]))
    date_shapes: dict[str, DateShape] = field(default_factory=dict)

    @property
    def missing_count(self) -> int:
        return len(self.missing_index)

    @property
    def numeric_ratio(self) -> float:
        return len(self.numbers) / self.non_missing if self.non_missing else 0.0

    @property
    def integer_like(self) -> bool:
        return bool(len(self.numbers)) and bool((self.numbers % 1 == 0).all())


def analyze_column(name: str, s: pd.Series) -> ColumnInfo:
    stripped = s.str.strip()
    blank = stripped == ""
    placeholder = ~blank & stripped.str.lower().isin(MISSING_TOKENS)
    missing = blank | placeholder
    present = s[~missing]
    placeholders = s[placeholder].str.strip().value_counts()

    info = ColumnInfo(
        name=name,
        kind="empty",
        total=len(s),
        missing_index=s.index[missing.to_numpy()],
        placeholder_count=int(placeholder.sum()),
        placeholder_examples=[str(v) for v in placeholders.index[:3]],
        non_missing=len(present),
        unique_count=int(present.str.strip().nunique()),
    )
    if info.non_missing == 0:
        return info

    # Work on unique values only: much faster on large files.
    normalized = {v: normalize_number(v) for v in pd.unique(present)}
    as_number = present.map(normalized)
    is_number = as_number.notna()
    info.numbers = pd.to_numeric(as_number[is_number], errors="coerce").astype(float)
    info.non_numeric_index = present.index[(~is_number).to_numpy()]
    info.formatted_index = present.index[
        (is_number & (as_number != present.str.strip())).to_numpy()
    ]

    if info.numeric_ratio >= NUMERIC_KIND_RATIO:
        info.kind = "numeric"
        return info

    shapes = {v: date_shape(v) for v in pd.unique(present)}
    date_count = int(present.map(lambda v: shapes[v] is not None).sum())
    if date_count / info.non_missing >= DATE_KIND_RATIO:
        info.kind = "date"
        info.date_shapes = {v: sh for v, sh in shapes.items() if sh is not None}
    else:
        info.kind = "text"
    return info


# ---------------------------------------------------------------------------
# Example tables for the report
# ---------------------------------------------------------------------------

EXAMPLE_LIMIT = 10


def row_number(label: int) -> int:
    """Row label -> row number as seen in Excel or a text editor (header is row 1)."""
    return int(label) + 2


def rows_table(df: pd.DataFrame, index, columns=None, limit: int = EXAMPLE_LIMIT) -> pd.DataFrame:
    labels = list(index)[:limit]
    cols = list(columns) if columns is not None else list(df.columns)
    part = df.loc[labels, cols].copy()
    part.insert(0, "Row #", [row_number(i) for i in labels], allow_duplicates=True)
    return part


def context_columns(df: pd.DataFrame, col: str, extra: int = 3) -> list[str]:
    """The column itself plus a few neighbours, so example rows are recognisable."""
    others = [c for c in df.columns if c != col][:extra]
    return [col, *others]


def show_spaces(value: str) -> str:
    """Make surrounding whitespace visible: ' USA ' -> '·USA·'."""
    lead = len(value) - len(value.lstrip())
    trail = len(value) - len(value.rstrip())
    core = value.strip()
    core = re.sub(r"\s{2,}", lambda m: "·" * len(m.group()), core)
    return "·" * lead + core + "·" * trail
