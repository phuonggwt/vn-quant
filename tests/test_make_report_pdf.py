"""Test các hàm phụ của scripts/make_report_pdf.py (định dạng số, tra số liệu, khoảng trống chỉ số, dàn trang).
Dùng dữ liệu tổng hợp; không đọc file kết quả thật."""

import numpy as np
import pandas as pd
import pytest

from scripts import make_report_pdf as rp


def test_vn_number_format():
    assert rp.vn(1234.567, 2) == "1.234,57"
    assert rp.vn(-0.5, 2) == "−0,50"          # dấu trừ thật U+2212
    assert rp.vn(-0.001, 2) == "0,00"         # làm tròn về 0 thì không mang dấu trừ
    assert rp.pc(0.0892) == "8,92%"
    assert rp.pc(-0.3999, 2) == "−39,99%"
    assert rp.pp(0.0215) == "+2,15" and rp.pp(-0.01) == "−1,00"
    assert rp.pval(0.0004) == "< 0,001" and rp.pval(0.123) == "0,123"


def test_csv_val_stops_when_missing_or_ambiguous():
    df = pd.DataFrame({"item": ["a", "a", "b"], "metric": ["x", "y", "x"], "v": [1.0, 2.0, np.nan]})
    assert rp.csv_val(df, {"item": "a", "metric": "y"}, "v", "thử") == 2.0
    with pytest.raises(ValueError, match="Thiếu số liệu"):
        rp.csv_val(df, {"item": "c"}, "v", "thử")               # không có dòng
    with pytest.raises(ValueError, match="Thiếu số liệu"):
        rp.csv_val(df, {"item": "a"}, "v", "thử")               # nhiều dòng
    with pytest.raises(ValueError, match="trống"):
        rp.csv_val(df, {"item": "b"}, "v", "thử")               # ô NaN
    with pytest.raises(ValueError, match="Thiếu số liệu"):
        rp.csv_val(df, {"item": "a", "metric": "x"}, "khong_co", "thử")


def test_md_num():
    text = "Số mã: **460**; số dòng: **690,568**"
    assert rp.to_float(rp.md_num(text, r"số dòng: \*\*([\d,]+)\*\*", "dòng")) == 690568.0
    with pytest.raises(ValueError, match="Thiếu số liệu"):
        rp.md_num(text, r"số phiên: (\d+)", "phiên")


def test_gap_runs_only_multi_session_gaps():
    d = pd.bdate_range("2025-01-01", periods=10)
    v = [1, np.nan, 1, 1, np.nan, np.nan, np.nan, 1, 1, 1]
    nav = pd.DataFrame({"VN30_nav": v}, index=d)
    assert rp.gap_runs(nav) == [(d[3], d[7])]                  # đoạn 1 phiên bỏ qua; đoạn 3 phiên: từ phiên trước đến phiên sau
    assert rp.gap_runs(nav, min_len=1) == [(d[0], d[2]), (d[3], d[7])]


def test_parse_pytest_summary():
    assert rp.parse_pytest_summary("....\n394 passed in 12.64s\n") == 394
    assert rp.parse_pytest_summary("..\n10 passed, 2 warnings in 1.0s") == 10
    with pytest.raises(ValueError, match="không đạt"):
        rp.parse_pytest_summary("F.\n1 failed, 9 passed in 1.0s")
    with pytest.raises(ValueError, match="không đạt"):
        rp.parse_pytest_summary("E\n9 passed, 1 error in 1.0s")
    with pytest.raises(ValueError, match="Thiếu số liệu"):
        rp.parse_pytest_summary("no tests ran in 0.1s")


def test_first_trade_date():
    d = pd.bdate_range("2021-01-29", periods=3)
    nav = pd.DataFrame({f"{k}_cost": [0.0, 0.0, 5.0] for k in rp.STRATS}, index=d)
    nav.loc[d[1], "mom_erc_cost"] = 1.0
    assert rp.first_trade_date(nav) == d[1]
    with pytest.raises(ValueError, match="Thiếu số liệu"):
        rp.first_trade_date(nav * 0)


def test_page_overflow_stops():
    import matplotlib.pyplot as plt
    p = rp.Page(1, 1, "01/01/2026")
    with pytest.raises(ValueError, match="tràn lề dưới"):
        for _ in range(500):
            p.para("Một dòng chữ.")
    with pytest.raises(ValueError, match="tràn cột"):
        q = rp.Page(1, 1, "01/01/2026")
        q.table(["A", "B"], [["x", "1.234.567.890,00"]], [5, 0.3], ["left", "right"])
    plt.close("all")
