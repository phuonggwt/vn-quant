"""Test tầng 6 (src/backtest.py) trên dữ liệu nhỏ dựng tay: lô, trần/sàn, ADV, T+2, chi phí, tiền mặt,
cổ tức, phá dữ liệu tương lai, đối chiếu lợi suất gộp mốc 4/5, hủy niêm yết."""

import numpy as np
import pandas as pd
import pytest

import src.backtest as backtest_module
from src.backtest import (
    adv_table,
    check_period,
    cost_params,
    holding_month_returns,
    load_backtest_config,
    make_market,
    performance_summary,
    rebalance_schedule,
    run_backtest,
    trade_cost,
)
from src.config import load_market_config
from src.metrics import relative_stats
from src.risk_control import monthly_gross_returns
from src.signals import month_end_dates

DATES = pd.bdate_range("2023-01-02", periods=60, name="date")
MCFG = {
    "fees": {"buy_fee": 0.0015, "sell_fee": 0.0015, "sell_tax": 0.001},
    "lot_size": 100,
    "settlement_days": 2,
    "liquidity": {"max_pct_adv": 0.10, "adv_window": 20},
}
BIG_VALUE = 1e15  # thanh khoản rất lớn: ADV không ràng buộc


def bt_cfg(capital=10_000_000, slippage=0.0005):
    return {"initial_capital": capital, "slippage": slippage, "retry_sessions": 5, "cash_return": 0.0}


def frame(cols: dict, dates=DATES) -> pd.DataFrame:
    return pd.DataFrame({c: np.asarray(v, dtype="float64") for c, v in cols.items()}, index=dates)


def const_prices(tickers, p=10_000.0, dates=DATES):
    return frame({t: np.full(len(dates), p) for t in tickers}, dates)


def market(close_raw, close_adj=None, value=None, flags=None, delist=None):
    close_adj = close_raw.copy() if close_adj is None else close_adj
    value = frame({c: np.full(len(close_raw), BIG_VALUE) for c in close_raw.columns}, close_raw.index) \
        if value is None else value
    return make_market(close_raw, close_adj, value, MCFG["liquidity"]["adv_window"], flags, delist)


def flag_frame(close_raw, ticker=None, days=()):
    f = pd.DataFrame(False, index=close_raw.index, columns=close_raw.columns)
    for d in days:
        f.loc[d, ticker] = True
    return f


def weights(rows: dict, tickers) -> pd.DataFrame:
    """rows: {ngày tín hiệu: {mã: tỷ trọng}}."""
    w = pd.DataFrame(0.0, index=pd.DatetimeIndex(list(rows)), columns=tickers)
    for t, r in rows.items():
        for c, x in r.items():
            w.loc[t, c] = x
    return w


def run(w, mkt, cfg=None, **kw):
    return run_backtest(w, mkt, cfg or bt_cfg(), MCFG, DATES[0], DATES[-1], **kw)


T1 = DATES[20]          # ngày tín hiệu đầu
D0 = DATES[21]          # phiên khớp đầu


# ---------------------------------------------------------------------------
# Hàm nhỏ
# ---------------------------------------------------------------------------


def test_config_files():
    cfg = load_backtest_config()
    assert cfg["initial_capital"] == 10_000_000_000
    assert cfg["slippage"] == 0.0005 and cfg["retry_sessions"] == 5 and cfg["cash_return"] == 0
    assert set(cfg["strategies"]) == {"core_ew", "mom_erc_vt", "mom_erc"}
    c = cost_params(load_market_config(), cfg)
    assert c == {"buy_fee": 0.0015, "sell_fee": 0.0015, "sell_tax": 0.001, "slippage": 0.0005}


def test_trade_cost_by_hand_and_zero_costs():
    c = cost_params(MCFG, bt_cfg())
    buy = trade_cost("buy", 1_000_000, c)
    sell = trade_cost("sell", 1_000_000, c)
    assert buy == pytest.approx({"fee": 1500, "tax": 0, "slippage": 500, "total": 2000})
    assert sell == pytest.approx({"fee": 1500, "tax": 1000, "slippage": 500, "total": 3000})
    assert all(v == 0 for v in cost_params(MCFG, bt_cfg(), zero_costs=True).values())
    with pytest.raises(ValueError):
        trade_cost("short", 1.0, c)


