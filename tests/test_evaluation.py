"""Kiểm tra src/evaluation.py: lợi suất tương lai / tháng vừa qua, IC, nhóm hạng, tương quan hạng."""

import numpy as np
import pandas as pd
import pytest
from scipy.stats import spearmanr

from src.evaluation import (
    cross_sectional_rank_corr,
    forward_month_returns,
    group_returns,
    group_summary,
    ic_summary,
    information_coefficient,
    rank_corr_summary,
    trailing_month_returns,
)

DATES = pd.DatetimeIndex(
    ["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02", "2024-02-05", "2024-03-01", "2024-03-04"],
    name="date",
)


@pytest.fixture
def px():
    return pd.DataFrame(
        {
            # nhảy 10% từ 31/01 sang phiên đầu tháng 2 → KHÔNG tính vào lợi suất tháng 2
            "A": [100, 100, 110, 121, 133.1, 140, 147],
            "B": [50, 55, np.nan, np.nan, np.nan, 60, 66],  # tạm ngừng cả tháng 2
            "C": [20, 20, 20, 22, 21, 21, 21],
        },
        index=DATES,
        dtype="float64",
    )


def _table(rows, columns, dates=None):
    dates = pd.date_range("2024-01-31", periods=len(rows), freq="ME") if dates is None else dates
    return pd.DataFrame(rows, index=pd.DatetimeIndex(dates, name="date"), columns=columns, dtype="float64")


# ---------------------------------------------------------------------------
# Lợi suất theo tháng
# ---------------------------------------------------------------------------


def test_forward_month_returns_hand_computed(px):
    ends = pd.DatetimeIndex(["2024-01-31", "2024-02-05", "2024-03-04"])
    fwd = forward_month_returns(px, ends)
    # tín hiệu 31/01: close 01/02 → close 05/02
    assert fwd.loc["2024-01-31", "A"] == pytest.approx(133.1 / 110 - 1)
    assert np.isnan(fwd.loc["2024-01-31", "B"])  # không có giá cả tháng 2
    assert fwd.loc["2024-01-31", "C"] == pytest.approx(21 / 20 - 1)
    # tín hiệu 05/02: close 01/03 → close 04/03
    assert fwd.loc["2024-02-05", "A"] == pytest.approx(147 / 140 - 1)
    assert fwd.loc["2024-02-05", "B"] == pytest.approx(66 / 60 - 1)
    assert fwd.loc["2024-03-04"].isna().all()  # không có tháng 4


def test_forward_ignores_data_after_next_month(px):
    ends = pd.DatetimeIndex(["2024-01-31"])
    bad = px.copy()
    bad.loc["2024-03-01":] = 1e9
    pd.testing.assert_frame_equal(forward_month_returns(px, ends), forward_month_returns(bad, ends))


def test_trailing_month_returns_hand_computed(px):
    ends = pd.DatetimeIndex(["2024-01-31", "2024-02-05", "2024-03-04"])
    tr = trailing_month_returns(px, ends)
    assert tr.loc["2024-01-31"].isna().all()  # không có tháng 12/2023
    # close 31/01 → close 05/02
    assert tr.loc["2024-02-05", "A"] == pytest.approx(133.1 / 100 - 1)
    assert np.isnan(tr.loc["2024-02-05", "B"])
    assert tr.loc["2024-02-05", "C"] == pytest.approx(21 / 20 - 1)
    # close 05/02 → close 04/03; B quay lại sau tạm ngừng: gộp từ close 31/01 (55) theo data.returns
    assert tr.loc["2024-03-04", "A"] == pytest.approx(147 / 133.1 - 1)
    assert tr.loc["2024-03-04", "B"] == pytest.approx(66 / 55 - 1)


def test_reversal_ic_on_trailing_vs_forward():
    # 4 mã; tháng 2: lợi suất A > B > C > D; tháng 3: ngược lại → IC đảo chiều = −1.
    dates = pd.DatetimeIndex(["2024-01-31", "2024-02-01", "2024-02-29", "2024-03-01", "2024-03-29"])
    px = pd.DataFrame(
        {"A": [100, 100, 140, 140, 101], "B": [100, 100, 130, 130, 102],
         "C": [100, 100, 120, 120, 103], "D": [100, 100, 110, 110, 104]},
        index=dates, dtype="float64",
    )
    ends = pd.DatetimeIndex(["2024-02-29"])
    ic = information_coefficient(trailing_month_returns(px, ends), forward_month_returns(px, ends), min_names=4)
    assert ic.iloc[0] == pytest.approx(-1.0)


# ---------------------------------------------------------------------------
# IC và tóm tắt
# ---------------------------------------------------------------------------


