"""Phân tích bổ sung mốc 7a — CHỈ trong mẫu 2021-02-01 → 2024-12-31 (không có tùy chọn ngoài mẫu).

Chạy: python scripts/robustness_report.py
Ghi: reports/robustness.md, reports/robustness/{metrics,dsr,cost_sensitivity,survivorship,survivorship_universe}.csv
     và 3 dòng logs/experiments.csv: m7a_metrics_dsr, m7a_cost_sensitivity, m7a_survivorship.

1. Chỉ số hiệu quả đầy đủ (src/metrics.py) và Deflated Sharpe cho 3 chiến lược đã khai báo; N đếm từ log
   (metrics.count_trials) và N = 10, 20 để xem độ nhạy.
2. Độ nhạy chi phí: phí môi giới và trượt giá × {0; 0,5; 1; 2; 3}, thuế bán 0,1% giữ nguyên (luật), riêng ×0 bỏ cả
   thuế. CHỈ để phân tích, KHÔNG dùng để chọn. Kiểm tra: ×1 và ×0 phải khớp NAV sau chi phí / gộp của mốc 6.
3. Thí nghiệm thiên lệch sống sót: (a) và (c) với vũ trụ SAI (rổ VN30 tại phiên cuối dữ liệu trong mẫu áp ngược
   cho cả giai đoạn) so với vũ trụ đúng theo thời điểm. Minh họa lỗi, KHÔNG phải chiến lược.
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

from src.backtest import IN_SAMPLE, check_period, performance_summary, run_backtest  # noqa: E402
from src.evaluation import survivorship_biased_universe  # noqa: E402
from src.metrics import count_trials, deflated_sharpe, nav_returns, return_summary  # noqa: E402
from src.pipeline import (  # noqa: E402
    build_market,
    load_configs,
    load_tables,
    point_in_time_universe,
    signal_dates,
    strategy_weights,
)

REPORT_PATH = ROOT / "reports" / "robustness.md"
DETAIL_DIR = ROOT / "reports" / "robustness"
M6_NAV_PATH = ROOT / "reports" / "backtest" / "nav.csv"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
COST_SCALES = [0.0, 0.5, 1.0, 2.0, 3.0]
DSR_N_SENSITIVITY = [10, 20]
SURVIVORSHIP_STRATEGIES = ["core_ew", "mom_erc"]
M6_TOL = 1e-9  # sai lệch tương đối tối đa so với NAV mốc 6
STRATEGY_LABELS = {
    "core_ew": "(a) Core · chia đều, không nhắm vol",
    "mom_erc_vt": "(b) Momentum · ERC, nhắm vol 15%",
    "mom_erc": "(c) Momentum · ERC, không nhắm vol",
    "VN30": "VN30INDEX (chỉ số giá, không cổ tức)",
}


def git_state() -> tuple[str, bool]:
    def run(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    return run("rev-parse", "--short", "HEAD"), bool(run("status", "--porcelain"))


def append_log(row: dict) -> None:
    """Thêm một dòng vào logs/experiments.csv; header khác → dừng."""
    with LOG_PATH.open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    if header != LOG_COLUMNS:
        raise ValueError(f"Header {LOG_PATH} khác {LOG_COLUMNS}: {header}")
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=LOG_COLUMNS).writerow(row)


def pct(x, digits=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{x:.{digits}f}"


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


def check_against_m6(nav: pd.Series, m6: pd.DataFrame, col: str) -> float:
    """Sai lệch tương đối lớn nhất giữa NAV chạy lại và cột NAV mốc 6 đã commit; vượt M6_TOL → dừng."""
    ref = m6[col].reindex(nav.index)
    if ref.isna().any() or len(ref) != len(m6):
        raise ValueError(f"{col}: lịch NAV khác mốc 6.")
    diff = float((nav / ref - 1).abs().max())
    if not diff <= M6_TOL:
        raise ValueError(f"{col}: NAV chạy lại lệch mốc 6 {diff:.3e} > {M6_TOL:.0e}. Dừng để kiểm tra.")
    return diff


def main() -> None:
    start, end = check_period(*IN_SAMPLE)  # chỉ trong mẫu
    cfg = load_configs()
    bcfg, mcfg = cfg["backtest"], cfg["market"]
    ann = bcfg["annualization"]
    log_before = pd.read_csv(LOG_PATH)
    trials = count_trials(log_before)  # đếm TRƯỚC khi ghi các dòng 7a
    n_actual = trials["n_trials"]

    t = load_tables(end, cfg)  # niêm phong: cắt ngay khi đọc
    cal = t["cal"]
    dates = signal_dates(cal, start, end)
    univ = point_in_time_universe(t, dates, cfg)
    as_of = cal[-1]
    wrong = survivorship_biased_universe(t["index_membership"], dates, cfg["risk"]["universe_index"], as_of)
    market = build_market(t, univ.columns.union(wrong.columns), cfg)
    right_w = strategy_weights(t, univ, cfg)["weights"]
    m6 = pd.read_csv(M6_NAV_PATH, index_col=0, parse_dates=True)

    # --- 2. Độ nhạy chi phí (gồm ×1 = kết quả chính, dùng cho mục 1) ---------------------------------
    runs, cost_rows, m6_diffs = {}, [], {}
    for key in bcfg["strategies"]:
        for scale in COST_SCALES:
            bt = run_backtest(right_w[key], market, bcfg, mcfg, start, end, cost_scale=scale)
            runs[(key, scale)] = bt
            s = performance_summary(bt, ann)
            cost_rows.append({"strategy": key, "cost_scale": scale, "cagr": s["cagr"], "sharpe": s["sharpe"],
                              "vol": s["vol"], "max_drawdown": s["max_drawdown"], "cost_ann": s["cost_ann"],
                              "fee_ann": s["fee_ann"], "tax_ann": s["tax_ann"], "slippage_ann": s["slippage_ann"],
                              "turnover_ann": s["turnover_ann"], "n_trades": s["n_trades"]})
        m6_diffs[f"{key}_net"] = check_against_m6(runs[(key, 1.0)]["nav"]["nav"], m6, f"{key}_nav")
        m6_diffs[f"{key}_gross"] = check_against_m6(runs[(key, 0.0)]["nav"]["nav"], m6, f"{key}_nav_gross")
    cost_tab = pd.DataFrame(cost_rows)

    # --- 1. Chỉ số đầy đủ và DSR ----------------------------------------------------------------------
    navs = {key: runs[(key, 1.0)]["nav"]["nav"] for key in bcfg["strategies"]}
    navs["VN30"] = m6[f"{bcfg['benchmark']}_nav"]
    metric_rows = [{"strategy": k, **return_summary(v, ann)} for k, v in navs.items()]
    metrics_tab = pd.DataFrame(metric_rows)
    dsr_rows = []
    for key in bcfg["strategies"]:
        r = nav_returns(navs[key])
        for n in [n_actual, *DSR_N_SENSITIVITY]:
            dsr_rows.append({"strategy": key, "n_label": "thực tế" if n == n_actual else "độ nhạy",
                             **deflated_sharpe(r, n, ann)})
    dsr_tab = pd.DataFrame(dsr_rows)

    # --- 3. Thiên lệch sống sót -----------------------------------------------------------------------
    subset = {k: bcfg["strategies"][k] for k in SURVIVORSHIP_STRATEGIES}
    sw_wrong = strategy_weights(t, wrong, cfg, strategies=subset)
    surv_rows = []
    for key in SURVIVORSHIP_STRATEGIES:
        bt_wrong = run_backtest(sw_wrong["weights"][key], market, bcfg, mcfg, start, end)
        s_right, s_wrong = performance_summary(runs[(key, 1.0)], ann), performance_summary(bt_wrong, ann)
        names_right = (right_w[key] > 0).sum(axis=1)
        names_wrong = (sw_wrong["weights"][key] > 0).sum(axis=1)
        for label, s, names in (("đúng (theo thời điểm)", s_right, names_right),
                                ("SAI (danh sách cuối kỳ)", s_wrong, names_wrong)):
            surv_rows.append({"strategy": key, "universe": label, "cagr": s["cagr"], "sharpe": s["sharpe"],
                              "vol": s["vol"], "max_drawdown": s["max_drawdown"], "total_return": s["total_return"],
                              "names_mean": float(names.mean()), "names_min": int(names.min())})
    surv_tab = pd.DataFrame(surv_rows)
    excluded = sw_wrong["portfolios"]["excluded"]
    n_excl = pd.Series({d: len(excluded[d]) for d in dates})
    univ_detail = pd.DataFrame({
        "ticker": wrong.columns,
        "in_vn30_at_first_signal": [bool(univ.iloc[0].get(c, False)) for c in wrong.columns],
        "months_in_vn30_point_in_time": [int(univ[c].sum()) if c in univ.columns else 0 for c in wrong.columns],
        "months_excluded_from_sigma": [int(sum(c in excluded[d].index for d in dates)) for c in wrong.columns],
    })

    # --- Ghi file chi tiết ---------------------------------------------------------------------------
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    fmt = {"float_format": "%.8g", "date_format": "%Y-%m-%d", "index": False}
    metrics_tab.to_csv(DETAIL_DIR / "metrics.csv", **fmt)
    dsr_tab.to_csv(DETAIL_DIR / "dsr.csv", **fmt)
    cost_tab.to_csv(DETAIL_DIR / "cost_sensitivity.csv", **fmt)
    surv_tab.to_csv(DETAIL_DIR / "survivorship.csv", **fmt)
    univ_detail.to_csv(DETAIL_DIR / "survivorship_universe.csv", **fmt)

    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")
    keys = list(bcfg["strategies"])
    mt = metrics_tab.set_index("strategy")

    # --- Báo cáo -------------------------------------------------------------------------------------
    lines = [
        "# Phân tích bổ sung — mốc 7a (TRONG MẪU)",
        "",
        f"Tạo lúc {now} bằng `scripts/robustness_report.py`, commit `{commit}`"
        f"{' (có thay đổi chưa commit)' if dirty else ''}.",
        "",
        f"- Giai đoạn: {start.date()} → {end.date()}; dữ liệu cắt ở {cal[-1].date()} ngay khi đọc. Chưa chạy ngoài mẫu.",
        "- 3 chiến lược đã khai báo ở mốc 6, cùng bộ máy và luật giao dịch VN. Lãi suất phi rủi ro 0; năm hóa "
        f"{ann} phiên.",
        f"- Kiểm tra: chạy lại ở mức chi phí ×1 và ×0 khớp NAV sau chi phí / gộp của mốc 6 (`reports/backtest/nav.csv`), "
        f"sai lệch tương đối lớn nhất {max(m6_diffs.values()):.1e}.",
        "",
        "## 1. Chỉ số hiệu quả (sau chi phí)",
        "",
        "| Chiến lược | Lợi suất năm hóa | Vol | Sharpe | Sortino | Max drawdown | Đỉnh → đáy | Phiên đáy → hồi phục "
        "| Đợt dưới đỉnh dài nhất (phiên) | Calmar | Tháng thắng | Skew | Kurtosis |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in [*keys, "VN30"]:
        s = mt.loc[key]
        rec = "chưa hồi phục" if pd.isna(s["mdd_recovery_sessions"]) else f"{int(s['mdd_recovery_sessions'])}"
        longest = f"{s['longest_dd_sessions']}" + ("" if s["longest_dd_recovered"] else " (chưa hồi phục)")
        lines.append(
            f"| {STRATEGY_LABELS[key]} | {pct(s['cagr'])} | {pct(s['vol'])} | {num(s['sharpe'])} | {num(s['sortino'])} "
            f"| {pct(s['max_drawdown'])} | {s['mdd_peak']:%d/%m/%Y} → {s['mdd_trough']:%d/%m/%Y} | {rec} | {longest} "
            f"| {num(s['calmar'])} | {pct(s['monthly_win_rate'], 0)} | {num(s['skew'])} | {num(s['kurtosis'])} |")
    lines += [
        "",
        "- Sortino: độ lệch phía dưới so với 0 trên mọi phiên. Calmar = lợi suất năm hóa / |max drawdown|.",
        "- Tháng thắng: tỷ lệ tháng lịch có lợi suất NAV > 0 (tháng 02/2021 tính từ NAV khởi đầu 29/01).",
        "- Skew / kurtosis của lợi suất ngày, ước lượng không bias; kurtosis KHÔNG trừ 3 (chuẩn = 3).",
        "- VN30INDEX: lợi suất gộp qua 17 phiên không có điểm (xem mốc 6).",
        "",
        "## 2. Deflated Sharpe Ratio (Bailey & López de Prado 2014)",
        "",
        "DSR = xác suất Sharpe thật > Sharpe lớn nhất kỳ vọng do may mắn trong N lần thử (SR₀), có hiệu chỉnh skew "
        "và kurtosis. SR₀ = √V·[(1−γ)Φ⁻¹(1−1/N) + γΦ⁻¹(1−1/(Ne))], V = 1/(T−1) (phương sai Sharpe ước lượng "
        "dưới H0, giả định các lần thử độc lập). Sharpe tính trên lợi suất ngày, cột năm hóa × √252 chỉ để đọc.",
        "",
        f"**Cách đếm N:** mỗi cấu hình (tín hiệu × vũ trụ × cách chia × nhắm vol) đã xem hiệu quả trong mẫu tính 1 "
        f"lần, khử trùng, đọc từ `logs/experiments.csv` (`metrics.count_trials`). N thực tế = **{n_actual}**: "
        + ", ".join(f"{k} +{v}" for k, v in trials["by_experiment"].items())
        + ". Không tính m3 (mô hình rủi ro) và các phân tích 7a.",
        "",
        "| Chiến lược | N | Sharpe năm hóa | SR₀ năm hóa | Skew | Kurtosis | PSR (SR > 0) | DSR |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in dsr_tab.itertuples(index=False):
        n_text = f"{row.n_trials} ({row.n_label})"
        lines.append(f"| {STRATEGY_LABELS[row.strategy]} | {n_text} | {num(row.sr_ann)} | {num(row.sr0_ann)} "
                     f"| {num(row.skew)} | {num(row.kurtosis)} | {num(row.psr0, 3)} | {num(row.dsr, 3)} |")
    lines += [
        "",
        "DSR ≥ 0,95 mới coi là có bằng chứng ở mức 5% rằng Sharpe không phải do chọn lọc. Chỉ ~4 năm lợi suất ngày.",
        "",
        "## 3. Độ nhạy theo chi phí — CHỈ ĐỂ PHÂN TÍCH, KHÔNG DÙNG ĐỂ CHỌN",
        "",
        "Phí môi giới (0,15%) và trượt giá (0,05%) nhân hệ số; thuế bán 0,1% giữ nguyên (luật). Riêng ×0 bỏ cả thuế "
        "(= lợi suất gộp mốc 6). Lô, trần/sàn, T+2, ADV giữ nguyên.",
        "",
        "| Chiến lược | " + " | ".join(f"×{s:g} lợi suất năm hóa" for s in COST_SCALES) + " | "
        + " | ".join(f"×{s:g} Sharpe" for s in COST_SCALES) + " |",
        "|---|" + "---|" * (2 * len(COST_SCALES)),
    ]
    ct = cost_tab.set_index(["strategy", "cost_scale"])
    for key in keys:
        lines.append(f"| {STRATEGY_LABELS[key]} | "
                     + " | ".join(pct(ct.loc[(key, s), "cagr"]) for s in COST_SCALES) + " | "
                     + " | ".join(num(ct.loc[(key, s), "sharpe"]) for s in COST_SCALES) + " |")
    lines += [
        "",
        "Chi phí %NAV/năm theo mức:",
        "",
        "| Chiến lược | " + " | ".join(f"×{s:g}" for s in COST_SCALES) + " |",
        "|---|" + "---|" * len(COST_SCALES),
    ]
    for key in keys:
        lines.append(f"| {STRATEGY_LABELS[key]} | "
                     + " | ".join(pct(ct.loc[(key, s), "cost_ann"]) for s in COST_SCALES) + " |")
    lines += [
        "",
        "## 4. Thí nghiệm thiên lệch sống sót — MINH HỌA LỖI, KHÔNG PHẢI CHIẾN LƯỢC",
        "",
        f"Vũ trụ SAI: {len(wrong.columns)} mã thuộc VN30 tại {as_of.date()} (phiên cuối dữ liệu trong mẫu), áp ngược "
        "cho mọi tháng từ 01/2021 — tức là dùng thông tin tương lai về việc mã nào \"sống sót\" trong rổ. Vũ trụ "
        "đúng: rổ VN30 theo thời điểm. Cùng tín hiệu, Σ, cách chia, luật giao dịch và chi phí.",
        "",
        "| Chiến lược | Vũ trụ | Lợi suất năm hóa | Sharpe | Vol | Max drawdown | Tổng lợi suất | Số mã TB | Số mã ít nhất |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in surv_tab.itertuples(index=False):
        lines.append(f"| {STRATEGY_LABELS[row.strategy]} | {row.universe} | {pct(row.cagr)} | {num(row.sharpe)} "
                     f"| {pct(row.vol)} | {pct(row.max_drawdown)} | {pct(row.total_return, 1)} | {num(row.names_mean, 1)} "
                     f"| {row.names_min} |")
    st = surv_tab.set_index(["strategy", "universe"])
    lines += ["", "Chênh lệch (SAI − đúng):", ""]
    for key in SURVIVORSHIP_STRATEGIES:
        a = st.loc[(key, "SAI (danh sách cuối kỳ)")]
        b = st.loc[(key, "đúng (theo thời điểm)")]
        lines.append(f"- {STRATEGY_LABELS[key]}: lợi suất năm hóa {100 * (a['cagr'] - b['cagr']):+.2f} điểm %, "
                     f"Sharpe {a['sharpe'] - b['sharpe']:+.2f}.")
    n_not_first = int((~univ_detail["in_vn30_at_first_signal"]).sum())
    lines += [
        "",
        f"- {n_not_first}/{len(wrong.columns)} mã của danh sách cuối kỳ KHÔNG thuộc VN30 ở tháng tín hiệu đầu "
        f"({dates[0].date()}). Mã chưa đủ 200 lợi suất bị loại khỏi Σ (tỷ trọng 0): TB {n_excl.mean():.1f} mã/tháng, "
        f"tối đa {int(n_excl.max())}. Chi tiết `survivorship_universe.csv`.",
        "- Dấu và cỡ chênh lệch chỉ đúng cho giai đoạn và rổ này; thiên lệch sống sót không nhất thiết làm lợi suất "
        "cao hơn ở mọi giai đoạn, nhưng luôn là dùng thông tin không có tại thời điểm quyết định.",
        "",
        "## 5. Giả định và giới hạn",
        "",
        "- Mọi giả định của mốc 6 (khớp ATC close phiên đầu tháng, cổ tức tái đầu tư không thuế, tiền mặt 0, …).",
        "- DSR giả định các lần thử độc lập (V dưới H0); các cấu hình thực tế tương quan cao nên N hiệu dụng có thể "
        "nhỏ hơn N đếm được. Bảng N = 10, 20 cho độ nhạy.",
        "- Độ nhạy chi phí và thí nghiệm sống sót KHÔNG được dùng để chọn hay đổi chiến lược (ứng viên chính vẫn là (b)).",
        "",
        "Chi tiết: `reports/robustness/metrics.csv`, `dsr.csv`, `cost_sensitivity.csv`, `survivorship.csv`, "
        "`survivorship_universe.csv`. Lần chạy ghi 3 dòng vào `logs/experiments.csv` (m7a_metrics_dsr, "
        "m7a_cost_sensitivity, m7a_survivorship).",
        "",
    ]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    base_row = {"timestamp": now, "script": "scripts/robustness_report.py", "git_commit": commit, "git_dirty": dirty,
                "period_start": str(start.date()), "period_end": str(end.date())}
    append_log({**base_row, "experiment": "m7a_metrics_dsr",
                "params": json.dumps({"n_trials": n_actual, "n_sensitivity": DSR_N_SENSITIVITY,
                                      "trials": [list(map(str, x)) for x in trials["trials"]],
                                      "var_sr": "1/(T-1) dưới H0"}, ensure_ascii=False),
                "metrics": json.dumps(_clean({
                    "metrics": {r["strategy"]: {k: v for k, v in r.items() if k != "strategy"} for r in metric_rows},
                    "dsr": {f"{r['strategy']}_N{r['n_trials']}": {k: r[k] for k in ("sr_ann", "sr0_ann", "psr0", "dsr")}
                            for r in dsr_rows},
                    "m6_check_max_rel_diff": m6_diffs}), ensure_ascii=False),
                "note": "Mốc 7a: chỉ số đầy đủ + Deflated Sharpe 3 chiến lược đã khai báo, trong mẫu"})
    append_log({**base_row, "experiment": "m7a_cost_sensitivity",
                "params": json.dumps({"cost_scales": COST_SCALES, "scaled": ["buy_fee", "sell_fee", "slippage"],
                                      "sell_tax": "giữ nguyên, trừ ×0"}, ensure_ascii=False),
                "metrics": json.dumps(_clean({f"{r['strategy']}_x{r['cost_scale']:g}": {
                    k: r[k] for k in ("cagr", "sharpe", "cost_ann")} for r in cost_rows}), ensure_ascii=False),
                "note": "Mốc 7a: độ nhạy theo chi phí, chỉ để phân tích, KHÔNG dùng để chọn; trong mẫu"})
    append_log({**base_row, "experiment": "m7a_survivorship",
                "params": json.dumps({"wrong_universe_as_of": str(as_of.date()), "n_wrong": len(wrong.columns),
                                      "strategies": SURVIVORSHIP_STRATEGIES}, ensure_ascii=False),
                "metrics": json.dumps(_clean({f"{r['strategy']}_{'wrong' if r['universe'].startswith('SAI') else 'right'}": {
                    k: r[k] for k in ("cagr", "sharpe", "max_drawdown")} for r in surv_rows}), ensure_ascii=False),
                "note": "Mốc 7a: thí nghiệm thiên lệch sống sót (vũ trụ SAI cố ý), minh họa lỗi, không phải chiến lược"})
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)} và thêm 3 dòng vào {LOG_PATH.relative_to(ROOT)}")
    print("\n".join(lines[lines.index("## 1. Chỉ số hiệu quả (sau chi phí)"):lines.index("## 5. Giả định và giới hạn")]))


if __name__ == "__main__":
    main()
