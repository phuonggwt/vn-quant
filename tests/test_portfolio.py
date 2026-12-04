"""Kiểm tra src/portfolio.py: 4 cách chia (tính tay), trần tỷ trọng, chọn mã momentum, mã ngoài rổ = 0,
chống look-ahead, trôi tỷ trọng / vòng quay, chẩn đoán rủi ro."""

import numpy as np
import pandas as pd
import pytest

from src.portfolio import (
    METHODS,
    UNIVERSES,
    allocate,
    apply_max_weight,
    drift_weights,
    equal_weight,
    erc,
    hrp,
    inverse_vol,
    load_portfolio_config,
    monthly_portfolios,
    portfolio_diagnostics,
    risk_contributions,
    risk_diagnostics,
    select_momentum,
    turnover,
)
from src.risk_model import load_risk_config
from src.signals import load_signal_config, month_end_dates


def _cov(vols, corr, labels=None) -> pd.DataFrame:
    vols = np.asarray(vols, dtype="float64")
    labels = labels or [chr(ord("A") + i) for i in range(len(vols))]
    return pd.DataFrame(np.asarray(corr) * np.outer(vols, vols), index=labels, columns=labels)


def _random_pd_cov(n, seed) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    a = rng.normal(0, 0.1, (n, n))
    s = a @ a.T + np.diag(rng.uniform(0.005, 0.05, n))
    labels = [f"S{i}" for i in range(n)]
    return pd.DataFrame(s, index=labels, columns=labels)


# ---------------------------------------------------------------------------
# Cấu hình
# ---------------------------------------------------------------------------


def test_config_fixed_params():
    cfg = load_portfolio_config()
    assert cfg["max_weight"] == 0.10
    assert cfg["momentum_top_n"] == 15
    assert cfg["long_only"] is True
    assert cfg["risk_method"] == "ledoit_wolf"
    assert tuple(cfg["methods"]) == METHODS
    assert tuple(cfg["universes"]) == UNIVERSES


# ---------------------------------------------------------------------------
# Bốn cách chia
# ---------------------------------------------------------------------------


def test_equal_weight_sums_to_one():
    w = equal_weight(list("ABCDEFG"))
    assert w.sum() == pytest.approx(1.0, abs=1e-15)
    np.testing.assert_allclose(w.to_numpy(), 1 / 7)
    assert list(w.index) == list("ABCDEFG")
    with pytest.raises(ValueError):
        equal_weight(["A", "A"])


def test_inverse_vol_hand_computed():
    sigma = _cov([0.1, 0.2, 0.4], np.eye(3) * 0.5 + 0.5)  # tương quan không ảnh hưởng
    w = inverse_vol(sigma)
    np.testing.assert_allclose(w.to_numpy(), np.array([10, 5, 2.5]) / 17.5, rtol=1e-14)


def test_erc_equal_risk_contributions():
    sigma = _random_pd_cov(8, seed=5)
    w = erc(sigma, tol=1e-10, max_iter=10000)
    rc = risk_contributions(w.to_numpy(), sigma.to_numpy())
    np.testing.assert_allclose(rc, 1 / 8, atol=1e-8)
    assert (w > 0).all() and w.sum() == pytest.approx(1.0)
    # tỷ trọng ERC không phải chia đều hay nghịch đảo vol (bảo đảm phép thử có tác dụng)
    assert not np.allclose(w.to_numpy(), inverse_vol(sigma).to_numpy(), atol=1e-3)


def test_erc_diagonal_equals_inverse_vol():
    sigma = _cov([0.1, 0.2, 0.4, 0.25], np.eye(4))
    np.testing.assert_allclose(erc(sigma, 1e-12, 100).to_numpy(), inverse_vol(sigma).to_numpy(), rtol=1e-10)


def test_erc_not_converged_raises():
    with pytest.raises(ValueError, match="không hội tụ"):
        erc(_random_pd_cov(8, seed=5), tol=1e-10, max_iter=1)


