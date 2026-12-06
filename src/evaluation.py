"""Đánh giá tín hiệu (IC Spearman, nhóm hạng) và đánh giá dự báo rủi ro (mốc 3).

Quy ước: tín hiệu tính tại phiên cuối tháng t (tháng m), vào lệnh từ phiên đầu tháng m+1. Lợi suất tương lai
là lợi suất từ close phiên ĐẦU tiên đến close phiên CUỐI của tháng m+1 (bỏ biến động từ t đến phiên đầu tháng
sau). Lợi suất ngày chỉ lấy qua data.returns(). Các bảng tín hiệu / lợi suất: index = ngày tín hiệu, cột = mã.

Dự báo rủi ro dùng cùng quy ước: Σ tại cuối tháng t dự báo vol của các lợi suất ngày ở phiên thứ 2 … cuối
tháng m+1.
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from src.data import returns, universe


def _compound(daily: pd.DataFrame) -> pd.Series:
    """Gộp lợi suất ngày theo cột: tích (1 + r) − 1; cột không có lợi suất hợp lệ nào → NaN."""
    return (1.0 + daily).prod(min_count=1) - 1.0


def _monthly_windows(close_adj: pd.DataFrame, signal_dates, which: str) -> pd.DataFrame:
    if not close_adj.index.is_monotonic_increasing:
        raise ValueError("close_adj phải có index ngày tăng dần.")
    signal_dates = pd.DatetimeIndex(signal_dates, name="date")
    r = returns(close_adj)
    cal = close_adj.index
    months = cal.to_period("M")
    rows = {}
    for t in signal_dates:
        m = pd.Period(t, freq="M")
        if which == "forward":
            sessions = cal[months == m + 1]
            window = sessions[1:]  # lợi suất của phiên thứ 2 → cuối: từ close phiên đầu đến close phiên cuối
        else:  # trailing
            prev = cal[months == m - 1]
            window = cal[(cal > prev[-1]) & (cal <= t)] if len(prev) else cal[:0]
        rows[t] = _compound(r.loc[window]) if len(window) else pd.Series(np.nan, index=close_adj.columns)
    out = pd.DataFrame(rows).T.reindex(index=signal_dates, columns=close_adj.columns)
    out.index.name = "date"
    return out.astype("float64")


def forward_month_returns(close_adj: pd.DataFrame, signal_dates) -> pd.DataFrame:
    """Lợi suất tháng sau của mỗi ngày tín hiệu t: close phiên đầu tháng m+1 → close phiên cuối tháng m+1.

    = tích (1 + r) của lợi suất ngày ở các phiên thứ 2 … cuối của tháng m+1. Mã ngừng / hủy giữa tháng:
    gộp các lợi suất có được. Không có lợi suất hợp lệ, hoặc tháng m+1 không có (hay chỉ có 1) phiên → NaN.
    Người gọi phải bảo đảm tháng cuối trong dữ liệu đã trọn tháng.
    """
    return _monthly_windows(close_adj, signal_dates, "forward")


def trailing_month_returns(close_adj: pd.DataFrame, signal_dates) -> pd.DataFrame:
    """Lợi suất tháng vừa qua của mỗi ngày t: close phiên cuối tháng m−1 → close ngày t.

    PHÂN TÍCH PHỤ (đảo chiều / tiếp diễn ngắn hạn), không phải tín hiệu của chiến lược.
    Không có phiên nào ở tháng m−1 hoặc không có lợi suất hợp lệ → NaN.
    """
    return _monthly_windows(close_adj, signal_dates, "trailing")


def cross_sectional_rank_corr(a: pd.DataFrame, b: pd.DataFrame, min_names: int) -> pd.Series:
    """Tương quan hạng Spearman cắt ngang mỗi ngày giữa hai bảng cùng index.

    Chỉ xét mã có cả hai giá trị; hạng trùng → hạng trung bình; = tương quan Pearson của hạng.
    Ít hơn min_names mã, hoặc một bên mọi giá trị bằng nhau → NaN.
    """
    if not a.index.equals(b.index):
        raise ValueError("Hai bảng phải có cùng index ngày.")
    cols = a.columns.union(b.columns)
    a, b = a.reindex(columns=cols), b.reindex(columns=cols)
    out = pd.Series(np.nan, index=a.index, name="rank_corr")
    for t in a.index:
        x, y = a.loc[t], b.loc[t]
        ok = x.notna() & y.notna()
        if ok.sum() < min_names:
            continue
        rx, ry = x[ok].rank(), y[ok].rank()
        if not (rx.std() > 0 and ry.std() > 0):
            continue
        out[t] = np.corrcoef(rx.to_numpy(), ry.to_numpy())[0, 1]
    return out


def information_coefficient(signal: pd.DataFrame, fwd: pd.DataFrame, min_names: int) -> pd.Series:
    """IC mỗi tháng: tương quan hạng Spearman giữa tín hiệu và lợi suất tương lai."""
    return cross_sectional_rank_corr(signal, fwd, min_names).rename("ic")


def ic_summary(ic: pd.Series) -> dict:
    """Thống kê chuỗi IC (bỏ tháng NaN): mean, std (ddof=1), ic_ir = mean/std, t = mean/(std/√n),
    pct_positive = tỷ lệ tháng IC > 0, n. Theo tháng, không năm hóa."""
    x = ic.dropna()
    n = len(x)
    mean = x.mean() if n else np.nan
    std = x.std(ddof=1) if n > 1 else np.nan
    ok = n > 1 and std > 0
    return {
        "mean": mean,
        "std": std,
        "ic_ir": mean / std if ok else np.nan,
        "t_stat": mean / (std / np.sqrt(n)) if ok else np.nan,
        "pct_positive": (x > 0).mean() if n else np.nan,
        "n": n,
    }


def group_returns(signal: pd.DataFrame, fwd: pd.DataFrame, n_groups: int, min_names: int) -> pd.DataFrame:
    """Lợi suất TB (chia đều) của từng nhóm hạng tín hiệu mỗi tháng: bảng ngày × nhóm 1 … n_groups.

    Nhóm 1 = tín hiệu thấp nhất, nhóm n_groups = cao nhất. Chỉ xét mã có cả tín hiệu và lợi suất; hạng
    trùng phá theo thứ tự cột (rank method="first") rồi pd.qcut. Tháng có < max(min_names, n_groups) mã → NaN.
    """
    if not signal.index.equals(fwd.index):
        raise ValueError("Hai bảng phải có cùng index ngày.")
    labels = list(range(1, n_groups + 1))
    cols = signal.columns.union(fwd.columns)
    signal, fwd = signal.reindex(columns=cols), fwd.reindex(columns=cols)
    out = pd.DataFrame(np.nan, index=signal.index, columns=pd.Index(labels, name="group"))
    for t in signal.index:
        s, f = signal.loc[t], fwd.loc[t]
        ok = s.notna() & f.notna()
        if ok.sum() < max(min_names, n_groups):
            continue
        g = pd.qcut(s[ok].rank(method="first"), n_groups, labels=labels)
        out.loc[t] = f[ok].groupby(g, observed=False).mean().reindex(labels).to_numpy()
    return out


def group_summary(groups: pd.DataFrame) -> dict:
    """Lợi suất TB tháng từng nhóm và chênh lệch nhóm cao − nhóm thấp (mean, std, t, n)."""
    hi, lo = groups.columns.max(), groups.columns.min()
    spread = (groups[hi] - groups[lo]).dropna()
    n = len(spread)
    std = spread.std(ddof=1) if n > 1 else np.nan
    return {
        "group_mean": {int(g): groups[g].mean() for g in groups.columns},
        "spread_mean": spread.mean() if n else np.nan,
        "spread_std": std,
        "spread_t_stat": spread.mean() / (std / np.sqrt(n)) if n > 1 and std > 0 else np.nan,
        "n": n,
    }


def survivorship_biased_universe(index_membership: pd.DataFrame, dates, index: str, as_of) -> pd.DataFrame:
    """VŨ TRỤ SAI CỐ Ý — CHỈ để thí nghiệm minh họa thiên lệch sống sót (mốc 7a), KHÔNG dùng cho chiến lược.

    Lấy danh sách mã thuộc rổ `index` tại ngày `as_of` (data.universe) rồi áp ngược cho MỌI ngày trong `dates`:
    bảng True/False ngày × mã, cột = các mã thuộc rổ tại as_of, mọi ô True. Vũ trụ đúng là data.universe theo thời điểm.
    """
    at = universe(index_membership, [pd.Timestamp(as_of)], index).iloc[0]
    members = pd.Index(at.index[at.to_numpy()], name="ticker")
    if members.empty:
        raise ValueError(f"Rổ {index} không có mã nào tại {pd.Timestamp(as_of).date()}.")
    dates = pd.DatetimeIndex(dates, name="date")
    return pd.DataFrame(True, index=dates, columns=members)


def rank_corr_summary(corr: pd.Series) -> dict:
    """Trung bình, min, max, n của chuỗi tương quan hạng (bỏ NaN)."""
    x = corr.dropna()
    return {"mean": x.mean(), "min": x.min(), "max": x.max(), "n": len(x)}


# ---------------------------------------------------------------------------
# Đánh giá dự báo rủi ro (mốc 3)
# ---------------------------------------------------------------------------


def forward_month_daily_returns(daily_returns: pd.DataFrame, t) -> pd.DataFrame:
    """Lợi suất ngày ở các phiên thứ 2 … cuối của tháng sau tháng chứa t (cùng cửa sổ forward_month_returns).

    daily_returns: bảng từ data.returns(). Tháng sau không có (hoặc chỉ có 1) phiên → bảng rỗng.
    """
    cal = daily_returns.index
    if not cal.is_monotonic_increasing:
        raise ValueError("daily_returns phải có index ngày tăng dần.")
    sessions = cal[cal.to_period("M") == pd.Period(t, freq="M") + 1]
    return daily_returns.loc[sessions[1:]]


def realized_portfolio_vol(daily: pd.DataFrame, weights: pd.Series, annualization: int) -> float:
    """Vol thực hiện năm hóa của danh mục tỷ trọng cố định: std(ddof=1) của Σ_i w_i r_i,d × √annualization.

    Ô NaN (tạm ngừng, hủy niêm yết giữa tháng, mã không có cột) tính lợi suất 0; ngày quay lại sau tạm ngừng
    đã mang lợi suất gộp (data.returns). Ít hơn 2 phiên → NaN.
    """
    if len(daily) < 2:
        return np.nan
    r = daily.reindex(columns=weights.index).fillna(0.0).to_numpy() @ weights.to_numpy(dtype="float64")
    return float(np.std(r, ddof=1) * np.sqrt(annualization))


def forecast_vol(sigma: pd.DataFrame, weights: pd.Series) -> float:
    """Vol dự báo √(wᵀ Σ w); Σ năm hóa → vol năm hóa. Tỷ trọng căn theo nhãn của Σ."""
    w = weights.reindex(sigma.index)
    if w.isna().any():
        raise ValueError(f"Thiếu tỷ trọng cho mã: {list(w.index[w.isna()])}")
    w = w.to_numpy(dtype="float64")
    return float(np.sqrt(w @ sigma.to_numpy() @ w))


def random_long_only_weights(n_names: int, n_portfolios: int, rng: np.random.Generator) -> np.ndarray:
    """n_portfolios bộ tỷ trọng long-only ngẫu nhiên đều trên đơn hình (Dirichlet(1, …, 1)): mảng n_portfolios × n_names."""
    return rng.dirichlet(np.ones(n_names), size=n_portfolios)


def min_variance_long_only(sigma: pd.DataFrame) -> pd.Series:
    """Danh mục phương sai tối thiểu long-only: min wᵀ Σ w, Σ w = 1, w ≥ 0 (scipy SLSQP).

    Chỉ là công cụ đánh giá Σ, KHÔNG phải bộ phân bổ của chiến lược (tầng 4). Không hội tụ → ValueError.
    """
    s = sigma.to_numpy(dtype="float64")
    n = len(s)
    scale = np.trace(s) / n  # đưa hàm mục tiêu về cỡ 1 để tiêu chuẩn dừng có nghĩa
    a = s / scale
    res = minimize(
        lambda w: w @ a @ w,
        np.full(n, 1.0 / n),
        jac=lambda w: 2.0 * a @ w,
        method="SLSQP",
        bounds=[(0.0, 1.0)] * n,
        constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1.0, "jac": lambda w: np.ones_like(w)}],
        options={"ftol": 1e-14, "maxiter": 1000},
    )
    if not res.success:
        raise ValueError(f"Tối ưu phương sai tối thiểu không hội tụ: {res.message}")
    w = np.clip(res.x, 0.0, None)
    return pd.Series(w / w.sum(), index=sigma.index, name="weight")


def risk_forecast_losses(realized_vol, forecast_vol) -> pd.DataFrame:
    """Sai số dự báo theo từng quan sát (vol năm hóa).

    bias_ratio = vol thực hiện / vol dự báo (lý tưởng ≈ 1);
    qlike = RV/F − ln(RV/F) − 1 trên phương sai RV = vol thực hiện², F = vol dự báo² (≥ 0, = 0 khi khớp);
    mse = (RV − F)² trên phương sai năm hóa.
    """
    rv = np.asarray(realized_vol, dtype="float64") ** 2
    f = np.asarray(forecast_vol, dtype="float64") ** 2
    ratio = rv / f
    return pd.DataFrame({
        "bias_ratio": np.sqrt(ratio),
        "qlike": ratio - np.log(ratio) - 1.0,
        "mse": (rv - f) ** 2,
    })


def risk_forecast_table(daily_returns: pd.DataFrame, cov_by_date: dict, n_random: int, seed: int,
                        annualization: int) -> pd.DataFrame:
    """Vol dự báo và vol thực hiện tháng sau cho các danh mục thử, mỗi ngày Σ.

    cov_by_date: {ngày t: kết quả risk_model.estimate_cov} của MỘT cách ước lượng. Danh mục thử trên tập mã
    của Σ: "equal" (chia đều), "random" (n_random bộ Dirichlet, rng = default_rng(seed) đi theo thứ tự ngày →
    cùng seed và cùng tập mã thì cùng tỷ trọng giữa các cách ước lượng), "min_var" (min_variance_long_only).
    Trả bảng dài: date, kind, portfolio, forecast_vol, realized_vol, n_names (số mã tỷ trọng > 1%).
    Ngày mà tháng sau không đủ phiên → bỏ qua.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for t in sorted(cov_by_date):
        res = cov_by_date[t]
        sigma = res["sigma"]
        n = len(sigma)
        rand = random_long_only_weights(n, n_random, rng)  # rút trước khi bỏ ngày để chuỗi rng không phụ thuộc dữ liệu tương lai
        daily = forward_month_daily_returns(daily_returns, t)
        if len(daily) < 2:
            continue
        ports = [("equal", 0, pd.Series(1.0 / n, index=sigma.index))]
        ports += [("random", i, pd.Series(rand[i], index=sigma.index)) for i in range(n_random)]
        ports.append(("min_var", 0, min_variance_long_only(sigma)))
        for kind, pid, w in ports:
            rows.append({
                "date": pd.Timestamp(t),
                "kind": kind,
                "portfolio": pid,
                "forecast_vol": forecast_vol(sigma, w),
                "realized_vol": realized_portfolio_vol(daily, w, annualization),
                "n_names": int((w > 0.01).sum()),
            })
    return pd.DataFrame(rows, columns=["date", "kind", "portfolio", "forecast_vol", "realized_vol", "n_names"])


def risk_loss_summary(table: pd.DataFrame) -> dict:
    """Tóm tắt sai số dự báo của một loại danh mục: lấy TB theo ngày (gộp các danh mục cùng ngày) rồi tóm tắt
    theo tháng: bias ratio TB và trung vị, QLIKE TB, MSE TB, vol dự báo / thực hiện TB, số tháng."""
    t = table.dropna(subset=["forecast_vol", "realized_vol"])
    losses = risk_forecast_losses(t["realized_vol"], t["forecast_vol"]).set_index(t.index)
    by_date = pd.concat([t[["date", "forecast_vol", "realized_vol"]], losses], axis=1).groupby("date").mean()
    return {
        "bias_ratio_mean": by_date["bias_ratio"].mean(),
        "bias_ratio_median": by_date["bias_ratio"].median(),
        "qlike_mean": by_date["qlike"].mean(),
        "mse_mean": by_date["mse"].mean(),
        "forecast_vol_mean": by_date["forecast_vol"].mean(),
        "realized_vol_mean": by_date["realized_vol"].mean(),
        "n": len(by_date),
    }
