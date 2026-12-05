"""Kiểm tra src/risk_control.py: exposure nhắm vol (tính tay, không vượt max_exposure, tỷ trọng + tiền mặt = 1),
VaR / ES lịch sử và Gauss (tính tay), Kupiec và Christoffersen (tính tay), chống look-ahead."""

import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import chi2, norm

from src.data import returns
from src.risk_control import (
    check_cash_return,
    christoffersen_independence,
    daily_var_backtest,
    gaussian_var_es,
    historical_var_es,
    kupiec_pof,
    level_label,
    load_risk_control_config,
    monthly_gross_returns,
    monthly_risk_control,
    portfolio_var_es,
    var_backtest,
    vol_target_exposure,
)
from src.risk_model import ewma_cov, load_risk_config, monthly_cov
from src.signals import month_end_dates


def _cov(vols, corr) -> pd.DataFrame:
    vols = np.asarray(vols, dtype="float64")
    labels = [f"A{i}" for i in range(len(vols))]
    return pd.DataFrame(np.asarray(corr) * np.outer(vols, vols), index=labels, columns=labels)


def test_config_fixed_params():
    cfg = load_risk_control_config()
    assert cfg["target_vol"] == 0.15
    assert cfg["max_exposure"] == 1.0
    assert cfg["cash_return"] == 0.0
    assert cfg["var_levels"] == [0.95, 0.99]
    assert cfg["var_window"] == 252
    assert cfg["risk_method"] == "ewma"
    assert cfg["evaluation"]["portfolios"] == [["core", "equal_weight"], ["momentum", "erc"]]


def test_level_label_and_cash_return():
    assert level_label(0.95) == "95" and level_label(0.99) == "99" and level_label(0.975) == "97.5"
    assert check_cash_return(0.0) == 0.0
    with pytest.raises(NotImplementedError):
        check_cash_return(0.03)


# ---------------------------------------------------------------------------
# Nhắm mục tiêu biến động
# ---------------------------------------------------------------------------


def test_exposure_hand_computed_not_capped():
    # vol 20% và 30%, tương quan 0,5, chia đều: σ² = 0,25·0,04 + 0,25·0,09 + 2·0,25·0,5·0,2·0,3 = 0,0475
    sigma = _cov([0.2, 0.3], [[1, 0.5], [0.5, 1]])
    w = pd.Series([0.5, 0.5], index=sigma.index)
    res = vol_target_exposure(sigma, w, 0.15, 1.0)
    assert res["forecast_vol"] == pytest.approx(math.sqrt(0.0475), abs=1e-15)
    assert res["exposure"] == pytest.approx(0.15 / math.sqrt(0.0475), abs=1e-15)
    assert res["exposure"] == pytest.approx(0.688247, abs=1e-6)
    pd.testing.assert_series_equal(res["weights"], w * res["exposure"])
    assert res["weights"].sum() + res["cash"] == pytest.approx(1.0, abs=1e-15)


def test_exposure_hand_computed_capped():
    # vol 10%, 10%, tương quan 0: σ = √0,005 ≈ 7,07% → 0,15/σ ≈ 2,12 > 1 → exposure = 1, tiền mặt 0
    sigma = _cov([0.1, 0.1], np.eye(2))
    w = pd.Series([0.5, 0.5], index=sigma.index)
    res = vol_target_exposure(sigma, w, 0.15, 1.0)
    assert res["forecast_vol"] == pytest.approx(math.sqrt(0.005), abs=1e-15)
    assert res["exposure"] == 1.0 and res["cash"] == 0.0
    pd.testing.assert_series_equal(res["weights"], w)


@pytest.mark.parametrize("seed", range(20))
def test_exposure_never_exceeds_max_and_sums_to_one(seed):
    rng = np.random.default_rng(seed)
    n = 6
    a = rng.normal(size=(n, n))
    sigma = pd.DataFrame(a @ a.T * rng.uniform(0.001, 0.2) + np.eye(n) * 1e-3,
                         index=[f"A{i}" for i in range(n)], columns=[f"A{i}" for i in range(n)])
    w = pd.Series(rng.dirichlet(np.ones(n)), index=sigma.index)
    w.iloc[0] = 0.0
    w = w / w.sum()
    res = vol_target_exposure(sigma, w, 0.15, 1.0)
    assert 0 < res["exposure"] <= 1.0
    assert (res["weights"] >= 0).all()
    assert res["weights"].sum() + res["cash"] == pytest.approx(1.0, abs=1e-12)
    assert res["exposure"] * res["forecast_vol"] <= 0.15 + 1e-12


