"""Bộ dữ liệu thị trường giả lập theo định dạng chuẩn của src/data.py.

Dùng để phát triển và kiểm thử các tầng sau khi chưa có nguồn dữ liệu thật.
Giá sinh ra là giá THÔ, tuân thủ biên độ và bước giá trong config/market.yaml.

Các tình huống được cài sẵn ở phiên và mã cố định (không phụ thuộc seed).
Seed chỉ ảnh hưởng đường giá, khối lượng và các phiên không có giao dịch của SYNH.
"""

import math

import numpy as np
import pandas as pd

from src.config import load_market_config, tick_size
from src.data import (
    BARS_SCHEMA,
    CORPORATE_ACTIONS_SCHEMA,
    INDEX_MEMBERSHIP_SCHEMA,
    LISTINGS_SCHEMA,
)

N_SESSIONS = 750
START_DATE = "2021-01-04"
HOLIDAY = pd.Timestamp("2021-09-02")  # ngày nghỉ lễ chung (thứ Năm)

# Vị trí phiên (chỉ số trong lịch giao dịch) của từng tình huống.
STOCK_DIVIDEND_SESSION = 200
STOCK_DIVIDEND_RATIO = 0.30
CASH_DIVIDEND_SESSION = 300
CASH_DIVIDEND_AMOUNT = 2_000
SUSPENSION_START = 400
SUSPENSION_LENGTH = 20
DECLINE_START = 350
DELIST_LAST_SESSION = 449  # phiên giao dịch cuối cùng của SYND
INDEX_CHANGE_SESSION = 375  # SYNE vào rổ, SYNF ra khỏi rổ từ phiên này
LIMIT_DOWN_START = 500
LIMIT_DOWN_LENGTH = 3
ILLIQUID_ZERO_SHARE = 0.30

# Mã giả (4 chữ cái để không trùng mã thật): sàn, giá khởi tạo, drift và độ lệch chuẩn ngày.
_TICKERS = {
    "SYNA": ("HOSE", 30_000, 0.0003, 0.020),
    "SYNB": ("HOSE", 40_000, 0.0003, 0.018),
    "SYNC": ("HOSE", 25_000, 0.0002, 0.020),
    "SYND": ("HOSE", 30_000, 0.0000, 0.020),
    "SYNE": ("HOSE", 18_000, 0.0006, 0.020),
    "SYNF": ("HOSE", 22_000, -0.0002, 0.020),
    "SYNG": ("HOSE", 15_000, 0.0002, 0.022),
    "SYNH": ("HOSE", 12_000, 0.0001, 0.015),
    "SYNI": ("HOSE", 8_000, 0.0003, 0.022),
    "SYNJ": ("HOSE", 65_000, 0.0003, 0.016),
    "SYNK": ("HOSE", 9_500, 0.0002, 0.020),
    "SYNL": ("HNX", 25_000, 0.0002, 0.025),
    "SYNM": ("UPCOM", 15_000, 0.0001, 0.030),
}
_DECLINE_DRIFT = -0.020  # drift ngày của SYND trong giai đoạn giảm mạnh


def _snap(price: float, exchange: str, cfg: dict, mode: str) -> int:
    """Làm tròn giá về bước giá: mode = "nearest" | "down" | "up"."""
    tick = tick_size(float(price), exchange, cfg)
    q = round(price / tick, 9)  # khử sai số dấu phẩy động, ví dụ 9300.000000000001
    if mode == "down":
        n = math.floor(q)
    elif mode == "up":
        n = math.ceil(q)
    elif mode == "nearest":
        n = math.floor(q + 0.5)
    else:
        raise ValueError(f"mode không hợp lệ: {mode!r}")
    return int(n * tick)


def price_limits(ref_price: float, exchange: str, cfg: dict) -> tuple[int, int]:
    """Trả (giá sàn, giá trần) từ giá tham chiếu: trần làm tròn xuống, sàn làm tròn lên."""
    limit = cfg["price_limit"][exchange]
    ceiling = _snap(ref_price * (1 + limit), exchange, cfg, "down")
    floor = _snap(ref_price * (1 - limit), exchange, cfg, "up")
    return floor, ceiling


def _trading_calendar() -> pd.DatetimeIndex:
    days = pd.bdate_range(START_DATE, periods=N_SESSIONS + 10)
    days = days[days != HOLIDAY]
    return pd.DatetimeIndex(days[:N_SESSIONS])


