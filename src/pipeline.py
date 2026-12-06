"""Đường nạp dùng chung cho các script báo cáo: dữ liệu đã xử lý → tỷ trọng cuối (tầng 4 × 5) → thị trường (tầng 6).

Niêm phong: load_tables(end) cắt mọi bảng theo ngày ở `end` NGAY sau khi đọc, trước mọi tính toán; ngày hủy niêm yết
sau `end` bị bỏ (không dùng thông tin tương lai). Người gọi phải qua backtest.check_period trước.
Logic giữ đúng như scripts/backtest_report.py của mốc 6 (khớp số liệu mốc 6).
"""

import pandas as pd

from src.backtest import load_backtest_config, make_market
from src.config import load_market_config
from src.data import flags as trade_flags
from src.data import returns, to_wide, universe
from src.loaders import PROCESSED_DIR, load_processed
from src.portfolio import load_portfolio_config, monthly_portfolios
from src.risk_control import load_risk_control_config, monthly_risk_control
from src.risk_model import load_risk_config, monthly_cov
from src.signals import load_signal_config, month_end_dates

TABLES = ["bars", "bars_extra", "listings", "index_membership", "index_close", "index_rejected"]


def load_configs() -> dict:
    """Đọc mọi cấu hình dùng cho backtest; kiểm tra các ràng buộc chéo giữa file."""
    cfg = {
        "backtest": load_backtest_config(),
        "market": load_market_config(),
        "risk_control": load_risk_control_config(),
        "portfolio": load_portfolio_config(),
        "signals": load_signal_config(),
        "risk": load_risk_config(),
    }
    if cfg["risk_control"]["cash_return"] != cfg["backtest"]["cash_return"]:
        raise ValueError("cash_return của backtest.yaml và risk_control.yaml khác nhau.")
    if cfg["signals"]["universe_index"] != cfg["risk"]["universe_index"]:
        raise ValueError("Rổ của tín hiệu và của Σ khác nhau.")
    return cfg


def load_tables(end, cfg: dict, in_dir=PROCESSED_DIR) -> dict:
    """Đọc bảng đã xử lý và CẮT ở `end` ngay khi đọc. Trả thêm close_raw, close_adj (bảng rộng) và cal.

    Phiên cuối sau khi cắt phải thuộc tháng của `end` (tháng cuối trọn vẹn), ngược lại ValueError.
    """
    end = pd.Timestamp(end)
    t = load_processed(TABLES, in_dir)
    out = {
        "bars": t["bars"][t["bars"]["date"] <= end].reset_index(drop=True),
        "bars_extra": t["bars_extra"][t["bars_extra"]["date"] <= end].reset_index(drop=True),
        "index_close": t["index_close"][t["index_close"].index <= end],
        "index_rejected": t["index_rejected"][t["index_rejected"]["date"] <= end],
        "index_membership": t["index_membership"],
    }
    listings = t["listings"].copy()
    listings.loc[listings["delist_date"] > end, "delist_date"] = pd.NaT  # không dùng thông tin sau end
    out["listings"] = listings
    wide = to_wide(out["bars"], cfg["market"])
    out["close_adj"], out["close_raw"] = wide["close_adj"], wide["close_raw"]
    out["cal"] = out["close_adj"].index
    if out["cal"][-1].to_period("M") != end.to_period("M"):
        raise ValueError(f"Phiên cuối dữ liệu sau khi cắt là {out['cal'][-1].date()}, không thuộc tháng {end:%m/%Y}.")
    return out


def signal_dates(cal, start, end) -> pd.DatetimeIndex:
    """Phiên cuối tháng t mà tháng sau (tháng khớp lệnh) nằm trong [tháng start, tháng end]."""
    ends = month_end_dates(cal)
    fwd = ends.to_period("M") + 1
    return ends[(fwd >= pd.Timestamp(start).to_period("M")) & (fwd <= pd.Timestamp(end).to_period("M"))]


def point_in_time_universe(tables: dict, dates, cfg: dict) -> pd.DataFrame:
    """Rổ theo thời điểm (data.universe) tại các ngày tín hiệu — vũ trụ ĐÚNG."""
    return universe(tables["index_membership"], dates, cfg["risk"]["universe_index"])


def strategy_weights(tables: dict, univ: pd.DataFrame, cfg: dict, strategies: dict | None = None) -> dict:
    """Tỷ trọng cuối của từng chiến lược tại các ngày của `univ`: tầng 4 (mốc 4, Σ Ledoit–Wolf) × exposure
    tầng 5 (mốc 5, Σ EWMA). strategies mặc định = backtest.yaml. Chỉ dùng close_adj ≤ từng ngày tín hiệu.

    Trả {"weights": {key: DataFrame}, "close": close_adj theo cột của univ, "portfolios": kết quả monthly_portfolios}.
    """
    strategies = cfg["backtest"]["strategies"] if strategies is None else strategies
    close = tables["close_adj"].reindex(columns=univ.columns)
    daily = returns(close)
    port = monthly_portfolios(close, univ, cfg["signals"], cfg["risk"], cfg["portfolio"])
    covs = monthly_cov(close, univ, cfg["risk"], methods=("ewma",))["ewma"]
    sigmas = {d: covs[d]["sigma"] for d in univ.index}
    weights = {}
    for key, s in strategies.items():
        res = monthly_risk_control(daily, port["weights"][(s["universe"], s["method"])], sigmas, cfg["risk"],
                                   cfg["risk_control"], vol_target=s["vol_target"])
        weights[key] = res["weights"]
    return {"weights": weights, "close": close, "portfolios": port}


def build_market(tables: dict, tickers, cfg: dict) -> dict:
    """Dữ liệu thị trường cho run_backtest trên các mã `tickers`: close thô, close_adj, cờ trần/sàn/tạm ngừng
    (data.flags), ADV từ bars_extra[adv_source], ngày hủy niêm yết (≤ end)."""
    bcfg, mcfg = cfg["backtest"], cfg["market"]
    tickers = pd.Index(tickers)
    cal = tables["cal"]
    value = tables["bars_extra"].pivot(index="date", columns="ticker", values=bcfg["adv_source"]).reindex(
        index=cal, columns=tickers)
    fl = trade_flags(tables["bars"], tables["listings"], mcfg)
    delist = tables["listings"].set_index("ticker")["delist_date"].reindex(tickers)
    return make_market(tables["close_raw"].reindex(columns=tickers), tables["close_adj"].reindex(columns=tickers),
                       value, mcfg["liquidity"]["adv_window"], fl, delist)
