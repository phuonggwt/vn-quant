"""Test các hàm phụ của scripts/oos_report.py (mốc 7b) — CHỈ dữ liệu tổng hợp và file cấu hình / báo cáo trong
mẫu đã commit; không đọc dữ liệu ngoài mẫu, không chạy main()."""

import sys

import numpy as np
import pandas as pd
import pytest

from scripts import oos_report as oos
from src.backtest import IN_SAMPLE, load_backtest_config


def nav_series(values, start="2025-01-02"):
    return pd.Series(np.asarray(values, dtype="float64"), index=pd.bdate_range(start, periods=len(values)), name="X")


# ---------------------------------------------------------------------------
# Rào bảo vệ
# ---------------------------------------------------------------------------


def test_cli_requires_out_of_sample_flag(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["oos_report.py"])
    with pytest.raises(SystemExit):
        oos.parse_args()
    monkeypatch.setattr(sys, "argv", ["oos_report.py", "--out-of-sample"])
    a = oos.parse_args()
    assert a.out_of_sample and a.rerun_reason is None


def test_fixed_period_constants():
    assert oos.OOS_START == IN_SAMPLE[1] + pd.Timedelta(days=1)
    assert oos.OOS_END > oos.OOS_START
    assert oos.IC_LAST_SIGNAL < oos.OOS_END


def test_git_lock():
    ok = dict(head="a" * 40, tag_commit="a" * 40, dirty=False, tag_object="t" * 40, remote_object="t" * 40)
    oos.check_git_lock(**ok)
    with pytest.raises(ValueError, match="HEAD"):
        oos.check_git_lock(**{**ok, "head": "b" * 40})
    with pytest.raises(ValueError, match="Working tree"):
        oos.check_git_lock(**{**ok, "dirty": True})
    with pytest.raises(ValueError, match="origin"):
        oos.check_git_lock(**{**ok, "remote_object": None})


def test_single_run_guard():
    empty = pd.DataFrame({"experiment": ["m6_backtest"], "timestamp": ["2026-12-05T22:00:00"]})
    assert oos.check_single_run(empty, None) == []
    with pytest.raises(ValueError, match="Chưa có lần chạy"):
        oos.check_single_run(empty, "bug X")
    ran = pd.concat([empty, pd.DataFrame({"experiment": ["m7b_oos"], "timestamp": ["2026-12-06T10:00:00"]})])
    with pytest.raises(ValueError, match="Đã chạy ngoài mẫu 1 lần"):
        oos.check_single_run(ran, None)
    with pytest.raises(ValueError):
        oos.check_single_run(ran, "   ")
    assert oos.check_single_run(ran, "sửa bug X") == ["2026-12-06T10:00:00"]


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------


def test_benchmark_nav_no_fill():
    level = nav_series([100, np.nan, 110, 121])
    nb = oos.benchmark_nav(level, level.index, 10.0)
    assert nb.iloc[0] == 10.0 and np.isnan(nb.iloc[1]) and nb.iloc[3] == pytest.approx(12.1)
    with pytest.raises(ValueError, match="khởi đầu"):
        oos.benchmark_nav(nav_series([np.nan, 1, 2]), nav_series([np.nan, 1, 2]).index, 10.0)


def test_classify_benchmark_gaps():
    nb = nav_series([1, np.nan, 1, np.nan, 1, 1])
    d = nb.index
    out = oos.classify_benchmark_gaps(nb, rejected_dates=[d[1]], declared_dates=[d[3], pd.Timestamp("2030-01-01")])
    assert out["kind"].tolist() == ["cach_ly", "khai_bao_thieu_dong"]  # ngày khai báo ngoài khoảng bị bỏ qua
    with pytest.raises(ValueError, match="chưa khai báo"):
        oos.classify_benchmark_gaps(nb, rejected_dates=[], declared_dates=[d[3]])
    with pytest.raises(ValueError, match="có điểm"):
        oos.classify_benchmark_gaps(nb, rejected_dates=[d[1]], declared_dates=[d[3], d[4]])


