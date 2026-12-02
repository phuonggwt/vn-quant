"""Kiểm tra src/data.py (định dạng chuẩn, validate_*) và src/synthetic.py (dữ liệu giả lập)."""

import math

import numpy as np
import pandas as pd
import pytest

from src.config import load_market_config, tick_size
from src import synthetic
from src.data import (
    DataValidationError,
    adjustment_factors,
    flags,
    normalize_prices,
    price_limits,
    returns,
    to_wide,
    universe,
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
        ("nan_close", _set("close", np.nan)),
        ("zero_open", _set("open", 0.0)),
        ("low_above_close_with_open_nan",
         lambda df: _set("open", np.nan)(df).assign(low=df["close"] + 10)),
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
        ("bad_index", _set("index", "HNX30")),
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


def test_validate_bars_allows_quarantined_ohl(market, cfg):
    """open/high/low = NaN (ô bị cách ly) hợp lệ; close vẫn bắt buộc; to_wide giữ NaN ở ô đó."""
    b = market["bars"].copy()
    idx = b.index[[0, 5]]
    b.loc[idx, ["open", "high", "low"]] = np.nan
    validate_bars(b)
    w = to_wide(b, cfg)
    for i in idx:
        d, t = b.loc[i, "date"], b.loc[i, "ticker"]
        assert np.isnan(w["open_raw"].loc[d, t]) and np.isnan(w["low_raw"].loc[d, t])
        assert w["close_raw"].loc[d, t] == b.loc[i, "close"]


def _transfer_bars(market):
    """Mã SYNA: 5 phiên đầu ở sàn cũ (OTHER), phiên thứ 6 là phiên đầu trên HOSE, ref_price trống."""
    b = market["bars"].copy()
    rows = b.index[b["ticker"] == "SYNA"]
    rows = b.loc[rows].sort_values("date").index
    b.loc[rows[:5], "exchange"] = "OTHER"
    b.loc[rows[5], "ref_price"] = np.nan
    return b, rows


def test_validate_bars_ref_nan_only_on_first_session_of_exchange(market):
    b = market["bars"]
    syna = b[b["ticker"] == "SYNA"].sort_values("date").index
    # Niêm yết mới: phiên đầu tiên của mã, ref trống → hợp lệ.
    validate_bars(_set_at(b, syna[0], "ref_price", np.nan))
    # Ngày thường: ref trống → lỗi.
    with pytest.raises(DataValidationError, match="ref_price"):
        validate_bars(_set_at(b, syna[10], "ref_price", np.nan))
    # Chuyển sàn: phiên đầu trên HOSE sau các phiên OTHER, ref trống → hợp lệ.
    transfer, rows = _transfer_bars(market)
    validate_bars(transfer)
    # Ref trống ở phiên OTHER thứ hai → lỗi.
    with pytest.raises(DataValidationError, match="ref_price"):
        validate_bars(_set_at(transfer, rows[1], "ref_price", np.nan))


def _set_at(df, idx, col, value):
    df = df.copy()
    df.loc[idx, col] = value
    return df


def test_transfer_flags_and_events(market, cfg):
    transfer, rows = _transfer_bars(market)
    fl = flags(transfer, market["listings"], cfg)
    dates = transfer.loc[rows[:6], "date"]
    assert not fl["at_floor"].loc[dates, "SYNA"].any()
    assert not fl["at_ceiling"].loc[dates, "SYNA"].any()
    # Mã khác không bị ảnh hưởng.
    base = flags(market["bars"], market["listings"], cfg)
    others = [c for c in base["at_floor"].columns if c != "SYNA"]
    pd.testing.assert_frame_equal(fl["at_floor"][others], base["at_floor"][others])
    # Ngày ref trống không là sự kiện; vẫn có lợi suất liên tục qua ngày chuyển sàn.
    ev = adjustment_factors(transfer, cfg)
    assert not ((ev["ticker"] == "SYNA") & (ev["ex_date"] == transfer.loc[rows[5], "date"])).any()
    w = to_wide(transfer, cfg)
    r = returns(w["close_adj"])
    assert np.isfinite(r.loc[transfer.loc[rows[5], "date"], "SYNA"])


def test_error_message_names_table_and_column(market):
    bad = _set("close", -1.0)(market["bars"])
    with pytest.raises(DataValidationError, match=r"\[bars\].*'close'"):
        validate_bars(bad)


# ---------------------------------------------------------------------------
# Giá điều chỉnh, lợi suất, vũ trụ, cờ giao dịch (mốc 1a phần 2)
# ---------------------------------------------------------------------------

PRICE_COLS = ["open", "high", "low", "close", "ref_price"]


@pytest.fixture(scope="module")
def wide(market, cfg):
    return to_wide(market["bars"], cfg)


@pytest.fixture(scope="module")
def rets(wide):
    return returns(wide["close_adj"])


@pytest.fixture(scope="module")
def fl(market, cfg):
    return flags(market["bars"], market["listings"], cfg)


@pytest.fixture(scope="module")
def events(market, cfg):
    return adjustment_factors(market["bars"], cfg)


@pytest.fixture(scope="module")
def calendar(market):
    return pd.DatetimeIndex(np.sort(market["bars"]["date"].unique()))


@pytest.fixture(scope="module")
def vn100(market, calendar):
    return universe(market["index_membership"], calendar, index="VN100")


def _noisy_bars(market, eps=1e-6, seed=7):
    """Cộng nhiễu đều ±eps vào mọi cột giá (mô phỏng sai số dấu phẩy động của dữ liệu thật)."""
    b = market["bars"].copy()
    rng = np.random.default_rng(seed)
    for col in PRICE_COLS:
        b[col] = b[col] + rng.uniform(-eps, eps, len(b))
    return b


# --- normalize_prices -------------------------------------------------------


def test_normalize_prices_rounds_to_whole_dong(market):
    b = market["bars"].head(3).copy()
    original = list(b["close"])
    b["close"] = b["close"] + [-1e-5, 1e-5, 0.4]  # ví dụ 95799.99999, 95800.00001
    before = b.copy()
    out = normalize_prices(b)
    assert list(out["close"]) == original
    assert out["close"].dtype == "float64"
    pd.testing.assert_frame_equal(b, before)  # không sửa đầu vào
    validate_bars(out)


def test_normalize_prices_is_identity_on_synthetic(market):
    pd.testing.assert_frame_equal(normalize_prices(market["bars"]), market["bars"])


# --- to_wide: hình dạng -----------------------------------------------------


def test_to_wide_shape(wide, calendar, market):
    keys = {"close_raw", "ref_raw", "open_raw", "high_raw", "low_raw", "volume", "value", "close_adj"}
    assert set(wide) == keys
    tickers = sorted(market["bars"]["ticker"].unique())
    for key, df in wide.items():
        assert df.index.equals(calendar), key
        assert df.index.is_monotonic_increasing
        assert list(df.columns) == tickers
    # Ô không có dòng bars là NaN, không ffill
    n_rows = len(market["bars"])
    assert wide["close_raw"].notna().sum().sum() == n_rows
    assert wide["volume"].notna().sum().sum() == n_rows
    pd.testing.assert_frame_equal(wide["value"], wide["close_raw"] * wide["volume"])
    row = market["bars"].iloc[100]
    assert wide["close_raw"].loc[row["date"], row["ticker"]] == row["close"]
    assert wide["ref_raw"].loc[row["date"], row["ticker"]] == row["ref_price"]


# --- A: cổ tức cổ phiếu SYNA ------------------------------------------------


def test_A_stock_dividend_raw_vs_adjusted(wide, rets, scen, cfg):
    ex, _ = scen("stock_dividend")
    raw, ref = wide["close_raw"]["SYNA"], wide["ref_raw"]["SYNA"]
    prev = raw[raw.index < ex].dropna().iloc[-1]
    lim = cfg["price_limit"]["HOSE"]
    # Giá thô: ref ngày GDKHQ ≈ close trước / 1,3 (≈ −23,08%), sai số 1 bước giá
    assert abs(ref[ex] / prev - 1 / 1.3) <= tick_size(ref[ex], "HOSE", cfg) / prev
    raw_ret = raw[ex] / prev - 1
    assert ref[ex] * (1 - lim) / prev - 1 - 1e-12 <= raw_ret <= ref[ex] * (1 + lim) / prev - 1 + 1e-12
    assert -0.29 < raw_ret < -0.17
    # Giá điều chỉnh: lợi suất ngày GDKHQ nằm trong biên độ
    assert -lim - 1e-12 <= rets.loc[ex, "SYNA"] <= lim + 1e-12


def test_A_adjusted_equals_raw_after_last_event(wide, events):
    raw, adj = wide["close_raw"], wide["close_adj"]
    for ticker in raw.columns:
        ev = events[events["ticker"] == ticker]
        after = raw.index >= ev["ex_date"].max() if len(ev) else np.ones(len(raw), dtype=bool)
        np.testing.assert_array_equal(adj.loc[after, ticker], raw.loc[after, ticker])
    # Trước sự kiện, giá điều chỉnh thấp hơn giá thô (hệ số < 1)
    first_ex = events.set_index("ticker").loc["SYNA", "ex_date"]
    before = raw.index < first_ex
    assert (adj.loc[before, "SYNA"] < raw.loc[before, "SYNA"]).all()


def test_A_adjusted_returns_equal_raw_returns_except_ex_dates(wide, rets, events):
    raw_rets = returns(wide["close_raw"])
    is_ex = pd.DataFrame(False, index=rets.index, columns=rets.columns)
    for row in events.itertuples():
        is_ex.loc[row.ex_date, row.ticker] = True
    ok = ~is_ex & raw_rets.notna()
    np.testing.assert_allclose(rets[ok].stack(), raw_rets[ok].stack(), rtol=1e-12)
    assert rets.isna().equals(raw_rets.isna())


# --- B: cổ tức tiền mặt SYNB + bảng sự kiện ---------------------------------


def test_B_cash_dividend_factor(events, wide, scen, cfg):
    ex, _ = scen("cash_dividend")
    raw = wide["close_raw"]["SYNB"]
    prev = raw[raw.index < ex].dropna().iloc[-1]
    row = events.set_index(["ex_date", "ticker"]).loc[(ex, "SYNB")]
    assert row["prev_close"] == prev
    expected = (prev - 2_000) / prev
    assert abs(row["factor"] - expected) <= tick_size(prev, "HOSE", cfg) / prev
    assert row["factor"] == row["ref_price"] / row["prev_close"]


def test_B_events_match_corporate_actions(events, market):
    assert list(events.columns) == ["ex_date", "ticker", "prev_close", "ref_price", "factor"]
    found = set(zip(events["ex_date"], events["ticker"]))
    ca = market["corporate_actions"]
    assert found == set(zip(ca["ex_date"], ca["ticker"]))
    assert events["ex_date"].is_monotonic_increasing


def test_B_event_threshold_half_tick(market, cfg):
    """Lệch ref so với close trước ≤ 0,5 bước giá không phải sự kiện; lệch 1 bước giá thì là sự kiện."""
    b = market["bars"].copy()
    syna = b.index[b["ticker"] == "SYNA"]
    i_small, i_big = syna[10], syna[20]
    b.loc[i_small, "ref_price"] += 0.4 * tick_size(b.loc[i_small, "ref_price"], "HOSE", cfg)
    b.loc[i_big, "ref_price"] += tick_size(b.loc[i_big, "ref_price"], "HOSE", cfg)
    ev = adjustment_factors(b, cfg)
    dates = set(ev.loc[ev["ticker"] == "SYNA", "ex_date"])
    assert b.loc[i_big, "date"] in dates
    assert b.loc[i_small, "date"] not in dates


# --- C: tạm ngừng SYNC ------------------------------------------------------


def test_C_suspension_no_bar_and_nan_returns(fl, wide, rets, scen, calendar):
    start, end = scen("suspension")
    susp = calendar[(calendar >= start) & (calendar <= end)]
    assert len(susp) == 20
    no_bar = fl["no_bar"]["SYNC"]
    assert list(no_bar.index[no_bar]) == list(susp)
    assert fl["no_bar"].values.sum() == 20  # chỉ SYNC bị tạm ngừng
    assert wide["close_adj"].loc[susp, "SYNC"].isna().all()
    r = rets.loc[susp, "SYNC"]
    assert r.isna().all() and not (r == 0).any()


def test_C_resume_return_spans_suspension(wide, rets, scen, calendar):
    start, end = scen("suspension")
    adj = wide["close_adj"]["SYNC"]
    before = adj[adj.index < start].dropna()
    resume_day = calendar[calendar > end][0]
    expected = adj[resume_day] / before.iloc[-1] - 1
    assert rets.loc[resume_day, "SYNC"] == pytest.approx(expected, rel=1e-12)
    # Tổng lợi suất log cả kỳ = log(close cuối / close đầu)
    s = adj.dropna()
    assert np.log1p(rets["SYNC"]).sum() == pytest.approx(np.log(s.iloc[-1] / s.iloc[0]), rel=1e-10)
    assert rets["SYNC"].notna().sum() == len(s) - 1


def test_returns_first_session_nan_and_validation(rets, wide):
    first_valid = wide["close_adj"].apply(lambda s: s.first_valid_index())
    for ticker, d in first_valid.items():
        assert pd.isna(rets.loc[d, ticker])
    with pytest.raises(ValueError):
        returns(wide["close_adj"].iloc[::-1])


# --- D: hủy niêm yết SYND ---------------------------------------------------


def test_D_delisted_out_of_universe(vn100, fl, wide, market):
    last_day = market["listings"].set_index("ticker").loc["SYND", "delist_date"]
    after = vn100.index > last_day
    assert after.any()
    assert not vn100.loc[after, "SYND"].any()
    assert vn100.loc[last_day, "SYND"]
    # Sau hủy niêm yết không phải "tạm ngừng"
    assert not fl["no_bar"].loc[after, "SYND"].any()
    assert wide["close_adj"].loc[after, "SYND"].isna().all()


# --- E, F: thay đổi rổ ------------------------------------------------------


def test_E_index_add(vn100, scen):
    add, _ = scen("index_add")
    s = vn100["SYNE"]
    assert not s[s.index < add].any()
    assert s[s.index >= add].all()


def test_F_index_remove(vn100, scen, market):
    remove, _ = scen("index_remove")
    end = market["index_membership"].set_index("ticker").loc["SYNF", "end_date"]
    s = vn100["SYNF"]
    assert s[s.index <= end].all()
    assert not s[s.index >= remove].any()


def test_universe_columns_and_bad_index(vn100, market, calendar):
    assert list(vn100.columns) == [f"SYN{c}" for c in "ABCDEFGHIJK"]
    assert vn100.dtypes.eq(bool).all()
    assert vn100.index.equals(calendar)
    with pytest.raises(DataValidationError):
        universe(market["index_membership"], calendar, index="HNX30")
    with pytest.raises(TypeError):
        universe(market["index_membership"], calendar)  # index bắt buộc


def test_universe_vn30(market, calendar, vn100):
    d = calendar
    extra = pd.DataFrame(
        [("SYNA", "VN30", d[0], d[99]), ("SYNB", "VN30", d[50], pd.NaT)],
        columns=["ticker", "index", "start_date", "end_date"],
    )
    extra["end_date"] = pd.to_datetime(extra["end_date"])
    m = pd.concat([market["index_membership"], extra], ignore_index=True)
    vn30 = universe(m, calendar, index="VN30")
    assert list(vn30.columns) == ["SYNA", "SYNB"]
    assert vn30["SYNA"].iloc[:100].all() and not vn30["SYNA"].iloc[100:].any()
    assert not vn30["SYNB"].iloc[:50].any() and vn30["SYNB"].iloc[50:].all()
    # Thêm VN30 không làm đổi VN100
    pd.testing.assert_frame_equal(universe(m, calendar, index="VN100"), vn100)


# --- G: trần/sàn, kém thanh khoản ------------------------------------------


def test_G_limit_down_streak_at_floor(fl, scen, calendar):
    start, end = scen("limit_down_streak")
    s = fl["at_floor"]["SYNG"]
    window = (calendar >= start) & (calendar <= end)
    assert window.sum() == 3 and s[window].all()
    pos = np.flatnonzero(window)
    assert not s.iloc[pos[0] - 1] and not s.iloc[pos[-1] + 1]


def test_G_price_limits_match_independent_calc(market, cfg):
    pairs = market["bars"][["ref_price", "exchange"]].drop_duplicates()
    for ref, ex in pairs.itertuples(index=False):
        expected = _limits(ref, ex, cfg)
        assert price_limits(ref, ex, cfg) == expected
        assert synthetic.price_limits(ref, ex, cfg) == expected


def test_G_floor_ceiling_flags_match_rows(market, fl, cfg):
    b = market["bars"]
    lims = {k: _limits(k[0], k[1], cfg) for k in set(zip(b["ref_price"], b["exchange"]))}
    floor = np.array([lims[k][0] for k in zip(b["ref_price"], b["exchange"])])
    ceiling = np.array([lims[k][1] for k in zip(b["ref_price"], b["exchange"])])
    got_floor = fl["at_floor"].stack().loc[list(zip(b["date"], b["ticker"]))].to_numpy()
    got_ceiling = fl["at_ceiling"].stack().loc[list(zip(b["date"], b["ticker"]))].to_numpy()
    np.testing.assert_array_equal(got_floor, b["close"].to_numpy() == floor)
    np.testing.assert_array_equal(got_ceiling, b["close"].to_numpy() == ceiling)
    # Ô không có dòng bars không bị đánh dấu
    assert not (fl["at_floor"] | fl["at_ceiling"] | fl["no_trade"])[fl["no_bar"]].any().any()


def test_G_illiquid_no_trade_share(fl, market):
    n_bars = (market["bars"]["ticker"] == "SYNH").sum()
    share = fl["no_trade"]["SYNH"].sum() / n_bars
    assert 0.25 <= share <= 0.35
    assert not fl["no_trade"].drop(columns="SYNH").values.any()


def test_flags_shape_and_unknown_ticker(fl, market, calendar, cfg):
    assert set(fl) == {"no_bar", "no_trade", "at_floor", "at_ceiling"}
    tickers = sorted(market["listings"]["ticker"])
    for key, df in fl.items():
        assert df.index.equals(calendar) and list(df.columns) == tickers, key
        assert df.dtypes.eq(bool).all(), key
    listings = market["listings"][market["listings"]["ticker"] != "SYNA"]
    with pytest.raises(DataValidationError, match="listings"):
        flags(market["bars"], listings, cfg)


# --- Sai số dấu phẩy động ---------------------------------------------------


def test_float_noise_does_not_change_results(market, cfg, wide, fl, events):
    noisy = _noisy_bars(market)
    assert not noisy[PRICE_COLS].equals(market["bars"][PRICE_COLS])
    pd.testing.assert_frame_equal(adjustment_factors(noisy, cfg), events)
    noisy_wide = to_wide(noisy, cfg)
    for key in wide:
        pd.testing.assert_frame_equal(noisy_wide[key], wide[key], check_exact=True)
    noisy_fl = flags(noisy, market["listings"], cfg)
    for key in fl:
        pd.testing.assert_frame_equal(noisy_fl[key], fl[key])


# --- Phá dữ liệu tương lai --------------------------------------------------


def _corrupt_after(market, cutoff):
    """Làm hỏng bars sau cutoff: nhân giá 1,5, volume = 0, xóa một nửa số dòng."""
    b = market["bars"].copy()
    late = b["date"] > cutoff
    for col in PRICE_COLS:
        b.loc[late, col] = b.loc[late, col] * 1.5
    b.loc[late, "volume"] = 0
    drop = b.index[late][::2]
    return b.drop(index=drop).reset_index(drop=True)


def test_future_corruption_raw_tables_and_flags(market, cfg, wide, fl, calendar):
    cutoff = calendar[300]
    bad = _corrupt_after(market, cutoff)
    past = calendar[calendar <= cutoff]
    bad_wide = to_wide(bad, cfg)
    for key in ("open_raw", "high_raw", "low_raw", "close_raw", "ref_raw", "volume", "value"):
        pd.testing.assert_frame_equal(bad_wide[key].loc[past], wide[key].loc[past])
    bad_fl = flags(bad, market["listings"], cfg)
    for key in fl:
        pd.testing.assert_frame_equal(bad_fl[key].loc[past], fl[key].loc[past])


def test_future_corruption_universe(market, calendar, vn100):
    cutoff = calendar[300]
    m = market["index_membership"].copy()
    late_start = m["start_date"] > cutoff
    late_end = m["end_date"] > cutoff
    m.loc[late_start, "start_date"] = calendar[600]
    m.loc[late_end, "end_date"] = calendar[700]
    past = calendar <= cutoff
    pd.testing.assert_frame_equal(universe(m, calendar, index="VN100")[past], vn100[past])


def test_future_corruption_returns(wide, rets, calendar):
    cutoff = calendar[300]
    adj = wide["close_adj"].copy()
    late = adj.index > cutoff
    rng = np.random.default_rng(0)
    adj.loc[late] = rng.uniform(1_000, 100_000, size=adj.loc[late].shape)
    past = calendar <= cutoff
    pd.testing.assert_frame_equal(returns(adj)[past], rets[past])
