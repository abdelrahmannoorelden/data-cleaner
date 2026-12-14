"""Each check: small broken DataFrame in, expected issue out."""

from __future__ import annotations

from conftest import frame, issues_for

from cleaner.models import KEEP


def test_missing_values_severity_and_options():
    df = frame(
        {
            "mostly_empty": ["", "", "x", "", "", "", "", "", "", ""],  # 90%
            "some_empty": ["1", "2", "", "4", "5", "6", "7", "8", "9", "10"],  # 10%
        }
    )
    found = {i.column: i for i in issues_for(df, "missing_values")}
    assert found["mostly_empty"].severity == "critical"
    assert found["mostly_empty"].recommended_key == "drop_column"
    assert found["some_empty"].severity == "mid"
    assert found["some_empty"].recommended_key == "fill_median"
    assert "Fill with the median (6)" in [o.label for o in found["some_empty"].options]


def test_placeholders_count_as_missing():
    df = frame({"a": ["1", "N/A", "null", "4", "-"]})
    (issue,) = issues_for(df, "missing_values")
    assert issue.affected_rows == 3
    assert issue.option("clear_placeholders") is not None


def test_fully_empty_rows_are_not_also_reported_as_missing_values():
    df = frame({"a": ["1", "", "3"], "b": ["x", "", "z"]})
    assert issues_for(df, "missing_values") == []
    (issue,) = issues_for(df, "empty_rows")
    assert issue.affected_rows == 1


def test_duplicate_rows_exact_and_loose():
    df = frame({"a": ["x", "x", "X ", "y"], "b": ["1", "1", "1", "2"]})
    (issue,) = issues_for(df, "duplicate_rows")
    assert issue.affected_rows == 1
    assert {o.key for o in issue.options} == {"drop_exact", "drop_loose"}


def test_mixed_types(messy):
    issues = {i.column: i for i in issues_for(messy, "mixed_types")}
    assert "Age" in issues
    assert issues["Age"].severity == "critical"
    assert issues["Age"].affected_rows == 1  # 'unknown' ('N/A' is a missing-value placeholder)


def test_formatted_numbers(messy):
    (issue,) = issues_for(messy, "formatted_numbers")
    assert issue.column == "Income"
    assert issue.affected_rows == 2
    assert issue.examples["Becomes"].tolist() == ["1200"]


def test_outliers_found_but_never_recommended():
    values = [str(v) for v in [10, 11, 12, 13, 12, 11, 10, 14, 13, 12, 500]]
    (issue,) = issues_for(frame({"amount": values}), "outliers")
    assert issue.affected_rows == 1
    assert issue.recommended_key == KEEP


def test_outliers_skip_identifier_columns():
    values = [str(v) for v in [10, 11, 12, 13, 12, 11, 10, 14, 13, 12, 500]]
    assert issues_for(frame({"customer_id": values}), "outliers") == []
    assert issues_for(frame({"Year": values}), "outliers") == []


def test_inconsistent_categories(messy):
    issues = {i.column: i for i in issues_for(messy, "inconsistent_categories")}
    country = issues["Country"]
    becomes = dict(zip(country.examples["Written as"], country.examples["Becomes"], strict=True))
    assert becomes == {"usa": "USA", "U.S.A.": "USA", "egypt": "Egypt"}


def test_emails_are_not_merged():
    df = frame({"email": ["john.smith@x.com", "johnsmith@x.com", "a@b.com", "c@d.com"]})
    assert issues_for(df, "inconsistent_categories") == []


def test_whitespace(messy):
    issues = {i.column: i for i in issues_for(messy, "whitespace")}
    assert issues["Customer Name"].affected_rows == 2


def test_mixed_dates_with_clear_order():
    df = frame({"d": ["2024-01-05", "25/03/2024", "Jan 7, 2024", "2024-02-01", "01/04/2024"]})
    (issue,) = issues_for(df, "mixed_dates")
    assert issue.recommended_key == "iso_dayfirst"


def test_mixed_dates_with_unknown_order_has_no_recommendation():
    df = frame({"d": ["2024-01-05", "03/04/2024", "2024-02-01", "05/06/2024"]})
    (issue,) = issues_for(df, "mixed_dates")
    assert issue.recommended_key == KEEP
    assert {o.key for o in issue.options} == {"iso_dayfirst", "iso_monthfirst"}


def test_conflicting_day_month_order_is_mid():
    df = frame({"d": ["25/03/2024", "03/25/2024", "01/02/2024"]})
    (issue,) = issues_for(df, "mixed_dates")
    assert issue.severity == "mid"


def test_column_names():
    df = frame({"Customer Name ": ["a"], "ok_name": ["b"], "Price ($)": ["1"]})
    (issue,) = issues_for(df, "column_names")
    assert issue.examples["As snake_case"].tolist() == ["customer_name", "price"]


def test_constant_column():
    df = frame({"source": ["web", "web", "web"], "x": ["1", "2", "3"]})
    (issue,) = issues_for(df, "constant_column")
    assert issue.column == "source"


def test_identical_and_duplicate_columns():
    from cleaner.loader import load_file

    df, meta = load_file(b"a,b,a\n1,2,1\n3,4,3\n", "x.csv")
    from cleaner.profiler import profile

    checks = {i.check for i in profile(df, meta).issues}
    assert {"duplicate_columns", "identical_columns"} <= checks


def test_clean_data_has_no_issues():
    df = frame(
        {
            "id": ["1", "2", "3", "4"],
            "city": ["Cairo", "Giza", "Alexandria", "Luxor"],
            "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"],
        }
    )
    assert issues_for(df) == []
