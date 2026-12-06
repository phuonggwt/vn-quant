"""Mốc 7b — phân tích MÔ TẢ sau khi chạy ngoài mẫu: vì sao (a) Core · chia đều thua VN30INDEX?

Chạy: python scripts/oos_explain.py --out-of-sample
Ghi: mục "## 10. Giải thích (sau OOS)" trong reports/out_of_sample.md (thay mục cũ nếu có, KHÔNG sửa các mục 1–9
     do lần chạy pre-oos tạo), reports/out_of_sample/explain_{tickers,periods}.csv, 1 dòng logs/experiments.csv
     (m7b_explain).

KHÔNG thay đổi chiến lược, KHÔNG chạy backtest, chỉ giải thích. Giả thuyết kiểm tra: "(a) thua chỉ số do nắm ít
mã vốn hóa lớn tăng mạnh".

Dữ liệu KHÔNG có vốn hóa / số cổ phiếu lưu hành / free-float → tỷ trọng VN30INDEX được XẤP XỈ bằng hồi quy:
với mỗi giai đoạn rổ cố định (config/vn30_membership.csv), tìm w ≥ 0, Σw = 1 cực tiểu ‖r_VN30 − R·w‖² (NNLS có
ràng buộc tổng), trên mọi phiên của giai đoạn (giai đoạn đầu gồm cả phiên 2024 — quá khứ). Giới hạn: tỷ trọng cố
định trong giai đoạn (chỉ số thật trôi theo giá), lợi suất mã từ close_adj (gồm cổ tức) trong khi chỉ số là chỉ số
giá; R² và sai số theo dõi của bản sao được báo cáo để đánh giá độ khớp.
Tỷ trọng (a): tỷ trọng MỤC TIÊU tại ngày tín hiệu (src/pipeline.strategy_weights), áp cho lợi suất các phiên SAU
phiên khớp; bỏ qua lô, tiền mặt dư, trôi giá và chi phí.
Đóng góp = Σ_ngày w_i · r_i (cộng dồn số học, không gộp kép).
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
from scipy.optimize import nnls  # noqa: E402

from scripts.oos_report import OOS_END, OOS_START  # noqa: E402
from src.backtest import check_period, rebalance_schedule  # noqa: E402
from src.data import returns, universe  # noqa: E402
from src.loaders import PROCESSED_DIR, load_processed  # noqa: E402
from src.pipeline import load_configs, load_tables, point_in_time_universe, signal_dates, strategy_weights  # noqa: E402

REPORT_PATH = ROOT / "reports" / "out_of_sample.md"
DETAIL_DIR = ROOT / "reports" / "out_of_sample"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
EXPERIMENT = "m7b_explain"
SECTION = "## 10. Giải thích (sau OOS)"
TOP_N = 5
SUM_TOL = 1e-6
STRATEGY_SHORT = {"core_ew": "(a)", "mom_erc_vt": "(b)", "mom_erc": "(c)"}


# ---------------------------------------------------------------------------
# Hàm thuần (có test)
# ---------------------------------------------------------------------------


def membership_periods(in_index: pd.DataFrame) -> list[tuple[pd.Timestamp, pd.Timestamp, tuple]]:
    """Các đoạn phiên liên tiếp có cùng tập mã trong rổ: [(ngày đầu, ngày cuối, tuple mã đã sắp)]."""
    out, prev, start, last = [], None, None, None
    for d, row in in_index.iterrows():
        members = tuple(sorted(row.index[row.to_numpy(dtype=bool)]))
        if members != prev:
            if prev is not None:
                out.append((start, last, prev))
            prev, start = members, d
        last = d
    if prev is not None:
        out.append((start, last, prev))
    return out


def implied_weights(y: pd.Series, X: pd.DataFrame) -> dict:
    """w ≥ 0, Σw = 1 cực tiểu ‖y − X w‖² (NNLS, ràng buộc tổng qua hàng phạt lớn). Ô NaN của X → 0; y không NaN.

    Trả {"weights": Series theo cột X, "r2": R², "te_daily": std(y − Xw), "n_obs"}. Σw lệch 1 quá SUM_TOL → lỗi.
    """
    if y.isna().any() or not y.index.equals(X.index):
        raise ValueError("y không được NaN và phải cùng index với X.")
    A = X.fillna(0.0).to_numpy(dtype="float64")
    b = y.to_numpy(dtype="float64")
    lam = 1e4 * max(1.0, float(np.abs(A).max()))
    w, _ = nnls(np.vstack([A, lam * np.ones(A.shape[1])]), np.append(b, lam), maxiter=50 * A.shape[1])
    if abs(w.sum() - 1.0) > SUM_TOL:
        raise ValueError(f"Σw = {w.sum():.8f} lệch 1.")
    resid = b - A @ w
    ss_tot = float(((b - b.mean()) ** 2).sum())
    return {"weights": pd.Series(w, index=X.columns), "r2": 1.0 - float((resid ** 2).sum()) / ss_tot,
            "te_daily": float(resid.std(ddof=1)), "n_obs": len(b)}


def daily_weights(target: pd.DataFrame, schedule: pd.Series, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Tỷ trọng áp cho lợi suất ngày d: tỷ trọng mục tiêu của tín hiệu có phiên khớp d0 < d gần nhất (khớp ở close
    d0 nên lợi suất của chính d0 thuộc danh mục cũ). Trước lần khớp đầu → 0 (tiền mặt).
    schedule: index = d0, giá trị = ngày tín hiệu (backtest.rebalance_schedule)."""
    d0s = schedule.index
    rows = []
    for d in days:
        pos = d0s.searchsorted(d, side="left") - 1
        rows.append(target.loc[schedule.iloc[pos]] if pos >= 0 else pd.Series(0.0, index=target.columns))
    return pd.DataFrame(rows, index=days, columns=target.columns).fillna(0.0)


