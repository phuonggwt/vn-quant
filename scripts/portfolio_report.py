"""Báo cáo phân bổ danh mục mốc 4 (4 cách chia × 2 vũ trụ) — CHỈ giai đoạn trong mẫu 2021-02-01 → 2024-12-31.

Chạy: python scripts/portfolio_report.py   (cần data/processed/ từ scripts/build_processed.py)
Ghi: reports/portfolio.md, reports/portfolio/weights_{core|momentum}_{method}.csv (8 file, ngày × mã),
     reports/portfolio/diagnostics.csv, reports/portfolio/gross_returns.csv, reports/portfolio/selection.csv
     và thêm một dòng vào logs/experiments.csv.

Niêm phong ngoài mẫu: bars và index_close bị cắt ở 2024-12-31 NGAY sau khi đọc, trước mọi tính toán. Tỷ trọng
tại cuối tháng t (01/2021 → 11/2024) nắm giữ trong tháng sau (02/2021 → 12/2024).
Lợi suất gộp CHƯA tính phí, CHƯA áp luật giao dịch VN: chỉ để kiểm tra hợp lý, không phải kết quả backtest.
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
from src.data import to_wide, universe  # noqa: E402
from src.evaluation import forward_month_returns  # noqa: E402
from src.loaders import PROCESSED_DIR, load_processed  # noqa: E402
from src.portfolio import UNIVERSES, load_portfolio_config, monthly_portfolios, portfolio_diagnostics  # noqa: E402
from src.risk_model import load_risk_config  # noqa: E402
from src.signals import load_signal_config, month_end_dates, monthly_signals  # noqa: E402

IN_SAMPLE = (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))
REPORT_PATH = ROOT / "reports" / "portfolio.md"
DETAIL_DIR = ROOT / "reports" / "portfolio"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
EXPERIMENT = "m4_portfolio"
BENCHMARK = "VN30"
LABELS = {"equal_weight": "Chia đều", "inverse_vol": "Nghịch đảo vol", "erc": "ERC", "hrp": "HRP"}
UNIVERSE_LABELS = {"core": "Core (cả rổ VN30)", "momentum": "Momentum (top 15)"}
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
    pcfg = load_portfolio_config()
    scfg = load_signal_config()
    rcfg = load_risk_config()
    mcfg = load_market_config()
    tol = pcfg["solver"]["cap_tol"]
    t = load_processed(["bars", "index_membership", "index_close"], PROCESSED_DIR)

    # --- Niêm phong: cắt dữ liệu ngay khi đọc --------------------------------------------------------
    bars = t["bars"][t["bars"]["date"] <= IN_SAMPLE[1]].reset_index(drop=True)
    index_close = t["index_close"].loc[: IN_SAMPLE[1]]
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

    res = monthly_portfolios(close_vn30, univ, scfg, rcfg, pcfg)
    weights = res["weights"]
    diag = portfolio_diagnostics(weights, res["sigma"], close_vn30, pcfg["max_weight"], tol)
    diag["portfolio"] = diag["universe"] + "_" + diag["method"]
    diag["hold_month"] = diag["date"].dt.to_period("M") + 1

    # --- Kiểm tra hợp lệ trước khi ghi ---------------------------------------------------------------
    for key, w in weights.items():
        if not np.allclose(w.sum(axis=1), 1.0, atol=1e-9) or (w < 0).any().any():
            raise ValueError(f"{key}: tổng tỷ trọng ≠ 1 hoặc có tỷ trọng âm.")
        if (w > pcfg["max_weight"] + tol).any().any():
            raise ValueError(f"{key}: vượt trần {pcfg['max_weight']}.")
        if (w.where(~univ, 0.0) != 0).any().any():
            raise ValueError(f"{key}: có tỷ trọng ở mã ngoài rổ.")

    # --- Lợi suất gộp & benchmark -------------------------------------------------------------------
    gross = diag.pivot(index="date", columns="portfolio", values="gross_return")
    order = [f"{u}_{m}" for u in UNIVERSES for m in pcfg["methods"]]
    gross = gross[order]
    bench = forward_month_returns(index_close[[BENCHMARK]], dates)[BENCHMARK]
    gross[f"{BENCHMARK}INDEX"] = bench.reindex(gross.index)
    gsum = {c: gross_summary(gross[c]) for c in gross.columns}

    # --- Tóm tắt chẩn đoán ---------------------------------------------------------------------------
    summary = {}
    for p, g in diag.groupby("portfolio", sort=False):
        summary[p] = {
            "n_names_mean": g["n_names"].mean(),
            "max_weight_max": g["max_weight"].max(),
            "months_cap_binding": int((g["n_at_cap"] > 0).sum()),
            "n_at_cap_mean": g["n_at_cap"].mean(),
            "n_eff_mean": g["n_eff"].mean(),
            "forecast_vol_mean": g["forecast_vol"].mean(),
            "rc_max_mean": g["rc_max"].mean(),
            "rc_min_mean": g["rc_min"].mean(),
            "div_ratio_mean": g["div_ratio"].mean(),
            "turnover_mean": g["turnover"].mean(),
            "turnover_ann": g["turnover"].mean() * 12,
            "n_turnover_months": int(g["turnover"].notna().sum()),
        }

    # --- Chọn mã momentum ----------------------------------------------------------------------------
    z = monthly_signals(close_vn30, univ, scfg)["momentum"]
    sel_rows = []
    for d in dates:
        for tk in res["members"]["momentum"][d]:
            sel_rows.append((d, "momentum", tk, z.loc[d, tk]))
        for tk, n in res["excluded"][d].items():
            sel_rows.append((d, "excluded_sigma", tk, n))
        for tk in res["no_signal"][d]:
            sel_rows.append((d, "no_signal", tk, np.nan))
    selection = pd.DataFrame(sel_rows, columns=["date", "kind", "ticker", "value"])
    mom_sets = [set(res["members"]["momentum"][d]) for d in dates]
    changes = pd.Series([len(b - a) for a, b in zip(mom_sets[:-1], mom_sets[1:])], index=dates[1:])
    n_excluded = int((selection["kind"] == "excluded_sigma").sum())
    n_no_signal = int((selection["kind"] == "no_signal").sum())
    n_mom = pd.Series([len(s) for s in mom_sets])

    # --- Ghi file chi tiết ---------------------------------------------------------------------------
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    for (u, m), w in weights.items():
        w.rename_axis("date").to_csv(DETAIL_DIR / f"weights_{u}_{m}.csv", float_format="%.10g",
                                     date_format="%Y-%m-%d")
    diag_out = diag[["date", "hold_month", "universe", "method", "n_names", "max_weight", "n_at_cap",
                     "forecast_vol", "rc_max", "rc_min", "n_eff", "div_ratio", "turnover", "gross_return"]]
    diag_out.to_csv(DETAIL_DIR / "diagnostics.csv", index=False, float_format="%.8g", date_format="%Y-%m-%d")
    gross_out = gross.copy()
    gross_out.insert(0, "hold_month", gross_out.index.to_period("M") + 1)
    gross_out.rename_axis("date").to_csv(DETAIL_DIR / "gross_returns.csv", float_format="%.8g",
                                         date_format="%Y-%m-%d")
    selection.to_csv(DETAIL_DIR / "selection.csv", index=False, float_format="%.6g", date_format="%Y-%m-%d")

    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")
    sv = pcfg["solver"]

    # --- Báo cáo -------------------------------------------------------------------------------------
    lines = [
        "# Báo cáo phân bổ danh mục — mốc 4 (TRONG MẪU)",
        "",
        f"Tạo lúc {now} bằng `scripts/portfolio_report.py`, commit `{commit}`{' (có thay đổi chưa commit)' if dirty else ''}.",
        "",
        f"- Giai đoạn: {IN_SAMPLE[0].date()} → {IN_SAMPLE[1].date()}. Dữ liệu (giá và chỉ số) cắt ở {cal[-1].date()} "
        "trước mọi tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.",
        f"- Ngày tính tỷ trọng: phiên cuối tháng, {dates[0].date()} → {dates[-1].date()} ({len(dates)} tháng); "
        "chỉ dùng thông tin ≤ ngày đó. Kỳ nắm giữ: phiên thứ 2 … cuối tháng sau (quy ước mốc 2/3).",
        f"- Rổ: {rcfg['universe_index']} theo thời điểm; mã ngoài rổ có tỷ trọng 0. Số mã trong rổ/tháng: "
        f"{univ.sum(axis=1).min()}–{univ.sum(axis=1).max()}.",
        f"- Σ: Ledoit–Wolf (tương quan không đổi) của mốc 3, cửa sổ {rcfg['window']} phiên, năm hóa. "
        "Vũ trụ momentum dùng khối con của Σ cả rổ.",
        f"- Tham số (config/portfolio.yaml, cố định): trần {pct(pcfg['max_weight'], 0)}/mã, momentum top "
        f"{pcfg['momentum_top_n']} theo z-score momentum 12-1 (mốc 2), long-only, tổng tỷ trọng = 1.",
        "- Cách chia: chia đều; nghịch đảo vol (w ∝ 1/σ_i); ERC (thuật toán tọa độ vòng, hội tụ khi "
        f"max |RC_i − 1/n| < {sv['erc_tol']:.0e}, tối đa {sv['erc_max_iter']} vòng, không hội tụ → dừng); HRP "
        "(López de Prado 2016: d = √((1−ρ)/2), single linkage, quasi-diagonal, chia đôi đệ quy theo inverse-variance).",
        "- Trần áp SAU khi chia: phần vượt chia lại tỷ lệ cho các mã chưa chạm trần, lặp đến khi thỏa. "
        "Khi trần ràng buộc, ERC không còn đóng góp rủi ro bằng nhau chính xác.",
        "",
        "## 1. Chẩn đoán rủi ro (TB theo tháng)",
        "",
        "RC = tỷ lệ đóng góp rủi ro w_i(Σw)_i / wᵀΣw; n hiệu dụng = 1/Σw²; tỷ lệ đa dạng hóa = Σw_iσ_i / √(wᵀΣw). "
        "Vol dự báo theo Σ Ledoit–Wolf (năm hóa).",
        "",
        "| Vũ trụ | Cách chia | Số mã | n hiệu dụng | Vol dự báo | RC max | RC min | Tỷ lệ đa dạng hóa "
        "| Tỷ trọng lớn nhất | Số tháng trần ràng buộc | Số mã chạm trần TB |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for u in UNIVERSES:
        for m in pcfg["methods"]:
            s = summary[f"{u}_{m}"]
            lines.append(
                f"| {UNIVERSE_LABELS[u]} | {LABELS[m]} | {num(s['n_names_mean'], 1)} | {num(s['n_eff_mean'], 1)} "
                f"| {pct(s['forecast_vol_mean'])} | {pct(s['rc_max_mean'])} | {pct(s['rc_min_mean'])} "
                f"| {num(s['div_ratio_mean'], 2)} | {pct(s['max_weight_max'])} | {s['months_cap_binding']}/{len(dates)} "
                f"| {num(s['n_at_cap_mean'], 1)} |"
            )
    lines += [
        "",
        "## 2. Vòng quay (turnover)",
        "",
        "Turnover tháng = ½ Σ|w_t − w_{t−1} đã trôi theo lợi suất kỳ nắm giữ|. Tháng đầu (xây từ tiền mặt) không tính. "
        "Lợi suất phiên đầu mỗi tháng không đưa vào phần trôi (quy ước kỳ nắm giữ), nên turnover hơi thấp hơn thực tế.",
        "",
        "| Vũ trụ | Cách chia | Turnover TB/tháng | Turnover năm hóa (× 12) | Số tháng |",
        "|---|---|---|---|---|",
    ]
    for u in UNIVERSES:
        for m in pcfg["methods"]:
            s = summary[f"{u}_{m}"]
            lines.append(f"| {UNIVERSE_LABELS[u]} | {LABELS[m]} | {pct(s['turnover_mean'])} "
                         f"| {pct(s['turnover_ann'], 0)} | {s['n_turnover_months']} |")
    lines += [
        "",
        "## 3. Chọn mã momentum",
        "",
        f"- Số mã momentum/tháng: {n_mom.min()}–{n_mom.max()}. Số mã mới vào danh sách mỗi tháng: TB "
        f"{num(changes.mean(), 1)}, min {changes.min()}, max {changes.max()}.",
        f"- (Mã, tháng) trong rổ bị loại khỏi Σ vì thiếu dữ liệu: {n_excluded}. (Mã, tháng) trong Σ nhưng không có "
        f"z-score momentum: {n_no_signal}.",
        "",
        f"## 4. Lợi suất tháng GỘP — {GROSS_WARNING}",
        "",
        "Chỉ để kiểm tra hợp lý (dấu, cỡ, thứ tự). Lợi suất tháng = Σ w_i R_i, R_i = close_adj phiên đầu → phiên cuối "
        "tháng sau (gồm cổ tức); ô thiếu → 0. Lợi suất phiên đầu mỗi tháng bị bỏ qua, nên tích lũy không khớp "
        "một chuỗi giá liên tục.",
        "",
        "| Danh mục | TB/tháng | Độ lệch chuẩn/tháng | Vol năm hóa (× √12) | Tích lũy | Tháng xấu nhất | Tháng tốt nhất | Số tháng |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in gross.columns:
        s = gsum[c]
        if c in summary:
            u, m = c.split("_", 1)
            label = f"{UNIVERSE_LABELS[u]} · {LABELS[m]}"
        else:
            label = f"{c} (chỉ số giá, không gồm cổ tức)"
        lines.append(f"| {label} | {pct(s['mean'])} | {pct(s['std'])} | {pct(s['vol_ann'])} | {pct(s['cumulative'], 1)} "
                     f"| {pct(s['min'])} | {pct(s['max'])} | {s['n']} |")
    lines += [
        "",
        f"**{GROSS_WARNING}**",
        "",
        "## 5. Giả định và giới hạn",
        "",
        "- Trần áp sau khi chia (cả ERC/HRP); chẩn đoán RC là sau trần.",
        "- HRP dùng trực tiếp d = √((1−ρ)/2) cho single linkage (không thêm bước khoảng cách Euclid trên các cột "
        "của d như bài báo gốc).",
        "- Σ của vũ trụ momentum là khối con của Σ Ledoit–Wolf ước lượng trên cả rổ VN30 (δ, r̄ chung).",
        "- Kỳ nắm giữ theo quy ước mốc 2/3 (close phiên đầu → close phiên cuối tháng sau); thời điểm khớp lệnh, "
        "phí, thuế, lô, trần/sàn, ADV để mốc 6. Ô thiếu trong kỳ nắm giữ → lợi suất 0.",
        "- Mã trong rổ thiếu dữ liệu Σ hoặc thiếu tín hiệu → tỷ trọng 0 (ghi trong `selection.csv`).",
        f"- VN30INDEX: chỉ số giá (không gồm cổ tức) → so sánh thiên lệch có lợi cho danh mục; điểm 2021-02-01 bị cách "
        "ly nên lợi suất tháng 02/2021 của chỉ số tính từ close 29/01 (gồm cả phiên 01/02).",
        "- Close CafeF nghi sai ở 2022-01-19/20 và 2024-03-06 (chưa cách ly); 7 mã VN30 chưa xác minh ngày chuyển sàn.",
        f"- Chỉ {len(dates)} tháng; không chọn cách chia hay tham số dựa trên lợi suất gộp ở đây.",
        "",
        "Chi tiết: `reports/portfolio/weights_{core|momentum}_{method}.csv` (tỷ trọng từng tháng), "
        "`reports/portfolio/diagnostics.csv`, `reports/portfolio/gross_returns.csv`, `reports/portfolio/selection.csv`. "
        f"Lần chạy được ghi vào `logs/experiments.csv` (experiment = `{EXPERIMENT}`).",
        "",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    params = {
        "portfolio": pcfg,
        "signals": {k: scfg[k] for k in ("momentum", "min_obs", "universe_index")},
        "risk": {k: rcfg[k] for k in ("window", "min_obs", "annualization", "universe_index")},
        "weight_dates": [str(dates[0].date()), str(dates[-1].date())],
    }
    metrics = {p: _clean({**summary[p], **{f"gross_{k}": v for k, v in gsum[p].items()}}) for p in summary}
    metrics[f"{BENCHMARK}INDEX"] = _clean({f"gross_{k}": v for k, v in gsum[f"{BENCHMARK}INDEX"].items()})
    metrics["n_excluded_pairs"] = n_excluded
    metrics["n_no_signal_pairs"] = n_no_signal
    append_log({
        "timestamp": now,
        "experiment": EXPERIMENT,
        "script": "scripts/portfolio_report.py",
        "git_commit": commit,
        "git_dirty": dirty,
        "period_start": str(IN_SAMPLE[0].date()),
        "period_end": str(IN_SAMPLE[1].date()),
        "params": json.dumps(params, ensure_ascii=False),
        "metrics": json.dumps(metrics, ensure_ascii=False),
        "note": "Phân bổ 4 cách × 2 vũ trụ (core/momentum), Σ Ledoit–Wolf, trần 10%, VN30 theo thời điểm, trong mẫu; "
                "lợi suất GỘP chưa phí, không phải backtest",
    })
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)} và thêm 1 dòng vào {LOG_PATH.relative_to(ROOT)}")
    print("\n".join(lines[lines.index("## 1. Chẩn đoán rủi ro (TB theo tháng)"):lines.index("## 5. Giả định và giới hạn")]))


if __name__ == "__main__":
    main()
