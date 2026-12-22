"""Smoke test for the web demo, skipped when Streamlit is not installed."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def test_app_links_sample_data():
    at = AppTest.from_file(APP, default_timeout=300).run()
    assert not at.exception
    at.sidebar.radio[1].set_value("deterministic").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("precision 1.000" in s.value for s in at.success)
    labels = {m.label: m.value for m in at.metric}
    assert labels["Records"] == "1,200"