def test_exposure_rejects_bad_weights():
    sigma = _cov([0.2, 0.3], np.eye(2))
    with pytest.raises(ValueError):
        vol_target_exposure(sigma, pd.Series([0.6, 0.6], index=sigma.index), 0.15, 1.0)
    with pytest.raises(ValueError):
        vol_target_exposure(sigma, pd.Series([1.2, -0.2], index=sigma.index), 0.15, 1.0)
    with pytest.raises(ValueError):
        vol_target_exposure(sigma, pd.Series([0.5, 0.5], index=["A0", "ZZ"]), 0.15, 1.0)


# ---------------------------------------------------------------------------
# VaR / ES
# ---------------------------------------------------------------------------


def test_historical_var_es_hand_computed():
    # 20 lợi suất −10%, −9%, …, +9% (xáo trộn): lỗ lớn nhất 10%, 9%, 8%
    r = np.round(np.linspace(-0.10, 0.09, 20), 10)
    r = np.random.default_rng(0).permutation(r)
    # 95%: k = ⌈20·0,05⌉ = 1 → VaR = ES = 10%
    assert historical_var_es(r, 0.95) == pytest.approx((0.10, 0.10), abs=1e-12)
    # 90%: k = 2 → VaR = 9%, ES = (10% + 9%)/2
    assert historical_var_es(r, 0.90) == pytest.approx((0.09, 0.095), abs=1e-12)
    # 85%: k = 3 → VaR = 8%, ES = 9%
    assert historical_var_es(r, 0.85) == pytest.approx((0.08, 0.09), abs=1e-12)
    # 99%: k = ⌈0,2⌉ = 1
    assert historical_var_es(r, 0.99) == pytest.approx((0.10, 0.10), abs=1e-12)


def test_historical_var_252_order_statistic():
    # 252 lợi suất −1, −2, …, −252 (‰): 95% → k = 13 → VaR = 240‰; 99% → k = 3 → VaR = 250‰, ES = 251‰
    r = -np.arange(1, 253) / 1000.0
    var95, es95 = historical_var_es(r, 0.95)
    assert var95 == pytest.approx(0.240, abs=1e-12)
    assert es95 == pytest.approx(np.mean(np.arange(240, 253)) / 1000.0, abs=1e-12)
    assert historical_var_es(r, 0.99) == pytest.approx((0.250, 0.251), abs=1e-12)


def test_historical_var_rejects_nan():
    with pytest.raises(ValueError):
        historical_var_es([0.01, np.nan, -0.02], 0.95)


def test_gaussian_var_es_hand_computed():
    # σ = 1%: VaR95 = 1,644854·1%, ES95 = 1%·φ(1,644854)/0,05 = 1%·0,103136/0,05
    v, e = gaussian_var_es(0.01, 0.95)
    assert v == pytest.approx(0.01644854, abs=1e-8)
    assert e == pytest.approx(0.01 * 0.10313564 / 0.05, abs=1e-8)
    v, e = gaussian_var_es(0.01, 0.99)
    assert v == pytest.approx(0.02326348, abs=1e-8)
    assert e == pytest.approx(0.02665214, abs=1e-8)
    assert gaussian_var_es(0.0, 0.99) == (0.0, 0.0)


def _window_frame(T=260, seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=T, name="date")
    return pd.DataFrame(rng.normal(0, 0.015, (T, 3)), index=dates, columns=["A", "B", "C"])


def test_portfolio_var_es_matches_components():
    r = _window_frame()
    r.iloc[100:105, 1] = np.nan  # ô thiếu trong cửa sổ → 0 khi mô phỏng
    t = r.index[-1]
    w = pd.Series({"A": 0.3, "B": 0.4, "C": 0.0})  # C tỷ trọng 0 → không dùng
    out = portfolio_var_es(r, t, w, 252, 200, 0.94, [0.95, 0.99])
    X = r.loc[:t, ["A", "B"]].iloc[-252:]
    rp = X.fillna(0.0).to_numpy() @ np.array([0.3, 0.4])
    s = ewma_cov(X, 0.94).to_numpy()
    sd = math.sqrt(np.array([0.3, 0.4]) @ s @ np.array([0.3, 0.4]))
    assert out["n_obs"] == 252
    assert out["sigma_daily"] == pytest.approx(sd, abs=1e-15)
    for lvl in (0.95, 0.99):
        lab = level_label(lvl)
        assert (out[f"var_hist_{lab}"], out[f"es_hist_{lab}"]) == historical_var_es(rp, lvl)
        assert (out[f"var_gauss_{lab}"], out[f"es_gauss_{lab}"]) == pytest.approx(gaussian_var_es(sd, lvl))
        assert out[f"es_hist_{lab}"] >= out[f"var_hist_{lab}"]
        assert out[f"es_gauss_{lab}"] >= out[f"var_gauss_{lab}"]