def contribution_table(r: pd.DataFrame, w_idx: pd.DataFrame, w_a: pd.DataFrame) -> pd.DataFrame:
    """Theo mã: tỷ trọng TB (chỉ số, (a)), đóng góp Σ w·r của chỉ số và của (a), đóng góp chủ động Σ (w_a − w_idx)·r,
    lợi suất gộp của mã trong khoảng. Ô r NaN → 0 (mã ngừng / chưa niêm yết)."""
    cols = r.columns
    rr = r.fillna(0.0)
    wi, wa = w_idx.reindex(columns=cols).fillna(0.0), w_a.reindex(columns=cols).fillna(0.0)
    out = pd.DataFrame({
        "w_idx_mean": wi.mean(), "w_a_mean": wa.mean(),
        "contrib_idx": (wi * rr).sum(), "contrib_a": (wa * rr).sum(),
        "total_return": (1.0 + rr).prod() - 1.0,
    })
    out["active"] = out["contrib_a"] - out["contrib_idx"]
    return out.sort_values("contrib_idx", ascending=False)


def replace_section(text: str, section_title: str, body: str) -> str:
    """Thay (hoặc thêm cuối) mục bắt đầu bằng dòng section_title tới hết văn bản; phần trước giữ nguyên."""
    pos = text.find("\n" + section_title + "\n")
    head = text if pos < 0 else text[:pos + 1]
    return head.rstrip("\n") + "\n\n" + body.rstrip("\n") + "\n"


# ---------------------------------------------------------------------------
# Chạy
# ---------------------------------------------------------------------------


