"""Kiểm tra src/evaluation.py: lợi suất tương lai / tháng vừa qua, IC, nhóm hạng, tương quan hạng,
và phần đánh giá dự báo rủi ro (vol dự báo / thực hiện, QLIKE, MSE, phương sai tối thiểu)."""

import numpy as np
import pandas as pd
import pytest
from scipy.stats import spearmanr

from src.data import returns
from src.evaluation import (
    cross_sectional_rank_corr,
    forecast_vol,
    forward_month_daily_returns,
    forward_month_returns,
    group_returns,
    group_summary,
    ic_summary,
    information_coefficient,
    min_variance_long_only,
    random_long_only_weights,
    rank_corr_summary,
    realized_portfolio_vol,
    risk_forecast_losses,
    risk_forecast_table,
    risk_loss_summary,
    survivorship_biased_universe,
    trailing_month_returns,
)
from src.data import universe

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


# ---------------------------------------------------------------------------
# Đánh giá dự báo rủi ro
# ---------------------------------------------------------------------------

SIGMA_2 = pd.DataFrame([[0.04, 0.01], [0.01, 0.09]], index=["A", "B"], columns=["A", "B"])


def test_forward_month_daily_returns_window(px):
    r = returns(px)
    d = forward_month_daily_returns(r, pd.Timestamp("2024-01-31"))
    # tháng 2: phiên 01/02 bị bỏ (biến động 31/01 → 01/02), lấy 02/02 và 05/02
    assert list(d.index) == list(pd.DatetimeIndex(["2024-02-02", "2024-02-05"]))
    assert d.loc["2024-02-02", "A"] == pytest.approx(0.1)
    assert forward_month_daily_returns(r, pd.Timestamp("2024-03-04")).empty


def test_realized_portfolio_vol_hand_computed():
    daily = pd.DataFrame({"A": [0.01, -0.01, 0.02], "B": [np.nan, 0.02, 0.0]})
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})  # B ngừng phiên 1 → 0; C không có cột → 0
    rp = np.array([0.005, 0.001, 0.010])
    expected = np.sqrt(((rp - rp.mean()) ** 2).sum() / 2) * np.sqrt(252)
    assert realized_portfolio_vol(daily, w, 252) == pytest.approx(expected)
    assert np.isnan(realized_portfolio_vol(daily.iloc[:1], w, 252))


def test_forecast_vol_hand_computed():
    w = pd.Series({"B": 0.5, "A": 0.5})  # thứ tự khác Σ: căn theo nhãn
    assert forecast_vol(SIGMA_2, w) == pytest.approx(np.sqrt(0.25 * 0.04 + 0.25 * 0.09 + 2 * 0.25 * 0.01))
    with pytest.raises(ValueError, match="Thiếu tỷ trọng"):
        forecast_vol(SIGMA_2, pd.Series({"A": 1.0}))


def test_risk_forecast_losses_hand_computed():
    out = risk_forecast_losses([0.2, 0.3], [0.25, 0.3])
    assert out.loc[0, "bias_ratio"] == pytest.approx(0.8)
    assert out.loc[0, "qlike"] == pytest.approx(0.64 - np.log(0.64) - 1)
    assert out.loc[0, "mse"] == pytest.approx((0.04 - 0.0625) ** 2)
    # dự báo đúng → bias 1, QLIKE 0, MSE 0
    assert out.loc[1].tolist() == pytest.approx([1.0, 0.0, 0.0])


def test_risk_loss_summary_averages_by_date_first():
    d1, d2 = pd.Timestamp("2024-01-31"), pd.Timestamp("2024-02-29")
    table = pd.DataFrame({
        "date": [d1, d1, d2],
        "forecast_vol": [0.2, 0.2, 0.2],
        "realized_vol": [0.2, 0.4, 0.1],
    })
    s = risk_loss_summary(table)
    # bias theo ngày: d1 = TB(1, 2) = 1.5, d2 = 0.5
    assert s["bias_ratio_mean"] == pytest.approx(1.0)
    assert s["bias_ratio_median"] == pytest.approx(1.0)
    q = lambda x: x - np.log(x) - 1  # noqa: E731
    assert s["qlike_mean"] == pytest.approx(((q(1) + q(4)) / 2 + q(0.25)) / 2)
    assert s["mse_mean"] == pytest.approx(((0 + (0.16 - 0.04) ** 2) / 2 + (0.01 - 0.04) ** 2) / 2)
    assert s["realized_vol_mean"] == pytest.approx((0.3 + 0.1) / 2)
    assert s["n"] == 2


def test_min_variance_two_assets_closed_form():
    w = min_variance_long_only(SIGMA_2)
    w1 = (0.09 - 0.01) / (0.04 + 0.09 - 2 * 0.01)
    np.testing.assert_allclose(w.to_numpy(), [w1, 1 - w1], atol=1e-8)
    # nghiệm đóng w1 = (0.09 − 0.05)/(0.13 − 0.10) > 1 → nghiệm góc long-only (1, 0)
    corner = pd.DataFrame([[0.04, 0.05], [0.05, 0.09]], index=["A", "B"], columns=["A", "B"])
    np.testing.assert_allclose(min_variance_long_only(corner).to_numpy(), [1.0, 0.0], atol=1e-8)


