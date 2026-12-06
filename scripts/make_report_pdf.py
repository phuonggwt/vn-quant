"""Báo cáo PDF 6 trang cho người đọc ngoài (nhà tuyển dụng, ~5 phút): reports/vn-quant_bao_cao.pdf.

Chạy: python scripts/make_report_pdf.py [--preview-dir THƯ_MỤC]   (--preview-dir: lưu thêm PNG từng trang để soát)

- MỌI con số đọc từ file kết quả đã có (reports/*.csv, reports/*.md, config/*); không gõ tay. Thiếu số → dừng
  (ValueError "Thiếu số liệu: …"). Không chạy lại backtest, không đọc data/.
- Số test tự động lấy bằng cách chạy toàn bộ pytest (khoảng 15 giây); có test không đạt → dừng.
- Câu kết luận viết sẵn được kiểm tra với số liệu (hàm claim); không còn khớp → dừng.
- Dàn trang: A4 dọc, lề 2 cm; nội dung tràn lề / ô bảng tràn cột → dừng (không tự cắt).
- Chỉ dùng matplotlib (PdfPages), font Arial nhúng TrueType (đủ dấu tiếng Việt); bảng màu của scripts/tearsheet.py.
"""

import argparse
import json
import math
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

import matplotlib.dates  # noqa: E402
import matplotlib.ticker  # noqa: E402

from scripts.tearsheet import AXIS, BENCH_COLOR, GRID, INK, INK_2, SERIES  # noqa: E402

OUT_PATH = ROOT / "reports" / "vn-quant_bao_cao.pdf"
REPO_URL = "https://github.com/phuonggwt/vn-quant"
PROJECT = "vn-quant · Kiểm định chiến lược VN30"
TITLE = "Kiểm định chiến lược định lượng trên rổ VN30"
SUBTITLE = "Momentum, phân bổ theo rủi ro và mô phỏng luật thị trường Việt Nam"
AUTHOR = "Nguyễn Thu Phương"
SOURCE_NOTE = "Nguồn: CafeF, tính toán của tác giả."

PAGE_W, PAGE_H = 8.27, 11.69            # A4, inch
MARGIN = 2.0 / 2.54                     # 2 cm
X0, X1 = MARGIN, PAGE_W - MARGIN
TOP, BOTTOM = MARGIN, PAGE_H - MARGIN
BODY = 10.0
ACCENT = "#257de0"                       # slot 1 của bảng màu tearsheet
TABLE_HEAD_BG = "#f3f3f3"
STRATS = ["core_ew", "mom_erc_vt", "mom_erc"]
LABEL = {"core_ew": "(a) Chia đều", "mom_erc_vt": "(b) Mom. ERC nhắm vol",
         "mom_erc": "(c) Mom. ERC", "VN30": "VN30INDEX", "VNINDEX": "VNINDEX"}


# ---------------------------------------------------------------------------
# Số liệu: đọc từ file, thiếu → dừng
# ---------------------------------------------------------------------------


def need(cond, what: str):
    if not cond:
        raise ValueError(f"Thiếu số liệu: {what}")


def read_csv(rel: str) -> pd.DataFrame:
    path = ROOT / rel
    need(path.exists(), rel)
    return pd.read_csv(path)


def csv_val(df: pd.DataFrame, where: dict, col: str, what: str):
    sel = df
    for k, v in where.items():
        need(k in sel.columns, f"{what} (cột {k})")
        sel = sel[sel[k] == v]
    need(len(sel) == 1 and col in sel.columns, f"{what} ({where}, {col}): {len(sel)} dòng")
    val = sel[col].iloc[0]
    need(pd.notna(val), f"{what} ({where}, {col}) trống")
    return val


def md_text(rel: str) -> str:
    path = ROOT / rel
    need(path.exists(), rel)
    return path.read_text(encoding="utf-8")


def md_num(text: str, pattern: str, what: str, group: int = 1) -> str:
    m = re.search(pattern, text)
    need(m is not None, f"{what} (mẫu {pattern!r})")
    return m.group(group)


def yaml_cfg(name: str) -> dict:
    path = ROOT / "config" / f"{name}.yaml"
    need(path.exists(), str(path))
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def first_trade_date(nav: pd.DataFrame) -> pd.Timestamp:
    """Phiên khớp lệnh đầu tiên: phiên đầu có chi phí giao dịch > 0 ở bất kỳ chiến lược nào."""
    cost = nav[[f"{k}_cost" for k in STRATS]]
    traded = cost.index[(cost > 0).any(axis=1)]
    need(len(traded) > 0, "phiên khớp lệnh đầu tiên")
    return traded[0]


def parse_pytest_summary(text: str) -> int:
    """Số test đạt từ dòng tổng kết pytest; có test lỗi/hỏng hoặc không đọc được → dừng."""
    last = [ln for ln in text.strip().splitlines() if ln.strip()][-1]
    m = re.search(r"(\d+) passed", last)
    need(m is not None, f"kết quả pytest ({last!r})")
    if re.search(r"\d+ (failed|error|errors)\b", last):
        raise ValueError(f"pytest có test không đạt: {last}")
    return int(m.group(1))


def count_passing_tests() -> int:
    """Chạy toàn bộ pytest (không ghi cache) để lấy số test tự động — không gõ tay."""
    res = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise ValueError(f"pytest không đạt (mã {res.returncode}):\n{res.stdout[-2000:]}")
    return parse_pytest_summary(res.stdout)


def to_float(s: str) -> float:
    """Số trong báo cáo Markdown (dấu phẩy ngăn nghìn, chấm thập phân) → float."""
    return float(s.replace(",", ""))


