"""Báo cáo tín hiệu mốc 2 (IC, tercile) — CHỈ giai đoạn trong mẫu 2021-02-01 → 2024-12-31.

Chạy: python scripts/signal_report.py   (cần data/processed/ từ scripts/build_processed.py)
Ghi: reports/signals.md, reports/signals/ic_monthly.csv, reports/signals/groups_monthly.csv
     và thêm một dòng vào logs/experiments.csv.

Niêm phong ngoài mẫu: bars bị cắt ở 2024-12-31 NGAY sau khi đọc, trước mọi tính toán (cắt sự kiện quyền
sau 2024 chỉ nhân close_adj mỗi mã với một hằng số → lợi suất trong mẫu không đổi). Tín hiệu cuối T12/2024
không được đánh giá vì lợi suất tương lai rơi vào 2025.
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
from src.evaluation import (  # noqa: E402
    cross_sectional_rank_corr,
    forward_month_returns,
    group_returns,
    group_summary,
    ic_summary,
    information_coefficient,
    rank_corr_summary,
    trailing_month_returns,
)
from src.loaders import PROCESSED_DIR, load_processed  # noqa: E402
from src.signals import SIGNAL_NAMES, load_signal_config, month_end_dates, monthly_signals  # noqa: E402

IN_SAMPLE = (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))
REPORT_PATH = ROOT / "reports" / "signals.md"
DETAIL_DIR = ROOT / "reports" / "signals"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
EXPERIMENT = "m2_signal_ic"
LABELS = {"momentum": "Momentum 12-1", "low_vol": "Low-vol (−σ 252 phiên)"}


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
        elif isinstance(v, (int, np.integer)):
            out[k] = int(v)
        else:
            out[k] = round(float(v), 6)
    return out


def main() -> None:
    scfg = load_signal_config()
    mcfg = load_market_config()
    t = load_processed(["bars", "index_membership"], PROCESSED_DIR)

    # --- Niêm phong: cắt dữ liệu ngay khi đọc --------------------------------------------------------
    bars = t["bars"][t["bars"]["date"] <= IN_SAMPLE[1]].reset_index(drop=True)
    close_adj = to_wide(bars, mcfg)["close_adj"]
    cal = close_adj.index
    if cal[-1].to_period("M") != IN_SAMPLE[1].to_period("M"):
        raise ValueError(f"Phiên cuối dữ liệu sau khi cắt là {cal[-1].date()}, không thuộc tháng 12/2024.")

    ends = month_end_dates(cal)
    univ = universe(t["index_membership"], ends, scfg["universe_index"])
    sigs = monthly_signals(close_adj, univ, scfg)

    first_month, last_month = IN_SAMPLE[0].to_period("M"), IN_SAMPLE[1].to_period("M")
    fwd_month = ends.to_period("M") + 1
    eval_dates = ends[(fwd_month >= first_month) & (fwd_month <= last_month)]
    mask = univ.loc[eval_dates]
    fwd = forward_month_returns(close_adj, eval_dates).reindex(columns=mask.columns).where(mask)
    trail = trailing_month_returns(close_adj, eval_dates).reindex(columns=mask.columns).where(mask)

    ev = scfg["evaluation"]
    min_names, n_groups = ev["min_names"], ev["n_groups"]
    monthly = pd.DataFrame(index=eval_dates)
    monthly["n_vn30"] = mask.sum(axis=1)
    results, group_tables = {}, []
    for name in SIGNAL_NAMES:
        sig = sigs[name].loc[eval_dates]
        monthly[f"n_{name}"] = (sig.notna() & fwd.notna()).sum(axis=1)
        ic = information_coefficient(sig, fwd, min_names)
        monthly[f"ic_{name}"] = ic
        groups = group_returns(sig, fwd, n_groups, min_names)
        group_tables.append(groups.add_prefix(f"{name}_g"))
        results[name] = {"ic": ic_summary(ic), "groups": group_summary(groups)}

    rev_ic = information_coefficient(trail, fwd, min_names)
    monthly["n_reversal"] = (trail.notna() & fwd.notna()).sum(axis=1)
    monthly["ic_reversal"] = rev_ic
    rev = ic_summary(rev_ic)

    corr = cross_sectional_rank_corr(sigs["momentum"].loc[eval_dates], sigs["low_vol"].loc[eval_dates], min_names)
    monthly["rank_corr_mom_lowvol"] = corr
    corr_s = rank_corr_summary(corr)

    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    monthly.index.name = "signal_date"
    monthly.to_csv(DETAIL_DIR / "ic_monthly.csv", float_format="%.6f")
    groups_all = pd.concat(group_tables, axis=1)
    groups_all.index.name = "signal_date"
    groups_all.to_csv(DETAIL_DIR / "groups_monthly.csv", float_format="%.6f")

    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")

    # --- Báo cáo -------------------------------------------------------------------------------------
    m = scfg["momentum"]
    lines = [
        "# Báo cáo tín hiệu — mốc 2 (TRONG MẪU)",
        "",
        f"Tạo lúc {now} bằng `scripts/signal_report.py`, commit `{commit}`{' (có thay đổi chưa commit)' if dirty else ''}.",
        "",
        f"- Giai đoạn: {IN_SAMPLE[0].date()} → {IN_SAMPLE[1].date()}. Dữ liệu cắt ở {cal[-1].date()} trước mọi "
        "tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.",
        f"- Ngày tín hiệu: phiên cuối tháng, {eval_dates[0].date()} → {eval_dates[-1].date()} "
        f"({len(eval_dates)} tháng). Lợi suất tương lai: close phiên đầu → close phiên cuối tháng sau "
        "(tháng 02/2021 → 12/2024).",
        f"- Rổ: {scfg['universe_index']} theo thời điểm (config/vn30_membership.csv); mã ngoài rổ không có tín hiệu. "
        f"Số mã trong rổ/tháng: {monthly['n_vn30'].min()}–{monthly['n_vn30'].max()}.",
        f"- Tham số (config/signals.yaml, cố định): momentum t−{m['lookback']} → t−{m['skip']} phiên; "
        f"low-vol {scfg['low_vol']['window']} phiên; tối thiểu {scfg['min_obs']} lợi suất hợp lệ trong cửa sổ; "
        f"IC cần ≥ {min_names} mã; {n_groups} nhóm.",
        "- Lợi suất từ close_adj (gồm cổ tức) qua `data.returns`. Tín hiệu chuẩn hóa rank → z-score trong rổ.",
        "- IC = tương quan hạng Spearman mỗi tháng. IC-IR = mean/std và t = mean/(std/√n) theo tháng, không năm hóa.",
        "",
        "## 1. IC",
        "",
        "| Tín hiệu | IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Số tháng | Số mã/tháng (min–max) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name in SIGNAL_NAMES:
        s = results[name]["ic"]
        n = monthly[f"n_{name}"]
        lines.append(
            f"| {LABELS[name]} | {num(s['mean'])} | {num(s['std'])} | {num(s['ic_ir'], 2)} | {num(s['t_stat'], 2)} "
            f"| {pct(s['pct_positive'], 1)} | {s['n']} | {n.min()}–{n.max()} |"
        )
    lines += [
        "",
        "## 2. Lợi suất theo nhóm hạng (tercile, chia đều, TB tháng)",
        "",
        "Nhóm 1 = tín hiệu thấp nhất, nhóm 3 = cao nhất. Chênh lệch = nhóm 3 − nhóm 1 (chưa trừ phí).",
        "",
        "| Tín hiệu | Nhóm 1 | Nhóm 2 | Nhóm 3 | Chênh lệch 3 − 1 | t-stat chênh lệch | Số tháng |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in SIGNAL_NAMES:
        g = results[name]["groups"]
        gm = g["group_mean"]
        lines.append(
            f"| {LABELS[name]} | {' | '.join(pct(gm[k]) for k in sorted(gm))} | {pct(g['spread_mean'])} "
            f"| {num(g['spread_t_stat'], 2)} | {g['n']} |"
        )
    lines += [
        "",
        "## 3. Phân tích phụ: đảo chiều hay tiếp diễn ngắn hạn (KHÔNG phải tín hiệu)",
        "",
        "IC Spearman giữa lợi suất tháng vừa qua (close cuối tháng t−1 → close cuối tháng t) và lợi suất tháng sau, "
        "trong rổ VN30 tại t. IC âm = đảo chiều, IC dương = tiếp diễn.",
        "",
        "| IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Số tháng |",
        "|---|---|---|---|---|---|",
        f"| {num(rev['mean'])} | {num(rev['std'])} | {num(rev['ic_ir'], 2)} | {num(rev['t_stat'], 2)} "
        f"| {pct(rev['pct_positive'], 1)} | {rev['n']} |",
        "",
        "## 4. Tương quan hạng cắt ngang giữa momentum và low-vol",
        "",
        "| TB | Min | Max | Số tháng |",
        "|---|---|---|---|",
        f"| {num(corr_s['mean'])} | {num(corr_s['min'])} | {num(corr_s['max'])} | {corr_s['n']} |",
        "",
        "## 5. Giới hạn dữ liệu liên quan (xem docs/NHAT_KY_DU_AN.md)",
        "",
        "- Close CafeF nghi sai ở các ngày cụm 2022-01-19/20 và 2024-03-06 (chưa cách ly) nằm trong mẫu: ảnh hưởng "
        "lợi suất ngày, low-vol và lợi suất tháng 01/2022, 03/2024.",
        "- 7 mã VN30 chưa xác minh ngày chuyển sàn (\"CẦN TRA\"): phiên ở sàn cũ đang tính như HOSE.",
        "- Số tháng ít (~47): t-stat chỉ mang tính tham khảo; không chọn tham số dựa trên bảng này.",
        "",
        f"Chi tiết từng tháng: `reports/signals/ic_monthly.csv`, `reports/signals/groups_monthly.csv`. "
        f"Lần chạy được ghi vào `logs/experiments.csv` (experiment = `{EXPERIMENT}`).",
        "",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    params = {**scfg, "eval_signal_dates": [str(eval_dates[0].date()), str(eval_dates[-1].date())]}
    metrics = {
        **{name: {**_clean(results[name]["ic"]),
                  "spread_mean": results[name]["groups"]["spread_mean"],
                  "spread_t_stat": results[name]["groups"]["spread_t_stat"]} for name in SIGNAL_NAMES},
        "reversal_ic": _clean(rev),
        "rank_corr_mom_lowvol": _clean(corr_s),
    }
    metrics = {k: _clean(v) for k, v in metrics.items()}
    append_log({
        "timestamp": now,
        "experiment": EXPERIMENT,
        "script": "scripts/signal_report.py",
        "git_commit": commit,
        "git_dirty": dirty,
        "period_start": str(IN_SAMPLE[0].date()),
        "period_end": str(IN_SAMPLE[1].date()),
        "params": json.dumps(params, ensure_ascii=False),
        "metrics": json.dumps(metrics, ensure_ascii=False),
        "note": "IC tín hiệu momentum 12-1 và low-vol, VN30 theo thời điểm, trong mẫu",
    })
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)} và thêm 1 dòng vào {LOG_PATH.relative_to(ROOT)}")
    print("\n".join(lines[lines.index("## 1. IC"):lines.index("## 5. Giới hạn dữ liệu liên quan (xem docs/NHAT_KY_DU_AN.md)")]))


if __name__ == "__main__":
    main()
