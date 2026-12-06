"""Mốc 7b — chạy NGOÀI MẪU đúng một lần: 2025-01-01 → 2026-11-27 (phiên cuối của dữ liệu).

Chạy: python scripts/oos_report.py --out-of-sample
      python scripts/oos_report.py --out-of-sample --rerun-reason "..."   (CHỈ khi lần trước lỗi do bug và người
      dùng đã đồng ý chạy lại; lý do được ghi vào báo cáo và log)
Ghi: reports/out_of_sample.md, reports/out_of_sample/*.csv, reports/figures/oos_{nav,drawdown}.png và 1 dòng
     logs/experiments.csv (experiment m7b_oos).

Rào trước khi đọc dữ liệu: phải có cờ --out-of-sample; HEAD phải đúng commit của tag pre-oos (tag có trên origin)
và working tree sạch; log chưa có dòng m7b_oos (trừ khi có --rerun-reason).

Nội dung (KHÔNG đổi tham số hay code chiến lược; dùng nguyên bộ máy mốc 6 qua src/pipeline.py):
1. Backtest 3 chiến lược đã khai báo (config/backtest.yaml), chi phí ×1, vốn tiền mặt ở đầu giai đoạn; bản gộp
   và bản frictionless (đối chiếu với lợi suất gộp mốc 4/5 như mốc 6). Chuẩn VN30INDEX (chính), VNINDEX (phụ).
2. IC tháng của momentum và low-vol: tín hiệu 2024-12-31 → IC_LAST_SIGNAL (tháng sau phải trọn phiên; tháng
   11/2026 thiếu phiên 30/11 nên không vào IC).
3. VaR lịch sử 1 ngày 95% / 99% cuốn chiếu (risk_control.daily_var_backtest) + Kupiec / Christoffersen.
4. So sánh với trong mẫu: số trong mẫu đọc từ các file đã commit tại tag (reports/robustness, backtest, signals,
   risk_control); riêng VNINDEX trong mẫu tính lại bằng cùng hàm.
Mọi phép tính chạy xong mới ghi file; lỗi giữa chừng → không ghi gì.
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

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.tearsheet import AXIS, BENCH_COLOR, GRID, INK, SERIES, legend_below, style, subtitle  # noqa: E402
from src.backtest import (  # noqa: E402
    IN_SAMPLE,
    REASON_LABELS,
    check_period,
    holding_month_returns,
    performance_summary,
    run_backtest,
)
from src.data import returns  # noqa: E402
from src.evaluation import (  # noqa: E402
    forward_month_returns,
    group_returns,
    group_summary,
    ic_summary,
    information_coefficient,
)
from src.metrics import drawdown, relative_stats, return_summary  # noqa: E402
from src.pipeline import (  # noqa: E402
    build_market,
    load_configs,
    load_tables,
    point_in_time_universe,
    signal_dates,
    strategy_weights,
)
from src.risk_control import daily_var_backtest, level_label, monthly_gross_returns, var_backtest  # noqa: E402
from src.signals import SIGNAL_NAMES, month_end_dates, monthly_signals  # noqa: E402

OOS_START = pd.Timestamp("2025-01-01")
OOS_END = pd.Timestamp("2026-11-27")          # phiên cuối của dữ liệu (file CafeF đến 28/11/2026)
IC_LAST_SIGNAL = pd.Timestamp("2026-09-30")   # tháng sau (10/2026) trọn phiên; 11/2026 thiếu phiên 30/11
PARTIAL_MONTH_NOTE = "tháng 11/2026 thiếu phiên 30/11 (dữ liệu dừng ở 27/11/2026)"
TAG = "pre-oos"
EXPERIMENT = "m7b_oos"
BENCHMARKS = ["VN30", "VNINDEX"]               # VN30 chính, VNINDEX phụ (cột của index_close)
RECON_TOL = 1e-10

REPORT_PATH = ROOT / "reports" / "out_of_sample.md"
DETAIL_DIR = ROOT / "reports" / "out_of_sample"
FIG_DIR = ROOT / "reports" / "figures"
LOG_PATH = ROOT / "logs" / "experiments.csv"
BENCHMARK_GAPS_PATH = ROOT / "config" / "benchmark_gaps.csv"
IS_METRICS_PATH = ROOT / "reports" / "robustness" / "metrics.csv"
IS_SUMMARY_PATH = ROOT / "reports" / "backtest" / "summary.csv"
IS_IC_PATH = ROOT / "reports" / "signals" / "ic_monthly.csv"
IS_VAR_PATH = ROOT / "reports" / "risk_control" / "var_tests.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
BENCHMARK_GAPS_COLUMNS = ["index", "date", "reason", "source"]
RUNS = {"net": {}, "gross": {"zero_costs": True}, "frictionless": {"frictionless": True}}
LABELS = {
    "core_ew": "(a) Core · chia đều, không nhắm vol",
    "mom_erc_vt": "(b) Momentum · ERC, nhắm vol 15% — ứng viên chính",
    "mom_erc": "(c) Momentum · ERC, không nhắm vol",
    "VN30": "VN30INDEX (chỉ số giá, không cổ tức) — chuẩn chính",
    "VNINDEX": "VNINDEX (chỉ số giá, không cổ tức) — chuẩn phụ",
}
SHORT = {"core_ew": "(a)", "mom_erc_vt": "(b)", "mom_erc": "(c)", "VN30": "VN30", "VNINDEX": "VNINDEX"}
SIGNAL_LABELS = {"momentum": "Momentum 12-1", "low_vol": "Low-vol (−σ 252 phiên)"}
BENCH_STYLE = {"VN30": "--", "VNINDEX": ":"}
COMPARE_METRICS = ["cagr", "vol", "sharpe", "max_drawdown", "cost_ann", "turnover_ann", "var_rate_95", "var_rate_99"]


# ---------------------------------------------------------------------------
# Rào bảo vệ
# ---------------------------------------------------------------------------


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def check_git_lock(head: str, tag_commit: str, dirty: bool, tag_object: str, remote_object: str | None) -> None:
    """HEAD phải đúng commit của tag, working tree sạch, tag trên origin trùng tag cục bộ; sai → ValueError."""
    if head != tag_commit:
        raise ValueError(f"HEAD {head[:7]} khác commit của tag {TAG} ({tag_commit[:7]}). Code phải đúng bản đã khóa.")
    if dirty:
        raise ValueError("Working tree có thay đổi chưa commit; chỉ chạy ngoài mẫu trên bản đã khóa.")
    if remote_object != tag_object:
        raise ValueError(f"Tag {TAG} trên origin ({remote_object}) khác tag cục bộ ({tag_object}); push tag trước.")


def check_single_run(log: pd.DataFrame, rerun_reason: str | None) -> list[str]:
    """'Chạy đúng 1 lần': log đã có dòng m7b_oos mà không có lý do chạy lại → ValueError; có lý do mà chưa từng
    chạy → ValueError. Trả danh sách timestamp các lần chạy trước."""
    prev = log.loc[log["experiment"] == EXPERIMENT, "timestamp"].astype(str).tolist()
    reason = (rerun_reason or "").strip()
    if prev and not reason:
        raise ValueError(f"Đã chạy ngoài mẫu {len(prev)} lần ({prev}). Chạy lại cần --rerun-reason và sự đồng ý "
                         "của người dùng.")
    if reason and not prev:
        raise ValueError("Chưa có lần chạy ngoài mẫu nào; không dùng --rerun-reason.")
    return prev


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------


def load_benchmark_gaps(path=BENCHMARK_GAPS_PATH) -> pd.DataFrame:
    """Phiên chỉ số thiếu dòng (index, date, reason, source). Đủ cột, không ô trống, không trùng; sai → ValueError."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != BENCHMARK_GAPS_COLUMNS:
        raise ValueError(f"benchmark_gaps: cột phải là {BENCHMARK_GAPS_COLUMNS}, có {list(df.columns)}")
    for col in BENCHMARK_GAPS_COLUMNS:
        df[col] = df[col].str.strip()
        if (df[col] == "").any():
            raise ValueError(f"benchmark_gaps: cột {col} có ô trống.")
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    if df.duplicated(["index", "date"]).any():
        raise ValueError("benchmark_gaps: trùng (index, date).")
    return df


