"""Tầng 1: nạp và làm sạch dữ liệu giá, vũ trụ cổ phiếu.

Phần này định nghĩa định dạng chuẩn (dạng dài, độc lập với nguồn dữ liệu) cho bốn bảng:

- bars: mỗi dòng một mã một phiên, giá THÔ (chưa điều chỉnh).
- corporate_actions: sự kiện quyền (cổ tức tiền mặt, cổ tức cổ phiếu) theo ngày GDKHQ.
- listings: thời gian niêm yết của từng mã.
- index_membership: các giai đoạn mã nằm trong rổ chỉ số.

Quy ước ngày: mọi ngày bắt đầu/kết thúc đều tính BAO GỒM.
- list_date: phiên giao dịch đầu tiên; delist_date: phiên giao dịch cuối cùng (NaT nếu còn niêm yết).
- start_date: ngày đầu tiên trong rổ; end_date: ngày cuối cùng trong rổ (NaT nếu còn trong rổ).

Các hàm validate_* chỉ kiểm tra: không sửa dữ liệu, không trả bản sao.
Dữ liệu sai thì raise DataValidationError với thông báo nêu rõ bảng, cột và dòng vi phạm.

Phần chuyển đổi (normalize_prices, adjustment_factors, to_wide, returns, universe, flags)
đưa dữ liệu dài về các bảng rộng ngày × mã trên lịch giao dịch chung (tập ngày có trong bars).
"""

import math

import numpy as np
import pandas as pd

from src.config import load_market_config, tick_size

# "OTHER": sàn cũ chưa rõ (HNX hoặc UPCoM) của mã chuyển sang HOSE; không có biên độ giá trong cấu hình.
EXCHANGES = ("HOSE", "HNX", "UPCOM", "OTHER")
ACTIONS = ("cash_dividend", "stock_dividend")
INDEXES = ("VN100", "VN30")

# Schema: tên cột -> loại dữ liệu ("datetime", "string", "float", "int"), đúng thứ tự cột chuẩn.
BARS_SCHEMA = {
    "date": "datetime",
    "ticker": "string",
    "exchange": "string",
    "open": "float",
    "high": "float",
    "low": "float",
    "close": "float",
    "ref_price": "float",
    "volume": "int",
}
CORPORATE_ACTIONS_SCHEMA = {
    "ex_date": "datetime",
    "ticker": "string",
    "action": "string",
    "value": "float",
}
LISTINGS_SCHEMA = {
    "ticker": "string",
    "exchange": "string",
    "list_date": "datetime",
    "delist_date": "datetime",
}
INDEX_MEMBERSHIP_SCHEMA = {
    "ticker": "string",
    "index": "string",
    "start_date": "datetime",
    "end_date": "datetime",
}

_PRICE_COLUMNS = ("open", "high", "low", "close", "ref_price")
# Cột giá được phép trống (NaN): ô bị cách ly khi nạp dữ liệu thật (xem src/loaders.py).
_OPTIONAL_PRICE_COLUMNS = ("open", "high", "low")
_MAX_ROWS_IN_MESSAGE = 5


class DataValidationError(ValueError):
    """Dữ liệu không đúng định dạng chuẩn."""


# ---------------------------------------------------------------------------
# Hàm kiểm tra dùng chung
# ---------------------------------------------------------------------------


def _fail(table: str, message: str, rows: pd.DataFrame | None = None) -> None:
    """Raise DataValidationError, kèm vài dòng vi phạm đầu tiên nếu có."""
    text = f"[{table}] {message}"
    if rows is not None and len(rows) > 0:
        text += (
            f"\nSố dòng vi phạm: {len(rows)}. Các dòng đầu:\n"
            f"{rows.head(_MAX_ROWS_IN_MESSAGE).to_string()}"
        )
    raise DataValidationError(text)


def _check_frame(df, table: str) -> None:
    if not isinstance(df, pd.DataFrame):
        _fail(table, f"Đầu vào phải là pandas.DataFrame, nhận được {type(df).__name__}.")


