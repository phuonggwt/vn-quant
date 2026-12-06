"""Tearsheet mốc 7a — CHỈ trong mẫu 2021-02-01 → 2024-12-31.

Chạy: python scripts/tearsheet.py   (cần reports/backtest/nav.csv của mốc 6; KHÔNG chạy lại backtest)
Ghi: reports/figures/*.png, reports/tearsheet.md và 1 dòng logs/experiments.csv (m7a_tearsheet).

Hình: NAV (trục log) 3 chiến lược + VN30INDEX; drawdown; lợi suất tháng (heatmap); Sharpe cuốn chiếu 12 tháng
(252 phiên); exposure của (b). Màu: 3 slot đầu của bảng màu tham chiếu (đã kiểm tra mọi cặp), VN30INDEX xám nét
đứt (đường tham chiếu); heatmap thang phân kỳ xanh dương ↔ đỏ, điểm giữa xám. Nhãn trực tiếp + bảng số trong báo
cáo vì hình tĩnh không có tooltip.
"""

import csv
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

from src.backtest import IN_SAMPLE, check_period  # noqa: E402
from src.metrics import monthly_returns, nav_returns, return_summary  # noqa: E402

NAV_PATH = ROOT / "reports" / "backtest" / "nav.csv"
FIG_DIR = ROOT / "reports" / "figures"
REPORT_PATH = ROOT / "reports" / "tearsheet.md"
LOG_PATH = ROOT / "logs" / "experiments.csv"
LOG_COLUMNS = [
    "timestamp", "experiment", "script", "git_commit", "git_dirty", "period_start", "period_end",
    "params", "metrics", "note",
]
ANN = 252
ROLL = 252
TAG = "Trong mẫu 02/2021 – 12/2024"

# Màu theo vai trò (bảng màu tham chiếu, chế độ sáng — hình PNG nền trắng).
SURFACE, INK, INK_2, GRID, AXIS = "#ffffff", "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SERIES = {"core_ew": "#257de0", "mom_erc_vt": "#f47230", "mom_erc": "#00b894"}   # slot 1, 2, 3 — cố định
BENCH_COLOR = "#666666"
DIVERGING = ["#ec4647", "#efefef", "#257de0"]  # âm (đỏ) — 0 (xám) — dương (xanh dương)
LABELS = {
    "core_ew": "(a) Core · chia đều",
    "mom_erc_vt": "(b) Momentum · ERC, nhắm vol 15%",
    "mom_erc": "(c) Momentum · ERC",
    "VN30": "VN30INDEX (chỉ số giá)",
}
SHORT = {"core_ew": "(a)", "mom_erc_vt": "(b)", "mom_erc": "(c)", "VN30": "VN30"}


def git_state() -> tuple[str, bool]:
    def run(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    return run("rev-parse", "--short", "HEAD"), bool(run("status", "--porcelain"))


def append_log(row: dict) -> None:
    with LOG_PATH.open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    if header != LOG_COLUMNS:
        raise ValueError(f"Header {LOG_PATH} khác {LOG_COLUMNS}: {header}")
    with LOG_PATH.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=LOG_COLUMNS).writerow(row)


def pct(x, digits=2) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=2) -> str:
    return "—" if pd.isna(x) else f"{x:.{digits}f}"


def style() -> None:
    plt.rcParams.update({
        "font.family": ["Segoe UI", "DejaVu Sans"],
        "font.size": 10,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "axes.edgecolor": AXIS, "axes.labelcolor": INK_2, "axes.titlecolor": INK,
        "axes.titlesize": 13, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "xtick.color": INK_2, "ytick.color": INK_2, "legend.frameon": False, "legend.labelcolor": INK,
        "savefig.dpi": 150, "savefig.bbox": "tight",
    })


def subtitle(ax, text: str) -> None:
    ax.text(0, 1.01, text, transform=ax.transAxes, color=INK_2, fontsize=9, va="bottom")


def legend_below(ax, ncol: int = 4) -> None:
    """Chú thích dưới trục, không đè lên dữ liệu."""
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=ncol, fontsize=9)