def benchmark_nav(level: pd.Series, nav_index: pd.DatetimeIndex, capital: float) -> pd.Series:
    """NAV chuẩn = capital × điểm / điểm phiên khởi đầu, trên lịch NAV của chiến lược; phiên không có điểm → NaN
    (không điền). Phiên khởi đầu không có điểm → ValueError."""
    lv = level.reindex(nav_index)
    if pd.isna(lv.iloc[0]):
        raise ValueError(f"{level.name}: không có điểm ở phiên khởi đầu {nav_index[0].date()}.")
    return capital * lv / lv.iloc[0]


def classify_benchmark_gaps(nav_bench: pd.Series, rejected_dates, declared_dates) -> pd.DataFrame:
    """Phân loại phiên chuẩn trống: 'cach_ly' (index_rejected) hoặc 'khai_bao_thieu_dong' (benchmark_gaps.csv).

    Phiên trống chưa khai báo, hoặc phiên khai báo (trong khoảng của nav_bench) mà có điểm → ValueError (bất
    thường mới: dừng, không điền). Trả bảng date, kind.
    """
    lo, hi = nav_bench.index[0], nav_bench.index[-1]
    rejected = set(pd.DatetimeIndex(rejected_dates))
    declared = {d for d in pd.DatetimeIndex(declared_dates) if lo <= d <= hi}
    missing = nav_bench.index[nav_bench.isna()]
    kinds = ["cach_ly" if d in rejected else ("khai_bao_thieu_dong" if d in declared else "CHUA_KHAI_BAO")
             for d in missing]
    out = pd.DataFrame({"date": missing, "kind": kinds})
    undeclared = [d.date() for d, k in zip(missing, kinds) if k == "CHUA_KHAI_BAO"]
    not_missing = sorted(d.date() for d in declared - set(missing))
    if undeclared or not_missing:
        raise ValueError(f"{nav_bench.name}: phiên trống chưa khai báo {undeclared}; phiên khai báo mà có điểm "
                         f"{not_missing}. Dừng để kiểm tra.")
    return out


def longest_gap(nav_bench: pd.Series) -> dict:
    """Đợt phiên trống liên tiếp dài nhất: số phiên, ngày đầu, ngày cuối (0 nếu không trống)."""
    miss = nav_bench.isna().to_numpy()
    best, start, i = (0, None, None), None, 0
    for i, m in enumerate(miss):
        if m and start is None:
            start = i
        if start is not None and (not m or i == len(miss) - 1):
            end = i if m else i - 1
            if end - start + 1 > best[0]:
                best = (end - start + 1, nav_bench.index[start], nav_bench.index[end])
            start = None
    return {"sessions": best[0], "first": best[1], "last": best[2]}