def test_hrp_hand_computed_two_blocks():
    # Khối 1: A (σ 0.10), B (σ 0.20), ρ = 0.8. Khối 2: C (σ 0.15), D (σ 0.30), ρ = 0.5. Hai khối không tương quan.
    corr = np.array([[1, 0.8, 0, 0], [0.8, 1, 0, 0], [0, 0, 1, 0.5], [0, 0, 0.5, 1]], dtype="float64")
    sigma = _cov([0.10, 0.20, 0.15, 0.30], corr)
    w = hrp(sigma)
    # Trong mỗi khối, IVP: A:B = 1/0.01 : 1/0.04 = 0.8 : 0.2; C:D = 1/0.0225 : 1/0.09 = 0.8 : 0.2.
    # V_AB = .64·.01 + .04·.04 + 2·.8·.2·(.8·.1·.2) = 0.01312;  V_CD = .64·.0225 + .04·.09 + 2·.8·.2·(.5·.15·.3) = 0.0252
    v_ab, v_cd = 0.01312, 0.0252
    a_ab = 1 - v_ab / (v_ab + v_cd)
    # Chia đôi trong khối (mỗi nửa 1 mã): α_A = 1 − .01/(.01 + .04) = 0.8; α_C = 1 − .0225/(.0225 + .09) = 0.8
    expected = [a_ab * 0.8, a_ab * 0.2, (1 - a_ab) * 0.8, (1 - a_ab) * 0.2]
    np.testing.assert_allclose(w.to_numpy(), expected, rtol=1e-12)
    assert list(w.index) == list("ABCD")


def test_hrp_two_assets_is_inverse_variance():
    sigma = _cov([0.1, 0.3], [[1, 0.4], [0.4, 1]])
    np.testing.assert_allclose(hrp(sigma).to_numpy(), np.array([100, 100 / 9]) / (100 + 100 / 9), rtol=1e-12)


# ---------------------------------------------------------------------------
# Trần tỷ trọng
# ---------------------------------------------------------------------------


def test_apply_max_weight_hand_computed_two_rounds():
    w = pd.Series([0.6, 0.3, 0.1], index=list("ABC"))
    # Vòng 1: A = 0.4, phần còn 0.6 chia 3:1 → B = 0.45 > 0.4. Vòng 2: B = 0.4, C = 0.2.
    out = apply_max_weight(w, 0.4, 1e-12)
    np.testing.assert_allclose(out.to_numpy(), [0.4, 0.4, 0.2], rtol=1e-12)


@pytest.mark.parametrize("seed", range(5))
def test_apply_max_weight_always_satisfied(seed):
    rng = np.random.default_rng(seed)
    raw = rng.pareto(1.0, 25) + 1e-3  # lệch mạnh → nhiều vòng chia lại
    w = pd.Series(raw / raw.sum(), index=[f"S{i}" for i in range(25)])
    out = apply_max_weight(w, 0.10, 1e-12)
    assert (out <= 0.10 + 1e-12).all()
    assert out.sum() == pytest.approx(1.0, abs=1e-12)
    assert (out >= 0).all()
    free = out < 0.10 - 1e-12
    assert free.sum() >= 2
    # các mã chưa chạm trần giữ nguyên tỷ lệ so với tỷ trọng gốc
    ratio = out[free] / w[free]
    np.testing.assert_allclose(ratio.to_numpy(), ratio.iloc[0], rtol=1e-10)
    # mã chạm trần là các mã có tỷ trọng gốc lớn nhất
    assert w[~free].min() >= w[free].max()


def test_apply_max_weight_infeasible_raises():
    with pytest.raises(ValueError, match="không khả thi"):
        apply_max_weight(equal_weight(list("ABCDEFGHI")), 0.10, 1e-12)  # 9 mã × 10% < 1


def test_allocate_unknown_method_raises():
    with pytest.raises(ValueError, match="không hỗ trợ"):
        allocate(_random_pd_cov(12, 1), "magic", load_portfolio_config())


# ---------------------------------------------------------------------------
# Chọn mã momentum
# ---------------------------------------------------------------------------


def test_select_momentum_top_n_ties_and_nan():
    z = pd.Series({"A": 1.0, "B": 2.0, "C": np.nan, "D": 1.0, "E": -1.0, "Z": 9.0})
    # Z không thuộc eligible; C không có z; A và D hòa → chọn A (tên nhỏ hơn)
    assert select_momentum(z, ["E", "D", "C", "B", "A"], 2) == ["B", "A"]
    assert select_momentum(z, ["E", "D", "C", "B", "A"], 3) == ["D", "B", "A"]
    assert select_momentum(z, ["E", "D", "C", "B", "A"], 10) == ["E", "D", "B", "A"]


