"""Mốc 7c — bootstrap khối trên lợi suất ngày ĐÃ CÓ của 3 chiến lược (sau OOS; không chạy lại backtest).

Chạy: python scripts/bootstrap_report.py
Đọc: reports/backtest/nav.csv (trong mẫu, mốc 6) và reports/out_of_sample/nav.csv (ngoài mẫu, tag pre-oos) — NAV
     sau chi phí đã commit. KHÔNG đọc data/.
Ghi: mục "## 6. Bootstrap khối (mốc 7c, sau OOS)" trong reports/robustness.md (thay mục cũ nếu có; mục 1–5 giữ
     nguyên), reports/robustness/bootstrap.csv, 1 dòng logs/experiments.csv (m7c_bootstrap).

Bootstrap khối vòng (metrics.block_bootstrap): khối 21 phiên, 5000 lần, seed cố định; mọi chiến lược dùng chung
chỉ số khối trong mỗi giai đoạn. Khoảng tin cậy 90% theo phân vị. CHỈ để mô tả độ bất định, không dùng để chọn.
"""

import csv
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from scripts.oos_explain import replace_section  # noqa: E402
from src.metrics import block_bootstrap, nav_returns  # noqa: E402

BLOCK, N_BOOT, SEED, LEVEL = 21, 5000, 20261206, 0.90
STRATEGIES = ["core_ew", "mom_erc_vt", "mom_erc"]
PAIRS = [("mom_erc_vt", "core_ew"), ("mom_erc", "core_ew")]
PERIODS = {"in_sample": ROOT / "reports" / "backtest" / "nav.csv",
           "out_of_sample": ROOT / "reports" / "out_of_sample" / "nav.csv"}
PERIOD_LABELS = {"in_sample": "Trong mẫu", "out_of_sample": "Ngoài mẫu"}
LABELS = {"core_ew": "(a) Core · chia đều", "mom_erc_vt": "(b) Momentum · ERC, nhắm vol 15%",
          "mom_erc": "(c) Momentum · ERC", "mom_erc_vt-core_ew": "(b) − (a)", "mom_erc-core_ew": "(c) − (a)"}
REPORT_PATH = ROOT / "reports" / "robustness.md"
OUT_CSV = ROOT / "reports" / "robustness" / "bootstrap.csv"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = ["timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
               "params", "metrics", "note"]
SECTION = "## 6. Bootstrap khối (mốc 7c, sau OOS)"


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def pct(x) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.2f}%"