def gap_spans(nav_bench: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Các đoạn phiên trống liên tiếp (ngày đầu, ngày cuối) — để tô trên hình."""
    spans, start, prev = [], None, None
    for d, m in nav_bench.isna().items():
        if m and start is None:
            start = d
        if not m and start is not None:
            spans.append((start, prev))
            start = None
        prev = d
    if start is not None:
        spans.append((start, prev))
    return spans


# ---------------------------------------------------------------------------
# IC và so sánh trong / ngoài mẫu
# ---------------------------------------------------------------------------


def ic_signal_dates(cal: pd.DatetimeIndex, start, last_signal) -> pd.DatetimeIndex:
    """Phiên cuối tháng t có tháng sau ≥ tháng của start và t ≤ last_signal. Tháng sau của mọi t phải kết thúc
    trước tháng của phiên cuối dữ liệu (tháng trọn); sai → ValueError."""
    ends = month_end_dates(cal)
    fwd = ends.to_period("M") + 1
    out = ends[(fwd >= pd.Timestamp(start).to_period("M")) & (ends <= pd.Timestamp(last_signal))]
    if len(out) == 0:
        raise ValueError("Không có ngày tín hiệu nào cho IC.")
    if (out.to_period("M") + 1 >= cal[-1].to_period("M")).any():
        raise ValueError(f"Tháng sau của tín hiệu {out[-1].date()} chưa chắc trọn phiên (dữ liệu đến {cal[-1].date()}).")
    return out


def var_key(strategy: dict) -> tuple[str, str]:
    """(portfolio, variant) của var_tests.csv mốc 5 ứng với một chiến lược của backtest.yaml."""
    return f"{strategy['universe']}_{strategy['method']}", ("vol_target" if strategy["vol_target"] else "base")


def in_sample_values(metrics: pd.DataFrame, summary: pd.DataFrame, var_tests: pd.DataFrame, strategies: dict) -> dict:
    """Số trong mẫu theo khóa (chiến lược / chuẩn) từ các file đã commit: metrics.csv (7a), summary.csv (mốc 6,
    run = net), var_tests.csv (mốc 5, VaR lịch sử)."""
    out = {}
    mt = metrics.set_index("strategy")
    net = summary[summary["run"] == "net"].set_index("strategy")
    for key in mt.index:
        row = {k: float(mt.loc[key, k]) for k in ("cagr", "vol", "sharpe", "max_drawdown")}
        if key in strategies:
            row["cost_ann"] = float(net.loc[key, "cost_ann"])
            row["turnover_ann"] = float(net.loc[key, "turnover_ann"])
            port, variant = var_key(strategies[key])
            for level in (0.95, 0.99):
                sel = var_tests[(var_tests["portfolio"] == port) & (var_tests["variant"] == variant)
                                & (var_tests["method"] == "hist") & np.isclose(var_tests["level"], level)]
                if len(sel) != 1:
                    raise ValueError(f"var_tests.csv: không có đúng 1 dòng cho {port}/{variant}/hist/{level}.")
                row[f"var_rate_{level_label(level)}"] = float(sel["rate"].iloc[0])
        out[key] = row
    return out


def comparison_table(is_vals: dict, oos_vals: dict, metrics=COMPARE_METRICS) -> pd.DataFrame:
    """Bảng dài: item, metric, in_sample, out_of_sample, diff (= ngoài − trong); ô thiếu → NaN."""
    rows = []
    for item in oos_vals:
        for m in metrics:
            a = is_vals.get(item, {}).get(m, np.nan)
            b = oos_vals[item].get(m, np.nan)
            if pd.isna(a) and pd.isna(b):
                continue
            rows.append({"item": item, "metric": m, "in_sample": a, "out_of_sample": b, "diff": b - a})
    return pd.DataFrame(rows, columns=["item", "metric", "in_sample", "out_of_sample", "diff"])


# ---------------------------------------------------------------------------
# Định dạng, log
# ---------------------------------------------------------------------------


def pct(x, digits=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{x:.{digits}f}"


def money(x) -> str:
    return "—" if pd.isna(x) else f"{x / 1e6:,.1f}".replace(",", " ")


def _clean(d):
    if isinstance(d, dict):
        return {str(k): _clean(v) for k, v in d.items()}
    if isinstance(d, (list, tuple)):
        return [_clean(v) for v in d]
    if d is None or d is pd.NaT or (isinstance(d, float) and np.isnan(d)):
        return None
    if isinstance(d, pd.Timestamp):
        return str(d.date())
    if isinstance(d, (bool, np.bool_)):
        return bool(d)
    if isinstance(d, (int, np.integer)):
        return int(d)
    if isinstance(d, str):
        return d
    return float(f"{float(d):.6g}")


def append_log(row: dict) -> None:
    with LOG_PATH.open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    if header != LOG_COLUMNS:
        raise ValueError(f"Header {LOG_PATH} khác {LOG_COLUMNS}: {header}")
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=LOG_COLUMNS).writerow(row)


# ---------------------------------------------------------------------------
# Hình
# ---------------------------------------------------------------------------


def _end_labels(ax, series: dict, fmt) -> None:
    items = sorted(((s.dropna().iloc[-1], k) for k, s in series.items()), key=lambda x: x[0])
    lo, hi = ax.get_ylim()
    placed = []
    for y, k in items:
        p = y
        if placed and p - placed[-1] < 0.045 * (hi - lo):
            p = placed[-1] + 0.045 * (hi - lo)
        placed.append(p)
        ax.annotate(f"{SHORT[k]} {fmt(y)}", (series[k].dropna().index[-1], p), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=9, color=INK)


def plot_lines(data: dict, spans, path: Path, title: str, sub: str, ylabel: str, scale: float, fmt,
               ref_line: float) -> None:
    style()
    fig, ax = plt.subplots(figsize=(10, 5.2))
    for a, b in spans:
        ax.axvspan(a, b, color=GRID, alpha=0.8, lw=0)
    for k in SERIES:
        ax.plot(data[k].index, scale * data[k], color=SERIES[k], lw=1.8, label=LABELS[k])
    for k in BENCHMARKS:
        ax.plot(data[k].index, scale * data[k], color=BENCH_COLOR, lw=1.3, ls=BENCH_STYLE[k], label=LABELS[k])
    ax.axhline(ref_line, color=AXIS, lw=1)
    ax.set_ylabel(ylabel)
    ax.set_title(title, pad=22)
    subtitle(ax, sub)
    _end_labels(ax, {k: scale * v for k, v in data.items()}, fmt)
    legend_below(ax, ncol=2)
    ax.margins(x=0.1)
    fig.savefig(path)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Chạy
# ---------------------------------------------------------------------------


def parse_args():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out-of-sample", action="store_true", required=True,
                   help="Bắt buộc: xác nhận người dùng đã yêu cầu 'chạy ngoài mẫu'.")
    p.add_argument("--rerun-reason", default=None, help="Lý do chạy lại (chỉ khi đã có lần chạy trước).")
    return p.parse_args()


def main() -> None:
    # Sửa sau OOS (2026-12-06): console Windows mặc định cp1252 không in được tiếng Việt → lần chạy 7b dừng ở
    # print cuối (sau khi đã ghi xong mọi đầu ra). Không ảnh hưởng kết quả; không chạy lại.
    sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args()
    start, end = check_period(OOS_START, OOS_END, out_of_sample=args.out_of_sample)

    # --- Rào: bản đã khóa, chạy đúng 1 lần (TRƯỚC khi đọc dữ liệu) -----------------------------------
    head, tag_commit = git("rev-parse", "HEAD"), git("rev-parse", f"{TAG}^{{commit}}")
    tag_object = git("rev-parse", TAG)
    remote = git("ls-remote", "--tags", "origin", f"refs/tags/{TAG}")
    remote_object = remote.split()[0] if remote else None
    check_git_lock(head, tag_commit, bool(git("status", "--porcelain")), tag_object, remote_object)
    prev_runs = check_single_run(pd.read_csv(LOG_PATH), args.rerun_reason)
    run_no = len(prev_runs) + 1

    cfg = load_configs()
    bcfg, mcfg, ccfg, rcfg, scfg = cfg["backtest"], cfg["market"], cfg["risk_control"], cfg["risk"], cfg["signals"]
    ann, capital = bcfg["annualization"], bcfg["initial_capital"]
    strategies, keys, base = bcfg["strategies"], list(bcfg["strategies"]), bcfg["base_strategy"]
    if bcfg["benchmark"] != BENCHMARKS[0]:
        raise ValueError(f"Chuẩn chính trong backtest.yaml là {bcfg['benchmark']}, script giả định {BENCHMARKS[0]}.")

    # --- Niêm phong ở OOS_END: cắt ngay khi đọc ----------------------------------------------------------
    t = load_tables(end, cfg)
    cal, close_raw = t["cal"], t["close_raw"]
    if cal[-1] != OOS_END:
        raise ValueError(f"Phiên cuối dữ liệu là {cal[-1].date()}, script khóa OOS_END = {OOS_END.date()}.")

    # --- 1. Backtest -----------------------------------------------------------------------------------
    univ = point_in_time_universe(t, signal_dates(cal, start, end), cfg)
    sw = strategy_weights(t, univ, cfg)
    final_w, close_vn30 = sw["weights"], sw["close"]
    market = build_market(t, univ.columns, cfg)
    results, summary, recon_rows = {}, {}, []
    for key in keys:
        for run_name, kw in RUNS.items():
            bt = run_backtest(final_w[key], market, bcfg, mcfg, start, end, **kw)
            results[(key, run_name)] = bt
            summary[(key, run_name)] = performance_summary(bt, ann)
        fr = results[(key, "frictionless")]
        got = holding_month_returns(fr["nav"]["nav"], fr["schedule"])
        want = monthly_gross_returns(close_vn30, final_w[key], bcfg["cash_return"]).reindex(got.index)
        for d0, sig in fr["schedule"].items():
            held = final_w[key].loc[sig]
            held = held[held > 0].index
            no_price = list(held[close_raw.loc[d0, held].isna()])
            diff = got[sig] - want[sig]
            recon_rows.append({"strategy": key, "signal_date": sig, "exec_date": d0, "nav_return": got[sig],
                               "gross_return_m45": want[sig], "diff": diff, "no_price_at_d0": ";".join(no_price)})
            if not no_price and not abs(diff) <= RECON_TOL:
                raise ValueError(f"{key} {sig.date()}: NAV frictionless lệch lợi suất gộp {diff:.3e} > {RECON_TOL:.0e}.")
    recon = pd.DataFrame(recon_rows)
    sched = results[(base, "net")]["schedule"]
    nav_index = results[(base, "net")]["nav"].index
    navs = {key: results[(key, "net")]["nav"]["nav"] for key in keys}

    # --- Chuẩn: VN30 (chính), VNINDEX (phụ); khoảng trống phải đã khai báo ------------------------------
    gaps_cfg = load_benchmark_gaps()
    rej = t["index_rejected"]
    gap_tables, gap_long = {}, {}
    for b in BENCHMARKS:
        nb = benchmark_nav(t["index_close"][b].rename(b), nav_index, capital).rename(b)
        gap_tables[b] = classify_benchmark_gaps(nb, rej.loc[rej["index"] == b, "date"],
                                                gaps_cfg.loc[gaps_cfg["index"] == b, "date"]).assign(index=b)
        gap_long[b] = longest_gap(nb)
        navs[b] = nb

    stats = {k: return_summary(v, ann) for k, v in navs.items()}
    rel = {}
    for key in keys:
        if key != base:
            rel[(key, "vs_base")] = relative_stats(navs[key], navs[base], ann)
        for b in BENCHMARKS:
            rel[(key, f"vs_{b}")] = relative_stats(navs[key], navs[b], ann)

    # --- 2. IC (tháng sau trọn phiên) ------------------------------------------------------------------
    ic_dates = ic_signal_dates(cal, start, IC_LAST_SIGNAL)
    univ_ic = point_in_time_universe(t, ic_dates, cfg)
    sigs = monthly_signals(t["close_adj"], univ_ic, scfg)
    fwd = forward_month_returns(t["close_adj"], ic_dates).reindex(columns=univ_ic.columns).where(univ_ic)
    ev = scfg["evaluation"]
    ic_monthly = pd.DataFrame(index=ic_dates)
    ic_monthly["n_vn30"] = univ_ic.sum(axis=1)
    ic_res, group_tables = {}, []
    for name in SIGNAL_NAMES:
        sig = sigs[name].loc[ic_dates]
        ic_monthly[f"n_{name}"] = (sig.notna() & fwd.notna()).sum(axis=1)
        ic = information_coefficient(sig, fwd, ev["min_names"])
        ic_monthly[f"ic_{name}"] = ic
        groups = group_returns(sig, fwd, ev["n_groups"], ev["min_names"])
        group_tables.append(groups.add_prefix(f"{name}_g"))
        ic_res[name] = {"ic": ic_summary(ic), "groups": group_summary(groups)}
    ic_monthly.index.name = "signal_date"
    is_ic_monthly = pd.read_csv(IS_IC_PATH, index_col=0, parse_dates=True)
    is_ic = {name: ic_summary(is_ic_monthly[f"ic_{name}"]) for name in SIGNAL_NAMES}

    # --- 3. VaR lịch sử cuốn chiếu ---------------------------------------------------------------------
    daily = returns(close_vn30)
    var_rows, var_daily = [], []
    for key in keys:
        vb = daily_var_backtest(daily, final_w[key], rcfg, ccfg)
        var_daily.append(vb.assign(strategy=key))
        for level in ccfg["var_levels"]:
            lab = level_label(level)
            s = var_backtest(vb["port_return"], vb[f"var_hist_{lab}"], level)
            exc = vb[f"exceed_hist_{lab}"]
            var_rows.append({"strategy": key, "method": "hist", "level": level, **s,
                             "var_daily_mean": float(vb[f"var_hist_{lab}"].mean()),
                             "loss_when_exceed_mean": float(-vb.loc[exc, "port_return"].mean()) if exc.any() else np.nan})
    var_tab = pd.DataFrame(var_rows)
    var_daily = pd.concat(var_daily)

    # --- 4. So sánh với trong mẫu ----------------------------------------------------------------------
    is_vals = in_sample_values(pd.read_csv(IS_METRICS_PATH), pd.read_csv(IS_SUMMARY_PATH),
                               pd.read_csv(IS_VAR_PATH), strategies)
    # VNINDEX trong mẫu: tính lại cùng cách (lịch NAV mốc 6: phiên tín hiệu đầu → hết trong mẫu)
    is_start = signal_dates(cal, *IN_SAMPLE)[0]
    is_cal = cal[(cal >= is_start) & (cal <= IN_SAMPLE[1])]
    is_vnindex = benchmark_nav(t["index_close"]["VNINDEX"].rename("VNINDEX"), is_cal, capital).rename("VNINDEX")
    classify_benchmark_gaps(is_vnindex, rej.loc[rej["index"] == "VNINDEX", "date"],
                            gaps_cfg.loc[gaps_cfg["index"] == "VNINDEX", "date"])
    s_is = return_summary(is_vnindex, ann)
    is_vals["VNINDEX"] = {k: s_is[k] for k in ("cagr", "vol", "sharpe", "max_drawdown")}
    if not np.isclose(is_vals["VN30"]["cagr"], return_summary(
            benchmark_nav(t["index_close"]["VN30"].rename("VN30"), is_cal, capital), ann)["cagr"], rtol=1e-9):
        raise ValueError("VN30 trong mẫu tính lại khác reports/robustness/metrics.csv.")
    oos_vals = {}
    for k in [*keys, *BENCHMARKS]:
        row = {m: stats[k][m] for m in ("cagr", "vol", "sharpe", "max_drawdown")}
        if k in keys:
            row["cost_ann"] = summary[(k, "net")]["cost_ann"]
            row["turnover_ann"] = summary[(k, "net")]["turnover_ann"]
            for r in var_rows:
                if r["strategy"] == k:
                    row[f"var_rate_{level_label(r['level'])}"] = r["rate"]
        oos_vals[k] = row
    comp = comparison_table(is_vals, oos_vals)
    ic_comp = pd.DataFrame([{"item": name, "metric": m, "in_sample": is_ic[name][m],
                             "out_of_sample": ic_res[name]["ic"][m], "diff": ic_res[name]["ic"][m] - is_ic[name][m]}
                            for name in SIGNAL_NAMES for m in ("mean", "t_stat", "pct_positive", "n")])
    comp_all = pd.concat([comp, ic_comp.assign(item=lambda d: "ic_" + d["item"])], ignore_index=True)

    # ===================== Mọi phép tính xong — bắt đầu ghi =========================================
    now = datetime.now().isoformat(timespec="seconds")
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    nav_out = pd.DataFrame(index=nav_index)
    for key in keys:
        n_net, n_gross = results[(key, "net")]["nav"], results[(key, "gross")]["nav"]
        nav_out[f"{key}_nav"] = n_net["nav"]
        nav_out[f"{key}_nav_gross"] = n_gross["nav"]
        nav_out[f"{key}_cash"] = n_net["cash"]
        nav_out[f"{key}_exposure"] = n_net["exposure"]
        nav_out[f"{key}_cost"] = n_net["cost"]
    for b in BENCHMARKS:
        nav_out[f"{b}_nav"] = navs[b]
    nav_out.to_csv(DETAIL_DIR / "nav.csv", float_format="%.6f", date_format="%Y-%m-%d")

    def stack(part):
        df = pd.concat([results[(k, "net")][part].assign(strategy=k) for k in keys], ignore_index=True)
        return df[["strategy", *[c for c in df.columns if c != "strategy"]]]

    fmt = {"float_format": "%.8g", "date_format": "%Y-%m-%d", "index": False}
    stack("trades").to_csv(DETAIL_DIR / "trades.csv", **fmt)
    stack("blocked").to_csv(DETAIL_DIR / "blocked.csv", **fmt)
    stack("orders").to_csv(DETAIL_DIR / "orders.csv", **fmt)
    recon.to_csv(DETAIL_DIR / "reconciliation.csv", float_format="%.3e", date_format="%Y-%m-%d", index=False)
    pd.concat(gap_tables.values())[["index", "date", "kind"]].to_csv(DETAIL_DIR / "benchmark_gaps.csv", **fmt)
    flat = []
    for (key, run_name), s in summary.items():
        row = {"strategy": key, "run": run_name}
        for k, v in s.items():
            row.update({f"{k}_{kk}": vv for kk, vv in v.items()} if isinstance(v, dict) else {k: v})
        flat.append(row)
    pd.DataFrame(flat).to_csv(DETAIL_DIR / "summary.csv", **fmt)
    ic_monthly.to_csv(DETAIL_DIR / "ic_monthly.csv", float_format="%.6f", date_format="%Y-%m-%d")
    groups_all = pd.concat(group_tables, axis=1)
    groups_all.index.name = "signal_date"
    groups_all.to_csv(DETAIL_DIR / "groups_monthly.csv", float_format="%.6f", date_format="%Y-%m-%d")
    var_daily.rename_axis("date").reset_index().to_csv(DETAIL_DIR / "var_daily.csv", **fmt)
    var_tab.to_csv(DETAIL_DIR / "var_tests.csv", **fmt)
    comp_all.to_csv(DETAIL_DIR / "comparison.csv", **fmt)

    spans = gap_spans(navs["VN30"])
    sub_gap = "Vùng xám: phiên VN30INDEX không có điểm (CafeF thiếu dòng), không điền dữ liệu."
    plot_lines({k: v.astype(float) for k, v in navs.items()}, spans, FIG_DIR / "oos_nav.png",
               "NAV sau chi phí — NGOÀI MẪU 01/2025 – 27/11/2026",
               f"Vốn 10 tỷ đồng tiền mặt ngày {nav_index[0]:%d/%m/%Y}. Chỉ số là chỉ số giá. " + sub_gap,
               "NAV (tỷ đồng)", 1e-9, lambda v: f"{v:.2f}", ref_line=capital * 1e-9)
    dds = {k: drawdown(v).reindex(nav_index) for k, v in navs.items()}
    plot_lines(dds, spans, FIG_DIR / "oos_drawdown.png", "Drawdown so với đỉnh trước đó — NGOÀI MẪU",
               "NAV / đỉnh trước đó − 1, sau chi phí. " + sub_gap, "Drawdown (%)", 100, lambda v: f"{v:.1f}%", ref_line=0.0)

    # --- Báo cáo -------------------------------------------------------------------------------------
    rerun_text = ("0 (đây là lần chạy duy nhất)" if not prev_runs else
                  f"{len(prev_runs)} lần trước ({', '.join(prev_runs)}); lý do chạy lại lần này: {args.rerun_reason}")
    lines = [
        "# Kết quả NGOÀI MẪU — mốc 7b",
        "",
        f"**Chạy đúng 1 lần** (lần chạy số {run_no}). Số lần chạy lại: {rerun_text}.",
        "",
        f"- Tag `{TAG}`: commit `{tag_commit}` (tag object `{tag_object}`, đã có trên origin). Code và tham số khóa "
        "tại tag này TRƯỚC khi đọc dữ liệu ngoài mẫu; script dừng nếu HEAD khác tag hoặc working tree bẩn.",
        f"- Ngày chạy: {now}, `scripts/oos_report.py --out-of-sample`.",
        f"- Giai đoạn: {start.date()} → {end.date()} (phiên cuối của dữ liệu; {PARTIAL_MONTH_NOTE}). Dữ liệu cắt ở "
        f"{cal[-1].date()} ngay khi đọc.",
        f"- Tái cân bằng: {len(sched)} lần, tín hiệu {sched.iloc[0].date()} → {sched.iloc[-1].date()}, khớp ở close "
        f"phiên đầu tháng sau {sched.index[0].date()} → {sched.index[-1].date()}. NAV bắt đầu {nav_index[0].date()} = "
        f"{capital / 1e9:.0f} tỷ đồng tiền mặt (không nối tiếp danh mục trong mẫu). Tín hiệu và Σ dùng cửa sổ 252 "
        "phiên trước mỗi ngày tín hiệu (gồm dữ liệu 2024 — quá khứ).",
        "- Cùng bộ máy, luật giao dịch VN và chi phí ×1 như mốc 6 (`config/backtest.yaml`, `config/market.yaml` "
        "không đổi). Sharpe với lãi suất phi rủi ro 0. Báo cáo nêu số liệu nguyên trạng, không chọn lại chiến lược: "
        "(b) là ứng viên chính đã khai báo trước.",
        "",
        "## 1. Hiệu quả ngoài mẫu (sau chi phí)",
        "",
        "| Chiến lược | Lợi suất năm hóa | Tổng lợi suất | Vol | Sharpe | Sortino | Max drawdown | Đỉnh → đáy | Calmar "
        "| Tháng thắng | Exposure TB | Vòng quay/năm | Chi phí %NAV/năm |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for k in [*keys, *BENCHMARKS]:
        s = stats[k]
        extra = (f"| {num(summary[(k, 'net')]['exposure_mean'])} | {pct(summary[(k, 'net')]['turnover_ann'], 0)} "
                 f"| {pct(summary[(k, 'net')]['cost_ann'])} |") if k in keys else "| — | — | — |"
        lines.append(f"| {LABELS[k]} | {pct(s['cagr'])} | {pct(s['total_return'], 1)} | {pct(s['vol'])} "
                     f"| {num(s['sharpe'])} | {num(s['sortino'])} | {pct(s['max_drawdown'])} "
                     f"| {s['mdd_peak']:%d/%m/%Y} → {s['mdd_trough']:%d/%m/%Y} | {num(s['calmar'])} "
                     f"| {pct(s['monthly_win_rate'], 0)} " + extra)
    g = gap_long["VN30"]
    lines += [
        "",
        f"- Số phiên lợi suất: chiến lược {stats[base]['n_days']}; VN30INDEX {stats['VN30']['n_days']}, VNINDEX "
        f"{stats['VNINDEX']['n_days']} (lợi suất gộp qua phiên không có điểm).",
        f"- **Vol, Sharpe, Sortino của VN30INDEX bị méo:** {len(gap_tables['VN30'])} phiên không có điểm, trong đó "
        f"{g['sessions']} phiên liên tiếp {g['first']:%d/%m/%Y} → {g['last']:%d/%m/%Y} trở thành MỘT lợi suất gộp. "
        "Lợi suất năm hóa, tổng lợi suất dựa trên điểm đầu/cuối nên không bị ảnh hưởng; max drawdown có thể bỏ sót "
        "biến động trong khoảng trống. VNINDEX chỉ thiếu "
        f"{len(gap_tables['VNINDEX'])} phiên.",
        "- Chỉ số là chỉ số GIÁ, không gồm cổ tức; chiến lược định giá theo close_adj (gồm cổ tức) → so sánh với "
        "chỉ số thiên lệch có lợi cho chiến lược. So sánh công bằng là với (a).",
        "",
        "Gộp (chi phí = 0, cùng luật) và sau chi phí:",
        "",
        "| Chiến lược | Năm hóa gộp | Năm hóa sau chi phí | Chi phí ăn (điểm %/năm) | Sharpe gộp | Sharpe sau chi phí |",
        "|---|---|---|---|---|---|",
    ]
    for k in keys:
        gr, nt = summary[(k, "gross")], summary[(k, "net")]
        lines.append(f"| {LABELS[k]} | {pct(gr['cagr'])} | {pct(nt['cagr'])} | {pct(gr['cagr'] - nt['cagr'])} "
                     f"| {num(gr['sharpe'])} | {num(nt['sharpe'])} |")
    lines += [
        "",
        "So với chuẩn (cùng các phiên cả hai có giá trị; chủ động TB = TB (r − r_chuẩn) ngày × 252; TE = std × √252; "
        "IR = chủ động TB / TE):",
        "",
        "| Chiến lược | Chuẩn | Lợi suất vượt | Chủ động TB/năm | Tracking error | IR | Số phiên |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in keys:
        for which, label in (("vs_base", "(a) — so sánh công bằng"), ("vs_VN30", "VN30INDEX"), ("vs_VNINDEX", "VNINDEX")):
            r = rel.get((k, which))
            if r is not None:
                lines.append(f"| {LABELS[k]} | {label} | {pct(r['excess_cagr'])} | {pct(r['active_mean_ann'])} "
                             f"| {pct(r['tracking_error'])} | {num(r['info_ratio'])} | {r['n_days']} |")
    lines += [
        "",
        "Hình: `reports/figures/oos_nav.png`, `reports/figures/oos_drawdown.png`.",
        "",
        "## 2. So sánh trong mẫu và ngoài mẫu",
        "",
        "Trong mẫu: 2021-01-29 → 2024-12-31 (`reports/robustness/metrics.csv`, `reports/backtest/summary.csv`, "
        "`reports/risk_control/var_tests.csv` — các file đã commit tại tag; VNINDEX trong mẫu tính lại cùng cách). "
        f"Ngoài mẫu: {nav_index[0].date()} → {end.date()}. Chênh = ngoài − trong.",
        "",
        "| Chiến lược / chuẩn | Lợi suất năm hóa (trong → ngoài) | Vol | Sharpe | Max drawdown | Chi phí %NAV/năm "
        "| Vòng quay/năm | Tỷ lệ vượt VaR 95% | Tỷ lệ vượt VaR 99% |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    ct = comp.set_index(["item", "metric"])

    def cell(item, m, f):
        if (item, m) not in ct.index:
            return "—"
        r = ct.loc[(item, m)]
        return f"{f(r['in_sample'])} → {f(r['out_of_sample'])}"

    for k in [*keys, *BENCHMARKS]:
        lines.append(f"| {LABELS[k]} | {cell(k, 'cagr', pct)} | {cell(k, 'vol', pct)} | {cell(k, 'sharpe', num)} "
                     f"| {cell(k, 'max_drawdown', pct)} | {cell(k, 'cost_ann', pct)} "
                     f"| {cell(k, 'turnover_ann', lambda x: pct(x, 0))} | {cell(k, 'var_rate_95', pct)} "
                     f"| {cell(k, 'var_rate_99', pct)} |")
    lines += [
        "",
        "| Tín hiệu | IC TB (trong → ngoài) | t-stat | % tháng IC > 0 | Số tháng |",
        "|---|---|---|---|---|",
    ]
    for name in SIGNAL_NAMES:
        a, b = is_ic[name], ic_res[name]["ic"]
        lines.append(f"| {SIGNAL_LABELS[name]} | {num(a['mean'], 3)} → {num(b['mean'], 3)} "
                     f"| {num(a['t_stat'])} → {num(b['t_stat'])} | {pct(a['pct_positive'], 1)} → "
                     f"{pct(b['pct_positive'], 1)} | {a['n']} → {b['n']} |")
    lines += [
        "",
        "- Giai đoạn ngoài mẫu ngắn (~1,9 năm, "
        f"{len(sched)} lần tái cân bằng, {ic_res['momentum']['ic']['n']} tháng IC): sai số thống kê của mọi chỉ số "
        "ở đây lớn.",
        "",
        "## 3. IC ngoài mẫu",
        "",
        f"Tín hiệu phiên cuối tháng {ic_dates[0].date()} → {ic_dates[-1].date()} ({len(ic_dates)} tháng); lợi suất "
        "tháng sau từ close phiên đầu → close phiên cuối (01/2025 → 10/2026). Tháng 11/2026 KHÔNG vào IC vì thiếu "
        f"phiên 30/11. Rổ VN30 theo thời điểm; tham số `config/signals.yaml`; IC cần ≥ {ev['min_names']} mã; "
        f"{ev['n_groups']} nhóm hạng.",
        "",
        "| Tín hiệu | IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Số tháng | Nhóm 1 | Nhóm 2 | Nhóm 3 "
        "| Chênh 3 − 1 / tháng (t) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name in SIGNAL_NAMES:
        s, gs = ic_res[name]["ic"], ic_res[name]["groups"]
        gm = gs["group_mean"]
        lines.append(f"| {SIGNAL_LABELS[name]} | {num(s['mean'], 3)} | {num(s['std'], 3)} | {num(s['ic_ir'])} "
                     f"| {num(s['t_stat'])} | {pct(s['pct_positive'], 1)} | {s['n']} | "
                     + " | ".join(pct(gm[k]) for k in sorted(gm))
                     + f" | {pct(gs['spread_mean'])} ({num(gs['spread_t_stat'])}) |")
    lines += [
        "",
        "## 4. VaR lịch sử 1 ngày — backtest cuốn chiếu",
        "",
        "Như mốc 5: tỷ trọng cuối (đã nhân exposure) cố định trong tháng; VaR tại phiên liền trước mỗi phiên d (cửa "
        f"sổ {ccfg['var_window']} phiên, thống kê thứ tự); vượt khi r < −VaR. Phiên thứ 2 … cuối mỗi tháng nắm giữ, "
        f"đến {end.date()} ({PARTIAL_MONTH_NOTE}).",
        "",
        "| Chiến lược | Mức | Số phiên | Số lần vượt | Tỷ lệ vượt | Kỳ vọng | p Kupiec | p Christoffersen | p cc "
        "| VaR TB | Lỗ TB khi vượt |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in var_rows:
        lines.append(f"| {LABELS[r['strategy']]} | {pct(r['level'], 0)} | {r['n_obs']} | {r['n_exceed']} "
                     f"| {pct(r['rate'])} | {pct(r['expected'], 0)} | {num(r['p_pof'], 3)} | {num(r['p_ind'], 3)} "
                     f"| {num(r['p_cc'], 3)} | {pct(r['var_daily_mean'])} | {pct(r['loss_when_exceed_mean'])} |")
    lines += [
        "",
        "## 5. Chi phí và lệnh bị chặn",
        "",
        "| Chiến lược | Phí môi giới %NAV/năm | Thuế bán | Trượt giá | Tổng | Tổng (triệu đồng) | Số lệnh khớp | "
        + " | ".join(REASON_LABELS.values()) + " | Bán do hủy niêm yết |",
        "|---|---|---|---|---|---|---|" + "---|" * (len(REASON_LABELS) + 1),
    ]
    for k in keys:
        s = summary[(k, "net")]
        lines.append(f"| {LABELS[k]} | {pct(s['fee_ann'], 3)} | {pct(s['tax_ann'], 3)} | {pct(s['slippage_ann'], 3)} "
                     f"| {pct(s['cost_ann'], 3)} | {money(s['cost_total'])} | {s['n_trades']} | "
                     + " | ".join(str(s["blocked"][r]) for r in REASON_LABELS) + f" | {s['n_delist_sales']} |")
    max_diff = float(recon.loc[recon["no_price_at_d0"] == "", "diff"].abs().max())
    n_skip = int((recon["no_price_at_d0"] != "").sum())
    lines += [
        "",
        "## 6. Đối chiếu frictionless",
        "",
        f"Bản frictionless khớp lợi suất gộp mốc 4/5 (`risk_control.monthly_gross_returns`): sai lệch tuyệt đối lớn "
        f"nhất {max_diff:.2e} (ngưỡng {RECON_TOL:.0e}) trên {len(recon) - n_skip} (chiến lược, tháng); {n_skip} tháng "
        "bỏ qua vì mã có tỷ trọng không có giá ở phiên khớp.",
        "",
        "## 7. Khoảng trống benchmark",
        "",
        "| Chỉ số | Phiên không có điểm | Ô cách ly | Khai báo thiếu dòng | Đợt dài nhất |",
        "|---|---|---|---|---|",
    ]
    for b in BENCHMARKS:
        gt, gl = gap_tables[b], gap_long[b]
        longest = "—" if not gl["sessions"] else f"{gl['sessions']} phiên ({gl['first']:%d/%m/%Y} → {gl['last']:%d/%m/%Y})"
        lines.append(f"| {b} | {len(gt)} | {int((gt['kind'] == 'cach_ly').sum())} "
                     f"| {int((gt['kind'] == 'khai_bao_thieu_dong').sum())} | {longest} |")
    lines += [
        "",
        "Khai báo trong `config/benchmark_gaps.csv` (nguồn `reports/data_quality/calendar_diff.csv`, thêm trước tag); "
        "không điền dữ liệu, lợi suất gộp qua khoảng trống.",
        "",
        "## 8. Giới hạn dữ liệu ngoài mẫu đã biết",
        "",
        "- MWG 2025-07-24: ref_alt có sự kiện giả 10%; trọng tài chọn ref_price_cafef = close → lợi suất ngày đó 0% "
        "thay vì −1,4% (nhật ký, giới hạn 4).",
        "- Ngày thiếu dữ liệu toàn thị trường: 2025-02-03 (cả cổ phiếu và chỉ số), 2026-01-29/30 (cổ phiếu); phiên "
        "kế tiếp gộp lợi suất nhiều phiên, không điền.",
        "- OHL cách ly 05/05 → 08/05/2025 (78 dòng): không ảnh hưởng lợi suất (chỉ dùng close).",
        f"- {PARTIAL_MONTH_NOTE[0].upper() + PARTIAL_MONTH_NOTE[1:]}: có trong backtest và VaR, không có trong IC.",
        f"- VN30INDEX thiếu {len(gap_tables['VN30'])} phiên ({g['sessions']} phiên liên tiếp); chỉ số không gồm cổ tức.",
        "- Các giới hạn chung của dữ liệu (7 mã VN30 sàn \"CẦN TRA\", close CafeF nghi sai, sự kiện bị bỏ sót): xem "
        "`docs/NHAT_KY_DU_AN.md`.",
        "",
        "## 9. Giả định",
        "",
        "- Mọi giả định của mốc 6: khớp ATC tại close phiên đầu tháng, bán trước mua sau, lô 100 làm tròn xuống, "
        "T+2, ≤ 10% ADV, thử lại 5 phiên, cổ tức tái đầu tư không trừ thuế 5%, tiền mặt lợi suất 0.",
        "- Vốn bắt đầu từ tiền mặt ở đầu giai đoạn ngoài mẫu (chi phí xây danh mục đầu nằm trong giai đoạn).",
        "- Không đổi chiến lược, tham số hay ứng viên theo kết quả ở đây.",
        "",
        "Chi tiết: `reports/out_of_sample/` (nav, trades, blocked, orders, summary, reconciliation, benchmark_gaps, "
        f"ic_monthly, groups_monthly, var_daily, var_tests, comparison). Log: `logs/experiments.csv`, experiment "
        f"`{EXPERIMENT}`.",
        "",
    ]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    params = {
        "tag": TAG, "tag_commit": tag_commit, "tag_object": tag_object, "run_no": run_no,
        "previous_runs": prev_runs, "rerun_reason": args.rerun_reason,
        "ic_signals": [str(ic_dates[0].date()), str(ic_dates[-1].date())], "partial_month": PARTIAL_MONTH_NOTE,
        "exec_dates": [str(sched.index[0].date()), str(sched.index[-1].date())], "n_rebalances": len(sched),
        "strategies": strategies, "benchmarks": BENCHMARKS, "cost_scale": 1.0,
    }
    metrics = {
        "performance": {k: {m: stats[k][m] for m in ("total_return", "cagr", "vol", "sharpe", "max_drawdown", "n_days")}
                        for k in stats},
        "costs": {k: {m: summary[(k, "net")][m] for m in ("cost_ann", "turnover_ann", "exposure_mean", "n_trades")}
                  for k in keys},
        "gross_cagr": {k: summary[(k, "gross")]["cagr"] for k in keys},
        "relative": {f"{k}_{w}": {m: r[m] for m in ("excess_cagr", "info_ratio")} for (k, w), r in rel.items()},
        "ic": {name: ic_res[name]["ic"] for name in SIGNAL_NAMES},
        "var_hist": {f"{r['strategy']}_{level_label(r['level'])}": {m: r[m] for m in ("n_obs", "n_exceed", "rate", "p_pof")}
                     for r in var_rows},
        "benchmark_gaps": {b: {"n": len(gap_tables[b]), "longest": gap_long[b]["sessions"]} for b in BENCHMARKS},
        "reconciliation_max_abs_diff": max_diff,
    }
    append_log({
        "timestamp": now, "experiment": EXPERIMENT, "script": "scripts/oos_report.py",
        "git_commit": head[:7], "git_dirty": False,
        "period_start": str(start.date()), "period_end": str(end.date()),
        "params": json.dumps(_clean(params), ensure_ascii=False),
        "metrics": json.dumps(_clean(metrics), ensure_ascii=False),
        "note": f"Mốc 7b: NGOÀI MẪU lần {run_no}, tag {TAG}; 3 chiến lược đã khai báo + VN30/VNINDEX, IC, VaR lịch sử; "
                "kết quả nguyên trạng",
    })
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)}, {DETAIL_DIR.relative_to(ROOT)}/, hình oos_*.png và 1 dòng log.")
    print("\n".join(lines[lines.index("## 1. Hiệu quả ngoài mẫu (sau chi phí)"):lines.index("## 3. IC ngoài mẫu")]))


if __name__ == "__main__":
    main()
