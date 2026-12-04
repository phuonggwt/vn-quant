"""Tầng 4: phân bổ tỷ trọng long-only (chia đều / nghịch đảo vol / ERC / HRP) với trần tỷ trọng.

Tại mỗi phiên cuối tháng t chỉ dùng thông tin ≤ t: tín hiệu momentum mốc 2 (signals.monthly_signals) và Σ
Ledoit–Wolf mốc 3 (risk_model.monthly_cov, năm hóa). Chỉ mã đang trong rổ VN30 hôm đó (point-in-time).
Tỷ trọng tính tại đóng cửa t chỉ được giao dịch từ phiên t+1 (việc của tầng backtest).

Hai vũ trụ:
- "core": mọi mã trong rổ hôm đó có trong Σ (mã bị loại khỏi Σ vì thiếu dữ liệu → tỷ trọng 0, ghi lại);
- "momentum": momentum_top_n mã có z-score momentum cao nhất trong core; Σ là khối con của Σ core.
Mỗi vũ trụ áp cùng 4 cách chia, rồi áp trần max_weight (phần vượt chia lại tỷ lệ cho các mã còn lại).

Chẩn đoán và lợi suất gộp dùng kỳ nắm giữ theo quy ước mốc 2/3: lợi suất phiên thứ 2 … cuối tháng sau
(evaluation.forward_month_returns). Lợi suất gộp CHƯA tính phí, CHƯA áp luật giao dịch VN: chỉ để kiểm tra
hợp lý, không phải kết quả backtest.

Tham số cố định trong config/portfolio.yaml, không tối ưu.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import squareform

from src.evaluation import forecast_vol, forward_month_returns
from src.risk_model import monthly_cov
from src.signals import monthly_signals

DEFAULT_PORTFOLIO_CONFIG = Path(__file__).resolve().parents[1] / "config" / "portfolio.yaml"
METHODS = ("equal_weight", "inverse_vol", "erc", "hrp")
UNIVERSES = ("core", "momentum")
_SUM_TOL = 1e-9  # sai số cho phép của tổng tỷ trọng = 1


def load_portfolio_config(path=None) -> dict:
    """Đọc tham số phân bổ (mặc định config/portfolio.yaml)."""
    path = DEFAULT_PORTFOLIO_CONFIG if path is None else Path(path)
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Bốn cách chia (tỷ trọng thô, chưa áp trần)
# ---------------------------------------------------------------------------


def _check_sigma(sigma: pd.DataFrame) -> np.ndarray:
    s = sigma.to_numpy(dtype="float64")
    if s.ndim != 2 or s.shape[0] != s.shape[1] or s.shape[0] == 0:
        raise ValueError(f"Σ phải là ma trận vuông khác rỗng, nhận kích thước {s.shape}.")
    if not sigma.index.equals(sigma.columns):
        raise ValueError("Σ phải có cùng nhãn hàng và cột.")
    if not np.isfinite(s).all():
        raise ValueError("Σ có giá trị NaN/vô hạn.")
    if not (np.diag(s) > 0).all():
        bad = list(sigma.index[~(np.diag(s) > 0)])
        raise ValueError(f"Phương sai ≤ 0 trong Σ: {bad}")
    return s


def equal_weight(tickers) -> pd.Series:
    """Chia đều: 1/n cho mỗi mã."""
    tickers = list(tickers)
    if not tickers:
        raise ValueError("Danh sách mã rỗng.")
    if len(set(tickers)) != len(tickers):
        raise ValueError("Danh sách mã bị trùng.")
    return pd.Series(1.0 / len(tickers), index=pd.Index(tickers), name="weight")


def inverse_vol(sigma: pd.DataFrame) -> pd.Series:
    """Nghịch đảo vol: w_i ∝ 1/σ_i, σ_i = √Σ_ii."""
    s = _check_sigma(sigma)
    inv = 1.0 / np.sqrt(np.diag(s))
    return pd.Series(inv / inv.sum(), index=sigma.index, name="weight")


def risk_contributions(w, sigma) -> np.ndarray:
    """Tỷ lệ đóng góp rủi ro RC_i = w_i (Σw)_i / wᵀΣw (tổng = 1)."""
    w = np.asarray(w, dtype="float64")
    s = np.asarray(sigma, dtype="float64")
    mrc = s @ w
    return w * mrc / float(w @ mrc)


def erc(sigma: pd.DataFrame, tol: float, max_iter: int) -> pd.Series:
    """Đóng góp rủi ro bằng nhau (equal risk contribution), long-only.

    Giải bài toán lồi của Spinu (2013): min ½ yᵀΣy − (1/n) Σ ln y_i, y > 0, rồi w = y / Σy. Dùng thuật toán
    tọa độ vòng (Griveau-Billion, Richard & Roncalli 2013): với c_i = (Σy)_i − Σ_ii y_i,
      y_i ← [−c_i + √(c_i² + 4 Σ_ii / n)] / (2 Σ_ii).
    Sau mỗi vòng kiểm tra max_i |RC_i − 1/n| < tol; hết max_iter vòng chưa đạt → ValueError.
    """
    s = _check_sigma(sigma)
    n = len(s)
    b = 1.0 / n
    d = np.diag(s)
    y = 1.0 / np.sqrt(d)  # khởi đầu: nghịch đảo vol
    for _ in range(max_iter):
        for i in range(n):
            c = float(s[i] @ y) - d[i] * y[i]
            y[i] = (-c + np.sqrt(c * c + 4.0 * d[i] * b)) / (2.0 * d[i])
        w = y / y.sum()
        gap = float(np.abs(risk_contributions(w, s) - b).max())
        if gap < tol:
            return pd.Series(w, index=sigma.index, name="weight")
    raise ValueError(f"ERC không hội tụ sau {max_iter} vòng: max |RC_i − 1/n| = {gap:.3e} ≥ {tol:.1e}.")


def hrp(sigma: pd.DataFrame) -> pd.Series:
    """Hierarchical Risk Parity (López de Prado 2016).

    1. Tương quan ρ từ Σ; khoảng cách d_ij = √((1 − ρ_ij) / 2).
    2. Phân cụm phân cấp single linkage trên d (scipy linkage, dạng nén).
    3. Sắp quasi-diagonal: thứ tự lá của cây (leaves_list).
    4. Chia đôi đệ quy theo vị trí trong danh sách đã sắp: mỗi nửa có phương sai cụm V = w̃ᵀ Σ_cụm w̃ với
       w̃ ∝ 1/Σ_ii (inverse-variance trong cụm); nửa trái nhân α = 1 − V_trái / (V_trái + V_phải), nửa phải 1 − α.
    """
    s = _check_sigma(sigma)
    n = len(s)
    if n == 1:
        return pd.Series(1.0, index=sigma.index, name="weight")
    sd = np.sqrt(np.diag(s))
    corr = np.clip(s / np.outer(sd, sd), -1.0, 1.0)
    dist = np.sqrt(np.clip((1.0 - corr) / 2.0, 0.0, None))
    np.fill_diagonal(dist, 0.0)
    dist = (dist + dist.T) / 2.0
    order = list(leaves_list(linkage(squareform(dist, checks=False), method="single")))

    def cluster_var(items):
        sub = s[np.ix_(items, items)]
        ivp = 1.0 / np.diag(sub)
        ivp /= ivp.sum()
        return float(ivp @ sub @ ivp)

    w = np.ones(n)
    clusters = [order]
    while clusters:
        nxt = []
        for c in clusters:
            if len(c) < 2:
                continue
            half = len(c) // 2
            left, right = c[:half], c[half:]
            v_left, v_right = cluster_var(left), cluster_var(right)
            alpha = 1.0 - v_left / (v_left + v_right)
            w[left] *= alpha
            w[right] *= 1.0 - alpha
            nxt += [left, right]
        clusters = nxt
    return pd.Series(w / w.sum(), index=sigma.index, name="weight")


# ---------------------------------------------------------------------------
# Trần tỷ trọng, chọn mã momentum, phân bổ
# ---------------------------------------------------------------------------


def apply_max_weight(w: pd.Series, max_weight: float, tol: float) -> pd.Series:
    """Áp trần: mã vượt trần → đặt bằng trần, phần dư chia lại tỷ lệ theo tỷ trọng của các mã chưa chạm trần;
    lặp đến khi mọi w ≤ max_weight + tol.

    Đầu vào phải long-only, tổng = 1. n · max_weight < 1 (không khả thi) → ValueError.
    """
    w = w.astype("float64").copy()
    n = len(w)
    if n == 0:
        raise ValueError("Tỷ trọng rỗng.")
    if (w < 0).any() or not np.isfinite(w).all():
        raise ValueError("Tỷ trọng phải hữu hạn và ≥ 0 (long-only).")
    if abs(w.sum() - 1.0) > _SUM_TOL:
        raise ValueError(f"Tổng tỷ trọng phải = 1, nhận {w.sum():.12f}.")
    if n * max_weight < 1.0 - _SUM_TOL:
        raise ValueError(f"Trần {max_weight} không khả thi với {n} mã (cần n · trần ≥ 1).")
    capped = pd.Series(False, index=w.index)
    for _ in range(n + 1):
        if not (w > max_weight + tol).any():
            return w.rename("weight")
        capped |= w >= max_weight - tol
        w[capped] = max_weight
        free = ~capped
        excess = 1.0 - max_weight * capped.sum()
        free_sum = w[free].sum()
        if free_sum <= 0:
            raise ValueError("Không còn mã có tỷ trọng dương để chia lại phần vượt trần.")
        w[free] = w[free] / free_sum * excess
    raise ValueError("Áp trần tỷ trọng không kết thúc sau n + 1 vòng.")


def select_momentum(z_row: pd.Series, eligible, top_n: int) -> list:
    """top_n mã có z-score momentum cao nhất trong `eligible` (bỏ mã z NaN).

    Hòa điểm → theo tên mã tăng dần (xác định). Ít hơn top_n mã hợp lệ → lấy hết.
    Trả danh sách theo thứ tự của `eligible`.
    """
    eligible = list(eligible)
    z = z_row.reindex(eligible).dropna()
    ranked = sorted(z.index, key=lambda c: (-z[c], c))[:top_n]
    chosen = set(ranked)
    return [c for c in eligible if c in chosen]


def allocate(sigma: pd.DataFrame, method: str, cfg: dict) -> pd.Series:
    """Tỷ trọng của `method` trên các mã của Σ, sau khi áp trần cfg["max_weight"]. Long-only, tổng = 1."""
    solver = cfg["solver"]
    if method == "equal_weight":
        raw = equal_weight(sigma.index)
    elif method == "inverse_vol":
        raw = inverse_vol(sigma)
    elif method == "erc":
        raw = erc(sigma, solver["erc_tol"], solver["erc_max_iter"])
    elif method == "hrp":
        raw = hrp(sigma)
    else:
        raise ValueError(f"Cách chia không hỗ trợ: {method}. Hỗ trợ: {list(METHODS)}.")
    w = apply_max_weight(raw, cfg["max_weight"], solver["cap_tol"])
    if (w < 0).any() or abs(w.sum() - 1.0) > _SUM_TOL:
        raise ValueError(f"{method}: tỷ trọng sau trần không hợp lệ (min {w.min()}, tổng {w.sum()}).")
    return w


# ---------------------------------------------------------------------------
# Tỷ trọng hằng tháng
# ---------------------------------------------------------------------------


def monthly_portfolios(close_adj: pd.DataFrame, in_universe: pd.DataFrame, signal_cfg: dict, risk_cfg: dict,
                       port_cfg: dict) -> dict:
    """Tỷ trọng 8 danh mục (2 vũ trụ × 4 cách chia) tại mỗi ngày của `in_universe` (thường là phiên cuối tháng).

    in_universe: bảng True/False ngày × mã (data.universe). Tín hiệu và Σ chỉ dùng close_adj ≤ t.
    Trả dict:
      weights: {(universe, method): DataFrame ngày × cột của in_universe}; mã ngoài danh mục = 0;
      sigma: {ngày: Σ Ledoit–Wolf năm hóa của vũ trụ core};
      members: {universe: {ngày: danh sách mã}};
      excluded: {ngày: Series mã trong rổ bị loại khỏi Σ → số lợi suất hợp lệ};
      no_signal: {ngày: mã core không có z-score momentum}.
    """
    method_sigma = port_cfg["risk_method"]
    sig = monthly_signals(close_adj, in_universe, signal_cfg)["momentum"]
    covs = monthly_cov(close_adj, in_universe, risk_cfg, methods=(method_sigma,))[method_sigma]
    cols = in_universe.columns
    weights = {(u, m): pd.DataFrame(0.0, index=in_universe.index, columns=cols)
               for u in UNIVERSES for m in port_cfg["methods"]}
    out = {"weights": weights, "sigma": {}, "members": {u: {} for u in UNIVERSES}, "excluded": {},
           "no_signal": {}}
    for t in in_universe.index:
        res = covs[t]
        sigma = res["sigma"]
        core = list(res["tickers"])
        z = sig.loc[t]
        members = {"core": core, "momentum": select_momentum(z, core, port_cfg["momentum_top_n"])}
        out["sigma"][t] = sigma
        out["excluded"][t] = res["excluded"]
        out["no_signal"][t] = [c for c in core if pd.isna(z.get(c, np.nan))]
        for u in UNIVERSES:
            names = members[u]
            out["members"][u][t] = names
            sub = sigma.loc[names, names]
            for m in port_cfg["methods"]:
                weights[(u, m)].loc[t, names] = allocate(sub, m, port_cfg).to_numpy()
    return out


# ---------------------------------------------------------------------------
# Chẩn đoán, trôi tỷ trọng, vòng quay, lợi suất gộp
# ---------------------------------------------------------------------------


def risk_diagnostics(w: pd.Series, sigma: pd.DataFrame, max_weight: float, tol: float) -> dict:
    """Chẩn đoán rủi ro của tỷ trọng w trên Σ (căn theo nhãn của w; chỉ xét mã có w > 0).

    forecast_vol = √(wᵀΣw); rc_max / rc_min = tỷ lệ đóng góp rủi ro lớn nhất / nhỏ nhất (tổng = 1);
    n_eff = 1 / Σw²; div_ratio = Σ w_i σ_i / √(wᵀΣw); n_at_cap = số mã có w ≥ max_weight − tol.
    """
    held = w[w > 0]
    s = sigma.loc[held.index, held.index]
    vol = forecast_vol(s, held)
    rc = risk_contributions(held.to_numpy(), s.to_numpy())
    sd = np.sqrt(np.diag(s.to_numpy()))
    return {
        "n_names": int(len(held)),
        "max_weight": float(held.max()),
        "n_at_cap": int((held >= max_weight - tol).sum()),
        "forecast_vol": vol,
        "rc_max": float(rc.max()),
        "rc_min": float(rc.min()),
        "n_eff": float(1.0 / (held**2).sum()),
        "div_ratio": float((held.to_numpy() * sd).sum() / vol),
    }


def drift_weights(w: pd.Series, period_returns: pd.Series) -> pd.Series:
    """Tỷ trọng sau khi trôi theo lợi suất kỳ nắm giữ: w_i (1 + R_i) / Σ_j w_j (1 + R_j).

    R NaN (tạm ngừng / hủy niêm yết cả kỳ, không có lợi suất) → 0.
    """
    r = period_returns.reindex(w.index).fillna(0.0)
    g = w * (1.0 + r)
    total = g.sum()
    if not total > 0:
        raise ValueError(f"Giá trị danh mục sau kỳ nắm giữ không dương: {total}.")
    return g / total


def turnover(w_new: pd.Series, w_old: pd.Series) -> float:
    """Vòng quay một chiều ½ Σ |w_new − w_old| trên hợp các mã (mã thiếu = 0)."""
    idx = w_new.index.union(w_old.index)
    return float(0.5 * (w_new.reindex(idx, fill_value=0.0) - w_old.reindex(idx, fill_value=0.0)).abs().sum())


def portfolio_diagnostics(weights: dict, sigmas: dict, close_adj: pd.DataFrame, max_weight: float,
                          tol: float) -> pd.DataFrame:
    """Chẩn đoán từng (danh mục, tháng) và lợi suất gộp tháng sau.

    weights: {(universe, method): DataFrame ngày × mã} (từ monthly_portfolios); các ngày phải là các tháng liên tiếp.
    sigmas: {ngày: Σ} chứa mọi mã có tỷ trọng > 0.
    Kỳ nắm giữ của tỷ trọng tại t: phiên thứ 2 … cuối tháng sau (evaluation.forward_month_returns).
      gross_return = Σ w_i R_i (R NaN → 0); tháng sau không có lợi suất nào → NaN.
      turnover tại t = ½ Σ |w_t − drift(w_{t−1})|; tháng đầu (xây từ tiền mặt) hoặc tháng trước không có lợi
      suất → NaN.
    Trả bảng dài: date, universe, method, các cột của risk_diagnostics, turnover, gross_return.
    CHƯA tính phí, chưa luật giao dịch VN: không phải kết quả backtest.
    """
    rows = []
    for (u, m), wdf in weights.items():
        dates = pd.DatetimeIndex(wdf.index)
        month_no = np.asarray(dates.year * 12 + dates.month)
        if (np.diff(month_no) != 1).any():
            raise ValueError("Các ngày tỷ trọng phải là các tháng liên tiếp.")
        fwd = forward_month_returns(close_adj.reindex(columns=wdf.columns), dates)
        prev_drift = None
        for t in dates:
            w = wdf.loc[t]
            held = w[w > 0]
            diag = risk_diagnostics(held, sigmas[t], max_weight, tol)
            r = fwd.loc[t].reindex(held.index)
            has_fwd = r.notna().any()
            gross = float((held * r.fillna(0.0)).sum()) if has_fwd else np.nan
            to = turnover(held, prev_drift) if prev_drift is not None else np.nan
            prev_drift = drift_weights(held, r) if has_fwd else None
            rows.append({"date": t, "universe": u, "method": m, **diag, "turnover": to, "gross_return": gross})
    return pd.DataFrame(rows)
