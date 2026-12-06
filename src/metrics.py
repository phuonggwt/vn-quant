"""Tầng 7: chỉ số hiệu quả và Deflated Sharpe Ratio.

Quy ước chung: đầu vào là chuỗi NAV theo ngày (index tăng dần) hoặc lợi suất ngày; năm hóa với `ann` phiên/năm
(mặc định 252); lãi suất phi rủi ro 0. Ngày NAV trống (vd. chỉ số thiếu dòng) bị bỏ và lợi suất gộp qua khoảng.

Deflated Sharpe Ratio (Bailey & López de Prado 2014, "The Deflated Sharpe Ratio: Correcting for Selection Bias,
Backtest Overfitting and Non-Normality"):
  SR̂ = TB / std (ddof 1) của lợi suất ngày (CHƯA năm hóa), T = số lợi suất;
  SR₀ = √V · [(1 − γ) Φ⁻¹(1 − 1/N) + γ Φ⁻¹(1 − 1/(N e))], γ = hằng số Euler–Mascheroni;
  DSR = Φ( (SR̂ − SR₀) √(T − 1) / √(1 − γ₃ SR̂ + (γ₄ − 1)/4 · SR̂²) ),
  γ₃ = skew, γ₄ = kurtosis (KHÔNG trừ 3) của lợi suất ngày.
V = phương sai của SR̂ dưới H0 (SR thật = 0, i.i.d.) = 1/(T − 1) — quyết định người dùng 2026-12-05.
N = số lần thử đếm từ logs/experiments.csv bằng count_trials (quy tắc ghi trong TRIAL_RULES).
"""

import json

import numpy as np
import pandas as pd
from scipy import stats

ANN = 252


# ---------------------------------------------------------------------------
# Lợi suất, CAGR, vol, Sharpe, Sortino
# ---------------------------------------------------------------------------


def nav_returns(nav: pd.Series) -> pd.Series:
    """Lợi suất ngày của một chuỗi NAV (bỏ ngày NAV trống; ngày sau khoảng trống gộp cả khoảng)."""
    s = nav.dropna()
    return (s / s.shift(1) - 1.0).iloc[1:]


def cagr(nav: pd.Series, ann: int = ANN) -> float:
    """(NAV cuối / NAV đầu)^(ann / số lợi suất ngày) − 1, bỏ ngày NAV trống."""
    s = nav.dropna()
    n = len(s) - 1
    if n < 1:
        raise ValueError("Cần ít nhất 2 giá trị NAV.")
    return float((s.iloc[-1] / s.iloc[0]) ** (ann / n) - 1.0)


def ann_vol(r: pd.Series, ann: int = ANN) -> float:
    """std lợi suất ngày (ddof 1) × √ann."""
    return float(r.std(ddof=1) * np.sqrt(ann))


def sharpe(r: pd.Series, ann: int = ANN) -> float:
    """TB lợi suất ngày × ann / vol năm hóa (lãi suất phi rủi ro 0). vol = 0 → NaN."""
    vol = ann_vol(r, ann)
    return float(r.mean() * ann / vol) if vol > 0 else np.nan


def downside_deviation(r: pd.Series, ann: int = ANN) -> float:
    """Độ lệch phía dưới so với ngưỡng 0: √(TB min(r, 0)²) × √ann (chia cho mọi phiên, không chỉ phiên lỗ)."""
    return float(np.sqrt(np.mean(np.minimum(r.to_numpy(dtype="float64"), 0.0) ** 2)) * np.sqrt(ann))


def sortino(r: pd.Series, ann: int = ANN) -> float:
    """TB lợi suất ngày × ann / độ lệch phía dưới năm hóa. Không có phiên lỗ → NaN."""
    dd = downside_deviation(r, ann)
    return float(r.mean() * ann / dd) if dd > 0 else np.nan


def skewness(r: pd.Series) -> float:
    """Độ lệch (skew) không bias (scipy, bias=False)."""
    return float(stats.skew(r.to_numpy(dtype="float64"), bias=False))


def kurtosis(r: pd.Series) -> float:
    """Độ nhọn KHÔNG trừ 3 (phân phối chuẩn = 3), không bias (scipy, fisher=False, bias=False)."""
    return float(stats.kurtosis(r.to_numpy(dtype="float64"), fisher=False, bias=False))


# ---------------------------------------------------------------------------
# Drawdown, Calmar
# ---------------------------------------------------------------------------