def _check_columns(df: pd.DataFrame, schema: dict, table: str) -> None:
    missing = [c for c in schema if c not in df.columns]
    extra = [c for c in df.columns if c not in schema]
    if missing:
        _fail(table, f"Thiếu cột: {missing}. Cột bắt buộc: {list(schema)}.")
    if extra:
        _fail(table, f"Thừa cột: {extra}. Định dạng chuẩn chỉ gồm: {list(schema)}.")
    if df.columns.duplicated().any():
        _fail(table, f"Tên cột bị trùng: {list(df.columns[df.columns.duplicated()])}.")


def _check_dtypes(df: pd.DataFrame, schema: dict, table: str) -> None:
    api = pd.api.types
    for col, kind in schema.items():
        s = df[col]
        if kind == "datetime":
            if not api.is_datetime64_dtype(s):
                _fail(
                    table,
                    f"Cột '{col}' phải là datetime64 không múi giờ, đang là {s.dtype}.",
                )
            valid = s.dropna()
            has_time = valid != valid.dt.normalize()
            if has_time.any():
                _fail(
                    table,
                    f"Cột '{col}' có phần giờ, chỉ được chứa ngày.",
                    df.loc[has_time[has_time].index],
                )
        elif kind == "string":
            if not api.is_string_dtype(s):
                _fail(table, f"Cột '{col}' phải là chuỗi, đang là {s.dtype}.")
        elif kind == "float":
            if not api.is_float_dtype(s):
                _fail(table, f"Cột '{col}' phải là số thực, đang là {s.dtype}.")
        elif kind == "int":
            if not api.is_integer_dtype(s):
                _fail(table, f"Cột '{col}' phải là số nguyên, đang là {s.dtype}.")
        else:  # lỗi lập trình trong schema, không phải lỗi dữ liệu
            raise AssertionError(f"Loại cột không hỗ trợ: {kind}")


def _check_no_missing(df: pd.DataFrame, columns, table: str) -> None:
    for col in columns:
        bad = df[col].isna()
        if bad.any():
            _fail(table, f"Cột '{col}' có giá trị trống (NaN/NaT).", df[bad])


def _check_unique(df: pd.DataFrame, keys: list, table: str) -> None:
    dup = df.duplicated(subset=keys, keep=False)
    if dup.any():
        _fail(table, f"Trùng khóa {keys}.", df[dup])


def _check_positive(df: pd.DataFrame, columns, table: str, allow_nan: bool = False) -> None:
    for col in columns:
        bad = ~(df[col] > 0)
        if allow_nan:
            bad &= df[col].notna()
        if bad.any():
            _fail(table, f"Cột '{col}' phải > 0.", df[bad])


def _check_allowed(df: pd.DataFrame, col: str, allowed, table: str) -> None:
    bad = ~df[col].isin(allowed)
    if bad.any():
        _fail(table, f"Cột '{col}' chỉ nhận các giá trị {list(allowed)}.", df[bad])


def _check_date_order(df: pd.DataFrame, start: str, end: str, table: str) -> None:
    bad = df[end].notna() & (df[end] < df[start])
    if bad.any():
        _fail(table, f"'{end}' không được trước '{start}'.", df[bad])


# ---------------------------------------------------------------------------
# validate_* cho từng bảng
# ---------------------------------------------------------------------------