def num(x) -> str:
    return "—" if pd.isna(x) else f"{x:.2f}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    tabs, spans = [], {}
    for period, path in PERIODS.items():
        nav = pd.read_csv(path, index_col=0, parse_dates=True)
        r = pd.DataFrame({k: nav_returns(nav[f"{k}_nav"]) for k in STRATEGIES})
        if r.isna().any().any():
            raise ValueError(f"{path}: lợi suất chiến lược có NaN.")
        spans[period] = (nav.index[0], nav.index[-1], len(r))
        tabs.append(block_bootstrap(r, BLOCK, N_BOOT, SEED, PAIRS, LEVEL).assign(period=period))
    tab = pd.concat(tabs, ignore_index=True)[["period", "item", "metric", "point", "lo", "hi", "median",
                                               "prob_gt_0", "n_obs"]]
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    tab.to_csv(OUT_CSV, float_format="%.6g", index=False)

    commit, dirty = git("rev-parse", "--short", "HEAD"), bool(git("status", "--porcelain"))
    now = datetime.now().isoformat(timespec="seconds")
    t = tab.set_index(["period", "item", "metric"])
    lines = [
        SECTION,
        "",
        f"*Thêm SAU khi chạy ngoài mẫu bằng `scripts/bootstrap_report.py` (commit `{commit}`"
        f"{', có thay đổi chưa commit' if dirty else ''}, {now}). Chỉ đọc NAV sau chi phí đã commit "
        "(`reports/backtest/nav.csv`, `reports/out_of_sample/nav.csv`); không chạy lại backtest; không dùng để chọn.*",
        "",
        f"Bootstrap khối vòng (Politis & Romano 1992): khối {BLOCK} phiên, {N_BOOT} lần, seed {SEED}; ba chiến lược "
        "dùng chung chỉ số khối nên chênh lệch Sharpe giữ tương quan giữa các chiến lược. Khoảng tin cậy "
        f"{100 * LEVEL:.0f}% theo phân vị. CAGR = Π(1 + r)^(252/n) − 1; Sharpe năm hóa, lãi suất phi rủi ro 0.",
        "",
    ]
    for period in PERIODS:
        a, b, n = spans[period]
        lines += [
            f"**{PERIOD_LABELS[period]}** ({a.date()} → {b.date()}, {n} lợi suất ngày):",
            "",
            "| Chiến lược | Lợi suất năm hóa | KTC 90% | Sharpe | KTC 90% | P(Sharpe > 0) |",
            "|---|---|---|---|---|---|",
        ]
        for k in STRATEGIES:
            c, s = t.loc[(period, k, "cagr")], t.loc[(period, k, "sharpe")]
            lines.append(f"| {LABELS[k]} | {pct(c['point'])} | [{pct(c['lo'])}; {pct(c['hi'])}] | {num(s['point'])} "
                         f"| [{num(s['lo'])}; {num(s['hi'])}] | {pct(s['prob_gt_0'])} |")
        lines += ["", "| Chênh lệch Sharpe | Ước lượng | KTC 90% | P(chênh > 0) |", "|---|---|---|---|"]
        for x, y in PAIRS:
            d = t.loc[(period, f"{x}-{y}", "sharpe_diff")]
            lines.append(f"| {LABELS[f'{x}-{y}']} | {num(d['point'])} | [{num(d['lo'])}; {num(d['hi'])}] "
                         f"| {pct(d['prob_gt_0'])} |")
        lines.append("")
    lines += [
        "- Khoảng tin cậy chứa 0 nghĩa là ở mức 90%, dữ liệu không phân biệt được giá trị đó với 0. Giai đoạn ngoài "
        "mẫu ngắn hơn nên khoảng rộng hơn.",
        "- Bootstrap khối giữ tự tương quan trong khối 21 phiên nhưng giả định tính dừng; không tính đến việc chọn "
        "chiến lược (xem DSR ở mục 2).",
        "",
        "Chi tiết: `reports/robustness/bootstrap.csv`. Log: `logs/experiments.csv`, experiment `m7c_bootstrap`.",
    ]
    REPORT_PATH.write_text(replace_section(REPORT_PATH.read_text(encoding="utf-8"), SECTION, "\n".join(lines)),
                           encoding="utf-8")

    with LOG_PATH.open(encoding="utf-8", newline="") as f:
        if next(csv.reader(f)) != LOG_COLUMNS:
            raise ValueError("Header log khác.")
    metrics = {f"{row.period}_{row.item}_{row.metric}": {"point": round(row.point, 6), "lo": round(row.lo, 6),
                                                          "hi": round(row.hi, 6)} for row in tab.itertuples()}
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=LOG_COLUMNS).writerow({
            "timestamp": now, "experiment": "m7c_bootstrap", "script": "scripts/bootstrap_report.py",
            "git_commit": commit, "git_dirty": dirty, "period_start": str(spans["in_sample"][0].date()),
            "period_end": str(spans["out_of_sample"][1].date()),
            "params": json.dumps({"block": BLOCK, "n_boot": N_BOOT, "seed": SEED, "level": LEVEL,
                                  "method": "circular block bootstrap", "pairs": PAIRS,
                                  "inputs": [str(p.relative_to(ROOT)).replace("\\", "/") for p in PERIODS.values()]},
                                 ensure_ascii=False),
            "metrics": json.dumps(metrics, ensure_ascii=False),
            "note": "Mốc 7c: bootstrap khối trên NAV đã commit (trong & ngoài mẫu), mô tả độ bất định; sau OOS",
        })
    print("\n".join(lines))


if __name__ == "__main__":
    main()
