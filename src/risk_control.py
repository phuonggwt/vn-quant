"""Tầng 5: kiểm soát rủi ro — nhắm mục tiêu biến động, VaR / ES 1 ngày, kiểm định backtest VaR.

Quy ước (giống mốc 3/4): tỷ trọng tầng 4 w (long-only, tổng = 1) tính tại phiên cuối tháng t. Tại t, chỉ dùng
lợi suất ngày ≤ t (data.returns()):
  - vol dự báo σ_p = √(wᵀ Σ_EWMA w), Σ_EWMA năm hóa của mốc 3 (quyết định mốc 3: tầng 5 đo rủi ro bằng EWMA);
  - exposure e = min(max_exposure, target_vol / σ_p); tỷ trọng cuối = e·w; tiền mặt 1 − e, lợi suất cash_return
    (= 0, giả định thận trọng);
  - VaR / ES 1 ngày: (a) lịch sử trên `var_window` lợi suất danh mục mô phỏng với tỷ trọng hiện tại;
    (b) Gauss μ = 0 từ Σ_EWMA ngày.
VaR, ES là tỷ lệ LỖ (số dương = lỗ) trên giá trị danh mục, gồm cả phần tiền mặt.
Tham số cố định trong config/risk_control.yaml (λ, min_obs, annualization ở config/risk.yaml), không tối ưu.
"""

import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.special import xlogy
from scipy.stats import chi2, norm

from src.evaluation import forecast_vol, forward_month_daily_returns, forward_month_returns
from src.risk_model import ewma_cov, window_returns

DEFAULT_RISK_CONTROL_CONFIG = Path(__file__).resolve().parents[1] / "config" / "risk_control.yaml"
_SUM_TOL = 1e-9


def load_risk_control_config(path=None) -> dict:
    """Đọc tham số kiểm soát rủi ro (mặc định config/risk_control.yaml)."""
    path = DEFAULT_RISK_CONTROL_CONFIG if path is None else Path(path)
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def check_cash_return(cash_return: float) -> float:
    """Phiên bản 1 chỉ hỗ trợ tiền mặt lợi suất 0 (giả định thận trọng); khác 0 cần quy đổi ngày/tháng → lỗi."""
    if cash_return != 0:
        raise NotImplementedError(f"Chỉ hỗ trợ cash_return = 0, nhận {cash_return}.")
    return 0.0


def level_label(level: float) -> str:
    """Nhãn mức tin cậy cho tên cột: 0.95 → '95', 0.99 → '99', 0.975 → '97.5'."""
    return f"{100 * level:g}"


# ---------------------------------------------------------------------------
# Nhắm mục tiêu biến động
# ---------------------------------------------------------------------------


def _check_weights(w: pd.Series) -> pd.Series:
    """w long-only, tổng = 1; trả các mã có tỷ trọng > 0."""
    if w.isna().any() or (w < 0).any():
        raise ValueError("Tỷ trọng phải không âm và không NaN.")
    if abs(float(w.sum()) - 1.0) > _SUM_TOL:
        raise ValueError(f"Tổng tỷ trọng tầng 4 phải bằng 1, nhận {float(w.sum())}.")
    return w[w > 0]


def vol_target_exposure(sigma: pd.DataFrame, w: pd.Series, target_vol: float, max_exposure: float) -> dict:
    """Exposure nhắm vol mục tiêu cho tỷ trọng w (tổng = 1) trên Σ năm hóa.

    forecast_vol = √(wᵀΣw) (chỉ các mã w > 0, căn theo nhãn); exposure = min(max_exposure, target_vol / forecast_vol);
    weights = exposure·w (cùng index với w); cash = 1 − exposure. Tổng weights + cash = 1.
    """
    if not (target_vol > 0 and max_exposure > 0):
        raise ValueError("target_vol và max_exposure phải dương.")
    held = _check_weights(w)
    missing = held.index.difference(sigma.index)
    if len(missing):
        raise ValueError(f"Σ thiếu mã có tỷ trọng: {list(missing)}")
    vol = forecast_vol(sigma.loc[held.index, held.index], held)
    if not vol > 0:
        raise ValueError(f"Vol dự báo không dương: {vol}.")
    exposure = min(float(max_exposure), float(target_vol) / vol)
    return {"forecast_vol": vol, "exposure": exposure, "weights": w * exposure, "cash": 1.0 - exposure}


# ---------------------------------------------------------------------------
# VaR / ES 1 ngày
# ---------------------------------------------------------------------------