def load_numbers() -> dict:
    n = {}
    comp = read_csv("reports/out_of_sample/comparison.csv")
    for item in [*STRATS, "VN30", "VNINDEX"]:
        for m in ("cagr", "vol", "sharpe", "max_drawdown"):
            for side in ("in_sample", "out_of_sample"):
                n[(item, m, side)] = float(csv_val(comp, {"item": item, "metric": m}, side, "so sánh trong/ngoài mẫu"))
    for item in STRATS:
        for m in ("cost_ann", "turnover_ann"):
            for side in ("in_sample", "out_of_sample"):
                n[(item, m, side)] = float(csv_val(comp, {"item": item, "metric": m}, side, "chi phí / vòng quay"))
    for sig in ("momentum", "low_vol"):
        for m in ("mean", "t_stat", "n"):
            for side in ("in_sample", "out_of_sample"):
                n[("ic", sig, m, side)] = float(csv_val(comp, {"item": f"ic_{sig}", "metric": m}, side, "IC"))
    for side, rel in (("in_sample", "reports/backtest/summary.csv"), ("out_of_sample", "reports/out_of_sample/summary.csv")):
        s = read_csv(rel)
        for k in STRATS:
            n[(k, "gross_cagr", side)] = float(csv_val(s, {"strategy": k, "run": "gross"}, "cagr", rel))
            n[(k, "net_cagr", side)] = float(csv_val(s, {"strategy": k, "run": "net"}, "cagr", rel))
    dsr = read_csv("reports/robustness/dsr.csv")
    for k in STRATS:
        for col in ("n_trials", "sr0_ann", "psr0", "dsr"):
            n[(k, "dsr", col)] = float(csv_val(dsr, {"strategy": k, "n_label": "thực tế"}, col, "DSR"))
    boot = read_csv("reports/robustness/bootstrap.csv")
    for side in ("in_sample", "out_of_sample"):
        for k in STRATS:
            for m in ("cagr", "sharpe"):
                for col in ("point", "lo", "hi"):
                    n[("boot", side, k, m, col)] = float(csv_val(boot, {"period": side, "item": k, "metric": m}, col,
                                                                 "bootstrap"))
        for pair in ("mom_erc_vt-core_ew", "mom_erc-core_ew"):
            for col in ("point", "lo", "hi", "prob_gt_0"):
                n[("boot", side, pair, col)] = float(csv_val(boot, {"period": side, "item": pair,
                                                                    "metric": "sharpe_diff"}, col, "bootstrap"))
    cost = read_csv("reports/robustness/cost_sensitivity.csv")
    for k in STRATS:
        for sc in (0.0, 1.0, 3.0):
            n[("cost", k, sc)] = float(csv_val(cost, {"strategy": k, "cost_scale": sc}, "cagr", "độ nhạy phí"))
            n[("cost_sr", k, sc)] = float(csv_val(cost, {"strategy": k, "cost_scale": sc}, "sharpe", "độ nhạy phí"))
    surv = read_csv("reports/robustness/survivorship.csv")
    for k in ("core_ew", "mom_erc"):
        for u, lab in (("right", "đúng (theo thời điểm)"), ("wrong", "SAI (danh sách cuối kỳ)")):
            n[("surv", k, u)] = float(csv_val(surv, {"strategy": k, "universe": lab}, "cagr", "thiên lệch sống sót"))
    var_is = read_csv("reports/risk_control/var_tests.csv")
    for method in ("hist", "gauss"):
        for lvl in (0.95, 0.99):
            where = {"portfolio": "core_equal_weight", "variant": "base", "method": method, "level": lvl}
            n[("var_is", method, lvl)] = float(csv_val(var_is, where, "rate", "VaR trong mẫu"))
            n[("var_is_p", method, lvl)] = float(csv_val(var_is, where, "p_pof", "VaR trong mẫu (Kupiec)"))
    var_oos = read_csv("reports/out_of_sample/var_tests.csv")
    for k in STRATS:
        for lvl in (0.95, 0.99):
            for col in ("rate", "p_pof", "p_ind"):
                n[("var_oos", k, lvl, col)] = float(csv_val(var_oos, {"strategy": k, "level": lvl}, col, "VaR ngoài mẫu"))
    expl = read_csv("reports/out_of_sample/explain_tickers.csv").sort_values("contrib_idx", ascending=False).head(5)
    need(len(expl) == 5, "explain_tickers.csv")
    n["expl_top_idx"], n["expl_top_a"] = float(expl["w_idx_mean"].sum()), float(expl["w_a_mean"].sum())
    n["expl_top_names"] = list(expl["ticker"])
    per = read_csv("reports/out_of_sample/explain_periods.csv")
    n["expl_r2_min"], n["expl_r2_max"] = float(per["r2"].min()), float(per["r2"].max())

    oos_md = md_text("reports/out_of_sample.md")
    n["tag_commit"] = md_num(oos_md, r"Tag `pre-oos`: commit `([0-9a-f]{40})`", "commit của tag pre-oos")
    n["oos_run"] = md_num(oos_md, r"Ngày chạy: (\d{4}-\d{2}-\d{2})T", "ngày chạy ngoài mẫu")
    n["oos_period"] = md_num(oos_md, r"Giai đoạn: (\d{4}-\d{2}-\d{2} → \d{4}-\d{2}-\d{2})", "giai đoạn ngoài mẫu")
    n["oos_rebal"] = int(md_num(oos_md, r"Tái cân bằng: (\d+) lần", "số lần tái cân bằng ngoài mẫu"))
    n["vn30_gap_run"] = int(md_num(oos_md, r"trong đó (\d+) phiên liên tiếp", "đợt trống VN30 dài nhất"))
    n["vn30_gap_oos"] = int(md_num(oos_md, r"\*\*Vol, Sharpe, Sortino của VN30INDEX bị méo:\*\* (\d+) phiên",
                                   "số phiên VN30 trống ngoài mẫu"))
    gaps_is = read_csv("reports/backtest/benchmark_gaps.csv")
    n["vn30_gap_is"] = int((gaps_is["kind"] == "khai_bao_thieu_dong").sum())
    need(n["vn30_gap_is"] > 0, "khoảng trống VN30 trong mẫu")

    dq = md_text("reports/data_quality.md")
    n["dq_tickers"] = int(to_float(md_num(dq, r"Số mã: \*\*([\d,]+)\*\*", "số mã")))
    n["dq_sessions"] = int(to_float(md_num(dq, r"số phiên \(lịch cổ phiếu\): \*\*([\d,]+)\*\*", "số phiên")))
    n["dq_rows"] = int(to_float(md_num(dq, r"số dòng: \*\*([\d,]+)\*\*", "số dòng")))
    n["dq_range"] = md_num(dq, r"khoảng ngày: (\d{4}-\d{2}-\d{2} → \d{4}-\d{2}-\d{2})", "khoảng ngày dữ liệu")
    n["dq_ev_a"] = int(to_float(md_num(dq, r"A_ref_price_cafef ([\d,]+) sự kiện", "sự kiện theo cột Thay đổi")))
    n["dq_ev_b"] = int(to_float(md_num(dq, r"B_ref_alt ([\d,]+) sự kiện", "sự kiện theo Giá điều chỉnh")))
    n["dq_vn30_a"] = to_float(md_num(dq, r"trung bình sự kiện/mã/năm: A = ([\d.]+)", "sự kiện/mã/năm A"))
    n["dq_vn30_f"] = to_float(md_num(dq, r"F = ([\d.]+) \(thực tế", "sự kiện/mã/năm F"))
    n["dq_arb"] = int(md_num(dq, r"\n(\d+) phiên \((\d+) trong mẫu\)\. Theo nhóm mã", "số phiên trọng tài"))
    n["dq_quar"] = int(md_num(dq, r"\n(\d+) dòng có ô bị cách ly", "số dòng cách ly"))
    n["dq_upcom"] = int(to_float(md_num(dq, r"Số phiên bị tách ra \(UPCOM/OTHER\): ([\d,]+)", "phiên UPCoM/OTHER")))
    n["dq_price_files"] = len(re.findall(r"\| CafeF_LichSuGia_HOSE_\d{8}-\d{8}\.xlsx \|", dq))
    need(n["dq_price_files"] > 0, "số file giá")
    ca = read_csv("config/corporate_actions_manual.csv")
    mwg = ca[ca["ticker"] == "MWG"]
    need(len(mwg) == 1, "sự kiện ghi tay MWG")
    n["mwg"] = mwg.iloc[0].to_dict()
    n["missing_sessions"] = len(read_csv("config/missing_sessions.csv"))
    risk_md = md_text("reports/risk.md")
    for lab, key in (("Mẫu", "sample"), ("Ledoit–Wolf \\(tương quan không đổi\\)", "lw"), ("EWMA λ = 0.94", "ewma")):
        n[("cond", key)] = to_float(md_num(risk_md, rf"\| {lab} \| ([\d.]+) \| [\d.]+ \| [\d.e+-]+ \| 100% \|",
                                           f"số điều kiện {key}"))
        n[("bias_mv", key)] = to_float(md_num(risk_md, rf"\| {lab} \| [\d.]+% \| [\d.]+% \| ([\d.]+) \| [\d.]+ \| [\d.]+ \| \d+ \|",
                                              f"bias ratio min-var {key}"))
    is_nav = pd.read_csv(ROOT / "reports" / "backtest" / "nav.csv", index_col=0, parse_dates=True)
    oos_nav = pd.read_csv(ROOT / "reports" / "out_of_sample" / "nav.csv", index_col=0, parse_dates=True)
    n["is_span"] = (is_nav.index[0], is_nav.index[-1])
    n["oos_span"] = (oos_nav.index[0], oos_nav.index[-1])
    n["is_nav"], n["oos_nav"] = is_nav, oos_nav
    mem = read_csv("config/vn30_membership.csv")
    starts = sorted(pd.to_datetime(mem.loc[mem["index"] == "VN30", "start_date"]).unique())
    need(len(starts) > 1, "các lần thay đổi rổ VN30")
    changes = pd.DatetimeIndex(starts[1:])                       # bỏ ngày bắt đầu của dữ liệu
    n["vn30_changes"] = len(changes)
    n["vn30_change_months"] = changes.month.value_counts()
    n["n_tests"] = count_passing_tests()
    n["is_first_trade"] = first_trade_date(is_nav)
    n["oos_first_trade"] = first_trade_date(oos_nav)
    # Giai đoạn niêm phong trong out_of_sample.md (01/01/2025 → phiên cuối) phải khớp NAV: NAV khởi đầu ở phiên
    # tín hiệu trước đó, lệnh đầu tiên khớp trong giai đoạn, phiên cuối trùng nhau.
    p_a, p_b = (pd.Timestamp(x) for x in n["oos_period"].split(" → "))
    need(oos_nav.index[0] < p_a <= n["oos_first_trade"] and p_b == oos_nav.index[-1],
         "giai đoạn ngoài mẫu khớp NAV ngoài mẫu")
    log = read_csv("logs/experiments.csv")
    boot_runs = log[log["experiment"] == "m7c_bootstrap"]
    need(len(boot_runs) == 1, "đúng 1 dòng log m7c_bootstrap")
    bp = json.loads(boot_runs["params"].iloc[0])
    n["boot_block"], n["boot_n"], n["boot_level"] = int(bp["block"]), int(bp["n_boot"]), float(bp["level"])
    need(all(abs(n[("boot", "out_of_sample", k, "sharpe", "point")] - n[(k, "sharpe", "out_of_sample")]) < 1e-4
             for k in STRATS), "bootstrap.csv khớp Sharpe ngoài mẫu")
    exch = read_csv("config/exchange_history.csv")
    n["exch_unverified"] = int((exch["source"] == "CẦN TRA").sum())
    n["missing_dates"] = list(read_csv("config/missing_sessions.csv")["date"])
    n["cfg"] = {k: yaml_cfg(k) for k in ("signals", "portfolio", "risk_control", "market", "backtest", "risk")}
    return n


# ---------------------------------------------------------------------------
# Định dạng số kiểu Việt Nam
# ---------------------------------------------------------------------------


def vn(x: float, d: int = 2) -> str:
    """Dấu chấm ngăn nghìn, dấu phẩy thập phân, dấu trừ '−'."""
    s = f"{abs(x):,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return ("−" if round(x, d) < 0 else "") + s


