"""Mốc 7c — bảng phân bổ MÔ TẢ ngoài mẫu từ tỷ trọng THỰC (sau OOS; không chạy lại backtest).

Chạy: python scripts/oos_allocation.py --out-of-sample
Đọc: reports/out_of_sample/{trades,nav}.csv (đầu ra lần chạy tại tag pre-oos) + lợi suất close_adj (data.returns)
     các mã đã giao dịch.
Ghi: mục "## 11. Phân bổ (sau OOS)" trong reports/out_of_sample.md (thay mục cũ nếu có; mục 1–10 giữ nguyên),
     reports/out_of_sample/allocation_{latest,top_mean,daily_weights}.csv, 1 dòng logs/experiments.csv
     (m7c_allocation).

Dựng lại giá trị từng mã đúng kế toán của src/backtest.py: mỗi phiên V_i ← V_i·(1 + r_i) (r NaN → 0), rồi áp các
lệnh của phiên: mua V_i += q·P, bán V_i −= q·P (không âm). Kiểm chứng: Σ V_i = NAV − tiền mặt của nav.csv mọi
phiên, sai lệch tương đối > TOL → dừng. Tỷ trọng = V_i / NAV.
"""

import argparse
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

from scripts.oos_explain import replace_section  # noqa: E402
from scripts.oos_report import OOS_END, OOS_START  # noqa: E402
from src.backtest import check_period  # noqa: E402
from src.data import returns  # noqa: E402
from src.pipeline import load_configs, load_tables  # noqa: E402

DETAIL_DIR = ROOT / "reports" / "out_of_sample"
REPORT_PATH = ROOT / "reports" / "out_of_sample.md"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = ["timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
               "params", "metrics", "note"]
SECTION = "## 11. Phân bổ (sau OOS)"
STRATEGIES = ["core_ew", "mom_erc_vt", "mom_erc"]
SHORT = {"core_ew": "(a)", "mom_erc_vt": "(b)", "mom_erc": "(c)"}
TOL = 1e-6
TOP_N = 10
DUST_SHARES = 1e-3   # phần dư < 0,001 CP sau lệnh bán = đã bán hết


