"""Báo cáo backtest mốc 6 theo luật giao dịch Việt Nam — mặc định CHỈ trong mẫu 2021-02-01 → 2024-12-31.

Chạy: python scripts/backtest_report.py                     (trong mẫu)
      python scripts/backtest_report.py --start ... --end ... --out-of-sample   (CHỈ mốc 7, khi người dùng nói
      "chạy ngoài mẫu"; ghi ra reports/backtest_oos*)
Ghi: reports/backtest.md, reports/backtest/{nav,trades,blocked,orders,summary,reconciliation,benchmark_gaps}.csv
     và thêm một dòng
     vào logs/experiments.csv.

Niêm phong: bars, bars_extra, index_close bị cắt ở ngày kết thúc NGAY sau khi đọc, trước mọi tính toán; ngày hủy
niêm yết sau ngày kết thúc bị bỏ. Tỷ trọng: tầng 4 (mốc 4, Σ Ledoit–Wolf) × exposure tầng 5 (mốc 5, Σ EWMA) tại
phiên cuối tháng t; khớp ở close phiên đầu tiên tháng sau (src/backtest.py).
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

from src.backtest import (  # noqa: E402
    IN_SAMPLE,
    REASON_LABELS,
    check_period,
    holding_month_returns,
    load_backtest_config,
    make_market,
    performance_summary,
    relative_stats,
    run_backtest,
)
from src.config import load_market_config  # noqa: E402
from src.data import flags as trade_flags  # noqa: E402
from src.data import returns, to_wide, universe  # noqa: E402
from src.loaders import PROCESSED_DIR, load_processed  # noqa: E402
from src.portfolio import load_portfolio_config, monthly_portfolios  # noqa: E402
from src.risk_control import load_risk_control_config, monthly_gross_returns, monthly_risk_control  # noqa: E402
from src.risk_model import load_risk_config, monthly_cov  # noqa: E402
from src.signals import load_signal_config, month_end_dates  # noqa: E402

BENCHMARK_GAPS_PATH = ROOT / "config" / "benchmark_gaps.csv"
BENCHMARK_GAPS_COLUMNS = ["index", "date", "reason", "source"]
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
RECON_TOL = 1e-10
STRATEGY_LABELS = {
    "core_ew": "(a) Core · chia đều, không nhắm vol",
    "mom_erc_vt": "(b) Momentum · ERC, nhắm vol 15%",
    "mom_erc": "(c) Momentum · ERC, không nhắm vol",
}
RUNS = {"net": {}, "gross": {"zero_costs": True}, "frictionless": {"frictionless": True}}
STATUS_LABELS = {
    "filled": "khớp đủ", "partial_cancelled": "khớp một phần, hủy phần còn lại", "cancelled": "hủy (không khớp)",
    "cancelled_new_period": "hủy do kỳ mới", "cancelled_delisted": "hủy do hủy niêm yết",
    "nothing_to_trade": "không cần giao dịch", "open_at_end": "còn mở khi hết dữ liệu",
}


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
    return "—" if x is None or pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{x:.{digits}f}"


def money(x) -> str:
    return "—" if pd.isna(x) else f"{x / 1e6:,.1f}".replace(",", " ")


def _clean(d):
    """Số numpy → float Python, làm tròn, NaN → None, ngày → chuỗi (để ghi JSON)."""
    if isinstance(d, dict):
        return {str(k): _clean(v) for k, v in d.items()}
    if d is None or (isinstance(d, float) and np.isnan(d)):
        return None
    if isinstance(d, pd.Timestamp):
        return str(d.date())
    if isinstance(d, (bool, np.bool_)):
        return bool(d)
    if isinstance(d, (int, np.integer)):
        return int(d)
    return float(f"{float(d):.6g}")


def parse_args():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--start", default=str(IN_SAMPLE[0].date()))
    p.add_argument("--end", default=str(IN_SAMPLE[1].date()))
    p.add_argument("--out-of-sample", action="store_true",
                   help="Cho phép khoảng sau 2024-12-31 (CHỈ mốc 7, khi người dùng nói 'chạy ngoài mẫu').")
    a = p.parse_args()
    start, end = check_period(a.start, a.end, a.out_of_sample)  # rào niêm phong, trước khi đọc dữ liệu
    return start, end, a.out_of_sample


def load_benchmark_gaps(path=BENCHMARK_GAPS_PATH) -> pd.DataFrame:
    """Đọc danh sách phiên chỉ số thiếu dòng trong file CafeF (index, date, reason, source); ngày YYYY-MM-DD.

    Chỉ ghi nhận, KHÔNG điền dữ liệu. Đủ cột, không ô trống, không trùng (index, date); sai → ValueError.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != BENCHMARK_GAPS_COLUMNS:
        raise ValueError(f"benchmark_gaps: cột phải là {BENCHMARK_GAPS_COLUMNS}, có {list(df.columns)}")
    for col in BENCHMARK_GAPS_COLUMNS:
        df[col] = df[col].str.strip()
        if (df[col] == "").any():
            raise ValueError(f"benchmark_gaps: cột {col} có ô trống:\n{df[df[col] == '']}")
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    if df.duplicated(["index", "date"]).any():
        raise ValueError(f"benchmark_gaps: trùng (index, date):\n{df[df.duplicated(['index', 'date'], keep=False)]}")
    return df