# ---------------------------------------------------------------------------
# Trôi tỷ trọng, vòng quay, chẩn đoán
# ---------------------------------------------------------------------------


def test_drift_and_turnover_hand_computed():
    w = pd.Series([0.5, 0.5], index=["A", "B"])
    d = drift_weights(w, pd.Series({"A": 0.10, "B": -0.10}))
    np.testing.assert_allclose(d.to_numpy(), [0.55, 0.45])
    assert turnover(w, d) == pytest.approx(0.05)
    assert turnover(w, w) == 0.0
    # R NaN → 0; mã mới / mã bị bỏ tính trên hợp các mã
    d2 = drift_weights(w, pd.Series({"A": np.nan, "B": 1.0}))
    np.testing.assert_allclose(d2.to_numpy(), [0.5 / 1.5, 1.0 / 1.5])
    assert turnover(pd.Series({"C": 1.0}), w) == pytest.approx(1.0)


def test_risk_diagnostics_hand_computed():
    sigma = _cov([0.2, 0.2], np.eye(2))
    d = risk_diagnostics(pd.Series([0.5, 0.5], index=["A", "B"]), sigma, max_weight=0.5, tol=1e-12)
    assert d["forecast_vol"] == pytest.approx(np.sqrt(0.02))
    assert d["rc_max"] == pytest.approx(0.5) and d["rc_min"] == pytest.approx(0.5)
    assert d["n_eff"] == pytest.approx(2.0)
    assert d["div_ratio"] == pytest.approx(np.sqrt(2))
    assert d["n_at_cap"] == 2 and d["n_names"] == 2


# ---------------------------------------------------------------------------
# Tỷ trọng hằng tháng trên dữ liệu tổng hợp
# ---------------------------------------------------------------------------

TICKERS = [f"T{i:02d}" for i in range(16)] + ["Q"]


@pytest.fixture(scope="module")
def market():
    """420 phiên × 17 mã có nhân tố chung; Q không bao giờ trong rổ; T03 bị loại khỏi rổ 3 tháng cuối;
    T05 tạm ngừng 10 phiên. Tham số tín hiệu / rủi ro thật; trần 10%, momentum top 12."""
    rng = np.random.default_rng(21)
    n = 420
    dates = pd.bdate_range("2023-01-02", periods=n, name="date")
    k = len(TICKERS)
    r = (np.outer(rng.normal(0.0003, 0.01, n), rng.uniform(0.5, 1.5, k))
         + rng.normal(0, 1, (n, k)) * rng.uniform(0.008, 0.03, k))
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=TICKERS)
    px.iloc[330:340, 5] = np.nan
    ends = month_end_dates(dates)
    ends = ends[dates.get_indexer(ends) >= 260]
    univ = pd.DataFrame(True, index=ends, columns=TICKERS)
    univ["Q"] = False
    univ.loc[ends[-3:], "T03"] = False
    pcfg = {**load_portfolio_config(), "momentum_top_n": 12}
    return px, univ, load_signal_config(), load_risk_config(), pcfg


@pytest.fixture(scope="module")
def result(market):
    px, univ, scfg, rcfg, pcfg = market
    return monthly_portfolios(px, univ, scfg, rcfg, pcfg)


def test_all_portfolios_valid(market, result):
    _, univ, _, _, pcfg = market
    assert set(result["weights"]) == {(u, m) for u in UNIVERSES for m in METHODS}
    for (u, m), w in result["weights"].items():
        assert w.index.equals(univ.index) and list(w.columns) == TICKERS
        np.testing.assert_allclose(w.sum(axis=1).to_numpy(), 1.0, atol=1e-9)
        assert (w >= 0).all().all()
        assert (w <= pcfg["max_weight"] + 1e-12).all().all(), (u, m)
        n_held = (w > 0).sum(axis=1)
        if u == "momentum":
            assert (n_held == pcfg["momentum_top_n"]).all()
        else:
            assert (n_held == univ.sum(axis=1)).all()