def drawdown(nav: pd.Series) -> pd.Series:
    """NAV / đỉnh trước đó (kể cả hôm nay) − 1, bỏ ngày NAV trống."""
    s = nav.dropna()
    return s / s.cummax() - 1.0


def max_drawdown(nav: pd.Series) -> dict:
    """Drawdown lớn nhất và thời gian.

    depth: min(NAV / đỉnh − 1) (≤ 0); peak / trough: ngày đỉnh trước đó và ngày đáy; recovery: phiên đầu tiên sau đáy
    có NAV ≥ NAV đỉnh (NaT nếu chưa hồi phục đến cuối chuỗi); recovery_sessions: số phiên đáy → hồi phục (NaN nếu
    chưa hồi phục — không cắt ngắn); longest_sessions: đợt dưới đỉnh dài nhất (số phiên từ đỉnh đến phiên hồi phục,
    hoặc đến phiên cuối nếu chưa hồi phục), longest_start / longest_end / longest_recovered.
    """
    s = nav.dropna()
    dd = s / s.cummax() - 1.0
    pos_trough = int(np.argmin(dd.to_numpy()))
    trough = dd.index[pos_trough]
    pos_peak = int(np.argmax(s.to_numpy()[: pos_trough + 1]))
    peak_value = s.iloc[pos_peak]
    after = np.nonzero(s.to_numpy()[pos_trough:] >= peak_value)[0]
    recovered = len(after) > 0 and dd.iloc[pos_trough] < 0
    pos_rec = pos_trough + int(after[0]) if recovered else None

    # Đợt dưới đỉnh dài nhất: các đoạn liên tiếp dd < 0, tính từ phiên đỉnh ngay trước đoạn.
    under = dd.to_numpy() < 0
    best = (0, None, None, True)
    i = 0
    while i < len(under):
        if under[i]:
            j = i
            while j < len(under) and under[j]:
                j += 1
            rec = j < len(under)
            end_pos = j if rec else len(under) - 1
            length = end_pos - (i - 1)
            if length > best[0]:
                best = (length, dd.index[i - 1], dd.index[end_pos], rec)
            i = j
        else:
            i += 1
    return {
        "depth": float(dd.iloc[pos_trough]),
        "peak": s.index[pos_peak],
        "trough": trough,
        "recovery": s.index[pos_rec] if pos_rec is not None else pd.NaT,
        "recovery_sessions": float(pos_rec - pos_trough) if pos_rec is not None else np.nan,
        "longest_sessions": int(best[0]),
        "longest_start": best[1],
        "longest_end": best[2],
        "longest_recovered": bool(best[3]),
    }


def calmar(nav: pd.Series, ann: int = ANN) -> float:
    """CAGR / |max drawdown|. Không có drawdown → NaN."""
    depth = max_drawdown(nav)["depth"]
    return float(cagr(nav, ann) / abs(depth)) if depth < 0 else np.nan


# ---------------------------------------------------------------------------
# Theo tháng
# ---------------------------------------------------------------------------


def monthly_returns(nav: pd.Series) -> pd.Series:
    """Lợi suất tháng lịch: NAV phiên cuối tháng / NAV phiên cuối tháng trước − 1.

    Tháng đầu tính từ NAV khởi đầu (phiên đầu của chuỗi), nên tháng chứa phiên khởi đầu không có lợi suất riêng
    nếu phiên khởi đầu là phiên cuối của tháng đó (quy ước backtest: khởi đầu = phiên cuối tháng trước lần khớp đầu).
    Index = Period tháng.
    """
    s = nav.dropna()
    month_end = s.groupby(s.index.to_period("M")).last()
    prev = month_end.shift(1)
    prev.iloc[0] = s.iloc[0]
    r = month_end / prev - 1.0
    if (s.index.to_period("M") == s.index[0].to_period("M")).sum() == 1:
        r = r.iloc[1:]  # tháng khởi đầu chỉ có 1 phiên (phiên khởi đầu) → không phải một tháng nắm giữ
    return r.rename("monthly_return")


def monthly_win_rate(nav: pd.Series) -> float:
    """Tỷ lệ tháng lịch có lợi suất > 0 (monthly_returns)."""
    m = monthly_returns(nav)
    return float((m > 0).mean())


# ---------------------------------------------------------------------------
# Tổng hợp, so sánh với chuẩn
# ---------------------------------------------------------------------------


