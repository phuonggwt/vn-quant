"""Kiểm tra src/signals.py: tính tay, ngưỡng min_obs, chống look-ahead, lọc rổ theo thời điểm."""

import numpy as np
import pandas as pd
import pytest

from src.signals import (
    cross_sectional_zscore,
    load_signal_config,
    low_vol,
    momentum_12_1,
    month_end_dates,
    monthly_signals,
)


def _wide(data: dict, start="2024-01-01") -> pd.DataFrame:
    n = len(next(iter(data.values())))
    dates = pd.bdate_range(start, periods=n, name="date")
    return pd.DataFrame(data, index=dates, dtype="float64")


# ---------------------------------------------------------------------------
# Cấu hình
# ---------------------------------------------------------------------------


def test_config_fixed_params():
    cfg = load_signal_config()
    assert cfg["momentum"] == {"lookback": 252, "skip": 21}
    assert cfg["low_vol"] == {"window": 252}
    assert cfg["min_obs"] == 200
    assert cfg["universe_index"] == "VN30"


# ---------------------------------------------------------------------------
# Tính tay
# ---------------------------------------------------------------------------


def test_momentum_hand_computed():
    # lookback=4, skip=1 → cửa sổ 3 lợi suất (phiên t−3 … t−1), min_obs=2.
    px = _wide({"A": [100, 110, 99, 120, 132, 66]})
    mom = momentum_12_1(px, lookback=4, skip=1, min_obs=2)["A"]
    assert np.isnan(mom.iloc[0]) and np.isnan(mom.iloc[1])
    assert np.isnan(mom.iloc[2])  # chỉ 1 lợi suất hợp lệ (r1) < min_obs
    assert mom.iloc[3] == pytest.approx(99 / 100 - 1)  # r1, r2: close[2]/close[0] − 1
    assert mom.iloc[4] == pytest.approx(120 / 100 - 1)  # close[3]/close[0] − 1
    assert mom.iloc[5] == pytest.approx(132 / 110 - 1)  # close[4]/close[1] − 1 (bỏ phiên cuối)


def test_momentum_suspension_merges_gap():
    # Ngày 1 tạm ngừng (NaN): lợi suất ngày 2 gộp 100 → 121; momentum vẫn = tỷ số giá hai đầu.
    px = _wide({"B": [100, np.nan, 121, 133.1, 140, 150]})
    mom = momentum_12_1(px, lookback=4, skip=1, min_obs=2)["B"]
    assert mom.iloc[4] == pytest.approx(133.1 / 100 - 1)  # lợi suất hợp lệ: ngày 2, 3 → đủ 2
    assert mom.iloc[3] == pytest.approx(np.nan, nan_ok=True)  # chỉ có lợi suất ngày 2


def test_low_vol_hand_computed():
    px = _wide({"A": [100, 110, 99, 120]})
    lv = low_vol(px, window=3, min_obs=2)["A"]
    assert np.isnan(lv.iloc[0]) and np.isnan(lv.iloc[1])  # < 2 lợi suất
    r1, r2, r3 = 0.1, -0.1, 120 / 99 - 1
    assert lv.iloc[2] == pytest.approx(-np.sqrt((0.1**2 + 0.1**2) / 1))  # mean 0, ddof=1
    m = (r1 + r2 + r3) / 3
    assert lv.iloc[3] == pytest.approx(-np.sqrt(((r1 - m) ** 2 + (r2 - m) ** 2 + (r3 - m) ** 2) / 2))


def test_min_obs_threshold():
    rng = np.random.default_rng(0)
    px = _wide({"A": 100 * np.cumprod(1 + rng.normal(0, 0.02, 12))})
    # momentum lookback=10, skip=2: tại vị trí p có p−2 lợi suất hợp lệ (p ≤ 10).
    mom = momentum_12_1(px, lookback=10, skip=2, min_obs=5)["A"]
    assert np.isnan(mom.iloc[6]) and not np.isnan(mom.iloc[7])
    # low_vol window=8: tại vị trí p có p lợi suất hợp lệ (p ≤ 8).
    lv = low_vol(px, window=8, min_obs=5)["A"]
    assert np.isnan(lv.iloc[4]) and not np.isnan(lv.iloc[5])


def test_cross_sectional_zscore():
    raw = pd.DataFrame(
        [[3.0, 1.0, 2.0], [1.0, 1.0, 2.0], [5.0, np.nan, np.nan], [np.nan, 7.0, 9.0]],
        columns=["A", "B", "C"],
    )
    z = cross_sectional_zscore(raw)
    s = np.sqrt(2 / 3)
    np.testing.assert_allclose(z.iloc[0], [1 / s, -1 / s, 0.0])
    # hạng trùng: [1.5, 1.5, 3], mean 2, std ddof=0 = sqrt(0.5)
    np.testing.assert_allclose(z.iloc[1], [-0.5 / np.sqrt(0.5), -0.5 / np.sqrt(0.5), 1 / np.sqrt(0.5)])
    assert z.iloc[2].isna().all()  # chỉ 1 giá trị
    np.testing.assert_allclose(z.iloc[3].to_numpy(), [np.nan, -1.0, 1.0])