def validate_bars(df: pd.DataFrame) -> None:
    """Kiểm tra bảng bars (giá thô theo phiên). Sai thì raise DataValidationError.

    open/high/low được phép NaN (ô bị cách ly vì dữ liệu nguồn sai); ô có giá trị thì phải > 0 và
    nhất quán: low ≤ min(open, close), high ≥ max(open, close), chỉ xét các ô không NaN.
    ref_price chỉ được NaN ở phiên đầu tiên của mã trên sàn của dòng đó (ngày đầu niêm yết hoặc ngày
    đầu sau chuyển sàn, nguồn không có giá tham chiếu); NaN ở ngày khác là lỗi.
    close, volume và các cột còn lại bắt buộc có giá trị.
    """
    table = "bars"
    _check_frame(df, table)
    _check_columns(df, BARS_SCHEMA, table)
    _check_dtypes(df, BARS_SCHEMA, table)
    optional = (*_OPTIONAL_PRICE_COLUMNS, "ref_price")
    _check_no_missing(df, [c for c in BARS_SCHEMA if c not in optional], table)
    _check_unique(df, ["date", "ticker"], table)
    _check_allowed(df, "exchange", EXCHANGES, table)
    _check_positive(df, ["close"], table)
    _check_positive(df, optional, table, allow_nan=True)

    nan_ref = df["ref_price"].isna()
    if nan_ref.any():
        first_on_exchange = ~df.sort_values("date").duplicated(["ticker", "exchange"])
        bad_ref = nan_ref & ~first_on_exchange.reindex(df.index)
        if bad_ref.any():
            _fail(
                table,
                "Cột 'ref_price' chỉ được trống ở phiên đầu tiên của mã trên sàn đó.",
                df[bad_ref],
            )

    bad_volume = df["volume"] < 0
    if bad_volume.any():
        _fail(table, "Cột 'volume' phải >= 0.", df[bad_volume])

    # min/max bỏ qua NaN; so sánh với NaN cho False nên ô trống không bị coi là vi phạm.
    body_low = df[["open", "close"]].min(axis=1)
    body_high = df[["open", "close"]].max(axis=1)
    bad_low = df["low"] > body_low
    if bad_low.any():
        _fail(table, "Giá thấp nhất (low) lớn hơn open hoặc close.", df[bad_low])
    bad_high = df["high"] < body_high
    if bad_high.any():
        _fail(table, "Giá cao nhất (high) nhỏ hơn open hoặc close.", df[bad_high])


def validate_corporate_actions(df: pd.DataFrame) -> None:
    """Kiểm tra bảng corporate_actions. Sai thì raise DataValidationError.

    value: cash_dividend là tiền mặt (đồng/cổ phiếu), stock_dividend là tỷ lệ (0.30 = 30%).
    """
    table = "corporate_actions"
    _check_frame(df, table)
    _check_columns(df, CORPORATE_ACTIONS_SCHEMA, table)
    _check_dtypes(df, CORPORATE_ACTIONS_SCHEMA, table)
    _check_no_missing(df, CORPORATE_ACTIONS_SCHEMA, table)
    _check_unique(df, ["ex_date", "ticker", "action"], table)
    _check_allowed(df, "action", ACTIONS, table)
    _check_positive(df, ["value"], table)


def validate_listings(df: pd.DataFrame) -> None:
    """Kiểm tra bảng listings. delist_date = NaT nghĩa là còn niêm yết."""
    table = "listings"
    _check_frame(df, table)
    _check_columns(df, LISTINGS_SCHEMA, table)
    _check_dtypes(df, LISTINGS_SCHEMA, table)
    _check_no_missing(df, ["ticker", "exchange", "list_date"], table)
    _check_unique(df, ["ticker"], table)
    _check_allowed(df, "exchange", EXCHANGES, table)
    _check_date_order(df, "list_date", "delist_date", table)


def validate_index_membership(df: pd.DataFrame) -> None:
    """Kiểm tra bảng index_membership. end_date = NaT nghĩa là còn trong rổ.

    Các giai đoạn của cùng (ticker, index) không được chồng lấn nhau.
    """
    table = "index_membership"
    _check_frame(df, table)
    _check_columns(df, INDEX_MEMBERSHIP_SCHEMA, table)
    _check_dtypes(df, INDEX_MEMBERSHIP_SCHEMA, table)
    _check_no_missing(df, ["ticker", "index", "start_date"], table)
    _check_unique(df, ["ticker", "index", "start_date"], table)
    _check_allowed(df, "index", INDEXES, table)
    _check_date_order(df, "start_date", "end_date", table)

    # Chồng lấn: giai đoạn sau bắt đầu trước hoặc đúng ngày giai đoạn trước kết thúc
    # (hoặc giai đoạn trước chưa kết thúc, end_date = NaT).
    ordered = df.sort_values(["ticker", "index", "start_date"])
    prev_end = ordered.groupby(["ticker", "index"])["end_date"].shift(1)
    has_prev = ordered.groupby(["ticker", "index"]).cumcount() > 0
    overlap = has_prev & (prev_end.isna() | (ordered["start_date"] <= prev_end))
    if overlap.any():
        keys = ordered.loc[overlap, ["ticker", "index"]].drop_duplicates()
        rows = ordered.merge(keys, on=["ticker", "index"])
        _fail(table, "Các giai đoạn trong rổ của cùng một mã bị chồng lấn.", rows)


