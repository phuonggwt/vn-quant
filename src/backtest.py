"""Tầng 6: backtest theo luật giao dịch Việt Nam, mô phỏng theo ngày.

Quy ước thời gian (chống look-ahead):
- Tỷ trọng cuối (tầng 4 × exposure tầng 5) tính tại phiên cuối tháng t, chỉ dùng thông tin ≤ t.
- Lệnh đặt và khớp tại giá ĐÓNG CỬA phiên giao dịch đầu tiên SAU t (d0). Không bao giờ khớp ở t.
- Số CP mục tiêu tính bằng NAV và close thô của chính d0 (lý tưởng hóa lệnh ATC — ghi trong báo cáo).

Kế toán vị thế (giả định đã chốt mốc 6):
- Mỗi mã giữ giá trị V_i. Mỗi phiên V_i ← V_i·(1 + r_i), r_i = data.returns(close_adj) (gồm cổ tức, chia tách;
  NaN → 0; phiên quay lại sau tạm ngừng mang lợi suất gộp). Cổ tức tiền và cổ phiếu coi như tái đầu tư ngay vào
  chính mã tại ngày GDKHQ; KHÔNG trừ thuế cổ tức (không tách được tiền / cổ phiếu từ hệ số điều chỉnh gộp).
- Số CP tương đương h_i = V_i / close thô (có thể lẻ sau sự kiện quyền). Lệnh q CP ở giá P: mua V_i += q·P,
  bán V_i −= q·P. Số lượng và giá trị lệnh theo giá THÔ; định giá và lãi/lỗ theo close_adj.
- Phí môi giới, thuế bán, trượt giá: ba tham số riêng, cùng tính trên q × close thô; trượt là chi phí, không đổi
  giá khớp. Tiền bán dùng mua ngay cùng ngày (bán trước, mua sau).

Luật khớp lệnh (mỗi phiên, theo thứ tự): cập nhật giá trị → bán bắt buộc mã hủy niêm yết → (nếu d0) tạo lệnh mới
→ bán → mua → hủy lệnh hết hạn. Chặn: tạm ngừng / không có giá, không có giao dịch (volume 0), bán ở giá sàn,
mua ở giá trần, T+2, thanh khoản (≤ max_pct_adv × ADV mỗi mã mỗi phiên), thiếu tiền (mua). Phần chưa khớp được
thử lại tối đa `retry_sessions` phiên sau d0, giữ nguyên số CP còn lại; hết hạn → hủy.

Tham số: config/backtest.yaml + config/market.yaml (phí, thuế, lô, T+2, thanh khoản). Không tối ưu.
"""

import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.data import returns

DEFAULT_BACKTEST_CONFIG = Path(__file__).resolve().parents[1] / "config" / "backtest.yaml"
# Giai đoạn trong mẫu (CLAUDE.md). Sau IN_SAMPLE[1] là ngoài mẫu, NIÊM PHONG.
IN_SAMPLE = (pd.Timestamp("2021-02-01"), pd.Timestamp("2024-12-31"))

# Lý do chặn / cắt lệnh (khóa tiếng Anh trong dữ liệu; nhãn tiếng Việt cho báo cáo).
REASON_LABELS = {
    "suspended": "tạm ngừng / không có giá",
    "no_trade": "không có giao dịch",
    "ceiling": "giá trần (mua)",
    "floor": "giá sàn (bán)",
    "settlement": "T+2",
    "liquidity": "thanh khoản (ADV)",
    "cash": "thiếu tiền mặt",
}
_EPS_LOT = 1e-9          # dung sai khi làm tròn xuống theo lô (sai số dấu phẩy động)
_WEIGHT_TOL = 1e-9       # dung sai tổng tỷ trọng ≤ 1
_CASH_SAFETY = 1e-12     # co thêm khi thiếu tiền để tổng tiền mua không vượt tiền mặt do sai số làm tròn
_FRICTIONLESS_DUST = 1e-9  # chỉ chế độ frictionless: tiền âm nhỏ hơn 1e-9 × NAV là sai số dấu phẩy động → 0