def test_portfolio_var_es_linear_in_exposure():
    r = _window_frame()
    t = r.index[-1]
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    full = portfolio_var_es(r, t, w, 252, 200, 0.94, [0.95, 0.99])
    half = portfolio_var_es(r, t, 0.6 * w, 252, 200, 0.94, [0.95, 0.99])
    for k in full:
        if k.startswith(("var_", "es_")) or k == "sigma_daily":
            assert half[k] == pytest.approx(0.6 * full[k], rel=1e-12)


def test_portfolio_var_es_insufficient_history_raises():
    r = _window_frame()
    r.iloc[:120, 2] = np.nan  # C chỉ còn ~140 lợi suất trong cửa sổ < 200
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    with pytest.raises(ValueError, match="thiếu lợi suất"):
        portfolio_var_es(r, r.index[-1], w, 252, 200, 0.94, [0.95])


# ---------------------------------------------------------------------------
# Kiểm định backtest VaR
# ---------------------------------------------------------------------------


def test_kupiec_hand_computed():
    # n = 250, x = 5, p = 1%: LR = −2[245 ln 0,99 + 5 ln 0,01 − 245 ln 0,98 − 5 ln 0,02]
    lr = -2 * (245 * math.log(0.99) + 5 * math.log(0.01) - 245 * math.log(0.98) - 5 * math.log(0.02))
    res = kupiec_pof(5, 250, 0.01)
    assert res["lr"] == pytest.approx(lr, abs=1e-12)
    assert res["lr"] == pytest.approx(1.9568, abs=1e-4)
    assert res["p_value"] == pytest.approx(chi2.sf(lr, 1), abs=1e-12)
    assert res["rate"] == 0.02
    # x = 0: LR = −2 · 250 ln 0,99 (quy ước 0·ln 0 = 0)
    res0 = kupiec_pof(0, 250, 0.01)
    assert res0["lr"] == pytest.approx(-500 * math.log(0.99), abs=1e-12)
    # đúng tỷ lệ kỳ vọng → LR = 0, p = 1
    res_eq = kupiec_pof(5, 100, 0.05)
    assert res_eq["lr"] == pytest.approx(0.0, abs=1e-12) and res_eq["p_value"] == pytest.approx(1.0)


def test_christoffersen_hand_computed():
    seq = [0, 0, 0, 1, 1, 1, 0, 0, 0, 0]
    res = christoffersen_independence(seq)
    assert (res["n00"], res["n01"], res["n10"], res["n11"]) == (5, 1, 1, 2)
    pi01, pi11, pi = 1 / 6, 2 / 3, 3 / 9
    ll0 = 6 * math.log(1 - pi) + 3 * math.log(pi)
    ll1 = 5 * math.log(1 - pi01) + math.log(pi01) + math.log(1 - pi11) + 2 * math.log(pi11)
    assert res["lr"] == pytest.approx(-2 * (ll0 - ll1), abs=1e-12)
    assert res["p_value"] == pytest.approx(chi2.sf(-2 * (ll0 - ll1), 1), abs=1e-12)
    # π01 = π11 → không có phụ thuộc → LR = 0
    assert christoffersen_independence([0, 0, 1, 1, 0, 0, 0, 1, 0, 0])["lr"] == pytest.approx(0.0, abs=1e-12)
    # không có lần vượt nào → LR = 0
    assert christoffersen_independence([0] * 10)["lr"] == 0.0


def test_var_backtest_combines_tests():
    r = np.array([-0.03, 0.01, -0.025, -0.031, 0.0, 0.02, -0.01, 0.005, 0.01, -0.04])
    var = np.full(10, 0.024)
    res = var_backtest(r, var, 0.95)
    exceed = r < -var  # 0, 2, 3, 9
    assert res["n_exceed"] == 4 and res["n_obs"] == 10
    pof, ind = kupiec_pof(4, 10, 0.05), christoffersen_independence(exceed)
    assert res["lr_pof"] == pytest.approx(pof["lr"], abs=1e-12)  # 1 − 0,95 ≠ 0,05 đúng từng bit
    assert res["lr_ind"] == ind["lr"]
    assert res["lr_cc"] == pytest.approx(pof["lr"] + ind["lr"])
    assert res["p_cc"] == pytest.approx(chi2.sf(pof["lr"] + ind["lr"], 2))
    # bằng đúng −VaR không tính là vượt
    assert var_backtest(np.array([-0.024, 0.0]), np.array([0.024, 0.024]), 0.95)["n_exceed"] == 0