# ---------------------------------------------------------------------------
# Chuẩn hóa giá và chuyển sang bảng rộng
# ---------------------------------------------------------------------------

_WIDE_PRICE_KEYS = {
    "open_raw": "open",
    "high_raw": "high",
    "low_raw": "low",
    "close_raw": "close",
    "ref_raw": "ref_price",
}


def normalize_prices(bars: pd.DataFrame) -> pd.DataFrame:
    """Làm tròn open/high/low/close/ref_price về số nguyên đồng, trả bản sao.

    Khử sai số dấu phẩy động của nguồn dữ liệu thật (ví dụ 95.8 nghìn đồng × 1000 = 95799.99999).
    Giả định giá đầu vào đã ở đơn vị đồng. Không sửa DataFrame đầu vào.
    """
    table = "bars"
    _check_frame(bars, table)
    missing = [c for c in _PRICE_COLUMNS if c not in bars.columns]
    if missing:
        _fail(table, f"Thiếu cột giá: {missing}.")
    out = bars.copy()
    for col in _PRICE_COLUMNS:
        out[col] = np.round(out[col].astype("float64"))
    return out


def _prepare_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """normalize_prices rồi validate_bars: bước đầu tiên của mọi hàm xử lý bars."""
    out = normalize_prices(bars)
    validate_bars(out)
    return out


def _calendar(bars: pd.DataFrame) -> pd.DatetimeIndex:
    """Lịch giao dịch chung: các ngày có ít nhất một dòng bars, tăng dần."""
    return pd.DatetimeIndex(np.sort(bars["date"].unique()), name="date")


def _grid(bars, values, dates, tickers, fill) -> pd.DataFrame:
    """Đặt giá trị từng dòng bars vào lưới ngày × mã; ô không có dòng nhận `fill`."""
    values = np.asarray(values)
    dtype = bool if values.dtype == bool else "float64"
    arr = np.full((len(dates), len(tickers)), fill, dtype=dtype)
    rows = dates.get_indexer(bars["date"])
    cols = tickers.get_indexer(bars["ticker"])
    if (rows < 0).any() or (cols < 0).any():
        raise AssertionError("Dòng bars nằm ngoài lưới ngày × mã")  # lỗi lập trình
    arr[rows, cols] = values
    return pd.DataFrame(arr, index=dates, columns=tickers)


def _map_pairs(prices: pd.Series, exchanges: pd.Series, func) -> pd.Series:
    """Áp func(price, exchange) lên các cặp (giá, sàn) duy nhất rồi ánh xạ lại từng dòng."""
    pairs = pd.DataFrame({"p": prices.to_numpy(), "ex": exchanges.to_numpy()})
    uniq = pairs.drop_duplicates()
    results = {(p, ex): func(p, ex) for p, ex in zip(uniq["p"], uniq["ex"])}
    return pd.Series([results[k] for k in zip(pairs["p"], pairs["ex"])], index=prices.index)


def price_limits(ref_price: float, exchange: str, cfg: dict) -> tuple[int, int]:
    """Trả (giá sàn, giá trần) từ giá tham chiếu THÔ.

    Biên độ lấy từ cfg["price_limit"][exchange]. Trần làm tròn XUỐNG, sàn làm tròn LÊN theo bước
    giá của chính mức giá chưa làm tròn (cùng quy ước với src/synthetic.py).
    """
    limit = cfg["price_limit"][exchange]
    up, down = ref_price * (1 + limit), ref_price * (1 - limit)
    t_up, t_down = tick_size(up, exchange, cfg), tick_size(down, exchange, cfg)
    ceiling = math.floor(round(up / t_up, 9)) * t_up
    floor = math.ceil(round(down / t_down, 9)) * t_down
    return int(floor), int(ceiling)


