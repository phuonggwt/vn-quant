"""Kiểm tra src/risk_model.py: tính tay 3 cách ước lượng, Ledoit–Wolf khớp công thức bài báo, loại mã thiếu
dữ liệu, Σ đối xứng / xác định dương, chống look-ahead, mã ngoài rổ không có trong Σ."""

import numpy as np
import pandas as pd
import pytest

from src.data import returns
from src.risk_model import (
    METHODS,
    cov_diagnostics,
    estimate_cov,
    ewma_cov,
    ewma_weights,
    ledoit_wolf_cov,
    load_risk_config,
    monthly_cov,
    sample_cov,
    window_returns,
)
from src.signals import month_end_dates


def _frame(data: dict, start="2024-01-01") -> pd.DataFrame:
    n = len(next(iter(data.values())))
    return pd.DataFrame(data, index=pd.bdate_range(start, periods=n, name="date"), dtype="float64")


# Lợi suất 2 mã × 3 phiên: độ lệch so với TB của A = [−1, 0, 1]%, của B = [1, −1, 0]%.
X_SMALL = _frame({"A": [0.01, 0.02, 0.03], "B": [0.03, 0.01, 0.02]})


# ---------------------------------------------------------------------------
# Cấu hình
# ---------------------------------------------------------------------------


def test_config_fixed_params():
    cfg = load_risk_config()
    assert cfg["window"] == 252
    assert cfg["min_obs"] == 200
    assert cfg["ewma_lambda"] == 0.94
    assert cfg["annualization"] == 252
    assert cfg["universe_index"] == "VN30"
    assert cfg["evaluation"] == {"n_random": 100, "seed": 20210201, "missing_report_days": 20}


# ---------------------------------------------------------------------------
# Tính tay
# ---------------------------------------------------------------------------


def test_sample_cov_hand_computed():
    s = sample_cov(X_SMALL)
    # AA = (1 + 0 + 1)e−4 / 2, BB = (1 + 1 + 0)e−4 / 2, AB = (−1 + 0 + 0)e−4 / 2
    np.testing.assert_allclose(s.to_numpy(), [[1e-4, -0.5e-4], [-0.5e-4, 1e-4]], rtol=1e-12)
    assert list(s.index) == ["A", "B"] and list(s.columns) == ["A", "B"]


def test_sample_cov_matches_numpy_without_missing():
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(0, 0.02, (40, 4)), columns=list("ABCD"))
    np.testing.assert_allclose(sample_cov(X).to_numpy(), np.cov(X.to_numpy(), rowvar=False, ddof=1), rtol=1e-12)


def test_sample_cov_with_missing_demean_then_zero():
    # A thiếu phiên 2: TB của A trên ô có dữ liệu = 0.025, độ lệch [−1.5, 0 (điền), 1.5]%.
    X = _frame({"A": [0.01, np.nan, 0.04], "B": [0.03, 0.01, 0.02]})
    s = sample_cov(X)
    np.testing.assert_allclose(s.to_numpy(), [[2.25e-4, -0.75e-4], [-0.75e-4, 1e-4]], rtol=1e-12)


def test_ewma_weights_and_cov_hand_computed():
    w = ewma_weights(3, 0.5)
    np.testing.assert_allclose(w, np.array([0.25, 0.5, 1.0]) / 1.75)  # cũ → mới, k = 2, 1, 0
    s = ewma_cov(X_SMALL, 0.5)
    # AA = (.25·1 + .5·0 + 1·1)e−4 / 1.75; BB = (.25·1 + .5·1 + 0)e−4 / 1.75; AB = (.25·(−1) + 0 + 0)e−4 / 1.75
    expected = np.array([[1.25e-4, -0.25e-4], [-0.25e-4, 0.75e-4]]) / 1.75
    np.testing.assert_allclose(s.to_numpy(), expected, rtol=1e-12)


