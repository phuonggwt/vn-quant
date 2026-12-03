"""Báo cáo CHẤT LƯỢNG DỮ LIỆU CafeF (đọc data/processed/, chạy scripts/build_processed.py trước).

Chạy: python scripts/data_quality_report.py
Ghi: reports/data_quality.md (tóm tắt) và reports/data_quality/*.csv (chi tiết).
Chỉ đánh giá dữ liệu, không tính hiệu quả chiến lược nào → không chạm niêm phong ngoài mẫu.
Không sửa dữ liệu.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.config import load_market_config  # noqa: E402
from src.data import adjustment_factors, to_wide  # noqa: E402
from src.data_quality import (  # noqa: E402
    adj_return_mismatch,
    band_violations,
    bars_with_ref,
    big_return_sessions,
    calendar_diff,
    events_per_ticker_year,
    index_big_moves,
    index_pct_check,
    membership_gaps,
    ref_consistency,
    suspect_transfers,
    top_events,
    vn30_exchange_conflicts,
)
from src.loaders import (  # noqa: E402
    KIND_EVENT,
    KIND_NORMAL,
    PENDING_SOURCE,
    PROCESSED_DIR,
    REASON_REF,
    REF_SOURCE_MANUAL,
    REF_SOURCE_PRICE,
    load_processed,
    session_kind,
)

REPORT_DIR = ROOT / "reports"
DETAIL_DIR = REPORT_DIR / "data_quality"
IN_SAMPLE = (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))
MISMATCH_THRESHOLD = 0.005
INDEX_BIG_MOVE = 0.07
# Quý cột "Thay đổi" của CafeF nhiễu hàng loạt (T12/2021–T8/2023 và 2026, xem mục 5): bỏ khỏi heuristic
# nghi chuyển sàn để không nhầm nhiễu với dấu hiệu UPCoM.
NOISE_QUARTERS = list(pd.period_range("2021Q4", "2023Q3", freq="Q")) + list(
    pd.period_range("2026Q1", "2026Q4", freq="Q"))
TABLES = [
    "exchange_history", "missing_sessions", "corporate_actions_manual", "bars", "bars_extra", "bars_rejected",
    "price_files", "listings", "index_long", "index_rejected", "index_close", "index_files", "index_membership",
]
# Nhóm mã khi tách số liệu: mã VN30 chờ tra ngày chuyển sàn / mã nghi chuyển sàn (heuristic) / còn lại.
GROUP_PENDING = "7_VN30_CAN_TRA"
GROUP_SUSPECT = "nghi_chuyen_san"
GROUP_REST = "con_lai"
# Ngày có từ bấy nhiêu mã được trọng tài chọn ref_price trở lên: đánh dấu "cụm" (nghi close cả ngày sai).
CLUSTER_MIN_TICKERS = 5


def ref_methods(t: dict) -> dict[str, pd.Series]:
    """Ba cách tính giá tham chiếu: A = ref_price_cafef (close − thay đổi), B = ref_alt, F = ref_final."""
    return {
        "A_ref_price_cafef": t["bars_extra"]["ref_price_cafef"],
        "B_ref_alt": t["bars_extra"]["ref_alt"],
        "F_ref_final": t["bars"]["ref_price"],
    }


def ticker_group(tickers: pd.Series, pending: set, suspects: set) -> pd.Series:
    return pd.Series(np.select([tickers.isin(pending), tickers.isin(suspects)], [GROUP_PENDING, GROUP_SUSPECT],
                               default=GROUP_REST), index=tickers.index)


# ---------------------------------------------------------------------------
# Trình bày
# ---------------------------------------------------------------------------


def _fmt(v) -> str:
    if isinstance(v, pd.Timestamp):
        return "" if pd.isna(v) else str(v.date())
    if isinstance(v, (float, np.floating)):
        if np.isnan(v):
            return ""
        return f"{v:,.0f}" if abs(v) >= 1000 and float(v).is_integer() else f"{v:,.4g}"
    if isinstance(v, (bool, np.bool_)):
        return "có" if v else "không"
    if v is pd.NaT or v is None:
        return ""
    return str(v)


def md_table(df: pd.DataFrame, max_rows: int | None = None, index: bool = False) -> str:
    """Bảng markdown đơn giản (không cần thư viện tabulate)."""
    if index:
        df = df.reset_index()
    if len(df) == 0:
        return "_(không có dòng nào)_\n"
    shown = df if max_rows is None else df.head(max_rows)
    lines = ["| " + " | ".join(map(str, shown.columns)) + " |",
             "|" + "---|" * len(shown.columns)]
    for row in shown.itertuples(index=False):
        lines.append("| " + " | ".join(_fmt(v) for v in row) + " |")
    if max_rows is not None and len(df) > max_rows:
        lines.append(f"\n_… còn {len(df) - max_rows} dòng, xem file CSV._")
    return "\n".join(lines) + "\n"


def in_sample(dates: pd.Series) -> pd.Series:
    return dates.between(*IN_SAMPLE)


class Report:
    def __init__(self):
        self.parts: list[str] = []

    def h(self, text: str, level: int = 2):
        self.parts.append(f"\n{'#' * level} {text}\n")

    def p(self, text: str):
        self.parts.append(text + "\n")

    def table(self, df, **kw):
        self.parts.append(md_table(df, **kw))

    def save_csv(self, df: pd.DataFrame, name: str, index: bool = False) -> str:
        path = DETAIL_DIR / f"{name}.csv"
        df.to_csv(path, index=index, encoding="utf-8-sig")
        return f"Chi tiết: `{path.relative_to(ROOT).as_posix()}`"


# ---------------------------------------------------------------------------
# Các mục báo cáo
# ---------------------------------------------------------------------------


def section_overview(r: Report, t: dict, vn30: list):
    bars, extra, listings = t["bars"], t["bars_extra"], t["listings"]
    r.h("1. Tổng quan")
    r.p(f"- Số mã: **{bars['ticker'].nunique()}**; số phiên (lịch cổ phiếu): **{bars['date'].nunique()}**; "
        f"số dòng: **{len(bars):,}**; khoảng ngày: {bars['date'].min().date()} → {bars['date'].max().date()}.")
    r.p(f"- Mã từng thuộc VN30 theo membership: {len(vn30)}.")
    r.p("- File giá (khoảng theo tên file đã kiểm tra nối liền, không trùng (mã, ngày)):")
    r.table(t["price_files"])
    r.p("- File chỉ số:")
    r.table(t["index_files"])

    other = bars[bars["exchange"] == "OTHER"]
    first = extra[extra["is_first_hose_day"]].merge(bars[["date", "ticker"]], on=["date", "ticker"])
    first = first[["date", "ticker"]].rename(columns={"date": "first_hose_day"})
    n_other = other.groupby("ticker").agg(other_sessions=("date", "size"), other_from=("date", "min"))
    first = first.merge(n_other, left_on="ticker", right_index=True, how="left")
    first["loai"] = np.where(first["other_sessions"].notna(), "chuyen_san", "niem_yet_moi")
    ref_q = t["bars_rejected"]
    ref_q = ref_q[ref_q["reason"].str.contains(REASON_REF, regex=False)][["ticker", "date"]]
    first["ref_bi_cach_ly"] = first.set_index(["ticker", "first_hose_day"]).index.isin(
        ref_q.set_index(["ticker", "date"]).index)
    r.h("Phiên đầu trên HOSE trong dữ liệu (niêm yết mới / chuyển sàn)", 3)
    r.p(f"{len(first)} mã có phiên đầu trên HOSE sau ngày đầu dữ liệu; trong đó "
        f"{int(first['ref_bi_cach_ly'].sum())} phiên CafeF ghi 'Thay đổi' = giá đóng cửa (ref bị cách ly). "
        "Mã chuyển sàn: các phiên trước được gán exchange = OTHER.")
    r.table(first[first["ref_bi_cach_ly"]].sort_values("first_hose_day"))
    r.p(r.save_csv(first.sort_values("first_hose_day"), "first_hose_day"))
    delisted = listings[listings["delist_date"].notna()]
    r.p(f"- Mã ngừng có giá trước ngày cuối dữ liệu (hủy niêm yết / chuyển sàn đi): {len(delisted)}. "
        + r.save_csv(delisted, "delisted"))


def section_exchange(r: Report, t: dict, vn30: list) -> set:
    """Trả tập mã nghi chuyển sàn (chưa có trong exchange_history)."""
    bars, hist = t["bars"], t["exchange_history"]
    r.h("1b. Lịch sử sàn (config/exchange_history.csv) và mã nghi chuyển sàn")
    r.p("Sàn của mỗi phiên lấy từ file ghi tay có nguồn; phiên không thuộc giai đoạn nào là HOSE. "
        f"Dòng source = '{PENDING_SOURCE}' chưa có ngày nên CHƯA dùng để gán sàn.")
    h = hist.assign(dang_dung=hist["source"] != PENDING_SOURCE)
    r.table(h)
    pending_vn30 = sorted(set(hist.loc[~h["dang_dung"], "ticker"]) & set(vn30))
    r.p(f"Mã VN30 đang chờ tra ngày chuyển sàn ({len(pending_vn30)}): {', '.join(pending_vn30)}. "
        "Các phiên ở sàn cũ của những mã này hiện vẫn tính là HOSE.")

    r.h("Kiểm tra nhất quán: mã đang trong VN30 phải ở sàn HOSE", 3)
    conf = vn30_exchange_conflicts(bars, t["index_membership"])
    r.p(f"{len(conf)} phiên vi phạm.")
    r.table(conf, max_rows=30)
    r.save_csv(conf, "vn30_exchange_conflicts")

    r.h("Mã nghi chuyển sàn, chưa xác minh (heuristic, chỉ để liệt kê)", 3)
    r.p("Dấu hiệu UPCoM: quý có ≥ 60% phiên ref ≠ close trước (bỏ các quý cột 'Thay đổi' nhiễu: "
        "2021Q4–2023Q3, 2026). Biên độ lớn: ≥ 3 phiên |biến động| > 7,5% khi ref = close trước "
        "(HOSE chỉ ±7%; có thể là báo động giả ở ngày GDKHQ 2020–2021). Chỉ xét phiên đang ghi HOSE. "
        "Dùng ref của CafeF (close − thay đổi), không dùng ref_final. "
        "Mã đã có trong exchange_history (kể cả dòng chờ) không lặp lại ở đây.")
    sus = suspect_transfers(bars_with_ref(bars, t["bars_extra"]["ref_price_cafef"]), NOISE_QUARTERS)
    sus = sus[~sus["ticker"].isin(hist["ticker"])].copy()
    sus["vn30"] = sus["ticker"].isin(vn30)
    sus["trang_thai"] = "nghi chuyển sàn, chưa xác minh"
    sus = sus.sort_values(["vn30", "ticker"], ascending=[False, True])
    r.p(f"{len(sus)} mã ({int(sus['vn30'].sum())} mã từng thuộc VN30).")
    r.table(sus)
    r.p(r.save_csv(sus, "suspect_transfers"))
    return set(sus["ticker"])


def section_calendar(r: Report, t: dict):
    bars, idx_close = t["bars"], t["index_close"]
    r.h("2. Lịch giao dịch cổ phiếu so với chỉ số")
    diff = calendar_diff(bars["date"].unique(), idx_close)
    diff["trong_mau"] = in_sample(diff["date"])
    r.table(diff.groupby(["index", "status"]).agg(so_ngay=("date", "size"), trong_mau=("trong_mau", "sum")),
            index=True)
    r.table(diff, max_rows=100)
    r.p(r.save_csv(diff, "calendar_diff"))

    r.h("Ô chỉ số bị cách ly (điểm = NaN): điểm 0,00 và cách ly tay (config/index_quarantine.csv)", 3)
    rej = t["index_rejected"].assign(trong_mau=lambda d: in_sample(d["date"]))
    r.table(rej)

    r.h(f"Phiên chỉ số có |lợi suất| > {INDEX_BIG_MOVE:.0%} (so với phiên có điểm liền trước)", 3)
    big = index_big_moves(idx_close, INDEX_BIG_MOVE)
    big["trong_mau"] = in_sample(big["date"])
    r.p(f"{len(big)} phiên. Chỉ số GIÁ gồm các mã bị giới hạn ±7%/phiên nên vượt 7% là đáng nghi "
        "(trừ khi gộp nhiều phiên do thiếu điểm — xem prev_date).")
    r.table(big)
    r.save_csv(big, "index_big_moves")

    r.h("% thay đổi CafeF ghi so với % tính lại từ điểm (lệch > 0,01%)", 3)
    pct = index_pct_check(t["index_long"], idx_close)
    pct["trong_mau"] = in_sample(pct["date"])
    r.p(f"{len(pct)} dòng lệch (lệch ngay sau phiên thiếu điểm là do % tính lại gộp nhiều phiên).")
    r.table(pct, max_rows=40)
    r.p(r.save_csv(pct, "index_pct_mismatch"))
    r.p("Lưu ý: VN30INDEX, VNINDEX là chỉ số GIÁ, không gồm cổ tức.")


def section_membership(r: Report, t: dict):
    bars, idx_close = t["bars"], t["index_close"]
    r.h("3. Mã VN30 thiếu giá khi đang ở trong rổ")
    cal = pd.DatetimeIndex(bars["date"].unique()).union(idx_close["VNINDEX"].dropna().index)
    r.p("Lịch xét = lịch cổ phiếu ∪ ngày VNINDEX có điểm (để thấy cả phiên thiếu toàn thị trường).")
    gaps = membership_gaps(bars, t["index_membership"], cal, "VN30")
    gaps["trong_mau"] = in_sample(gaps["date"])
    by_t = gaps.groupby("ticker").agg(so_phien_thieu=("date", "size"), trong_mau=("trong_mau", "sum"),
                                      ngay_dau=("date", "min"), ngay_cuoi=("date", "max"))
    r.p(f"Tổng {len(gaps)} (mã, ngày) thiếu ở {gaps['ticker'].nunique()} mã.")
    r.table(by_t, index=True)
    by_d = gaps.groupby("date").size().rename("so_ma").reset_index()
    r.p("Theo ngày (ngày thiếu nhiều mã cùng lúc là phiên thiếu toàn thị trường):")
    r.table(by_d.sort_values("so_ma", ascending=False), max_rows=30)
    r.p(r.save_csv(gaps, "vn30_missing"))


def section_rejected(r: Report, t: dict, vn30_univ_check):
    rej = t["bars_rejected"]
    r.h("4. Ô bị cách ly trong bars")
    r.p(f"{len(rej)} dòng có ô bị cách ly (giá trị gốc trong bars_rejected).")
    reasons = rej["reason"].str.split(";").explode().value_counts().rename("so_dong").reset_index()
    r.table(reasons)
    ohl = rej[~rej["reason"].str.contains(REASON_REF, regex=False)].copy()
    body_low = ohl[["open", "close"]].min(axis=1)
    body_high = ohl[["open", "close"]].max(axis=1)
    ohl["lech_dong"] = np.maximum((ohl["low"] - body_low).clip(lower=0), (body_high - ohl["high"]).clip(lower=0))
    r.p("Ngày có nhiều dòng OHL bị cách ly nhất:")
    r.table(ohl.groupby("date").size().rename("so_dong").sort_values(ascending=False).reset_index(), max_rows=10)
    ohl["vn30_tai_ngay"] = vn30_univ_check(ohl)
    r.p("Dòng thuộc mã đang trong VN30 tại ngày đó:")
    r.table(ohl[ohl["vn30_tai_ngay"]])
    r.p(r.save_csv(rej, "bars_rejected"))


def section_ref(r: Report, t: dict, cfg):
    bars, extra = t["bars"], t["bars_extra"]
    r.h("5. Chẩn đoán giá tham chiếu: ref so với close phiên trước")
    r.p("Trên HOSE (và HNX), giá tham chiếu = close phiên trước, trừ ngày GDKHQ. Lệch nhiều ở ngày "
        "thường → cột nguồn nhiễu. Ở UPCoM giá tham chiếu = bình quân gia quyền phiên trước nên "
        "ref ≠ close là BÌNH THƯỜNG: các phiên UPCOM/OTHER (theo exchange_history) bị tách khỏi mục này.")
    keep = bars["exchange"].isin(["HOSE", "HNX"])
    r.p(f"Số phiên bị tách ra (UPCOM/OTHER): {int((~keep).sum()):,}. Lưu ý: mã nghi chuyển sàn chưa có "
        "ngày trong exchange_history (mục 1b) vẫn đang tính là HOSE nên còn nằm trong mục này.")
    rows = []
    for name, ref in ref_methods(t).items():
        c = ref_consistency(bars[keep], ref[keep], cfg)
        c["year"] = c["date"].dt.year
        g = c.groupby("year").agg(
            so_dong=("diff", "size"),
            ref_khac_close_truoc=("diff_ticks", lambda s: int((s > 0).sum())),
            lech_dung_1_buoc=("diff_ticks", lambda s: int(np.isclose(s, 1).sum())),
            lech_hon_1_buoc=("diff_ticks", lambda s: int((s > 1 + 1e-9).sum())),
        )
        g.insert(0, "cach", name)
        rows.append(g.reset_index())
    r.table(pd.concat(rows))


def section_bands(r: Report, t: dict, cfg, vn30: list, groups):
    bars, extra = t["bars"], t["bars_extra"]
    r.h("6. Kiểm tra biên độ ±7% (dung sai 1 bước giá)")
    r.p("Chỉ xét sàn HOSE (bỏ phiên OTHER). Phân loại: phiên đầu trên HOSE (biên độ ngày đầu khác), "
        "sau tạm ngừng, sau ngày thiếu dữ liệu toàn thị trường (config/missing_sessions.csv), "
        "ngày GDKHQ (theo chính cách tính ref đó), bình thường. A = ref_price_cafef, B = ref_alt, "
        "F = ref_final (B, trọng tài biên độ chọn A ở phiên bình thường — mục 6b). Nhóm mã: "
        f"{GROUP_PENDING} (VN30 chờ tra ngày chuyển sàn), {GROUP_SUSPECT} (mục 1b), {GROUP_REST}.")
    first = extra["is_first_hose_day"]
    missing = t["missing_sessions"]["date"]
    out, summary = {}, []
    for name, ref in ref_methods(t).items():
        v = band_violations(bars, ref, first, cfg, missing_dates=missing)
        v["trong_mau"] = in_sample(v["date"])
        v["vn30"] = v["ticker"].isin(vn30)
        v["nhom"] = groups(v["ticker"])
        out[name] = v
        s = v.groupby("kind").agg(so_phien=("date", "size"), trong_mau=("trong_mau", "sum"),
                                  ma_vn30=("vn30", "sum"))
        s.insert(0, "cach", name)
        summary.append(s.reset_index())
        r.save_csv(v, f"band_violations_{name}")
    r.table(pd.concat(summary))
    r.p("Vi phạm 'bình thường' theo nhóm mã (trong mẫu / toàn bộ):")
    rows = []
    for name, v in out.items():
        n = v[v["kind"] == KIND_NORMAL]
        g = n.groupby("nhom").agg(trong_mau=("trong_mau", "sum"), toan_bo=("date", "size"))
        rows.append(g.reindex([GROUP_PENDING, GROUP_SUSPECT, GROUP_REST], fill_value=0)
                    .rename(columns=lambda c: f"{name}_{c}"))
    r.table(pd.concat(rows, axis=1), index=True)
    for name, v in out.items():
        r.p(f"Vi phạm 'bình thường' theo {name}, mã từng thuộc VN30:")
        r.table(v[(v["kind"] == KIND_NORMAL) & v["vn30"]], max_rows=25)
        r.p(f"Chi tiết: `reports/data_quality/band_violations_{name}.csv`")


def section_ref_source(r: Report, t: dict, cfg, groups):
    bars, extra = t["bars"], t["bars_extra"]
    r.h("6b. Phiên ref_final lấy từ ref_price_cafef (trọng tài biên độ)")
    r.p("Quy tắc (src/loaders.select_reference): mặc định ref_final = ref_alt. Ở phiên HOSE bình thường "
        "hoặc ngày sự kiện theo ref_alt (không phải phiên đầu trên HOSE, sau tạm ngừng, sau ngày thiếu dữ "
        "liệu), nếu close vượt biên độ theo ref_alt (dung sai 1 bước giá) mà không vượt theo "
        "ref_price_cafef → ref_final = ref_price_cafef. Ngày sự kiện theo ref_alt cũng xét vì 'Giá điều "
        "chỉnh' CafeF có lúc đổi tỷ lệ không do sự kiện thật hoặc đặt sự kiện lệch ngày (ví dụ MWG "
        "2025-07-24, PDN 2023-06-14). Không tính phiên đầu của mã (ref_alt trống). Cột kind_theo_ref_alt "
        "cho biết phiên là ngày thường hay ngày sự kiện theo ref_alt.")
    s = extra[(extra["ref_source"] == REF_SOURCE_PRICE) & extra["ref_alt"].notna()].copy()
    b = bars.loc[s.index]
    prev_close = bars.sort_values(["ticker", "date"]).groupby("ticker")["close"].shift(1).reindex(bars.index)
    d = pd.DataFrame({
        "date": s["date"], "ticker": s["ticker"], "prev_close": prev_close[s.index], "close": b["close"],
        "ref_price_cafef": s["ref_price_cafef"], "ref_alt": s["ref_alt"], "ref_final": b["ref_price"],
    })
    d["ref_cafef_vs_close_truoc"] = d["ref_price_cafef"] / d["prev_close"] - 1
    kind_alt = session_kind(bars, extra["ref_alt"], extra["is_first_hose_day"], cfg, t["missing_sessions"]["date"])
    d["kind_theo_ref_alt"] = kind_alt[s.index]
    d["nhom"] = groups(d["ticker"])
    d["trong_mau"] = in_sample(d["date"])
    d["so_ma_cung_ngay"] = d.groupby("date")["ticker"].transform("size")
    d = d.sort_values(["date", "ticker"]).reset_index(drop=True)
    r.p(f"{len(d)} phiên ({int(d['trong_mau'].sum())} trong mẫu). Theo nhóm mã:")
    r.table(d.groupby("nhom").agg(trong_mau=("trong_mau", "sum"), toan_bo=("date", "size"),
                                  so_ma=("ticker", "nunique")), index=True)
    r.table(d[d["nhom"] == GROUP_REST], max_rows=40)
    r.p(r.save_csv(d, "ref_source_price"))

    r.h("Close nghi sai, CHƯA cách ly (chỉ liệt kê)", 3)
    r.p(f"Ngày có ≥ {CLUSTER_MIN_TICKERS} mã được trọng tài chọn ref_price_cafef: nhiều mã cùng lúc có "
        "close phiên trước không khớp giá tham chiếu → nghi close phiên trước của CafeF sai cả ngày. "
        "ref_price_cafef > close trước không thể do sự kiện quyền (sự kiện làm giảm giá tham chiếu) → "
        "nghi close trước sai. ref_price_cafef < close trước: sự kiện CafeF điều chỉnh bỏ sót hoặc close "
        "trước sai — cần tra tay.")
    by_day = d.groupby("date").agg(so_ma=("ticker", "size"),
                                   ref_cao_hon_close_truoc=("ref_cafef_vs_close_truoc", lambda x: int((x > 0).sum())),
                                   trong_mau=("trong_mau", "first"))
    r.table(by_day[by_day["so_ma"] >= CLUSTER_MIN_TICKERS], index=True)
    single = d[(d["so_ma_cung_ngay"] < CLUSTER_MIN_TICKERS) & (d["nhom"] == GROUP_REST)]
    r.p(f"Phiên lẻ (ngày < {CLUSTER_MIN_TICKERS} mã) thuộc nhóm còn lại, xếp theo mức ref_cafef lệch close trước:")
    r.table(single.reindex(single["ref_cafef_vs_close_truoc"].abs().sort_values(ascending=False).index),
            max_rows=40)


def section_manual(r: Report, t: dict):
    bars, extra = t["bars"], t["bars_extra"]
    r.h("6c. Sự kiện quyền ghi tay (config/corporate_actions_manual.csv)")
    r.p("Chỉ dùng khi CẢ HAI nguồn CafeF bỏ sót sự kiện (ref_price_cafef và ref_alt đều bằng close trước); "
        "loader báo lỗi nếu dòng ghi tay rơi vào phiên CafeF đã có sự kiện. Phiên không bị cách ly. "
        "ref = (close trước − cổ tức tiền) / (1 + tỷ lệ cổ phiếu), làm tròn bước giá, hoặc ref ghi trực tiếp.")
    used = extra[extra["ref_source"] == REF_SOURCE_MANUAL]
    prev_close = bars.sort_values(["ticker", "date"]).groupby("ticker")["close"].shift(1).reindex(bars.index)
    d = pd.DataFrame({
        "ticker": used["ticker"], "ex_date": used["date"], "prev_close": prev_close[used.index],
        "close": bars.loc[used.index, "close"], "ref_final": bars.loc[used.index, "ref_price"],
    })
    d["factor"] = d["ref_final"] / d["prev_close"]
    d = d.merge(t["corporate_actions_manual"], on=["ticker", "ex_date"], how="left")
    r.p(f"{len(d)} sự kiện ghi tay đã áp dụng (file có {len(t['corporate_actions_manual'])} dòng).")
    r.table(d[["ticker", "ex_date", "prev_close", "close", "cash_per_share", "stock_ratio", "ref", "ref_final",
               "factor", "source"]])


def section_vn30_returns(r: Report, t: dict, cfg, vn30_at_date, groups):
    bars, extra = t["bars"], t["bars_extra"]
    r.h("9. Kiểm tra: lợi suất close_adj vượt biên độ + 1 bước giá")
    kind = session_kind(bars, bars["ref_price"], extra["is_first_hose_day"], cfg, t["missing_sessions"]["date"])
    big = big_return_sessions(bars, to_wide(bars, cfg)["close_adj"], kind, cfg)
    big["trong_mau"] = in_sample(big["date"])
    big["vn30_tai_ngay"] = vn30_at_date(big)
    big["nhom"] = groups(big["ticker"])
    one_day = big["kind"].isin([KIND_NORMAL, KIND_EVENT])  # lợi suất của đúng một phiên
    r.p("close_adj theo ref_final (cách F). Ngưỡng = biên độ sàn + 1 bước giá của close trước. Phiên gộp nhiều "
        "ngày (sau tạm ngừng, sau ngày thiếu dữ liệu toàn thị trường) và phiên đầu trên HOSE có thể vượt "
        "biên độ hợp lệ nên tách riêng.")
    r.save_csv(big, "big_returns_F")

    err = big[one_day & big["vn30_tai_ngay"]]
    r.h("Mã đang trong rổ VN30: phiên một ngày vượt ngưỡng (phải = 0)", 3)
    if len(err):
        r.p(f"**LỖI: {len(err)} phiên** — sự kiện quyền bị bỏ sót hoặc giá sai ở mã VN30. "
            "Cần bổ sung config/corporate_actions_manual.csv (có nguồn) hoặc tra lại giá.")
        r.table(err)
    else:
        r.p("**ĐẠT: 0 phiên.**")
    multi = big[~one_day & big["vn30_tai_ngay"]]
    r.p(f"Phiên gộp nhiều ngày / phiên đầu trên HOSE của mã VN30 vượt ngưỡng (không tính lỗi): {len(multi)}.")
    r.table(multi, max_rows=40)

    r.h("Giới hạn đã biết: mã ngoài VN30 (nhóm còn lại), phiên một ngày vượt ngưỡng", 3)
    r.p("Cả hai nguồn CafeF đều không có sự kiện (giá tham chiếu = close trước) nhưng giá đổi quá biên độ: "
        "sự kiện bỏ sót hoặc close sai. Chưa sửa, chỉ liệt kê. Nhóm mã chờ tra / nghi chuyển sàn không liệt kê "
        "ở đây (phụ thuộc exchange_history).")
    lim = big[one_day & ~big["vn30_tai_ngay"] & (big["nhom"] == GROUP_REST)]
    r.p(f"{len(lim)} phiên ({int(lim['trong_mau'].sum())} trong mẫu).")
    r.table(lim, max_rows=60)
    return len(err)


def section_events(r: Report, t: dict, cfg, vn30: list) -> dict[str, pd.DataFrame]:
    bars = t["bars"]
    r.h("7. Sự kiện điều chỉnh (adjustment_factors) — ba cách tính ref")
    variants = {name: bars_with_ref(bars, ref) for name, ref in ref_methods(t).items()}
    events = {name: adjustment_factors(b, cfg) for name, b in variants.items()}
    r.p("Toàn thị trường: " + "; ".join(f"{name} {len(ev):,} sự kiện" for name, ev in events.items()) + ".")
    counts = {name: events_per_ticker_year(ev, vn30) for name, ev in events.items()}
    r.p("Mã VN30, trung bình sự kiện/mã/năm: "
        + "; ".join(f"{name[0]} = {c.to_numpy().mean():.1f}" for name, c in counts.items())
        + " (thực tế khoảng 1–3). F là cách đang dùng trong bars (adjustment_factors/close_adj).")
    both = pd.concat([c.add_prefix(f"{name[0]}_") for name, c in counts.items()], axis=1)
    r.table(both, index=True)
    r.save_csv(both, "events_per_ticker_year_vn30", index=True)

    r.h("15 sự kiện lớn nhất của mã VN30 theo cách A (ref_price_cafef)", 3)
    r.table(top_events(events["A_ref_price_cafef"], vn30, 15))
    for name in ("B_ref_alt", "F_ref_final"):
        r.h(f"5 sự kiện lớn nhất của mã VN30 theo cách {name} — để đối chiếu tay với tin cổ tức", 3)
        top = top_events(events[name], vn30, 5)
        top["thay_doi_gia_tham_chieu"] = (top["factor"] - 1).map(lambda x: f"{x:+.2%}")
        r.table(top[["ex_date", "ticker", "prev_close", "ref_price", "factor", "thay_doi_gia_tham_chieu"]])
    for name, ev in events.items():
        r.save_csv(ev[ev["ticker"].isin(vn30)], f"events_{name[0]}_vn30")
    return variants


def section_crosscheck(r: Report, t: dict, cfg, vn30: list, variants: dict[str, pd.DataFrame]):
    extra = t["bars_extra"]
    r.h("8. Đối chiếu lợi suất: close_adj của mình so với 'Giá điều chỉnh' CafeF (mã VN30)")
    r.p(f"Liệt kê ngày |lợi suất của mình − lợi suất CafeF| > {MISMATCH_THRESHOLD:.1%}. "
        "Lợi suất tính bằng data.returns.")
    r.p("**Lưu ý:** cách B KHÔNG phải phép kiểm tra độc lập: ref_alt được suy từ chính 'Giá điều chỉnh' "
        "của CafeF, nên khớp CafeF gần như theo cấu tạo. Cách F chỉ lệch CafeF ở các phiên trọng tài "
        "chọn ref_price_cafef (mục 6b). Tính đúng của sự kiện phải đối chiếu tay với tin cổ tức (mục 7).")
    cafef = extra.pivot(index="date", columns="ticker", values="close_adj_cafef").sort_index()
    per_t = []
    for name, b in variants.items():
        mine = to_wide(b, cfg)["close_adj"]
        mm = adj_return_mismatch(mine, cafef, vn30, MISMATCH_THRESHOLD)
        mm["trong_mau"] = in_sample(mm["date"])
        r.save_csv(mm, f"adj_return_mismatch_{name}")
        g = mm.groupby("ticker").agg(**{f"{name}_so_ngay": ("date", "size"),
                                        f"{name}_trong_mau": ("trong_mau", "sum")})
        per_t.append(g)
        r.p(f"Cách {name}: {len(mm):,} (mã, ngày) lệch; 15 ngày lệch lớn nhất:")
        r.table(mm.reindex(mm["diff"].abs().sort_values(ascending=False).index).head(15))
    r.table(pd.concat(per_t, axis=1).reindex(sorted(vn30)).fillna(0).astype(int), index=True)


def main() -> None:
    cfg = load_market_config()
    t = load_processed(TABLES, PROCESSED_DIR)
    bars, extra = t["bars"], t["bars_extra"]
    if not (bars["date"].equals(extra["date"]) and bars["ticker"].equals(extra["ticker"])):
        raise AssertionError("bars và bars_extra lệch thứ tự dòng")  # lỗi khi build, không phải lỗi dữ liệu
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    for old in DETAIL_DIR.glob("*.csv"):  # CSV là đầu ra của chính script này: tạo lại toàn bộ mỗi lần chạy
        old.unlink()
    membership = t["index_membership"]
    vn30 = sorted(membership.loc[membership["index"] == "VN30", "ticker"].unique())

    def vn30_at_date(df: pd.DataFrame) -> pd.Series:
        m = membership[membership["index"] == "VN30"]
        hit = pd.Series(False, index=df.index)
        for row in m.itertuples(index=False):
            end = row.end_date if pd.notna(row.end_date) else pd.Timestamp.max
            hit |= (df["ticker"] == row.ticker) & df["date"].between(row.start_date, end)
        return hit

    r = Report()
    r.p("# Báo cáo chất lượng dữ liệu CafeF (mốc 1b)")
    r.p(f"Tạo ngày {pd.Timestamp.today().date()} bởi `scripts/data_quality_report.py`. Chỉ đánh giá DỮ LIỆU, "
        "không có kết quả chiến lược. Giai đoạn trong mẫu: 2021-02-01 → 2024-12-31 (cột `trong_mau`). "
        "Không có số liệu nào bị sửa; ô sai đã được cách ly (NaN) và ghi lại.")
    section_overview(r, t, vn30)
    suspects = section_exchange(r, t, vn30)
    hist = t["exchange_history"]
    pending = set(hist.loc[hist["source"] == PENDING_SOURCE, "ticker"])

    def groups(tickers: pd.Series) -> pd.Series:
        return ticker_group(tickers, pending, suspects)

    section_calendar(r, t)
    section_membership(r, t)
    section_rejected(r, t, vn30_at_date)
    section_ref(r, t, cfg)
    section_bands(r, t, cfg, vn30, groups)
    section_ref_source(r, t, cfg, groups)
    section_manual(r, t)
    variants = section_events(r, t, cfg, vn30)
    section_crosscheck(r, t, cfg, vn30, variants)
    n_vn30_err = section_vn30_returns(r, t, cfg, vn30_at_date, groups)

    out = REPORT_DIR / "data_quality.md"
    out.write_text("\n".join(r.parts), encoding="utf-8")
    print(f"Đã ghi {out.relative_to(ROOT)} và {len(list(DETAIL_DIR.glob('*.csv')))} file CSV "
          f"trong {DETAIL_DIR.relative_to(ROOT)}")
    print(f"Kiểm tra VN30 (lợi suất close_adj vượt biên độ + 1 bước giá): "
          + ("ĐẠT, 0 phiên" if n_vn30_err == 0 else f"LỖI, {n_vn30_err} phiên — xem mục 9"))


if __name__ == "__main__":
    main()
