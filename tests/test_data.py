"""Kiểm tra src/data.py (định dạng chuẩn, validate_*) và src/synthetic.py (dữ liệu giả lập)."""

import math

import numpy as np
import pandas as pd
import pytest

from src.config import load_market_config, tick_size
from src.data import (
    DataValidationError,
    validate_bars,
    validate_corporate_actions,
    validate_index_membership,
    validate_listings,
)
from src.synthetic import make_synthetic_market

SEED = 42


@pytest.fixture(scope="module")
def cfg():
    return load_market_config()


@pytest.fixture(scope="module")
def market(cfg):
    return make_synthetic_market(SEED, cfg)


@pytest.fixture(scope="module")
def scen(market):
    """Tra cứu tình huống theo tên: trả (start_date, end_date)."""
    s = market["scenarios"].set_index("scenario")
    return lambda name: (s.loc[name, "start_date"], s.loc[name, "end_date"])


def _ticker_bars(market, ticker):
    b = market["bars"]
    return b[b["ticker"] == ticker].set_index("date").sort_index()


def _limits(ref, exchange, cfg):
    """Tính độc lập (sàn, trần) để đối chiếu: trần làm tròn xuống, sàn làm tròn lên."""
    lim = cfg["price_limit"][exchange]
    up, down = ref * (1 + lim), ref * (1 - lim)
    t_up, t_down = tick_size(up, exchange, cfg), tick_size(down, exchange, cfg)
    ceiling = math.floor(round(up / t_up, 9)) * t_up
    floor = math.ceil(round(down / t_down, 9)) * t_down
    return floor, ceiling


# ---------------------------------------------------------------------------
# Dữ liệu giả lập
# ---------------------------------------------------------------------------


def test_synthetic_passes_all_validators(market):
    validate_bars(market["bars"])
    validate_corporate_actions(market["corporate_actions"])
    validate_listings(market["listings"])
    validate_index_membership(market["index_membership"])


def test_synthetic_is_deterministic(cfg, market):
    again = make_synthetic_market(SEED, cfg)
    for key in market:
        pd.testing.assert_frame_equal(market[key], again[key])
    other = make_synthetic_market(SEED + 1, cfg)
    assert not np.array_equal(other["bars"]["close"].to_numpy(), market["bars"]["close"].to_numpy())


def test_synthetic_shape(market):
    bars = market["bars"]
    dates = bars["date"].drop_duplicates()
    assert len(dates) == 750
    assert bars["date"].is_monotonic_increasing
    assert bars["ticker"].nunique() == 13
    assert sorted(bars["ticker"].unique()) == [f"SYN{c}" for c in "ABCDEFGHIJKLM"]
    assert len(market["listings"]) == 13
    assert len(market["scenarios"]) == 10
    assert set(market["scenarios"]["scenario"]) == {
        "stock_dividend", "cash_dividend", "suspension", "delisting", "index_add",
        "index_remove", "limit_down_streak", "floor_locked", "illiquid", "market_holiday",
    }


def test_market_holiday(market, scen):
    holiday, _ = scen("market_holiday")
    dates = pd.DatetimeIndex(market["bars"]["date"].drop_duplicates())
    assert holiday.dayofweek < 5  # là ngày trong tuần, không phải cuối tuần
    assert holiday not in dates
    assert dates.min() < holiday < dates.max()


def test_prices_respect_tick_and_limits(market, cfg):
    bars = market["bars"]
    for row in bars.itertuples(index=False):
        for p in (row.open, row.high, row.low, row.close, row.ref_price):
            assert p % tick_size(p, row.exchange, cfg) == 0, row
        floor, ceiling = _limits(row.ref_price, row.exchange, cfg)
        assert floor <= row.low <= row.high <= ceiling, row
        assert row.volume % cfg["lot_size"] == 0, row


def test_ref_price_is_previous_close(market):
    """Ngoài ngày GDKHQ, ref = close của phiên có giao dịch gần nhất."""
    ex = market["corporate_actions"][["ex_date", "ticker"]]
    bars = market["bars"].sort_values(["ticker", "date"])
    prev_close = bars.groupby("ticker")["close"].shift(1)
    is_ex = bars.set_index(["date", "ticker"]).index.isin(ex.set_index(["ex_date", "ticker"]).index)
    mask = prev_close.notna() & ~is_ex
    assert (bars.loc[mask, "ref_price"] == prev_close[mask]).all()