def test_cost_scale_keeps_sell_tax_except_zero():
    c2 = cost_params(MCFG, bt_cfg(), cost_scale=2.0)
    assert c2 == pytest.approx({"buy_fee": 0.003, "sell_fee": 0.003, "sell_tax": 0.001, "slippage": 0.001})
    c05 = cost_params(MCFG, bt_cfg(), cost_scale=0.5)
    assert c05["sell_tax"] == 0.001 and c05["buy_fee"] == pytest.approx(0.00075)
    assert all(v == 0 for v in cost_params(MCFG, bt_cfg(), cost_scale=0.0).values())   # ×0 bỏ cả thuế
    assert cost_params(MCFG, bt_cfg(), cost_scale=1.0) == cost_params(MCFG, bt_cfg())
    with pytest.raises(ValueError):
        cost_params(MCFG, bt_cfg(), cost_scale=-1.0)
    px = const_prices(["A"])
    w = weights({T1: {"A": 0.5}, DATES[40]: {}}, ["A"])
    z = run(w, market(px), zero_costs=True)
    s0 = run(w, market(px), cost_scale=0.0)
    pd.testing.assert_frame_equal(z["nav"], s0["nav"])


def test_adv_uses_only_past_sessions():
    value = frame({"A": np.arange(1, 61) * 1e6})
    adv = adv_table(value, 20)
    d = DATES[30]
    assert adv.loc[d, "A"] == pytest.approx(np.mean(np.arange(11, 31)) * 1e6)  # phiên 10…29 (giá trị 11…30)
    broken = value.copy()
    broken.loc[DATES[30]:, "A"] = 1e20
    assert adv_table(broken, 20).loc[d, "A"] == adv.loc[d, "A"]
    assert np.isnan(adv.iloc[0, 0])


def test_rebalance_schedule_never_executes_on_signal_date():
    s = rebalance_schedule([DATES[5], DATES[25], DATES[-1]], DATES, DATES[0], DATES[-1])
    assert list(s.index) == [DATES[6], DATES[26]]
    assert list(s) == [DATES[5], DATES[25]]
    assert (s.index > s.to_numpy()).all()
    assert rebalance_schedule([DATES[5]], DATES, DATES[10], DATES[-1]).empty


# ---------------------------------------------------------------------------
# Luật khớp lệnh
# ---------------------------------------------------------------------------


def test_lot_rounding_down():
    px = const_prices(["A"], 8_100.0)
    bt = run(weights({T1: {"A": 1.0}}, ["A"]), market(px), zero_costs=True)
    tr = bt["trades"]
    assert len(tr) == 1 and tr["date"].iloc[0] == D0
    assert tr["qty"].iloc[0] == 1_200            # 10.000.000 / 8.100 = 1.234,6 → 1.200
    assert bt["nav"].loc[D0, "cash"] == pytest.approx(10_000_000 - 1_200 * 8_100)
    assert bt["nav"].index[0] == T1 and bt["nav"]["nav"].iloc[0] == 10_000_000


def test_buy_blocked_at_ceiling_then_filled():
    px = const_prices(["A"])
    ceil = flag_frame(px, "A", [D0, DATES[22]])
    bt = run(weights({T1: {"A": 1.0}}, ["A"]), market(px, flags={"at_ceiling": ceil}), zero_costs=True)
    assert list(bt["trades"]["date"]) == [DATES[23]]
    bl = bt["blocked"]
    assert list(bl["reason"]) == ["ceiling", "ceiling"] and list(bl["date"]) == [D0, DATES[22]]
    assert bt["orders"]["status"].tolist() == ["filled"]