def test_out_of_basket_zero_weight(market, result):
    px, univ, scfg, rcfg, pcfg = market
    last = univ.index[-1]
    for w in result["weights"].values():
        assert (w["Q"] == 0).all()
        assert (w.loc[univ.index[-3:], "T03"] == 0).all()
    assert (result["weights"][("core", "equal_weight")].loc[univ.index[0], "T03"] > 0)
    # giá của mã ngoài rổ thay đổi mạnh → tỷ trọng mọi danh mục không đổi
    px2 = px.copy()
    px2["Q"] = px2["Q"] * np.linspace(1, 5, len(px2)) ** 2
    px2.loc[px2.index[-60:], "T03"] *= 3.0  # T03 ngoài rổ ở các tháng cuối (giá sau khi rời rổ)
    out2 = monthly_portfolios(px2, univ, scfg, rcfg, pcfg)
    for key, w in result["weights"].items():
        pd.testing.assert_series_equal(w.loc[last], out2["weights"][key].loc[last])


def test_momentum_members_are_top_z(market, result):
    from src.signals import monthly_signals

    px, univ, scfg, _, pcfg = market
    z = monthly_signals(px, univ, scfg)["momentum"]
    for t in univ.index:
        held = list(result["members"]["momentum"][t])
        others = [c for c in result["members"]["core"][t] if c not in held]
        assert z.loc[t, held].min() >= z.loc[t, others].max()


def _corrupt_after(px: pd.DataFrame, d) -> pd.DataFrame:
    rng = np.random.default_rng(99)
    bad = px.copy()
    after = bad.index > d
    garbage = rng.uniform(1e-3, 1e6, (after.sum(), bad.shape[1]))
    garbage[rng.random(garbage.shape) < 0.2] = np.nan
    bad.loc[after] = garbage
    return bad


def test_future_corruption_does_not_change_weights(market, result):
    px, univ, scfg, rcfg, pcfg = market
    d = univ.index[-3]
    broken = monthly_portfolios(_corrupt_after(px, d), univ, scfg, rcfg, pcfg)
    before = univ.index[univ.index <= d]
    assert len(before) >= 4
    for key, w in result["weights"].items():
        pd.testing.assert_frame_equal(w.loc[before], broken["weights"][key].loc[before])
    # sau D tỷ trọng phải khác (bảo đảm phép thử có tác dụng)
    last = univ.index[-1]
    assert not np.allclose(result["weights"][("core", "inverse_vol")].loc[last],
                           broken["weights"][("core", "inverse_vol")].loc[last])


def test_portfolio_diagnostics(market, result):
    px, univ, _, _, pcfg = market
    tol = pcfg["solver"]["cap_tol"]
    diag = portfolio_diagnostics(result["weights"], result["sigma"], px, pcfg["max_weight"], tol)
    assert len(diag) == 8 * len(univ)
    for (u, m), g in diag.groupby(["universe", "method"]):
        g = g.sort_values("date")
        assert np.isnan(g["turnover"].iloc[0])
        assert g["turnover"].iloc[1:].between(0, 1).all()
        assert (g["max_weight"] <= pcfg["max_weight"] + tol).all()
    erc_core = diag[(diag["universe"] == "core") & (diag["method"] == "erc") & (diag["n_at_cap"] == 0)]
    assert len(erc_core)
    np.testing.assert_allclose(erc_core["rc_max"], erc_core["rc_min"], atol=1e-8)
    ew = diag[(diag["universe"] == "core") & (diag["method"] == "equal_weight")]
    np.testing.assert_allclose(ew["n_eff"], ew["n_names"])

    # lợi suất gộp và vòng quay tháng thứ 2 tính tay cho core / equal_weight
    from src.evaluation import forward_month_returns

    w = result["weights"][("core", "equal_weight")]
    t0, t1 = univ.index[0], univ.index[1]
    fwd = forward_month_returns(px, univ.index)
    h0 = w.loc[t0][w.loc[t0] > 0]
    r0 = fwd.loc[t0, h0.index].fillna(0.0)
    row0 = ew.set_index("date").loc[t0]
    assert row0["gross_return"] == pytest.approx(float((h0 * r0).sum()))
    drifted = h0 * (1 + r0) / (h0 * (1 + r0)).sum()
    h1 = w.loc[t1][w.loc[t1] > 0]
    assert ew.set_index("date").loc[t1, "turnover"] == pytest.approx(turnover(h1, drifted))


def test_diagnostics_requires_consecutive_months(market, result):
    px, univ, _, _, pcfg = market
    keep = univ.index[[0, 2]]
    weights = {("core", "equal_weight"): result["weights"][("core", "equal_weight")].loc[keep]}
    with pytest.raises(ValueError, match="liên tiếp"):
        portfolio_diagnostics(weights, result["sigma"], px, pcfg["max_weight"], 1e-12)