def _lw_by_hand(X: pd.DataFrame) -> tuple[np.ndarray, float]:
    """Ledoit–Wolf 2004 (tương quan không đổi) viết lại bằng vòng lặp theo đúng công thức bài báo."""
    Z = (X - X.mean()).fillna(0.0).to_numpy()
    T, N = Z.shape
    S = np.zeros((N, N))
    for i in range(N):
        for j in range(N):
            S[i, j] = sum(Z[t, i] * Z[t, j] for t in range(T)) / T
    r = [S[i, j] / np.sqrt(S[i, i] * S[j, j]) for i in range(N) for j in range(N) if i != j]
    rbar = sum(r) / (N * (N - 1))
    F = np.zeros((N, N))
    for i in range(N):
        for j in range(N):
            F[i, j] = S[i, i] if i == j else rbar * np.sqrt(S[i, i] * S[j, j])

    def pi(i, j):
        return sum((Z[t, i] * Z[t, j] - S[i, j]) ** 2 for t in range(T)) / T

    def theta(k, i, j):  # θ̂_kk,ij
        return sum((Z[t, k] ** 2 - S[k, k]) * (Z[t, i] * Z[t, j] - S[i, j]) for t in range(T)) / T

    pi_hat = sum(pi(i, j) for i in range(N) for j in range(N))
    rho_hat = sum(pi(i, i) for i in range(N))
    for i in range(N):
        for j in range(N):
            if i != j:
                rho_hat += rbar / 2 * (np.sqrt(S[j, j] / S[i, i]) * theta(i, i, j)
                                       + np.sqrt(S[i, i] / S[j, j]) * theta(j, i, j))
    gamma_hat = sum((F[i, j] - S[i, j]) ** 2 for i in range(N) for j in range(N))
    delta = max(0.0, min(1.0, (pi_hat - rho_hat) / gamma_hat / T))
    return T / (T - 1) * (delta * F + (1 - delta) * S), delta


def _factor_returns(T, N, seed, missing=0):
    rng = np.random.default_rng(seed)
    beta = rng.uniform(0.5, 1.5, N)
    X = np.outer(rng.normal(0, 0.01, T), beta) + rng.normal(0, 0.015, (T, N))
    X = pd.DataFrame(X, columns=[f"S{i}" for i in range(N)])
    if missing:
        X.iloc[rng.choice(T, missing, replace=False), 0] = np.nan
    return X


@pytest.mark.parametrize("missing", [0, 5])
def test_ledoit_wolf_matches_hand_computed(missing):
    X = _factor_returns(T=60, N=6, seed=7, missing=missing)
    sigma, delta = ledoit_wolf_cov(X)
    expected, expected_delta = _lw_by_hand(X)
    assert 0.0 < delta < 1.0  # có co thật, không bị cắt ở biên
    assert delta == pytest.approx(expected_delta, rel=1e-10)
    np.testing.assert_allclose(sigma.to_numpy(), expected, rtol=1e-10)


def test_ledoit_wolf_target_constant_correlation():
    X = _factor_returns(T=60, N=5, seed=3)
    sigma, delta = ledoit_wolf_cov(X)
    S = sample_cov(X).to_numpy()
    # δ = 1 phải cho tương quan ngoài chéo bằng nhau và đường chéo = phương sai mẫu: suy F từ Σ.
    F = (sigma.to_numpy() - (1 - delta) * S) / delta
    np.testing.assert_allclose(np.diag(F), np.diag(S), rtol=1e-12)
    sd = np.sqrt(np.diag(F))
    corr = F / np.outer(sd, sd)
    off = corr[~np.eye(5, dtype=bool)]
    np.testing.assert_allclose(off, off.mean(), rtol=1e-10)
    S_corr = S / np.outer(np.sqrt(np.diag(S)), np.sqrt(np.diag(S)))
    assert off.mean() == pytest.approx(S_corr[~np.eye(5, dtype=bool)].mean())


def test_ledoit_wolf_two_assets_target_equals_sample():
    # N = 2: chỉ một tương quan → F ≡ S, γ̂ = 0 → δ = 1 và Σ = S.
    sigma, delta = ledoit_wolf_cov(X_SMALL)
    assert delta == 1.0
    np.testing.assert_allclose(sigma.to_numpy(), sample_cov(X_SMALL).to_numpy(), rtol=1e-12)