def test_sell_blocked_at_floor_then_cancelled():
    px = const_prices(["A"])
    t2 = DATES[40]
    floor_days = DATES[41:47]   # d0' … d0'+5: cả 6 phiên của lệnh
    mkt = market(px, flags={"at_floor": flag_frame(px, "A", floor_days)})
    bt = run(weights({T1: {"A": 1.0}, t2: {}}, ["A"]), mkt, zero_costs=True)
    sells = bt["trades"][bt["trades"]["side"] == "sell"]
    assert sells.empty
    bl = bt["blocked"]
    assert (bl["reason"] == "floor").sum() == 6
    o = bt["orders"].set_index("side").loc["sell"]
    assert o["status"] == "cancelled" and o["close_date"] == DATES[46]
    nav = bt["nav"]
    assert nav.loc[DATES[47], "positions_value"] == nav.loc[DATES[40], "positions_value"]
    assert nav.loc[DATES[47], "cash"] == nav.loc[DATES[40], "cash"]


def test_sell_floor_then_filled_within_retry():
    px = const_prices(["A"])
    t2 = DATES[40]
    mkt = market(px, flags={"at_floor": flag_frame(px, "A", DATES[41:44])})
    bt = run(weights({T1: {"A": 1.0}, t2: {}}, ["A"]), mkt, zero_costs=True)
    sells = bt["trades"][bt["trades"]["side"] == "sell"]
    assert list(sells["date"]) == [DATES[44]] and sells["qty"].iloc[0] == 1_000
    assert bt["nav"].loc[DATES[44], "positions_value"] == 0


def test_adv_limit_splits_order_and_cancels_rest():
    px = const_prices(["A"])
    value = frame({"A": np.full(len(DATES), 30_000_000.0)})   # 10% ADV = 3.000.000 đ = 300 CP/phiên
    bt = run(weights({T1: {"A": 1.0}}, ["A"]), market(px, value=value), cfg=bt_cfg(25_000_000), zero_costs=True)
    tr = bt["trades"]
    assert list(tr["date"]) == list(DATES[21:27]) and (tr["qty"] == 300).all()
    o = bt["orders"].iloc[0]
    assert o["requested"] == 2_500 and o["filled"] == 1_800 and o["status"] == "partial_cancelled"
    assert (bt["blocked"]["reason"] == "liquidity").sum() == 6


def test_settlement_t_plus_2():
    px = const_prices(["A"])
    bt = run(weights({T1: {"A": 1.0}, D0: {}}, ["A"]), market(px), zero_costs=True)
    tr = bt["trades"]
    assert tr[tr["side"] == "buy"]["date"].tolist() == [D0]
    assert tr[tr["side"] == "sell"]["date"].tolist() == [DATES[23]]   # mua T, bán từ T+2
    bl = bt["blocked"]
    assert bl["reason"].tolist() == ["settlement"] and bl["date"].tolist() == [DATES[22]]
    assert bl["filled"].tolist() == [0.0]


def test_fees_tax_slippage_by_hand():
    px = const_prices(["A"])
    px.loc[DATES[30]:, "A"] = 12_000.0
    t2 = DATES[40]
    bt = run(weights({T1: {"A": 0.5}, t2: {}}, ["A"]), market(px))
    nav = bt["nav"]
    # Mua 500 CP × 10.000 = 5.000.000; phí 0,15% + trượt 0,05% = 10.000.
    assert nav.loc[D0, "cash"] == pytest.approx(10_000_000 - 5_000_000 - 10_000)
    assert nav.loc[D0, "cost"] == pytest.approx(10_000)
    # Bán 500 × 12.000 = 6.000.000; phí 0,15% + thuế 0,1% + trượt 0,05% = 18.000.
    d = DATES[41]
    assert nav.loc[d, "cash"] == pytest.approx(4_990_000 + 6_000_000 - 18_000)
    assert nav.loc[d, "fee"] == pytest.approx(9_000)
    assert nav.loc[d, "tax"] == pytest.approx(6_000)
    assert nav.loc[d, "slippage"] == pytest.approx(3_000)
    assert nav.loc[d, "nav"] == pytest.approx(10_972_000)


def test_cash_never_negative_and_scaled_buys():
    px = const_prices(["A", "B"])
    bt = run(weights({T1: {"A": 0.5, "B": 0.5}}, ["A", "B"]), market(px))
    assert (bt["nav"]["cash"] >= 0).all()
    buys = bt["trades"]
    assert buys[buys["date"] == D0]["qty"].tolist() == [400, 400]
    assert set(bt["blocked"]["reason"]) == {"cash"}