def test_stock_dividend(market, scen, cfg):
    ex_date, _ = scen("stock_dividend")
    b = _ticker_bars(market, "SYNA")
    prev_close = b.loc[b.index < ex_date, "close"].iloc[-1]
    ref = b.loc[ex_date, "ref_price"]
    assert abs(ref - prev_close / 1.3) < tick_size(ref, "HOSE", cfg)
    ca = market["corporate_actions"].set_index("ticker").loc["SYNA"]
    assert ca["action"] == "stock_dividend" and ca["value"] == pytest.approx(0.30)
    assert ca["ex_date"] == ex_date


def test_cash_dividend(market, scen):
    ex_date, _ = scen("cash_dividend")
    b = _ticker_bars(market, "SYNB")
    prev_close = b.loc[b.index < ex_date, "close"].iloc[-1]
    assert b.loc[ex_date, "ref_price"] == prev_close - 2_000
    ca = market["corporate_actions"].set_index("ticker").loc["SYNB"]
    assert ca["action"] == "cash_dividend" and ca["value"] == 2_000


def test_suspension(market, scen):
    start, end = scen("suspension")
    all_dates = pd.DatetimeIndex(market["bars"]["date"].drop_duplicates())
    b = _ticker_bars(market, "SYNC")
    missing = all_dates.difference(b.index)
    assert len(missing) == 20
    # 20 phiên thiếu phải liên tiếp trong lịch giao dịch
    pos = all_dates.get_indexer(missing)
    assert (np.diff(pos) == 1).all()
    assert missing.min() == start and missing.max() == end
    last_before = b.loc[b.index < start, "close"].iloc[-1]
    first_after = b.loc[b.index > end].iloc[0]
    assert first_after["ref_price"] == last_before


def test_delisting(market, scen):
    decline_start, last_day = scen("delisting")
    b = _ticker_bars(market, "SYND")
    listing = market["listings"].set_index("ticker").loc["SYND"]
    assert listing["delist_date"] == last_day
    assert b.index.max() == last_day
    assert b.loc[last_day, "close"] < 0.4 * b.loc[decline_start, "close"]
    membership = market["index_membership"].set_index("ticker").loc["SYND"]
    assert membership["end_date"] == last_day
    # Các mã khác còn niêm yết
    assert market["listings"]["delist_date"].notna().sum() == 1


def test_index_add_and_remove(market, scen):
    m = market["index_membership"].set_index("ticker")
    add_date, _ = scen("index_add")
    remove_date, _ = scen("index_remove")
    assert m.loc["SYNE", "start_date"] == add_date and pd.isna(m.loc["SYNE", "end_date"])
    assert m.loc["SYNF", "end_date"] < remove_date
    all_dates = pd.DatetimeIndex(market["bars"]["date"].drop_duplicates())
    # end_date (bao gồm) là phiên ngay trước ngày ra rổ
    assert m.loc["SYNF", "end_date"] == all_dates[all_dates < remove_date].max()
    f = _ticker_bars(market, "SYNF")
    assert f.index.max() == all_dates.max()  # vẫn giao dịch đến hết kỳ
    assert pd.isna(market["listings"].set_index("ticker").loc["SYNF", "delist_date"])
    # VN100 chỉ gồm mã HOSE
    assert set(m.index) == {f"SYN{c}" for c in "ABCDEFGHIJK"}


def test_limit_down_streak(market, scen, cfg):
    start, end = scen("limit_down_streak")
    b = _ticker_bars(market, "SYNG").loc[start:end]
    assert len(b) == 3
    for _, row in b.iterrows():
        floor, _ = _limits(row["ref_price"], "HOSE", cfg)
        assert row["close"] == floor and row["low"] == floor


def test_floor_locked_session(market, scen, cfg):
    day, _ = scen("floor_locked")
    streak_start, streak_end = scen("limit_down_streak")
    assert streak_start <= day <= streak_end
    row = _ticker_bars(market, "SYNG").loc[day]
    floor, _ = _limits(row["ref_price"], "HOSE", cfg)
    assert row["open"] == row["high"] == row["low"] == row["close"] == floor


def test_illiquid_ticker(market):
    b = _ticker_bars(market, "SYNH")
    assert len(b) == 750
    zero = b[b["volume"] == 0]
    assert 0.25 <= len(zero) / len(b) <= 0.35
    for col in ("open", "high", "low", "close"):
        assert (zero[col] == zero["ref_price"]).all()
    # Chỉ SYNH có phiên volume = 0
    others = market["bars"][market["bars"]["ticker"] != "SYNH"]
    assert (others["volume"] > 0).all()
    assert pd.isna(market["index_membership"].set_index("ticker").loc["SYNH", "end_date"])