def historical_var_es(port_returns, level: float) -> tuple[float, float]:
    """VaR / ES lịch sử theo thống kê thứ tự, không nội suy.

    Lỗ L = −r xếp giảm dần, k = ⌈n(1 − level)⌉ (tối thiểu 1): VaR = lỗ lớn thứ k, ES = TB k lỗ lớn nhất.
    Trả (VaR, ES), số dương = lỗ.
    """
    r = np.asarray(port_returns, dtype="float64")
    if r.ndim != 1 or len(r) == 0 or np.isnan(r).any():
        raise ValueError("port_returns phải là chuỗi 1 chiều, không rỗng, không NaN.")
    if not (0 < level < 1):
        raise ValueError(f"level phải trong (0, 1), nhận {level}.")
    n = len(r)
    k = max(1, math.ceil(round(n * (1.0 - level), 9)))  # round: tránh 20·0,05 = 1,0000000000000009 → 2
    losses = np.sort(-r)[::-1]
    return float(losses[k - 1]), float(losses[:k].mean())


def gaussian_var_es(sigma_daily: float, level: float) -> tuple[float, float]:
    """VaR / ES Gauss với μ = 0: VaR = z·σ, ES = σ·φ(z)/(1 − level), z = Φ⁻¹(level). Trả (VaR, ES)."""
    if not (0 < level < 1):
        raise ValueError(f"level phải trong (0, 1), nhận {level}.")
    if not sigma_daily >= 0:
        raise ValueError(f"σ ngày phải không âm, nhận {sigma_daily}.")
    z = norm.ppf(level)
    return float(z * sigma_daily), float(sigma_daily * norm.pdf(z) / (1.0 - level))


def portfolio_var_es(daily_returns: pd.DataFrame, t, weights: pd.Series, var_window: int, min_obs: int,
                     lam: float, levels) -> dict:
    """VaR / ES 1 ngày của danh mục `weights` (có thể < 1 khi có tiền mặt lợi suất 0) tại ngày t.

    Chỉ đọc lợi suất ≤ t: cửa sổ `var_window` phiên của các mã có tỷ trọng > 0 (risk_model.window_returns).
    Mã có tỷ trọng nhưng < min_obs lợi suất hợp lệ → lỗi (không bỏ qua).
      (a) lịch sử: r_p = Σ w_i r_i trên từng phiên của cửa sổ, ô thiếu → 0, lợi suất thô (không trừ TB);
      (b) Gauss: σ_p = √(wᵀ Σ_EWMA w), Σ_EWMA ngày = risk_model.ewma_cov(cửa sổ, λ) (chưa năm hóa).
    Trả dict: n_obs, sigma_daily, var_hist_{L}, es_hist_{L}, var_gauss_{L}, es_gauss_{L} với L = level_label.
    """
    if (weights < 0).any() or weights.isna().any():
        raise ValueError("Tỷ trọng phải không âm và không NaN.")
    held = weights[weights > 0]
    if held.empty:
        raise ValueError("Danh mục không có mã nào có tỷ trọng > 0.")
    X, excluded = window_returns(daily_returns, t, list(held.index), var_window, min_obs)
    if len(excluded):
        raise ValueError(f"Ngày {pd.Timestamp(t).date()}: mã có tỷ trọng nhưng thiếu lợi suất "
                         f"(< {min_obs}): {excluded.to_dict()}")
    w = held.reindex(X.columns).to_numpy(dtype="float64")
    r_p = X.fillna(0.0).to_numpy(dtype="float64") @ w
    sigma = ewma_cov(X, lam).to_numpy()
    sd = float(np.sqrt(w @ sigma @ w))
    out = {"n_obs": len(X), "sigma_daily": sd}
    for level in levels:
        lab = level_label(level)
        out[f"var_hist_{lab}"], out[f"es_hist_{lab}"] = historical_var_es(r_p, level)
        out[f"var_gauss_{lab}"], out[f"es_gauss_{lab}"] = gaussian_var_es(sd, level)
    return out


# ---------------------------------------------------------------------------
# Kiểm định backtest VaR
# ---------------------------------------------------------------------------


