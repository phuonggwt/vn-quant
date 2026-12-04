"""Tầng 3: ước lượng ma trận hiệp phương sai Σ (mẫu, Ledoit–Wolf về tương quan không đổi, EWMA).

Tại mỗi ngày t (thường là phiên cuối tháng), cho các mã đang trong rổ hôm đó (point-in-time), chỉ dùng lợi
suất ngày ≤ t trong cửa sổ `window` phiên gần nhất (phiên t−window+1 … t trên lịch chung). Lợi suất ngày
chỉ lấy qua data.returns(): ngày quay lại sau tạm ngừng mang lợi suất gộp và tính là một quan sát.

Ô thiếu: mã có ít hơn `min_obs` lợi suất hợp lệ trong cửa sổ bị loại khỏi Σ tháng đó (ghi lại trong
`excluded`). Với mã được giữ: trừ trung bình của mã trên các ngày có dữ liệu, rồi điền 0 vào ô thiếu. Cả ba
cách ước lượng dùng chung ma trận đã trừ trung bình Z này → Σ luôn nửa xác định dương. Hệ quả: phương sai của
mã thiếu nhiều ngày bị kéo thấp (tối đa (window − min_obs)/window ≈ 20%); số ngày thiếu được trả trong `missing`.

Σ trả về đã năm hóa (× annualization). Tham số cố định trong config/risk.yaml, không tối ưu.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.data import returns

DEFAULT_RISK_CONFIG = Path(__file__).resolve().parents[1] / "config" / "risk.yaml"
METHODS = ("sample", "ledoit_wolf", "ewma")
_PD_REL_TOL = 1e-12  # λmin > _PD_REL_TOL · λmax mới coi là xác định dương
_GAMMA_REL_TOL = 1e-20  # ‖F − S‖² ≤ _GAMMA_REL_TOL · ‖S‖² coi như S đã trùng mục tiêu


def load_risk_config(path=None) -> dict:
    """Đọc tham số mô hình rủi ro (mặc định config/risk.yaml)."""
    path = DEFAULT_RISK_CONFIG if path is None else Path(path)
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Cửa sổ lợi suất và xử lý ô thiếu
# ---------------------------------------------------------------------------


def window_returns(daily_returns: pd.DataFrame, t, tickers, window: int, min_obs: int):
    """Lợi suất ngày của cửa sổ `window` phiên kết thúc tại t (gồm t), cho các mã đủ dữ liệu.

    daily_returns: bảng lợi suất ngày từ data.returns() (ngày × mã). Chỉ đọc các hàng ≤ t.
    Trả (X, excluded): X = DataFrame (phiên × mã giữ lại, giữ NaN), excluded = Series mã bị loại → số lợi
    suất hợp lệ trong cửa sổ (mã không có cột trong daily_returns → 0). Mã có < min_obs lợi suất hợp lệ bị loại.
    """
    if not (0 < min_obs <= window):
        raise ValueError(f"min_obs phải trong (0, {window}], nhận {min_obs}.")
    if not daily_returns.index.is_monotonic_increasing:
        raise ValueError("daily_returns phải có index ngày tăng dần.")
    t = pd.Timestamp(t)
    if t not in daily_returns.index:
        raise ValueError(f"Ngày {t.date()} không có trong lịch giao dịch.")
    tickers = list(dict.fromkeys(tickers))
    present = [c for c in tickers if c in daily_returns.columns]
    win = daily_returns.loc[:t, present].iloc[-window:]
    counts = win.count()
    keep = [c for c in present if counts[c] >= min_obs]
    excluded = {c: int(counts[c]) if c in counts.index else 0 for c in tickers if c not in keep}
    return win[keep], pd.Series(excluded, dtype="int64", name="n_obs")


def _symmetric_frame(s: np.ndarray, labels) -> pd.DataFrame:
    """(s + sᵀ)/2: bỏ sai số làm tròn của phép nhân ma trận để Σ đối xứng chính xác."""
    return pd.DataFrame((s + s.T) / 2, index=labels, columns=labels)


def _demean_fill(X: pd.DataFrame) -> np.ndarray:
    """Trừ trung bình từng cột trên các ô có giá trị, rồi điền 0 vào ô NaN. Trả mảng T × N."""
    return (X - X.mean()).fillna(0.0).to_numpy(dtype="float64")


# ---------------------------------------------------------------------------
# Ba cách ước lượng (đơn vị: ngày, chưa năm hóa)
# ---------------------------------------------------------------------------


def sample_cov(X: pd.DataFrame) -> pd.DataFrame:
    """Hiệp phương sai mẫu: Zᵀ Z / (T − 1), Z = lợi suất đã trừ trung bình và điền 0, T = số phiên cửa sổ."""
    Z = _demean_fill(X)
    T = Z.shape[0]
    if T < 2:
        raise ValueError("Cần ít nhất 2 phiên để tính hiệp phương sai.")
    return _symmetric_frame(Z.T @ Z / (T - 1), X.columns)


def ledoit_wolf_cov(X: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Co hiệp phương sai mẫu về mục tiêu tương quan không đổi (Ledoit & Wolf 2004, "Honey, I shrunk…").

    Trên Z (đã trừ TB, điền 0), S = Zᵀ Z / T. Mục tiêu F: F_ii = s_ii, F_ij = r̄ √(s_ii s_jj), r̄ = TB tương
    quan ngoài đường chéo. δ = max(0, min(1, κ / T)), κ = (π̂ − ρ̂) / γ̂ với
      π̂_ij = (1/T) Σ_t (z_it z_jt − s_ij)²,  π̂ = Σ_ij π̂_ij,
      θ̂_ii,ij = (1/T) Σ_t (z_it² − s_ii)(z_it z_jt − s_ij),
      ρ̂ = Σ_i π̂_ii + Σ_{i≠j} (r̄/2)(√(s_jj/s_ii) θ̂_ii,ij + √(s_ii/s_jj) θ̂_jj,ij),
      γ̂ = ‖F − S‖²_F.
    δ tính với S chia T như bài báo; kết quả δ F + (1 − δ) S áp trên S chia (T − 1) (F tỉ lệ tuyến tính với
    S) để cùng thang với sample_cov. γ̂ ≈ 0 (S đã trùng F, vd. N ≤ 2) → δ = 1 (Σ = S).
    Không dùng sklearn: sklearn.covariance.LedoitWolf co về đơn vị nhân hệ số, không phải tương quan không đổi.
    Trả (Σ ngày, δ).
    """
    Z = _demean_fill(X)
    T, N = Z.shape
    if T < 2:
        raise ValueError("Cần ít nhất 2 phiên để tính hiệp phương sai.")
    S = Z.T @ Z / T
    var = np.diag(S).copy()
    if not (var > 0).all():
        bad = list(X.columns[~(var > 0)])
        raise ValueError(f"Phương sai bằng 0, không chuẩn hóa được tương quan: {bad}")
    sd = np.sqrt(var)
    if N >= 2:
        corr = S / np.outer(sd, sd)
        rbar = (corr.sum() - np.trace(corr)) / (N * (N - 1))
    else:
        rbar = 0.0
    F = rbar * np.outer(sd, sd)
    np.fill_diagonal(F, var)

    gamma = float(((F - S) ** 2).sum())
    if gamma <= _GAMMA_REL_TOL * float((S**2).sum()):
        delta = 1.0
    else:
        Z2 = Z**2
        pi_mat = Z2.T @ Z2 / T - S**2
        theta = (Z**3).T @ Z / T - var[:, None] * S  # theta[i, j] = θ̂_ii,ij
        np.fill_diagonal(theta, 0.0)
        ratio = sd[None, :] / sd[:, None]  # ratio[i, j] = √(s_jj / s_ii)
        rho = float(np.trace(pi_mat) + rbar * (ratio * theta).sum())
        kappa = (float(pi_mat.sum()) - rho) / gamma
        delta = float(max(0.0, min(1.0, kappa / T)))

    scale = T / (T - 1)
    sigma = scale * (delta * F + (1.0 - delta) * S)
    return _symmetric_frame(sigma, X.columns), delta