def load_backtest_config(path=None) -> dict:
    """Đọc tham số backtest (mặc định config/backtest.yaml)."""
    path = DEFAULT_BACKTEST_CONFIG if path is None else Path(path)
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def check_period(start, end, out_of_sample: bool = False, in_sample=IN_SAMPLE) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Rào niêm phong: kiểm tra khoảng chạy TRƯỚC khi đọc dữ liệu.

    Không có cờ out_of_sample → khoảng phải nằm trong [in_sample[0], in_sample[1]], ngược lại ValueError.
    Cờ out_of_sample chỉ dùng ở mốc 7, khi người dùng yêu cầu rõ "chạy ngoài mẫu". Trả (start, end) dạng Timestamp.
    """
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if end < start:
        raise ValueError(f"Ngày kết thúc {end.date()} trước ngày bắt đầu {start.date()}.")
    if not out_of_sample and (start < in_sample[0] or end > in_sample[1]):
        raise ValueError(f"Khoảng {start.date()} → {end.date()} ra ngoài giai đoạn trong mẫu "
                         f"{in_sample[0].date()} → {in_sample[1].date()}; ngoài mẫu đang NIÊM PHONG (cần cờ "
                         "out_of_sample, chỉ khi người dùng yêu cầu 'chạy ngoài mẫu').")
    return start, end


# ---------------------------------------------------------------------------
# Chi phí, ADV, lịch tái cân bằng
# ---------------------------------------------------------------------------


def cost_params(market_cfg: dict, bt_cfg: dict, zero_costs: bool = False) -> dict:
    """Tỷ lệ chi phí: buy_fee, sell_fee, sell_tax (market.yaml) và slippage (backtest.yaml). zero_costs → mọi tỷ lệ 0."""
    fees = market_cfg["fees"]
    out = {
        "buy_fee": float(fees["buy_fee"]),
        "sell_fee": float(fees["sell_fee"]),
        "sell_tax": float(fees["sell_tax"]),
        "slippage": float(bt_cfg["slippage"]),
    }
    if any(v < 0 for v in out.values()):
        raise ValueError(f"Tỷ lệ chi phí phải ≥ 0: {out}")
    return {k: 0.0 for k in out} if zero_costs else out


def trade_cost(side: str, notional: float, costs: dict) -> dict:
    """Chi phí của một lệnh khớp giá trị `notional` (= số CP × close thô).

    Mua: phí = notional·buy_fee, thuế = 0, trượt = notional·slippage.
    Bán: phí = notional·sell_fee, thuế = notional·sell_tax, trượt = notional·slippage.
    """
    if side == "buy":
        fee, tax = notional * costs["buy_fee"], 0.0
    elif side == "sell":
        fee, tax = notional * costs["sell_fee"], notional * costs["sell_tax"]
    else:
        raise ValueError(f"side phải là 'buy' hoặc 'sell', nhận {side!r}")
    slip = notional * costs["slippage"]
    return {"fee": fee, "tax": tax, "slippage": slip, "total": fee + tax + slip}


def adv_table(value: pd.DataFrame, window: int) -> pd.DataFrame:
    """ADV(d) = TB giá trị khớp của các phiên có dữ liệu trong `window` phiên lịch chung d−window … d−1.

    Không gồm phiên d (lệnh ATC đặt trong phiên chưa biết giá trị cả ngày). Ô NaN (tạm ngừng) bị bỏ qua;
    không có phiên nào có dữ liệu → NaN (lệnh bị chặn "thanh khoản"). Chỉ dùng dữ liệu < d.
    """
    if not value.index.is_monotonic_increasing:
        raise ValueError("value phải có index ngày tăng dần.")
    if window < 1:
        raise ValueError(f"window phải ≥ 1, nhận {window}.")
    return value.shift(1).rolling(window, min_periods=1).mean()


def rebalance_schedule(signal_dates, calendar, start, end) -> pd.Series:
    """Lịch khớp lệnh: mỗi ngày tín hiệu t → d0 = phiên đầu tiên của `calendar` SAU t.

    Chỉ giữ d0 trong [start, end]. Trả Series index = d0 (tăng dần), giá trị = t. Hai t cùng d0 → lỗi.
    """
    calendar = pd.DatetimeIndex(calendar)
    if not calendar.is_monotonic_increasing or calendar.has_duplicates:
        raise ValueError("calendar phải tăng dần và không trùng.")
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    rows = {}
    for t in pd.DatetimeIndex(signal_dates):
        pos = calendar.searchsorted(t, side="right")
        if pos >= len(calendar):
            continue
        d0 = calendar[pos]
        if start <= d0 <= end:
            if d0 in rows:
                raise ValueError(f"Hai ngày tín hiệu cùng khớp ở {d0.date()}.")
            rows[d0] = t
    out = pd.Series(rows, dtype="datetime64[ns]", name="signal_date")
    out.index = pd.DatetimeIndex(out.index, name="exec_date")
    return out.sort_index()


def make_market(close_raw: pd.DataFrame, close_adj: pd.DataFrame, value: pd.DataFrame, adv_window: int,
                flags: dict | None = None, delist_date: pd.Series | None = None) -> dict:
    """Gom dữ liệu thị trường dạng rộng (ngày × mã, cùng lịch) cho run_backtest.

    flags: dict từ data.flags (no_bar, no_trade, at_floor, at_ceiling); thiếu → False. delist_date: Series mã →
    phiên giao dịch cuối (NaT = còn niêm yết). ADV = adv_table(value, adv_window).
    """
    cal = close_raw.index
    if not cal.is_monotonic_increasing or cal.has_duplicates:
        raise ValueError("close_raw phải có index ngày tăng dần, không trùng.")
    if not close_adj.index.equals(cal) or not value.index.equals(cal):
        raise ValueError("close_raw, close_adj, value phải cùng lịch ngày.")
    flags = flags or {}
    out = {
        "close_raw": close_raw,
        "close_adj": close_adj,
        "adv": adv_table(value.reindex(columns=close_raw.columns), adv_window),
        "delist_date": (delist_date if delist_date is not None else pd.Series(dtype="datetime64[ns]")),
    }
    for key in ("no_bar", "no_trade", "at_floor", "at_ceiling"):
        f = flags.get(key)
        out[key] = (pd.DataFrame(False, index=cal, columns=close_raw.columns) if f is None
                    else f.reindex(index=cal, columns=close_raw.columns, fill_value=False).astype(bool))
    return out


# ---------------------------------------------------------------------------
# Bộ máy mô phỏng
# ---------------------------------------------------------------------------


def _floor_lot(x: float, lot: float | None) -> float:
    """Làm tròn xuống theo lô; lot None (frictionless) → giữ số thực, âm → 0."""
    if x <= 0:
        return 0.0
    if lot is None:
        return float(x)
    return float(math.floor(x / lot + _EPS_LOT) * lot)


def _check_weights(weights: pd.DataFrame) -> None:
    if weights.isna().any().any() or (weights < 0).any().any():
        raise ValueError("Tỷ trọng phải không âm và không NaN.")
    over = weights.sum(axis=1) > 1.0 + _WEIGHT_TOL
    if over.any():
        raise ValueError(f"Tổng tỷ trọng > 1 (không đòn bẩy) ở: {list(weights.index[over].date)}")


def run_backtest(weights: pd.DataFrame, market: dict, bt_cfg: dict, market_cfg: dict, start, end, *,
                 zero_costs: bool = False, frictionless: bool = False) -> dict:
    """Mô phỏng theo ngày danh mục chỉ mua, tái cân bằng theo `weights`.

    weights: tỷ trọng cuối tại các ngày tín hiệu (ngày × mã, ≥ 0, tổng ≤ 1, phần còn lại tiền mặt lợi suất 0).
    market: make_market(...). start, end: khoảng ngày khớp lệnh và NAV (bao gồm); không đọc giá sau `end`.
    zero_costs: chi phí = 0, giữ mọi luật (lợi suất gộp). frictionless: chi phí = 0, số CP thực (không lô),
    không trần/sàn/ADV/T+2 — chỉ để đối chiếu với lợi suất gộp mốc 4/5 (vẫn cần có giá để khớp).

    NAV bắt đầu ở phiên s liền trước d0 đầu tiên, bằng vốn ban đầu (toàn tiền mặt).
    Trả dict:
      nav: DataFrame theo ngày s … end: nav, cash, positions_value, exposure, n_positions, buy_value, sell_value,
           fee, tax, slippage, cost;
      trades: lệnh khớp (date, ticker, side, qty, price, notional, fee, tax, slippage, order_date, kind);
      blocked: mỗi lần lệnh không khớp đủ trong một phiên (date, ticker, side, reason, wanted, filled, order_date);
      orders: mỗi lệnh (order_date, ticker, side, requested, filled, status, close_date, reason_last);
      schedule: lịch khớp (rebalance_schedule).
    """
    if bt_cfg["cash_return"] != 0:
        raise NotImplementedError(f"Chỉ hỗ trợ cash_return = 0, nhận {bt_cfg['cash_return']}.")
    _check_weights(weights)
    costs = cost_params(market_cfg, bt_cfg, zero_costs or frictionless)
    lot = None if frictionless else float(market_cfg["lot_size"])
    settle = int(market_cfg["settlement_days"])
    max_pct_adv = float(market_cfg["liquidity"]["max_pct_adv"])
    retry = int(bt_cfg["retry_sessions"])
    capital = float(bt_cfg["initial_capital"])
    buy_mult = 1.0 + costs["buy_fee"] + costs["slippage"]

    start, end = pd.Timestamp(start), pd.Timestamp(end)
    full_cal = market["close_raw"].index
    tickers = weights.columns
    missing = [d for d in weights.index if d not in full_cal]
    if missing:
        raise ValueError(f"Ngày tín hiệu không có trong lịch giao dịch: {missing[:5]}")
    cal = full_cal[full_cal <= end]  # không đọc dữ liệu sau end
    schedule = rebalance_schedule(weights.index, cal, start, end)
    if schedule.empty:
        raise ValueError(f"Không có lần khớp nào trong {start.date()} → {end.date()}.")
    first = cal.get_loc(schedule.index[0])
    if first == 0:
        raise ValueError("Cần ít nhất một phiên trước lần khớp đầu tiên (phiên khởi đầu NAV).")

    def wide(key):
        return market[key].reindex(index=cal, columns=tickers).to_numpy()

    price = wide("close_raw").astype("float64")
    rets = np.nan_to_num(returns(market["close_adj"].reindex(index=cal, columns=tickers)).to_numpy(), nan=0.0)
    adv = wide("adv").astype("float64")
    no_bar = wide("no_bar").astype(bool)
    no_trade = wide("no_trade").astype(bool)
    at_floor = wide("at_floor").astype(bool)
    at_ceiling = wide("at_ceiling").astype(bool)
    delist = market["delist_date"].reindex(tickers)
    delist_pos = {j: cal.get_loc(d) for j, d in enumerate(delist) if pd.notna(d) and d in cal and d >= cal[first]}
    exec_pos = {cal.get_loc(d0): t for d0, t in schedule.items()}

    n = len(tickers)
    value = np.zeros(n)
    cash = capital
    buy_log: list[list[tuple[int, float]]] = [[] for _ in range(n)]  # (phiên mua, số CP) để kiểm T+2
    orders: dict[int, dict] = {}
    order_rows, trade_rows, blocked_rows, nav_rows = [], [], [], []
    nav_rows.append({"date": cal[first - 1], "nav": capital, "cash": capital, "positions_value": 0.0,
                     "exposure": 0.0, "n_positions": 0, "buy_value": 0.0, "sell_value": 0.0,
                     "fee": 0.0, "tax": 0.0, "slippage": 0.0, "cost": 0.0})

    def close_order(j, status, date, reason=None):
        o = orders.pop(j)
        order_rows.append({"order_date": o["order_date"], "ticker": tickers[j], "side": o["side"],
                           "requested": o["requested"], "filled": o["filled"], "status": status,
                           "close_date": date, "reason_last": reason if reason else o.get("reason_last")})

    def tradable(k, j, side):
        """Lý do không khớp được cả lệnh hôm nay (None = khớp được)."""
        if np.isnan(price[k, j]) or (not frictionless and no_bar[k, j]):
            return "suspended"
        if frictionless:
            return None
        if no_trade[k, j]:
            return "no_trade"
        if side == "buy" and at_ceiling[k, j]:
            return "ceiling"
        if side == "sell" and at_floor[k, j]:
            return "floor"
        return None

    def adv_cap(k, j, qty, p):
        """Số CP tối đa theo thanh khoản (≥ qty → không ràng buộc)."""
        if frictionless:
            return qty
        cap_value = max_pct_adv * adv[k, j]
        if np.isnan(cap_value):
            return 0.0
        return qty if qty * p <= cap_value else _floor_lot(cap_value / p, lot)

    for k in range(first, len(cal)):
        d = cal[k]
        day = {"buy_value": 0.0, "sell_value": 0.0, "fee": 0.0, "tax": 0.0, "slippage": 0.0}

        def execute(j, side, qty, p, kind, order_date, sell_all=False):
            nonlocal cash
            notional = qty * p
            c = trade_cost(side, notional, costs)
            if side == "sell":
                value[j] = 0.0 if sell_all else value[j] - notional
                if value[j] < -1e-6:
                    raise AssertionError(f"Giá trị vị thế âm sau khi bán {tickers[j]} ngày {d.date()}.")
                value[j] = max(value[j], 0.0)
                cash += notional - c["total"]
                day["sell_value"] += notional
            else:
                value[j] += notional
                cash -= notional + c["total"]
                buy_log[j].append((k, qty))
                day["buy_value"] += notional
            for key in ("fee", "tax", "slippage"):
                day[key] += c[key]
            trade_rows.append({"date": d, "ticker": tickers[j], "side": side, "qty": qty, "price": p,
                               "notional": notional, "fee": c["fee"], "tax": c["tax"], "slippage": c["slippage"],
                               "order_date": order_date, "kind": kind})

        def block(j, side, reason, wanted, filled, order_date):
            blocked_rows.append({"date": d, "ticker": tickers[j], "side": side, "reason": reason,
                                 "wanted": wanted, "filled": filled, "order_date": order_date})
            if j in orders:
                orders[j]["reason_last"] = reason

        # 1. Định giá theo lợi suất close_adj.
        value *= 1.0 + rets[k]

        # 2. Mã hủy niêm yết đang giữ: bán hết ở close cuối, bỏ qua trần/sàn/ADV/T+2.
        for j, pos in delist_pos.items():
            if pos != k:
                continue
            if j in orders:
                close_order(j, "cancelled_delisted", d, "delisted")
            if value[j] > 0:
                p = price[k, j]
                if np.isnan(p):
                    raise ValueError(f"{tickers[j]} hủy niêm yết ngày {d.date()} nhưng không có close.")
                execute(j, "sell", value[j] / p, p, "delist", d, sell_all=True)

        # 3. Phiên khớp của kỳ mới: hủy lệnh cũ, tạo lệnh mới.
        if k in exec_pos:
            for j in list(orders):
                close_order(j, "cancelled_new_period", d, "new_period")
            w = weights.loc[exec_pos[k]].to_numpy(dtype="float64")
            nav_now = cash + value.sum()
            for j in range(n):
                if w[j] <= 0 and value[j] <= 0:
                    continue
                if j in delist_pos and delist_pos[j] < k:
                    if w[j] > 0:
                        block(j, "buy", "suspended", np.nan, 0.0, d)
                    continue
                o = {"order_date": d, "expiry": k + retry, "filled": 0.0, "weight": w[j], "reason_last": None}
                if w[j] <= 0:
                    o.update(side="sell", sell_all=True, remaining=np.nan, requested=np.nan)
                elif np.isnan(price[k, j]):
                    o.update(side=None, sell_all=False, remaining=np.nan, requested=np.nan)  # định cỡ sau
                else:
                    o.update(_size_order(w[j] * nav_now, value[j], price[k, j], lot))
                    if o["remaining"] <= 0:
                        continue
                orders[j] = o

        # Lệnh chưa định cỡ (mã không có giá ở d0): định cỡ ở phiên đầu có giá, theo NAV lúc đó.
        for j, o in list(orders.items()):
            if o["side"] is None and not np.isnan(price[k, j]):
                o.update(_size_order(o["weight"] * (cash + value.sum()), value[j], price[k, j], lot))
                if o["remaining"] <= 0:
                    close_order(j, "nothing_to_trade", d)

        # 4. Bán trước.
        for j, o in sorted(orders.items()):
            if o["side"] != "sell":
                continue
            p = price[k, j]
            held = value[j] / p if not np.isnan(p) and value[j] > 0 else 0.0
            wanted = held if o["sell_all"] else min(o["remaining"], held)
            if wanted <= 0:
                if o["sell_all"] or held <= 0:
                    close_order(j, "filled", d)
                continue
            reason = tradable(k, j, "sell")
            if reason:
                block(j, "sell", reason, wanted, 0.0, o["order_date"])
                continue
            qty, reason = wanted, None
            if not frictionless:
                locked = sum(q for kb, q in buy_log[j] if kb > k - settle)
                if held - locked < qty - _EPS_LOT:
                    qty, reason = _floor_lot(held - locked, lot), "settlement"
                capped = adv_cap(k, j, qty, p)
                if capped < qty:
                    qty, reason = capped, "liquidity"
            full = o["sell_all"] and qty >= held - _EPS_LOT
            if qty > 0:
                execute(j, "sell", held if full else qty, p, "rebalance", o["order_date"], sell_all=full)
                o["filled"] += held if full else qty
                if not o["sell_all"]:
                    o["remaining"] -= qty
            if reason:
                block(j, "sell", reason, wanted, qty, o["order_date"])
            if full or (not o["sell_all"] and o["remaining"] <= _EPS_LOT):
                close_order(j, "filled", d)

        # 5. Mua sau: lọc theo trạng thái và ADV, rồi co theo tiền mặt.
        wants = {}
        for j, o in sorted(orders.items()):
            if o["side"] != "buy":
                continue
            reason = tradable(k, j, "buy")
            if reason:
                block(j, "buy", reason, o["remaining"], 0.0, o["order_date"])
                continue
            qty = adv_cap(k, j, o["remaining"], price[k, j])
            wants[j] = (qty, "liquidity" if qty < o["remaining"] else None)
        need = sum(q * price[k, j] * buy_mult for j, (q, _) in wants.items())
        scale = 1.0 if need <= cash else max(cash, 0.0) / need * (1.0 - _CASH_SAFETY)
        for j, (qty, reason) in wants.items():
            o = orders[j]
            if scale < 1.0:
                q2 = _floor_lot(qty * scale, lot)
                if q2 < qty:
                    qty, reason = q2, "cash"
            if qty > 0:
                execute(j, "buy", qty, price[k, j], "rebalance", o["order_date"])
                o["filled"] += qty
                o["remaining"] -= qty
            if reason:
                block(j, "buy", reason, o["remaining"] + qty, qty, o["order_date"])
            if o["remaining"] <= _EPS_LOT:
                close_order(j, "filled", d)

        if frictionless and -_FRICTIONLESS_DUST * (cash + value.sum()) < cash < 0:
            # Bản đối chiếu: tỷ trọng tổng = 1, không lô → tiền dư đúng bằng 0, chỉ lệch do sai số dấu phẩy động.
            cash = 0.0
        if cash < 0:
            raise AssertionError(f"Tiền mặt âm ngày {d.date()}: {cash}")

        # 6. Lệnh hết hạn.
        for j, o in list(orders.items()):
            if k >= o["expiry"]:
                close_order(j, "partial_cancelled" if o["filled"] > 0 else "cancelled", d)

        # T+2: chỉ giữ các lần mua còn bị khóa.
        for j in range(n):
            if buy_log[j]:
                buy_log[j] = [(kb, q) for kb, q in buy_log[j] if kb > k - settle]

        pv = float(value.sum())
        nav = cash + pv
        nav_rows.append({"date": d, "nav": nav, "cash": cash, "positions_value": pv,
                         "exposure": pv / nav if nav > 0 else np.nan, "n_positions": int((value > 0).sum()),
                         **day, "cost": day["fee"] + day["tax"] + day["slippage"]})

    for j in list(orders):
        close_order(j, "open_at_end", cal[-1])

    nav_df = pd.DataFrame(nav_rows).set_index("date")
    trade_cols = ["date", "ticker", "side", "qty", "price", "notional", "fee", "tax", "slippage", "order_date",
                  "kind"]
    blocked_cols = ["date", "ticker", "side", "reason", "wanted", "filled", "order_date"]
    order_cols = ["order_date", "ticker", "side", "requested", "filled", "status", "close_date", "reason_last"]
    return {
        "nav": nav_df,
        "trades": pd.DataFrame(trade_rows, columns=trade_cols),
        "blocked": pd.DataFrame(blocked_rows, columns=blocked_cols),
        "orders": pd.DataFrame(order_rows, columns=order_cols),
        "schedule": schedule,
    }


def _size_order(target_value: float, held_value: float, p: float, lot: float | None) -> dict:
    """Lệnh đưa vị thế về mục tiêu: T = số CP mục tiêu làm tròn XUỐNG theo lô; Δ = T − h; |Δ| làm tròn xuống lô."""
    target = _floor_lot(target_value / p, lot)
    held = held_value / p
    delta = target - held
    qty = _floor_lot(abs(delta), lot)
    side = "buy" if delta > 0 else "sell"
    return {"side": side, "sell_all": False, "remaining": qty, "requested": qty, "target": target}


# ---------------------------------------------------------------------------
# Chỉ số hiệu quả
# ---------------------------------------------------------------------------


def nav_returns(nav: pd.Series) -> pd.Series:
    """Lợi suất ngày của một chuỗi NAV (bỏ ngày NAV trống; ngày sau khoảng trống gộp cả khoảng)."""
    s = nav.dropna()
    return (s / s.shift(1) - 1.0).iloc[1:]


def performance_summary(bt: dict, annualization: int) -> dict:
    """Tóm tắt một lần chạy run_backtest.

    - cagr = (NAV cuối / NAV đầu)^(ann / số lợi suất ngày) − 1; vol = std ngày (ddof 1) × √ann;
      sharpe = TB ngày × ann / vol (lãi suất phi rủi ro 0); max_drawdown = min(NAV / đỉnh trước đó − 1).
    - turnover_ann: ½ Σ_ngày (giá trị mua + bán) / NAV cuối ngày, chia số năm; KHÔNG tính phiên xây danh mục
      đầu tiên (turnover_ann_incl_initial có tính).
    - cost_ann (fee/tax/slippage): Σ chi phí ngày / NAV cuối ngày, chia số năm.
    - Số lệnh bị chặn theo lý do (số lần chặn/cắt theo phiên) và số lệnh theo trạng thái cuối.
    """
    nav_df = bt["nav"]
    nav = nav_df["nav"]
    r = nav_returns(nav)
    years = len(r) / annualization
    vol = float(r.std(ddof=1) * np.sqrt(annualization))
    first_exec = bt["schedule"].index[0]
    traded = (nav_df["buy_value"] + nav_df["sell_value"]) / nav_df["nav"]
    out = {
        "start": nav.index[0], "end": nav.index[-1], "n_days": len(r), "years": years,
        "nav_end": float(nav.iloc[-1]),
        "total_return": float(nav.iloc[-1] / nav.iloc[0] - 1.0),
        "cagr": float((nav.iloc[-1] / nav.iloc[0]) ** (1.0 / years) - 1.0),
        "vol": vol,
        "sharpe": float(r.mean() * annualization / vol) if vol > 0 else np.nan,
        "max_drawdown": float((nav / nav.cummax() - 1.0).min()),
        "turnover_ann": float(0.5 * traded[traded.index != first_exec].sum() / years),
        "turnover_ann_incl_initial": float(0.5 * traded.sum() / years),
        "exposure_mean": float(nav_df["exposure"].iloc[1:].mean()),
    }
    for key in ("fee", "tax", "slippage", "cost"):
        out[f"{key}_ann"] = float((nav_df[key] / nav_df["nav"]).sum() / years)
    out["cost_total"] = float(nav_df["cost"].sum())
    blocked = bt["blocked"]
    out["blocked"] = {reason: int((blocked["reason"] == reason).sum()) for reason in REASON_LABELS}
    orders = bt["orders"]
    out["orders"] = {s: int(c) for s, c in orders["status"].value_counts().items()}
    out["n_trades"] = len(bt["trades"])
    out["n_delist_sales"] = int((bt["trades"]["kind"] == "delist").sum())
    return out


def relative_stats(nav: pd.Series, nav_bench: pd.Series, annualization: int) -> dict:
    """So sánh với chuẩn trên các ngày CẢ HAI chuỗi NAV có giá trị (chuẩn thiếu ngày → lợi suất gộp qua khoảng).

    excess_cagr = CAGR − CAGR chuẩn (cùng khoảng); active_mean_ann = TB lợi suất chủ động ngày × ann;
    tracking_error = std lợi suất chủ động ngày (ddof 1) × √ann; info_ratio = active_mean_ann / tracking_error.
    """
    both = nav.notna() & nav_bench.reindex(nav.index).notna()
    a, b = nav[both], nav_bench.reindex(nav.index)[both]
    ra, rb = nav_returns(a), nav_returns(b)
    active = ra - rb
    years = len(active) / annualization
    te = float(active.std(ddof=1) * np.sqrt(annualization))
    cagr_a = (a.iloc[-1] / a.iloc[0]) ** (1.0 / years) - 1.0
    cagr_b = (b.iloc[-1] / b.iloc[0]) ** (1.0 / years) - 1.0
    act = float(active.mean() * annualization)
    return {"excess_cagr": float(cagr_a - cagr_b), "active_mean_ann": act, "tracking_error": te,
            "info_ratio": act / te if te > 0 else np.nan, "n_days": len(active)}


def holding_month_returns(nav: pd.Series, schedule: pd.Series) -> pd.Series:
    """Lợi suất NAV từ close phiên khớp d0 đến close phiên cuối cùng tháng của d0, theo ngày tín hiệu t.

    Cùng cửa sổ với evaluation.forward_month_returns (mốc 2–5) → dùng đối chiếu bản frictionless với lợi suất gộp.
    """
    out = {}
    for d0, t in schedule.items():
        month = nav.index[nav.index.to_period("M") == d0.to_period("M")]
        out[t] = float(nav[month[-1]] / nav[d0] - 1.0)
    return pd.Series(out, name="nav_return").rename_axis("date")