def pc(x: float, d: int = 2) -> str:
    return vn(100 * x, d) + "%"


def pp(x: float, d: int = 2) -> str:
    """Điểm phần trăm có dấu."""
    return ("+" if round(100 * x, d) > 0 else "") + vn(100 * x, d)


def pval(x: float) -> str:
    return "< 0,001" if x < 0.001 else vn(x, 3)


def ci(lo: float, hi: float, f) -> str:
    return f"[{f(lo)}; {f(hi)}]"


def dmy(ts) -> str:
    return pd.Timestamp(ts).strftime("%d/%m/%Y")


def iso_to_dmy(s: str) -> str:
    return " → ".join(dmy(x) for x in s.split(" → "))


# ---------------------------------------------------------------------------
# Dàn trang
# ---------------------------------------------------------------------------


class Page:
    def __init__(self, number: int, total: int, created: str):
        self.fig = plt.figure(figsize=(PAGE_W, PAGE_H))
        self.number = number
        self.renderer = self.fig.canvas.get_renderer()
        self.y = TOP + 0.12
        self.fig.text(X0 / PAGE_W, 1 - (TOP - 0.38) / PAGE_H, PROJECT, fontsize=8, color=INK_2, va="baseline")
        self.fig.text(X1 / PAGE_W, 1 - (TOP - 0.38) / PAGE_H, "Báo cáo dự án", fontsize=8, color=INK_2,
                      ha="right", va="baseline")
        self.hline(TOP - 0.3, color=AXIS, lw=0.6)
        self.hline(BOTTOM + 0.25, color=AXIS, lw=0.6)
        self.fig.text(X0 / PAGE_W, 1 - (BOTTOM + 0.45) / PAGE_H, f"Tạo ngày {created}", fontsize=8, color=INK_2)
        self.fig.text(X1 / PAGE_W, 1 - (BOTTOM + 0.45) / PAGE_H, f"Trang {number}/{total}", fontsize=8,
                      color=INK_2, ha="right")

    # -- công cụ --
    def hline(self, y, x0=X0, x1=X1, color=INK, lw=0.8):
        self.fig.add_artist(plt.Line2D([x0 / PAGE_W, x1 / PAGE_W], [1 - y / PAGE_H] * 2, color=color, lw=lw))

    def width(self, s: str, size: float, weight="normal") -> float:
        t = self.fig.text(0, 0, s, fontsize=size, weight=weight)
        w = t.get_window_extent(self.renderer).width / self.fig.dpi
        t.remove()
        return w

    def wrap(self, text: str, size: float, max_w: float, weight="normal") -> list[str]:
        lines, cur = [], ""
        for word in text.split(" "):
            cand = word if not cur else f"{cur} {word}"
            if self.width(cand, size, weight) <= max_w - 0.04 or not cur:   # chừa 0,04 inch: đo chữ ≠ in thật
                cur = cand
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        for ln in lines:
            if self.width(ln, size, weight) > max_w + 1e-6:
                raise ValueError(f"Trang {self.number}: từ quá dài, tràn lề: {ln!r}")
        return lines

    def advance(self, dy: float):
        self.y += dy
        if self.y > BOTTOM + 1e-6:
            raise ValueError(f"Trang {self.number}: nội dung tràn lề dưới ({self.y:.2f} > {BOTTOM:.2f} inch).")

    def put(self, x, y, s, size=BODY, weight="normal", color=INK, ha="left", style="normal"):
        self.fig.text(x / PAGE_W, 1 - y / PAGE_H, s, fontsize=size, weight=weight, color=color, ha=ha,
                      va="baseline", style=style)

    # -- khối nội dung --
    def title(self, text: str, sub: str | None = None):
        self.advance(0.32)
        self.put(X0, self.y, text, size=17, weight="bold")
        if sub:
            self.advance(0.24)
            self.put(X0, self.y, sub, size=9.5, color=INK_2)
        self.advance(0.1)

    def h1(self, text: str):
        self.advance(0.34)
        self.put(X0, self.y, text, size=13, weight="bold", color=INK)
        self.advance(0.07)
        self.hline(self.y, color=ACCENT, lw=1.2)
        self.advance(0.04)

    def h2(self, text: str):
        self.advance(0.27)
        self.put(X0, self.y, text, size=11, weight="bold")
        self.advance(0.03)

    def para(self, text: str, size=BODY, color=INK, indent=0.0, gap=0.07, weight="normal", style="normal"):
        lh = size * 1.38 / 72
        lines = self.wrap(text, size, X1 - X0 - indent, weight)
        self.advance(gap)
        for ln in lines:
            self.advance(lh)
            self.put(X0 + indent, self.y, ln, size=size, color=color, weight=weight, style=style)

    def bullets(self, items: list[str], size=BODY, gap=0.05, marker="•"):
        lh = size * 1.38 / 72
        ind = 0.18
        for it in items:
            lines = self.wrap(it, size, X1 - X0 - ind)
            self.advance(gap)
            for i, ln in enumerate(lines):
                self.advance(lh)
                if i == 0:
                    self.put(X0 + 0.04, self.y, marker, size=size, color=ACCENT if marker == "•" else INK,
                             weight="bold")
                self.put(X0 + ind, self.y, ln, size=size)

    def table(self, header: list[str], rows: list[list[str]], widths: list[float], align: list[str],
              size=8.6, bold_rows=(), gap=0.1, note: str | None = None):
        # widths là tỷ lệ tương đối, co giãn về đúng bề rộng vùng in; ô tràn cột vẫn bị chặn bên dưới
        scale = (X1 - X0) / sum(widths)
        widths = [w * scale for w in widths]
        xs = [X0]
        for w in widths:
            xs.append(xs[-1] + w)
        pad = 0.05
        rh = size * 1.62 / 72
        self.advance(gap)
        head_lines = [[ln for part in h.split("\n") for ln in self.wrap(part, size, w - 2 * pad, "bold")]
                      for h, w in zip(header, widths)]          # "\n" trong tiêu đề: xuống dòng chủ động
        n_head = max(len(h) for h in head_lines)
        top = self.y
        self.advance(rh * n_head + 0.04)
        self.fig.add_artist(plt.Rectangle((X0 / PAGE_W, 1 - self.y / PAGE_H), (X1 - X0) / PAGE_W,
                                          (self.y - top) / PAGE_H, color=TABLE_HEAD_BG, lw=0, zorder=0))
        for j, (hl, w) in enumerate(zip(head_lines, widths)):
            for i, ln in enumerate(hl):
                y = top + rh * (i + 1) + rh * (n_head - len(hl)) - 0.02
                x = xs[j] + pad if align[j] == "left" else xs[j + 1] - pad
                self.put(x, y, ln, size=size, weight="bold", ha="left" if align[j] == "left" else "right")
        self.hline(top, lw=0.9)
        self.hline(self.y, lw=0.6)
        lh = size * 1.25 / 72
        for r_i, row in enumerate(rows):
            bold = "bold" if r_i in bold_rows else "normal"
            cells = []
            for j, cell in enumerate(row):
                if align[j] == "left":          # chữ: được xuống dòng trong ô
                    cells.append(self.wrap(cell, size, widths[j] - 2 * pad, bold))
                else:                           # số: phải nằm trên một dòng, không thì dừng
                    if self.width(cell, size, bold) > widths[j] - 2 * pad + 1e-6:
                        raise ValueError(f"Trang {self.number}: ô bảng tràn cột: {cell!r}")
                    cells.append([cell])
            n_ln = max(len(c) for c in cells)
            row_top = self.y
            self.advance(rh + lh * (n_ln - 1))
            for j, lines in enumerate(cells):
                x = xs[j] + pad if align[j] == "left" else xs[j + 1] - pad
                for i, ln in enumerate(lines):
                    self.put(x, row_top + rh - 0.045 + lh * i, ln, size=size, weight=bold,
                             ha="left" if align[j] == "left" else "right")
            if r_i < len(rows) - 1:
                self.hline(self.y + 0.0, color=GRID, lw=0.5)
        self.advance(0.03)
        self.hline(self.y, lw=0.9)
        if note:
            self.para(note, size=7.8, color=INK_2, gap=0.03)

    def image(self, path: Path, width: float, x: float = X0, advance=True) -> float:
        need(path.exists(), str(path))
        img = mpimg.imread(path)
        h = width * img.shape[0] / img.shape[1]
        if self.y + h > BOTTOM + 1e-6:
            raise ValueError(f"Trang {self.number}: hình {path.name} tràn lề dưới.")
        ax = self.fig.add_axes([x / PAGE_W, 1 - (self.y + h) / PAGE_H, width / PAGE_W, h / PAGE_H])
        ax.imshow(img, interpolation="lanczos")
        ax.axis("off")
        if advance:
            self.advance(h)
        return h

    def panels(self, n: int, height: float, left=0.42, gap=0.45, bottom=0.42) -> list:
        """n ô đồ thị cạnh nhau, rộng hết vùng in; chừa chỗ nhãn trục trái và chú giải dưới."""
        if self.y + height > BOTTOM + 1e-6:
            raise ValueError(f"Trang {self.number}: hình tràn lề dưới.")
        w = (X1 - X0 - left * n - gap * (n - 1)) / n
        axes = []
        for i in range(n):
            x = X0 + left + i * (w + left + gap)
            axes.append(self.fig.add_axes([x / PAGE_W, 1 - (self.y + height - bottom) / PAGE_H, w / PAGE_W,
                                           (height - bottom - 0.22) / PAGE_H]))
        self.legend_y = self.y + height - 0.03
        self.advance(height)
        return axes

    def caption(self, num: int, text: str, x=X0, width=X1 - X0):
        lines = self.wrap(f"Hình {num}. {text} {SOURCE_NOTE}", 8, width)
        for ln in lines:
            self.advance(8 * 1.35 / 72)
            self.put(x, self.y, ln, size=8, color=INK_2)

    def flow(self, steps: list[str], height=0.66):
        """Sơ đồ ngang các bước (hộp + mũi tên); chữ tràn hộp → dừng."""
        self.advance(0.1)
        ax = self.fig.add_axes([X0 / PAGE_W, 1 - (self.y + height) / PAGE_H, (X1 - X0) / PAGE_W, height / PAGE_H])
        ax.set_xlim(-0.003, 1.003)
        ax.set_ylim(0, 1)
        ax.axis("off")
        n = len(steps)
        gap = 0.022
        w = (1 - gap * (n - 1)) / n
        box_in = w * (X1 - X0) - 0.08            # bề rộng chữ tối đa trong hộp (inch)
        for i, s in enumerate(steps):
            x = i * (w + gap)
            for ln in s.split("\n"):
                if self.width(ln, 7, "bold" if ln == s.split("\n")[0] else "normal") > box_in:
                    raise ValueError(f"Trang {self.number}: chữ tràn hộp sơ đồ: {ln!r}")
            ax.add_patch(FancyBboxPatch((x, 0.04), w, 0.92, boxstyle="round,pad=0,rounding_size=0.02",
                                        fc="#eef4fc", ec=ACCENT, lw=0.9))
            head, *rest = s.split("\n")
            ax.text(x + w / 2, 0.70, head, ha="center", va="center", fontsize=7, color=INK, weight="bold")
            ax.text(x + w / 2, 0.36, "\n".join(rest), ha="center", va="center", fontsize=7, color=INK,
                    linespacing=1.2)
            if i < n - 1:
                ax.add_patch(FancyArrowPatch((x + w + 0.002, 0.5), (x + w + gap - 0.002, 0.5),
                                             arrowstyle="-|>", mutation_scale=7, color=INK_2, lw=0.8))
        self.advance(height)