def end_labels(ax, series: dict, fmt) -> None:
    """Nhãn trực tiếp ở cuối mỗi đường (giãn dọc để không chồng)."""
    items = sorted(((s.dropna().iloc[-1], k) for k, s in series.items()), key=lambda x: x[0])
    ylim = ax.get_ylim()
    log = ax.get_yscale() == "log"
    to_ax = (lambda v: np.log(v)) if log else (lambda v: v)
    from_ax = (lambda v: np.exp(v)) if log else (lambda v: v)
    span = to_ax(ylim[1]) - to_ax(ylim[0])
    placed = []
    for y, k in items:
        p = to_ax(y)
        if placed and p - placed[-1] < 0.05 * span:
            p = placed[-1] + 0.05 * span
        placed.append(p)
        x = series[k].dropna().index[-1]
        ax.annotate(f"{SHORT[k]} {fmt(y)}", (x, from_ax(p)), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK)


def plot_nav(nav: dict, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5.2))
    for k in SERIES:
        ax.plot(nav[k].index, nav[k] / 1e9, color=SERIES[k], lw=1.8, label=LABELS[k])
    ax.plot(nav["VN30"].index, nav["VN30"] / 1e9, color=BENCH_COLOR, lw=1.4, ls="--", label=LABELS["VN30"])
    ax.set_yscale("log")
    lo = min(float(v.min()) for v in nav.values()) / 1e9
    hi = max(float(v.max()) for v in nav.values()) / 1e9
    ticks = [x for x in range(int(np.floor(lo)), int(np.ceil(hi)) + 1)]
    ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator(ticks))
    ax.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_ylabel("NAV (tỷ đồng, trục log)")
    ax.set_title(f"NAV sau chi phí — {TAG}", pad=22)
    subtitle(ax, "Vốn 10 tỷ đồng ngày 29/01/2021. VN30INDEX là chỉ số giá, không gồm cổ tức; phiên không có điểm để trống.")
    end_labels(ax, {k: nav[k] / 1e9 for k in nav}, lambda v: f"{v:.1f}")
    legend_below(ax)
    ax.margins(x=0.08)
    fig.savefig(path)
    plt.close(fig)


