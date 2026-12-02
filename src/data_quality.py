"""Các phép kiểm tra CHẤT LƯỢNG DỮ LIỆU dùng cho scripts/data_quality_report.py.

Chỉ đánh giá dữ liệu (lịch, giá thiếu, biên độ, sự kiện quyền, đối chiếu giá điều chỉnh);
không tính hiệu quả chiến lược nào. Các hàm không sửa đầu vào và không sửa dữ liệu.
"""

import numpy as np
import pandas as pd

from src.config import tick_size
from src.data import _map_pairs, price_limits, returns, universe
from src.loaders import parse_vn_percent

KIND_FIRST_DAY = "phien_dau_tren_HOSE"
KIND_AFTER_SUSPENSION = "sau_tam_ngung"
KIND_EVENT = "ngay_GDKHQ"
KIND_NORMAL = "binh_thuong"


def _ticks(prices: pd.Series, exchanges: pd.Series, cfg: dict) -> pd.Series:
    """Bước giá của từng mức giá (tính trên các cặp (giá, sàn) duy nhất)."""
    return _map_pairs(prices, exchanges, lambda p, ex: tick_size(float(p), ex, cfg)).astype("float64")


def _prev_by_ticker(bars: pd.DataFrame, col: str) -> pd.Series:
    """Giá trị của dòng liền trước (theo ngày) của cùng mã; dòng đầu của mã là NaN."""
    s = bars.sort_values(["ticker", "date"])
    return s.groupby("ticker")[col].shift(1).reindex(bars.index)


# ---------------------------------------------------------------------------
# Lịch và giá thiếu
# ---------------------------------------------------------------------------


def calendar_diff(stock_dates, index_close: pd.DataFrame) -> pd.DataFrame:
    """Ngày lệch giữa lịch cổ phiếu và từng chỉ số (chỉ tính ngày chỉ số có điểm).

    Trả cột date, index, status ("chi_so_co_co_phieu_khong" / "co_phieu_co_chi_so_khong").
    """
    stock = pd.DatetimeIndex(stock_dates).unique()
    rows = []
    for col in index_close.columns:
        idx = index_close[col].dropna().index
        for d in idx.difference(stock):
            rows.append((d, col, "chi_so_co_co_phieu_khong"))
        for d in stock.difference(idx):
            rows.append((d, col, "co_phieu_co_chi_so_khong"))
    out = pd.DataFrame(rows, columns=["date", "index", "status"])
    return out.sort_values(["index", "date"]).reset_index(drop=True)