def test_longest_gap_and_spans():
    nb = nav_series([1, np.nan, 1, np.nan, np.nan, np.nan, 1, np.nan])
    g = oos.longest_gap(nb)
    assert g["sessions"] == 3 and g["first"] == nb.index[3] and g["last"] == nb.index[5]
    assert oos.gap_spans(nb) == [(nb.index[1], nb.index[1]), (nb.index[3], nb.index[5]), (nb.index[7], nb.index[7])]
    assert oos.longest_gap(nav_series([1, 2]))["sessions"] == 0


def test_benchmark_gaps_config_valid():
    gaps = oos.load_benchmark_gaps()
    assert set(gaps["index"]) <= set(oos.BENCHMARKS)
    # 16 phiên VN30 trong mẫu của mốc 6 không đổi
    vn30_is = gaps[(gaps["index"] == "VN30") & (gaps["date"] <= IN_SAMPLE[1])]
    assert len(vn30_is) == 16
    assert (gaps["date"].dt.dayofweek < 5).all()


# ---------------------------------------------------------------------------
# IC và so sánh
# ---------------------------------------------------------------------------


def test_ic_signal_dates_only_complete_forward_months():
    cal = pd.bdate_range("2024-12-02", "2025-03-27")  # tháng 3 chưa trọn
    out = oos.ic_signal_dates(cal, "2025-01-01", "2025-01-31")
    assert list(out) == [pd.Timestamp("2024-12-31"), pd.Timestamp("2025-01-31")]
    with pytest.raises(ValueError, match="trọn"):
        oos.ic_signal_dates(cal, "2025-01-01", "2025-02-28")  # tháng sau = tháng 3 thiếu


def test_var_key_matches_backtest_strategies():
    s = load_backtest_config()["strategies"]
    assert oos.var_key(s["core_ew"]) == ("core_equal_weight", "base")
    assert oos.var_key(s["mom_erc_vt"]) == ("momentum_erc", "vol_target")
    assert oos.var_key(s["mom_erc"]) == ("momentum_erc", "base")


def test_in_sample_values_and_comparison():
    strategies = {"x": {"universe": "core", "method": "erc", "vol_target": True}}
    metrics = pd.DataFrame({"strategy": ["x", "B"], "cagr": [0.1, 0.05], "vol": [0.2, 0.2], "sharpe": [0.5, 0.25],
                            "max_drawdown": [-0.3, -0.4]})
    summary = pd.DataFrame({"strategy": ["x", "x"], "run": ["net", "gross"], "cost_ann": [0.01, 0.0],
                            "turnover_ann": [1.5, 1.5]})
    var = pd.DataFrame({"portfolio": ["core_erc"] * 3, "variant": ["vol_target", "vol_target", "base"],
                        "method": ["hist"] * 3, "level": [0.95, 0.99, 0.95], "rate": [0.05, 0.01, 0.9]})
    iv = oos.in_sample_values(metrics, summary, var, strategies)
    assert iv["x"]["cost_ann"] == 0.01 and iv["x"]["var_rate_95"] == 0.05 and iv["x"]["var_rate_99"] == 0.01
    assert "cost_ann" not in iv["B"]
    comp = oos.comparison_table(iv, {"x": {"cagr": 0.02, "cost_ann": 0.012}, "B": {"cagr": 0.0}})
    row = comp[(comp["item"] == "x") & (comp["metric"] == "cagr")].iloc[0]
    assert row["diff"] == pytest.approx(-0.08)
    assert comp[(comp["item"] == "B") & (comp["metric"] == "cost_ann")].empty
    with pytest.raises(ValueError, match="đúng 1 dòng"):
        oos.in_sample_values(metrics, summary, var.iloc[:1], strategies)


def test_committed_in_sample_files_cover_all_strategies():
    s = load_backtest_config()["strategies"]
    iv = oos.in_sample_values(pd.read_csv(oos.IS_METRICS_PATH), pd.read_csv(oos.IS_SUMMARY_PATH),
                              pd.read_csv(oos.IS_VAR_PATH), s)
    for key in s:
        assert set(oos.COMPARE_METRICS) <= set(iv[key])
    assert "VN30" in iv