def return_summary(nav: pd.Series, ann: int = ANN) -> dict:
    """Mọi chỉ số lợi suất của một chuỗi NAV."""
    r = nav_returns(nav)
    mdd = max_drawdown(nav)
    s = nav.dropna()
    return {
        "start": s.index[0], "end": s.index[-1], "n_days": len(r), "years": len(r) / ann,
        "total_return": float(s.iloc[-1] / s.iloc[0] - 1.0),
        "cagr": cagr(nav, ann),
        "vol": ann_vol(r, ann),
        "sharpe": sharpe(r, ann),
        "sortino": sortino(r, ann),
        "max_drawdown": mdd["depth"],
        "mdd_peak": mdd["peak"], "mdd_trough": mdd["trough"], "mdd_recovery": mdd["recovery"],
        "mdd_recovery_sessions": mdd["recovery_sessions"],
        "longest_dd_sessions": mdd["longest_sessions"], "longest_dd_recovered": mdd["longest_recovered"],
        "calmar": calmar(nav, ann),
        "monthly_win_rate": monthly_win_rate(nav),
        "skew": skewness(r),
        "kurtosis": kurtosis(r),
    }


def relative_stats(nav: pd.Series, nav_bench: pd.Series, annualization: int = ANN) -> dict:
    """So sánh với chuẩn trên các ngày CẢ HAI chuỗi NAV có giá trị (chuẩn thiếu ngày → lợi suất gộp qua khoảng).

    excess_cagr = CAGR − CAGR chuẩn (cùng khoảng); active_mean_ann = TB lợi suất chủ động ngày × ann;
    tracking_error = std lợi suất chủ động ngày (ddof 1) × √ann; info_ratio = active_mean_ann / tracking_error.
    """
    both = nav.notna() & nav_bench.reindex(nav.index).notna()
    a, b = nav[both], nav_bench.reindex(nav.index)[both]
    ra, rb = nav_returns(a), nav_returns(b)
    active = ra - rb
    years = len(active) / annualization
    te = float(active.std(ddof=1) * np.sqrt(annualization))
    cagr_a = (a.iloc[-1] / a.iloc[0]) ** (1.0 / years) - 1.0
    cagr_b = (b.iloc[-1] / b.iloc[0]) ** (1.0 / years) - 1.0
    act = float(active.mean() * annualization)
    return {"excess_cagr": float(cagr_a - cagr_b), "active_mean_ann": act, "tracking_error": te,
            "info_ratio": act / te if te > 0 else np.nan, "n_days": len(active)}


# ---------------------------------------------------------------------------
# Deflated Sharpe Ratio
# ---------------------------------------------------------------------------


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """SR₀ = √V · [(1 − γ) Φ⁻¹(1 − 1/N) + γ Φ⁻¹(1 − 1/(N e))]: Sharpe lớn nhất kỳ vọng trong N lần thử khi mọi
    lần thử có SR thật = 0. N = 1 → 0."""
    n = int(n_trials)
    if n < 1:
        raise ValueError(f"Số lần thử phải ≥ 1, nhận {n_trials}.")
    if var_sr < 0:
        raise ValueError(f"Phương sai phải ≥ 0, nhận {var_sr}.")
    if n == 1:
        return 0.0
    g = np.euler_gamma
    z = (1 - g) * stats.norm.ppf(1 - 1 / n) + g * stats.norm.ppf(1 - 1 / (n * np.e))
    return float(np.sqrt(var_sr) * z)


def probabilistic_sharpe(sr: float, sr_ref: float, n_obs: int, skew: float, kurt: float) -> float:
    """PSR = Φ( (SR̂ − SR_ref) √(T − 1) / √(1 − γ₃ SR̂ + (γ₄ − 1)/4 SR̂²) ); SR theo kỳ (chưa năm hóa), γ₄ không trừ 3."""
    denom = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if not denom > 0:
        raise ValueError(f"Mẫu số PSR không dương: {denom}.")
    return float(stats.norm.cdf((sr - sr_ref) * np.sqrt(n_obs - 1) / np.sqrt(denom)))