def membership_gaps(bars: pd.DataFrame, membership: pd.DataFrame, calendar, index: str = "VN30") -> pd.DataFrame:
    """Mọi (mã, ngày) mã đang ở trong rổ `index` theo membership nhưng không có dòng bars.

    calendar: các ngày cần xét (ví dụ lịch cổ phiếu ∪ lịch VNINDEX, để thấy cả phiên thiếu toàn thị trường).
    Trả cột ticker, date.
    """
    calendar = pd.DatetimeIndex(calendar).unique().sort_values()
    inside = universe(membership, calendar, index)
    has_bar = (
        bars[bars["ticker"].isin(inside.columns)]
        .assign(v=True)
        .pivot(index="date", columns="ticker", values="v")
        .reindex(index=calendar, columns=inside.columns)
        .notna()
    )
    missing = inside & ~has_bar
    out = missing.stack()
    out = out[out].reset_index()
    out.columns = ["date", "ticker", "_"]
    return out[["ticker", "date"]].sort_values(["ticker", "date"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Giá tham chiếu và biên độ
# ---------------------------------------------------------------------------


def ref_consistency(bars: pd.DataFrame, ref: pd.Series, cfg: dict) -> pd.DataFrame:
    """So sánh giá tham chiếu `ref` với close phiên trước của cùng mã.

    Chỉ xét dòng có phiên trước và ref không trống. Trả date, ticker, prev_close, ref, diff,
    diff_ticks (|ref − close trước| tính bằng số bước giá của close trước).
    """
    prev = _prev_by_ticker(bars, "close")
    ok = prev.notna() & ref.notna()
    out = pd.DataFrame({
        "date": bars.loc[ok, "date"],
        "ticker": bars.loc[ok, "ticker"],
        "prev_close": prev[ok],
        "ref": ref[ok],
    })
    out["diff"] = out["ref"] - out["prev_close"]
    out["diff_ticks"] = out["diff"].abs() / _ticks(out["prev_close"], bars.loc[ok, "exchange"], cfg)
    return out.reset_index(drop=True)


def band_violations(
    bars: pd.DataFrame, ref: pd.Series, first_day: pd.Series, cfg: dict, tol_ticks: int = 1
) -> pd.DataFrame:
    """Phiên có close nằm ngoài [sàn − tol bước giá, trần + tol bước giá] tính từ `ref`.

    Trần/sàn theo data.price_limits (biên độ sàn từ cấu hình, làm tròn bước giá). Chỉ xét dòng có ref
    và sàn có biên độ trong cấu hình (bỏ OTHER). Phân loại mỗi vi phạm:
    - phien_dau_tren_HOSE: first_day True (biên độ thật ngày đầu khác ±7%);
    - sau_tam_ngung: phiên trước của mã cách hơn 1 phiên trên lịch chung;
    - ngay_GDKHQ: |ref − close trước| > 0,5 bước giá (ngày có sự kiện theo chính `ref`);
    - binh_thuong: còn lại.
    Trả date, ticker, prev_close, ref, close, floor, ceiling, pct_vs_ref, kind.
    """
    ok = ref.notna() & bars["exchange"].isin(list(cfg["price_limit"]))
    b = bars[ok]
    r = ref[ok]
    limits = _map_pairs(r, b["exchange"], lambda p, ex: price_limits(float(p), ex, cfg))
    floor = pd.Series([lim[0] for lim in limits], index=b.index, dtype="float64")
    ceiling = pd.Series([lim[1] for lim in limits], index=b.index, dtype="float64")
    t_up = _ticks(ceiling, b["exchange"], cfg)
    t_down = _ticks(floor, b["exchange"], cfg)
    bad = (b["close"] > ceiling + tol_ticks * t_up) | (b["close"] < floor - tol_ticks * t_down)

    calendar = pd.DatetimeIndex(np.sort(bars["date"].unique()))
    pos = pd.Series(calendar.get_indexer(bars["date"]), index=bars.index)
    prev_pos = _prev_by_ticker(bars.assign(_pos=pos), "_pos")
    prev_close = _prev_by_ticker(bars, "close")

    v = b[bad]
    out = pd.DataFrame({
        "date": v["date"],
        "ticker": v["ticker"],
        "prev_close": prev_close[v.index],
        "ref": r[v.index],
        "close": v["close"],
        "floor": floor[v.index],
        "ceiling": ceiling[v.index],
    })
    out["pct_vs_ref"] = out["close"] / out["ref"] - 1
    gap = pos[v.index] - prev_pos[v.index]
    has_prev = out["prev_close"].notna()
    tick_prev = pd.Series(np.nan, index=out.index)
    if has_prev.any():
        tick_prev[has_prev] = _ticks(out.loc[has_prev, "prev_close"], v.loc[has_prev, "exchange"], cfg)
    is_event = has_prev & ((out["ref"] - out["prev_close"]).abs() > 0.5 * tick_prev)
    out["kind"] = np.select(
        [first_day[v.index].astype(bool), has_prev & (gap > 1), is_event],
        [KIND_FIRST_DAY, KIND_AFTER_SUSPENSION, KIND_EVENT],
        default=KIND_NORMAL,
    )
    return out.sort_values(["date", "ticker"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Sự kiện điều chỉnh
# ---------------------------------------------------------------------------


def bars_with_ref(bars: pd.DataFrame, ref_alt: pd.Series) -> pd.DataFrame:
    """Bản sao bars với ref_price thay bằng ref_alt, để chạy adjustment_factors / to_wide theo cách B.

    Giữ ref_price gốc ở dòng ref_alt trống (phiên đầu của mã: không có phiên trước nên không ảnh hưởng
    sự kiện) và giữ NaN ở phiên đầu trên HOSE (ref_price gốc trống). Không sửa bars đầu vào.
    """
    out = bars.copy()
    out["ref_price"] = np.where(
        bars["ref_price"].isna() | ref_alt.isna(), bars["ref_price"], ref_alt
    )
    return out


def events_per_ticker_year(events: pd.DataFrame, tickers) -> pd.DataFrame:
    """Số sự kiện mỗi mã mỗi năm (mã × năm), chỉ các mã trong `tickers`; ô không có sự kiện = 0."""
    e = events[events["ticker"].isin(tickers)]
    out = pd.crosstab(e["ticker"], e["ex_date"].dt.year)
    out = out.reindex(sorted(tickers), fill_value=0)  # đếm số sự kiện, không phải giá
    out.columns.name = "year"
    return out


def top_events(events: pd.DataFrame, tickers, n: int) -> pd.DataFrame:
    """n sự kiện có hệ số xa 1 nhất (|log factor| lớn nhất) của các mã trong `tickers`."""
    e = events[events["ticker"].isin(tickers)].copy()
    e["size"] = np.abs(np.log(e["factor"]))
    return e.sort_values("size", ascending=False).head(n).drop(columns="size").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Đối chiếu lợi suất điều chỉnh và chỉ số
# ---------------------------------------------------------------------------


def adj_return_mismatch(
    close_adj: pd.DataFrame, close_adj_ref: pd.DataFrame, tickers, threshold: float = 0.005
) -> pd.DataFrame:
    """Ngày lợi suất từ close_adj lệch lợi suất từ close_adj_ref quá `threshold` (tuyệt đối).

    Cả hai lợi suất tính bằng data.returns trên các mã trong `tickers` (có trong cả hai bảng).
    Trả date, ticker, ret_mine, ret_ref, diff.
    """
    cols = [t for t in tickers if t in close_adj.columns and t in close_adj_ref.columns]
    mine = returns(close_adj[cols])
    ref = returns(close_adj_ref[cols].reindex(close_adj.index))
    diff = mine - ref
    long = pd.DataFrame({
        "ret_mine": mine.stack(),
        "ret_ref": ref.stack(),
        "diff": diff.stack(),
    })
    long = long[long["diff"].abs() > threshold].reset_index()
    long.columns = ["date", "ticker", "ret_mine", "ret_ref", "diff"]
    return long.sort_values(["ticker", "date"]).reset_index(drop=True)


def index_big_moves(index_close: pd.DataFrame, threshold: float = 0.07) -> pd.DataFrame:
    """Mọi phiên chỉ số có |lợi suất| > threshold (lợi suất qua data.returns: so với phiên có điểm
    liền trước, bỏ qua ô NaN/cách ly). Trả date, index, prev_date, prev_close, close, ret."""
    rows = []
    for col in index_close.columns:
        s = index_close[col].dropna()
        r = returns(s.to_frame())[col]
        big = r.abs() > threshold
        for d in r.index[big]:
            i = s.index.get_loc(d)
            rows.append((d, col, s.index[i - 1], s.iloc[i - 1], s.iloc[i], r[d]))
    out = pd.DataFrame(rows, columns=["date", "index", "prev_date", "prev_close", "close", "ret"])
    return out.sort_values(["index", "date"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Sàn giao dịch
# ---------------------------------------------------------------------------


def suspect_transfers(
    bars: pd.DataFrame,
    noise_quarters,
    min_frac: float = 0.6,
    min_rows: int = 10,
    big_move: float = 0.075,
    min_big_days: int = 3,
) -> pd.DataFrame:
    """Heuristic CHỈ để liệt kê mã nghi đang ở sàn khác HOSE (không dùng để gán sàn).

    Chỉ xét phiên đang ghi exchange = HOSE. Hai dấu hiệu:
    - Dấu hiệu UPCoM: quý (ngoài `noise_quarters`, có ≥ min_rows phiên) có tỷ lệ ref ≠ close trước
      ≥ min_frac (UPCoM lấy giá bình quân phiên trước làm tham chiếu).
    - Biên độ lớn: ≥ min_big_days phiên |close/close trước − 1| > big_move khi ref = close trước
      (HOSE chỉ ±7%; gợi ý HNX ±10% / UPCoM ±15%; có thể là báo động giả ở ngày GDKHQ 2020–2021).
    Trả ticker, quy_dau, quy_cuoi, so_quy, ty_le_tb, ngay_nghi_chuyen (phiên sau phiên ref ≠ close
    cuối cùng của các quý có dấu hiệu; NaT nếu đến cuối dữ liệu), so_ngay_bien_do_lon, bien_do_tu,
    bien_do_den.
    """
    noise = set(pd.PeriodIndex(list(noise_quarters), freq="Q")) if noise_quarters else set()
    b = bars[bars["exchange"] == "HOSE"].sort_values(["ticker", "date"]).copy()
    b["prev"] = b.groupby("ticker")["close"].shift(1)
    b = b[b["prev"].notna()]
    b["mis"] = (b["ref_price"] - b["prev"]).abs() > 0  # ref NaN → False
    b["q"] = b["date"].dt.to_period("Q")
    b["big"] = ~b["mis"] & ((b["close"] / b["prev"] - 1).abs() > big_move)

    clean = b[~b["q"].isin(noise)]
    qs = clean.groupby(["ticker", "q"])["mis"].agg(["size", "mean"]).reset_index()
    flagged = qs[(qs["size"] >= min_rows) & (qs["mean"] >= min_frac)]
    rows = {}
    for t, f in flagged.groupby("ticker"):
        x = b[b["ticker"] == t]
        q_end = f["q"].max()
        last = x.loc[x["mis"] & (x["q"] <= q_end), "date"].max()
        after = x.loc[x["date"] > last, "date"]
        rows[t] = {
            "quy_dau": str(f["q"].min()), "quy_cuoi": str(q_end), "so_quy": len(f),
            "ty_le_tb": float(f["mean"].mean()),
            "ngay_nghi_chuyen": after.min() if len(after) else pd.NaT,
        }
    sig = pd.DataFrame.from_dict(rows, orient="index",
                                 columns=["quy_dau", "quy_cuoi", "so_quy", "ty_le_tb", "ngay_nghi_chuyen"])
    big = b[b["big"]].groupby("ticker")["date"].agg(["size", "min", "max"])
    big.columns = ["so_ngay_bien_do_lon", "bien_do_tu", "bien_do_den"]
    big = big[big["so_ngay_bien_do_lon"] >= min_big_days]
    out = sig.join(big, how="outer")
    out.index.name = "ticker"
    return out.reset_index().sort_values("ticker").reset_index(drop=True)


def vn30_exchange_conflicts(bars: pd.DataFrame, membership: pd.DataFrame, index: str = "VN30") -> pd.DataFrame:
    """Phiên (mã, ngày) đang trong rổ `index` mà exchange ≠ HOSE. Trả date, ticker, exchange."""
    calendar = pd.DatetimeIndex(np.sort(bars["date"].unique()))
    inside = universe(membership, calendar, index)
    b = bars[bars["ticker"].isin(inside.columns) & (bars["exchange"] != "HOSE")]
    if b.empty:
        return pd.DataFrame(columns=["date", "ticker", "exchange"])
    r = calendar.get_indexer(b["date"])
    c = inside.columns.get_indexer(b["ticker"])
    hit = inside.to_numpy()[r, c]
    return b.loc[hit, ["date", "ticker", "exchange"]].sort_values(["ticker", "date"]).reset_index(drop=True)


def index_pct_check(index_long: pd.DataFrame, index_close: pd.DataFrame, tol: float = 1e-4) -> pd.DataFrame:
    """So % thay đổi CafeF ghi trong ngoặc với % tính lại từ điểm (phiên có điểm liền trước).

    Trả các dòng lệch quá `tol` (theo tỷ lệ): date, index, change_text, pct_reported, pct_calc, diff.
    Lệch sau một phiên chỉ số thiếu điểm là bình thường (pct_calc gộp nhiều phiên).
    """
    calc = returns(index_close).stack().rename("pct_calc").reset_index()
    calc.columns = ["date", "index", "pct_calc"]
    rep = index_long[["date", "index", "change_text"]].copy()
    rep["pct_reported"] = rep["change_text"].map(parse_vn_percent) / 100
    m = rep.merge(calc, on=["date", "index"], how="inner")
    m["diff"] = m["pct_reported"] - m["pct_calc"]
    return m[m["diff"].abs() > tol].sort_values(["index", "date"]).reset_index(drop=True)