def kupiec_pof(n_exceed: int, n_obs: int, p: float) -> dict:
    """Kiểm định tỷ lệ vượt (Kupiec 1995, proportion of failures).

    LR = −2 [ (n−x) ln(1−p) + x ln p − (n−x) ln(1−x/n) − x ln(x/n) ] ~ χ²(1), quy ước 0·ln 0 = 0.
    """
    x, n = int(n_exceed), int(n_obs)
    if not (0 <= x <= n and n > 0):
        raise ValueError(f"Cần 0 ≤ n_exceed ≤ n_obs, n_obs > 0; nhận {x}, {n}.")
    if not (0 < p < 1):
        raise ValueError(f"p phải trong (0, 1), nhận {p}.")
    pi = x / n
    ll0 = xlogy(n - x, 1 - p) + xlogy(x, p)
    ll1 = xlogy(n - x, 1 - pi) + xlogy(x, pi)
    lr = max(0.0, float(-2.0 * (ll0 - ll1)))
    return {"n_obs": n, "n_exceed": x, "rate": pi, "expected": p, "lr": lr, "p_value": float(chi2.sf(lr, 1))}


def christoffersen_independence(exceed) -> dict:
    """Kiểm định độc lập (Christoffersen 1998) trên chuỗi vượt 0/1 theo thứ tự thời gian.

    n_ij = số lần chuyển trạng thái i → j; π01 = n01/(n00+n01), π11 = n11/(n10+n11), π = (n01+n11)/(tổng).
    LR_ind = −2 [ ln L(π) − ln L(π01, π11) ] ~ χ²(1), quy ước 0·ln 0 = 0.
    """
    e = np.asarray(exceed, dtype=bool)
    if e.ndim != 1 or len(e) < 2:
        raise ValueError("Cần chuỗi vượt 1 chiều có ít nhất 2 phần tử.")
    prev, cur = e[:-1], e[1:]
    n00 = int((~prev & ~cur).sum())
    n01 = int((~prev & cur).sum())
    n10 = int((prev & ~cur).sum())
    n11 = int((prev & cur).sum())
    pi01 = n01 / (n00 + n01) if n00 + n01 else 0.0
    pi11 = n11 / (n10 + n11) if n10 + n11 else 0.0
    pi = (n01 + n11) / (n00 + n01 + n10 + n11)
    ll0 = xlogy(n00 + n10, 1 - pi) + xlogy(n01 + n11, pi)
    ll1 = xlogy(n00, 1 - pi01) + xlogy(n01, pi01) + xlogy(n10, 1 - pi11) + xlogy(n11, pi11)
    lr = max(0.0, float(-2.0 * (ll0 - ll1)))
    return {"n00": n00, "n01": n01, "n10": n10, "n11": n11, "lr": lr, "p_value": float(chi2.sf(lr, 1))}


def var_backtest(port_returns, var, level: float) -> dict:
    """Backtest VaR: vượt khi r < −VaR. Trả tỷ lệ vượt, Kupiec (pof), Christoffersen (ind) và
    coverage có điều kiện LR_cc = LR_pof + LR_ind ~ χ²(2)."""
    r = np.asarray(port_returns, dtype="float64")
    v = np.asarray(var, dtype="float64")
    if r.shape != v.shape or np.isnan(r).any() or np.isnan(v).any():
        raise ValueError("port_returns và var phải cùng độ dài, không NaN.")
    exceed = r < -v
    pof = kupiec_pof(int(exceed.sum()), len(r), 1.0 - level)
    ind = christoffersen_independence(exceed)
    lr_cc = pof["lr"] + ind["lr"]
    return {
        "n_obs": pof["n_obs"], "n_exceed": pof["n_exceed"], "rate": pof["rate"], "expected": pof["expected"],
        "lr_pof": pof["lr"], "p_pof": pof["p_value"],
        "n11": ind["n11"], "lr_ind": ind["lr"], "p_ind": ind["p_value"],
        "lr_cc": lr_cc, "p_cc": float(chi2.sf(lr_cc, 2)),
    }


# ---------------------------------------------------------------------------
# Áp theo tháng và backtest theo ngày
# ---------------------------------------------------------------------------