def deflated_sharpe(r: pd.Series, n_trials: int, ann: int = ANN) -> dict:
    """DSR của chuỗi lợi suất ngày r với N = n_trials; V = 1/(T − 1) (phương sai SR̂ dưới H0)."""
    x = r.dropna()
    t = len(x)
    if t < 3:
        raise ValueError("Cần ít nhất 3 lợi suất.")
    sr = float(x.mean() / x.std(ddof=1))
    sk, ku = skewness(x), kurtosis(x)
    var_sr = 1.0 / (t - 1)
    sr0 = expected_max_sharpe(n_trials, var_sr)
    return {
        "n_trials": int(n_trials), "n_obs": t, "skew": sk, "kurtosis": ku,
        "sr_daily": sr, "sr_ann": sr * np.sqrt(ann),
        "sr0_daily": sr0, "sr0_ann": sr0 * np.sqrt(ann),
        "psr0": probabilistic_sharpe(sr, 0.0, t, sk, ku),
        "dsr": probabilistic_sharpe(sr, sr0, t, sk, ku),
    }


# ---------------------------------------------------------------------------
# Đếm số lần thử từ logs/experiments.csv
# ---------------------------------------------------------------------------

# Quy tắc (người dùng chốt 2026-12-05): mỗi CẤU HÌNH đã xem hiệu quả trong mẫu tính 1 lần, khử trùng.
#   Cấu hình danh mục = (universe, method, vol_target); tín hiệu ở m2 = ("signal", tên tín hiệu).
#   "signals": khóa metrics là tên tín hiệu; "m4": "<universe>_<method>"; "m5": "<universe>_<method>_<base|vol_target>";
#   "m6": khóa = tên chiến lược, cấu hình đọc từ params["backtest"]["strategies"]; "ignore": không phải lần thử.
TRIAL_RULES = {
    "m2_signal_ic": "signals",
    "m3_risk_model": "ignore",          # mô hình rủi ro, không phải chiến lược
    "m4_portfolio": "m4",
    "m5_risk_control": "m5",
    "m6_backtest": "m6",
    "m7a_metrics_dsr": "ignore",        # phân tích 7a: cùng cấu hình, không phải ứng viên mới
    "m7a_cost_sensitivity": "ignore",
    "m7a_survivorship": "ignore",
    "m7a_tearsheet": "ignore",
    "m7b_oos": "ignore",                # chạy ngoài mẫu 1 lần các chiến lược đã khai báo, không phải lần thử mới
    "m7b_explain": "ignore",            # phân tích mô tả sau OOS, không phải chiến lược
    "m7c_bootstrap": "ignore",          # bootstrap trên lợi suất đã có, không phải lần thử mới
    "m7c_allocation": "ignore",         # bảng phân bổ mô tả
}
TRIAL_SIGNALS = ("momentum", "low_vol")
_UNIVERSES = ("core", "momentum")
_METHODS = ("equal_weight", "inverse_vol", "erc", "hrp")


def _portfolio_key(key: str) -> tuple[str, str] | None:
    """'<universe>_<method>' → (universe, method); khóa khác (VN30INDEX, n_…) → None."""
    for u in _UNIVERSES:
        for m in _METHODS:
            if key == f"{u}_{m}":
                return u, m
    return None


def count_trials(log: pd.DataFrame) -> dict:
    """Số lần thử N từ bảng logs/experiments.csv theo TRIAL_RULES. Experiment lạ → ValueError (không tự đoán).

    Trả {"n_trials": N, "trials": danh sách cấu hình đã sắp, "by_experiment": {experiment: số cấu hình MỚI}}.
    """
    trials: set = set()
    by_exp: dict = {}
    for row in log.itertuples(index=False):
        rule = TRIAL_RULES.get(row.experiment)
        if rule is None:
            raise ValueError(f"Experiment {row.experiment!r} chưa có quy tắc đếm trong TRIAL_RULES.")
        if rule == "ignore":
            continue
        metrics = json.loads(row.metrics)
        found = set()
        if rule == "signals":
            found = {("signal", s) for s in TRIAL_SIGNALS if s in metrics}
        elif rule == "m4":
            found = {(*pk, False) for k in metrics if (pk := _portfolio_key(k))}
        elif rule == "m5":
            for k in metrics:
                for suffix, vt in (("_vol_target", True), ("_base", False)):
                    if k.endswith(suffix) and (pk := _portfolio_key(k[: -len(suffix)])):
                        found.add((*pk, vt))
        elif rule == "m6":
            strategies = json.loads(row.params)["backtest"]["strategies"]
            found = {(s["universe"], s["method"], bool(s["vol_target"])) for k, s in strategies.items() if k in metrics}
        if not found:
            raise ValueError(f"Dòng {row.experiment} ({row.timestamp}) không có cấu hình nào theo quy tắc {rule!r}.")
        new = found - trials
        by_exp[row.experiment] = by_exp.get(row.experiment, 0) + len(new)
        trials |= found
    return {"n_trials": len(trials), "trials": sorted(trials, key=str), "by_experiment": by_exp}