# ---------------------------------------------------------------------------
# Hình (vẽ trực tiếp từ NAV đã lưu, bảng màu tearsheet)
# ---------------------------------------------------------------------------

FIG_LABEL = {"core_ew": "(a) Chia đều", "mom_erc_vt": "(b) Momentum ERC nhắm vol 15%", "mom_erc": "(c) Momentum ERC",
             "VN30": "VN30INDEX (chỉ số giá)", "VNINDEX": "VNINDEX (chỉ số giá)"}
BENCH_STYLE = {"VN30": "--", "VNINDEX": ":"}


def nav_series(nav: pd.DataFrame) -> dict:
    """NAV (tỷ đồng) từng chiến lược + chỉ số; chỉ số bỏ phiên trống (nối thẳng qua khoảng trống)."""
    out = {}
    for k in [*STRATS, "VN30", "VNINDEX"]:
        col = f"{k}_nav"
        if col in nav.columns:
            s = nav[col].dropna() / 1e9
            need(len(s) > 1, f"NAV {k}")
            out[k] = s
    return out


def gap_runs(nav: pd.DataFrame, col: str = "VN30_nav", min_len: int = 2) -> list[tuple]:
    """Các đoạn ≥ min_len phiên liên tiếp chỉ số không có điểm: (phiên có điểm trước, phiên có điểm sau)."""
    miss = nav[col].isna().to_numpy()
    idx = nav.index
    runs, i = [], 1
    while i < len(miss):
        if miss[i]:
            j = i
            while j < len(miss) and miss[j]:
                j += 1
            if j - i >= min_len:
                runs.append((idx[i - 1], idx[min(j, len(idx) - 1)]))
            i = j
        else:
            i += 1
    return runs


def style_ax(ax, ylabel: str):
    ax.grid(axis="y", color=GRID, lw=0.5)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
        ax.spines[side].set_linewidth(0.6)
    ax.tick_params(labelsize=7, colors=INK_2, length=2.5, width=0.6)
    ax.set_ylabel(ylabel, fontsize=7.5, color=INK_2)
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%m/%Y"))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: vn(v, 0) if abs(v) >= 1 or v == 0
                                                                 else vn(v, 1)))


def draw_lines(ax, series: dict, gaps: list[tuple], title: str):
    for a, b in gaps:
        ax.axvspan(a, b, color="#e4e4e4", lw=0, zorder=0)
    for k, s in series.items():
        if k in STRATS:
            ax.plot(s.index, s.values, color=SERIES[k], lw=1.1, label=FIG_LABEL[k], zorder=3)
        else:
            ax.plot(s.index, s.values, color=BENCH_COLOR, lw=0.9, ls=BENCH_STYLE[k], label=FIG_LABEL[k], zorder=2)
    ax.set_title(title, fontsize=8.5, color=INK, loc="left", pad=4, weight="bold")
    ax.margins(x=0.01)


def figure_pair(p: "Page", left: dict, right: dict, gaps: list[tuple], titles: tuple, ylabel: str, logy=False):
    axes = p.panels(2, 2.75, bottom=0.62)
    for ax, ser, gp, t in zip(axes, (left, right), ([], gaps), titles):
        draw_lines(ax, ser, gp, t)
        style_ax(ax, ylabel)
        if ax is axes[0]:
            ax.xaxis.set_major_locator(matplotlib.dates.YearLocator())
            ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%Y"))
        else:
            ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=(1, 7)))
    if logy:
        axes[0].set_yscale("log")
        axes[0].yaxis.set_major_locator(matplotlib.ticker.FixedLocator([8, 10, 12, 14, 16, 18]))
        axes[0].yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        axes[0].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: vn(v, 0)))
    handles, labels = axes[1].get_legend_handles_labels()
    if gaps:
        handles.append(plt.Rectangle((0, 0), 1, 1, color="#e4e4e4"))
        labels.append("VN30INDEX thiếu điểm")
    p.fig.legend(handles, labels, loc="lower center", ncol=3, fontsize=7, frameon=False,
                 bbox_to_anchor=((X0 + X1) / 2 / PAGE_W, 1 - p.legend_y / PAGE_H), handlelength=2.2,
                 columnspacing=1.4)


# ---------------------------------------------------------------------------
# Nội dung
# ---------------------------------------------------------------------------


def surv_gap(n: dict, k: str) -> float:
    """Lợi suất năm hóa vũ trụ SAI − vũ trụ đúng (thí nghiệm thiên lệch sống sót)."""
    return n[("surv", k, "wrong")] - n[("surv", k, "right")]


def nav_start_note(n: dict) -> str:
    """Chú thích mốc bắt đầu, cùng một mẫu cho hai giai đoạn (dùng ở mọi trang)."""
    return (f"Trong mẫu: NAV khởi đầu {dmy(n['is_span'][0])} (toàn tiền mặt), lệnh đầu tiên khớp "
            f"{dmy(n['is_first_trade'])}. Ngoài mẫu: NAV khởi đầu {dmy(n['oos_span'][0])} (toàn tiền mặt), lệnh "
            f"đầu tiên khớp {dmy(n['oos_first_trade'])}.")


def period(n: dict, side: str) -> str:
    """Giai đoạn ghi thống nhất ở mọi trang: ngày NAV khởi đầu → phiên cuối."""
    a, b = n["is_span"] if side == "in_sample" else n["oos_span"]
    return f"{dmy(a)} → {dmy(b)}"


