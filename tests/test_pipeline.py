"""Test src/pipeline.py (phần không cần dữ liệu thật)."""

import pandas as pd

from src.pipeline import signal_dates


def test_signal_dates_month_ends_whose_next_month_is_in_period():
    cal = pd.bdate_range("2020-12-01", "2021-04-30")
    got = signal_dates(cal, "2021-02-01", "2021-03-31")
    assert [d.strftime("%Y-%m-%d") for d in got] == ["2021-01-29", "2021-02-26"]
    assert (got.to_period("M") + 1).min() == pd.Period("2021-02")