def test_ledoit_wolf_zero_variance_raises():
    X = _frame({"A": [0.01, 0.01, 0.01], "B": [0.03, 0.01, 0.02]})
    with pytest.raises(ValueError, match="Phương sai bằng 0"):
        ledoit_wolf_cov(X)


# ---------------------------------------------------------------------------
# Loại mã thiếu dữ liệu
# ---------------------------------------------------------------------------


def test_window_returns_min_obs_boundary():
    rng = np.random.default_rng(1)
    r = _frame({c: rng.normal(0, 0.02, 15) for c in "ABC"})
    r.iloc[-10:-7, 0] = np.nan  # A thiếu 3 trong 10 phiên = window − min_obs → giữ
    r.iloc[-10:-6, 1] = np.nan  # B thiếu 4 → loại
    t = r.index[-1]
    X, excluded = window_returns(r, t, ["A", "B", "C", "ZZZ"], window=10, min_obs=7)
    assert list(X.columns) == ["A", "C"]
    assert len(X) == 10 and X.index[-1] == t
    assert excluded.to_dict() == {"B": 6, "ZZZ": 0}  # ZZZ: không có dữ liệu giá


def test_window_returns_uses_only_rows_up_to_t():
    r = _frame({"A": np.arange(1, 13) / 100.0})
    t = r.index[7]
    X, _ = window_returns(r, t, ["A"], window=5, min_obs=5)
    np.testing.assert_allclose(X["A"].to_numpy(), np.arange(4, 9) / 100.0)
    with pytest.raises(ValueError, match="không có trong lịch"):
        window_returns(r, pd.Timestamp("2030-01-01"), ["A"], window=5, min_obs=5)


# ---------------------------------------------------------------------------
# Chẩn đoán
# ---------------------------------------------------------------------------


def test_cov_diagnostics_known_matrices():
    d = cov_diagnostics(np.diag([1.0, 4.0]))
    assert d["min_eigenvalue"] == pytest.approx(1.0)
    assert d["max_eigenvalue"] == pytest.approx(4.0)
    assert d["condition_number"] == pytest.approx(4.0)
    assert d["is_pd"] and d["symmetric"]

    singular = cov_diagnostics(np.array([[1.0, 1.0], [1.0, 1.0]]))
    assert not singular["is_pd"]
    assert singular["condition_number"] == np.inf

    assert not cov_diagnostics(np.array([[1.0, 0.5], [0.4, 1.0]]))["symmetric"]


# ---------------------------------------------------------------------------
# Hàm chung trên dữ liệu giá: rổ theo thời điểm, chống look-ahead
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def market():
    """420 phiên × 6 mã có nhân tố chung; B tạm ngừng 10 phiên, E niêm yết muộn; tham số thật từ config."""
    rng = np.random.default_rng(11)
    n, tickers = 420, list("ABCDEF")
    dates = pd.bdate_range("2023-01-02", periods=n, name="date")
    r = np.outer(rng.normal(0, 0.01, n), rng.uniform(0.5, 1.5, 6)) + rng.normal(0, 0.015, (n, 6))
    px = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=dates, columns=tickers)
    px.iloc[300:310, 1] = np.nan  # B tạm ngừng 10 phiên
    px.iloc[:120, 4] = np.nan  # E niêm yết muộn → thiếu min_obs ở các tháng đầu
    ends = month_end_dates(dates)
    ends = ends[dates.get_indexer(ends) >= 260]  # đủ lịch sử 252 phiên cho các mã khác
    univ = pd.DataFrame(True, index=ends, columns=tickers)
    univ.loc[ends[-3:], "C"] = False  # C bị loại khỏi rổ 3 tháng cuối
    return px, univ, load_risk_config()