def test_month_end_dates():
    dates = pd.DatetimeIndex(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-28", "2024-03-01"])
    assert list(month_end_dates(dates)) == list(pd.DatetimeIndex(["2024-01-31", "2024-02-28", "2024-03-01"]))


# ---------------------------------------------------------------------------
# Chống look-ahead và rổ theo thời điểm
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def market():
    """300 phiên × 5 mã, có tạm ngừng và mã niêm yết muộn; tham số thật từ config."""
    rng = np.random.default_rng(1)
    n = 320
    dates = pd.bdate_range("2023-01-02", periods=n, name="date")
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0, 0.02, (n, 5)), axis=0),
                      index=dates, columns=list("ABCDE"))
    px.iloc[100:110, 1] = np.nan  # B tạm ngừng 10 phiên
    px.iloc[:60, 4] = np.nan  # E niêm yết muộn → thiếu min_obs ở các tháng đầu
    ends = month_end_dates(dates)
    univ = pd.DataFrame(True, index=ends, columns=list("ABCDE"))
    univ.loc[ends[-3:], "C"] = False  # C bị loại khỏi rổ 3 tháng cuối
    return px, univ, load_signal_config()


def _corrupt_after(px: pd.DataFrame, d) -> pd.DataFrame:
    rng = np.random.default_rng(99)
    bad = px.copy()
    after = bad.index > d
    garbage = rng.uniform(1e-3, 1e6, (after.sum(), bad.shape[1]))
    garbage[rng.random(garbage.shape) < 0.2] = np.nan
    bad.loc[after] = garbage
    return bad


def test_future_corruption_does_not_change_signals(market):
    px, univ, cfg = market
    d = univ.index[-3]  # phiên cuối một tháng, còn 2 tháng sau đó
    bad = _corrupt_after(px, d)
    m = cfg["momentum"]

    for f in (lambda p: momentum_12_1(p, m["lookback"], m["skip"], cfg["min_obs"]),
              lambda p: low_vol(p, cfg["low_vol"]["window"], cfg["min_obs"])):
        good, broken = f(px).loc[:d], f(bad).loc[:d]
        assert good.loc[d].notna().sum() >= 3  # có giá trị thật để so
        pd.testing.assert_frame_equal(good, broken)

    good, broken = monthly_signals(px, univ, cfg), monthly_signals(bad, univ, cfg)
    for name in good:
        assert good[name].loc[d].notna().sum() >= 3
        pd.testing.assert_frame_equal(good[name].loc[:d], broken[name].loc[:d])


def test_out_of_basket_has_no_signal(market):
    px, univ, cfg = market
    out = monthly_signals(px, univ, cfg)
    d = univ.index[-1]
    for name in out:
        assert np.isnan(out[name].loc[d, "C"])
        assert not np.isnan(out[name].loc[univ.index[-4], "C"])  # tháng trước đó còn trong rổ

    # z-score chỉ tính trong rổ: đổi giá mã ngoài rổ không làm đổi z của mã khác.
    px2 = px.copy()
    px2["C"] = px2["C"] * np.linspace(1, 3, len(px2))
    out2 = monthly_signals(px2, univ, cfg)
    for name in ("momentum", "low_vol"):
        pd.testing.assert_series_equal(out[name].loc[d], out2[name].loc[d])
        inside = out[f"{name}_raw"].loc[d].drop("C")
        pd.testing.assert_series_equal(
            out[name].loc[d].drop("C"), cross_sectional_zscore(inside.to_frame().T).iloc[0], check_names=False)


def test_ticker_without_prices_in_universe_is_nan(market):
    px, univ, cfg = market
    univ2 = univ.assign(ZZZ=True)  # mã trong rổ nhưng không có dữ liệu giá
    out = monthly_signals(px, univ2, cfg)
    assert out["momentum"]["ZZZ"].isna().all()
    assert list(out["momentum"].columns) == list(univ2.columns)


def test_insufficient_history_is_nan(market):
    px, univ, cfg = market
    out = monthly_signals(px, univ, cfg)
    # tháng đầu tiên: < 200 lợi suất cho mọi mã → NaN cả hàng
    assert out["momentum_raw"].iloc[0].isna().all()
    assert out["low_vol_raw"].iloc[0].isna().all()