def test_ic_hand_computed():
    cols = list("ABCDE")
    sig = _table([[1, 2, 3, 4, 5], [1, 2, 3, 4, 5], [1, 2, 3, 4, np.nan]], cols)
    fwd = _table([[0.1, 0.3, 0.2, 0.5, 0.4], [0.5, 0.4, 0.3, 0.2, 0.1], [0.1, 0.2, 0.3, 0.4, 0.5]], cols)
    ic = information_coefficient(sig, fwd, min_names=5)
    # tháng 1: hạng lợi suất [1,3,2,5,4], Σd² = 4 → 1 − 6·4/(5·24) = 0.8
    assert ic.iloc[0] == pytest.approx(0.8)
    assert ic.iloc[1] == pytest.approx(-1.0)
    assert np.isnan(ic.iloc[2])  # chỉ 4 mã đủ dữ liệu < min_names
    assert information_coefficient(sig, fwd, min_names=4).iloc[2] == pytest.approx(1.0)


def test_ic_matches_scipy_with_ties():
    rng = np.random.default_rng(3)
    a = np.round(rng.normal(size=30), 1)
    b = rng.normal(size=30)
    sig, fwd = _table([a], range(30)), _table([b], range(30))
    expected = spearmanr(a, b).statistic
    assert information_coefficient(sig, fwd, min_names=10).iloc[0] == pytest.approx(expected)


def test_ic_constant_input_is_nan():
    sig = _table([[1, 1, 1, 1]], list("ABCD"))
    fwd = _table([[0.1, 0.2, 0.3, 0.4]], list("ABCD"))
    assert np.isnan(information_coefficient(sig, fwd, min_names=2).iloc[0])


def test_ic_summary_hand_computed():
    s = ic_summary(pd.Series([0.1, 0.3, -0.1, np.nan]))
    assert s["n"] == 3
    assert s["mean"] == pytest.approx(0.1)
    assert s["std"] == pytest.approx(0.2)  # sqrt((0 + 0.04 + 0.04) / 2)
    assert s["ic_ir"] == pytest.approx(0.5)
    assert s["t_stat"] == pytest.approx(0.1 / (0.2 / np.sqrt(3)))
    assert s["pct_positive"] == pytest.approx(2 / 3)


# ---------------------------------------------------------------------------
# Nhóm hạng (tercile)
# ---------------------------------------------------------------------------


def test_group_returns_hand_computed():
    cols = list("ABCDEF")
    sig = _table([[6, 5, 4, 3, 2, 1], [6, 5, 4, 3, 2, 1], [6, 5, 4, np.nan, np.nan, np.nan]], cols)
    fwd = _table([[0.06, 0.05, 0.04, 0.03, 0.02, 0.01], [0.02, 0.02, 0, 0, 0.01, 0.01],
                  [0.1, 0.1, 0.1, 0.1, 0.1, 0.1]], cols)
    g = group_returns(sig, fwd, n_groups=3, min_names=6)
    # nhóm 1 = tín hiệu thấp (E, F), nhóm 3 = tín hiệu cao (A, B)
    np.testing.assert_allclose(g.iloc[0], [0.015, 0.035, 0.055])
    np.testing.assert_allclose(g.iloc[1], [0.01, 0.0, 0.02])
    assert g.iloc[2].isna().all()  # 3 mã < min_names

    s = group_summary(g)
    assert s["group_mean"] == pytest.approx({1: 0.0125, 2: 0.0175, 3: 0.0375})
    assert s["spread_mean"] == pytest.approx(0.025)  # chênh lệch [0.04, 0.01]
    assert s["spread_std"] == pytest.approx(np.sqrt(2 * 0.015**2))
    assert s["spread_t_stat"] == pytest.approx(0.025 / 0.015)
    assert s["n"] == 2


# ---------------------------------------------------------------------------
# Tương quan hạng giữa hai tín hiệu
# ---------------------------------------------------------------------------


def test_signal_rank_correlation_hand_computed():
    cols = list("ABCDE")
    mom = _table([[1, 2, 3, 4, 5], [1, 2, 3, 4, 5], [1, 2, np.nan, np.nan, np.nan]], cols)
    lv = _table([[0.1, 0.3, 0.2, 0.5, 0.4], [5, 4, 3, 2, 1], [2, 1, 3, 4, 5]], cols)
    corr = cross_sectional_rank_corr(mom, lv, min_names=3)
    np.testing.assert_allclose(corr.to_numpy(), [0.8, -1.0, np.nan])
    s = rank_corr_summary(corr)
    assert s["mean"] == pytest.approx(-0.1)
    assert s["min"] == pytest.approx(-1.0)
    assert s["max"] == pytest.approx(0.8)
    assert s["n"] == 2