def test_min_variance_interior_matches_unconstrained():
    rng = np.random.default_rng(5)
    a = rng.normal(size=(200, 5)) @ np.diag([1.0, 1.1, 1.2, 1.3, 1.4])
    sigma = pd.DataFrame(np.cov(a, rowvar=False))
    inv1 = np.linalg.solve(sigma.to_numpy(), np.ones(5))
    exact = inv1 / inv1.sum()
    assert (exact > 0).all()  # bảo đảm nghiệm không ràng buộc là long-only
    np.testing.assert_allclose(min_variance_long_only(sigma).to_numpy(), exact, atol=1e-7)


def test_random_long_only_weights():
    w = random_long_only_weights(7, 100, np.random.default_rng(1))
    assert w.shape == (100, 7)
    assert (w >= 0).all()
    np.testing.assert_allclose(w.sum(axis=1), 1.0)
    np.testing.assert_array_equal(w, random_long_only_weights(7, 100, np.random.default_rng(1)))


@pytest.fixture
def risk_case():
    rng = np.random.default_rng(2)
    dates = pd.bdate_range("2024-01-01", "2024-04-30", name="date")
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.02, (len(dates), 3)), axis=0),
                      index=dates, columns=list("ABC"))
    ends = pd.DatetimeIndex(["2024-01-31", "2024-02-29"])
    sig = pd.DataFrame(np.diag([0.04, 0.09, 0.16]), index=list("ABC"), columns=list("ABC"))
    covs = {t: {"sigma": sig} for t in ends}
    return px, covs


def test_risk_forecast_table_structure_and_values(risk_case):
    px, covs = risk_case
    r = returns(px)
    tab = risk_forecast_table(r, covs, n_random=5, seed=3, annualization=252)
    assert len(tab) == 2 * (1 + 5 + 1)
    eq = tab[(tab["kind"] == "equal") & (tab["date"] == "2024-01-31")].iloc[0]
    w = pd.Series(1 / 3, index=list("ABC"))
    assert eq["forecast_vol"] == pytest.approx(np.sqrt((0.04 + 0.09 + 0.16) / 9))
    daily = r.loc[r.index.to_period("M") == pd.Period("2024-02")].iloc[1:]
    assert eq["realized_vol"] == pytest.approx(realized_portfolio_vol(daily, w, 252))
    mv = tab[tab["kind"] == "min_var"].iloc[0]
    inv = 1 / np.array([0.04, 0.09, 0.16])
    assert mv["forecast_vol"] == pytest.approx(np.sqrt(1 / inv.sum()), rel=1e-6)


def test_risk_forecast_table_random_weights_shared_across_methods(risk_case):
    # Cùng seed, cùng tập mã → cùng tỷ trọng ngẫu nhiên: vol thực hiện giống nhau dù Σ khác.
    px, covs = risk_case
    r = returns(px)
    other = {t: {"sigma": c["sigma"] * 2} for t, c in covs.items()}
    a = risk_forecast_table(r, covs, 5, 3, 252)
    b = risk_forecast_table(r, other, 5, 3, 252)
    ra, rb = a[a["kind"] == "random"], b[b["kind"] == "random"]
    np.testing.assert_allclose(ra["realized_vol"].to_numpy(), rb["realized_vol"].to_numpy())
    np.testing.assert_allclose(rb["forecast_vol"].to_numpy(), np.sqrt(2) * ra["forecast_vol"].to_numpy())


def test_risk_forecast_table_ignores_data_after_next_month(risk_case):
    px, covs = risk_case
    bad = px.copy()
    bad.loc["2024-04-01":] = 1e9  # sau tháng 3 = tháng dự báo của Σ cuối tháng 2
    a = risk_forecast_table(returns(px), covs, 5, 3, 252)
    b = risk_forecast_table(returns(bad), covs, 5, 3, 252)
    pd.testing.assert_frame_equal(a, b)


def test_survivorship_biased_universe_is_end_of_period_list():
    # Rổ đổi theo thời gian: OLD ra khỏi rổ 2022-06-30, NEW vào rổ 2022-07-01; AAA ở rổ suốt.
    nat = pd.NaT
    m = pd.DataFrame({
        "ticker": pd.Series(["AAA", "OLD", "NEW"], dtype="str"),
        "index": pd.Series(["VN30"] * 3, dtype="str"),
        "start_date": pd.to_datetime(["2020-01-01", "2020-01-01", "2022-07-01"]),
        "end_date": pd.to_datetime([nat, "2022-06-30", nat]),
    })
    dates = pd.to_datetime(["2021-01-29", "2022-06-30", "2022-07-29", "2024-12-31"])
    wrong = survivorship_biased_universe(m, dates, "VN30", "2024-12-31")
    assert list(wrong.columns) == ["AAA", "NEW"]                 # đúng danh sách cuối kỳ
    assert wrong.to_numpy().all() and list(wrong.index) == list(dates)   # áp ngược cho mọi ngày
    at_end = universe(m, [pd.Timestamp("2024-12-31")], "VN30").iloc[0]
    assert list(at_end[at_end].index) == list(wrong.columns)
    right = universe(m, dates, "VN30")
    assert right.loc["2021-01-29", "OLD"] and not right.loc["2021-01-29", "NEW"]   # vũ trụ đúng khác ở đầu kỳ
    with pytest.raises(ValueError):
        survivorship_biased_universe(m, dates, "VN30", "2019-01-01")