# ---------------------------------------------------------------------------
# Áp theo tháng trên dữ liệu tổng hợp
# ---------------------------------------------------------------------------

TICKERS = [f"T{i:02d}" for i in range(8)]


@pytest.fixture(scope="module")
def market():
    """420 phiên × 8 mã có nhân tố chung; T05 tạm ngừng 10 phiên. Tỷ trọng chia đều, nhưng T07 bằng 0."""
    rng = np.random.default_rng(21)
    n = 420
    dates = pd.bdate_range("2023-01-02", periods=n, name="date")
    k = len(TICKERS)
    r = (np.outer(rng.normal(0.0003, 0.012, n), rng.uniform(0.5, 1.5, k))
         + rng.normal(0, 1, (n, k)) * rng.uniform(0.008, 0.03, k))
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=TICKERS)
    px.iloc[330:340, 5] = np.nan
    ends = month_end_dates(dates)
    ends = ends[dates.get_indexer(ends) >= 260]
    univ = pd.DataFrame(True, index=ends, columns=TICKERS)
    w = pd.DataFrame(1.0 / 7, index=ends, columns=TICKERS)
    w["T07"] = 0.0
    return px, univ, w, load_risk_config(), load_risk_control_config()


def _run(px, univ, w, rcfg, ccfg, vol_target=True):
    sig = monthly_cov(px, univ, rcfg, methods=("ewma",))["ewma"]
    sigmas = {t: sig[t]["sigma"] for t in univ.index}
    return monthly_risk_control(returns(px), w, sigmas, rcfg, ccfg, vol_target=vol_target)


@pytest.fixture(scope="module")
def result(market):
    px, univ, w, rcfg, ccfg = market
    return _run(px, univ, w, rcfg, ccfg), _run(px, univ, w, rcfg, ccfg, vol_target=False)


def test_monthly_risk_control_valid(market, result):
    px, univ, w, rcfg, ccfg = market
    tgt, base = result
    tab, fw = tgt["table"], tgt["weights"]
    assert tab.index.equals(univ.index) and fw.index.equals(univ.index)
    assert (tab["exposure"] <= ccfg["max_exposure"]).all() and (tab["exposure"] > 0).all()
    np.testing.assert_allclose(fw.sum(axis=1) + tab["cash"], 1.0, atol=1e-12)
    np.testing.assert_allclose(fw.to_numpy(), w.mul(tab["exposure"], axis=0).to_numpy(), atol=1e-15)
    assert (fw["T07"] == 0).all()
    np.testing.assert_allclose(tab["exposure"],
                               np.minimum(1.0, ccfg["target_vol"] / tab["forecast_vol"]), atol=1e-15)
    # dữ liệu tổng hợp đủ biến động để exposure < 1 ít nhất một tháng (phép thử có tác dụng)
    assert (tab["exposure"] < 1).any()
    # biến thể không vol targeting
    assert (base["table"]["exposure"] == 1.0).all() and (base["table"]["cash"] == 0.0).all()
    pd.testing.assert_frame_equal(base["weights"], w)
    # VaR / ES tỷ lệ với exposure (tiền mặt lợi suất 0)
    for c in [c for c in tab.columns if c.startswith(("var_", "es_"))]:
        np.testing.assert_allclose(tab[c], tab["exposure"] * base["table"][c], rtol=1e-12)


def test_monthly_sigma_matches_risk_model(market, result):
    """Gauss σ ngày tại t khớp vol dự báo EWMA năm hóa / √252 (cùng cửa sổ, cùng λ)."""
    _, _, _, rcfg, _ = market
    tab = result[1]["table"]
    np.testing.assert_allclose(tab["sigma_daily"] * math.sqrt(rcfg["annualization"]), tab["forecast_vol"],
                               rtol=1e-12)


def _corrupt_after(px: pd.DataFrame, d) -> pd.DataFrame:
    rng = np.random.default_rng(99)
    bad = px.copy()
    after = bad.index > d
    garbage = rng.uniform(1e-3, 1e6, (after.sum(), bad.shape[1]))
    garbage[rng.random(garbage.shape) < 0.2] = np.nan
    bad.loc[after] = garbage
    return bad


def test_future_corruption_does_not_change_exposure_or_var(market, result):
    px, univ, w, rcfg, ccfg = market
    d = univ.index[-3]
    broken = _run(_corrupt_after(px, d), univ, w, rcfg, ccfg)
    before = univ.index[univ.index <= d]
    assert len(before) >= 3
    pd.testing.assert_frame_equal(result[0]["table"].loc[before], broken["table"].loc[before])
    pd.testing.assert_frame_equal(result[0]["weights"].loc[before], broken["weights"].loc[before])
    last = univ.index[-1]
    assert not np.isclose(result[0]["table"].loc[last, "var_hist_95"], broken["table"].loc[last, "var_hist_95"])