# ---------------------------------------------------------------------------
# Bootstrap khối (mốc 7c)
# ---------------------------------------------------------------------------


def circular_block_indices(n: int, block: int, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    """Chỉ số bootstrap khối vòng (circular block bootstrap, Politis & Romano 1992): mỗi mẫu ghép ⌈n/block⌉ khối
    độ dài `block` bắt đầu tại vị trí ngẫu nhiên đều trên 0 … n−1, quay vòng về đầu chuỗi, cắt còn n phần tử.
    Trả mảng (n_boot, n)."""
    if n < 2 or not 1 <= block <= n or n_boot < 1:
        raise ValueError(f"Cần n ≥ 2, 1 ≤ block ≤ n, n_boot ≥ 1; nhận n={n}, block={block}, n_boot={n_boot}.")
    n_blocks = -(-n // block)
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    return idx.reshape(n_boot, -1)[:, :n]


def _cagr_sharpe(r: np.ndarray, ann: int) -> tuple[np.ndarray, np.ndarray]:
    """CAGR và Sharpe năm hóa theo trục cuối của mảng lợi suất ngày (std ddof 1; std = 0 → Sharpe NaN)."""
    n = r.shape[-1]
    growth = np.prod(1.0 + r, axis=-1)
    cagr_ = growth ** (ann / n) - 1.0
    sd = r.std(axis=-1, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sr = np.where(sd > 0, r.mean(axis=-1) / sd * np.sqrt(ann), np.nan)
    return cagr_, sr


def block_bootstrap(returns_df: pd.DataFrame, block: int, n_boot: int, seed: int, pairs=(), level: float = 0.90,
                    ann: int = ANN) -> pd.DataFrame:
    """Khoảng tin cậy bootstrap khối vòng cho CAGR và Sharpe của từng cột lợi suất ngày, và cho chênh lệch Sharpe
    của các cặp (x, y) trong `pairs` (x − y). MỌI cột dùng chung một bộ chỉ số khối (giữ tương quan chéo).

    returns_df: lợi suất ngày, không NaN. Khoảng theo phân vị ((1−level)/2, (1+level)/2).
    Trả bảng: item, metric (cagr | sharpe | sharpe_diff), point (trên chuỗi gốc), lo, hi, median, prob_gt_0, n_obs.
    """
    if returns_df.isna().any().any():
        raise ValueError("returns_df có NaN.")
    if not 0 < level < 1:
        raise ValueError(f"level phải trong (0, 1), nhận {level}.")
    r = returns_df.to_numpy(dtype="float64").T                  # (k, n)
    idx = circular_block_indices(r.shape[1], block, n_boot, np.random.default_rng(seed))
    sample = r[:, idx]                                             # (k, n_boot, n)
    cagr_b, sr_b = _cagr_sharpe(sample, ann)
    cagr_0, sr_0 = _cagr_sharpe(r, ann)
    q = [(1 - level) / 2, (1 + level) / 2]
    cols = list(returns_df.columns)
    rows = []

    def add(item, metric, point, dist):
        d = dist[~np.isnan(dist)]
        lo, hi = (np.quantile(d, q) if len(d) else (np.nan, np.nan))
        rows.append({"item": item, "metric": metric, "point": float(point), "lo": float(lo), "hi": float(hi),
                     "median": float(np.median(d)) if len(d) else np.nan,
                     "prob_gt_0": float((d > 0).mean()) if len(d) else np.nan, "n_obs": r.shape[1]})

    for i, c in enumerate(cols):
        add(c, "cagr", cagr_0[i], cagr_b[i])
        add(c, "sharpe", sr_0[i], sr_b[i])
    for x, y in pairs:
        i, j = cols.index(x), cols.index(y)
        add(f"{x}-{y}", "sharpe_diff", sr_0[i] - sr_0[j], sr_b[i] - sr_b[j])
    return pd.DataFrame(rows)
