"""Tầng 2: tín hiệu momentum 12-1 và biến động thấp.

Đầu vào là close_adj dạng rộng (ngày × mã, data.to_wide(bars)["close_adj"]). Lợi suất ngày chỉ lấy qua
data.returns() (ngày quay lại sau tạm ngừng gộp cả biến động thời gian ngừng). "Phiên" là phiên trên lịch
giao dịch chung (index của close_adj).

Chống look-ahead: tín hiệu tại ngày t chỉ dùng lợi suất đến hết ngày t (rolling cửa sổ quá khứ, shift
dương). Tín hiệu tính tại đóng cửa t chỉ được giao dịch từ phiên t+1 (việc của tầng sau).

Tham số cố định trong config/signals.yaml, không tối ưu.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.data import returns

DEFAULT_SIGNAL_CONFIG = Path(__file__).resolve().parents[1] / "config" / "signals.yaml"
SIGNAL_NAMES = ("momentum", "low_vol")


def load_signal_config(path=None) -> dict:
    """Đọc tham số tín hiệu (mặc định config/signals.yaml)."""
    path = DEFAULT_SIGNAL_CONFIG if path is None else Path(path)
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def month_end_dates(dates) -> pd.DatetimeIndex:
    """Phiên giao dịch cuối cùng của mỗi tháng trong `dates` (lịch giao dịch chung), tăng dần.

    Lưu ý: tháng cuối của dữ liệu có thể chưa trọn; người gọi phải tự bảo đảm tháng đó đã kết thúc.
    """
    dates = pd.DatetimeIndex(dates)
    if not dates.is_monotonic_increasing or dates.has_duplicates:
        raise ValueError("dates phải tăng dần và không trùng.")
    s = pd.Series(dates, index=dates)
    last = s.groupby(dates.to_period("M")).max()
    return pd.DatetimeIndex(last.to_numpy(), name="date")


def _check_params(min_obs: int, window: int) -> None:
    if not (0 < min_obs <= window):
        raise ValueError(f"min_obs phải trong (0, {window}], nhận {min_obs}.")


def momentum_12_1(close_adj: pd.DataFrame, lookback: int, skip: int, min_obs: int) -> pd.DataFrame:
    """Lợi suất tích lũy từ phiên t−lookback đến phiên t−skip, mọi ngày × mã.

    = tích (1 + r) của lợi suất ngày ở các phiên t−lookback+1 … t−skip (lookback − skip lợi suất);
    đủ dữ liệu thì bằng close_adj[t−skip] / close_adj[t−lookback] − 1.
    Cửa sổ có ít hơn min_obs lợi suất hợp lệ → NaN.
    """
    if not 0 <= skip < lookback:
        raise ValueError(f"Cần 0 ≤ skip < lookback, nhận skip={skip}, lookback={lookback}.")
    window = lookback - skip
    _check_params(min_obs, window)
    log_r = np.log1p(returns(close_adj))
    total = log_r.rolling(window, min_periods=min_obs).sum()
    return np.expm1(total.shift(skip))


def low_vol(close_adj: pd.DataFrame, window: int, min_obs: int) -> pd.DataFrame:
    """−(độ lệch chuẩn lợi suất ngày ở các phiên t−window+1 … t), ddof=1, không năm hóa.

    Vol thấp = điểm cao. Cửa sổ có ít hơn min_obs lợi suất hợp lệ → NaN.
    """
    _check_params(min_obs, window)
    if min_obs < 2:
        raise ValueError("min_obs phải ≥ 2 để tính độ lệch chuẩn.")
    return -returns(close_adj).rolling(window, min_periods=min_obs).std(ddof=1)


def cross_sectional_zscore(raw: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hóa cắt ngang từng hàng: hạng (trùng → hạng trung bình) rồi z-score (ddof=0).

    Chỉ xét ô không NaN; ô NaN giữ NaN. Hàng có < 2 giá trị hoặc mọi giá trị bằng nhau → NaN cả hàng.
    """
    ranks = raw.rank(axis=1, method="average")
    mean = ranks.mean(axis=1)
    std = ranks.std(axis=1, ddof=0)
    z = ranks.sub(mean, axis=0).div(std, axis=0)
    bad = (ranks.count(axis=1) < 2) | ~(std > 0)
    z.loc[bad] = np.nan
    return z


def monthly_signals(close_adj: pd.DataFrame, in_universe: pd.DataFrame, cfg: dict) -> dict[str, pd.DataFrame]:
    """Tín hiệu tại các ngày của `in_universe` (thường là phiên cuối tháng), chỉ cho mã trong rổ hôm đó.

    in_universe: bảng True/False ngày × mã (data.universe). Mã ngoài rổ → NaN; z-score tính SAU khi lọc,
    nên chỉ chuẩn hóa trong rổ. Cột kết quả = cột của in_universe; mã không có giá → NaN.
    Trả dict: "momentum", "low_vol" (đã z-score) và "momentum_raw", "low_vol_raw" (giá trị thô).
    """
    missing = in_universe.index.difference(close_adj.index)
    if len(missing):
        raise ValueError(f"Ngày của in_universe không có trong close_adj: {list(missing[:5])}")
    m = cfg["momentum"]
    raw = {
        "momentum": momentum_12_1(close_adj, m["lookback"], m["skip"], cfg["min_obs"]),
        "low_vol": low_vol(close_adj, cfg["low_vol"]["window"], cfg["min_obs"]),
    }
    mask = in_universe.astype(bool)
    out = {}
    for name in SIGNAL_NAMES:
        sig = raw[name].reindex(index=mask.index, columns=mask.columns).where(mask)
        out[f"{name}_raw"] = sig
        out[name] = cross_sectional_zscore(sig)
    return out