def test_annualized_and_consistent_with_monthly(market):
    px, univ, cfg = market
    t = univ.index[2]
    res = estimate_cov(px, t, list("ABCD"), "sample", cfg)
    X, _ = window_returns(returns(px), t, list("ABCD"), cfg["window"], cfg["min_obs"])
    np.testing.assert_allclose(res["sigma"].to_numpy(), sample_cov(X).to_numpy() * 252, rtol=1e-12)
    assert res["n_sessions"] == 252
    assert np.isnan(res["shrinkage"])

    allm = monthly_cov(px, univ, cfg)
    for m in METHODS:
        one = estimate_cov(px, t, list(univ.columns[univ.loc[t]]), m, cfg)
        pd.testing.assert_frame_equal(one["sigma"], allm[m][t]["sigma"])
        assert one["shrinkage"] == pytest.approx(allm[m][t]["shrinkage"], nan_ok=True)


def test_all_methods_symmetric_positive_definite(market):
    px, univ, cfg = market
    out = monthly_cov(px, univ, cfg)
    for m in METHODS:
        for t, res in out[m].items():
            s = res["sigma"].to_numpy()
            np.testing.assert_array_equal(s, s.T)
            assert np.linalg.eigvalsh(s).min() > 0
            assert res["diagnostics"]["is_pd"]
    deltas = [res["shrinkage"] for res in out["ledoit_wolf"].values()]
    assert all(0.0 <= d <= 1.0 for d in deltas)


def test_insufficient_history_excluded_and_recorded(market):
    px, univ, cfg = market
    out = monthly_cov(px, univ, cfg, methods=("sample",))["sample"]
    first, last = univ.index[0], univ.index[-1]
    assert "E" not in out[first]["tickers"]
    assert out[first]["excluded"]["E"] < cfg["min_obs"]
    assert "E" in out[last]["tickers"]
    # B: tạm ngừng 10 phiên → 10 ô NaN; phiên quay lại mang lợi suất gộp (không tính là thiếu)
    t_b = univ.index[univ.index > px.index[310]][0]
    assert out[t_b]["missing"]["B"] == 10
    assert out[t_b]["missing"]["A"] == 0


def _corrupt_after(px: pd.DataFrame, d) -> pd.DataFrame:
    rng = np.random.default_rng(99)
    bad = px.copy()
    after = bad.index > d
    garbage = rng.uniform(1e-3, 1e6, (after.sum(), bad.shape[1]))
    garbage[rng.random(garbage.shape) < 0.2] = np.nan
    bad.loc[after] = garbage
    return bad


def test_future_corruption_does_not_change_sigma(market):
    px, univ, cfg = market
    d = univ.index[-3]
    good, broken = monthly_cov(px, univ, cfg), monthly_cov(_corrupt_after(px, d), univ, cfg)
    checked = 0
    for m in METHODS:
        for t in univ.index[univ.index <= d]:
            g, b = good[m][t], broken[m][t]
            pd.testing.assert_frame_equal(g["sigma"], b["sigma"])
            pd.testing.assert_series_equal(g["excluded"], b["excluded"])
            pd.testing.assert_series_equal(g["missing"], b["missing"])
            assert g["shrinkage"] == pytest.approx(b["shrinkage"], nan_ok=True)
            checked += 1
    assert checked >= 6
    # sau D thì Σ phải khác (bảo đảm phép thử có tác dụng)
    assert not np.allclose(good["sample"][univ.index[-1]]["sigma"].to_numpy(),
                           broken["sample"][univ.index[-1]]["sigma"].to_numpy())


def test_out_of_basket_not_in_sigma(market):
    px, univ, cfg = market
    out = monthly_cov(px, univ, cfg)
    last, before = univ.index[-1], univ.index[-4]
    for m in METHODS:
        assert "C" not in out[m][last]["sigma"].index
        assert "C" not in out[m][last]["excluded"].index  # ngoài rổ: không phải bị loại vì thiếu dữ liệu
        assert "C" in out[m][before]["sigma"].index

    px2 = px.copy()
    px2["C"] = px2["C"] * np.linspace(1, 3, len(px2)) ** 2
    out2 = monthly_cov(px2, univ, cfg)
    for m in METHODS:
        pd.testing.assert_frame_equal(out[m][last]["sigma"], out2[m][last]["sigma"])


def test_unknown_method_raises(market):
    px, univ, cfg = market
    with pytest.raises(ValueError, match="không hỗ trợ"):
        estimate_cov(px, univ.index[0], ["A"], "shrink_magic", cfg)
