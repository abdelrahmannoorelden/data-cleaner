from __future__ import annotations

import pytest

from cleaner.checks.text import category_key
from cleaner.utils import date_shape, format_number, normalize_number, parse_date, to_snake_case


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("42", "42"),
        ("-3.5", "-3.5"),
        ("007", "007"),
        ("$1,200", "1200"),
        ("$1,200.50", "1200.50"),
        ("1,200,000", "1200000"),
        ("15%", "15"),
        ("(300)", "-300"),
        ("-$5", "-5"),
        ("€ 99", "99"),
        ("1.200,50", "1200.50"),
        ("12,5", "12.5"),
        ("1 200", "1200"),
        ("EGP 250", "250"),
        ("abc", None),
        ("", None),
        ("12 kg", None),
        ("+20 100 123 4567", None),  # phone numbers are not numbers to clean
        ("2024-01-05", None),
    ],
)
def test_normalize_number(text, expected):
    assert normalize_number(text) == expected


def test_format_number():
    assert format_number(34.0) == "34"
    assert format_number(34.567) == "34.57"
    assert format_number(0.5) == "0.5"


@pytest.mark.parametrize(
    ("text", "family", "order"),
    [
        ("2024-01-05", "YYYY-MM-DD", None),
        ("2024-01-05 10:30:00", "YYYY-MM-DD hh:mm", None),
        ("2024/01/05", "YYYY/MM/DD", None),
        ("25/03/2024", "DD/MM/YYYY or MM/DD/YYYY", "dayfirst"),
        ("03/25/2024", "DD/MM/YYYY or MM/DD/YYYY", "monthfirst"),
        ("03/04/2024", "DD/MM/YYYY or MM/DD/YYYY", None),
        ("Jan 5, 2024", "month written as text", None),
        ("5 January 2024", "month written as text", None),
    ],
)
def test_date_shape(text, family, order):
    shape = date_shape(text)
    assert shape is not None
    assert shape.family == family
    assert shape.order == order


@pytest.mark.parametrize("text", ["hello", "2024-13-45", "31/31/2024", "12345", ""])
def test_not_dates(text):
    assert date_shape(text) is None


def test_parse_date_order():
    assert parse_date("03/04/2024", dayfirst=True).month == 4
    assert parse_date("03/04/2024", dayfirst=False).month == 3
    # A value that only makes sense one way is read that way, whatever the setting.
    assert parse_date("25/03/2024", dayfirst=False).day == 25


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Customer Name ", "customer_name"),
        ("customerName", "customer_name"),
        ("Price ($)", "price"),
        ("  ", ""),
        ("already_snake", "already_snake"),
    ],
)
def test_snake_case(name, expected):
    assert to_snake_case(name) == expected


def test_category_key():
    assert category_key("USA") == category_key(" usa ") == category_key("U.S.A.")
    assert category_key("New-York") == category_key("new york")
    # dots in emails matter
    assert category_key("john.smith@x.com") != category_key("johnsmith@x.com")