def pct(x, digits=2) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.{digits}f}%"


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out-of-sample", action="store_true", required=True)
    args = p.parse_args()
    start, end = check_period(OOS_START, OOS_END, out_of_sample=args.out_of_sample)

    cfg = load_configs()
    t = load_tables(end, cfg)
    cal = t["cal"]
    if cal[-1] != OOS_END:
        raise ValueError(f"Phiên cuối dữ liệu {cal[-1].date()} khác {OOS_END.date()}.")
    idx_name = cfg["backtest"]["benchmark"]

    # --- Lợi suất mã (close_adj, data.returns) và lợi suất chỉ số trên lịch cổ phiếu ----------------------
    in_idx = universe(t["index_membership"], cal, idx_name)
    tickers = in_idx.columns[in_idx.any()]
    r = returns(t["close_adj"].reindex(columns=tickers))
    level = t["index_close"][idx_name].reindex(cal)
    r_idx = level / level.shift(1) - 1.0   # NaN nếu phiên này hoặc phiên trước không có điểm (không gộp khoảng)
    missing = set(load_processed(["missing_sessions"], PROCESSED_DIR)["missing_sessions"]["date"])
    after_missing = {cal[cal.searchsorted(d)] for d in missing if cal.searchsorted(d) < len(cal)}
    usable = r_idx.notna() & ~r_idx.index.isin(list(after_missing))  # lịch cổ phiếu và chỉ số khác nhau → bỏ

    # --- Tỷ trọng chỉ số xấp xỉ theo giai đoạn rổ --------------------------------------------------------
    periods = [p_ for p_ in membership_periods(in_idx.loc[in_idx.index >= cal[0]]) if p_[1] >= start]
    oos_days = cal[(cal >= start) & (cal <= end)]
    w_idx = pd.DataFrame(0.0, index=oos_days, columns=tickers)
    period_rows = []
    for a, b, members in periods:
        days = cal[(cal >= a) & (cal <= b) & usable.to_numpy()]
        days = days[r.loc[days, list(members)].notna().sum(axis=1) > 0]
        fit = implied_weights(r_idx.loc[days], r.loc[days, list(members)])
        w_idx.loc[(oos_days >= a) & (oos_days <= b), list(members)] = fit["weights"].to_numpy()
        top = fit["weights"].sort_values(ascending=False).head(TOP_N)
        period_rows.append({"start": a, "end": b, "n_members": len(members), "n_obs": fit["n_obs"],
                            "r2": fit["r2"], "te_ann": fit["te_daily"] * np.sqrt(252),
                            "n_zero_weight": int((fit["weights"] < 1e-6).sum()),
                            "max_weight": float(fit["weights"].max()),
                            "top_weights": "; ".join(f"{k} {100 * v:.1f}%" for k, v in top.items())})
    periods_tab = pd.DataFrame(period_rows)

    # --- Tỷ trọng mục tiêu của các chiến lược ---------------------------------------------------------
    univ = point_in_time_universe(t, signal_dates(cal, start, end), cfg)
    sw = strategy_weights(t, univ, cfg)["weights"]
    sched = rebalance_schedule(univ.index, cal, start, end)
    w_a = daily_weights(sw["core_ew"].reindex(columns=tickers).fillna(0.0), sched, oos_days)

    r_oos = r.loc[oos_days]
    tab = contribution_table(r_oos, w_idx, w_a)
    for key in ("mom_erc_vt", "mom_erc"):
        held = (sw[key] > 0).reindex(columns=tickers, fill_value=False).sum()
        tab[f"months_held_{key}"] = held.reindex(tab.index).fillna(0).astype(int)
    tab["months_held_core_ew"] = (sw["core_ew"] > 0).reindex(columns=tickers, fill_value=False).sum().reindex(
        tab.index).fillna(0).astype(int)
    tab.index.name = "ticker"

    # Kiểm tra bản sao trên các phiên dùng được trong OOS
    u = oos_days[usable.reindex(oos_days).to_numpy()]
    model = (w_idx.loc[u] * r_oos.loc[u].fillna(0.0)).sum(axis=1)
    rep_sum_model, rep_sum_actual = float(model.sum()), float(r_idx.loc[u].sum())
    rep_corr = float(np.corrcoef(model, r_idx.loc[u])[0, 1])

    total_active = float(tab["active"].sum())
    top = tab.head(TOP_N)
    top_active = float(top["active"].sum())
    nav = pd.read_csv(DETAIL_DIR / "nav.csv", index_col=0, parse_dates=True)
    a_nav = nav["core_ew_nav"]
    real_a = float(a_nav.iloc[-1] / a_nav.iloc[0] - 1)
    vn = nav[f"{idx_name}_nav"].dropna()
    real_idx = float(vn.iloc[-1] / vn.iloc[0] - 1)
    worst = tab.sort_values("active").head(TOP_N)

    # --- Ghi -----------------------------------------------------------------------------------------
    prev_runs = int((pd.read_csv(LOG_PATH)["experiment"] == EXPERIMENT).sum())
    head_commit = git("rev-parse", "--short", "HEAD")
    dirty = bool(git("status", "--porcelain"))
    now = datetime.now().isoformat(timespec="seconds")
    tab.to_csv(DETAIL_DIR / "explain_tickers.csv", float_format="%.6g")
    periods_tab.to_csv(DETAIL_DIR / "explain_periods.csv", float_format="%.6g", date_format="%Y-%m-%d", index=False)

    def row(tk, s):
        return (f"| {tk} | {pct(s['w_idx_mean'], 1)} | {pct(s['w_a_mean'], 1)} | {pct(s['total_return'], 1)} "
                f"| {pct(s['contrib_idx'])} | {pct(s['contrib_a'])} | {pct(s['active'])} "
                f"| {int(s['months_held_core_ew'])} / {int(s['months_held_mom_erc_vt'])} / "
                f"{int(s['months_held_mom_erc'])} |")

    header = ("| Mã | Tỷ trọng TB chỉ số (xấp xỉ) | Tỷ trọng TB (a) | Lợi suất của mã | Đóng góp vào chỉ số "
              "| Đóng góp vào (a) | Chủ động (a − chỉ số) | Số tháng nắm (a) / (b) / (c) |")
    lines = [
        SECTION,
        "",
        f"*Thêm SAU khi chạy ngoài mẫu, bằng `scripts/oos_explain.py` (commit `{head_commit}`"
        f"{', có thay đổi chưa commit' if dirty else ''}, {now}). Phân tích MÔ TẢ: không thay đổi chiến lược, tham "
        "số hay ứng viên; không chạy backtest. Các mục 1–9 giữ nguyên như lần chạy tại tag `pre-oos`.*",
        "",
        "Giả thuyết: \"(a) thua VN30INDEX do nắm ít mã vốn hóa lớn tăng mạnh\".",
        "",
        "**Dữ liệu dự án KHÔNG có vốn hóa, số cổ phiếu lưu hành hay free-float** (chỉ có giá, khối lượng, giá trị "
        "giao dịch, thành phần rổ). Tỷ trọng VN30INDEX vì vậy được **xấp xỉ** bằng hồi quy: mỗi giai đoạn rổ cố định, "
        "tìm w ≥ 0, Σw = 1 để Σ wᵢ·rᵢ khớp nhất lợi suất ngày của VN30INDEX (NNLS). Giới hạn của cách xấp xỉ:",
        "- tỷ trọng cố định trong giai đoạn (chỉ số thật trôi theo giá);",
        "- lợi suất mã lấy từ close_adj (gồm cổ tức), trong khi chỉ số là chỉ số giá;",
        "- bỏ các phiên mà chỉ số hoặc phiên trước không có điểm, và phiên ngay sau ngày thiếu dữ liệu;",
        "- tỷ trọng tự do, chưa áp trần của rổ, nên có thể dồn vào vài mã tương quan cao (đa cộng tuyến).",
        "",
        "Tỷ trọng (a) là tỷ trọng MỤC TIÊU (≈ 1/30 mỗi mã có dữ liệu), áp cho các phiên sau phiên khớp; bỏ qua lô, "
        "tiền mặt dư, trôi giá và chi phí. Đóng góp = Σ_ngày w·r, cộng dồn số học trên "
        f"{oos_days[0].date()} → {oos_days[-1].date()}.",
        "",
        "### Độ khớp của tỷ trọng chỉ số xấp xỉ",
        "",
        "| Giai đoạn rổ | Số mã | Số phiên hồi quy | R² | Sai số theo dõi/năm | Mã tỷ trọng ≈ 0 | Tỷ trọng lớn nhất "
        "| 5 tỷ trọng lớn nhất |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for pr in period_rows:
        lines.append(f"| {pr['start']:%d/%m/%Y} → {pr['end']:%d/%m/%Y} | {pr['n_members']} | {pr['n_obs']} "
                     f"| {pr['r2']:.3f} | {pct(pr['te_ann'])} | {pr['n_zero_weight']} | {pct(pr['max_weight'], 1)} "
                     f"| {pr['top_weights']} |")
    lines += [
        "",
        f"Trên {len(u)} phiên ngoài mẫu dùng được: tương quan bản sao với chỉ số {rep_corr:.3f}; tổng lợi suất ngày "
        f"cộng dồn bản sao {pct(rep_sum_model)}, chỉ số {pct(rep_sum_actual)}. Giai đoạn đầu (bắt đầu trước 2025) "
        "được hồi quy cả trên phiên 2024.",
        "",
        f"### {TOP_N} mã đóng góp lớn nhất vào VN30INDEX (theo tỷ trọng xấp xỉ)",
        "",
        header,
        "|---|---|---|---|---|---|---|---|",
    ]
    lines += [row(tk, s) for tk, s in top.iterrows()]
    lines += [
        f"| **Cộng {TOP_N} mã** | {pct(top['w_idx_mean'].sum(), 1)} | {pct(top['w_a_mean'].sum(), 1)} | — "
        f"| {pct(top['contrib_idx'].sum())} | {pct(top['contrib_a'].sum())} | {pct(top_active)} | — |",
        f"| **Cộng mọi mã** | {pct(tab['w_idx_mean'].sum(), 1)} | {pct(tab['w_a_mean'].sum(), 1)} | — "
        f"| {pct(tab['contrib_idx'].sum())} | {pct(tab['contrib_a'].sum())} | {pct(total_active)} | — |",
        "",
        f"### {TOP_N} mã có đóng góp chủ động âm nhất của (a)",
        "",
        header,
        "|---|---|---|---|---|---|---|---|",
    ]
    lines += [row(tk, s) for tk, s in worst.iterrows()]
    share = top_active / total_active if total_active != 0 else np.nan
    lines += [
        "",
        "### Kết quả kiểm tra giả thuyết",
        "",
        f"- Thực tế (mục 1): tổng lợi suất (a) {pct(real_a, 1)}, VN30INDEX {pct(real_idx, 1)} "
        f"(chênh {pct(real_a - real_idx, 1)}; (a) gồm cổ tức và chi phí, chỉ số không).",
        f"- Theo mô hình xấp xỉ: đóng góp chủ động cộng dồn của (a) so với chỉ số là {pct(total_active)}; riêng "
        f"{TOP_N} mã đóng góp lớn nhất vào chỉ số chiếm {pct(top_active)} "
        f"({'—' if pd.isna(share) else f'{100 * share:.0f}%'} của tổng chủ động).",
        f"- {TOP_N} mã này chiếm TB {pct(top['w_idx_mean'].sum(), 1)} chỉ số (xấp xỉ) nhưng chỉ "
        f"{pct(top['w_a_mean'].sum(), 1)} danh mục (a).",
        f"- **Độ lớn từ mô hình KHÔNG đáng tin, chỉ có hướng:** bản sao khớp theo ngày (tương quan {rep_corr:.3f}) "
        f"nhưng tổng lợi suất ngày cộng dồn của bản sao ({pct(rep_sum_model)}) cao hơn chỉ số "
        f"({pct(rep_sum_actual)}) {pct(rep_sum_model - rep_sum_actual)} điểm — do tỷ trọng cố định trong giai đoạn "
        "(không trôi, không áp trần khi mã tăng mạnh) và cổ tức trong close_adj. Vì vậy chủ động −"
        f"{pct(abs(total_active))} của mô hình lớn hơn nhiều chênh lệch thực tế {pct(real_a - real_idx, 1)}.",
        "- Lợi suất của mã lấy từ close_adj (data.returns), chưa đối chiếu độc lập với nguồn ngoài.",
        "- Kết luận chỉ đúng trong giới hạn của tỷ trọng xấp xỉ ở trên; cần dữ liệu vốn hóa / free-float thật "
        "để khẳng định. Không dùng phân tích này để đổi chiến lược.",
        "",
        "Chi tiết: `reports/out_of_sample/explain_tickers.csv` (mọi mã), `explain_periods.csv` (độ khớp từng giai "
        f"đoạn). Log: `logs/experiments.csv`, experiment `{EXPERIMENT}`.",
    ]
    REPORT_PATH.write_text(replace_section(REPORT_PATH.read_text(encoding="utf-8"), SECTION, "\n".join(lines)),
                           encoding="utf-8")

    with LOG_PATH.open(encoding="utf-8", newline="") as f:
        if next(csv.reader(f)) != LOG_COLUMNS:
            raise ValueError("Header log khác.")
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=LOG_COLUMNS).writerow({
            "timestamp": now, "experiment": EXPERIMENT, "script": "scripts/oos_explain.py",
            "git_commit": head_commit, "git_dirty": dirty, "period_start": str(start.date()),
            "period_end": str(end.date()),
            "params": json.dumps({"method": "NNLS Σw=1 theo giai đoạn rổ", "top_n": TOP_N,
                                  "weights_a": "mục tiêu, áp sau phiên khớp"}, ensure_ascii=False),
            "metrics": json.dumps({
                "periods": [{"start": str(pr["start"].date()), "r2": round(pr["r2"], 4),
                             "te_ann": round(pr["te_ann"], 4)} for pr in period_rows],
                "replication_corr": round(rep_corr, 4),
                "top": {tk: {k: round(float(s[k]), 6) for k in ("w_idx_mean", "w_a_mean", "contrib_idx", "active")}
                        for tk, s in top.iterrows()},
                "total_active": round(total_active, 6), "top_active": round(top_active, 6),
                "replication_sum_model": round(rep_sum_model, 6), "replication_sum_actual": round(rep_sum_actual, 6),
            }, ensure_ascii=False),
            "note": "Mốc 7b: phân tích mô tả sau OOS (tỷ trọng VN30 xấp xỉ bằng hồi quy), không đổi chiến lược; "
                    f"lần chạy số {prev_runs + 1}",
        })
    print("\n".join(lines))


if __name__ == "__main__":
    main()
