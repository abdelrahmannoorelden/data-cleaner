"""Run the real Streamlit app headlessly and click through the whole flow."""

from __future__ import annotations

from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(Path(__file__).resolve().parent.parent / "app.py")


def button(at, starts_with: str):
    return next(b for b in at.button if b.label.startswith(starts_with))


def test_full_flow_with_sample_csv():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception

    button(at, "Try a sample CSV").click().run()
    assert not at.exception
    assert len(at.radio) > 5
    assert all(r.value == "keep" for r in at.radio)  # nothing selected by default

    button(at, "Select all recommended").click().run()
    assert any(r.value != "keep" for r in at.radio)

    button(at, "Apply").click().run()
    assert not at.exception
    assert "4. Results" in [s.value for s in at.subheader]

    button(at, "🔁 Analyze").click().run()
    assert not at.exception
    assert any("cleaning round 2" in s.value for s in at.subheader)


def test_excel_sample_and_sheet_switch():
    at = AppTest.from_file(APP, default_timeout=60).run()
    button(at, "Try a sample Excel").click().run()
    assert not at.exception
    assert at.selectbox[0].value == "Sales"
    at.selectbox[0].select("Info").run()
    assert not at.exception