def build(n: dict, created: str) -> list[plt.Figure]:
    total = 6
    pages = []
    cfg = n["cfg"]
    S = lambda k, m, side: n[(k, m, side)]  # noqa: E731
    fig_no = iter(range(1, 20))
    is_a, is_b = n["is_span"]
    oos_a, oos_b = n["oos_span"]
    b_vs_a_oos = S("mom_erc_vt", "cagr", "out_of_sample") - S("core_ew", "cagr", "out_of_sample")
    diff_b = ("boot", "out_of_sample", "mom_erc_vt-core_ew")
    dsrs = [n[(k, "dsr", "dsr")] for k in STRATS]

    # Các câu kết luận viết sẵn dưới đây chỉ đúng nếu số liệu thỏa điều kiện → kiểm tra, sai thì dừng.
    def claim(cond, text):
        if not cond:
            raise ValueError(f"Câu kết luận không còn khớp số liệu: {text}")

    oos_sr = {k: S(k, "sharpe", "out_of_sample") for k in STRATS}
    claim(b_vs_a_oos < 0, "(b) kém (a) ngoài mẫu")
    claim(n[diff_b + ("hi",)] < 0, "KTC chênh lệch Sharpe (b) − (a) không chứa 0")
    claim(max(oos_sr, key=oos_sr.get) == "core_ew", "(a) có Sharpe ngoài mẫu cao nhất trong ba chiến lược")
    claim(all(S(k, "cagr", "out_of_sample") < S("VN30", "cagr", "out_of_sample") for k in STRATS),
          "không chiến lược nào thắng VN30INDEX ngoài mẫu")
    claim(max(dsrs) < 0.95, "DSR dưới 0,95")
    claim(all(abs(n[("ic", s, "t_stat", side)]) < 1.96 for s in ("momentum", "low_vol")
              for side in ("in_sample", "out_of_sample")), "IC không có ý nghĩa thống kê")
    drag = {k: {side: S(k, "gross_cagr", side) - S(k, "net_cagr", side) for side in ("in_sample", "out_of_sample")}
            for k in STRATS}
    claim(all(drag[k][s] >= 0.0095 for k in ("mom_erc_vt", "mom_erc") for s in drag[k])
          and all(v < 0.01 for v in drag["core_ew"].values()), "chi phí ăn ~1 điểm % momentum, < 1 điểm % chia đều")
    claim(n[("var_is", "gauss", 0.99)] > 0.01 and n[("var_is_p", "gauss", 0.99)] < 0.05,
          "VaR Gauss 99% bị bác trong mẫu")
    claim(all(n[("var_is_p", "hist", lv)] >= 0.05 for lv in (0.95, 0.99)), "VaR lịch sử đạt kiểm định Kupiec")
    claim(0 < surv_gap(n, "core_ew") < surv_gap(n, "mom_erc"), "vũ trụ sai thổi phồng lợi suất, (a) ít hơn (c)")
    cm = n["vn30_change_months"]
    claim(set(cm.index[:2]) == {2, 8} and cm.loc[[2, 8]].sum() > n["vn30_changes"] / 2,
          "rổ VN30 phần lớn thay đổi vào tháng 2 và tháng 8")
    claim(n[("cond", "lw")] < n[("cond", "sample")] < n[("cond", "ewma")], "thứ tự số điều kiện LW < mẫu < EWMA")
    claim(n[("bias_mv", "ewma")] > 1 > n[("bias_mv", "lw")], "EWMA đánh giá thấp vol khi tối ưu, LW thì không")

    # ===== Trang 1 — Tóm tắt điều hành =====
    p = Page(1, total, created)
    p.title(TITLE, f"{SUBTITLE} · Tác giả: {AUTHOR}")
    p.h1("1. Tóm tắt điều hành")
    p.para("VN30 gồm 30 cổ phiếu có vốn hóa và thanh khoản hàng đầu sàn HOSE, được xem xét lại định kỳ, và là rổ cơ "
           "sở của hợp đồng tương lai chỉ số VN30. Nhờ thanh khoản tốt, một danh mục cỡ tổ chức có thể giao dịch "
           "thực tế trên rổ này.")
    p.para("Dự án kiểm định một quy trình đầu tư định lượng trên rổ này: chỉ mua, tái cân bằng mỗi tháng, mô phỏng "
           "luật giao dịch Việt Nam. Ba chiến lược được khai báo trước khi xem kết quả: (a) chia đều cả rổ, làm mốc "
           f"so sánh; (b) chiến lược chính, chọn {cfg['portfolio']['momentum_top_n']} mã có đà tăng giá (momentum) "
           "mạnh nhất, phân bổ để mỗi mã đóng góp rủi ro như nhau và giữ biến động quanh "
           f"{pc(cfg['risk_control']['target_vol'], 0)}/năm; (c) như (b) nhưng không kiểm soát biến động. Giai đoạn "
           f"{period(n, 'in_sample')} dùng để thiết kế (trong mẫu); giai đoạn {period(n, 'out_of_sample')} (ngoài "
           "mẫu) được niêm phong đến lần chạy duy nhất. Mọi kết quả đã trừ phí và thuế.")
    p.flow(["1 · Dữ liệu\nCafeF\nlàm sạch", "2 · Tín hiệu\nmomentum\nlow-vol", "3 · Rủi ro Σ\nLedoit–Wolf\nEWMA",
            "4 · Phân bổ\nchia đều\nERC, HRP", "5 · Kiểm soát\nnhắm vol\nVaR", "6 · Backtest\nluật thị\ntrường VN",
            "7 · Đánh giá\nDSR\nbootstrap"])
    p.h2("Kết quả chính (sau chi phí)")
    rows = []
    for k in [*STRATS, "VN30"]:
        rows.append([LABEL[k]] + [f(S(k, m, side)) for side in ("in_sample", "out_of_sample")
                                  for m, f in (("cagr", pc), ("sharpe", vn), ("max_drawdown", pc))])
    p.table(["Chiến lược", "Lợi suất trong mẫu (%/năm)", "Sharpe trong mẫu", "Max DD trong mẫu (%)",
             "Lợi suất ngoài mẫu (%/năm)", "Sharpe ngoài mẫu", "Max DD ngoài mẫu (%)"],
            rows, [2.25, 0.95, 0.8, 0.85, 0.95, 0.8, 0.85], ["left"] + ["right"] * 6,
            note=f"Max DD: mức sụt giảm lớn nhất từ đỉnh. {nav_start_note(n)} VN30INDEX là chỉ số giá (không gồm cổ "
                 f"tức); Sharpe ngoài mẫu của chỉ số bị méo vì {n['vn30_gap_run']} phiên liên tiếp thiếu điểm được "
                 "gộp thành một lợi suất.")
    p.h2("Ba kết luận then chốt")
    p.bullets([
        "Chiến lược chính thất bại khi gặp dữ liệu mới: gần như không sinh lời "
        f"({pc(S('mom_erc_vt', 'cagr', 'out_of_sample'))}/năm), trong khi chia đều cả rổ đạt "
        f"{pc(S('core_ew', 'cagr', 'out_of_sample'))}/năm. Khoảng cách này khó có thể chỉ do ngẫu nhiên: khoảng tin cậy 90% "
        "của chênh lệch Sharpe nằm hẳn dưới 0.",
        "Cách đơn giản nhất lại tốt nhất trong ba chiến lược: chia đều có Sharpe ngoài mẫu cao nhất "
        f"({vn(S('core_ew', 'sharpe', 'out_of_sample'))}). Điều này khớp với nghiên cứu của DeMiguel, Garlappi & "
        "Uppal (2009) về danh mục chia đều.",
        "Không chiến lược nào thắng VN30INDEX ngoài mẫu "
        f"({pc(S('VN30', 'cagr', 'out_of_sample'))}/năm). Dấu hiệu đã có từ trước: Deflated Sharpe, mức tin rằng "
        f"kết quả không do may mắn, chỉ {vn(min(dsrs), 2)}–{vn(max(dsrs), 2)} (cần 0,95).",
    ])
    p.h2("Điểm nổi bật về phương pháp")
    p.bullets([
        "Không nhìn trước tương lai: rổ VN30 được lấy đúng theo từng thời điểm. Nếu dùng danh sách cuối kỳ cho quá "
        f"khứ, lợi suất bị thổi phồng thêm {pp(surv_gap(n, 'core_ew'))} đến {pp(surv_gap(n, 'mom_erc'))} điểm %/năm.",
        f"Mô phỏng sát thực tế: lô {cfg['market']['lot_size']} cổ phiếu, trần/sàn, "
        f"T+{cfg['market']['settlement_days']}, phí, thuế và giới hạn thanh khoản.",
        "Khóa trước, chạy một lần: tham số khóa bằng git tag pre-oos; ngoài mẫu chỉ chạy đúng một lần.",
        "Dữ liệu được kiểm soát: lỗi dữ liệu CafeF xử lý theo quy tắc, có ghi lại; "
        f"{vn(n['n_tests'], 0)} test tự động.",
    ])
    p.para(f"Mã nguồn: {REPO_URL.removeprefix('https://')}", gap=0.1, weight="bold")
    pages.append(p)

    # ===== Trang 2 — Dữ liệu & kiểm soát chất lượng =====
    p = Page(2, total, created)
    p.h1("2. Bối cảnh thị trường và dữ liệu")
    mk0 = cfg["market"]
    p.h2("Bối cảnh thị trường")
    p.bullets([
        f"Biên độ giá trên HOSE là ±{pc(mk0['price_limit']['HOSE'], 0)}, nên có phiên cổ phiếu đứng ở giá trần hoặc "
        "sàn và khó khớp lệnh → backtest không mua ở giá trần, không bán ở giá sàn.",
        f"Thanh toán T+{mk0['settlement_days']}, lô {mk0['lot_size']} cổ phiếu, thuế bán "
        f"{pc(mk0['fees']['sell_tax'], 1)} → cả ba được mô phỏng, cùng phí giao dịch và giới hạn thanh khoản.",
        f"Rổ VN30 thay đổi định kỳ ({n['vn30_changes']} lần trong dữ liệu, phần lớn vào tháng 2 và tháng 8) → "
        "danh sách mã lấy theo từng thời điểm, không dùng danh sách hiện tại cho quá khứ.",
        "Nhà đầu tư cá nhân chiếm phần lớn giao dịch, nên xu hướng giá có thể kéo dài theo tâm lý đám đông → một lý "
        "do để thử tín hiệu momentum (giả thuyết, không phải kết luận).",
    ], size=9.5, gap=0.03)
    p.h2("Nguồn dữ liệu")
    p.para("Với dữ liệu giá, một lỗi nhỏ có thể tạo ra khoản lãi hoặc lỗ không có thật. Vì vậy làm sạch dữ liệu là "
           "phần chính của dự án, không phải bước phụ.", weight="bold")
    p.para(f"Dữ liệu gồm {n['dq_price_files']} file lịch sử giá sàn HOSE (mỗi năm một file) và số liệu hai chỉ số "
           f"VN30INDEX, VNINDEX, tải thủ công từ CafeF. Sau khi chuẩn hóa còn {vn(n['dq_tickers'], 0)} mã, "
           f"{vn(n['dq_sessions'], 0)} phiên và {vn(n['dq_rows'], 0)} dòng dữ liệu ({iso_to_dmy(n['dq_range'])}). "
           "Thành phần rổ VN30 theo thời gian, lịch sử chuyển sàn và các sự kiện quyền bị thiếu được ghi tay, kèm "
           "nguồn cho từng dòng.")
    p.h2("Nguyên tắc xử lý")
    p.bullets([
        "Không sửa, không đoán dữ liệu gốc. Ô sai được cách ly và để trống, kèm giá trị gốc và lý do. Có "
        f"{vn(n['dq_quar'], 0)} dòng bị cách ly giá mở cửa/cao/thấp; giá đóng cửa vẫn giữ.",
        "Giá điều chỉnh chỉ dùng để tính lợi suất; trần/sàn, lô và bước giá dùng giá thực tế. Giá còn thiếu "
        "không được tự điền; phiên giao dịch lại sau tạm ngừng mang lợi suất của cả quãng ngừng.",
        "Giá tham chiếu mặc định lấy từ cột \"Giá điều chỉnh\" của CafeF. Khi giá đóng cửa vượt biên độ "
        f"±{pc(cfg['market']['price_limit']['HOSE'], 0)} theo nguồn này nhưng hợp lệ theo nguồn kia, biên độ được "
        f"dùng để chọn nguồn đúng: {vn(n['dq_arb'], 0)} phiên được đổi.",
    ])
    p.h2("Phát hiện về dữ liệu CafeF")
    mwg = n["mwg"]
    p.table(["Phát hiện", "Bằng chứng", "Cách xử lý"], [
        ["Cột \"Thay đổi\" nhiễu hàng loạt", f"{vn(n['dq_ev_a'], 0)} \"sự kiện\" giả; mã VN30 TB "
                                             f"{vn(n['dq_vn30_a'], 1)} sự kiện/mã/năm", "Không dùng làm nguồn chính"],
        ["Nguồn \"Giá điều chỉnh\"", f"{vn(n['dq_ev_b'], 0)} sự kiện; sau kiểm chứng: {vn(n['dq_vn30_f'], 1)} sự "
                                     "kiện/mã VN30/năm", "Nguồn chính, đối chiếu biên độ"],
        [f"Sự kiện bị cả hai nguồn sót", f"MWG {dmy(mwg['ex_date'])}: cổ tức {vn(float(mwg['cash_per_share']), 0)}đ"
                                         f" + cổ phiếu {vn(100 * float(mwg['stock_ratio']), 0)}%",
         "Ghi tay, nguồn VSD"],
        ["Luật UPCoM / chuyển sàn", f"{vn(n['dq_upcom'], 0)} phiên ở sàn cũ trong file \"HOSE\"",
         "Lịch sử sàn ghi tay có nguồn"],
        ["Chỉ số thiếu dòng", f"VN30INDEX: {n['vn30_gap_is']} phiên trong mẫu, {n['vn30_gap_oos']} ngoài mẫu "
                              f"({n['vn30_gap_run']} liên tiếp)", "Khai báo, không điền; gộp lợi suất"],
        ["Ngày thiếu toàn thị trường", f"{n['missing_sessions']} ngày: "
                                       + "; ".join(dmy(d) for d in n["missing_dates"]),
         "Khai báo; phiên kế tiếp gộp lợi suất"],
    ], [1.85, 2.75, 2.09], ["left", "left", "left"], size=8.4)
    p.para("Mọi quyết định xử lý dữ liệu, gồm các phương án đã cân nhắc, bằng chứng và lý do chọn, đều được ghi "
           "trong nhật ký dự án.", size=9, color=INK_2, gap=0.12)
    p.h2("Một ví dụ cụ thể")
    p.para(f"Ngày {dmy(mwg['ex_date'])}, MWG chia cổ phiếu {vn(100 * float(mwg['stock_ratio']), 0)}%, nên giá tham "
           f"chiếu giảm khoảng {pc(1 - 1 / (1 + float(mwg['stock_ratio'])), 0)}. Cả hai nguồn của CafeF đều bỏ sót "
           "sự kiện này. Nếu không sửa, dữ liệu sẽ có một \"cú sập\" giả, làm sai tín hiệu momentum, độ biến động và "
           "kết quả backtest. Ngược lại, tin hoàn toàn vào cột \"Thay đổi\" sẽ tạo ra hàng chục nghìn điều chỉnh "
           "giá không có thật.")
    pages.append(p)

    # ===== Trang 3 — Phương pháp =====
    p = Page(3, total, created)
    sc, pcf, rc, mk, bt, rk = (cfg[k] for k in ("signals", "portfolio", "risk_control", "market", "backtest", "risk"))
    p.h1("3. Phương pháp")
    p.para(f"Với chưa đến {vn(math.ceil((is_b - is_a).days / 365.25), 0)} năm dữ liệu thiết kế, mô hình càng nhiều "
           "tham số càng dễ \"học thuộc\" nhiễu. Các phương pháp dưới đây được chọn vì đơn giản; tham số cố định từ "
           "đầu và không tối ưu theo kết quả.", weight="bold")
    p.h2("Tín hiệu và cách đo sức dự báo")
    p.para(f"Dự án dùng hai tín hiệu quen thuộc. Momentum 12-1 đo lợi suất từ {sc['momentum']['lookback']} đến "
           f"{sc['momentum']['skip']} phiên trước, tức 12 tháng và bỏ tháng gần nhất. Low-vol ưu tiên mã có biến động "
           f"thấp trong {sc['low_vol']['window']} phiên. Mỗi mã cần ít nhất {sc['min_obs']} phiên dữ liệu hợp lệ. Sức "
           "dự báo được đo bằng hệ số thông tin (IC): tương quan hạng giữa tín hiệu cuối tháng và lợi suất tháng "
           "sau. Chỉ momentum được dùng trong chiến lược; low-vol được đánh giá nhưng không đưa vào chiến lược.")
    ic = lambda s, side: (f"{vn(n[('ic', s, 'mean', side)], 3)} (t = {vn(n[('ic', s, 't_stat', side)])}, "  # noqa: E731
                          f"{int(n[('ic', s, 'n', side)])} tháng)")
    p.table(["Tín hiệu", "IC TB trong mẫu", "IC TB ngoài mẫu"],
            [["Momentum 12-1", ic("momentum", "in_sample"), ic("momentum", "out_of_sample")],
             ["Low-vol", ic("low_vol", "in_sample"), ic("low_vol", "out_of_sample")]],
            [1.6, 2.5, 2.5], ["left", "right", "right"],
            note="Trong ngoặc: thống kê t và số tháng. Cả hai tín hiệu đều không có ý nghĩa thống kê ở cả hai giai "
                 "đoạn (|t| dưới 2).")
    p.h2("Mô hình rủi ro")
    p.para(f"Ma trận hiệp phương sai được ước lượng trên {rk['window']} phiên gần nhất. Ma trận mẫu thông thường kém "
           f"ổn định (số điều kiện trung bình {vn(n[('cond', 'sample')], 1)}), nên tầng phân bổ dùng Ledoit–Wolf, "
           f"co về tương quan không đổi ({vn(n[('cond', 'lw')], 1)}). EWMA (λ = {vn(rk['ewma_lambda'], 2)}) phản ứng "
           f"nhanh hơn nhưng nhiễu hơn nhiều ({vn(n[('cond', 'ewma')], 1)}), nên chỉ được dùng để đo biến động danh "
           "mục. Khi dùng EWMA để tối ưu, danh mục phương sai tối thiểu có biến động thực bằng "
           f"{vn(n[('bias_mv', 'ewma')], 3)} lần dự báo; với Ledoit–Wolf tỷ lệ này là {vn(n[('bias_mv', 'lw')], 3)}.")
    p.h2("Phân bổ và kiểm soát rủi ro")
    p.bullets([
        "Bốn cách phân bổ được so sánh: chia đều, nghịch đảo biến động, đóng góp rủi ro bằng nhau (ERC) và HRP "
        f"(López de Prado 2016). Tất cả chỉ mua, tối đa {pc(pcf['max_weight'], 0)} mỗi mã. Chia đều và ERC được "
        "chọn trước khi kiểm định.",
        f"Nhắm biến động: tỷ trọng cổ phiếu = min(1; {pc(rc['target_vol'], 0)} / biến động dự báo). Phần còn lại "
        "giữ tiền mặt với lợi suất 0 (giả định thận trọng); không vay ký quỹ.",
        "Rủi ro 1 ngày (VaR): giả định phân phối chuẩn đánh giá thấp rủi ro đuôi. Ở mức 99%, tỷ lệ ngày lỗ vượt "
        f"VaR là {pc(n[('var_is', 'gauss', 0.99)])} thay vì 1% (kiểm định Kupiec bác, p "
        f"{pval(n[('var_is_p', 'gauss', 0.99)])}). VaR lịch sử đạt kiểm định, với tỷ lệ vượt "
        f"{pc(n[('var_is', 'hist', 0.95)])} và {pc(n[('var_is', 'hist', 0.99)])} ở mức 95% và 99% (trong mẫu).",
    ])
    p.h2("Luật thị trường Việt Nam trong backtest")
    fees = mk["fees"]
    p.table(["Quy tắc", "Mô phỏng"], [
        ["Lô giao dịch", f"{mk['lot_size']} cổ phiếu, làm tròn xuống"],
        ["Trần / sàn", "Không mua khi giá đóng cửa bằng giá trần, không bán khi bằng giá sàn"],
        ["Thanh toán", f"T+{mk['settlement_days']}: mua ngày T, bán được từ T+{mk['settlement_days']}"],
        ["Phí, thuế, trượt giá", f"Phí {pc(fees['buy_fee'])} mua / {pc(fees['sell_fee'])} bán; thuế bán "
                                 f"{pc(fees['sell_tax'])}; trượt {pc(bt['slippage'])} mỗi chiều"],
        ["Thanh khoản", f"Mỗi mã mỗi phiên tối đa {pc(mk['liquidity']['max_pct_adv'], 0)} giá trị giao dịch "
                        f"bình quân {mk['liquidity']['adv_window']} phiên; phần chưa khớp thử lại tối đa "
                        f"{bt['retry_sessions']} phiên"],
        ["Thời điểm", "Tín hiệu ở đóng cửa cuối tháng, khớp ở đóng cửa phiên đầu tháng sau"],
    ], [1.7, 4.99], ["left", "left"], size=8.6)
    pages.append(p)

    # ===== Trang 4 — Kết quả =====
    p = Page(4, total, created)
    p.h1("4. Kết quả")
    p.para("Hai hình dưới đặt kết quả trong mẫu cạnh kết quả khi gặp dữ liệu mới. Chi phí được trình bày riêng, "
           "vì khi tín hiệu yếu, chi phí giao dịch có thể quyết định lãi hay lỗ.", weight="bold")
    nav_is, nav_oos = nav_series(n["is_nav"]), nav_series(n["oos_nav"])
    gaps = gap_runs(n["oos_nav"])
    t_is = f"Trong mẫu {period(n, 'in_sample')}"
    t_oos = f"Ngoài mẫu {period(n, 'out_of_sample')}"
    p.advance(0.08)
    figure_pair(p, nav_is, nav_oos, gaps, (t_is + " (trục log)", t_oos), "NAV (tỷ đồng)", logy=True)
    p.caption(next(fig_no), "NAV sau chi phí, vốn đầu 10 tỷ đồng mỗi giai đoạn. " + nav_start_note(n)
              + " Chỉ số là chỉ số giá (không gồm cổ tức); qua vùng xám chỉ số được nối thẳng.")
    p.advance(0.12)
    dd = lambda d: {k: 100 * (s / s.cummax() - 1) for k, s in d.items()}  # noqa: E731
    figure_pair(p, dd(nav_is), dd(nav_oos), gaps, (t_is, t_oos), "Drawdown (%)")
    p.caption(next(fig_no), "Drawdown: mức giảm so với đỉnh trước đó của NAV (%).")
    p.h2("Chi phí và vòng quay")
    rows = []
    for k in STRATS:
        for side, lab in (("in_sample", "Trong mẫu"), ("out_of_sample", "Ngoài mẫu")):
            rows.append([LABEL[k] if side == "in_sample" else "", lab, pc(S(k, "turnover_ann", side), 0),
                         pc(S(k, "cost_ann", side)), vn(100 * (S(k, "gross_cagr", side) - S(k, "net_cagr", side)))])
    p.table(["Chiến lược", "Giai đoạn", "Vòng quay\n(%/năm)", "Chi phí\n(%NAV/năm)", "Mất do chi phí\n(điểm %/năm)"],
            rows, [1.9, 1.0, 1.15, 1.25, 1.7], ["left", "left", "right", "right", "right"], size=8.4,
            note="\"Mất do chi phí\": lợi suất năm hóa trước chi phí trừ lợi suất sau chi phí. Vòng quay tính một "
                 "chiều, không gồm lần xây danh mục đầu tiên.")
    p.para("Momentum thay đổi danh mục nhiều gấp khoảng "
           f"{vn(S('mom_erc', 'turnover_ann', 'in_sample') / S('core_ew', 'turnover_ann', 'in_sample'), 1)} lần chia "
           "đều (trong mẫu). Vì vậy chi phí lấy đi khoảng 1 điểm %/năm hoặc hơn của momentum, nhưng chỉ vài phần mười "
           "điểm % của chia đều.", gap=0.12)
    pages.append(p)

    # ===== Trang 5 — Độ tin cậy =====
    p = Page(5, total, created)
    p.h1("5. Độ tin cậy của kết quả")
    p.para("Một con số backtest chỉ có ý nghĩa khi biết nó chắc chắn đến đâu. Kết quả được kiểm tra theo bốn hướng: số lần "
           "thử, dao động thống kê, độ nhạy với chi phí, và thiên lệch do chọn sai danh sách mã.", weight="bold")
    p.h2("Deflated Sharpe và bootstrap khối")
    n_trials = int(n[("core_ew", "dsr", "n_trials")])
    p.para(f"Deflated Sharpe (DSR) cho biết mức tin rằng Sharpe tốt không phải do may mắn sau {n_trials} lần thử; "
           f"cần từ 0,95 trở lên. Bootstrap khối lấy mẫu lại chuỗi lợi suất theo từng khối {n['boot_block']} phiên, "
           f"{vn(n['boot_n'], 0)} lần, để ước lượng khoảng tin cậy (KTC) {pc(n['boot_level'], 0)}.")
    rows = []
    for k in STRATS:
        b = lambda side, m, c: n[("boot", side, k, m, c)]  # noqa: E731
        rows.append([LABEL[k], vn(n[(k, "dsr", "dsr")], 3),
                     ci(b("in_sample", "sharpe", "lo"), b("in_sample", "sharpe", "hi"), vn),
                     ci(b("out_of_sample", "sharpe", "lo"), b("out_of_sample", "sharpe", "hi"), vn),
                     ci(b("out_of_sample", "cagr", "lo"), b("out_of_sample", "cagr", "hi"), lambda x: pc(x, 1))])
    for pair, lab in (("mom_erc_vt-core_ew", "Chênh lệch Sharpe (b) − (a)"), ("mom_erc-core_ew", "Chênh lệch Sharpe (c) − (a)")):
        rows.append([lab, "—", ci(n[("boot", "in_sample", pair, "lo")], n[("boot", "in_sample", pair, "hi")], vn),
                     ci(n[("boot", "out_of_sample", pair, "lo")], n[("boot", "out_of_sample", pair, "hi")], vn), "—"])
    lv = pc(n["boot_level"], 0)
    his = [n[k] for k in n if isinstance(k, tuple) and k[0] == "boot" and k[-1] == "hi"
           and k[:3] != diff_b]
    claim(len(his) == 2 * 3 * 2 + 2 + 1 and all(h > 0 for h in his),
          "KTC (b) − (a) ngoài mẫu là KTC duy nhất nằm hẳn dưới 0")
    p.table(["Chiến lược", f"DSR\n(N = {n_trials})", f"KTC {lv} Sharpe trong mẫu",
             f"KTC {lv} Sharpe ngoài mẫu", f"KTC {lv} lợi suất ngoài mẫu (%/năm)"],
            rows, [2.3, 0.85, 1.2, 1.2, 1.3], ["left"] + ["right"] * 4, bold_rows=(3,),
            note="Hàng in đậm: khoảng tin cậy duy nhất nằm hẳn dưới 0. DSR theo Bailey & López de Prado (2014); số "
                 "lần thử đếm từ nhật ký thử nghiệm. Bootstrap khối vòng, cố định nguồn ngẫu nhiên để tái lập được; ba "
                 "chiến lược dùng chung các khối nên chênh lệch giữa chúng được đo đúng. Bootstrap chạy sau khi đã có "
                 "kết quả ngoài mẫu, trên chuỗi NAV sẵn có.")
    p.h2("Độ nhạy phí và thiên lệch do chọn sai danh sách mã (trong mẫu)")
    surv = lambda k: surv_gap(n, k)  # noqa: E731
    p.table(["Chiến lược", "Lợi suất phí ×0 (%/năm)", "Phí ×1 (%/năm)", "Phí ×3 (%/năm)", "Vũ trụ sai − đúng (điểm %/năm)"],
            [[LABEL[k], pc(n[("cost", k, 0.0)]), pc(n[("cost", k, 1.0)]), pc(n[("cost", k, 3.0)]),
              pp(surv(k)) if k != "mom_erc_vt" else "—"] for k in STRATS],
            [2.3, 1.05, 1.05, 1.05, 1.24], ["left"] + ["right"] * 4,
            note="Phí ×k: nhân phí môi giới và trượt giá với k, thuế bán giữ nguyên (×0 bỏ cả thuế). Vũ trụ sai: dùng "
                 "danh sách VN30 cuối kỳ cho cả quá khứ, để đo mức thổi phồng; đây không phải một chiến lược.")
    p.h2("Khóa trước khi xem dữ liệu ngoài mẫu")
    p.bullets([
        "Trước khi mở dữ liệu ngoài mẫu, toàn bộ code và tham số được khóa bằng git tag pre-oos (commit "
        f"{n['tag_commit'][:7]}) và đẩy lên GitHub. Script ngoài mẫu tự từ chối chạy nếu code khác bản đã khóa, "
        "có thay đổi chưa lưu, hoặc đã từng chạy.",
        f"Giai đoạn ngoài mẫu {period(n, 'out_of_sample')} được chạy đúng một lần ({dmy(n['oos_run'])}), gồm "
        f"{n['oos_rebal']} lần tái cân bằng; lệnh đầu tiên khớp {dmy(n['oos_first_trade'])}. Kết quả được giữ nguyên. Mọi lần chạy, kể cả lần cho kết quả xấu, đều được ghi vào "
        "nhật ký thử nghiệm.",
    ])
    p.h2("Giải thích sau khi chạy ngoài mẫu (mô tả, xấp xỉ)")
    p.para("Vì sao chia đều thua VN30INDEX? Dự án không có dữ liệu vốn hóa, nên tỷ trọng chỉ số được ước lượng bằng hồi quy "
           f"(R² {vn(n['expl_r2_min'], 3)}–{vn(n['expl_r2_max'], 3)} theo từng giai đoạn của rổ). Năm mã đóng góp "
           f"nhiều nhất cho chỉ số ({', '.join(n['expl_top_names'])}) chiếm khoảng {pc(n['expl_top_idx'], 1)} chỉ "
           f"số, nhưng chỉ {pc(n['expl_top_a'], 1)} danh mục chia đều. Điều này phù hợp về hướng với giả thuyết: "
           "chia đều nắm quá ít các mã vốn hóa lớn tăng mạnh. Tuy vậy, độ lớn từ mô hình không đáng tin, và phân tích "
           "này không được dùng để sửa chiến lược.")
    pages.append(p)

    # ===== Trang 6 — Giới hạn, hướng phát triển, tái lập =====
    p = Page(6, total, created)
    p.h1("6. Giới hạn, hướng phát triển và cách tái lập")
    p.h2("Giả định và giới hạn đã biết")
    p.bullets([
        "Chỉ số so sánh là chỉ số giá, không gồm cổ tức, trong khi chiến lược có tính cổ tức. Vì vậy so sánh với chỉ "
        "số nghiêng về phía có lợi cho chiến lược; so sánh công bằng hơn là với (a).",
        f"Cổ tức được tái đầu tư ngay, chưa trừ thuế cổ tức {pc(fees['dividend_tax'], 0)}; tiền mặt có lợi suất 0.",
        "Lệnh khớp tại giá đóng cửa, với số cổ phiếu tính bằng chính giá đó (lý tưởng hóa). Trượt giá cố định, chưa "
        "mô hình hóa tác động của lệnh lên giá.",
        f"{n['exch_unverified']} mã có lịch sử chuyển sàn chưa xác minh, và một số giá đóng cửa CafeF nghi sai chưa "
        "được cách ly. Hai điểm này có thể làm sai việc nhận diện giá trần/sàn.",
        f"Giai đoạn ngắn ({vn((is_b - is_a).days / 365.25, 1)} năm trong mẫu, {vn((oos_b - oos_a).days / 365.25, 1)} "
        "năm ngoài mẫu) nên khoảng tin cậy rộng. Phần giải thích sau khi chạy ngoài mẫu chỉ là xấp xỉ.",
    ])
    p.h2("Hướng phát triển (sau OOS, tức sau khi đã dùng dữ liệu ngoài mẫu)")
    p.bullets([
        "Dùng báo cáo tài chính theo đúng ngày công bố để thêm nhân tố giá trị và chất lượng.",
        "Giảm vòng quay: vùng đệm khi đổi mã, tái cân bằng theo ngưỡng; kết hợp nhiều nhân tố.",
        "Kiểm tra tiếp trên dữ liệu thực từ 12/2026 với tham số khóa trước. Đây là nguồn bằng chứng ngoài mẫu mới duy "
        f"nhất, vì giai đoạn {period(n, 'out_of_sample')} đã được dùng.",
    ])
    p.h2("Điều tôi học được")
    p.bullets([
        "Dữ liệu là phần khó nhất của dự án, khó hơn nhiều so với viết chiến lược.",
        "Kết quả đẹp trong mẫu chưa nói lên điều gì nếu chưa được kiểm tra trên dữ liệu ngoài mẫu.",
        "Khi tín hiệu yếu, chi phí và vòng quay quyết định kết quả nhiều hơn bản thân tín hiệu.",
    ])
    p.h2("Cách tái lập")
    p.para("1) Tải thủ công từ CafeF: lịch sử giá sàn HOSE theo năm → data/raw/cafef/; \"Thống kê đặt lệnh\" của "
           "VN30INDEX, VNINDEX theo năm → data/raw/cafef_index/ (tên file và các bước chi tiết trong README).", size=9.5)
    p.para("2) Môi trường: conda create -n finance python=3.11; conda activate finance; pip install -r requirements.txt.", size=9.5)
    p.para("3) Chạy theo thứ tự (mỗi lần chạy ghi một dòng vào logs/experiments.csv):", size=9.5)
    for cmd in ["python scripts/build_processed.py  ·  python scripts/data_quality_report.py",
                "python scripts/signal_report.py  ·  risk_report.py  ·  portfolio_report.py  ·  risk_control_report.py",
                "python scripts/backtest_report.py  ·  robustness_report.py  ·  tearsheet.py",
                "python scripts/bootstrap_report.py  ·  make_report_pdf.py  ·  pytest"]:
        p.para(cmd, size=8.6, indent=0.25, gap=0.02, color=INK_2)
    p.para(f"Mã nguồn, báo cáo đầy đủ và nhật ký quyết định: {REPO_URL}", size=9.5, gap=0.12)
    p.para("Dự án dùng Claude Code hỗ trợ viết code; các quyết định phương pháp và tài chính do tác giả đưa ra, ghi "
           "trong docs/NHAT_KY_DU_AN.md.", size=9, color=INK_2)
    p.advance(0.15)
    p.hline(p.y, color=AXIS, lw=0.6)
    p.para("Dự án nghiên cứu cá nhân, không phải khuyến nghị đầu tư.", size=10.5, weight="bold", gap=0.08)
    pages.append(p)
    need(len(pages) == total, "số trang")
    return [pg.fig for pg in pages]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--preview-dir", default=None, help="Lưu thêm PNG từng trang để soát (không đưa vào repo).")
    args = ap.parse_args()
    plt.rcParams.update({"font.family": ["Arial"], "pdf.fonttype": 42, "font.size": BODY, "text.color": INK,
                         "axes.unicode_minus": False})
    created = date.today().strftime("%d/%m/%Y")
    figs = build(load_numbers(), created)
    with PdfPages(OUT_PATH, metadata={"Title": f"vn-quant — {TITLE}", "Author": AUTHOR,
                                      "Subject": "Báo cáo dự án nghiên cứu định lượng"}) as pdf:
        for f in figs:
            pdf.savefig(f)
    if args.preview_dir:
        out = Path(args.preview_dir)
        out.mkdir(parents=True, exist_ok=True)
        for i, f in enumerate(figs, 1):
            f.savefig(out / f"trang_{i}.png", dpi=110)
    for f in figs:
        plt.close(f)
    print(f"Đã ghi {OUT_PATH.relative_to(ROOT)} ({len(figs)} trang).")


if __name__ == "__main__":
    main()