# ---------------------------------------------------------------------------
# validate_* phải báo lỗi với dữ liệu sai
# ---------------------------------------------------------------------------


def _drop_first_col(df):
    return df.drop(columns=df.columns[0])


def _add_extra_col(df):
    return df.assign(extra=1)


def _duplicate_first_row(df):
    return pd.concat([df, df.iloc[[0]]], ignore_index=True)


def _set(col, value):
    def mutate(df):
        df = df.copy()
        df.loc[df.index[0], col] = value
        return df
    return mutate


def _dates_as_text(col):
    def mutate(df):
        return df.assign(**{col: df[col].dt.strftime("%Y-%m-%d")})
    return mutate


def _end_before_start(start, end):
    def mutate(df):
        df = df.copy()
        df.loc[df.index[0], end] = df.loc[df.index[0], start] - pd.Timedelta(days=1)
        return df
    return mutate


def _date_with_time(col):
    def mutate(df):
        df = df.copy()
        df.loc[df.index[0], col] = df.loc[df.index[0], col] + pd.Timedelta(hours=9)
        return df
    return mutate


def _membership_overlap(df):
    row = df[df["ticker"] == "SYNA"].copy()
    row["start_date"] = row["start_date"] + pd.Timedelta(days=30)
    return pd.concat([df, row], ignore_index=True)


BAD_CASES = {
    "bars": [
        ("missing_column", _drop_first_col),
        ("extra_column", _add_extra_col),
        ("duplicate_row", _duplicate_first_row),
        ("negative_price", _set("close", -1.0)),
        ("zero_ref_price", _set("ref_price", 0.0)),
        ("nan_price", _set("open", np.nan)),
        ("negative_volume", _set("volume", -100)),
        ("high_below_close", lambda df: df.assign(high=df["low"] - 10)),
        ("bad_exchange", _set("exchange", "NYSE")),
        ("date_as_text", _dates_as_text("date")),
        ("date_with_time", _date_with_time("date")),
        ("volume_as_float", lambda df: df.assign(volume=df["volume"].astype(float))),
    ],
    "corporate_actions": [
        ("missing_column", _drop_first_col),
        ("extra_column", _add_extra_col),
        ("duplicate_row", _duplicate_first_row),
        ("negative_value", _set("value", -2000.0)),
        ("bad_action", _set("action", "split")),
        ("date_as_text", _dates_as_text("ex_date")),
        ("nan_ticker", _set("ticker", None)),
    ],
    "listings": [
        ("missing_column", _drop_first_col),
        ("extra_column", _add_extra_col),
        ("duplicate_row", _duplicate_first_row),
        ("delist_before_list", _end_before_start("list_date", "delist_date")),
        ("bad_exchange", _set("exchange", "NASDAQ")),
        ("date_as_text", _dates_as_text("list_date")),
        ("missing_list_date", _set("list_date", pd.NaT)),
    ],
    "index_membership": [
        ("missing_column", _drop_first_col),
        ("extra_column", _add_extra_col),
        ("duplicate_row", _duplicate_first_row),
        ("end_before_start", _end_before_start("start_date", "end_date")),
        ("bad_index", _set("index", "VN30")),
        ("date_as_text", _dates_as_text("start_date")),
        ("overlapping_periods", _membership_overlap),
    ],
}

VALIDATORS = {
    "bars": validate_bars,
    "corporate_actions": validate_corporate_actions,
    "listings": validate_listings,
    "index_membership": validate_index_membership,
}


@pytest.mark.parametrize(
    "table, mutate",
    [(t, m) for t, cases in BAD_CASES.items() for _, m in cases],
    ids=[f"{t}-{name}" for t, cases in BAD_CASES.items() for name, _ in cases],
)
def test_validators_reject_bad_data(market, table, mutate):
    bad = mutate(market[table].copy())
    with pytest.raises(DataValidationError):
        VALIDATORS[table](bad)


@pytest.mark.parametrize("table", list(VALIDATORS))
def test_validators_reject_non_dataframe(table):
    with pytest.raises(DataValidationError):
        VALIDATORS[table]([1, 2, 3])


@pytest.mark.parametrize("table", list(VALIDATORS))
def test_validators_do_not_modify_input(market, table):
    df = market[table].copy()
    before = df.copy()
    assert VALIDATORS[table](df) is None
    pd.testing.assert_frame_equal(df, before)


def test_error_message_names_table_and_column(market):
    bad = _set("close", -1.0)(market["bars"])
    with pytest.raises(DataValidationError, match=r"\[bars\].*'close'"):
        validate_bars(bad)