def reconstruct_values(trades: pd.DataFrame, rets: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Giá trị cuối phiên của từng mã (dates × mã) theo kế toán backtest: V ← V·(1 + r) rồi áp lệnh của phiên
    (cột date, ticker, side ∈ {buy, sell}, qty, price). Phiên đầu của `dates` là phiên khởi đầu (chưa có vị thế,
    không áp lợi suất). Lệnh ngoài `dates` hoặc mã thiếu trong rets → lỗi."""
    tickers = sorted(trades["ticker"].unique())
    missing = set(tickers) - set(rets.columns)
    if missing:
        raise ValueError(f"Thiếu lợi suất của {sorted(missing)}.")
    if not set(trades["date"]).issubset(set(dates)):
        raise ValueError("Có lệnh ngoài lịch NAV.")
    r = rets.reindex(index=dates, columns=tickers).fillna(0.0).to_numpy()
    pos = {t: j for j, t in enumerate(tickers)}
    by_day = {d: g for d, g in trades.groupby("date")}
    v = np.zeros(len(tickers))
    out = np.zeros((len(dates), len(tickers)))
    for k, d in enumerate(dates):
        if k > 0:
            v = v * (1.0 + r[k])
        if d in by_day:
            for row in by_day[d].itertuples(index=False):
                j, notional = pos[row.ticker], float(row.qty) * float(row.price)
                if row.side == "buy":
                    v[j] += notional
                elif row.side == "sell":
                    v[j] = max(v[j] - notional, 0.0)
                    # Bán hết (kể cả CP lẻ sau sự kiện quyền): trades.csv lưu qty 8 chữ số có nghĩa nên còn dư
                    # một phần rất nhỏ của 1 CP; dư < DUST_SHARES CP coi là 0.
                    if v[j] < DUST_SHARES * float(row.price):
                        v[j] = 0.0
                else:
                    raise ValueError(f"side lạ: {row.side!r}")
        out[k] = v
    return pd.DataFrame(out, index=dates, columns=tickers)


def check_against_nav(values: pd.DataFrame, nav: pd.Series, cash: pd.Series, tol: float = TOL) -> float:
    """Sai lệch tương đối lớn nhất giữa Σ V và NAV − tiền mặt (chia cho NAV); > tol → ValueError."""
    diff = float(((values.sum(axis=1) - (nav - cash)).abs() / nav).max())
    if not diff <= tol:
        raise ValueError(f"Giá trị dựng lại lệch NAV − tiền mặt {diff:.3e} > {tol:.0e}. Dừng để kiểm tra.")
    return diff


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def pct(x, digits=2) -> str:
    return "—" if pd.isna(x) or x == 0 else f"{100 * x:.{digits}f}%"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out-of-sample", action="store_true", required=True)
    args = p.parse_args()
    start, end = check_period(OOS_START, OOS_END, out_of_sample=args.out_of_sample)

    trades = pd.read_csv(DETAIL_DIR / "trades.csv", parse_dates=["date", "order_date"])
    nav = pd.read_csv(DETAIL_DIR / "nav.csv", index_col=0, parse_dates=True)
    t = load_tables(end, load_configs())
    if t["cal"][-1] != OOS_END or nav.index[-1] != OOS_END:
        raise ValueError("Phiên cuối dữ liệu / nav.csv khác OOS_END.")
    rets = returns(t["close_adj"].reindex(columns=sorted(trades["ticker"].unique())))

    weights, diffs, latest_rows = {}, {}, {}
    exec_last = trades.loc[trades["kind"] == "rebalance", "order_date"].max()
    for key in STRATEGIES:
        vals = reconstruct_values(trades[trades["strategy"] == key], rets, nav.index)
        diffs[key] = check_against_nav(vals, nav[f"{key}_nav"], nav[f"{key}_cash"])
        weights[key] = vals.div(nav[f"{key}_nav"], axis=0)
    # Kỳ gần nhất: cuối phiên khớp đầu tháng cuối cùng (sau lệnh của phiên đó)
    latest = pd.DataFrame({key: weights[key].loc[exec_last] for key in STRATEGIES}).fillna(0.0)
    latest = latest[(latest > 0).any(axis=1)]
    latest = latest.loc[latest.max(axis=1).sort_values(ascending=False).index]
    cash_latest = {key: float(nav.loc[exec_last, f"{key}_cash"] / nav.loc[exec_last, f"{key}_nav"]) for key in STRATEGIES}
    held_days = nav.index[1:]   # bỏ phiên khởi đầu (toàn tiền mặt)
    top = {key: weights[key].loc[held_days].mean().sort_values(ascending=False).head(TOP_N) for key in STRATEGIES}

    # --- Ghi -----------------------------------------------------------------------------------------
    latest.rename_axis("ticker").to_csv(DETAIL_DIR / "allocation_latest.csv", float_format="%.6g")
    pd.DataFrame([{"strategy": key, "rank": i + 1, "ticker": tk, "weight_mean": w}
                  for key in STRATEGIES for i, (tk, w) in enumerate(top[key].items())]).to_csv(
        DETAIL_DIR / "allocation_top_mean.csv", float_format="%.6g", index=False)
    pd.concat({key: weights[key] for key in STRATEGIES}, axis=1).to_csv(
        DETAIL_DIR / "allocation_daily_weights.csv", float_format="%.6g", date_format="%Y-%m-%d")
    commit, dirty = git("rev-parse", "--short", "HEAD"), bool(git("status", "--porcelain"))
    now = datetime.now().isoformat(timespec="seconds")
    lines = [
        SECTION,
        "",
        f"*Thêm SAU khi chạy ngoài mẫu bằng `scripts/oos_allocation.py` (commit `{commit}`"
        f"{', có thay đổi chưa commit' if dirty else ''}, {now}). Mô tả; không chạy lại backtest, không đổi chiến lược.*",
        "",
        "Tỷ trọng THỰC = giá trị từng mã / NAV, dựng lại từ `trades.csv` theo đúng kế toán của bộ máy (V ← V·(1 + r) "
        "mỗi phiên, cộng/trừ q·P khi khớp lệnh). Kiểm chứng: Σ giá trị = NAV − tiền mặt của `nav.csv` ở mọi phiên, "
        "sai lệch tương đối lớn nhất " + ", ".join(f"{SHORT[k]} {diffs[k]:.1e}" for k in STRATEGIES) + ".",
        "",
        f"### Danh mục tại cuối phiên khớp gần nhất ({exec_last:%d/%m/%Y}, tín hiệu cuối 10/2026)",
        "",
        "| Mã | (a) Core · chia đều | (b) Momentum · ERC, nhắm vol 15% | (c) Momentum · ERC |",
        "|---|---:|---:|---:|",
    ]
    for tk, row in latest.iterrows():
        lines.append(f"| {tk} | " + " | ".join(pct(row[k]) for k in STRATEGIES) + " |")
    lines += [
        f"| **Số mã** | " + " | ".join(str(int((latest[k] > 0).sum())) for k in STRATEGIES) + " |",
        f"| **Cổ phiếu (exposure)** | " + " | ".join(pct(latest[k].sum()) for k in STRATEGIES) + " |",
        f"| **Tiền mặt** | " + " | ".join(pct(cash_latest[k]) for k in STRATEGIES) + " |",
        "",
        f"- (b) nhắm vol 15%: exposure {pct(latest['mom_erc_vt'].sum())}, tiền mặt {pct(cash_latest['mom_erc_vt'])} "
        "tại phiên này. Tiền mặt của (a), (c) là phần dư do làm tròn lô.",
        "- Lệnh chưa khớp hết ở phiên này được thử lại các phiên sau (xem `orders.csv`).",
        "",
        f"### {TOP_N} mã có tỷ trọng thực TB lớn nhất ngoài mẫu",
        "",
        f"TB theo ngày, {held_days[0]:%d/%m/%Y} → {held_days[-1]:%d/%m/%Y} (tỷ trọng 0 khi không nắm).",
        "",
        "| # | (a) mã | (a) tỷ trọng TB | (b) mã | (b) tỷ trọng TB | (c) mã | (c) tỷ trọng TB |",
        "|---:|---|---:|---|---:|---|---:|",
    ]
    for i in range(TOP_N):
        cells = []
        for k in STRATEGIES:
            tk, w = list(top[k].items())[i]
            cells += [tk, pct(w)]
        lines.append(f"| {i + 1} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Chi tiết: `reports/out_of_sample/allocation_latest.csv`, `allocation_top_mean.csv`, "
        "`allocation_daily_weights.csv`. Log: `logs/experiments.csv`, experiment `m7c_allocation`.",
    ]
    REPORT_PATH.write_text(replace_section(REPORT_PATH.read_text(encoding="utf-8"), SECTION, "\n".join(lines)),
                           encoding="utf-8")
    with LOG_PATH.open(encoding="utf-8", newline="") as f:
        if next(csv.reader(f)) != LOG_COLUMNS:
            raise ValueError("Header log khác.")
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=LOG_COLUMNS).writerow({
            "timestamp": now, "experiment": "m7c_allocation", "script": "scripts/oos_allocation.py",
            "git_commit": commit, "git_dirty": dirty, "period_start": str(start.date()), "period_end": str(end.date()),
            "params": json.dumps({"latest_exec": str(exec_last.date()), "top_n": TOP_N, "tol": TOL}, ensure_ascii=False),
            "metrics": json.dumps({"nav_check_max_rel_diff": {k: float(f"{v:.3g}") for k, v in diffs.items()},
                                   "latest_exposure": {k: round(float(latest[k].sum()), 6) for k in STRATEGIES},
                                   "latest_n_names": {k: int((latest[k] > 0).sum()) for k in STRATEGIES}},
                                  ensure_ascii=False),
            "note": "Mốc 7c: phân bổ thực dựng lại từ trades.csv, kiểm chứng với NAV; mô tả, sau OOS",
        })
    print("\n".join(lines))


if __name__ == "__main__":
    main()