def test_cash_never_negative_when_sell_blocked_at_floor():
    px = const_prices(["A", "B"])
    t2 = DATES[40]
    mkt = market(px, flags={"at_floor": flag_frame(px, "A", DATES[41:47])})
    bt = run(weights({T1: {"A": 1.0}, t2: {"B": 1.0}}, ["A", "B"]), mkt)
    assert (bt["nav"]["cash"] >= 0).all()
    tr = bt["trades"]
    assert tr[tr["ticker"] == "B"].empty
    bl = bt["blocked"]
    assert set(bl.loc[bl["ticker"] == "B", "reason"]) == {"cash"}


def test_nav_by_hand_through_dividend_and_rebalance():
    raw = np.full(len(DATES), 10_000.0)
    ex = 23                        # ngày GDKHQ: cổ tức tiền 500đ, ref = 9.500, close = ref
    raw[ex] = 9_500.0
    raw[ex + 1] = 9_690.0
    raw[ex + 2:] = 10_000.0
    adj = raw.copy()
    adj[:ex] *= 0.95               # hệ số 9.500 / 10.000 cho các ngày trước GDKHQ
    px, pa = frame({"A": raw}), frame({"A": adj})
    t2 = DATES[ex]                 # tín hiệu ở ngày GDKHQ → khớp ở phiên sau (9.690)
    bt = run(weights({T1: {"A": 1.0}, t2: {"A": 0.5}}, ["A"]), market(px, pa), zero_costs=True)
    nav = bt["nav"]["nav"]
    assert nav[D0] == pytest.approx(10_000_000)            # 1.000 CP, tiền 0
    assert nav[DATES[22]] == pytest.approx(10_000_000)
    assert nav[DATES[ex]] == pytest.approx(10_000_000)     # giá thô −5% nhưng cổ tức tái đầu tư → 0%
    v = 10_000_000 * 9_690 / 9_500
    assert nav[DATES[ex + 1]] == pytest.approx(v)          # 10.200.000
    # Tái cân bằng về 50%: mục tiêu ⌊5.100.000 / 9.690 / 100⌋·100 = 500; h = 1.052,6 → bán 500 CP.
    sell = bt["trades"].iloc[-1]
    assert sell["side"] == "sell" and sell["qty"] == 500 and sell["date"] == DATES[ex + 1]
    cash = 500 * 9_690
    assert bt["nav"].loc[DATES[ex + 1], "cash"] == pytest.approx(cash)
    assert nav[DATES[ex + 2]] == pytest.approx(cash + (v - cash) * 10_000 / 9_690)
    assert nav.iloc[-1] == pytest.approx(nav[DATES[ex + 2]])


def test_delisted_holding_sold_at_last_close():
    px = const_prices(["A", "B"])
    last = DATES[30]
    px.loc[DATES[31]:, "A"] = np.nan
    px.loc[last, "A"] = 11_000.0
    delist = pd.Series({"A": last, "B": pd.NaT})
    bt = run(weights({T1: {"A": 0.5, "B": 0.5}}, ["A", "B"]), market(px, delist=delist), zero_costs=True)
    tr = bt["trades"]
    d = tr[tr["kind"] == "delist"]
    assert len(d) == 1 and d["ticker"].iloc[0] == "A" and d["date"].iloc[0] == last
    assert d["price"].iloc[0] == 11_000 and d["qty"].iloc[0] == pytest.approx(500)
    assert bt["nav"].loc[DATES[31]:, "n_positions"].eq(1).all()
    assert performance_summary(bt, 252)["n_delist_sales"] == 1


# ---------------------------------------------------------------------------
# Chống look-ahead và đối chiếu mốc 4/5
# ---------------------------------------------------------------------------