def _simulate_ticker(ticker, exchange, init_price, mu, sigma, dates, cfg, rng):
    """Sinh các dòng bars cho một mã, đi từng phiên để ref = close phiên trước."""
    n = len(dates)
    active = np.ones(n, dtype=bool)
    if ticker == "SYNC":
        active[SUSPENSION_START : SUSPENSION_START + SUSPENSION_LENGTH] = False
    if ticker == "SYND":
        active[DELIST_LAST_SESSION + 1 :] = False

    zero_volume = np.zeros(n, dtype=bool)
    if ticker == "SYNH":
        n_zero = round(ILLIQUID_ZERO_SHARE * n)
        zero_volume[rng.choice(np.arange(1, n), size=n_zero, replace=False)] = True

    limit_down = set(range(LIMIT_DOWN_START, LIMIT_DOWN_START + LIMIT_DOWN_LENGTH))
    floor_locked = LIMIT_DOWN_START + 1  # phiên giữa: sàn trắng bên mua

    rows = []
    prev_close = None
    for i in range(n):
        if not active[i]:
            continue
        # Giá tham chiếu: close của phiên có giao dịch gần nhất (kể cả sau tạm ngừng, ngày lễ).
        if prev_close is None:
            ref = _snap(init_price, exchange, cfg, "nearest")
        elif ticker == "SYNA" and i == STOCK_DIVIDEND_SESSION:
            ref = _snap(prev_close / (1 + STOCK_DIVIDEND_RATIO), exchange, cfg, "nearest")
        elif ticker == "SYNB" and i == CASH_DIVIDEND_SESSION:
            ref = _snap(prev_close - CASH_DIVIDEND_AMOUNT, exchange, cfg, "nearest")
        else:
            ref = prev_close
        floor, ceiling = price_limits(ref, exchange, cfg)

        drift = mu
        if ticker == "SYND" and DECLINE_START <= i <= DELIST_LAST_SESSION:
            drift = _DECLINE_DRIFT

        # Luôn rút đủ số ngẫu nhiên mỗi phiên để chuỗi ngẫu nhiên ổn định giữa các tình huống.
        r_close, r_open = rng.normal(drift, sigma), rng.normal(0.0, sigma / 2)
        r_high, r_low = abs(rng.normal(0.0, sigma / 2)), abs(rng.normal(0.0, sigma / 2))
        lots = int(rng.integers(10, 5_000))

        if ticker == "SYNH" and zero_volume[i]:
            o = h = lo = c = ref
            volume = 0
        elif ticker == "SYNG" and i == floor_locked:
            o = h = lo = c = floor
            volume = lots * cfg["lot_size"]
        else:
            c = min(max(_snap(ref * (1 + r_close), exchange, cfg, "nearest"), floor), ceiling)
            if ticker == "SYNG" and i in limit_down:
                c = floor
            o = min(max(_snap(ref * (1 + r_open), exchange, cfg, "nearest"), floor), ceiling)
            h = min(_snap(max(o, c) * (1 + r_high), exchange, cfg, "up"), ceiling)
            lo = max(_snap(min(o, c) * (1 - r_low), exchange, cfg, "down"), floor)
            if ticker == "SYNG" and i in limit_down:
                lo = floor
            volume = lots * cfg["lot_size"]

        rows.append((dates[i], ticker, exchange, o, h, lo, c, ref, volume))
        prev_close = c
    return rows


