"""Test tầng 7 (src/metrics.py): chỉ số tính tay, Deflated Sharpe (ví dụ số của bài báo), đếm số lần thử."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.metrics import (
    block_bootstrap,
    cagr,
    circular_block_indices,
    calmar,
    count_trials,
    deflated_sharpe,
    downside_deviation,
    expected_max_sharpe,
    kurtosis,
    max_drawdown,
    monthly_returns,
    monthly_win_rate,
    nav_returns,
    probabilistic_sharpe,
    return_summary,
    sharpe,
    skewness,
    sortino,
)

ROOT = Path(__file__).resolve().parents[1]


def series(values, start="2023-01-02"):
    return pd.Series(np.asarray(values, dtype="float64"), index=pd.bdate_range(start, periods=len(values)))


# ---------------------------------------------------------------------------
# Chỉ số cơ bản
# ---------------------------------------------------------------------------


def test_cagr_by_hand():
    assert cagr(series([100, 121]), ann=2) == pytest.approx(1.21**2 - 1)        # 1 lợi suất, 2 phiên/năm
    assert cagr(series([100, 110, 121]), ann=2) == pytest.approx(0.21)
    assert cagr(series([100, np.nan, 110, 121]), ann=2) == pytest.approx(0.21)  # ngày trống bị bỏ


def test_nav_returns_skips_gaps():
    r = nav_returns(series([100, np.nan, 110, 99]))
    assert r.tolist() == pytest.approx([0.1, -0.1])


def test_sharpe_and_sortino_by_hand():
    r = pd.Series([0.01, 0.03])
    # TB 0,02 × 4 = 0,08; std = 0,0141421 × 2 = 0,0282843 → 2,828427
    assert sharpe(r, ann=4) == pytest.approx(0.08 / (np.sqrt(2) * 0.01 * 2))
    r2 = pd.Series([0.02, -0.01, 0.03, -0.02])
    # TB min(r,0)² = (0 + 1e-4 + 0 + 4e-4) / 4 = 1,25e-4 → √ × 2 = 0,0223607; TB r × 4 = 0,02
    assert downside_deviation(r2, ann=4) == pytest.approx(np.sqrt(1.25e-4) * 2)
    assert sortino(r2, ann=4) == pytest.approx(0.02 / (np.sqrt(1.25e-4) * 2))
    assert np.isnan(sortino(pd.Series([0.01, 0.02]), ann=4))


def test_max_drawdown_recovery_and_longest():
    nav = series([100, 120, 90, 100, 130, 110])
    d = max_drawdown(nav)
    assert d["depth"] == pytest.approx(-0.25)
    assert d["peak"] == nav.index[1] and d["trough"] == nav.index[2] and d["recovery"] == nav.index[4]
    assert d["recovery_sessions"] == 2
    assert d["longest_sessions"] == 3 and d["longest_start"] == nav.index[1] and d["longest_end"] == nav.index[4]
    assert d["longest_recovered"]
    assert calmar(nav, ann=252) == pytest.approx(cagr(nav, 252) / 0.25)


def test_max_drawdown_not_recovered():
    nav = series([100, 120, 90, 100])
    d = max_drawdown(nav)
    assert pd.isna(d["recovery"]) and np.isnan(d["recovery_sessions"])
    assert d["longest_sessions"] == 2 and not d["longest_recovered"] and d["longest_end"] == nav.index[3]


def test_monthly_returns_and_win_rate():
    idx = pd.DatetimeIndex(["2021-01-29", "2021-02-01", "2021-02-26", "2021-03-01", "2021-03-31"])
    nav = pd.Series([100.0, 101, 110, 105, 99], index=idx)
    m = monthly_returns(nav)                     # khởi đầu = phiên cuối tháng 1 → bắt đầu từ tháng 2
    assert list(m.index.astype(str)) == ["2021-02", "2021-03"]
    assert m.tolist() == pytest.approx([0.1, 99 / 110 - 1])
    assert monthly_win_rate(nav) == 0.5
    nav2 = pd.Series([100.0, 110, 99], index=pd.DatetimeIndex(["2021-02-01", "2021-02-26", "2021-03-31"]))
    assert monthly_returns(nav2).tolist() == pytest.approx([0.1, -0.1])   # khởi đầu giữa tháng: tháng lẻ được tính


def test_skew_kurtosis_unbiased_by_hand():
    x = pd.Series([0.01, -0.02, 0.03, 0.05, -0.04, 0.0, 0.02])
    n = len(x)
    d = x - x.mean()
    m2, m3, m4 = (d**2).mean(), (d**3).mean(), (d**4).mean()
    g1, g2 = m3 / m2**1.5, m4 / m2**2 - 3
    assert skewness(x) == pytest.approx(np.sqrt(n * (n - 1)) / (n - 2) * g1)
    assert kurtosis(x) == pytest.approx(((n + 1) * g2 + 6) * (n - 1) / ((n - 2) * (n - 3)) + 3)


def test_return_summary_consistent():
    rng = np.random.default_rng(0)
    nav = series(1e9 * np.cumprod(1 + rng.normal(0.0004, 0.01, 300)))
    s = return_summary(nav)
    r = nav_returns(nav)
    assert s["n_days"] == 299 and s["sharpe"] == pytest.approx(sharpe(r)) and s["cagr"] == pytest.approx(cagr(nav))
    assert s["max_drawdown"] == pytest.approx((nav / nav.cummax() - 1).min())


# ---------------------------------------------------------------------------
# Deflated Sharpe
# ---------------------------------------------------------------------------


def test_dsr_matches_paper_numerical_example():
    # Bailey & López de Prado (2014), ví dụ số: SR năm 2,5; 5 năm × 250 phiên; N = 100; V[SR] năm 0,5;
    # skew −3; kurtosis 10 → E[max SR] ≈ 0,1132 (theo phiên), DSR ≈ 0,9004.
    sr0 = expected_max_sharpe(100, 0.5 / 250)
    assert sr0 == pytest.approx(0.1132, abs=1e-4)
    dsr = probabilistic_sharpe(2.5 / np.sqrt(250), sr0, 1250, -3.0, 10.0)
    assert dsr == pytest.approx(0.9004, abs=5e-4)


def test_expected_max_sharpe_properties():
    assert expected_max_sharpe(1, 0.01) == 0.0
    v = [expected_max_sharpe(n, 0.001) for n in (2, 10, 20, 100)]
    assert all(a < b for a, b in zip(v, v[1:]))
    with pytest.raises(ValueError):
        expected_max_sharpe(0, 0.01)


def test_deflated_sharpe_series():
    rng = np.random.default_rng(1)
    r = pd.Series(rng.normal(0.0006, 0.012, 1000))
    one, twelve, twenty = (deflated_sharpe(r, n) for n in (1, 12, 20))
    assert one["dsr"] == pytest.approx(one["psr0"])           # N = 1 → SR₀ = 0 → DSR = PSR(0)
    assert one["dsr"] > twelve["dsr"] > twenty["dsr"]
    t = len(r)
    sr = r.mean() / r.std(ddof=1)
    assert twelve["sr_daily"] == pytest.approx(sr)
    assert twelve["sr0_daily"] == pytest.approx(expected_max_sharpe(12, 1 / (t - 1)))
    # PSR tính tay với skew/kurtosis của chuỗi
    sk, ku = skewness(r), kurtosis(r)
    from scipy.stats import norm
    z = (sr - twelve["sr0_daily"]) * np.sqrt(t - 1) / np.sqrt(1 - sk * sr + (ku - 1) / 4 * sr**2)
    assert twelve["dsr"] == pytest.approx(norm.cdf(z))


# ---------------------------------------------------------------------------
# Đếm số lần thử
# ---------------------------------------------------------------------------


def _row(exp, metrics, params=None, ts="2026-12-05T00:00:00"):
    return {"timestamp": ts, "experiment": exp, "metrics": json.dumps(metrics), "params": json.dumps(params or {})}


def test_count_trials_rules():
    m4 = {f"{u}_{m}": {} for u in ("core", "momentum") for m in ("equal_weight", "inverse_vol", "erc", "hrp")}
    m4.update({"VN30INDEX": {}, "n_excluded_pairs": 0})
    strategies = {"core_ew": {"universe": "core", "method": "equal_weight", "vol_target": False},
                  "mom_erc_vt": {"universe": "momentum", "method": "erc", "vol_target": True},
                  "mom_erc": {"universe": "momentum", "method": "erc", "vol_target": False}}
    m6 = _row("m6_backtest", {k: {} for k in strategies} | {"benchmark": {}}, {"backtest": {"strategies": strategies}})
    log = pd.DataFrame([
        _row("m2_signal_ic", {"momentum": {}, "low_vol": {}, "reversal_ic": {}, "rank_corr_mom_lowvol": {}}),
        _row("m3_risk_model", {"sample": {}}),
        _row("m4_portfolio", m4),
        _row("m5_risk_control", {"core_equal_weight_base": {}, "core_equal_weight_vol_target": {},
                                 "momentum_erc_base": {}, "momentum_erc_vol_target": {}}),
        m6, m6,
        _row("m7a_cost_sensitivity", {"x": 1}),
    ])
    out = count_trials(log)
    assert out["n_trials"] == 12
    assert out["by_experiment"] == {"m2_signal_ic": 2, "m4_portfolio": 8, "m5_risk_control": 2, "m6_backtest": 0}
    with pytest.raises(ValueError, match="chưa có quy tắc"):
        count_trials(pd.concat([log, pd.DataFrame([_row("m9_new", {})])]))


def test_count_trials_on_project_log():
    log = pd.read_csv(ROOT / "logs" / "experiments.csv")
    assert count_trials(log)["n_trials"] == 12


# ---------------------------------------------------------------------------
# Bootstrap khối
# ---------------------------------------------------------------------------


def test_circular_block_indices_contiguous_and_wrap():
    idx = circular_block_indices(10, 4, 50, np.random.default_rng(1))
    assert idx.shape == (50, 10) and idx.min() >= 0 and idx.max() <= 9
    for row in idx:
        for k in range(0, 10, 4):                     # trong mỗi khối: liên tiếp, quay vòng mod n
            blk = row[k:k + 4]
            assert all((b - a) % 10 == 1 for a, b in zip(blk[:-1], blk[1:]))
    with pytest.raises(ValueError):
        circular_block_indices(10, 11, 5, np.random.default_rng(1))


def test_block_bootstrap_reproducible_with_seed():
    rng = np.random.default_rng(0)
    df = pd.DataFrame(rng.normal(0.0005, 0.01, (300, 3)), columns=["a", "b", "c"])
    t1 = block_bootstrap(df, 21, 500, seed=7, pairs=[("b", "a")])
    t2 = block_bootstrap(df, 21, 500, seed=7, pairs=[("b", "a")])
    pd.testing.assert_frame_equal(t1, t2)
    assert not t1.equals(block_bootstrap(df, 21, 500, seed=8, pairs=[("b", "a")]))
    assert set(t1["metric"]) == {"cagr", "sharpe", "sharpe_diff"}
    assert (t1["lo"] <= t1["hi"]).all()
    point = t1.set_index(["item", "metric"]).loc[("a", "sharpe"), "point"]
    assert point == pytest.approx(sharpe(df["a"]))


def test_block_bootstrap_constant_series_narrow():
    const = pd.DataFrame({"a": np.full(252, 0.001)})
    t = block_bootstrap(const, 21, 200, seed=1).set_index("metric")
    assert t.loc["cagr", "hi"] - t.loc["cagr", "lo"] == pytest.approx(0.0, abs=1e-12)
    assert t.loc["cagr", "point"] == pytest.approx(1.001 ** 252 - 1)
    rng = np.random.default_rng(3)
    tiny = pd.DataFrame({"a": 0.001 + rng.normal(0, 1e-6, 252)})
    wide = pd.DataFrame({"a": 0.001 + rng.normal(0, 1e-2, 252)})
    w_tiny = block_bootstrap(tiny, 21, 200, seed=1).set_index("metric").loc["cagr"]
    w_wide = block_bootstrap(wide, 21, 200, seed=1).set_index("metric").loc["cagr"]
    assert (w_tiny["hi"] - w_tiny["lo"]) < 1e-3 < (w_wide["hi"] - w_wide["lo"])


def test_block_bootstrap_rejects_nan():
    with pytest.raises(ValueError, match="NaN"):
        block_bootstrap(pd.DataFrame({"a": [0.01, np.nan, 0.0]}), 1, 10, seed=1)
