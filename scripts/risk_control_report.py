"""Báo cáo kiểm soát rủi ro mốc 5 (vol targeting, VaR / ES) — CHỈ giai đoạn trong mẫu 2021-02-01 → 2024-12-31.

Chạy: python scripts/risk_control_report.py   (cần data/processed/ từ scripts/build_processed.py)
Ghi: reports/risk_control.md, reports/risk_control/monthly.csv, reports/risk_control/daily_var.csv,
     reports/risk_control/var_tests.csv và thêm một dòng vào logs/experiments.csv.

Niêm phong ngoài mẫu: bars bị cắt ở 2024-12-31 NGAY sau khi đọc, trước mọi tính toán. Tỷ trọng tầng 4 (mốc 4) tại
cuối tháng t (01/2021 → 11/2024), tầng 5 áp tại t, nắm giữ tháng sau (02/2021 → 12/2024).
2 danh mục đại diện (config/risk_control.yaml): core · chia đều (cơ sở) và momentum · ERC (ứng viên), mỗi cái có
và không có vol targeting. Lợi suất gộp CHƯA tính phí, CHƯA áp luật giao dịch VN: không phải kết quả backtest.
"""

import csv
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.config import load_market_config  # noqa: E402
from src.data import returns, to_wide, universe  # noqa: E402
from src.evaluation import forward_month_daily_returns, realized_portfolio_vol  # noqa: E402
from src.loaders import PROCESSED_DIR, load_processed  # noqa: E402
from src.portfolio import load_portfolio_config, monthly_portfolios  # noqa: E402
from src.risk_control import (  # noqa: E402
    daily_var_backtest,
    level_label,
    load_risk_control_config,
    monthly_gross_returns,
    monthly_risk_control,
    var_backtest,
)
from src.risk_model import load_risk_config, monthly_cov  # noqa: E402
from src.signals import load_signal_config, month_end_dates  # noqa: E402

IN_SAMPLE = (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))
REPORT_PATH = ROOT / "reports" / "risk_control.md"
DETAIL_DIR = ROOT / "reports" / "risk_control"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
EXPERIMENT = "m5_risk_control"
UNIVERSE_LABELS = {"core": "Core", "momentum": "Momentum"}
METHOD_LABELS = {"equal_weight": "chia đều", "inverse_vol": "nghịch đảo vol", "erc": "ERC", "hrp": "HRP"}
VARIANTS = {"base": "không nhắm vol", "vol_target": "nhắm vol 15%"}
KIND_LABELS = {"hist": "Lịch sử", "gauss": "Gauss (EWMA)"}
GROSS_WARNING = "CHƯA PHẢI KẾT QUẢ BACKTEST — chưa phí, chưa thuế, chưa luật giao dịch VN; số chính thức ở mốc 6."


def git_state() -> tuple[str, bool]:
    def run(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    return run("rev-parse", "--short", "HEAD"), bool(run("status", "--porcelain"))


def append_log(row: dict) -> None:
    """Thêm một dòng vào logs/experiments.csv; tạo file kèm header nếu chưa có, header khác → dừng."""
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    new = not LOG_PATH.exists() or LOG_PATH.stat().st_size == 0
    if not new:
        with LOG_PATH.open(encoding="utf-8", newline="") as f:
            header = next(csv.reader(f))
        if header != LOG_COLUMNS:
            raise ValueError(f"Header {LOG_PATH} khác {LOG_COLUMNS}: {header}")
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)


def pct(x, digits=2) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=3) -> str:
    return "—" if pd.isna(x) else f"{x:.{digits}f}"


