"""Kiểm tra src/data_quality.py trên dữ liệu nhỏ tự dựng (không đọc data/)."""

import numpy as np
import pandas as pd
import pytest

from src.config import load_market_config
from src.data import adjustment_factors
from src.data_quality import (
    KIND_AFTER_MISSING,
    KIND_AFTER_SUSPENSION,
    KIND_EVENT,
    KIND_FIRST_DAY,
    KIND_NORMAL,
    adj_return_mismatch,
    band_violations,
    bars_with_ref,
    big_return_sessions,
    calendar_diff,
    events_per_ticker_year,
    index_big_moves,
    index_pct_check,
    membership_gaps,
    ref_consistency,
    suspect_transfers,
    top_events,
    vn30_exchange_conflicts,
)

D = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"])


@pytest.fixture(scope="module")
def cfg():
    return load_market_config()


def _bars(rows):
    """rows: (ngày, mã, close, ref, sàn)."""
    df = pd.DataFrame(rows, columns=["date", "ticker", "close", "ref_price", "exchange"])
    df["date"] = pd.to_datetime(df["date"])
    df["ticker"] = df["ticker"].astype("str")
    df["exchange"] = df["exchange"].astype("str")
    for c in ("open", "high", "low"):
        df[c] = df["close"]
    df["volume"] = np.int64(1000)
    return df[["date", "ticker", "exchange", "open", "high", "low", "close", "ref_price", "volume"]]


