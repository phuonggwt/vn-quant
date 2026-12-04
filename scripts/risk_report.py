"""Báo cáo mô hình rủi ro mốc 3 (Σ mẫu / Ledoit–Wolf / EWMA) — CHỈ giai đoạn trong mẫu 2021-02-01 → 2024-12-31.

Chạy: python scripts/risk_report.py   (cần data/processed/ từ scripts/build_processed.py)
Ghi: reports/risk.md, reports/risk/monthly.csv, reports/risk/excluded.csv, reports/risk/missing.csv
     và thêm một dòng vào logs/experiments.csv.

Niêm phong ngoài mẫu: bars bị cắt ở 2024-12-31 NGAY sau khi đọc, trước mọi tính toán. Σ tại cuối tháng t
(01/2021 → 11/2024) dự báo vol tháng sau (02/2021 → 12/2024); Σ cuối 12/2024 không được đánh giá.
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
from src.evaluation import risk_forecast_table, risk_loss_summary  # noqa: E402
from src.loaders import PROCESSED_DIR, load_processed  # noqa: E402
from src.risk_model import METHODS, load_risk_config, monthly_cov  # noqa: E402
from src.signals import month_end_dates  # noqa: E402

IN_SAMPLE = (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))
REPORT_PATH = ROOT / "reports" / "risk.md"
DETAIL_DIR = ROOT / "reports" / "risk"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
EXPERIMENT = "m3_risk_model"
LABELS = {"sample": "Mẫu", "ledoit_wolf": "Ledoit–Wolf (tương quan không đổi)", "ewma": "EWMA λ = 0.94"}
KINDS = {"equal": "Chia đều", "random": "100 danh mục ngẫu nhiên", "min_var": "Phương sai tối thiểu long-only"}
DECISION_HEADING = "Quyết định sử dụng Σ (người dùng xác nhận 2026-12-05)"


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


def sci(x) -> str:
    return "—" if pd.isna(x) else f"{x:.3e}"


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


def main() -> None:
    cfg = load_risk_config()
    mcfg = load_market_config()
    ev = cfg["evaluation"]
    t = load_processed(["bars", "index_membership"], PROCESSED_DIR)

    # --- Niêm phong: cắt dữ liệu ngay khi đọc --------------------------------------------------------
    bars = t["bars"][t["bars"]["date"] <= IN_SAMPLE[1]].reset_index(drop=True)
    close_adj = to_wide(bars, mcfg)["close_adj"]
    cal = close_adj.index
    if cal[-1].to_period("M") != IN_SAMPLE[1].to_period("M"):
        raise ValueError(f"Phiên cuối dữ liệu sau khi cắt là {cal[-1].date()}, không thuộc tháng 12/2024.")

    ends = month_end_dates(cal)
    first_month, last_month = IN_SAMPLE[0].to_period("M"), IN_SAMPLE[1].to_period("M")
    fwd_month = ends.to_period("M") + 1
    eval_dates = ends[(fwd_month >= first_month) & (fwd_month <= last_month)]
    univ = universe(t["index_membership"], eval_dates, cfg["universe_index"])
    close_vn30 = close_adj.reindex(columns=univ.columns)  # mã chưa từng có giá → cột NaN → bị loại, ghi lại
    covs = monthly_cov(close_vn30, univ, cfg)
    r = returns(close_vn30)

    for m in METHODS[1:]:
        for d in eval_dates:
            if covs[m][d]["tickers"] != covs[METHODS[0]][d]["tickers"]:
                raise ValueError(f"{d.date()}: tập mã của {m} khác {METHODS[0]}.")

    # --- Đánh giá dự báo ------------------------------------------------------------------------------
    tables, summaries = {}, {}
    for m in METHODS:
        tab = risk_forecast_table(r, covs[m], ev["n_random"], ev["seed"], cfg["annualization"])
        tables[m] = tab
        summaries[m] = {k: risk_loss_summary(tab[tab["kind"] == k]) for k in KINDS}
        summaries[m]["min_var"]["n_names_mean"] = tab.loc[tab["kind"] == "min_var", "n_names"].mean()

    # --- Bảng chi tiết --------------------------------------------------------------------------------
    monthly = pd.DataFrame(index=pd.DatetimeIndex(eval_dates, name="sigma_date"))
    monthly["n_vn30"] = univ.sum(axis=1)
    base = covs[METHODS[0]]
    monthly["n_in_sigma"] = [len(base[d]["tickers"]) for d in eval_dates]
    monthly["n_excluded"] = [len(base[d]["excluded"]) for d in eval_dates]
    for m in METHODS:
        res = covs[m]
        diag = pd.DataFrame([res[d]["diagnostics"] for d in eval_dates], index=monthly.index)
        monthly[f"{m}_cond"] = diag["condition_number"]
        monthly[f"{m}_min_eig"] = diag["min_eigenvalue"]
        monthly[f"{m}_is_pd"] = diag["is_pd"]
        if m == "ledoit_wolf":
            monthly["ledoit_wolf_delta"] = [res[d]["shrinkage"] for d in eval_dates]
        tab = tables[m].set_index("date")
        for kind, short in (("equal", "ew"), ("min_var", "mv")):
            k = tab[tab["kind"] == kind]
            monthly[f"{m}_{short}_forecast_vol"] = k["forecast_vol"].reindex(monthly.index)
            monthly[f"{m}_{short}_realized_vol"] = k["realized_vol"].reindex(monthly.index)
        monthly[f"{m}_mv_n_names"] = tab.loc[tab["kind"] == "min_var", "n_names"].reindex(monthly.index)

    excluded = pd.DataFrame(
        [(d, tk, n) for d in eval_dates for tk, n in base[d]["excluded"].items()],
        columns=["sigma_date", "ticker", "n_obs"],
    )
    missing = pd.DataFrame(
        [(d, tk, n) for d in eval_dates for tk, n in base[d]["missing"].items() if n > 0],
        columns=["sigma_date", "ticker", "n_missing"],
    )
    n_pairs = sum(len(base[d]["tickers"]) for d in eval_dates)
    big_missing = missing[missing["n_missing"] > ev["missing_report_days"]].sort_values(["ticker", "sigma_date"])

    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    monthly.to_csv(DETAIL_DIR / "monthly.csv", float_format="%.8g")
    excluded.to_csv(DETAIL_DIR / "excluded.csv", index=False, date_format="%Y-%m-%d")
    missing.to_csv(DETAIL_DIR / "missing.csv", index=False, date_format="%Y-%m-%d")

    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")
    delta = monthly["ledoit_wolf_delta"]

    # --- Báo cáo -------------------------------------------------------------------------------------
    lines = [
        "# Báo cáo mô hình rủi ro Σ — mốc 3 (TRONG MẪU)",
        "",
        f"Tạo lúc {now} bằng `scripts/risk_report.py`, commit `{commit}`{' (có thay đổi chưa commit)' if dirty else ''}.",
        "",
        f"- Giai đoạn: {IN_SAMPLE[0].date()} → {IN_SAMPLE[1].date()}. Dữ liệu cắt ở {cal[-1].date()} trước mọi "
        "tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.",
        f"- Ngày ước lượng Σ: phiên cuối tháng, {eval_dates[0].date()} → {eval_dates[-1].date()} ({len(eval_dates)} "
        "tháng). Vol thực hiện: lợi suất ngày ở phiên thứ 2 … cuối tháng sau (cùng quy ước mốc 2).",
        f"- Rổ: {cfg['universe_index']} theo thời điểm (config/vn30_membership.csv); mã ngoài rổ không có trong Σ. "
        f"Số mã trong rổ/tháng: {monthly['n_vn30'].min()}–{monthly['n_vn30'].max()}; trong Σ: "
        f"{monthly['n_in_sigma'].min()}–{monthly['n_in_sigma'].max()}.",
        f"- Tham số (config/risk.yaml, cố định): cửa sổ {cfg['window']} phiên (t−{cfg['window'] - 1} … t); mã có < "
        f"{cfg['min_obs']} lợi suất hợp lệ bị loại; EWMA λ = {cfg['ewma_lambda']}; năm hóa × {cfg['annualization']}.",
        "- Ô thiếu của mã được giữ: trừ trung bình của mã trên ngày có dữ liệu rồi điền 0 (cả 3 cách dùng chung). "
        "Ngày quay lại sau tạm ngừng mang lợi suất gộp (data.returns).",
        "- Ledoit–Wolf 2004, mục tiêu tương quan không đổi, δ tính theo công thức bài báo (tự viết, không dùng sklearn).",
        f"- Danh mục thử trên các mã của Σ: chia đều; {ev['n_random']} danh mục ngẫu nhiên Dirichlet(1,…,1) "
        f"(seed {ev['seed']}, cùng tỷ trọng cho 3 cách); phương sai tối thiểu long-only (không trần tỷ trọng). "
        "Tỷ trọng cố định trong tháng; ô thiếu trong tháng sau tính lợi suất 0.",
        "- Vol thực hiện = std(ddof=1) lợi suất ngày danh mục × √252 (~20 phiên/tháng → nhiễu lớn). "
        "Bias ratio = vol thực hiện / vol dự báo (lý tưởng ≈ 1); QLIKE = RV/F − ln(RV/F) − 1 và MSE = (RV − F)² "
        "trên phương sai năm hóa. Mỗi chỉ số lấy TB theo tháng (danh mục ngẫu nhiên: TB 100 danh mục trong tháng trước).",
        "",
        "## 1. Chẩn đoán Σ",
        "",
        "| Cách | Số điều kiện TB | Số điều kiện max | λmin nhỏ nhất (năm hóa) | % tháng xác định dương |",
        "|---|---|---|---|---|",
    ]
    for m in METHODS:
        lines.append(
            f"| {LABELS[m]} | {num(monthly[f'{m}_cond'].mean(), 1)} | {num(monthly[f'{m}_cond'].max(), 1)} "
            f"| {sci(monthly[f'{m}_min_eig'].min())} | {pct(monthly[f'{m}_is_pd'].mean(), 0)} |"
        )
    lines += [
        "",
        f"Hệ số co Ledoit–Wolf δ: TB {num(delta.mean())}, trung vị {num(delta.median())}, "
        f"min {num(delta.min())} ({delta.idxmin().date()}), max {num(delta.max())} ({delta.idxmax().date()}).",
        "",
        "## 2. Mã bị loại khỏi Σ (thiếu dữ liệu)",
        "",
    ]
    if excluded.empty:
        lines.append("Không có mã nào bị loại.")
    else:
        lines += [
            f"{len(excluded)} (mã, tháng) bị loại, {excluded['ticker'].nunique()} mã.",
            "",
            "| Tháng Σ | Mã (số lợi suất hợp lệ trong cửa sổ) |",
            "|---|---|",
        ]
        for d, g in excluded.groupby("sigma_date"):
            lines.append(f"| {d.date()} | {', '.join(f'{tk} ({n})' for tk, n in zip(g['ticker'], g['n_obs']))} |")
    lines += [
        "",
        "## 3. Ô thiếu trong cửa sổ của mã được giữ",
        "",
        f"- {len(missing)} / {n_pairs} (mã, tháng) có ít nhất một ô thiếu "
        f"({missing['ticker'].nunique() if len(missing) else 0} mã).",
    ]
    if len(missing):
        lines.append(
            f"- Số ngày thiếu của các (mã, tháng) đó: trung vị {missing['n_missing'].median():.0f}, "
            f"max {missing['n_missing'].max()} (giới hạn {cfg['window'] - cfg['min_obs']})."
        )
    lines += [
        "- Ảnh hưởng: phương sai của mã bị kéo thấp khoảng tỷ lệ ngày thiếu / 252 (điền 0 sau khi trừ TB).",
        "",
        f"(Mã, tháng) thiếu > {ev['missing_report_days']} ngày:",
        "",
    ]
    if big_missing.empty:
        lines.append("Không có.")
    else:
        lines += ["| Mã | Tháng Σ | Số ngày thiếu |", "|---|---|---|"]
        lines += [f"| {tk} | {d.date()} | {n} |" for tk, d, n in
                  zip(big_missing["ticker"], big_missing["sigma_date"], big_missing["n_missing"])]
    lines += [
        "",
        "## 4. Dự báo vol tháng sau",
        "",
    ]
    for kind in ("equal", "random"):
        lines += [
            f"### {KINDS[kind]}",
            "",
            "| Cách | Vol dự báo TB | Vol thực hiện TB | Bias ratio TB | Bias ratio trung vị | QLIKE TB | MSE TB | Số tháng |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for m in METHODS:
            s = summaries[m][kind]
            lines.append(
                f"| {LABELS[m]} | {pct(s['forecast_vol_mean'])} | {pct(s['realized_vol_mean'])} "
                f"| {num(s['bias_ratio_mean'])} | {num(s['bias_ratio_median'])} | {num(s['qlike_mean'], 4)} | {sci(s['mse_mean'])} | {s['n']} |"
            )
        lines.append("")
    lines += [
        "## 5. Danh mục phương sai tối thiểu long-only",
        "",
        "Σ tốt → vol thực hiện thấp và gần vol dự báo. Danh mục này chỉ để đánh giá Σ, không phải bộ phân bổ của chiến lược.",
        "",
        "| Cách | Vol dự báo TB | Vol thực hiện TB | Bias ratio TB | QLIKE TB | Số mã tỷ trọng > 1% (TB) | Số tháng |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in METHODS:
        s = summaries[m]["min_var"]
        lines.append(
            f"| {LABELS[m]} | {pct(s['forecast_vol_mean'])} | {pct(s['realized_vol_mean'])} "
            f"| {num(s['bias_ratio_mean'])} | {num(s['qlike_mean'], 4)} | {num(s['n_names_mean'], 1)} | {s['n']} |"
        )
    lines += [
        "",
        f"## 6. {DECISION_HEADING}",
        "",
        "Bias ratio TB (vol thực hiện / vol dự báo, lý tưởng ≈ 1):",
        "",
        "| Cách | Chia đều | 100 danh mục ngẫu nhiên | Phương sai tối thiểu | Vol thực hiện phương sai tối thiểu |",
        "|---|---|---|---|---|",
    ]
    for m in METHODS:
        s = summaries[m]
        lines.append(
            f"| {LABELS[m]} | {num(s['equal']['bias_ratio_mean'])} | {num(s['random']['bias_ratio_mean'])} "
            f"| {num(s['min_var']['bias_ratio_mean'])} | {pct(s['min_var']['realized_vol_mean'])} |"
        )
    lines += [
        "",
        "- **Tầng 4 (phân bổ: chia đều / ERC / HRP) dùng Σ Ledoit–Wolf.** Số điều kiện thấp nhất; danh mục phương sai "
        "tối thiểu có vol thực hiện thấp nhất và dự báo không bị đánh giá thấp nhiều như EWMA → ít bị tối ưu hóa "
        "khai thác nhiễu.",
        "- **Tầng 5 (nhắm mục tiêu biến động) dùng EWMA để ước lượng mức rủi ro danh mục.** Với danh mục không tối ưu "
        "trên chính Σ (chia đều, ngẫu nhiên), bias ratio ≈ 1 và QLIKE, MSE thấp nhất. Chỉ dùng EWMA để đo vol của "
        "danh mục do tầng 4 chọn, không dùng để tối ưu tỷ trọng (bias ratio phương sai tối thiểu ≈ 1,5).",
        "",
        "## 7. Giả định (đã xác nhận 2026-12-05) và giới hạn (xem docs/NHAT_KY_DU_AN.md)",
        "",
        "- EWMA trừ TB mẫu (không giả định TB = 0 kiểu RiskMetrics) để dùng chung ma trận với 2 cách kia.",
        "- Vol thực hiện: tỷ trọng cố định trong tháng; ô thiếu trong tháng sau (tạm ngừng, hủy niêm yết) tính lợi suất 0.",
        "- Danh mục phương sai tối thiểu long-only không có trần tỷ trọng.",
        "- Vol thực hiện mỗi tháng chỉ từ ~20 lợi suất ngày: bias ratio TB hơi < 1 dù dự báo đúng (bất đẳng thức "
        "Jensen); so sánh giữa các cách quan trọng hơn mức tuyệt đối.",
        "- Close CafeF nghi sai ở các ngày cụm 2022-01-19/20 và 2024-03-06 (chưa cách ly) nằm trong mẫu: ảnh hưởng "
        "Σ của các cửa sổ chứa các ngày đó và vol thực hiện tháng 01/2022, 03/2024.",
        "- 7 mã VN30 chưa xác minh ngày chuyển sàn (\"CẦN TRA\"): phiên ở sàn cũ đang tính như HOSE.",
        f"- Chỉ {len(eval_dates)} tháng; không chọn cách ước lượng hay tham số dựa trên một chỉ số đơn lẻ ở đây.",
        "",
        "Chi tiết: `reports/risk/monthly.csv` (chẩn đoán, δ, vol từng tháng), `reports/risk/excluded.csv`, "
        f"`reports/risk/missing.csv`. Lần chạy được ghi vào `logs/experiments.csv` (experiment = `{EXPERIMENT}`).",
        "",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    params = {**cfg, "sigma_dates": [str(eval_dates[0].date()), str(eval_dates[-1].date())]}
    metrics = {
        m: {
            **{kind: _clean({k: v for k, v in summaries[m][kind].items()}) for kind in KINDS},
            "cond_mean": monthly[f"{m}_cond"].mean(),
            "pct_pd": monthly[f"{m}_is_pd"].mean(),
        }
        for m in METHODS
    }
    metrics["ledoit_wolf"]["delta_mean"] = delta.mean()
    metrics = {k: _clean(v) for k, v in metrics.items()}
    metrics["n_excluded_pairs"] = len(excluded)
    metrics["n_missing_pairs"] = len(missing)
    append_log({
        "timestamp": now,
        "experiment": EXPERIMENT,
        "script": "scripts/risk_report.py",
        "git_commit": commit,
        "git_dirty": dirty,
        "period_start": str(IN_SAMPLE[0].date()),
        "period_end": str(IN_SAMPLE[1].date()),
        "params": json.dumps(params, ensure_ascii=False),
        "metrics": json.dumps(metrics, ensure_ascii=False),
        "note": "Đánh giá Σ mẫu / Ledoit–Wolf / EWMA, dự báo vol tháng sau, VN30 theo thời điểm, trong mẫu",
    })
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)} và thêm 1 dòng vào {LOG_PATH.relative_to(ROOT)}")
    print("\n".join(lines[lines.index("## 1. Chẩn đoán Σ"):lines.index(f"## 6. {DECISION_HEADING}")]))


if __name__ == "__main__":
    main()