def main() -> None:
    start, end, oos = parse_args()
    tag = "backtest_oos" if oos else "backtest"
    report_path = ROOT / "reports" / f"{tag}.md"
    detail_dir = ROOT / "reports" / tag
    experiment = "m7_backtest_oos" if oos else "m6_backtest"

    bcfg = load_backtest_config()
    mcfg = load_market_config()
    ccfg = load_risk_control_config()
    pcfg = load_portfolio_config()
    scfg = load_signal_config()
    rcfg = load_risk_config()
    ann = bcfg["annualization"]
    if ccfg["cash_return"] != bcfg["cash_return"]:
        raise ValueError("cash_return của backtest.yaml và risk_control.yaml khác nhau.")
    t = load_processed(["bars", "bars_extra", "listings", "index_membership", "index_close", "index_rejected"],
                       PROCESSED_DIR)

    # --- Niêm phong: cắt dữ liệu ngay khi đọc --------------------------------------------------------
    bars = t["bars"][t["bars"]["date"] <= end].reset_index(drop=True)
    extra = t["bars_extra"][t["bars_extra"]["date"] <= end].reset_index(drop=True)
    index_close = t["index_close"][t["index_close"].index <= end]
    listings = t["listings"].copy()
    listings.loc[listings["delist_date"] > end, "delist_date"] = pd.NaT   # không dùng thông tin sau end

    wide = to_wide(bars, mcfg)
    close_adj, close_raw = wide["close_adj"], wide["close_raw"]
    cal = close_adj.index
    if cal[-1].to_period("M") != end.to_period("M"):
        raise ValueError(f"Phiên cuối dữ liệu sau khi cắt là {cal[-1].date()}, không thuộc tháng {end:%m/%Y}.")
    if scfg["universe_index"] != rcfg["universe_index"]:
        raise ValueError("Rổ của tín hiệu và của Σ khác nhau.")

    ends = month_end_dates(cal)
    fwd_month = ends.to_period("M") + 1
    dates = ends[(fwd_month >= start.to_period("M")) & (fwd_month <= end.to_period("M"))]
    univ = universe(t["index_membership"], dates, rcfg["universe_index"])
    tickers = univ.columns
    close_vn30 = close_adj.reindex(columns=tickers)
    daily = returns(close_vn30)

    # --- Tỷ trọng cuối: tầng 4 (mốc 4) × exposure tầng 5 (mốc 5) ------------------------------------
    port = monthly_portfolios(close_vn30, univ, scfg, rcfg, pcfg)
    covs = monthly_cov(close_vn30, univ, rcfg, methods=("ewma",))["ewma"]
    sigmas = {d: covs[d]["sigma"] for d in dates}
    final_w = {}
    for key, s in bcfg["strategies"].items():
        res = monthly_risk_control(daily, port["weights"][(s["universe"], s["method"])], sigmas, rcfg, ccfg,
                                   vol_target=s["vol_target"])
        final_w[key] = res["weights"]

    # --- Dữ liệu thị trường cho bộ máy ---------------------------------------------------------------
    value = extra.pivot(index="date", columns="ticker", values=bcfg["adv_source"]).reindex(index=cal, columns=tickers)
    fl = trade_flags(bars, listings, mcfg)
    delist = listings.set_index("ticker")["delist_date"].reindex(tickers)
    market = make_market(close_raw.reindex(columns=tickers), close_vn30, value,
                         mcfg["liquidity"]["adv_window"], fl, delist)

    results, summary, recon_rows = {}, {}, []
    for key in bcfg["strategies"]:
        for run_name, kw in RUNS.items():
            bt = run_backtest(final_w[key], market, bcfg, mcfg, start, end, **kw)
            results[(key, run_name)] = bt
            summary[(key, run_name)] = performance_summary(bt, ann)

        # Đối chiếu: bản frictionless phải khớp lợi suất gộp mốc 4/5 (tháng có mã thiếu giá ở d0 liệt kê riêng).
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
                raise ValueError(f"{key} {sig.date()}: NAV frictionless lệch lợi suất gộp mốc 4/5 {diff:.3e} "
                                 f"> {RECON_TOL:.0e}. Dừng để kiểm tra.")
    recon = pd.DataFrame(recon_rows)

    # --- Benchmark VN30INDEX -------------------------------------------------------------------------
    first_nav = results[(bcfg["base_strategy"], "net")]["nav"]
    s0 = first_nav.index[0]
    bench_level = index_close[bcfg["benchmark"]].reindex(first_nav.index)
    if pd.isna(bench_level[s0]):
        raise ValueError(f"{bcfg['benchmark']} không có điểm ở phiên khởi đầu {s0.date()}.")
    nav_bench = bcfg["initial_capital"] * bench_level / bench_level[s0]
    bench_r = (nav_bench.dropna() / nav_bench.dropna().shift(1) - 1).iloc[1:]
    nb = nav_bench.dropna()
    years_b = len(bench_r) / ann
    bench = {
        "total_return": float(nb.iloc[-1] / nb.iloc[0] - 1),
        "cagr": float((nb.iloc[-1] / nb.iloc[0]) ** (1 / years_b) - 1),
        "vol": float(bench_r.std(ddof=1) * np.sqrt(ann)),
        "sharpe": float(bench_r.mean() * ann / (bench_r.std(ddof=1) * np.sqrt(ann))),
        "max_drawdown": float((nb / nb.cummax() - 1).min()),
    }
    # Phiên chuẩn trống phải là ô cách ly (index_rejected) hoặc đã khai báo trong config/benchmark_gaps.csv;
    # khác → bất thường mới, dừng (không điền dữ liệu).
    rej = t["index_rejected"]
    rej_dates = set(rej.loc[rej["index"] == bcfg["benchmark"], "date"])
    gaps_cfg = load_benchmark_gaps()
    gaps_cfg = gaps_cfg[(gaps_cfg["index"] == bcfg["benchmark"]) & (gaps_cfg["date"] >= s0) & (gaps_cfg["date"] <= end)]
    declared = set(gaps_cfg["date"])
    missing_b = nav_bench.index[nav_bench.isna()]
    bench_gaps = pd.DataFrame({
        "date": missing_b,
        "kind": ["cach_ly" if d in rej_dates else ("khai_bao_thieu_dong" if d in declared else "CHUA_KHAI_BAO")
                 for d in missing_b],
    })
    undeclared = bench_gaps.loc[bench_gaps["kind"] == "CHUA_KHAI_BAO", "date"]
    not_missing = sorted(declared - set(missing_b))
    if len(undeclared) or not_missing:
        raise ValueError(f"{bcfg['benchmark']}: phiên trống chưa khai báo trong config/benchmark_gaps.csv: "
                         f"{[d.date() for d in undeclared]}; phiên khai báo mà có điểm: {[d.date() for d in not_missing]}. "
                         "Dừng để kiểm tra.")
    bench["n_missing_days"] = len(bench_gaps)
    bench["n_quarantined_days"] = int((bench_gaps["kind"] == "cach_ly").sum())

    base = bcfg["base_strategy"]
    rel = {}
    for key in bcfg["strategies"]:
        nav = results[(key, "net")]["nav"]["nav"]
        rel[(key, "vs_base")] = relative_stats(nav, results[(base, "net")]["nav"]["nav"], ann) if key != base else None
        rel[(key, "vs_bench")] = relative_stats(nav, nav_bench, ann)

    # --- Ghi file chi tiết ---------------------------------------------------------------------------
    detail_dir.mkdir(parents=True, exist_ok=True)
    nav_out = pd.DataFrame(index=first_nav.index)
    for key in bcfg["strategies"]:
        n_net, n_gross = results[(key, "net")]["nav"], results[(key, "gross")]["nav"]
        nav_out[f"{key}_nav"] = n_net["nav"]
        nav_out[f"{key}_nav_gross"] = n_gross["nav"]
        nav_out[f"{key}_cash"] = n_net["cash"]
        nav_out[f"{key}_exposure"] = n_net["exposure"]
        nav_out[f"{key}_cost"] = n_net["cost"]
    nav_out[f"{bcfg['benchmark']}_nav"] = nav_bench
    nav_out.to_csv(detail_dir / "nav.csv", float_format="%.6f", date_format="%Y-%m-%d")

    def stack(part):
        frames = [results[(k, "net")][part].assign(strategy=k) for k in bcfg["strategies"]]
        df = pd.concat(frames, ignore_index=True)
        return df[["strategy", *[c for c in df.columns if c != "strategy"]]]

    fmt = {"float_format": "%.6f", "date_format": "%Y-%m-%d", "index": False}
    stack("trades").to_csv(detail_dir / "trades.csv", **fmt)
    stack("blocked").to_csv(detail_dir / "blocked.csv", **fmt)
    stack("orders").to_csv(detail_dir / "orders.csv", **fmt)
    recon.to_csv(detail_dir / "reconciliation.csv", float_format="%.3e", date_format="%Y-%m-%d", index=False)
    bench_gaps.to_csv(detail_dir / "benchmark_gaps.csv", date_format="%Y-%m-%d", index=False)
    flat = []
    for (key, run_name), s in summary.items():
        row = {"strategy": key, "run": run_name}
        for k, v in s.items():
            if isinstance(v, dict):
                row.update({f"{k}_{kk}": vv for kk, vv in v.items()})
            else:
                row[k] = v
        flat.append(row)
    pd.DataFrame(flat).to_csv(detail_dir / "summary.csv", float_format="%.8g", date_format="%Y-%m-%d", index=False)

    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")
    keys = list(bcfg["strategies"])
    sched = results[(base, "net")]["schedule"]
    max_diff = float(recon.loc[recon["no_price_at_d0"] == "", "diff"].abs().max())
    n_recon_skip = int((recon["no_price_at_d0"] != "").sum())

    # --- Báo cáo -------------------------------------------------------------------------------------
    title_period = "NGOÀI MẪU" if oos else "TRONG MẪU"
    lines = [
        f"# Báo cáo backtest — mốc 6 ({title_period})",
        "",
        f"Tạo lúc {now} bằng `scripts/backtest_report.py`, commit `{commit}`"
        f"{' (có thay đổi chưa commit)' if dirty else ''}.",
        "",
        f"- Giai đoạn: {start.date()} → {end.date()}. Dữ liệu cắt ở {cal[-1].date()} ngay khi đọc; không dữ liệu nào "
        "sau ngày kết thúc đi vào phép tính.",
        f"- Tái cân bằng: {len(sched)} lần, tín hiệu phiên cuối tháng {sched.iloc[0].date()} → {sched.iloc[-1].date()}, "
        f"khớp ở close phiên đầu tháng sau {sched.index[0].date()} → {sched.index[-1].date()}. NAV bắt đầu "
        f"{s0.date()} = {bcfg['initial_capital'] / 1e9:.0f} tỷ đồng tiền mặt.",
        "- Tỷ trọng: mốc 4 (VN30 theo thời điểm, Σ Ledoit–Wolf, trần 10%; momentum = top "
        f"{pcfg['momentum_top_n']} z-score 12-1) × exposure mốc 5 (vol mục tiêu {pct(ccfg['target_vol'], 0)}, Σ EWMA).",
        f"- Chi phí (config/market.yaml + config/backtest.yaml): phí môi giới {pct(mcfg['fees']['buy_fee'])} mua / "
        f"{pct(mcfg['fees']['sell_fee'])} bán, thuế bán {pct(mcfg['fees']['sell_tax'])}, trượt giá "
        f"{pct(bcfg['slippage'])} mỗi chiều — đều tính trên số CP × close thô.",
        f"- Luật: lô {mcfg['lot_size']} (làm tròn XUỐNG), không mua ở giá trần / không bán ở giá sàn, không khớp khi "
        f"tạm ngừng hoặc volume 0, T+{mcfg['settlement_days']}, mỗi mã mỗi phiên ≤ "
        f"{pct(mcfg['liquidity']['max_pct_adv'], 0)} × ADV (TB giá trị khớp lệnh {mcfg['liquidity']['adv_window']} "
        f"phiên trước phiên khớp), thử lại tối đa {bcfg['retry_sessions']} phiên rồi hủy. Bán trước, mua sau; "
        "tiền bán dùng mua ngay cùng ngày.",
        "- **Định giá theo close_adj** (cổ tức tiền và cổ phiếu coi như tái đầu tư ngay tại ngày GDKHQ, KHÔNG trừ "
        "thuế cổ tức 5%); số lượng và giá trị lệnh theo giá THÔ.",
        f"- **Sharpe với lãi suất phi rủi ro 0** (TB lợi suất ngày × {ann} / vol). Tiền mặt lợi suất 0.",
        "",
        "## 1. Hiệu quả sau chi phí",
        "",
        "| Chiến lược | Lợi suất năm hóa | Tổng lợi suất | Vol | Sharpe (rf = 0) | Max drawdown | Exposure TB "
        "| Vòng quay/năm | Chi phí %NAV/năm |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        s = summary[(key, "net")]
        lines.append(f"| {STRATEGY_LABELS[key]} | {pct(s['cagr'])} | {pct(s['total_return'], 1)} | {pct(s['vol'])} "
                     f"| {num(s['sharpe'])} | {pct(s['max_drawdown'])} | {num(s['exposure_mean'])} "
                     f"| {pct(s['turnover_ann'], 0)} | {pct(s['cost_ann'])} |")
    lines += [
        f"| VN30INDEX (chỉ số giá, KHÔNG gồm cổ tức) | {pct(bench['cagr'])} | {pct(bench['total_return'], 1)} "
        f"| {pct(bench['vol'])} | {num(bench['sharpe'])} | {pct(bench['max_drawdown'])} | — | — | — |",
        "",
        "Vòng quay một chiều = ½ Σ (giá trị mua + bán) / NAV, năm hóa, KHÔNG tính lần xây danh mục đầu (giống mốc 4); "
        "bảng 3 có cả số tính lần đầu. Exposure = giá trị cổ phiếu / NAV, TB theo ngày.",
        "",
        "## 2. Lợi suất gộp (không chi phí) và sau chi phí",
        "",
        "Gộp = cùng bộ máy, cùng luật (lô, trần/sàn, T+2, ADV), chi phí = 0.",
        "",
        "| Chiến lược | Năm hóa gộp | Năm hóa sau chi phí | Chi phí ăn (điểm %/năm) | Tổng gộp | Tổng sau chi phí "
        "| Sharpe gộp | Sharpe sau chi phí |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        g, n_ = summary[(key, "gross")], summary[(key, "net")]
        lines.append(f"| {STRATEGY_LABELS[key]} | {pct(g['cagr'])} | {pct(n_['cagr'])} | {pct(g['cagr'] - n_['cagr'])} "
                     f"| {pct(g['total_return'], 1)} | {pct(n_['total_return'], 1)} | {num(g['sharpe'])} "
                     f"| {num(n_['sharpe'])} |")
    lines += [
        "",
        "## 3. Chi phí giao dịch",
        "",
        "| Chiến lược | Phí môi giới %NAV/năm | Thuế bán %NAV/năm | Trượt giá %NAV/năm | Tổng %NAV/năm "
        "| Tổng (triệu đồng) | Vòng quay/năm (gồm lần đầu) | Số lệnh khớp |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for key in keys:
        s = summary[(key, "net")]
        lines.append(f"| {STRATEGY_LABELS[key]} | {pct(s['fee_ann'], 3)} | {pct(s['tax_ann'], 3)} "
                     f"| {pct(s['slippage_ann'], 3)} | {pct(s['cost_ann'], 3)} | {money(s['cost_total'])} "
                     f"| {pct(s['turnover_ann_incl_initial'], 0)} | {s['n_trades']} |")
    lines += [
        "",
        "## 4. Lệnh bị chặn",
        "",
        "Số lần một lệnh không khớp đủ trong một phiên, theo lý do (một lệnh bị chặn nhiều phiên được đếm nhiều lần; "
        "chi tiết `blocked.csv`).",
        "",
        "| Chiến lược | " + " | ".join(REASON_LABELS.values()) + " | Bán bắt buộc do hủy niêm yết |",
        "|---|" + "---|" * (len(REASON_LABELS) + 1),
    ]
    for key in keys:
        s = summary[(key, "net")]
        lines.append(f"| {STRATEGY_LABELS[key]} | " + " | ".join(str(s["blocked"][r]) for r in REASON_LABELS)
                     + f" | {s['n_delist_sales']} |")
    statuses = sorted({st for key in keys for st in summary[(key, 'net')]['orders']})
    lines += [
        "",
        "Trạng thái cuối của lệnh (chi tiết `orders.csv`):",
        "",
        "| Chiến lược | " + " | ".join(STATUS_LABELS.get(st, st) for st in statuses) + " |",
        "|---|" + "---|" * len(statuses),
    ]
    for key in keys:
        o = summary[(key, "net")]["orders"]
        lines.append(f"| {STRATEGY_LABELS[key]} | " + " | ".join(str(o.get(st, 0)) for st in statuses) + " |")
    lines += [
        "",
        "## 5. So sánh với cơ sở (a) và VN30INDEX (sau chi phí)",
        "",
        "Lợi suất vượt = chênh lệch lợi suất năm hóa (cùng khoảng); lợi suất chủ động TB = TB (r − r_chuẩn) ngày × "
        f"{ann}; tracking error = std lợi suất chủ động ngày × √{ann}; IR = chủ động TB / TE.",
        "",
        "| Chiến lược | Chuẩn | Lợi suất vượt | Chủ động TB/năm | Tracking error | IR |",
        "|---|---|---|---|---|---|",
    ]
    for key in keys:
        for which, label in (("vs_base", "(a) Core · chia đều — so sánh công bằng"),
                             ("vs_bench", "VN30INDEX — thiên lệch có lợi cho chiến lược")):
            r = rel[(key, which)]
            if r is None:
                continue
            lines.append(f"| {STRATEGY_LABELS[key]} | {label} | {pct(r['excess_cagr'])} | {pct(r['active_mean_ann'])} "
                         f"| {pct(r['tracking_error'])} | {num(r['info_ratio'])} |")
    lines += [
        "",
        "**VN30INDEX là chỉ số GIÁ, không gồm cổ tức** trong khi chiến lược được định giá theo close_adj (gồm cổ tức) "
        "→ so sánh với VN30INDEX thiên lệch có lợi cho chiến lược (cỡ lợi suất cổ tức rổ VN30, ~2–3%/năm). So sánh "
        f"công bằng là với (a). VN30INDEX không có điểm ở {bench['n_missing_days']} phiên có giá cổ phiếu "
        f"({bench['n_quarantined_days']} ô cách ly; còn lại file VN30INDEX của CafeF thiếu dòng, khai báo trong "
        "`config/benchmark_gaps.csv`): lợi suất được gộp qua khoảng trống ở cả hai phía khi so sánh, không điền "
        "dữ liệu.",
        "",
        "## 6. Đối chiếu với lợi suất gộp mốc 4/5",
        "",
        "Bản frictionless (chi phí 0, số CP thực, không trần/sàn/ADV/T+2) chạy trên cùng tỷ trọng; lợi suất NAV từ "
        "close phiên khớp đến close phiên cuối tháng phải khớp `risk_control.monthly_gross_returns` (cùng cửa sổ "
        f"mốc 2–5). Sai lệch tuyệt đối lớn nhất: {max_diff:.2e} (ngưỡng {RECON_TOL:.0e}) trên "
        f"{len(recon) - n_recon_skip} (chiến lược, tháng); {n_recon_skip} tháng bỏ qua vì mã có tỷ trọng không có "
        "giá ở phiên khớp (chi tiết `reconciliation.csv`).",
        "",
        "## 7. Giả định và giới hạn",
        "",
        "- Lệnh ATC khớp tại close phiên đầu tháng; số CP tính bằng NAV và close của chính phiên đó (lý tưởng hóa: "
        "thực tế phải đặt lệnh trước khi biết close).",
        "- Phí, thuế, trượt cùng tính trên số CP × close thô; trượt là chi phí cố định 0,05%, không mô hình tác động "
        "giá theo cỡ lệnh.",
        "- Tiền bán được dùng mua ngay trong ngày (như ứng trước tiền bán); thiếu tiền → co tỷ lệ mọi lệnh mua rồi "
        "làm tròn xuống lô, phần thiếu thử lại các phiên sau.",
        "- Mục tiêu CP làm tròn xuống lô, chênh lệch Δ cũng làm tròn xuống lô → luôn còn một ít tiền mặt dư và tỷ "
        "trọng thực hơi lệch mục tiêu.",
        "- Cổ tức tái đầu tư qua close_adj, không trừ thuế cổ tức 5% → thiên lệch có lợi ~0,1–0,15%/năm. Số CP tương "
        "đương có thể lẻ sau sự kiện quyền; bán toàn bộ thì bán cả phần lẻ.",
        "- Mã hủy niêm yết khi đang giữ: bán toàn bộ ở close phiên cuối, bỏ qua trần/sàn/ADV/T+2. Ngày hủy niêm yết "
        "sau ngày kết thúc không được dùng.",
        "- Cờ trần/sàn tính từ ref_final (bars.ref_price); phiên đầu trên HOSE và phiên sàn OTHER không có cờ. Close "
        "CafeF nghi sai (2022-01-19/20, 2024-03-06) và 7 mã VN30 sàn \"CẦN TRA\" có thể làm sai cờ trần/sàn.",
        "- ADV = TB giá trị khớp lệnh (bars_extra.value_matched, không gồm thỏa thuận) của các phiên có dữ liệu "
        "trong 20 phiên trước phiên khớp.",
        "- Vốn bắt đầu từ tiền mặt ở đầu khoảng chạy (lần chạy ngoài mẫu không nối tiếp danh mục trong mẫu).",
        f"- Chỉ {len(sched)} lần tái cân bằng; không chọn chiến lược hay tham số theo kết quả ở đây.",
        "",
        "Chi tiết: `reports/" + tag + "/nav.csv` (NAV sau chi phí và gộp, tiền mặt, exposure, chi phí ngày, VN30), "
        "`trades.csv`, `blocked.csv`, `orders.csv`, `summary.csv`, `reconciliation.csv`, `benchmark_gaps.csv`. "
        f"Lần chạy được ghi vào `logs/experiments.csv` (experiment = `{experiment}`).",
        "",
    ]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")

    params = {
        "backtest": {k: bcfg[k] for k in ("initial_capital", "slippage", "retry_sessions", "cash_return",
                                          "adv_source", "strategies", "benchmark")},
        "market": {"fees": mcfg["fees"], "lot_size": mcfg["lot_size"], "settlement_days": mcfg["settlement_days"],
                   "liquidity": mcfg["liquidity"]},
        "risk_control": {k: ccfg[k] for k in ("target_vol", "max_exposure", "risk_method")},
        "portfolio": {k: pcfg[k] for k in ("max_weight", "momentum_top_n", "risk_method")},
        "exec_dates": [str(sched.index[0].date()), str(sched.index[-1].date())],
        "n_rebalances": len(sched),
    }
    metrics = {}
    for key in keys:
        m = {f"{run}_{k}": v for run in ("net", "gross") for k, v in summary[(key, run)].items()
             if k not in ("start", "end")}
        if rel[(key, "vs_base")] is not None:
            m["vs_base"] = rel[(key, "vs_base")]
        m["vs_bench"] = rel[(key, "vs_bench")]
        metrics[key] = _clean(m)
    metrics["benchmark"] = _clean(bench)
    metrics["reconciliation_max_abs_diff"] = max_diff
    append_log({
        "timestamp": now,
        "experiment": experiment,
        "script": "scripts/backtest_report.py",
        "git_commit": commit,
        "git_dirty": dirty,
        "period_start": str(start.date()),
        "period_end": str(end.date()),
        "params": json.dumps(params, ensure_ascii=False),
        "metrics": json.dumps(metrics, ensure_ascii=False),
        "note": "Backtest theo luật VN (lô, trần/sàn, T+2, ADV, phí/thuế/trượt), định giá close_adj; core-EW, "
                "momentum-ERC có/không nhắm vol 15%; " + ("NGOÀI MẪU" if oos else "trong mẫu"),
    })
    print(f"Đã ghi {report_path.relative_to(ROOT)} và thêm 1 dòng vào {LOG_PATH.relative_to(ROOT)}")
    print("\n".join(lines[lines.index("## 1. Hiệu quả sau chi phí"):lines.index("## 7. Giả định và giới hạn")]))


if __name__ == "__main__":
    main()
