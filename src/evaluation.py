"""Đánh giá tín hiệu: lợi suất tương lai, IC (Spearman), lợi suất theo nhóm hạng.

Quy ước: tín hiệu tính tại phiên cuối tháng t (tháng m), vào lệnh từ phiên đầu tháng m+1. Lợi suất tương lai
là lợi suất từ close phiên ĐẦU tiên đến close phiên CUỐI của tháng m+1 (bỏ biến động từ t đến phiên đầu tháng
sau). Lợi suất ngày chỉ lấy qua data.returns(). Các bảng tín hiệu / lợi suất: index = ngày tín hiệu, cột = mã.
"""

import numpy as np
import pandas as pd

from src.data import returns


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


def rank_corr_summary(corr: pd.Series) -> dict:
    """Trung bình, min, max, n của chuỗi tương quan hạng (bỏ NaN)."""
    x = corr.dropna()
    return {"mean": x.mean(), "min": x.min(), "max": x.max(), "n": len(x)}