def _clean(d: dict) -> dict:
    """Số numpy → float Python, làm tròn, NaN → None (để ghi JSON)."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out[str(k)] = _clean(v)
        elif v is None or (isinstance(v, float) and np.isnan(v)):
            out[k] = None
        elif isinstance(v, (bool, np.bool_)):
            out[k] = bool(v)
        elif isinstance(v, (int, np.integer)):
            out[k] = int(v)
        else:
            out[k] = float(f"{float(v):.6g}")
    return out


def gross_summary(r: pd.Series) -> dict:
    """Tóm tắt chuỗi lợi suất tháng gộp (bỏ NaN): TB, độ lệch chuẩn, vol năm hóa (× √12), tích lũy, min, max."""
    x = r.dropna()
    return {
        "mean": x.mean(),
        "std": x.std(ddof=1),
        "vol_ann": x.std(ddof=1) * np.sqrt(12),
        "cumulative": float((1 + x).prod() - 1),
        "min": x.min(),
        "max": x.max(),
        "n": len(x),
    }


def main() -> None:
    ccfg = load_risk_control_config()
    pcfg = load_portfolio_config()
    scfg = load_signal_config()
    rcfg = load_risk_config()
    mcfg = load_market_config()
    if ccfg["risk_method"] != "ewma":
        raise ValueError("Mốc 3 đã chọn EWMA cho tầng 5; config/risk_control.yaml khác.")
    target = ccfg["target_vol"]
    levels = ccfg["var_levels"]
    ann = rcfg["annualization"]
    t = load_processed(["bars", "index_membership"], PROCESSED_DIR)

    # --- Niêm phong: cắt dữ liệu ngay khi đọc --------------------------------------------------------
    bars = t["bars"][t["bars"]["date"] <= IN_SAMPLE[1]].reset_index(drop=True)
    close_adj = to_wide(bars, mcfg)["close_adj"]
    cal = close_adj.index
    if cal[-1].to_period("M") != IN_SAMPLE[1].to_period("M"):
        raise ValueError(f"Phiên cuối dữ liệu sau khi cắt là {cal[-1].date()}, không thuộc tháng 12/2024.")
    if scfg["universe_index"] != rcfg["universe_index"]:
        raise ValueError("Rổ của tín hiệu và của Σ khác nhau.")

    ends = month_end_dates(cal)
    first_month, last_month = IN_SAMPLE[0].to_period("M"), IN_SAMPLE[1].to_period("M")
    fwd_month = ends.to_period("M") + 1
    dates = ends[(fwd_month >= first_month) & (fwd_month <= last_month)]
    univ = universe(t["index_membership"], dates, rcfg["universe_index"])
    close_vn30 = close_adj.reindex(columns=univ.columns)
    daily = returns(close_vn30)

    # --- Tầng 4 (mốc 4) và Σ EWMA (mốc 3) ------------------------------------------------------------
    port = monthly_portfolios(close_vn30, univ, scfg, rcfg, pcfg)
    covs = monthly_cov(close_vn30, univ, rcfg, methods=("ewma",))["ewma"]
    sigmas = {d: covs[d]["sigma"] for d in dates}
    portfolios = [(u, m) for u, m in ccfg["evaluation"]["portfolios"]]

    monthly_rows, daily_rows, test_rows = [], [], []
    vol_sum, var_sum, gsum = {}, {}, {}
    flags_by_port = {}
    for u, m in portfolios:
        key = f"{u}_{m}"
        w4 = port["weights"][(u, m)]
        for variant in VARIANTS:
            res = monthly_risk_control(daily, w4, sigmas, rcfg, ccfg, vol_target=(variant == "vol_target"))
            tab, fw = res["table"], res["weights"]
            if not np.allclose(fw.sum(axis=1) + tab["cash"], 1.0, atol=1e-12) or (fw < 0).any().any():
                raise ValueError(f"{key}/{variant}: tỷ trọng + tiền mặt ≠ 1 hoặc tỷ trọng âm.")
            if (tab["exposure"] > ccfg["max_exposure"]).any():
                raise ValueError(f"{key}/{variant}: exposure vượt max_exposure.")
            realized = pd.Series({d: realized_portfolio_vol(forward_month_daily_returns(daily, d), fw.loc[d], ann)
                                  for d in dates})
            gross = monthly_gross_returns(close_vn30, fw, ccfg["cash_return"])
            tab = tab.assign(realized_vol=realized, gross_return=gross,
                             target_forecast_vol=tab["exposure"] * tab["forecast_vol"])
            out = tab.reset_index()
            out.insert(1, "hold_month", out["date"].dt.to_period("M") + 1)
            out.insert(2, "portfolio", key)
            out.insert(3, "variant", variant)
            monthly_rows.append(out)

            dev = tab["realized_vol"] - target
            vol_sum[(key, variant)] = {
                "exposure_mean": tab["exposure"].mean(),
                "exposure_min": tab["exposure"].min(),
                "exposure_max": tab["exposure"].max(),
                "months_full_exposure": int((tab["exposure"] >= ccfg["max_exposure"]).sum()),
                "forecast_vol_mean": tab["target_forecast_vol"].mean(),
                "realized_vol_mean": tab["realized_vol"].mean(),
                "realized_vol_std": tab["realized_vol"].std(ddof=1),
                "dev_mean": dev.mean(),
                "dev_rmse": float(np.sqrt((dev**2).mean())),
                "months_above_target": int((tab["realized_vol"] > target).sum()),
                "bias_ratio_mean": (tab["realized_vol"] / tab["target_forecast_vol"]).mean(),
                "n": int(tab["realized_vol"].notna().sum()),
            }
            gsum[(key, variant)] = gross_summary(gross)

            bt = daily_var_backtest(daily, fw, rcfg, ccfg)
            flags = [c for c in bt.columns if c.startswith("exceed_")]
            flags_by_port.setdefault(key, {})[variant] = bt[flags]
            dout = bt.reset_index()
            dout.insert(1, "portfolio", key)
            dout.insert(2, "variant", variant)
            daily_rows.append(dout)
            for kind in KIND_LABELS:
                for lvl in levels:
                    lab = level_label(lvl)
                    s = var_backtest(bt["port_return"], bt[f"var_{kind}_{lab}"], lvl)
                    s.update({
                        "var_month_end_mean": tab[f"var_{kind}_{lab}"].mean(),
                        "es_month_end_mean": tab[f"es_{kind}_{lab}"].mean(),
                        "var_daily_mean": bt[f"var_{kind}_{lab}"].mean(),
                        "loss_when_exceed_mean": float(-bt.loc[bt[f"exceed_{kind}_{lab}"], "port_return"].mean())
                        if bt[f"exceed_{kind}_{lab}"].any() else np.nan,
                    })
                    var_sum[(key, variant, kind, lab)] = s
                    test_rows.append({"portfolio": key, "variant": variant, "method": kind, "level": lvl, **s})

    # Giả định A5: tiền mặt lợi suất 0 → vol targeting chỉ co giãn VaR và lợi suất → cờ vượt phải trùng hệt.
    for key, f in flags_by_port.items():
        if not f["base"].equals(f["vol_target"]):
            raise ValueError(f"{key}: cờ vượt VaR có/không vol targeting khác nhau — trái với giả định A5.")

    # --- Ghi file chi tiết ---------------------------------------------------------------------------
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    monthly = pd.concat(monthly_rows, ignore_index=True)
    monthly.to_csv(DETAIL_DIR / "monthly.csv", index=False, float_format="%.8g", date_format="%Y-%m-%d")
    daily_out = pd.concat(daily_rows, ignore_index=True)
    daily_out.to_csv(DETAIL_DIR / "daily_var.csv", index=False, float_format="%.8g", date_format="%Y-%m-%d")
    tests = pd.DataFrame(test_rows)
    tests.to_csv(DETAIL_DIR / "var_tests.csv", index=False, float_format="%.6g")

    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")
    n_days = len(daily_out) // (len(portfolios) * len(VARIANTS))

    def plabel(key):
        u, m = key.split("_", 1)
        return f"{UNIVERSE_LABELS[u]} · {METHOD_LABELS[m]}"

    keys = [f"{u}_{m}" for u, m in portfolios]

    # --- Báo cáo -------------------------------------------------------------------------------------
    lines = [
        "# Báo cáo kiểm soát rủi ro — mốc 5 (TRONG MẪU)",
        "",
        f"Tạo lúc {now} bằng `scripts/risk_control_report.py`, commit `{commit}`{' (có thay đổi chưa commit)' if dirty else ''}.",
        "",
        f"- Giai đoạn: {IN_SAMPLE[0].date()} → {IN_SAMPLE[1].date()}. Dữ liệu cắt ở {cal[-1].date()} trước mọi tính toán; "
        "ngoài mẫu (2025+) không được đọc vào phép tính.",
        f"- Ngày áp tầng 5: phiên cuối tháng, {dates[0].date()} → {dates[-1].date()} ({len(dates)} tháng); chỉ dùng "
        "thông tin ≤ ngày đó. Kỳ nắm giữ: phiên thứ 2 … cuối tháng sau (quy ước mốc 2/3/4).",
        "- Danh mục: tỷ trọng tầng 4 của mốc 4 (Σ Ledoit–Wolf, trần 10%) — Core · chia đều (cơ sở) và Momentum · ERC "
        "(ứng viên chiến lược).",
        f"- Tham số (config/risk_control.yaml, cố định): vol mục tiêu {pct(target, 0)}/năm, exposure tối đa "
        f"{num(ccfg['max_exposure'], 1)} (long-only, không đòn bẩy), VaR/ES 1 ngày ở mức "
        f"{', '.join(pct(x, 0) for x in levels)}, cửa sổ {ccfg['var_window']} phiên.",
        f"- **Tiền mặt lợi suất {pct(ccfg['cash_return'], 0)} — giả định thận trọng** (không tính lãi tiền gửi).",
        f"- Σ đo rủi ro: EWMA λ = {rcfg['ewma_lambda']} trên cửa sổ {rcfg['window']} phiên, trừ TB mẫu (quyết định "
        "mốc 3); Σ của momentum là khối con của Σ cả rổ VN30.",
        "- Exposure e = min(1, 15% / √(wᵀΣ_EWMA w)); tỷ trọng cuối = e·w, phần còn lại tiền mặt.",
        "",
        "## 1. Nhắm mục tiêu biến động",
        "",
        "Vol thực hiện tháng sau = độ lệch chuẩn lợi suất ngày của danh mục (tỷ trọng cuối cố định trong tháng, "
        f"gồm tiền mặt) × √{ann}; ô thiếu → 0. Chỉ ~20 lợi suất/tháng nên vol thực hiện từng tháng nhiễu.",
        "",
        "| Danh mục | Biến thể | Exposure TB | min | max | Tháng e = 1 | Vol dự báo TB | Vol thực hiện TB "
        "| Độ lệch chuẩn vol thực hiện | TB (thực hiện − 15%) | RMSE so với 15% | Tháng > 15% | Bias ratio TB |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        for v in VARIANTS:
            s = vol_sum[(key, v)]
            lines.append(
                f"| {plabel(key)} | {VARIANTS[v]} | {num(s['exposure_mean'])} | {num(s['exposure_min'])} "
                f"| {num(s['exposure_max'])} | {s['months_full_exposure']}/{s['n']} | {pct(s['forecast_vol_mean'])} "
                f"| {pct(s['realized_vol_mean'])} | {pct(s['realized_vol_std'])} | {pct(s['dev_mean'])} "
                f"| {pct(s['dev_rmse'])} | {s['months_above_target']}/{s['n']} | {num(s['bias_ratio_mean'])} |"
            )
    lines += [
        "",
        "Bias ratio = vol thực hiện / vol dự báo (sau exposure), TB theo tháng; lý tưởng ≈ 1 (hơi < 1 vì ~20 quan sát).",
        "",
        "## 2. Backtest VaR 1 ngày",
        "",
        "VaR cuốn chiếu hằng ngày: tỷ trọng cuối cố định từ cuối tháng t; với mỗi phiên d trong kỳ nắm giữ, VaR tính "
        "tại phiên liền trước d (chỉ thông tin < d) và so với lợi suất danh mục ngày d. Vượt khi r < −VaR.",
        "- Lịch sử: 252 lợi suất danh mục mô phỏng với tỷ trọng hiện tại (lợi suất thô, ô thiếu → 0); thống kê thứ "
        "tự k = ⌈n(1−α)⌉, không nội suy; ES = TB k lỗ lớn nhất.",
        "- Gauss: μ = 0, σ từ Σ_EWMA ngày; VaR = z_α σ, ES = σ φ(z_α)/(1−α).",
        "- Kupiec (POF): tỷ lệ vượt = kỳ vọng, χ²(1). Christoffersen (độc lập): xác suất vượt không phụ thuộc hôm "
        "trước có vượt hay không, χ²(1); coverage có điều kiện LR_cc = LR_pof + LR_ind, χ²(2). Chuỗi vượt nối các "
        "tháng theo thời gian (bỏ phiên đầu mỗi tháng).",
        f"- **Vì tiền mặt lợi suất 0, vol targeting nhân cả VaR lẫn lợi suất với cùng exposure → cờ vượt và p-value "
        f"trùng hệt biến thể không nhắm vol (đã kiểm tra trong script).** Bảng dưới chỉ ghi một lần; mức VaR/ES TB "
        f"khác nhau ở mục 3.",
        "",
        f"Số phiên kiểm định mỗi danh mục: {n_days}.",
        "",
        "| Danh mục | Cách | Mức | Số vượt | Tỷ lệ vượt | Kỳ vọng | p Kupiec | Vượt 2 ngày liền (n11) "
        "| p Christoffersen | p cc | Lỗ TB khi vượt |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        for kind in KIND_LABELS:
            for lvl in levels:
                s = var_sum[(key, "base", kind, level_label(lvl))]
                lines.append(
                    f"| {plabel(key)} | {KIND_LABELS[kind]} | {pct(lvl, 0)} | {s['n_exceed']}/{s['n_obs']} "
                    f"| {pct(s['rate'])} | {pct(s['expected'], 0)} | {num(s['p_pof'])} | {s['n11']} "
                    f"| {num(s['p_ind'])} | {num(s['p_cc'])} | {pct(s['loss_when_exceed_mean'])} |"
                )
    lines += [
        "",
        "p < 0,05: bác bỏ mô hình VaR ở mức ý nghĩa 5%. Lỗ TB khi vượt tính theo danh mục không nhắm vol.",
        "",
        "## 3. Mức VaR / ES 1 ngày (TB tại cuối tháng)",
        "",
        "| Danh mục | Biến thể | Cách | VaR 95% | ES 95% | VaR 99% | ES 99% |",
        "|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        for v in VARIANTS:
            for kind in KIND_LABELS:
                a, b = (var_sum[(key, v, kind, level_label(x))] for x in levels)
                lines.append(f"| {plabel(key)} | {VARIANTS[v]} | {KIND_LABELS[kind]} | {pct(a['var_month_end_mean'])} "
                             f"| {pct(a['es_month_end_mean'])} | {pct(b['var_month_end_mean'])} "
                             f"| {pct(b['es_month_end_mean'])} |")
    lines += [
        "",
        f"## 4. Lợi suất tháng GỘP — {GROSS_WARNING}",
        "",
        "Chỉ để kiểm tra hợp lý (dấu, cỡ). Lợi suất tháng = Σ e·w_i R_i + (1 − e)·0, R_i = close_adj phiên đầu → "
        "phiên cuối tháng sau (gồm cổ tức); ô thiếu → 0. Biến thể không nhắm vol trùng lợi suất gộp của mốc 4.",
        "",
        "| Danh mục | Biến thể | TB/tháng | Độ lệch chuẩn/tháng | Vol năm hóa (× √12) | Tích lũy | Tháng xấu nhất "
        "| Tháng tốt nhất | Số tháng |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        for v in VARIANTS:
            s = gsum[(key, v)]
            lines.append(f"| {plabel(key)} | {VARIANTS[v]} | {pct(s['mean'])} | {pct(s['std'])} | {pct(s['vol_ann'])} "
                         f"| {pct(s['cumulative'], 1)} | {pct(s['min'])} | {pct(s['max'])} | {s['n']} |")
    lines += [
        "",
        f"**{GROSS_WARNING}**",
        "",
        "## 5. Giả định và giới hạn",
        "",
        "- Tiền mặt lợi suất 0 (thận trọng). Exposure không vượt 1 (không đòn bẩy).",
        "- Σ EWMA của momentum là khối con của Σ EWMA cả rổ VN30.",
        "- VaR Gauss giả định μ = 0; VaR lịch sử dùng lợi suất thô (có TB) và ô thiếu trong cửa sổ → 0.",
        "- Tỷ trọng cố định trong tháng (không trôi theo giá) khi tính vol thực hiện và lợi suất ngày của danh mục; "
        "ô thiếu trong kỳ nắm giữ → lợi suất 0.",
        "- Kỳ nắm giữ theo quy ước mốc 2/3/4: lợi suất phiên đầu mỗi tháng không được đưa vào; thời điểm khớp lệnh, "
        "phí, thuế, lô, trần/sàn, T+2, ADV để mốc 6.",
        "- Close CafeF nghi sai ở 2022-01-19/20 và 2024-03-06 (chưa cách ly) có thể tạo ngày vượt VaR giả.",
        f"- Chỉ {len(dates)} tháng / {n_days} phiên: kiểm định 99% có rất ít lần vượt kỳ vọng (~{n_days * 0.01:.0f}), "
        "sức mạnh thống kê thấp. Không chỉnh vol mục tiêu hay tham số theo kết quả ở đây.",
        "",
        "Chi tiết: `reports/risk_control/monthly.csv` (exposure, vol dự báo/thực hiện, VaR/ES tại cuối tháng, lợi suất "
        "gộp), `reports/risk_control/daily_var.csv` (VaR hằng ngày, lợi suất, cờ vượt), "
        "`reports/risk_control/var_tests.csv` (kiểm định, cả 2 biến thể). "
        f"Lần chạy được ghi vào `logs/experiments.csv` (experiment = `{EXPERIMENT}`).",
        "",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    params = {
        "risk_control": ccfg,
        "risk": {k: rcfg[k] for k in ("window", "min_obs", "ewma_lambda", "annualization", "universe_index")},
        "portfolio": {k: pcfg[k] for k in ("max_weight", "momentum_top_n", "risk_method")},
        "signals": {k: scfg[k] for k in ("momentum", "min_obs")},
        "weight_dates": [str(dates[0].date()), str(dates[-1].date())],
        "n_var_days": n_days,
    }
    metrics = {}
    for key in keys:
        for v in VARIANTS:
            m = {**vol_sum[(key, v)], **{f"gross_{k}": x for k, x in gsum[(key, v)].items()}}
            for kind in KIND_LABELS:
                for lvl in levels:
                    lab = level_label(lvl)
                    s = var_sum[(key, v, kind, lab)]
                    m[f"var_{kind}_{lab}"] = {k: s[k] for k in ("n_exceed", "rate", "p_pof", "p_ind", "p_cc",
                                                                "var_month_end_mean", "es_month_end_mean")}
            metrics[f"{key}_{v}"] = _clean(m)
    append_log({
        "timestamp": now,
        "experiment": EXPERIMENT,
        "script": "scripts/risk_control_report.py",
        "git_commit": commit,
        "git_dirty": dirty,
        "period_start": str(IN_SAMPLE[0].date()),
        "period_end": str(IN_SAMPLE[1].date()),
        "params": json.dumps(params, ensure_ascii=False),
        "metrics": json.dumps(metrics, ensure_ascii=False),
        "note": "Vol targeting 15% (Σ EWMA) + VaR/ES 1 ngày lịch sử & Gauss, backtest Kupiec/Christoffersen; "
                "core-EW và momentum-ERC, trong mẫu; lợi suất GỘP chưa phí, không phải backtest",
    })
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)} và thêm 1 dòng vào {LOG_PATH.relative_to(ROOT)}")
    print("\n".join(lines[lines.index("## 1. Nhắm mục tiêu biến động"):lines.index("## 5. Giả định và giới hạn")]))


if __name__ == "__main__":
    main()
