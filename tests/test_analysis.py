from datetime import date
from pathlib import Path

import pytest

from veitur_api.analysis import daily_usage, monthly_usage, period_stats, readings_frame

HISTORY = {
    "permanentNumber": "1",
    "customerSSN": "0101012345",
    "meterReading": [
        # 31 days of January at 2/day = 62, read on Feb 1
        {"readingDate": "2026-02-01T00:00:00", "readingValue": 162, "readingDays": 31,
         "usage": 62, "readingType": "A", "meterNumber": "M1", "readingEntryNo": 1},
        # meter swap
        {"readingDate": "2026-02-01T00:00:00", "readingValue": 0, "readingDays": 0,
         "usage": 0, "readingType": "E", "meterNumber": "M2", "readingEntryNo": 2},
        # Feb 1 .. Mar 2 (29 days) at 1/day, read on Mar 3
        {"readingDate": "2026-03-03T00:00:00", "readingValue": 29, "readingDays": 30,
         "usage": 30, "readingType": "A", "meterNumber": "M2", "readingEntryNo": 3},
    ],
}


def test_readings_frame():
    df = readings_frame(HISTORY)
    assert "customerSSN" not in df.columns
    assert list(df["is_swap"]) == [False, True, False]
    assert df.loc[0, "daily_avg"] == 2
    assert str(df.loc[0, "period_start"].date()) == "2026-01-01"


def test_daily_spreads_usage_over_period():
    daily = daily_usage(readings_frame(HISTORY))
    assert daily.sum() == pytest.approx(92)
    assert daily[str(date(2026, 1, 1))] == 2
    assert daily[str(date(2026, 1, 31))] == 2
    assert daily[str(date(2026, 2, 1))] == 1
    assert str(daily.index.max().date()) == "2026-03-02"


def test_monthly_and_stats():
    daily = daily_usage(readings_frame(HISTORY))
    m = monthly_usage(daily, date(2026, 1, 1), date(2026, 12, 31))
    assert list(m["usage"].round(6)) == [62, 28, 2]
    s = period_stats(daily, date(2026, 1, 1), date(2026, 1, 31))
    assert s == {"total": 62, "per_day": 2, "days": 31}
    assert period_stats(daily, date(2020, 1, 1), date(2020, 2, 1))["total"] is None


def test_empty_history():
    df = readings_frame({"meterReading": []})
    assert daily_usage(df).empty


def test_dashboard_runs_in_demo_mode(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("VEITUR_KEY", "")
    app = Path(__file__).parents[1] / "src" / "veitur_api" / "dashboard.py"
    at = AppTest.from_file(str(app), default_timeout=60).run()
    assert not at.exception, at.exception
    assert len(at.metric) == 4
    assert "DEMO DATA" in at.caption[0].value

    # Switch to the second demo meter and a 3-year period.
    at.selectbox[0].select_index(1).run()
    at.segmented_control[0].set_value("3 years").run()
    assert not at.exception, at.exception
