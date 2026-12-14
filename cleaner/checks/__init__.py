"""All checks. Each one takes a CheckContext and returns a list of Issues.

To add a check: write a function with that signature and add it to ALL_CHECKS.
"""

from .duplicates import check_duplicate_rows
from .missing import check_missing
from .outliers import check_outliers
from .structure import (
    check_column_names,
    check_constant_columns,
    check_duplicate_columns,
    check_empty_rows,
    check_identical_columns,
    check_ragged_rows,
)
from .text import check_inconsistent_categories, check_whitespace
from .types import check_formatted_numbers, check_mixed_dates, check_mixed_types

ALL_CHECKS = [
    check_ragged_rows,
    check_duplicate_columns,
    check_missing,
    check_mixed_types,
    check_empty_rows,
    check_duplicate_rows,
    check_identical_columns,
    check_formatted_numbers,
    check_outliers,
    check_inconsistent_categories,
    check_mixed_dates,
    check_whitespace,
    check_column_names,
    check_constant_columns,
]
