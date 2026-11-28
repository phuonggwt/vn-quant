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
"""

import pandas as pd

EXCHANGES = ("HOSE", "HNX", "UPCOM")
ACTIONS = ("cash_dividend", "stock_dividend")
INDEXES = ("VN100",)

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


def _check_positive(df: pd.DataFrame, columns, table: str) -> None:
    for col in columns:
        bad = ~(df[col] > 0)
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
    """Kiểm tra bảng bars (giá thô theo phiên). Sai thì raise DataValidationError."""
    table = "bars"
    _check_frame(df, table)
    _check_columns(df, BARS_SCHEMA, table)
    _check_dtypes(df, BARS_SCHEMA, table)
    _check_no_missing(df, BARS_SCHEMA, table)
    _check_unique(df, ["date", "ticker"], table)
    _check_allowed(df, "exchange", EXCHANGES, table)
    _check_positive(df, _PRICE_COLUMNS, table)

    bad_volume = df["volume"] < 0
    if bad_volume.any():
        _fail(table, "Cột 'volume' phải >= 0.", df[bad_volume])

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
