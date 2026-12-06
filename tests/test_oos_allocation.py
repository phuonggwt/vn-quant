"""Test dựng lại giá trị vị thế (scripts/oos_allocation.py) bằng dữ liệu tổng hợp; không đọc dữ liệu thật."""

import numpy as np
import pandas as pd
import pytest

from scripts import oos_allocation as al


def _trades(rows):
    return pd.DataFrame(rows, columns=["date", "ticker", "side", "qty", "price"])


def test_reconstruct_values_follows_backtest_accounting():
    d = pd.bdate_range("2025-01-01", periods=4)
    rets = pd.DataFrame({"A": [np.nan, 0.10, np.nan, -0.5], "B": [0.0, 0.0, 0.2, 0.0]}, index=d)
    tr = _trades([(d[1], "A", "buy", 100, 10.0),      # mua sau khi định giá phiên d1
                  (d[2], "A", "sell", 50, 11.0),      # lợi suất NaN → 0, bán một phần
                  (d[2], "B", "buy", 10, 5.0),
                  (d[3], "A", "sell", 25, 11.0)])     # giá trị sau lợi suất −50% = 225 < 275 → bán hết, không âm
    v = al.reconstruct_values(tr, rets, d)
    assert v.loc[d[0]].tolist() == [0.0, 0.0]
    assert v.loc[d[1], "A"] == pytest.approx(1000.0)            # lợi suất d1 áp TRƯỚC lệnh mua
    assert v.loc[d[2], "A"] == pytest.approx(450.0) and v.loc[d[2], "B"] == pytest.approx(50.0)
    assert v.loc[d[3], "A"] == 0.0 and v.loc[d[3], "B"] == pytest.approx(50.0)


def test_reconstruct_values_dust_after_full_sale_is_zero():
    d = pd.bdate_range("2025-01-01", periods=2)
    rets = pd.DataFrame({"A": [0.0, 0.0]}, index=d)
    tr = _trades([(d[0], "A", "buy", 1234.56789, 10.0),
                  (d[1], "A", "sell", 1234.5678, 10.0)])   # qty bị làm tròn khi lưu CSV: dư 0,00009 CP
    assert al.reconstruct_values(tr, rets, d).loc[d[1], "A"] == 0.0
    tr2 = _trades([(d[0], "A", "buy", 1000, 10.0), (d[1], "A", "sell", 999, 10.0)])
    assert al.reconstruct_values(tr2, rets, d).loc[d[1], "A"] == pytest.approx(10.0)  # 1 CP còn lại: giữ


def test_reconstruct_values_errors():
    d = pd.bdate_range("2025-01-01", periods=2)
    rets = pd.DataFrame({"A": [0.0, 0.0]}, index=d)
    with pytest.raises(ValueError, match="Thiếu lợi suất"):
        al.reconstruct_values(_trades([(d[1], "Z", "buy", 1, 1.0)]), rets, d)
    with pytest.raises(ValueError, match="ngoài lịch"):
        al.reconstruct_values(_trades([(pd.Timestamp("2030-01-01"), "A", "buy", 1, 1.0)]), rets, d)


def test_check_against_nav():
    d = pd.bdate_range("2025-01-01", periods=2)
    vals = pd.DataFrame({"A": [0.0, 90.0], "B": [0.0, 5.0]}, index=d)
    nav, cash = pd.Series([100.0, 100.0], index=d), pd.Series([100.0, 5.0], index=d)
    assert al.check_against_nav(vals, nav, cash) == 0.0
    with pytest.raises(ValueError, match="lệch"):
        al.check_against_nav(vals, nav, pd.Series([100.0, 4.0], index=d))