def _random_case(seed=0, n_days=90):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n_days, name="date")
    tickers = ["A", "B", "C"]
    r = rng.normal(0.0005, 0.02, size=(n_days, 3))
    raw = pd.DataFrame(np.round(10_000 * np.cumprod(1 + r, axis=0), -1), index=dates, columns=tickers)
    adj = raw.copy()
    adj.iloc[:40, 1] *= 0.97                      # sự kiện quyền mã B ở phiên 40
    value = pd.DataFrame(rng.uniform(5e7, 2e8, size=(n_days, 3)), index=dates, columns=tickers)
    flags = {k: pd.DataFrame(rng.random((n_days, 3)) < 0.1, index=dates, columns=tickers)
             for k in ("at_floor", "at_ceiling")}
    ends = month_end_dates(dates)[:-1]
    w = pd.DataFrame(rng.dirichlet(np.ones(3), size=len(ends)) * 0.9, index=ends, columns=tickers)
    return dates, raw, adj, value, flags, w


def test_corrupting_future_data_does_not_change_past_nav():
    dates, raw, adj, value, flags, w = _random_case()
    cfg = bt_cfg(500_000_000)
    base = run_backtest(w, make_market(raw, adj, value, 20, flags), cfg, MCFG, dates[0], dates[-1])
    cut = dates[55]
    rng = np.random.default_rng(99)
    raw2, adj2, value2 = raw.copy(), adj.copy(), value.copy()
    after = raw2.index > cut
    raw2.loc[after] = np.round(rng.uniform(1_000, 90_000, size=raw2.loc[after].shape), -1)
    adj2.loc[after] = rng.uniform(1_000, 90_000, size=adj2.loc[after].shape)
    value2.loc[after] = rng.uniform(0, 1e9, size=value2.loc[after].shape)
    flags2 = {k: f.copy() for k, f in flags.items()}
    for f in flags2.values():
        f.loc[after] = ~f.loc[after]
    w2 = w.copy()
    w2.loc[w2.index > cut] = rng.dirichlet(np.ones(3), size=int((w2.index > cut).sum()))
    broken = run_backtest(w2, make_market(raw2, adj2, value2, 20, flags2), cfg, MCFG, dates[0], dates[-1])
    pd.testing.assert_frame_equal(base["nav"].loc[:cut], broken["nav"].loc[:cut])
    ta, tb = base["trades"], broken["trades"]
    pd.testing.assert_frame_equal(ta[ta["date"] <= cut].reset_index(drop=True),
                                  tb[tb["date"] <= cut].reset_index(drop=True))
    assert not base["nav"]["nav"].equals(broken["nav"]["nav"])  # dữ liệu sau cut thật sự bị phá


def test_end_date_truncates_without_reading_future():
    dates, raw, adj, value, flags, w = _random_case(1)
    cfg = bt_cfg(500_000_000)
    full = run_backtest(w, make_market(raw, adj, value, 20, flags), cfg, MCFG, dates[0], dates[-1])
    short = run_backtest(w, make_market(raw, adj, value, 20, flags), cfg, MCFG, dates[0], dates[60])
    pd.testing.assert_frame_equal(full["nav"].loc[:dates[60]], short["nav"])


def test_frictionless_matches_gross_returns_of_milestone_4_5():
    dates, raw, adj, value, flags, w = _random_case(2)
    bt = run_backtest(w, make_market(raw, adj, value, 20, flags), bt_cfg(1e9), MCFG, dates[0], dates[-1],
                      frictionless=True)
    got = holding_month_returns(bt["nav"]["nav"], bt["schedule"])
    want = monthly_gross_returns(adj, w, 0.0)
    pd.testing.assert_series_equal(got, want.reindex(got.index), check_names=False, atol=1e-12, rtol=0)
    assert bt["nav"]["cost"].sum() == 0 and bt["blocked"].empty
    # Tổng tỷ trọng = 1 (không tiền mặt): tiền dư bằng 0, không âm, vẫn khớp.
    w1 = w.div(w.sum(axis=1), axis=0)
    bt1 = run_backtest(w1, make_market(raw, adj, value, 20, flags), bt_cfg(1e10), MCFG, dates[0], dates[-1],
                       frictionless=True)
    assert (bt1["nav"]["cash"] >= 0).all()
    got1 = holding_month_returns(bt1["nav"]["nav"], bt1["schedule"])
    want1 = monthly_gross_returns(adj, w1, 0.0).reindex(got1.index)
    pd.testing.assert_series_equal(got1, want1, check_names=False, atol=1e-12, rtol=0)