# ---------------------------------------------------------------------------
# Backtest VaR hằng ngày
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def daily(market, result):
    px, _, _, rcfg, ccfg = market
    tgt, base = result
    r = returns(px)
    return (daily_var_backtest(r, tgt["weights"].iloc[:-1], rcfg, ccfg),
            daily_var_backtest(r, base["weights"].iloc[:-1], rcfg, ccfg))


def test_daily_backtest_structure(market, daily, result):
    px, univ, w, rcfg, ccfg = market
    tgt_bt, base_bt = daily
    cal = px.index
    r = returns(px)
    # các phiên = phiên thứ 2 … cuối của tháng sau mỗi ngày tỷ trọng
    for t in univ.index[:-1]:
        sessions = cal[cal.to_period("M") == pd.Period(t, freq="M") + 1][1:]
        got = tgt_bt.index[tgt_bt["signal_date"] == t]
        assert got.equals(pd.DatetimeIndex(sessions, name="date"))
    # một ngày cụ thể: VaR tính tại phiên liền trước, lợi suất = Σ w r (ô thiếu → 0)
    d = tgt_bt.index[5]
    t = tgt_bt.loc[d, "signal_date"]
    fw = result[0]["weights"].loc[t]
    prev = cal[cal.get_loc(d) - 1]
    exp = portfolio_var_es(r, prev, fw, ccfg["var_window"], rcfg["min_obs"], rcfg["ewma_lambda"],
                           ccfg["var_levels"])
    assert tgt_bt.loc[d, "var_hist_99"] == exp["var_hist_99"]
    assert tgt_bt.loc[d, "port_return"] == pytest.approx(float((r.loc[d].fillna(0.0) * fw).sum()), abs=1e-15)
    # vol targeting chỉ co giãn VaR và lợi suất → cờ vượt trùng hệt (giả định A5)
    flags = [c for c in tgt_bt.columns if c.startswith("exceed_")]
    assert len(flags) == 4
    pd.testing.assert_frame_equal(tgt_bt[flags], base_bt[flags])
    for c in flags:
        kind, lab = c.split("_")[1:]
        assert (tgt_bt[c] == (tgt_bt["port_return"] < -tgt_bt[f"var_{kind}_{lab}"])).all()


def test_daily_backtest_uses_only_past(market, result, daily):
    """Phá dữ liệu từ phiên d trở đi → VaR / ES dùng cho các phiên ≤ d không đổi."""
    px, _, _, rcfg, ccfg = market
    tgt_bt = daily[0]
    d = tgt_bt.index[len(tgt_bt) // 2]
    prev = px.index[px.index.get_loc(d) - 1]
    weights = result[0]["weights"].iloc[:-1]
    keep = weights.index[weights.index < prev]
    broken = daily_var_backtest(returns(_corrupt_after(px, prev)), weights.loc[keep], rcfg, ccfg)
    cols = [c for c in tgt_bt.columns if c.startswith(("var_", "es_")) or c == "sigma_daily"]
    rows = broken.index[broken.index <= d]
    assert d in rows
    pd.testing.assert_frame_equal(tgt_bt.loc[rows, cols], broken.loc[rows, cols])


def test_monthly_gross_returns_hand_computed():
    dates = pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02", "2024-02-05"])
    px = pd.DataFrame({"A": [10.0, 10.0, 10.0, 11.0, 12.0], "B": [20.0, 20.0, 20.0, 19.0, np.nan]},
                      index=pd.DatetimeIndex(dates, name="date"))
    w = pd.DataFrame({"A": [0.4], "B": [0.2]}, index=pd.DatetimeIndex(["2024-01-31"]))
    g = monthly_gross_returns(px, w, 0.0)
    # tháng 2: A 10 → 12 (+20%), B 20 → 19 (−5%); tiền mặt 40% lợi suất 0
    assert g.iloc[0] == pytest.approx(0.4 * 0.20 + 0.2 * (-0.05), abs=1e-15)
    with pytest.raises(NotImplementedError):
        monthly_gross_returns(px, w, 0.01)


def test_norm_constants_used_in_hand_values():
    """Hằng số Gauss dùng ở test tính tay khớp scipy."""
    assert norm.ppf(0.95) == pytest.approx(1.644854, abs=1e-6)
    assert norm.pdf(norm.ppf(0.95)) == pytest.approx(0.10313564, abs=1e-8)
