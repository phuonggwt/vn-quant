"""Nạp dữ liệu thật từ file Excel tải về từ CafeF, đưa về định dạng chuẩn của src/data.py.

Nguồn:
- data/raw/cafef/CafeF_LichSuGia_HOSE_YYYYMMDD-YYYYMMDD.xlsx: giá mọi mã sàn HOSE, mỗi file một năm.
- data/raw/cafef_index/CafeF_ThongKeDatLenh_{VN30INDEX|VNINDEX}_YYYYMMDD-YYYYMMDD.xlsx: chỉ số.
- data/raw/vn30_membership.csv: rổ VN30 theo thời gian.

Quy ước của nguồn CafeF:
- Giá tính bằng NGHÌN đồng → nhân 1000 rồi làm tròn về đồng.
- Giá trị giao dịch tính bằng TỶ đồng (làm tròn 0,01 tỷ) → nhân 1e9.
- Số dạng Việt Nam: dấu chấm ngăn nghìn, dấu phẩy thập phân, ví dụ "1.103,87 (+0,58%)".
- Dòng xếp ngày mới nhất trước → sắp lại tăng dần.

Nguyên tắc: không sửa số liệu nguồn. Dữ liệu sai cấu trúc (thiếu cột, trùng khóa, file hở/chồng ngày)
thì raise DataValidationError. Ô sai được CÁCH LY theo ô: đặt NaN trong bars, giá trị gốc và lý do
ghi vào bảng bars_rejected:
- open/high/low ≤ 0 hoặc mâu thuẫn với open/close → open/high/low = NaN; close/ref/volume giữ nguyên.
- "Thay đổi" = chính giá đóng cửa (ref ≤ 0): CafeF không có giá tham chiếu ở phiên đầu trên HOSE
  (niêm yết mới hoặc chuyển sàn) → ref_price = NaN.

Chuyển sàn: file "HOSE" của CafeF chứa cả lịch sử của mã ở sàn cũ. Sàn của từng phiên lấy từ file ghi
tay có nguồn config/exchange_history.csv (không suy bằng heuristic); ngày không có trong file là HOSE.
Dòng có source "CẦN TRA" (chưa có ngày) không dùng để gán. Giá close giữ nguyên để lợi suất liên tục.
Phiên ref ≤ 0 phải là phiên đầu của mã trên HOSE theo file; nếu không (mã chuyển sàn chưa khai báo)
thì raise để bổ sung exchange_history.

Chỉ số: ô điểm ≤ 0 và các ô trong config/index_quarantine.csv được cách ly (NaN, ghi index_rejected).

Giá tham chiếu (bars.ref_price = ref_final, xem select_reference):
- ref_price_cafef = close − "Thay đổi" (cột nguồn, có nhiễu); ref_alt suy từ "Giá điều chỉnh" CafeF.
- Mặc định ref_final = ref_alt. Ở phiên HOSE (ngày thường hoặc ngày sự kiện theo ref_alt), nếu close vượt
  biên độ tính từ ref_alt (dung sai 1 bước giá) mà nằm trong biên độ tính từ ref_price_cafef
  → ref_final = ref_price_cafef.
- Phiên ngay sau ngày thiếu dữ liệu toàn thị trường (config/missing_sessions.csv) không áp dụng trọng tài.
- Sự kiện quyền mà CẢ HAI nguồn CafeF bỏ sót: ghi tay có nguồn trong config/corporate_actions_manual.csv
  (apply_manual_actions) → ref_final = ref ghi tay hoặc (close trước − cổ tức tiền) / (1 + tỷ lệ cổ phiếu).
  Phiên không bị cách ly. Dòng ghi tay ở phiên mà CafeF đã có sự kiện → raise (mâu thuẫn).
- Cả hai giá gốc và nguồn được chọn (ref_source) lưu trong bars_extra.

Giới hạn đã biết (xem báo cáo chất lượng dữ liệu):
- Một số close của CafeF nghi sai (ví dụ cụm ngày 2022-01-19/20, 2024-03-06): chưa cách ly, chỉ liệt kê.
- Chỉ số VN30INDEX, VNINDEX là chỉ số GIÁ, không gồm cổ tức.
"""

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import load_market_config, tick_size
from src.data import (
    BARS_SCHEMA,
    EXCHANGES,
    INDEX_MEMBERSHIP_SCHEMA,
    DataValidationError,
    _map_pairs,
    price_limits,
    validate_bars,
    validate_index_membership,
    validate_listings,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
CONFIG_DIR = PROJECT_ROOT / "config"
EXCHANGE_HISTORY_PATH = CONFIG_DIR / "exchange_history.csv"
INDEX_QUARANTINE_PATH = CONFIG_DIR / "index_quarantine.csv"
MEMBERSHIP_PATH = CONFIG_DIR / "vn30_membership.csv"
MISSING_SESSIONS_PATH = CONFIG_DIR / "missing_sessions.csv"
CORPORATE_ACTIONS_PATH = CONFIG_DIR / "corporate_actions_manual.csv"

EXCHANGE_HISTORY_COLUMNS = ["ticker", "exchange", "start_date", "end_date", "source"]
INDEX_QUARANTINE_COLUMNS = ["index", "date", "reason", "source"]
MISSING_SESSIONS_COLUMNS = ["date", "reason", "source"]
CORPORATE_ACTIONS_COLUMNS = ["ticker", "ex_date", "cash_per_share", "stock_ratio", "ref", "source"]
PENDING_SOURCE = "CẦN TRA"  # dòng lịch sử sàn chưa có ngày: chỉ ghi nhận, không dùng để gán sàn

PRICE_UNIT = 1000  # giá CafeF tính bằng nghìn đồng
VALUE_UNIT = 1e9  # giá trị giao dịch CafeF tính bằng tỷ đồng
EXCHANGE = "HOSE"
REASON_ZERO_OHL = "gia_mo_cao_thap_<=0"
REASON_LOW = "low>min(open,close)"
REASON_HIGH = "high<max(open,close)"
REASON_REF = "ref<=0 (phiên đầu trên HOSE)"
# Sai số làm tròn của "Giá điều chỉnh" CafeF: 2 chữ số thập phân nghìn đồng → ±5 đồng.
ADJ_ROUNDING_DONG = 5.0

# Tên cột CafeF → tên cột trong chương trình.
PRICE_COLUMNS = {
    "Mã": "ticker",
    "Ngày": "date",
    "Giá đóng cửa": "close",
    "Giá điều chỉnh": "close_adj_cafef",
    "Thay đổi": "change_text",
    "Khối lượng khớp lệnh": "volume",
    "Giá trị khớp lệnh": "value_matched",
    "Khối lượng thỏa thuận": "volume_put",
    "Giá trị thỏa thuận": "value_put",
    "Giá mở cửa": "open",
    "Giá cao nhất": "high",
    "Giá thấp nhất": "low",
}
INDEX_COLUMNS = {"Mã": "code", "Ngày": "date", "Thay đổi": "change_text"}
# Mã chỉ số CafeF → tên cột trong bảng chỉ số.
INDEX_NAMES = {"VN30INDEX": "VN30", "VNINDEX": "VNINDEX"}

BARS_EXTRA_COLUMNS = [
    "date", "ticker", "value_matched", "volume_put", "value_put", "close_adj_cafef", "ref_price_cafef",
    "ref_alt", "ref_source", "is_first_hose_day",
]

# Phân loại phiên khi xét biên độ (dùng chung cho select_reference và data_quality.band_violations).
KIND_FIRST_DAY = "phien_dau_tren_HOSE"
KIND_AFTER_SUSPENSION = "sau_tam_ngung"
KIND_AFTER_MISSING = "sau_ngay_thieu_du_lieu"
KIND_EVENT = "ngay_GDKHQ"
KIND_NORMAL = "binh_thuong"

# Nguồn của ref_final (bars_extra.ref_source).
REF_SOURCE_ALT = "alt"  # ref_alt (mặc định)
REF_SOURCE_PRICE = "price"  # ref_price_cafef: trọng tài biên độ, hoặc ref_alt trống (phiên đầu của mã)
REF_SOURCE_NONE = "none"  # ref_price_cafef bị cách ly (phiên đầu trên HOSE) → ref_final NaN
REF_SOURCE_MANUAL = "manual"  # sự kiện ghi tay (config/corporate_actions_manual.csv)
REJECTED_COLUMNS = [
    "date", "ticker", "exchange", "open", "high", "low", "close", "ref_price", "volume", "reason",
]

_FILE_RANGE = re.compile(r"_(\d{8})-(\d{8})\.xlsx$", re.IGNORECASE)
_INDEX_CODE = re.compile(r"_([A-Z0-9]+)_\d{8}-\d{8}\.xlsx$", re.IGNORECASE)
_SIGNS = "+\\-−"  # "+", "-", "−" (dấu trừ Unicode)
# Phần số đứng trước dấu ngoặc: dấu, phần nguyên (có thể có dấu chấm ngăn nghìn), phần thập phân.
_NUMBER = re.compile(rf"^\s*([{_SIGNS}]?)\s*(\d{{1,3}}(?:\.\d{{3}})+|\d+)(?:,(\d+))?\s*(\(.*\))?\s*$")
_PERCENT = re.compile(rf"\(\s*([{_SIGNS}]?)\s*(\d{{1,3}}(?:\.\d{{3}})+|\d+)(?:,(\d+))?\s*%\s*\)")


# ---------------------------------------------------------------------------
# Đọc số dạng Việt Nam
# ---------------------------------------------------------------------------


def _to_float(sign: str, integer: str, decimals: str | None) -> float:
    value = float(integer.replace(".", "") + ("." + decimals if decimals else ""))
    return -value if sign in ("-", "−") else value


def parse_vn_number(text) -> float:
    """Đọc phần số đứng trước dấu ngoặc của chuỗi CafeF.

    Ví dụ: "-0,70 (-0,73%)" → -0.70; "1.103,87 (+0,58%)" → 1103.87; "0 (0,00%)" → 0.0.
    Dấu chấm ngăn nghìn, dấu phẩy thập phân; nhận cả dấu trừ Unicode "−". Sai mẫu → ValueError.
    """
    if not isinstance(text, str):
        raise ValueError(f"Cần chuỗi số dạng CafeF, nhận được {text!r}")
    m = _NUMBER.match(text)
    if m is None:
        raise ValueError(f"Không đọc được số từ chuỗi {text!r}")
    return _to_float(m.group(1), m.group(2), m.group(3))


def parse_vn_percent(text) -> float:
    """Đọc phần trăm trong ngoặc, trả số phần trăm: "1.103,87 (+0,58%)" → 0.58. Sai mẫu → ValueError."""
    if not isinstance(text, str):
        raise ValueError(f"Cần chuỗi dạng CafeF, nhận được {text!r}")
    m = _PERCENT.search(text)
    if m is None:
        raise ValueError(f"Không đọc được phần trăm từ chuỗi {text!r}")
    return _to_float(m.group(1), m.group(2), m.group(3))


def _parse_column(texts: pd.Series, parser, what: str) -> pd.Series:
    """Áp parser lên từng giá trị khác nhau; lỗi thì báo kèm các chuỗi sai (không bỏ qua)."""
    uniq = pd.unique(texts)
    parsed, bad = {}, []
    for t in uniq:
        try:
            parsed[t] = parser(t)
        except ValueError:
            bad.append(t)
    if bad:
        raise DataValidationError(f"Không đọc được cột {what}: {len(bad)} giá trị sai mẫu, ví dụ {bad[:5]}")
    return texts.map(parsed).astype("float64")


# ---------------------------------------------------------------------------
# File và khoảng ngày
# ---------------------------------------------------------------------------


def file_date_range(path) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Khoảng ngày (bao gồm) ghi trong tên file, ví dụ ..._20240101-20241231.xlsx."""
    m = _FILE_RANGE.search(Path(path).name)
    if m is None:
        raise DataValidationError(f"Tên file không có khoảng ngày YYYYMMDD-YYYYMMDD: {Path(path).name}")
    start, end = (pd.Timestamp(m.group(i)) for i in (1, 2))
    if end < start:
        raise DataValidationError(f"Khoảng ngày trong tên file bị ngược: {Path(path).name}")
    return start, end


def check_file_ranges(paths) -> list[Path]:
    """Sắp file theo ngày bắt đầu và kiểm tra các khoảng nối liền: không hở, không chồng.

    Trả danh sách file đã sắp. File sau phải bắt đầu đúng ngày sau ngày kết thúc của file trước.
    """
    paths = [Path(p) for p in paths]
    if not paths:
        raise DataValidationError("Không có file nào để đọc.")
    ranges = sorted((file_date_range(p), p) for p in paths)
    for ((_, prev_end), prev), ((start, _), cur) in zip(ranges, ranges[1:]):
        if start <= prev_end:
            raise DataValidationError(f"Khoảng ngày bị chồng: {prev.name} và {cur.name}")
        if start != prev_end + pd.Timedelta(days=1):
            raise DataValidationError(f"Khoảng ngày bị hở giữa {prev.name} và {cur.name}")
    return [p for _, p in ranges]


def _read_sheet(path: Path, columns: dict) -> pd.DataFrame:
    """Đọc sheet đầu tiên, kiểm tra đủ cột, đổi tên cột, đọc ngày dd/mm/yyyy.

    Kiểm tra mọi ngày nằm trong khoảng ghi ở tên file và không có ô trống.
    """
    df = pd.read_excel(path, sheet_name=0, dtype={"Mã": str, "Ngày": str, "Thay đổi": str})
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise DataValidationError(f"{path.name}: thiếu cột {missing}")
    df = df[list(columns)].rename(columns=columns)
    if df.isna().any().any():
        bad = df[df.isna().any(axis=1)]
        raise DataValidationError(f"{path.name}: có ô trống ở {len(bad)} dòng, ví dụ:\n{bad.head().to_string()}")
    df["date"] = pd.to_datetime(df["date"].str.strip(), format="%d/%m/%Y")
    start, end = file_date_range(path)
    outside = (df["date"] < start) | (df["date"] > end)
    if outside.any():
        raise DataValidationError(
            f"{path.name}: {int(outside.sum())} dòng có ngày ngoài khoảng {start.date()} → {end.date()}"
        )
    return df


def _file_summary(path: Path, df: pd.DataFrame, key: str) -> dict:
    start, end = file_date_range(path)
    return {
        "file": path.name,
        "range_start": start,
        "range_end": end,
        "first_date": df["date"].min(),
        "last_date": df["date"].max(),
        "rows": len(df),
        "sessions": df["date"].nunique(),
        "codes": df[key].nunique(),
    }


def _check_no_duplicates(df: pd.DataFrame, keys: list, what: str) -> None:
    dup = df.duplicated(subset=keys, keep=False)
    if dup.any():
        raise DataValidationError(
            f"{what}: trùng khóa {keys} ở {int(dup.sum())} dòng, ví dụ:\n{df[dup].head().to_string()}"
        )


# ---------------------------------------------------------------------------
# Giá cổ phiếu
# ---------------------------------------------------------------------------


def _round_to_tick(price: float, exchange: str, cfg: dict) -> float:
    """Làm tròn về bước giá gần nhất, nửa bước làm tròn lên (bước giá theo chính mức giá)."""
    t = tick_size(float(price), exchange, cfg)
    return float(math.floor(round(price / t, 9) + 0.5) * t)


def compute_ref_alt(df: pd.DataFrame, cfg: dict | None = None) -> pd.Series:
    """Giá tham chiếu thay thế suy từ giá điều chỉnh của CafeF.

    df cần cột ticker, date, close, close_adj_cafef (đồng), exchange. Với từng mã, theo thứ tự ngày:
    - k = close_adj_cafef / close; hệ số nhảy f(t) = k(t−1) / k(t).
    - Có nhảy nếu |f − 1| > 5/adj(t−1) + 5/adj(t) (sai số làm tròn ±5đ của giá điều chỉnh CafeF):
      ref_alt = close(t−1) × f, làm tròn về bước giá gần nhất.
    - Không nhảy: ref_alt = close(t−1). Phiên đầu của mỗi mã: NaN.
    Trả Series cùng index với df.
    """
    cfg = load_market_config() if cfg is None else cfg
    s = df.sort_values(["ticker", "date"])
    g = s.groupby("ticker", sort=False)
    prev_close = g["close"].shift(1)
    prev_adj = g["close_adj_cafef"].shift(1)
    k = s["close_adj_cafef"] / s["close"]
    factor = (prev_adj / prev_close) / k
    noise = ADJ_ROUNDING_DONG / prev_adj + ADJ_ROUNDING_DONG / s["close_adj_cafef"]
    jump = prev_close.notna() & ((factor - 1).abs() > noise)

    ref_alt = prev_close.copy()
    raw = prev_close[jump] * factor[jump]
    ref_alt[jump] = [_round_to_tick(p, ex, cfg) for p, ex in zip(raw, s.loc[jump, "exchange"])]
    return ref_alt.reindex(df.index)


def _ohl_violations(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Các loại vi phạm ở ô open/high/low: giá ≤ 0 hoặc mâu thuẫn với open/close."""
    zero = (df[["open", "high", "low"]] <= 0).any(axis=1)
    # Dòng có giá ≤ 0 chỉ ghi lý do giá ≤ 0 (so sánh mâu thuẫn với 0 không có ý nghĩa).
    return {
        REASON_ZERO_OHL: zero,
        REASON_LOW: ~zero & (df["low"] > df[["open", "close"]].min(axis=1)),
        REASON_HIGH: ~zero & (df["high"] < df[["open", "close"]].max(axis=1)),
    }


def _join_reasons(reasons: dict[str, pd.Series], index) -> pd.Series:
    """Ghép tên các lý do đúng ở mỗi dòng bằng dấu ";" (chuỗi rỗng nếu không có)."""
    text = pd.Series("", index=index, dtype="str")
    for name, m in reasons.items():
        text[m] = np.where(text[m] == "", name, text[m] + ";" + name)
    return text


def load_exchange_history(path=EXCHANGE_HISTORY_PATH) -> pd.DataFrame:
    """Đọc lịch sử sàn ghi tay (ticker, exchange, start_date, end_date, source).

    Ngày bao gồm; start trống = từ đầu dữ liệu, end trống = đến cuối. Dòng source = "CẦN TRA" là dòng
    chờ: bắt buộc cả hai ngày trống và không dùng để gán sàn; dòng khác phải có ít nhất một ngày.
    Kiểm tra: đủ cột, sàn hợp lệ, end ≥ start, các giai đoạn có ngày của cùng mã không chồng nhau.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != EXCHANGE_HISTORY_COLUMNS:
        raise DataValidationError(f"exchange_history: cột phải là {EXCHANGE_HISTORY_COLUMNS}, có {list(df.columns)}")
    for col in ("ticker", "exchange", "source"):
        df[col] = df[col].str.strip()
        if (df[col] == "").any():
            raise DataValidationError(f"exchange_history: cột {col} có ô trống:\n{df[df[col] == '']}")
    bad = ~df["exchange"].isin(EXCHANGES)
    if bad.any():
        raise DataValidationError(f"exchange_history: sàn phải thuộc {list(EXCHANGES)}:\n{df[bad]}")
    for col in ("start_date", "end_date"):
        text = df[col].str.strip()
        df[col] = pd.to_datetime(text.where(text != ""), format="%Y-%m-%d")
    pending = df["source"] == PENDING_SOURCE
    no_dates = df["start_date"].isna() & df["end_date"].isna()
    if (pending != no_dates).any():
        raise DataValidationError(
            f"exchange_history: dòng không có ngày phải có source '{PENDING_SOURCE}' và ngược lại:\n"
            f"{df[pending != no_dates]}"
        )
    reversed_ = df["end_date"] < df["start_date"]
    if reversed_.any():
        raise DataValidationError(f"exchange_history: end_date trước start_date:\n{df[reversed_]}")

    active = df[~pending].assign(
        _s=lambda d: d["start_date"].fillna(pd.Timestamp.min),
        _e=lambda d: d["end_date"].fillna(pd.Timestamp.max),
    ).sort_values(["ticker", "_s"])
    prev_end = active.groupby("ticker")["_e"].shift(1)
    overlap = prev_end.notna() & (active["_s"] <= prev_end)
    if overlap.any():
        bad_t = active.loc[overlap, "ticker"].unique()
        raise DataValidationError(
            f"exchange_history: giai đoạn chồng nhau:\n{df[df['ticker'].isin(bad_t)]}"
        )
    return df.reset_index(drop=True)


def assign_exchange(df: pd.DataFrame, history: pd.DataFrame | None) -> pd.Series:
    """Sàn của từng dòng (cột ticker, date) theo lịch sử sàn; ngày không thuộc giai đoạn nào là HOSE.

    Dòng chờ (source "CẦN TRA") bị bỏ qua.
    """
    exchange = pd.Series(EXCHANGE, index=df.index, dtype="str")
    if history is None:
        return exchange
    for row in history[history["source"] != PENDING_SOURCE].itertuples(index=False):
        mask = df["ticker"] == row.ticker
        if pd.notna(row.start_date):
            mask &= df["date"] >= row.start_date
        if pd.notna(row.end_date):
            mask &= df["date"] <= row.end_date
        exchange[mask] = row.exchange
    return exchange


def _check_zero_ref_on_first_hose_day(out: pd.DataFrame, zero_ref: pd.Series) -> None:
    """Phiên ref ≤ 0 (CafeF không có giá tham chiếu) phải là phiên đầu của mã trên HOSE."""
    hose = out[out["exchange"] == EXCHANGE].sort_values("date")
    first_hose = hose.index[~hose.duplicated("ticker")]
    bad = zero_ref & ~out.index.isin(first_hose)
    if bad.any():
        raise DataValidationError(
            "Giá CafeF: phiên ref ≤ 0 không phải phiên đầu của mã trên HOSE — có thể mã chuyển sàn "
            f"chưa khai báo trong config/exchange_history.csv:\n"
            f"{out.loc[bad, ['date', 'ticker', 'exchange', 'close']].to_string()}"
        )


def _first_hose_day(out: pd.DataFrame) -> pd.Series:
    """True ở phiên đầu trên HOSE của mã, nếu phiên đó sau ngày đầu của dữ liệu.

    Mã đã trên HOSE từ ngày đầu dữ liệu: không biết ngày lên sàn thật (bị cắt trái) → False.
    """
    hose = out[out["exchange"] == EXCHANGE].sort_values("date")
    first = hose.loc[~hose.duplicated("ticker")]
    first = first[first["date"] > out["date"].min()]
    flag = pd.Series(False, index=out.index)
    flag[first.index] = True
    return flag


# ---------------------------------------------------------------------------
# Giá tham chiếu chuẩn: ref_alt, biên độ làm trọng tài với ref_price_cafef
# ---------------------------------------------------------------------------


def load_missing_sessions(path=MISSING_SESSIONS_PATH) -> pd.DataFrame:
    """Đọc danh sách ngày giao dịch thiếu dữ liệu toàn thị trường (date, reason, source); ngày YYYY-MM-DD.

    Đủ cột, không ô trống, ngày hợp lệ, không trùng ngày; sai → DataValidationError.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != MISSING_SESSIONS_COLUMNS:
        raise DataValidationError(f"missing_sessions: cột phải là {MISSING_SESSIONS_COLUMNS}, có {list(df.columns)}")
    for col in MISSING_SESSIONS_COLUMNS:
        df[col] = df[col].str.strip()
        if (df[col] == "").any():
            raise DataValidationError(f"missing_sessions: cột {col} có ô trống:\n{df[df[col] == '']}")
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    _check_no_duplicates(df, ["date"], "missing_sessions")
    return df.sort_values("date").reset_index(drop=True)


def sessions_after_missing(dates: pd.Series, missing_dates) -> pd.Series:
    """True ở các dòng có ngày là phiên có dữ liệu đầu tiên sau một ngày thiếu dữ liệu toàn thị trường.

    Ngày thiếu mà lại có dòng trong `dates` → DataValidationError (file missing_sessions mâu thuẫn dữ liệu).
    """
    missing = pd.DatetimeIndex(missing_dates).unique()
    calendar = pd.DatetimeIndex(np.sort(dates.unique()))
    present = missing.intersection(calendar)
    if len(present):
        raise DataValidationError(f"missing_sessions: ngày ghi là thiếu nhưng có dữ liệu: {list(present.date)}")
    nxt = [calendar[calendar > d].min() for d in missing if (calendar > d).any()]
    return dates.isin(nxt)


def _ticks(prices: pd.Series, exchanges: pd.Series, cfg: dict) -> pd.Series:
    """Bước giá của từng mức giá (tính trên các cặp (giá, sàn) duy nhất)."""
    return _map_pairs(prices, exchanges, lambda p, ex: tick_size(float(p), ex, cfg)).astype("float64")


def outside_band(bars: pd.DataFrame, ref: pd.Series, cfg: dict, tol_ticks: int = 1) -> pd.Series:
    """True khi close nằm ngoài [sàn − tol bước giá, trần + tol bước giá] tính từ `ref`.

    Trần/sàn theo data.price_limits (biên độ của sàn, làm tròn bước giá). Dòng ref trống hoặc sàn không
    có biên độ trong cấu hình (OTHER) → False.
    """
    out = pd.Series(False, index=bars.index)
    ok = ref.notna() & bars["exchange"].isin(list(cfg["price_limit"]))
    if not ok.any():
        return out
    b, r = bars[ok], ref[ok]
    limits = _map_pairs(r, b["exchange"], lambda p, ex: price_limits(float(p), ex, cfg))
    floor = pd.Series([lim[0] for lim in limits], index=b.index, dtype="float64")
    ceiling = pd.Series([lim[1] for lim in limits], index=b.index, dtype="float64")
    t_up = _ticks(ceiling, b["exchange"], cfg)
    t_down = _ticks(floor, b["exchange"], cfg)
    out[ok] = (b["close"] > ceiling + tol_ticks * t_up) | (b["close"] < floor - tol_ticks * t_down)
    return out


def session_kind(
    bars: pd.DataFrame, ref: pd.Series, first_day: pd.Series, cfg: dict, missing_dates=None
) -> pd.Series:
    """Phân loại từng phiên khi xét biên độ theo giá tham chiếu `ref` (ưu tiên theo thứ tự):

    - KIND_FIRST_DAY: first_day True (biên độ thật ngày đầu trên HOSE khác ±7%);
    - KIND_AFTER_SUSPENSION: phiên trước của mã cách hơn 1 phiên trên lịch chung của `bars`;
    - KIND_AFTER_MISSING: phiên có dữ liệu đầu tiên sau ngày trong `missing_dates` (lịch chung không
      thấy ngày thiếu nên close trước thật ra cách nhiều phiên);
    - KIND_EVENT: |ref − close trước| > 0,5 bước giá của close trước (ngày có sự kiện theo `ref`);
    - KIND_NORMAL: còn lại (kể cả phiên đầu của mã trong dữ liệu, ref trống).
    """
    calendar = pd.DatetimeIndex(np.sort(bars["date"].unique()))
    s = bars.assign(_pos=calendar.get_indexer(bars["date"])).sort_values(["ticker", "date"])
    g = s.groupby("ticker")
    prev_pos = g["_pos"].shift(1).reindex(bars.index)
    prev_close = g["close"].shift(1).reindex(bars.index)
    gap = s["_pos"].reindex(bars.index) - prev_pos

    has_prev = prev_close.notna() & ref.notna()
    tick_prev = pd.Series(np.nan, index=bars.index)
    if has_prev.any():
        tick_prev[has_prev] = _ticks(prev_close[has_prev], bars.loc[has_prev, "exchange"], cfg)
    is_event = has_prev & ((ref - prev_close).abs() > 0.5 * tick_prev)
    after_missing = (
        sessions_after_missing(bars["date"], missing_dates) if missing_dates is not None
        else pd.Series(False, index=bars.index)
    )
    kind = np.select(
        [first_day.astype(bool), prev_close.notna() & (gap > 1), after_missing, is_event],
        [KIND_FIRST_DAY, KIND_AFTER_SUSPENSION, KIND_AFTER_MISSING, KIND_EVENT],
        default=KIND_NORMAL,
    )
    return pd.Series(kind, index=bars.index)


def select_reference(
    bars: pd.DataFrame,
    ref_alt: pd.Series,
    first_day: pd.Series,
    missing_dates=None,
    cfg: dict | None = None,
    tol_ticks: int = 1,
) -> tuple[pd.Series, pd.Series]:
    """Chọn giá tham chiếu chuẩn ref_final; bars.ref_price ở đầu vào là ref_price_cafef (close − thay đổi).

    - Mặc định ref_final = ref_alt (nguồn "alt").
    - Trọng tài: phiên HOSE, session_kind theo ref_alt là KIND_NORMAL hoặc KIND_EVENT (không phải phiên
      đầu trên HOSE, sau tạm ngừng, sau ngày thiếu dữ liệu), close vượt biên độ theo ref_alt (dung sai
      `tol_ticks`) mà KHÔNG vượt theo ref_price_cafef → ref_final = ref_price_cafef ("price").
      Ngày sự kiện theo ref_alt cũng xét: "Giá điều chỉnh" CafeF có lúc đổi tỷ lệ mà không có sự kiện
      thật, hoặc đặt sự kiện lệch ngày. Cả hai cùng vượt → giữ ref_alt.
    - ref_alt trống (phiên đầu của mã trong dữ liệu) → ref_price_cafef ("price").
    - ref_price_cafef trống (bị cách ly ở phiên đầu trên HOSE) → NaN ("none"), không lấy ref_alt.
    Trả (ref_final, ref_source), cùng index với bars. Không sửa đầu vào.
    """
    cfg = load_market_config() if cfg is None else cfg
    ref_cafef = bars["ref_price"]
    final = ref_alt.astype("float64").copy()
    source = pd.Series(REF_SOURCE_ALT, index=bars.index, dtype="object")

    no_alt = ref_alt.isna()
    final[no_alt] = ref_cafef[no_alt]
    source[no_alt] = REF_SOURCE_PRICE

    kind = session_kind(bars, ref_alt, first_day, cfg, missing_dates)
    check = (
        (bars["exchange"] == EXCHANGE) & kind.isin([KIND_NORMAL, KIND_EVENT]) & ref_alt.notna() & ref_cafef.notna()
    )
    switch = check & outside_band(bars, ref_alt, cfg, tol_ticks) & ~outside_band(bars, ref_cafef, cfg, tol_ticks)
    final[switch] = ref_cafef[switch]
    source[switch] = REF_SOURCE_PRICE

    none = ref_cafef.isna()
    final[none] = np.nan
    source[none] = REF_SOURCE_NONE
    return final, source


def load_corporate_actions(path=CORPORATE_ACTIONS_PATH) -> pd.DataFrame:
    """Đọc sự kiện quyền ghi tay (ticker, ex_date, cash_per_share, stock_ratio, ref, source).

    Mỗi dòng cho ĐÚNG MỘT trong hai cách: `ref` (giá tham chiếu ngày GDKHQ, đồng) hoặc cash_per_share
    (cổ tức tiền, đồng/cp) và/hoặc stock_ratio (tỷ lệ cổ phiếu, 0,5 = 2:1); ô trống trong cặp này = 0.
    Kiểm tra: đủ cột, ticker/ex_date/source không trống, ngày YYYY-MM-DD, số ≥ 0, ref > 0, sự kiện tiền/cổ
    phiếu phải khác 0, không trùng (ticker, ex_date). Sai → DataValidationError.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != CORPORATE_ACTIONS_COLUMNS:
        raise DataValidationError(
            f"corporate_actions_manual: cột phải là {CORPORATE_ACTIONS_COLUMNS}, có {list(df.columns)}")
    for col in CORPORATE_ACTIONS_COLUMNS:
        df[col] = df[col].str.strip()
    for col in ("ticker", "ex_date", "source"):
        if (df[col] == "").any():
            raise DataValidationError(f"corporate_actions_manual: cột {col} có ô trống:\n{df[df[col] == '']}")
    df["ex_date"] = pd.to_datetime(df["ex_date"], format="%Y-%m-%d")
    for col in ("cash_per_share", "stock_ratio", "ref"):
        df[col] = pd.to_numeric(df[col].where(df[col] != ""), errors="raise").astype("float64")
        if (df[col] < 0).any():
            raise DataValidationError(f"corporate_actions_manual: {col} âm:\n{df[df[col] < 0]}")
    has_ref = df["ref"].notna()
    has_ratio = df["cash_per_share"].notna() | df["stock_ratio"].notna()
    if (has_ref == has_ratio).any():
        raise DataValidationError(
            "corporate_actions_manual: mỗi dòng ghi ref HOẶC (cash_per_share, stock_ratio), không cả hai, "
            f"không bỏ trống cả hai:\n{df[has_ref == has_ratio]}")
    if (has_ref & (df["ref"] <= 0)).any():
        raise DataValidationError(f"corporate_actions_manual: ref phải > 0:\n{df[has_ref & (df['ref'] <= 0)]}")
    df.loc[has_ratio, ["cash_per_share", "stock_ratio"]] = df.loc[
        has_ratio, ["cash_per_share", "stock_ratio"]].fillna(0.0)  # trong cặp tiền/cổ phiếu: ô trống = không có
    zero = has_ratio & (df["cash_per_share"] == 0) & (df["stock_ratio"] == 0)
    if zero.any():
        raise DataValidationError(f"corporate_actions_manual: sự kiện bằng 0:\n{df[zero]}")
    _check_no_duplicates(df, ["ticker", "ex_date"], "corporate_actions_manual")
    return df.sort_values(["ex_date", "ticker"]).reset_index(drop=True)


def apply_manual_actions(
    bars: pd.DataFrame,
    ref_alt: pd.Series,
    ref_final: pd.Series,
    ref_source: pd.Series,
    actions: pd.DataFrame | None,
    cfg: dict | None = None,
) -> tuple[pd.Series, pd.Series]:
    """Áp sự kiện quyền ghi tay vào ref_final; bars.ref_price ở đầu vào là ref_price_cafef.

    Chỉ dùng khi CẢ HAI nguồn CafeF bỏ sót: ở phiên đó |ref_price_cafef − close trước| và
    |ref_alt − close trước| đều ≤ 0,5 bước giá. Ngược lại (CafeF đã có sự kiện), không có phiên
    (ticker, ex_date), hoặc không có phiên trước → DataValidationError.
    ref = cột ref nếu có, ngược lại (close trước − cash_per_share) / (1 + stock_ratio) làm tròn bước giá.
    Trả (ref_final, ref_source) mới; nguồn "manual". Không sửa đầu vào.
    """
    final, source = ref_final.copy(), ref_source.copy()
    if actions is None or len(actions) == 0:
        return final, source
    cfg = load_market_config() if cfg is None else cfg
    prev_close = bars.sort_values(["ticker", "date"]).groupby("ticker")["close"].shift(1).reindex(bars.index)
    for a in actions.itertuples(index=False):
        hit = bars.index[(bars["ticker"] == a.ticker) & (bars["date"] == a.ex_date)]
        if len(hit) != 1:
            raise DataValidationError(
                f"corporate_actions_manual: không có phiên {a.ticker} ngày {a.ex_date.date()} trong dữ liệu giá.")
        i = hit[0]
        prev, ex = prev_close[i], bars.at[i, "exchange"]
        if pd.isna(prev):
            raise DataValidationError(
                f"corporate_actions_manual: {a.ticker} {a.ex_date.date()} là phiên đầu của mã, không có close trước.")
        half_tick = 0.5 * tick_size(float(prev), ex, cfg)
        cafef, alt = bars.at[i, "ref_price"], ref_alt[i]
        if not (abs(cafef - prev) <= half_tick and abs(alt - prev) <= half_tick):  # NaN → mâu thuẫn
            raise DataValidationError(
                f"corporate_actions_manual: {a.ticker} {a.ex_date.date()} — CafeF đã có sự kiện hoặc thiếu ref "
                f"(close trước {prev:,.0f}, ref_price_cafef {cafef}, ref_alt {alt}); dòng ghi tay chỉ dùng khi "
                "cả hai nguồn bỏ sót. Kiểm tra lại.")
        ref = a.ref if pd.notna(a.ref) else _round_to_tick(
            (prev - a.cash_per_share) / (1.0 + a.stock_ratio), ex, cfg)
        final[i] = ref
        source[i] = REF_SOURCE_MANUAL
    return final, source


def read_cafef_prices(
    paths,
    cfg: dict | None = None,
    exchange_history: pd.DataFrame | None = None,
    missing_sessions: pd.DataFrame | None = None,
    manual_actions: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    """Đọc các file giá CafeF (mỗi file một năm) và trả dict các bảng:

    - bars: đúng schema BARS_SCHEMA, qua validate_bars. Giá thô đơn vị đồng; ref_price = ref_final
      (select_reference); volume = khối lượng KHỚP LỆNH (không cộng thỏa thuận); exchange theo
      exchange_history (load_exchange_history; None = mọi phiên HOSE); sắp (date, ticker).
    - bars_extra: (date, ticker) value_matched (đồng, chỉ khớp lệnh), volume_put, value_put (thỏa thuận),
      close_adj_cafef (giá điều chỉnh CafeF, đồng), ref_price_cafef (close − thay đổi, NaN nếu bị cách
      ly), ref_alt (xem compute_ref_alt), ref_source (nguồn của ref_final: alt / price / none / manual),
      is_first_hose_day (phiên đầu trên HOSE, sau ngày đầu dữ liệu).
      missing_sessions (load_missing_sessions; None = không có ngày thiếu) dùng cho trọng tài biên độ;
      manual_actions (load_corporate_actions; None = không có) áp sau trọng tài (apply_manual_actions).
    - bars_rejected: các dòng có ô bị cách ly (giá trị gốc, đồng) và lý do.
    - files: tóm tắt từng file (khoảng ngày theo tên, ngày đầu/cuối thực tế, số dòng, phiên, mã).
    """
    cfg = load_market_config() if cfg is None else cfg
    frames, summaries = [], []
    for path in check_file_ranges(paths):
        df = _read_sheet(path, PRICE_COLUMNS)
        frames.append(df)
        summaries.append(_file_summary(path, df, "ticker"))
    raw = pd.concat(frames, ignore_index=True)
    raw["ticker"] = raw["ticker"].str.strip()
    _check_no_duplicates(raw, ["ticker", "date"], "Giá CafeF")
    raw = raw.sort_values(["date", "ticker"]).reset_index(drop=True)

    change = _parse_column(raw["change_text"], parse_vn_number, "'Thay đổi'")
    out = pd.DataFrame({"date": raw["date"], "ticker": raw["ticker"].astype("str")})
    for col in ("open", "high", "low", "close"):
        out[col] = np.round(raw[col].astype("float64") * PRICE_UNIT)
    out["ref_price"] = out["close"] - np.round(change * PRICE_UNIT)
    out["volume"] = raw["volume"].astype("int64")

    if not (out["close"] > 0).all():
        bad = ~(out["close"] > 0)
        raise DataValidationError(f"Giá CafeF: close ≤ 0 ở {int(bad.sum())} dòng:\n{out[bad].head()}")
    adj = np.round(raw["close_adj_cafef"].astype("float64") * PRICE_UNIT)
    if not (adj > 0).all():
        raise DataValidationError(f"Giá CafeF: 'Giá điều chỉnh' ≤ 0 ở {int((adj <= 0).sum())} dòng.")

    zero_ref = out["ref_price"] <= 0
    out["exchange"] = assign_exchange(out, exchange_history)
    _check_zero_ref_on_first_hose_day(out, zero_ref)
    reasons = {**_ohl_violations(out), REASON_REF: zero_ref}
    reason = _join_reasons(reasons, out.index)
    mask = reason != ""
    rejected = out.loc[mask, REJECTED_COLUMNS[:-1]].copy()
    rejected["reason"] = reason[mask]
    bad_ohl = reasons[REASON_ZERO_OHL] | reasons[REASON_LOW] | reasons[REASON_HIGH]
    out.loc[bad_ohl, ["open", "high", "low"]] = np.nan
    out.loc[zero_ref, "ref_price"] = np.nan

    extra = pd.DataFrame({
        "date": out["date"],
        "ticker": out["ticker"],
        "value_matched": np.round(raw["value_matched"].astype("float64") * VALUE_UNIT),
        "volume_put": raw["volume_put"].astype("int64"),
        "value_put": np.round(raw["value_put"].astype("float64") * VALUE_UNIT),
        "close_adj_cafef": adj,
    })
    extra["ref_alt"] = compute_ref_alt(
        extra[["ticker", "date", "close_adj_cafef"]].assign(close=out["close"], exchange=out["exchange"]),
        cfg,
    )
    extra["is_first_hose_day"] = _first_hose_day(out)
    extra["ref_price_cafef"] = out["ref_price"]
    missing_dates = None if missing_sessions is None else missing_sessions["date"]
    ref_final, ref_source = select_reference(out, extra["ref_alt"], extra["is_first_hose_day"], missing_dates, cfg)
    out["ref_price"], extra["ref_source"] = apply_manual_actions(
        out, extra["ref_alt"], ref_final, ref_source, manual_actions, cfg
    )

    bars = out[list(BARS_SCHEMA)].reset_index(drop=True)
    validate_bars(bars)
    return {
        "bars": bars,
        "bars_extra": extra[BARS_EXTRA_COLUMNS].reset_index(drop=True),
        "bars_rejected": rejected[REJECTED_COLUMNS].reset_index(drop=True),
        "files": pd.DataFrame(summaries),
    }


def build_listings(bars: pd.DataFrame) -> pd.DataFrame:
    """Bảng listings trên HOSE suy từ phiên đầu / phiên cuối có giá trên HOSE của từng mã.

    list_date = phiên đầu trên HOSE (mã chuyển sàn: bỏ qua các phiên OTHER trước đó).
    delist_date = phiên cuối có giá nếu trước ngày cuối của toàn bộ dữ liệu, ngược lại NaT (còn niêm yết).
    Giới hạn: mã niêm yết trước ngày đầu dữ liệu có list_date = ngày đầu dữ liệu (bị cắt trái);
    mã chuyển từ HOSE sang sàn khác hiện như hủy niêm yết.
    """
    last_data_date = bars["date"].max()
    no_hose = sorted(set(bars["ticker"]) - set(bars.loc[bars["exchange"] == EXCHANGE, "ticker"]))
    if no_hose:
        raise DataValidationError(f"Mã không có phiên nào trên HOSE: {no_hose}")
    g = bars[bars["exchange"] == EXCHANGE].groupby("ticker")
    out = pd.DataFrame({
        "ticker": g["date"].min().index.astype("str"),
        "exchange": EXCHANGE,
        "list_date": g["date"].min().to_numpy(),
        "delist_date": g["date"].max().to_numpy(),
    })
    out["exchange"] = out["exchange"].astype("str")
    out.loc[out["delist_date"] == last_data_date, "delist_date"] = pd.NaT
    validate_listings(out)
    return out


# ---------------------------------------------------------------------------
# Chỉ số
# ---------------------------------------------------------------------------


def _index_code_from_name(path: Path) -> str:
    m = _INDEX_CODE.search(path.name)
    if m is None:
        raise DataValidationError(f"Tên file chỉ số không có mã chỉ số: {path.name}")
    return m.group(1).upper()


def load_index_quarantine(path=INDEX_QUARANTINE_PATH) -> pd.DataFrame:
    """Đọc danh sách ô chỉ số cách ly thủ công (index, date, reason, source); ngày YYYY-MM-DD."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != INDEX_QUARANTINE_COLUMNS:
        raise DataValidationError(f"index_quarantine: cột phải là {INDEX_QUARANTINE_COLUMNS}, có {list(df.columns)}")
    for col in INDEX_QUARANTINE_COLUMNS:
        df[col] = df[col].str.strip()
        if (df[col] == "").any():
            raise DataValidationError(f"index_quarantine: cột {col} có ô trống:\n{df[df[col] == '']}")
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    _check_no_duplicates(df, ["index", "date"], "index_quarantine")
    return df


def read_cafef_index_long(paths, quarantine: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    """Đọc các file chỉ số CafeF, trả dict:

    - index_long: date, index (VN30 / VNINDEX), close (điểm, lấy từ phần trước dấu ngoặc của cột
      "Thay đổi"), change_text (chuỗi gốc, để kiểm tra % trong báo cáo). Sắp (index, date).
    - index_rejected: ô bị cách ly (close đặt NaN trong index_long; điểm gốc, chuỗi gốc, lý do ghi ở đây,
      không sửa số): CafeF ghi điểm "0,00" (thiếu số liệu), và các ô trong `quarantine`
      (load_index_quarantine). Dòng quarantine không khớp dữ liệu nào → raise.
    - files: tóm tắt từng file.
    Các cột lệnh mua/bán bị bỏ qua. Khoảng ngày theo tên file kiểm tra riêng cho từng chỉ số.
    """
    by_code: dict[str, list[Path]] = {}
    for p in map(Path, paths):
        by_code.setdefault(_index_code_from_name(p), []).append(p)
    unknown = sorted(set(by_code) - set(INDEX_NAMES))
    if unknown:
        raise DataValidationError(f"Mã chỉ số không hỗ trợ: {unknown}. Hỗ trợ: {list(INDEX_NAMES)}")

    frames, summaries = [], []
    for code, files in sorted(by_code.items()):
        for path in check_file_ranges(files):
            df = _read_sheet(path, INDEX_COLUMNS)
            df["code"] = df["code"].str.strip().str.upper()
            if (df["code"] != code).any():
                raise DataValidationError(f"{path.name}: cột Mã khác {code}: {sorted(df['code'].unique())}")
            frames.append(df)
            summaries.append(_file_summary(path, df, "code"))
    raw = pd.concat(frames, ignore_index=True)
    _check_no_duplicates(raw, ["code", "date"], "Chỉ số CafeF")

    out = pd.DataFrame({
        "date": raw["date"],
        "index": raw["code"].map(INDEX_NAMES).astype("str"),
        "close": _parse_column(raw["change_text"], parse_vn_number, "'Thay đổi' (điểm chỉ số)"),
        "change_text": raw["change_text"].astype("str"),
    })
    zero = out["close"] <= 0
    rejected = out.loc[zero, ["date", "index", "close", "change_text"]].assign(
        reason="diem_chi_so<=0 (thiếu số liệu)", source="tự động")
    if quarantine is not None and len(quarantine):
        keys = out.set_index(["index", "date"]).index
        q_keys = quarantine.set_index(["index", "date"]).index
        missing = q_keys.difference(keys)
        if len(missing):
            raise DataValidationError(f"index_quarantine: ô không có trong dữ liệu chỉ số: {list(missing)}")
        hit = keys.isin(q_keys)
        manual = out.loc[hit, ["date", "index", "close", "change_text"]].merge(
            quarantine, on=["index", "date"], how="left")
        rejected = pd.concat([rejected, manual], ignore_index=True)
        zero = zero | hit
    out.loc[zero, "close"] = np.nan
    out = out.sort_values(["index", "date"]).reset_index(drop=True)
    rejected = rejected.sort_values(["index", "date"]).reset_index(drop=True)
    return {"index_long": out, "index_rejected": rejected, "files": pd.DataFrame(summaries)}


def index_wide(index_long: pd.DataFrame) -> pd.DataFrame:
    """Bảng rộng ngày × chỉ số (điểm đóng cửa). Ngày chỉ số không có giá là NaN, không ffill."""
    wide = index_long.pivot(index="date", columns="index", values="close").sort_index()
    wide.index.name = "date"
    wide.columns.name = None
    return wide[[c for c in INDEX_NAMES.values() if c in wide.columns]]


def read_cafef_index(paths) -> pd.DataFrame:
    """Đọc các file chỉ số CafeF → bảng ngày × {VN30, VNINDEX}. Chỉ số GIÁ, không gồm cổ tức."""
    return index_wide(read_cafef_index_long(paths)["index_long"])


# ---------------------------------------------------------------------------
# Rổ chỉ số và lưu / đọc bảng đã xử lý
# ---------------------------------------------------------------------------


def load_index_membership(path) -> pd.DataFrame:
    """Đọc file rổ chỉ số (ticker, index, start_date, end_date; end_date trống = còn trong rổ)."""
    df = pd.read_csv(path, dtype={"ticker": str, "index": str})
    for col in ("start_date", "end_date"):
        df[col] = pd.to_datetime(df[col], format="%Y-%m-%d")
    df = df[list(INDEX_MEMBERSHIP_SCHEMA)]
    validate_index_membership(df)
    return df


def save_processed(tables: dict[str, pd.DataFrame], out_dir=PROCESSED_DIR) -> list[Path]:
    """Lưu mỗi bảng thành out_dir/<tên>.parquet (giữ index). Trả danh sách file đã ghi."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, df in tables.items():
        path = out_dir / f"{name}.parquet"
        df.to_parquet(path)
        written.append(path)
    return written


def load_processed(names, in_dir=PROCESSED_DIR) -> dict[str, pd.DataFrame]:
    """Đọc lại các bảng đã lưu bằng save_processed."""
    in_dir = Path(in_dir)
    return {name: pd.read_parquet(in_dir / f"{name}.parquet") for name in names}