def test_zero_costs_has_no_costs_but_keeps_rules():
    dates, raw, adj, value, flags, w = _random_case(3)
    mkt = make_market(raw, adj, value, 20, flags)
    gross = run_backtest(w, mkt, bt_cfg(5e8), MCFG, dates[0], dates[-1], zero_costs=True)
    net = run_backtest(w, mkt, bt_cfg(5e8), MCFG, dates[0], dates[-1])
    assert gross["nav"]["cost"].sum() == 0 and net["nav"]["cost"].sum() > 0
    assert (gross["trades"]["qty"] % 100 == 0).all()
    assert not gross["blocked"].empty
    assert gross["nav"]["nav"].iloc[-1] > net["nav"]["nav"].iloc[-1] * 0.98


def test_performance_and_relative_stats():
    dates, raw, adj, value, flags, w = _random_case(4)
    bt = run_backtest(w, make_market(raw, adj, value, 20, flags), bt_cfg(5e8), MCFG, dates[0], dates[-1])
    s = performance_summary(bt, 252)
    nav = bt["nav"]["nav"]
    assert s["total_return"] == pytest.approx(nav.iloc[-1] / nav.iloc[0] - 1)
    assert s["max_drawdown"] <= 0 and s["cost_ann"] > 0
    assert s["cost_ann"] == pytest.approx(s["fee_ann"] + s["tax_ann"] + s["slippage_ann"])
    same = relative_stats(nav, nav, 252)
    assert same["excess_cagr"] == pytest.approx(0) and same["tracking_error"] == pytest.approx(0)
    bench = nav.copy()
    bench.iloc[5] = np.nan     # chuẩn thiếu ngày → gộp qua khoảng
    rel = relative_stats(nav, bench, 252)
    assert rel["n_days"] == len(nav) - 2 and rel["tracking_error"] == pytest.approx(0, abs=1e-12)


def test_out_of_sample_fence():
    assert check_period("2021-02-01", "2024-12-31") == (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))
    for start, end in [("2021-02-01", "2025-01-01"), ("2025-01-01", "2025-06-30"), ("2020-12-31", "2024-12-31")]:
        with pytest.raises(ValueError, match="NIÊM PHONG"):
            check_period(start, end)
    assert check_period("2025-01-01", "2025-06-30", out_of_sample=True)[1] == pd.Timestamp("2025-06-30")
    with pytest.raises(ValueError):
        check_period("2024-12-31", "2024-01-01")


def _dust_cost(real_cost):
    """trade_cost giả: thêm 1e-7 đồng vào mỗi lệnh mua để tiền mặt âm cực nhỏ."""
    def fake(side, notional, costs):
        c = real_cost(side, notional, costs)
        if side == "buy":
            c = {**c, "fee": c["fee"] + 1e-7, "total": c["total"] + 1e-7}
        return c
    return fake


def test_negative_cash_raises_in_real_mode(monkeypatch):
    # 10.000.000 đ, giá 10.000, tỷ trọng 1 → đúng 1.000 CP, tiền dư 0; thêm 1e-7 đ chi phí → tiền −1e-7.
    monkeypatch.setattr(backtest_module, "trade_cost", _dust_cost(trade_cost))
    px = const_prices(["A"])
    with pytest.raises(AssertionError, match="Tiền mặt âm"):
        run(weights({T1: {"A": 1.0}}, ["A"]), market(px), zero_costs=True)


def test_negative_cash_dust_zeroed_only_in_frictionless(monkeypatch):
    monkeypatch.setattr(backtest_module, "trade_cost", _dust_cost(trade_cost))
    px = const_prices(["A"])
    bt = run(weights({T1: {"A": 1.0}}, ["A"]), market(px), frictionless=True)
    assert (bt["nav"]["cash"] >= 0).all() and bt["nav"].loc[D0, "cash"] == 0.0


def test_rejects_leverage_and_nonzero_cash_return():
    px = const_prices(["A"])
    with pytest.raises(ValueError):
        run(weights({T1: {"A": 1.2}}, ["A"]), market(px))
    cfg = bt_cfg()
    cfg["cash_return"] = 0.01
    with pytest.raises(NotImplementedError):
        run(weights({T1: {"A": 1.0}}, ["A"]), market(px), cfg=cfg)