def adjustment_factors(bars: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Phát hiện sự kiện quyền từ chính bars và trả bảng sự kiện.

    Sự kiện: |ref_price − close phiên trước (dòng trước của cùng mã)| > 0,5 × bước giá của close
    phiên trước. Hệ số = ref_price / close phiên trước. Không cần bảng corporate_actions.
    Ngày ref_price trống (phiên đầu trên sàn mới) không xét là sự kiện. Bước giá theo sàn của dòng.

    Trả DataFrame cột ex_date, ticker, prev_close, ref_price, factor; sắp theo (ex_date, ticker).
    Dùng để đối chiếu thủ công với nguồn dữ liệu thật.
    """
    cfg = load_market_config() if cfg is None else cfg
    b = _prepare_bars(bars).sort_values(["ticker", "date"])
    prev_close = b.groupby("ticker")["close"].shift(1)
    has_prev = prev_close.notna() & b["ref_price"].notna()

    tick = pd.Series(np.nan, index=b.index)
    tick[has_prev] = _map_pairs(
        prev_close[has_prev], b.loc[has_prev, "exchange"],
        lambda p, ex: tick_size(float(p), ex, cfg),
    )
    is_event = has_prev & ((b["ref_price"] - prev_close).abs() > 0.5 * tick)

    ev = pd.DataFrame({
        "ex_date": b.loc[is_event, "date"],
        "ticker": b.loc[is_event, "ticker"],
        "prev_close": prev_close[is_event],
        "ref_price": b.loc[is_event, "ref_price"],
    })
    ev["factor"] = ev["ref_price"] / ev["prev_close"]
    return ev.sort_values(["ex_date", "ticker"]).reset_index(drop=True)


def to_wide(bars: pd.DataFrame, cfg: dict | None = None) -> dict[str, pd.DataFrame]:
    """Chuyển bars sang các bảng rộng ngày × mã trên lịch giao dịch chung.

    Khóa: open_raw, high_raw, low_raw, close_raw, ref_raw (giá thô), volume, value (close × volume,
    đồng) và close_adj (giá điều chỉnh lùi). Ô không có dòng bars là NaN, không ffill.

    close_adj(t) = close_raw(t) × tích hệ số của mọi sự kiện có ngày > t. Sau sự kiện cuối cùng
    close_adj = close_raw. LƯU Ý: close_adj chứa thông tin sự kiện tương lai, chỉ dùng tính lợi suất.
    """
    cfg = load_market_config() if cfg is None else cfg
    b = _prepare_bars(bars)
    dates = _calendar(b)
    tickers = pd.Index(sorted(b["ticker"].unique()), name="ticker")

    out = {key: _grid(b, b[col], dates, tickers, np.nan) for key, col in _WIDE_PRICE_KEYS.items()}
    out["volume"] = _grid(b, b["volume"].astype("float64"), dates, tickers, np.nan)
    out["value"] = out["close_raw"] * out["volume"]

    # Hệ số theo ngày GDKHQ (1 ở ngày khác). Tích các sự kiện SAU ngày t = tổng tích / tích đến t.
    # Chỉ dùng cumprod xuôi (không shift(-1)/bfill); lấy dòng cuối làm tổng tích để sau sự kiện
    # cuối cùng hệ số đúng bằng 1 (nhân với 1 không sinh sai số).
    events = adjustment_factors(b, cfg).rename(columns={"ex_date": "date"})
    factor = _grid(events, events["factor"], dates, tickers, 1.0)
    cum = factor.cumprod()
    out["close_adj"] = out["close_raw"] * (cum.iloc[-1] / cum)
    return out


def returns(close_adj: pd.DataFrame) -> pd.DataFrame:
    """Lợi suất ngày của từng mã, tính trên chính các ngày mã đó có giá.

    Với mỗi mã: bỏ ô NaN, lấy close / close phiên có giá liền trước − 1, rồi đặt lại vào lịch chung.
    Ngày tạm ngừng là NaN; ngày quay lại gộp toàn bộ biến động thời gian ngừng.
    Phiên đầu tiên của mỗi mã là NaN. Không dùng pct_change trên bảng rộng.
    """
    if not isinstance(close_adj, pd.DataFrame):
        raise TypeError(f"close_adj phải là DataFrame, nhận được {type(close_adj).__name__}.")
    if not close_adj.index.is_monotonic_increasing:
        raise ValueError("close_adj phải có index ngày tăng dần.")
    cols = {}
    for ticker in close_adj.columns:
        s = close_adj[ticker].dropna()
        cols[ticker] = (s / s.shift(1) - 1).reindex(close_adj.index)
    return pd.DataFrame(cols, index=close_adj.index, columns=close_adj.columns)


# ---------------------------------------------------------------------------
# Vũ trụ theo thời điểm và cờ giao dịch
# ---------------------------------------------------------------------------


def _inside(dates: pd.DatetimeIndex, start, end) -> np.ndarray:
    """start ≤ ngày ≤ end (bao gồm); end = NaT nghĩa là chưa kết thúc."""
    mask = dates >= start
    if pd.notna(end):
        mask &= dates <= end
    return np.asarray(mask)


def universe(index_membership: pd.DataFrame, dates, index: str) -> pd.DataFrame:
    """Bảng True/False ngày × mã: mã có nằm trong rổ `index` vào ngày đó không.

    start_date và end_date tính bao gồm; end_date = NaT nghĩa là còn trong rổ.
    Cột là các mã từng thuộc rổ `index`. Chỉ dựa vào index_membership.
    """
    validate_index_membership(index_membership)
    if index not in INDEXES:
        _fail("index_membership", f"Chỉ số {index!r} không hỗ trợ. Hỗ trợ: {list(INDEXES)}.")
    dates = pd.DatetimeIndex(dates, name="date")
    m = index_membership[index_membership["index"] == index]
    tickers = pd.Index(sorted(m["ticker"].unique()), name="ticker")
    arr = np.zeros((len(dates), len(tickers)), dtype=bool)
    for row in m.itertuples(index=False):
        arr[:, tickers.get_loc(row.ticker)] |= _inside(dates, row.start_date, row.end_date)
    return pd.DataFrame(arr, index=dates, columns=tickers)


def flags(bars: pd.DataFrame, listings: pd.DataFrame, cfg: dict) -> dict[str, pd.DataFrame]:
    """Cờ giao dịch ngày × mã (bool) trên lịch giao dịch chung, cột là các mã trong listings.

    - no_bar: đang niêm yết (list_date ≤ ngày ≤ delist_date) nhưng không có dòng bars: tạm ngừng.
    - no_trade: có dòng nhưng volume = 0.
    - at_floor / at_ceiling: close THÔ (đã làm tròn số nguyên đồng) bằng giá sàn / giá trần
      tính từ ref_price thô theo biên độ từng sàn, làm tròn theo bước giá. Dòng có ref_price trống
      hoặc sàn không có biên độ trong cấu hình (OTHER) nhận False: không xác định được trần/sàn.
    Ô không có dòng bars nhận False cho no_trade, at_floor, at_ceiling (đây là cờ, không phải giá).
    """
    b = _prepare_bars(bars)
    validate_listings(listings)
    unknown = sorted(set(b["ticker"]) - set(listings["ticker"]))
    if unknown:
        _fail("bars", f"Mã không có trong listings: {unknown}.")

    dates = _calendar(b)
    tickers = pd.Index(sorted(listings["ticker"].unique()), name="ticker")

    listed = np.zeros((len(dates), len(tickers)), dtype=bool)
    for row in listings.itertuples(index=False):
        listed[:, tickers.get_loc(row.ticker)] = _inside(dates, row.list_date, row.delist_date)
    has_bar = _grid(b, np.ones(len(b), dtype=bool), dates, tickers, False)

    has_limit = b["ref_price"].notna() & b["exchange"].isin(list(cfg["price_limit"]))
    floor = np.full(len(b), np.nan)
    ceiling = np.full(len(b), np.nan)
    if has_limit.any():
        limits = _map_pairs(
            b.loc[has_limit, "ref_price"], b.loc[has_limit, "exchange"],
            lambda p, ex: price_limits(p, ex, cfg),
        )
        floor[has_limit.to_numpy()] = [lim[0] for lim in limits]
        ceiling[has_limit.to_numpy()] = [lim[1] for lim in limits]
    close = b["close"].to_numpy()  # so sánh với NaN cho False

    return {
        "no_bar": pd.DataFrame(listed, index=dates, columns=tickers) & ~has_bar,
        "no_trade": _grid(b, (b["volume"] == 0).to_numpy(), dates, tickers, False),
        "at_floor": _grid(b, close == floor, dates, tickers, False),
        "at_ceiling": _grid(b, close == ceiling, dates, tickers, False),
    }