def plot_drawdown(dd: dict, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for k in SERIES:
        ax.plot(dd[k].index, 100 * dd[k], color=SERIES[k], lw=1.6, label=LABELS[k])
    ax.plot(dd["VN30"].index, 100 * dd["VN30"], color=BENCH_COLOR, lw=1.3, ls="--", label=LABELS["VN30"])
    ax.axhline(0, color=AXIS, lw=1)
    ax.set_ylabel("Drawdown (%)")
    ax.set_title(f"Drawdown so với đỉnh trước đó — {TAG}", pad=22)
    subtitle(ax, "NAV / đỉnh trước đó − 1, sau chi phí. Nhãn cuối đường: drawdown ngày 31/12/2024.")
    end_labels(ax, {k: 100 * v for k, v in dd.items()}, lambda v: f"{v:.1f}%")
    legend_below(ax)
    ax.margins(x=0.08)
    fig.savefig(path)
    plt.close(fig)


def plot_heatmaps(monthly: dict, path: Path) -> None:
    keys = list(SERIES)
    vmax = max(abs(m).max() for m in monthly.values())
    cmap = LinearSegmentedColormap.from_list("div", DIVERGING)
    norm = TwoSlopeNorm(vmin=-vmax * 100, vcenter=0, vmax=vmax * 100)
    years = sorted({p.year for m in monthly.values() for p in m.index})
    fig, axes = plt.subplots(len(keys), 1, figsize=(10, 2.0 + 1.25 * len(keys) * len(years) / 2), sharex=True)
    for ax, k in zip(axes, keys):
        m = monthly[k]
        grid = np.full((len(years), 12), np.nan)
        for p, v in m.items():
            grid[years.index(p.year), p.month - 1] = 100 * v
        im = ax.imshow(grid, cmap=cmap, norm=norm, aspect="auto")
        for i in range(len(years)):
            for j in range(12):
                if not np.isnan(grid[i, j]):
                    ax.text(j, i, f"{grid[i, j]:.1f}", ha="center", va="center", fontsize=8, color=INK)
        ax.set_yticks(range(len(years)), [str(y) for y in years])
        ax.set_xticks(range(12), [f"T{i}" for i in range(1, 13)])
        ax.grid(False)
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(LABELS[k], fontsize=11, pad=6)
    fig.suptitle(f"Lợi suất theo tháng (%), sau chi phí — {TAG}", x=0.02, y=0.995, ha="left", fontsize=13,
                 fontweight="bold", color=INK)
    fig.subplots_adjust(top=0.93, hspace=0.25)
    cb = fig.colorbar(im, ax=axes, shrink=0.6, pad=0.02)
    cb.set_label("Lợi suất tháng (%)", color=INK_2)
    cb.outline.set_visible(False)
    fig.savefig(path)
    plt.close(fig)


def plot_rolling_sharpe(rs: dict, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for k in SERIES:
        ax.plot(rs[k].index, rs[k], color=SERIES[k], lw=1.6, label=LABELS[k])
    ax.axhline(0, color=AXIS, lw=1)
    ax.set_ylabel("Sharpe 12 tháng (rf = 0)")
    ax.set_title(f"Sharpe cuốn chiếu 12 tháng — {TAG}", pad=22)
    subtitle(ax, f"Cửa sổ {ROLL} phiên: TB lợi suất ngày × 252 / (std × √252); năm đầu để trống (chưa đủ cửa sổ).")
    end_labels(ax, rs, lambda v: f"{v:.2f}")
    legend_below(ax, ncol=3)
    ax.margins(x=0.06)
    fig.savefig(path)
    plt.close(fig)


def plot_exposure(exp: pd.Series, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.plot(exp.index, exp, color=SERIES["mom_erc_vt"], lw=1.6)
    ax.axhline(1.0, color=AXIS, lw=1, ls=":")
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Tỷ lệ cổ phiếu / NAV")
    ax.set_title(f"Exposure của (b) Momentum · ERC, nhắm vol 15% — {TAG}", pad=22)
    subtitle(ax, "Giá trị cổ phiếu / NAV theo ngày; phần còn lại là tiền mặt (lợi suất 0). Đặt lại mỗi đầu tháng.")
    fig.savefig(path)
    plt.close(fig)


def main() -> None:
    start, end = check_period(*IN_SAMPLE)  # chỉ trong mẫu
    df = pd.read_csv(NAV_PATH, index_col=0, parse_dates=True)
    if df.index.max() > end:
        raise ValueError(f"{NAV_PATH} có dữ liệu sau {end.date()} — ngoài mẫu đang niêm phong. Dừng.")
    nav = {k: df[f"{k}_nav"] for k in SERIES}
    nav["VN30"] = df["VN30_nav"]
    style()
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    dd = {k: v.dropna() / v.dropna().cummax() - 1 for k, v in nav.items()}
    monthly = {k: monthly_returns(nav[k]) for k in SERIES}
    rolling = {}
    for k in SERIES:
        r = nav_returns(nav[k])
        rolling[k] = (r.rolling(ROLL).mean() * ANN / (r.rolling(ROLL).std(ddof=1) * np.sqrt(ANN))).dropna()
    exposure = df["mom_erc_vt_exposure"].iloc[1:]

    figs = {
        "nav_log.png": lambda p: plot_nav(nav, p),
        "drawdown.png": lambda p: plot_drawdown(dd, p),
        "monthly_heatmap.png": lambda p: plot_heatmaps(monthly, p),
        "rolling_sharpe_12m.png": lambda p: plot_rolling_sharpe(rolling, p),
        "exposure_b.png": lambda p: plot_exposure(exposure, p),
    }
    for name, fn in figs.items():
        fn(FIG_DIR / name)

    summ = {k: return_summary(v, ANN) for k, v in nav.items()}
    commit, dirty = git_state()
    now = datetime.now().isoformat(timespec="seconds")
    lines = [
        f"# Tearsheet — {TAG}",
        "",
        f"Tạo lúc {now} bằng `scripts/tearsheet.py`, commit `{commit}`{' (có thay đổi chưa commit)' if dirty else ''}. "
        "Nguồn: `reports/backtest/nav.csv` (mốc 6, sau chi phí, luật giao dịch VN); không chạy lại backtest. "
        "**Chưa chạy ngoài mẫu.**",
        "",
        "| Chỉ số | " + " | ".join(LABELS[k] for k in nav) + " |",
        "|---|" + "---|" * len(nav),
    ]
    rows = [
        ("Lợi suất năm hóa", "cagr", pct), ("Tổng lợi suất", "total_return", lambda x: pct(x, 1)),
        ("Vol năm hóa", "vol", pct), ("Sharpe (rf = 0)", "sharpe", num), ("Sortino", "sortino", num),
        ("Max drawdown", "max_drawdown", pct), ("Calmar", "calmar", num),
        ("Tháng thắng", "monthly_win_rate", lambda x: pct(x, 0)), ("Skew ngày", "skew", num),
        ("Kurtosis ngày (chuẩn = 3)", "kurtosis", num),
    ]
    for label, key, f in rows:
        lines.append(f"| {label} | " + " | ".join(f(summ[k][key]) for k in nav) + " |")
    lines.append("| Đáy drawdown lớn nhất | " + " | ".join(f"{summ[k]['mdd_trough']:%d/%m/%Y}" for k in nav) + " |")
    lines.append("| Hồi phục | " + " | ".join(
        "chưa hồi phục" if pd.isna(summ[k]["mdd_recovery"]) else f"{summ[k]['mdd_recovery']:%d/%m/%Y}" for k in nav) + " |")
    lines += [
        "",
        "VN30INDEX là chỉ số GIÁ, không gồm cổ tức → so sánh thiên lệch có lợi cho chiến lược; so sánh công bằng là "
        "với (a). Sharpe, Sortino dùng lãi suất phi rủi ro 0.",
        "",
        "## NAV (trục log)",
        "",
        "![NAV](figures/nav_log.png)",
        "",
        "## Drawdown",
        "",
        "![Drawdown](figures/drawdown.png)",
        "",
        "## Lợi suất theo tháng",
        "",
        "![Lợi suất tháng](figures/monthly_heatmap.png)",
        "",
        "Tháng 02/2021 tính từ NAV khởi đầu 29/01/2021. Thang màu đối xứng quanh 0: xanh dương = lãi, đỏ = lỗ.",
        "",
        "## Sharpe cuốn chiếu 12 tháng",
        "",
        "![Sharpe 12 tháng](figures/rolling_sharpe_12m.png)",
        "",
        "## Exposure của (b)",
        "",
        "![Exposure (b)](figures/exposure_b.png)",
        "",
        f"Exposure (b): TB {num(exposure.mean())}, thấp nhất {num(exposure.min())}, cao nhất {num(exposure.max())}.",
        "",
        "Lần chạy ghi 1 dòng `logs/experiments.csv` (experiment = `m7a_tearsheet`).",
        "",
    ]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    def clean(v):
        return None if pd.isna(v) else (str(v.date()) if isinstance(v, pd.Timestamp) else
                                         (float(f"{float(v):.6g}") if not isinstance(v, bool) else v))

    append_log({
        "timestamp": now, "experiment": "m7a_tearsheet", "script": "scripts/tearsheet.py",
        "git_commit": commit, "git_dirty": dirty,
        "period_start": str(start.date()), "period_end": str(end.date()),
        "params": json.dumps({"source": "reports/backtest/nav.csv", "rolling_window": ROLL,
                              "figures": list(figs)}, ensure_ascii=False),
        "metrics": json.dumps({k: {m: clean(s[m]) for m in ("cagr", "sharpe", "sortino", "max_drawdown", "calmar")}
                               for k, s in summ.items()}, ensure_ascii=False),
        "note": "Mốc 7a: tearsheet (hình + bảng) từ NAV mốc 6, không chạy lại backtest; trong mẫu",
    })
    print(f"Đã ghi {REPORT_PATH.relative_to(ROOT)}, {len(figs)} hình trong {FIG_DIR.relative_to(ROOT)} "
          f"và thêm 1 dòng vào {LOG_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