def test_calendar_diff():
    idx = pd.DataFrame({"VN30": [1.0, np.nan, 3.0], "VNINDEX": [1.0, 2.0, 3.0]},
                       index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-06"]))
    out = calendar_diff(D[:2], idx)
    got = set(zip(out["date"], out["index"], out["status"]))
    assert got == {
        (pd.Timestamp("2024-01-06"), "VN30", "chi_so_co_co_phieu_khong"),
        (pd.Timestamp("2024-01-03"), "VN30", "co_phieu_co_chi_so_khong"),  # điểm NaN = không có
        (pd.Timestamp("2024-01-06"), "VNINDEX", "chi_so_co_co_phieu_khong"),
    }


def test_membership_gaps():
    bars = _bars([
        (D[0], "AAA", 10000.0, 10000.0, "HOSE"), (D[2], "AAA", 10000.0, 10000.0, "HOSE"),
        (D[0], "BBB", 10000.0, 10000.0, "HOSE"), (D[1], "BBB", 10000.0, 10000.0, "HOSE"),
    ])
    m = pd.DataFrame({
        "ticker": ["AAA", "BBB"], "index": ["VN30", "VN30"],
        "start_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
        "end_date": pd.to_datetime([None, "2024-01-03"]),
    })
    m["ticker"] = m["ticker"].astype("str")
    m["index"] = m["index"].astype("str")
    out = membership_gaps(bars, m, D[:4])
    assert list(zip(out["ticker"], out["date"])) == [("AAA", D[1]), ("AAA", D[3])]


def test_ref_consistency(cfg):
    bars = _bars([
        (D[0], "AAA", 20000.0, 20000.0, "HOSE"),
        (D[1], "AAA", 20100.0, 20000.0, "HOSE"),   # khớp close trước
        (D[2], "AAA", 20200.0, 20150.0, "HOSE"),   # lệch 1 bước (50đ)
        (D[3], "AAA", 20200.0, np.nan, "HOSE"),    # ref trống: bỏ qua
    ])
    out = ref_consistency(bars, bars["ref_price"], cfg)
    assert list(out["diff_ticks"]) == [0.0, 1.0]
    assert list(out["date"]) == [D[1], D[2]]


def test_band_violations_and_kinds(cfg):
    bars = _bars([
        (D[0], "AAA", 10000.0, 10000.0, "HOSE"),
        (D[1], "AAA", 10700.0, 10000.0, "HOSE"),  # đúng trần: không vi phạm
        (D[2], "AAA", 11550.0, 10700.0, "HOSE"),  # trần 11.400 (11.449 làm tròn xuống), +3 bước
        (D[4], "AAA", 13000.0, 11550.0, "HOSE"),  # sau tạm ngừng (bỏ D[3])
        (D[0], "BBB", 10000.0, 10000.0, "HOSE"),
        (D[1], "BBB", 7000.0, 9000.0, "HOSE"),    # ngày GDKHQ (ref ≠ close trước), sàn 8.370
        (D[2], "BBB", 7100.0, 7000.0, "HOSE"),    # trong biên độ
        (D[3], "BBB", 7700.0, 7100.0, "HOSE"),    # trần 7.590, vượt: bình thường
        (D[3], "AAA2", 9000.0, 9000.0, "OTHER"),  # sàn OTHER: bỏ qua
        (D[1], "NEW", 30000.0, 20000.0, "HOSE"),  # vượt biên độ nhưng là phiên đầu trên HOSE
        (D[2], "CCC", 11500.0, 11460.0, "HOSE"),  # trong biên độ
        (D[4], "CCC", 12310.0, 11500.0, "HOSE"),  # trần 12.300; 12.310 ≤ 12.300 + 1 bước (50): trong dung sai
    ])
    # D[3] cần có trên lịch chung (có dòng BBB) để AAA ở D[4] là sau tạm ngừng.
    first = pd.Series(False, index=bars.index)
    first[bars.index[(bars["ticker"] == "NEW")]] = True
    out = band_violations(bars, bars["ref_price"], first, cfg)
    got = {(t, d): k for t, d, k in zip(out["ticker"], out["date"], out["kind"])}
    assert got == {
        ("AAA", D[2]): KIND_NORMAL,
        ("AAA", D[4]): KIND_AFTER_SUSPENSION,
        ("BBB", D[1]): KIND_EVENT,
        ("BBB", D[3]): KIND_NORMAL,
        ("NEW", D[1]): KIND_FIRST_DAY,
    }
    row = out[(out["ticker"] == "AAA") & (out["date"] == D[2])].iloc[0]
    assert (row["floor"], row["ceiling"]) == (9960.0, 11400.0)
    assert row["pct_vs_ref"] == pytest.approx(11550 / 10700 - 1)


def test_big_return_sessions(cfg):
    from src.data import to_wide
    from src.loaders import session_kind

    bars = _bars([
        (D[0], "AAA", 10000.0, 10000.0, "HOSE"),
        (D[1], "AAA", 10740.0, 10000.0, "HOSE"),   # +7,4% < 7% + 1 bước (50/10.000 = 0,5%): không vượt
        (D[2], "AAA", 11600.0, 10740.0, "HOSE"),   # +8,0% > 7% + 50/10.740: vượt
        (D[0], "BBB", 20000.0, 20000.0, "HOSE"),
        (D[1], "BBB", 13000.0, 13400.0, "HOSE"),   # ngày GDKHQ: close_adj đã điều chỉnh → không vượt
        (D[0], "OTH", 10000.0, 10000.0, "OTHER"),
        (D[1], "OTH", 13000.0, 10000.0, "OTHER"),  # sàn OTHER: bỏ qua
    ])
    first = pd.Series(False, index=bars.index)
    kind = session_kind(bars, bars["ref_price"], first, cfg)
    out = big_return_sessions(bars, to_wide(bars, cfg)["close_adj"], kind, cfg)
    assert list(zip(out["ticker"], out["date"])) == [("AAA", D[2])]
    row = out.iloc[0]
    assert row["ret"] == pytest.approx(11600 / 10740 - 1)
    assert row["threshold"] == pytest.approx(0.07 + 50 / 10740)
    assert row["kind"] == KIND_NORMAL


def test_band_violations_after_missing_session(cfg):
    # Lịch có D[2], D[4]; ngày D[3] (05/01) thiếu dữ liệu toàn thị trường → phiên D[4] là sau ngày thiếu.
    bars = _bars([
        (D[2], "AAA", 10000.0, 10000.0, "HOSE"),
        (D[4], "AAA", 11000.0, 10000.0, "HOSE"),   # vượt trần 10.700
    ])
    first = pd.Series(False, index=bars.index)
    plain = band_violations(bars, bars["ref_price"], first, cfg)
    assert list(plain["kind"]) == [KIND_NORMAL]  # không khai báo ngày thiếu: phiên bình thường
    out = band_violations(bars, bars["ref_price"], first, cfg, missing_dates=[D[3]])
    assert list(out["kind"]) == [KIND_AFTER_MISSING]
    assert list(out["date"]) == [D[4]]


def test_bars_with_ref_and_event_counts(cfg):
    bars = _bars([
        (D[0], "AAA", 10000.0, 10000.0, "HOSE"),
        (D[1], "AAA", 9100.0, 10000.0, "HOSE"),   # cách A: không sự kiện
        (D[2], "AAA", 9200.0, 9100.0, "HOSE"),
        (D[0], "NEW", 20000.0, np.nan, "HOSE"),   # phiên đầu trên HOSE
        (D[1], "NEW", 20500.0, 20000.0, "HOSE"),
    ])
    ref_alt = pd.Series([np.nan, 9000.0, 9100.0, np.nan, 20000.0], index=bars.index)
    b = bars_with_ref(bars, ref_alt)
    assert list(b["ref_price"].fillna(-1)) == [10000.0, 9000.0, 9100.0, -1, 20000.0]
    assert list(bars["ref_price"].fillna(-1)) == [10000.0, 10000.0, 9100.0, -1, 20000.0]  # không sửa đầu vào

    ev_a = adjustment_factors(bars, cfg)
    ev_b = adjustment_factors(b, cfg)
    assert len(ev_a) == 0 and len(ev_b) == 1
    counts = events_per_ticker_year(ev_b, ["AAA", "NEW", "ZZZ"])
    assert counts.loc["AAA", 2024] == 1 and counts.loc["ZZZ", 2024] == 0
    top = top_events(ev_b, ["AAA"], 5)
    assert top.loc[0, "factor"] == pytest.approx(0.9)


def test_top_events_orders_by_size():
    ev = pd.DataFrame({
        "ex_date": D[:3], "ticker": ["A", "B", "C"],
        "prev_close": [1.0] * 3, "ref_price": [0.9, 0.5, 0.99], "factor": [0.9, 0.5, 0.99],
    })
    assert list(top_events(ev, ["A", "B", "C"], 2)["ticker"]) == ["B", "A"]
    assert list(top_events(ev, ["A", "C"], 5)["ticker"]) == ["A", "C"]


def test_adj_return_mismatch():
    mine = pd.DataFrame({"A": [100.0, 101.0, 102.0, np.nan, 104.0], "B": [10.0] * 5}, index=D)
    ref = pd.DataFrame({"A": [100.0, 101.0, 103.0, np.nan, 104.0], "B": [10.0] * 5}, index=D)
    out = adj_return_mismatch(mine, ref, ["A", "B", "X"], threshold=0.005)
    assert list(zip(out["ticker"], out["date"])) == [("A", D[2]), ("A", D[4])]
    assert out.loc[0, "diff"] == pytest.approx(102 / 101 - 103 / 101)


def test_index_big_moves_skips_quarantined_cell():
    close = pd.DataFrame({
        "VN30": [1000.0, 1048.31, np.nan, 1079.70, 1000.0],   # D[2] bị cách ly
        "VNINDEX": [1000.0, 1080.0, 1081.0, 1082.0, 1083.0],  # +8% ngày D[1]
    }, index=D)
    out = index_big_moves(close, 0.07)
    got = list(zip(out["index"], out["date"], out["prev_date"]))
    # VN30 D[3]: so với D[1] (+3,0%) → không vi phạm; D[4]: −7,4% → vi phạm
    assert got == [("VN30", D[4], D[3]), ("VNINDEX", D[1], D[0])]
    assert out.loc[1, "ret"] == pytest.approx(0.08)


def _hose_series(ticker, closes, refs, start=0, exchange="HOSE"):
    dates = pd.bdate_range("2020-01-01", periods=len(closes) + start)[start:]
    return [(d, ticker, c, r, exchange) for d, c, r in zip(dates, closes, refs)]


def test_suspect_transfers():
    n = 70  # đủ hơn 1 quý
    closes = [10000.0 + 10 * (i % 2) for i in range(n)]
    # UPC: ref ≠ close trước ở mọi phiên trong ~3 tháng đầu, sau đó ref = close trước.
    upc_refs = [closes[0]] + [closes[i - 1] + (10.0 if i < 60 else 0.0) for i in range(1, n)]
    # HNXLIKE: ref = close trước, có 3 ngày +9%.
    hnx_close = [10000.0] * n
    for i in (10, 30, 50):
        hnx_close[i] = hnx_close[i - 1] * 1.09
        for j in range(i + 1, n):
            hnx_close[j] = hnx_close[i]
    hnx_refs = [hnx_close[0]] + hnx_close[:-1]
    ok_refs = [closes[0]] + closes[:-1]
    rows = (_hose_series("UPC", closes, upc_refs) + _hose_series("HNXL", hnx_close, hnx_refs)
            + _hose_series("OK", closes, ok_refs)
            + _hose_series("OTH", closes, upc_refs, exchange="OTHER"))  # đã khai báo sàn khác: bỏ qua
    bars = _bars(rows)
    out = suspect_transfers(bars, noise_quarters=[]).set_index("ticker")
    assert set(out.index) == {"UPC", "HNXL"}
    assert out.loc["UPC", "quy_dau"] == "2020Q1"
    assert out.loc["UPC", "ngay_nghi_chuyen"] == bars.loc[(bars["ticker"] == "UPC"), "date"].iloc[60]
    assert out.loc["HNXL", "so_ngay_bien_do_lon"] == 3 and pd.isna(out.loc["HNXL", "quy_dau"])
    # Quý nhiễu bị bỏ qua → UPC không còn dấu hiệu UPCoM
    out2 = suspect_transfers(bars, noise_quarters=[pd.Period("2020Q1"), pd.Period("2020Q2")])
    assert "UPC" not in set(out2["ticker"])


def test_vn30_exchange_conflicts():
    bars = _bars([
        (D[0], "AAA", 10000.0, 10000.0, "OTHER"),   # trước khi vào rổ: không vi phạm
        (D[1], "AAA", 10000.0, 10000.0, "OTHER"),   # trong rổ, sàn OTHER: vi phạm
        (D[2], "AAA", 10000.0, 10000.0, "HOSE"),
        (D[1], "BBB", 10000.0, 10000.0, "UPCOM"),   # không thuộc rổ
    ])
    m = pd.DataFrame({"ticker": ["AAA"], "index": ["VN30"],
                      "start_date": [D[1]], "end_date": [pd.NaT]})
    m["ticker"] = m["ticker"].astype("str")
    m["index"] = m["index"].astype("str")
    out = vn30_exchange_conflicts(bars, m)
    assert list(zip(out["ticker"], out["date"], out["exchange"])) == [("AAA", D[1], "OTHER")]
    assert vn30_exchange_conflicts(bars[bars["exchange"] == "HOSE"], m).empty


def test_index_pct_check():
    close = pd.DataFrame({"VNINDEX": [1000.0, 1010.0, np.nan, 1030.0]}, index=D[:4])
    long = pd.DataFrame({
        "date": D[:4], "index": ["VNINDEX"] * 4,
        "change_text": ["1.000,00 (0,00%)", "1.010,00 (+1,00%)", "0,00 (0,00%)", "1.030,00 (+1,98%)"],
    })
    out = index_pct_check(long, close)
    # D[1] khớp; D[2] không có điểm; D[3]: tính lại gộp từ D[1] → 1030/1010−1 = 1,98% khớp
    assert len(out) == 0
    long.loc[1, "change_text"] = "1.010,00 (+1.448,14%)"
    out = index_pct_check(long, close)
    assert list(out["date"]) == [D[1]]