def ewma_weights(T: int, lam: float) -> np.ndarray:
    """Trọng số EWMA cho T phiên xếp cũ → mới: w ∝ λ^k với k = 0 ở phiên mới nhất, tổng = 1."""
    if not (0 < lam < 1):
        raise ValueError(f"ewma_lambda phải trong (0, 1), nhận {lam}.")
    w = lam ** np.arange(T - 1, -1, -1, dtype="float64")
    return w / w.sum()


def ewma_cov(X: pd.DataFrame, lam: float) -> pd.DataFrame:
    """Hiệp phương sai EWMA trên cùng cửa sổ: Σ = Σ_k w_k z_k z_kᵀ, w_k ∝ λ^k (k = 0 là phiên t), Σ w = 1.

    z: lợi suất đã trừ trung bình mẫu (không trọng số) và điền 0, cùng Z với sample_cov.
    """
    Z = _demean_fill(X)
    w = ewma_weights(Z.shape[0], lam)
    return _symmetric_frame((Z * w[:, None]).T @ Z, X.columns)


# ---------------------------------------------------------------------------
# Chẩn đoán và hàm chung
# ---------------------------------------------------------------------------


def cov_diagnostics(sigma) -> dict:
    """Chẩn đoán Σ: đối xứng, trị riêng nhỏ nhất/lớn nhất, số điều kiện λmax/λmin, xác định dương.

    is_pd = đối xứng và λmin > 1e-12 · λmax. λmin ≤ 0 → condition_number = inf.
    """
    s = np.asarray(sigma, dtype="float64")
    scale = np.abs(s).max() if s.size else 0.0
    symmetric = bool(np.allclose(s, s.T, rtol=0.0, atol=1e-14 * scale))
    eig = np.linalg.eigvalsh((s + s.T) / 2)
    lo, hi = float(eig[0]), float(eig[-1])
    return {
        "symmetric": symmetric,
        "min_eigenvalue": lo,
        "max_eigenvalue": hi,
        "condition_number": hi / lo if lo > 0 else np.inf,
        "is_pd": symmetric and lo > _PD_REL_TOL * hi,
    }