def make_synthetic_market(seed: int, config: dict | None = None) -> dict[str, pd.DataFrame]:
    """Sinh thị trường giả lập 13 mã trong 750 phiên.

    Trả dict gồm: bars, corporate_actions, listings, index_membership (định dạng chuẩn
    của src/data.py) và scenarios (mô tả từng tình huống được cài sẵn).
    """
    cfg = load_market_config() if config is None else config
    rng = np.random.default_rng(seed)
    dates = _trading_calendar()

    rows = []
    for ticker, (exchange, init_price, mu, sigma) in _TICKERS.items():
        rows.extend(_simulate_ticker(ticker, exchange, init_price, mu, sigma, dates, cfg, rng))
    bars = pd.DataFrame(rows, columns=list(BARS_SCHEMA))
    for col in ("open", "high", "low", "close", "ref_price"):
        bars[col] = bars[col].astype("float64")
    bars["volume"] = bars["volume"].astype("int64")
    bars = bars.sort_values(["date", "ticker"]).reset_index(drop=True)

    corporate_actions = pd.DataFrame(
        [
            (dates[STOCK_DIVIDEND_SESSION], "SYNA", "stock_dividend", STOCK_DIVIDEND_RATIO),
            (dates[CASH_DIVIDEND_SESSION], "SYNB", "cash_dividend", float(CASH_DIVIDEND_AMOUNT)),
        ],
        columns=list(CORPORATE_ACTIONS_SCHEMA),
    )

    delist = {"SYND": dates[DELIST_LAST_SESSION]}
    listings = pd.DataFrame(
        [(t, ex, dates[0], delist.get(t, pd.NaT)) for t, (ex, *_rest) in _TICKERS.items()],
        columns=list(LISTINGS_SCHEMA),
    )

    membership_rows = []
    for t, (ex, *_rest) in _TICKERS.items():
        if ex != "HOSE":
            continue  # VN100 chỉ gồm cổ phiếu HOSE
        start, end = dates[0], pd.NaT
        if t == "SYNE":
            start = dates[INDEX_CHANGE_SESSION]
        elif t == "SYNF":
            end = dates[INDEX_CHANGE_SESSION - 1]
        elif t == "SYND":
            end = dates[DELIST_LAST_SESSION]
        membership_rows.append((t, "VN100", start, end))
    index_membership = pd.DataFrame(membership_rows, columns=list(INDEX_MEMBERSHIP_SCHEMA))

    for df in (corporate_actions, listings, index_membership):
        for col in df.columns:
            if col.endswith("date"):
                df[col] = pd.to_datetime(df[col])

    susp_end = SUSPENSION_START + SUSPENSION_LENGTH - 1
    ld_end = LIMIT_DOWN_START + LIMIT_DOWN_LENGTH - 1
    scenarios = pd.DataFrame(
        [
            ("SYNA", "stock_dividend", dates[STOCK_DIVIDEND_SESSION], dates[STOCK_DIVIDEND_SESSION],
             "Cổ tức cổ phiếu 30%: giá tham chiếu ngày GDKHQ = close trước / 1,3 (làm tròn bước giá)."),
            ("SYNB", "cash_dividend", dates[CASH_DIVIDEND_SESSION], dates[CASH_DIVIDEND_SESSION],
             "Cổ tức tiền mặt 2.000đ/cp: giá tham chiếu ngày GDKHQ = close trước − 2.000."),
            ("SYNC", "suspension", dates[SUSPENSION_START], dates[susp_end],
             "Tạm ngừng giao dịch 20 phiên liên tiếp: không có dòng bars; ref phiên quay lại = close trước khi ngừng."),
            ("SYND", "delisting", dates[DECLINE_START], dates[DELIST_LAST_SESSION],
             "Giảm mạnh (drift âm) rồi hủy niêm yết; end_date là phiên giao dịch cuối, đồng thời ra khỏi VN100."),
            ("SYNE", "index_add", dates[INDEX_CHANGE_SESSION], dates[INDEX_CHANGE_SESSION],
             "Được đưa vào rổ VN100 từ ngày này."),
            ("SYNF", "index_remove", dates[INDEX_CHANGE_SESSION], dates[INDEX_CHANGE_SESSION],
             "Bị loại khỏi rổ VN100 từ ngày này, vẫn niêm yết và giao dịch bình thường."),
            ("SYNG", "limit_down_streak", dates[LIMIT_DOWN_START], dates[ld_end],
             "3 phiên giảm sàn liên tiếp: close = low = giá sàn."),
            ("SYNG", "floor_locked", dates[LIMIT_DOWN_START + 1], dates[LIMIT_DOWN_START + 1],
             "Sàn trắng bên mua: open = high = low = close = giá sàn."),
            ("SYNH", "illiquid", dates[0], dates[-1],
             "Kém thanh khoản: khoảng 30% số phiên volume = 0, open = high = low = close = ref_price."),
            ("ALL", "market_holiday", HOLIDAY, HOLIDAY,
             "Ngày nghỉ lễ chung: không mã nào có dòng bars."),
        ],
        columns=["ticker", "scenario", "start_date", "end_date", "description"],
    )

    return {
        "bars": bars,
        "corporate_actions": corporate_actions,
        "listings": listings,
        "index_membership": index_membership,
        "scenarios": scenarios,
    }
