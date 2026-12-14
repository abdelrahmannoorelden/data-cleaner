from __future__ import annotations

import pandas as pd
import pytest

from cleaner.loader import load_file
from cleaner.models import FileMeta
from cleaner.profiler import profile


def frame(data: dict[str, list[str]]) -> pd.DataFrame:
    """A DataFrame of strings, like the loader produces."""
    return pd.DataFrame(data, dtype=str)


def issues_for(df: pd.DataFrame, check: str | None = None):
    meta = FileMeta(filename="test.csv", file_type="csv")
    found = profile(df, meta).issues
    return [i for i in found if check is None or i.check == check]


def load_csv(text: str, name: str = "test.csv"):
    return load_file(text.encode("utf-8"), name)


@pytest.fixture
def messy() -> pd.DataFrame:
    return frame(
        {
            "Customer Name": ["Ana ", "Bob", "Cara", "Ana ", "Dan", "", "Eve", "Fay", "Gus", "Hal"],
            "Country": [
                "USA",
                "usa",
                "U.S.A.",
                "USA",
                "Egypt",
                "Egypt",
                "egypt",
                "USA",
                "UK",
                "UK",
            ],
            "Age": ["30", "41", "N/A", "30", "29", "35", "unknown", "38", "33", "300"],
            "Income": [
                "$1,200",
                "1500",
                "1300",
                "$1,200",
                "1400",
                "",
                "1250",
                "1350",
                "1450",
                "1100",
            ],
        }
    )