def _estimate_all(daily_returns: pd.DataFrame, t, tickers, cfg: dict, methods) -> dict:
    unknown = set(methods) - set(METHODS)
    if unknown:
        raise ValueError(f"Cách ước lượng không hỗ trợ: {sorted(unknown)}. Hỗ trợ: {list(METHODS)}.")
    X, excluded = window_returns(daily_returns, t, tickers, cfg["window"], cfg["min_obs"])
    if X.shape[1] == 0:
        raise ValueError(f"Ngày {pd.Timestamp(t).date()}: không mã nào đủ {cfg['min_obs']} lợi suất hợp lệ.")
    missing = (len(X) - X.count()).astype("int64").rename("n_missing")
    ann = cfg["annualization"]
    out = {}
    for method in methods:
        shrinkage = np.nan
        if method == "sample":
            daily = sample_cov(X)
        elif method == "ledoit_wolf":
            daily, shrinkage = ledoit_wolf_cov(X)
        else:
            daily = ewma_cov(X, cfg["ewma_lambda"])
        sigma = daily * ann
        out[method] = {
            "sigma": sigma,
            "tickers": list(X.columns),
            "excluded": excluded,
            "missing": missing,
            "n_sessions": len(X),
            "shrinkage": shrinkage,
            "diagnostics": cov_diagnostics(sigma),
        }
    return out


def estimate_cov(close_adj: pd.DataFrame, t, tickers, method: str, cfg: dict) -> dict:
    """Σ năm hóa tại ngày t cho `tickers`, chỉ dùng close_adj đến hết ngày t.

    Trả dict: sigma (DataFrame mã × mã, năm hóa), tickers (mã có trong Σ), excluded (Series mã bị loại →
    số lợi suất hợp lệ), missing (Series số ngày thiếu của mã giữ lại), n_sessions, shrinkage (δ, chỉ
    ledoit_wolf; NaN với cách khác), diagnostics (cov_diagnostics).
    """
    hist = close_adj.loc[: pd.Timestamp(t)]
    return _estimate_all(returns(hist), t, tickers, cfg, (method,))[method]


def monthly_cov(close_adj: pd.DataFrame, in_universe: pd.DataFrame, cfg: dict, methods=METHODS) -> dict:
    """Σ tại mỗi ngày của `in_universe` cho các mã trong rổ hôm đó (cột True).

    in_universe: bảng True/False ngày × mã (data.universe), thường ở phiên cuối tháng.
    Trả {method: {ngày: kết quả như estimate_cov}}. Lợi suất ngày tính một lần trên toàn bộ close_adj: lợi
    suất ngày d chỉ dùng giá ≤ d, và mỗi Σ chỉ đọc các hàng ≤ t.
    """
    missing = in_universe.index.difference(close_adj.index)
    if len(missing):
        raise ValueError(f"Ngày của in_universe không có trong close_adj: {list(missing[:5])}")
    r = returns(close_adj)
    mask = in_universe.astype(bool)
    out = {m: {} for m in methods}
    for t in mask.index:
        row = mask.loc[t]
        res = _estimate_all(r, t, list(row.index[row.to_numpy()]), cfg, methods)
        for m in methods:
            out[m][t] = res[m]
    return out