def monthly_risk_control(daily_returns: pd.DataFrame, weights: pd.DataFrame, sigmas: dict, risk_cfg: dict,
                         rc_cfg: dict, vol_target: bool = True) -> dict:
    """Áp tầng 5 tại mỗi ngày của `weights` (tỷ trọng tầng 4, ngày × mã, mỗi hàng tổng = 1).

    sigmas: {ngày: Σ EWMA năm hóa} (risk_model.monthly_cov, method ewma) chứa mọi mã có tỷ trọng.
    vol_target = False → exposure = 1 (biến thể so sánh), vẫn tính vol dự báo và VaR / ES.
    Chỉ dùng thông tin ≤ t: Σ tại t và lợi suất ≤ t.
    Trả {"table": DataFrame theo ngày (forecast_vol, exposure, cash, n_names, + cột của portfolio_var_es của
    tỷ trọng cuối), "weights": DataFrame tỷ trọng cuối = exposure·w}.
    """
    rows, final = {}, {}
    for t in weights.index:
        w = weights.loc[t]
        res = vol_target_exposure(sigmas[t], w, rc_cfg["target_vol"], rc_cfg["max_exposure"])
        if not vol_target:
            res = {**res, "exposure": 1.0, "weights": w.copy(), "cash": 0.0}
        risk = portfolio_var_es(daily_returns, t, res["weights"], rc_cfg["var_window"], risk_cfg["min_obs"],
                                risk_cfg["ewma_lambda"], rc_cfg["var_levels"])
        rows[t] = {"forecast_vol": res["forecast_vol"], "exposure": res["exposure"], "cash": res["cash"],
                   "n_names": int((w > 0).sum()), **risk}
        final[t] = res["weights"]
    table = pd.DataFrame.from_dict(rows, orient="index")
    table.index = pd.DatetimeIndex(table.index, name="date")
    out_w = pd.DataFrame(final).T.reindex(index=weights.index, columns=weights.columns)
    return {"table": table, "weights": out_w}


def daily_var_backtest(daily_returns: pd.DataFrame, weights: pd.DataFrame, risk_cfg: dict, rc_cfg: dict) -> pd.DataFrame:
    """VaR cuốn chiếu hằng ngày cho tỷ trọng cố định trong tháng.

    weights: tỷ trọng cuối (đã nhân exposure) tại các ngày cuối tháng t. Với mỗi phiên d trong kỳ nắm giữ
    (phiên thứ 2 … cuối tháng sau, evaluation.forward_month_daily_returns), VaR / ES tính bằng portfolio_var_es
    tại phiên liền trước d (chỉ thông tin < d), so với lợi suất danh mục r_p(d) = Σ w_i r_i(d) (ô thiếu → 0,
    tiền mặt lợi suất cash_return). Tỷ trọng không trôi trong tháng.
    Trả bảng: index = d, cột signal_date, port_return, các cột VaR / ES, exceed_{hist|gauss}_{L}.
    """
    cal = daily_returns.index
    cash_ret = check_cash_return(rc_cfg["cash_return"])
    rows = []
    for t in weights.index:
        w = weights.loc[t]
        held = w[w > 0]
        cash = 1.0 - float(w.sum())
        for d in forward_month_daily_returns(daily_returns, t).index:
            prev = cal[cal.get_loc(d) - 1]
            risk = portfolio_var_es(daily_returns, prev, held, rc_cfg["var_window"], risk_cfg["min_obs"],
                                    risk_cfg["ewma_lambda"], rc_cfg["var_levels"])
            r_d = daily_returns.loc[d, held.index].fillna(0.0).to_numpy(dtype="float64")
            rp = float(r_d @ held.to_numpy(dtype="float64")) + cash * cash_ret
            row = {"date": d, "signal_date": t, "port_return": rp, **risk}
            for level in rc_cfg["var_levels"]:
                lab = level_label(level)
                for kind in ("hist", "gauss"):
                    row[f"exceed_{kind}_{lab}"] = rp < -risk[f"var_{kind}_{lab}"]
            rows.append(row)
    return pd.DataFrame(rows).set_index("date")


def monthly_gross_returns(close_adj: pd.DataFrame, weights: pd.DataFrame, cash_return: float) -> pd.Series:
    """Lợi suất tháng GỘP (chưa phí, chưa luật VN) của tỷ trọng cuối: Σ w_i R_i + (1 − Σw)·cash_return.

    R_i = evaluation.forward_month_returns (close phiên đầu → close phiên cuối tháng sau); R NaN → 0; tháng sau
    không có lợi suất nào → NaN. CHƯA PHẢI KẾT QUẢ BACKTEST.
    """
    cash_return = check_cash_return(cash_return)
    fwd = forward_month_returns(close_adj.reindex(columns=weights.columns), weights.index)
    out = {}
    for t in weights.index:
        w = weights.loc[t]
        held = w[w > 0]
        r = fwd.loc[t].reindex(held.index)
        cash = 1.0 - float(w.sum())
        out[t] = float((held * r.fillna(0.0)).sum()) + cash * cash_return if r.notna().any() else np.nan
    return pd.Series(out, name="gross_return").rename_axis("date")
