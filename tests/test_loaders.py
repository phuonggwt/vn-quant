"""Kiểm tra src/loaders.py bằng file Excel nhỏ tạo ngay trong test (không đọc dữ liệu thật trong data/)."""

import numpy as np
import pandas as pd
import pytest

from src.config import load_market_config
from src.data import BARS_SCHEMA, DataValidationError, validate_bars
from src.data import returns
from src.data import adjustment_factors
from src.loaders import (
    KIND_AFTER_MISSING,
    KIND_AFTER_SUSPENSION,
    KIND_EVENT,
    KIND_FIRST_DAY,
    KIND_NORMAL,
    apply_manual_actions,
    assign_exchange,
    check_file_ranges,
    load_corporate_actions,
    load_exchange_history,
    load_index_quarantine,
    load_missing_sessions,
    outside_band,
    select_reference,
    session_kind,
    sessions_after_missing,
    compute_ref_alt,
    file_date_range,
    index_wide,
    load_index_membership,
    load_processed,
    parse_vn_number,
    parse_vn_percent,
    read_cafef_index,
    read_cafef_index_long,
    read_cafef_prices,
    build_listings,
    save_processed,
)

PRICE_HEADER = [
    "Mã", "Ngày", "Giá đóng cửa", "Giá điều chỉnh", "Thay đổi", "Khối lượng khớp lệnh",
    "Giá trị khớp lệnh", "Khối lượng thỏa thuận", "Giá trị thỏa thuận", "Giá mở cửa",
    "Giá cao nhất", "Giá thấp nhất",
]
INDEX_HEADER = [
    "Mã", "Ngày", "Thay đổi", "Số lệnh mua", "Khối lượng mua", "KLTB/lệnh mua", "Số lệnh bán",
    "Khối lượng bán", "KLTB/lệnh bán", "Khối lượng ròng",
]
MINUS = "−"  # dấu trừ Unicode "−"

# Tháng 1/2024, xếp ngày mới nhất trước như CafeF.
JAN_ROWS = [
    # Mã, Ngày, đóng cửa, điều chỉnh, thay đổi, KL khớp, GT khớp (tỷ), KL TT, GT TT, mở, cao, thấp
    ["AAA", "31/01/2024", 10.20, 9.18, "+0,20 (+2,00%)", 2000, 0.02, 0, 0.0, 10.0, 10.3, 10.0],
    ["BBB", "31/01/2024", 96.0, 96.0, "+0,20 (+0,21%)", 3000, 0.29, 100000, 9.5, 95.8, 96.2, 95.5],
    ["CCC", "31/01/2024", 20.0, 20.0, "0 (0,00%)", 0, 0.0, 0, 0.0, 20.0, 20.0, 20.0],
    ["AAA", "30/01/2024", 10.00, 9.00, "+0,10 (+1,01%)", 1000, 0.01, 500, 0.005, 9.9, 10.1, 9.8],
    ["BBB", "30/01/2024", 95.8, 95.8, "+0,80 (+0,84%)", 5000, 0.48, 0, 0.0, 95.0, 96.0, 94.9],
    ["CCC", "30/01/2024", 20.0, 20.0, "-0,50 (-2,44%)", 100, 0.0, 0, 0.0, 20.5, 20.5, 20.0],
]
# Tháng 2/2024: AAA có sự kiện quyền ngày 01/02 (CafeF vẫn ghi thay đổi so với đóng cửa phiên trước).
FEB_ROWS = [
    ["AAA", "02/02/2024", 9.60, 9.60, "+0,10 (+1,05%)", 1500, 0.01, 0, 0.0, 0.0, 0.0, 0.0],
    ["BBB", "02/02/2024", 96.8, 96.8, f"{MINUS}0,20 ({MINUS}0,21%)", 4000, 0.39, 0, 0.0, 97.0, 96.5, 96.0],
    ["AAA", "01/02/2024", 9.50, 9.50, f"{MINUS}0,70 ({MINUS}6,86%)", 3000, 0.03, 0, 0.0, 9.8, 9.9, 9.5],
    ["BBB", "01/02/2024", 97.0, 97.0, "+1,00 (+1,04%)", 2000, 0.19, 0, 0.0, 96.0, 97.0, 96.0],
]
JAN_NAME = "CafeF_LichSuGia_HOSE_20240101-20240131.xlsx"
FEB_NAME = "CafeF_LichSuGia_HOSE_20240201-20240229.xlsx"


def _write(path, rows, header, sheet="LichSuGia"):
    pd.DataFrame(rows, columns=header).to_excel(path, index=False, sheet_name=sheet)
    return path


@pytest.fixture(scope="module")
def cfg():
    return load_market_config()


@pytest.fixture(scope="module")
def price_files(tmp_path_factory):
    d = tmp_path_factory.mktemp("cafef")
    # Truyền file theo thứ tự ngược để kiểm tra hàm tự sắp.
    return [_write(d / FEB_NAME, FEB_ROWS, PRICE_HEADER), _write(d / JAN_NAME, JAN_ROWS, PRICE_HEADER)]


@pytest.fixture(scope="module")
def loaded(price_files, cfg):
    return read_cafef_prices(price_files, cfg)


def _row(df, ticker, date):
    r = df[(df["ticker"] == ticker) & (df["date"] == pd.Timestamp(date))]
    assert len(r) == 1
    return r.iloc[0]


# --- đọc số dạng Việt Nam ---------------------------------------------------


@pytest.mark.parametrize("text, expected", [
    ("-0,70 (-0,73%)", -0.70),
    (f"{MINUS}0,70 ({MINUS}0,73%)", -0.70),
    ("+0,03 (+0,87%)", 0.03),
    ("0 (0,00%)", 0.0),
    ("1.103,87 (+0,58%)", 1103.87),
    ("1.266,78 (-0,41%)", 1266.78),
    ("12", 12.0),
])
def test_parse_vn_number(text, expected):
    assert parse_vn_number(text) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("text", ["", "abc", "1,2,3 (1%)", "1.10,5 (+1%)", None, 1.5])
def test_parse_vn_number_rejects_bad_text(text):
    with pytest.raises(ValueError):
        parse_vn_number(text)


@pytest.mark.parametrize("text, expected", [
    ("1.103,87 (+0,58%)", 0.58),
    (f"{MINUS}0,70 ({MINUS}0,73%)", -0.73),
    ("0 (0,00%)", 0.0),
    ("1.967,22 (+1.448,14%)", 1448.14),
])
def test_parse_vn_percent(text, expected):
    assert parse_vn_percent(text) == pytest.approx(expected, abs=1e-12)


# --- khoảng ngày của file ---------------------------------------------------


def test_file_date_range():
    assert file_date_range(JAN_NAME) == (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-31"))
    with pytest.raises(DataValidationError):
        file_date_range("CafeF_khong_co_ngay.xlsx")


def test_check_file_ranges_sorts_and_rejects_overlap_and_gap():
    assert [p.name for p in check_file_ranges([FEB_NAME, JAN_NAME])] == [JAN_NAME, FEB_NAME]
    with pytest.raises(DataValidationError, match="chồng"):
        check_file_ranges([JAN_NAME, "CafeF_LichSuGia_HOSE_20240115-20240229.xlsx"])
    with pytest.raises(DataValidationError, match="hở"):
        check_file_ranges([JAN_NAME, "CafeF_LichSuGia_HOSE_20240205-20240229.xlsx"])
    with pytest.raises(DataValidationError):
        check_file_ranges([])


# --- giá cổ phiếu -----------------------------------------------------------


def test_bars_schema_sorted_and_valid(loaded):
    bars = loaded["bars"]
    assert list(bars.columns) == list(BARS_SCHEMA)
    validate_bars(bars)
    assert len(bars) == len(JAN_ROWS) + len(FEB_ROWS)
    keys = list(zip(bars["date"], bars["ticker"]))
    assert keys == sorted(keys)  # ngày tăng dần, cùng ngày theo mã
    assert (bars["exchange"] == "HOSE").all()


def test_prices_times_1000_rounded(loaded):
    bbb = _row(loaded["bars"], "BBB", "2024-01-30")
    # 95.8 × 1000 = 95799.99999999999 trong dấu phẩy động → phải ra đúng 95800
    assert bbb["close"] == 95800.0
    assert (bbb["open"], bbb["high"], bbb["low"]) == (95000.0, 96000.0, 94900.0)
    for col in ("open", "high", "low", "close", "ref_price"):
        vals = loaded["bars"][col].dropna()
        assert (vals == np.round(vals)).all()


def test_ref_price_cafef_is_close_minus_change(loaded):
    extra = loaded["bars_extra"]
    assert _row(extra, "AAA", "2024-01-30")["ref_price_cafef"] == 9900.0      # 10,00 − 0,10
    assert _row(extra, "BBB", "2024-01-30")["ref_price_cafef"] == 95000.0     # 95,8 − 0,80
    assert _row(extra, "CCC", "2024-01-30")["ref_price_cafef"] == 20500.0     # 20,0 − (−0,50)
    assert _row(extra, "BBB", "2024-02-02")["ref_price_cafef"] == 97000.0     # 96,8 − (−0,20), dấu "−"
    # Ngày sự kiện của AAA: đúng nguồn, ref = close phiên trước (cột "Thay đổi" không phản ánh sự kiện).
    assert _row(extra, "AAA", "2024-02-01")["ref_price_cafef"] == 10200.0


def test_bars_ref_price_is_ref_final(loaded):
    bars, extra = loaded["bars"], loaded["bars_extra"]
    # Ngày sự kiện của AAA: ref_final = ref_alt (10.200 × hệ số giá điều chỉnh 0,9), nguồn "alt".
    assert _row(bars, "AAA", "2024-02-01")["ref_price"] == 9180.0
    assert _row(extra, "AAA", "2024-02-01")["ref_source"] == "alt"
    # Phiên đầu của mỗi mã trong dữ liệu: ref_alt trống → ref_price_cafef, nguồn "price".
    first = _row(extra, "CCC", "2024-01-30")
    assert np.isnan(first["ref_alt"]) and first["ref_source"] == "price"
    assert _row(bars, "CCC", "2024-01-30")["ref_price"] == 20500.0
    # Không phiên nào trong fixture này cần trọng tài: ngoài phiên đầu, mọi nguồn là "alt".
    later = extra[extra["date"] > pd.Timestamp("2024-01-30")]
    assert (later["ref_source"] == "alt").all()


def test_volume_and_value_exclude_put_through(loaded):
    bars, extra = loaded["bars"], loaded["bars_extra"]
    assert _row(bars, "BBB", "2024-01-31")["volume"] == 3000        # không cộng 100.000 thỏa thuận
    e = _row(extra, "BBB", "2024-01-31")
    assert e["value_matched"] == 0.29e9
    assert e["volume_put"] == 100000 and e["value_put"] == 9.5e9
    assert _row(extra, "AAA", "2024-01-30")["value_put"] == 0.005e9
    assert bars["volume"].dtype == "int64"


def test_quarantine_ohl_cells(loaded):
    bars, rej = loaded["bars"], loaded["bars_rejected"]
    assert len(rej) == 2
    zero = _row(rej, "AAA", "2024-02-02")
    assert zero["reason"] == "gia_mo_cao_thap_<=0"
    assert (zero["open"], zero["high"], zero["low"]) == (0.0, 0.0, 0.0)
    hi = _row(rej, "BBB", "2024-02-02")
    assert hi["reason"] == "high<max(open,close)"
    assert (hi["open"], hi["high"], hi["low"], hi["close"]) == (97000.0, 96500.0, 96000.0, 96800.0)
    for t in ("AAA", "BBB"):
        b = _row(bars, t, "2024-02-02")
        assert np.isnan(b["open"]) and np.isnan(b["high"]) and np.isnan(b["low"])
    # close, ref, volume giữ nguyên
    b = _row(bars, "BBB", "2024-02-02")
    assert (b["close"], b["ref_price"], b["volume"]) == (96800.0, 97000.0, 4000)
    assert bars.drop(index=bars.index[bars["date"] == pd.Timestamp("2024-02-02")])[
        ["open", "high", "low"]].notna().all().all()


def test_ref_alt_in_extra(loaded):
    extra = loaded["bars_extra"]
    assert np.isnan(_row(extra, "AAA", "2024-01-30")["ref_alt"])     # phiên đầu của mã
    assert _row(extra, "AAA", "2024-01-31")["ref_alt"] == 10000.0    # không có nhảy: close phiên trước
    # Ngày sự kiện: tỷ lệ điều chỉnh 0,9 → 9,0 nhảy lên 1,0 → hệ số 0,9 → 10.200 × 0,9 = 9.180
    assert _row(extra, "AAA", "2024-02-01")["ref_alt"] == 9180.0
    assert _row(extra, "BBB", "2024-02-01")["ref_alt"] == 96000.0
    assert _row(extra, "AAA", "2024-01-30")["close_adj_cafef"] == 9000.0


def test_files_summary(loaded):
    f = loaded["files"].set_index("file")
    assert f.loc[JAN_NAME, "rows"] == 6 and f.loc[JAN_NAME, "sessions"] == 2
    assert f.loc[FEB_NAME, "first_date"] == pd.Timestamp("2024-02-01")
    assert f.loc[FEB_NAME, "codes"] == 2


def test_rejects_duplicate_rows(tmp_path, cfg):
    p = _write(tmp_path / JAN_NAME, JAN_ROWS + [JAN_ROWS[0]], PRICE_HEADER)
    with pytest.raises(DataValidationError, match="trùng"):
        read_cafef_prices([p], cfg)


def test_rejects_date_outside_file_range(tmp_path, cfg):
    p = _write(tmp_path / JAN_NAME, JAN_ROWS + [FEB_ROWS[0]], PRICE_HEADER)
    with pytest.raises(DataValidationError, match="ngoài khoảng"):
        read_cafef_prices([p], cfg)


def test_rejects_bad_change_text(tmp_path, cfg):
    rows = [r.copy() for r in JAN_ROWS]
    rows[0][4] = "tăng 0,2"
    p = _write(tmp_path / JAN_NAME, rows, PRICE_HEADER)
    with pytest.raises(DataValidationError, match="Thay đổi"):
        read_cafef_prices([p], cfg)


def test_rejects_missing_column(tmp_path, cfg):
    df = pd.DataFrame(JAN_ROWS, columns=PRICE_HEADER).drop(columns="Giá điều chỉnh")
    p = tmp_path / JAN_NAME
    df.to_excel(p, index=False)
    with pytest.raises(DataValidationError, match="thiếu cột"):
        read_cafef_prices([p], cfg)


def test_rejects_overlapping_files(tmp_path, cfg):
    a = _write(tmp_path / JAN_NAME, JAN_ROWS, PRICE_HEADER)
    b = _write(tmp_path / "CafeF_LichSuGia_HOSE_20240131-20240229.xlsx", FEB_ROWS, PRICE_HEADER)
    with pytest.raises(DataValidationError, match="chồng"):
        read_cafef_prices([a, b], cfg)


# --- niêm yết mới, chuyển sàn (CafeF ghi "Thay đổi" = giá đóng cửa ở phiên đầu trên HOSE) ----------

# TRF: giao dịch ở sàn cũ 30–31/01, lên HOSE ngày 01/02. NEW: niêm yết mới ngày 01/02.
TRF_JAN = [
    ["TRF", "31/01/2024", 15.2, 15.2, "+0,20 (+1,33%)", 1000, 0.02, 0, 0.0, 15.0, 15.3, 15.0],
    ["TRF", "30/01/2024", 15.0, 15.0, "+1,30 (+9,49%)", 1000, 0.02, 0, 0.0, 14.0, 15.0, 14.0],
]
TRF_FEB = [
    ["TRF", "02/02/2024", 15.5, 15.5, "+0,30 (+1,97%)", 1000, 0.02, 0, 0.0, 15.2, 15.6, 15.1],
    ["TRF", "01/02/2024", 15.2, 15.2, "+15,20 (0,00%)", 1000, 0.02, 0, 0.0, 15.2, 15.2, 15.2],
    ["NEW", "02/02/2024", 21.0, 21.0, "+1,00 (+5,00%)", 500, 0.01, 0, 0.0, 20.5, 21.0, 20.5],
    ["NEW", "01/02/2024", 20.0, 20.0, "+20,00 (0,00%)", 500, 0.01, 0, 0.0, 20.0, 20.0, 20.0],
]


HISTORY_HEADER = "ticker,exchange,start_date,end_date,source\n"


def _history(path, body):
    path.write_text(HISTORY_HEADER + body, encoding="utf-8")
    return load_exchange_history(path)


@pytest.fixture(scope="module")
def transfer_loaded(tmp_path_factory, cfg):
    d = tmp_path_factory.mktemp("cafef_transfer")
    files = [_write(d / JAN_NAME, JAN_ROWS + TRF_JAN, PRICE_HEADER),
             _write(d / FEB_NAME, FEB_ROWS + TRF_FEB, PRICE_HEADER)]
    # TRF ở sàn cũ đến 31/01; AAA là dòng chờ "CẦN TRA" → không được dùng để gán sàn.
    hist = _history(d / "exchange_history.csv",
                    "TRF,OTHER,,2024-01-31,test\nAAA,UPCOM,,,CẦN TRA\n")
    return read_cafef_prices(files, cfg, hist)


def test_exchange_no_transfer_all_hose(tmp_path, cfg):
    """Biên: không có phiên ref ≤ 0 nào → mọi dòng là HOSE, không cách ly ref, không lỗi."""
    p = _write(tmp_path / JAN_NAME, JAN_ROWS, PRICE_HEADER)
    res = read_cafef_prices([p], cfg)
    assert (res["bars"]["exchange"] == "HOSE").all()
    assert res["bars"]["ref_price"].notna().all()
    assert not res["bars_rejected"]["reason"].str.contains("ref<=0", regex=False).any()
    assert not res["bars_extra"]["is_first_hose_day"].any()  # mọi mã có từ ngày đầu dữ liệu
    validate_bars(res["bars"])


def test_transfer_rows_before_hose_are_other(transfer_loaded):
    bars = transfer_loaded["bars"]
    trf = bars[bars["ticker"] == "TRF"].set_index("date")["exchange"]
    assert trf.to_dict() == {
        pd.Timestamp("2024-01-30"): "OTHER", pd.Timestamp("2024-01-31"): "OTHER",
        pd.Timestamp("2024-02-01"): "HOSE", pd.Timestamp("2024-02-02"): "HOSE",
    }
    assert (bars.loc[bars["ticker"] != "TRF", "exchange"] == "HOSE").all()
    # close giữ nguyên để lợi suất liên tục; ref ở sàn cũ vẫn theo nguồn
    assert _row(bars, "TRF", "2024-01-31")["ref_price"] == 15000.0
    validate_bars(bars)


def test_first_hose_day_ref_quarantined(transfer_loaded):
    bars, rej, extra = (transfer_loaded[k] for k in ("bars", "bars_rejected", "bars_extra"))
    for t in ("TRF", "NEW"):
        b = _row(bars, t, "2024-02-01")
        assert np.isnan(b["ref_price"]) and b["close"] > 0
        r = _row(rej, t, "2024-02-01")
        assert r["reason"] == "ref<=0 (phiên đầu trên HOSE)" and r["ref_price"] == 0.0
        assert _row(extra, t, "2024-02-01")["is_first_hose_day"]
    # Chỉ đúng hai ngày đó là phiên đầu trên HOSE (AAA có từ ngày đầu dữ liệu → bị cắt trái, False)
    assert extra["is_first_hose_day"].sum() == 2
    assert not _row(extra, "AAA", "2024-01-30")["is_first_hose_day"]
    assert _row(bars, "NEW", "2024-02-02")["ref_price"] == 20000.0


def test_listings_use_first_hose_day(transfer_loaded):
    lst = build_listings(transfer_loaded["bars"]).set_index("ticker")
    assert lst.loc["TRF", "list_date"] == pd.Timestamp("2024-02-01")
    assert lst.loc["NEW", "list_date"] == pd.Timestamp("2024-02-01")
    assert (lst["exchange"] == "HOSE").all()


def test_rejects_two_zero_ref_sessions_for_one_ticker(tmp_path, cfg):
    rows = [r.copy() for r in TRF_FEB]
    rows[0][4] = "+15,50 (0,00%)"  # TRF 02/02 cũng có ref ≤ 0
    files = [_write(tmp_path / JAN_NAME, JAN_ROWS + TRF_JAN, PRICE_HEADER),
             _write(tmp_path / FEB_NAME, FEB_ROWS + rows, PRICE_HEADER)]
    hist = _history(tmp_path / "h.csv", "TRF,OTHER,,2024-01-31,test\n")
    with pytest.raises(DataValidationError, match="không phải phiên đầu"):
        read_cafef_prices(files, cfg, hist)


def test_undeclared_transfer_raises(tmp_path, cfg):
    """TRF có ref ≤ 0 ngày 01/02 nhưng không khai báo sàn cũ → phải báo, không tự đoán."""
    files = [_write(tmp_path / JAN_NAME, JAN_ROWS + TRF_JAN, PRICE_HEADER),
             _write(tmp_path / FEB_NAME, FEB_ROWS + TRF_FEB, PRICE_HEADER)]
    with pytest.raises(DataValidationError, match="exchange_history"):
        read_cafef_prices(files, cfg)


def test_pending_history_row_does_not_change_exchange(transfer_loaded):
    bars = transfer_loaded["bars"]
    assert (bars.loc[bars["ticker"] == "AAA", "exchange"] == "HOSE").all()


# --- lịch sử sàn ---------------------------------------------------------------


def test_load_exchange_history_valid(tmp_path):
    h = _history(tmp_path / "h.csv",
                 "AAA,HNX,2020-01-01,2020-06-30,HNX công bố\n"
                 "AAA,UPCOM,2019-01-01,2019-12-31,nguồn\n"
                 "BBB,OTHER,,,CẦN TRA\n")
    assert list(h.columns) == ["ticker", "exchange", "start_date", "end_date", "source"]
    assert h.loc[0, "end_date"] == pd.Timestamp("2020-06-30")
    assert pd.isna(h.loc[2, "start_date"]) and pd.isna(h.loc[2, "end_date"])


@pytest.mark.parametrize("body, match", [
    ("AAA,HNX,2020-01-01,2020-06-30,a\nAAA,UPCOM,2020-06-01,,b\n", "chồng"),
    ("AAA,HNX,,2020-06-30,a\nAAA,UPCOM,,2020-01-31,b\n", "chồng"),          # hai giai đoạn từ đầu
    ("AAA,NYSE,,2020-06-30,a\n", "sàn"),
    ("AAA,HNX,,,nguồn A\n", "CẦN TRA"),                                     # không ngày, không phải CẦN TRA
    ("AAA,HNX,2020-01-01,,CẦN TRA\n", "CẦN TRA"),                           # CẦN TRA nhưng có ngày
    ("AAA,HNX,2020-06-30,2020-01-01,a\n", "end_date"),
    ("AAA,,2020-01-01,,a\n", "ô trống"),
])
def test_load_exchange_history_rejects_bad_rows(tmp_path, body, match):
    with pytest.raises(DataValidationError, match=match):
        _history(tmp_path / "h.csv", body)


def test_assign_exchange_inclusive_bounds(tmp_path):
    h = _history(tmp_path / "h.csv", "AAA,HNX,2024-01-02,2024-01-03,a\nBBB,UPCOM,,,CẦN TRA\n")
    df = pd.DataFrame({
        "ticker": ["AAA"] * 4 + ["BBB"],
        "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-02"]),
    })
    assert list(assign_exchange(df, h)) == ["HOSE", "HNX", "HNX", "HOSE", "HOSE"]
    assert list(assign_exchange(df, None)) == ["HOSE"] * 5


# --- compute_ref_alt ---------------------------------------------------------


def test_compute_ref_alt_cases(cfg):
    df = pd.DataFrame({
        "ticker": ["X"] * 4 + ["Y"] * 2,
        "date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"] * 1
                               + ["2024-01-02", "2024-01-03"]),
        "close": [10000.0, 10100.0, 10200.0, 20000.0, 20050.0, 19000.0],
        # X: ngày 2 cùng tỷ lệ 0,9 (không nhảy); ngày 3 lệch do làm tròn (không nhảy);
        #    ngày 4 tỷ lệ 0,9 → 1 (nhảy). Y: tỷ lệ 0,9 → 1 với close trước 20.050.
        "close_adj_cafef": [9000.0, 9090.0, 9184.0, 20000.0, 18045.0, 19000.0],
        "exchange": ["HOSE"] * 6,
    })
    out = compute_ref_alt(df.iloc[::-1], cfg)  # thứ tự dòng đầu vào không quan trọng
    out = out.reindex(df.index)
    assert np.isnan(out[0]) and np.isnan(out[4])
    assert out[1] == 10000.0
    assert out[2] == 10100.0
    # 10.200 × (9184/10200)/(20000/20000) = 9.184 → bước giá 10đ → 9.180 (làm tròn gần nhất)
    assert out[3] == 9180.0
    # 20.050 × 0,9 = 18.045 → bước giá 50đ → 18.050
    assert out[5] == 18050.0


# --- chỉ số ---------------------------------------------------------------------


def _index_rows(code, rows):
    return [[code, d, text, 0, 0, 0, 0, 0, 0, 0] for d, text in rows]


@pytest.fixture
def index_files(tmp_path):
    d = tmp_path / "idx"
    d.mkdir()
    vn30_jan = _index_rows("VN30INDEX", [("31/01/2024", "1.103,87 (+0,58%)"), ("30/01/2024", "1.097,54 (-0,18%)")])
    vn30_feb = _index_rows("VN30INDEX", [("01/02/2024", f"1.090,00 ({MINUS}0,69%)")])
    vni = _index_rows("VNINDEX", [("31/01/2024", "1.266,78 (-0,41%)")])
    return [
        _write(d / "CafeF_ThongKeDatLenh_VN30INDEX_20240201-20240229.xlsx", vn30_feb, INDEX_HEADER),
        _write(d / "CafeF_ThongKeDatLenh_VN30INDEX_20240101-20240131.xlsx", vn30_jan, INDEX_HEADER),
        _write(d / "CafeF_ThongKeDatLenh_VNINDEX_20240101-20240131.xlsx", vni, INDEX_HEADER),
    ]


def test_read_cafef_index(index_files):
    w = read_cafef_index(index_files)
    assert list(w.columns) == ["VN30", "VNINDEX"]
    assert list(w.index) == list(pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01"]))
    assert w.loc["2024-01-31", "VN30"] == pytest.approx(1103.87)
    assert w.loc["2024-01-30", "VN30"] == pytest.approx(1097.54)
    assert w.loc["2024-02-01", "VN30"] == pytest.approx(1090.0)
    assert w.loc["2024-01-31", "VNINDEX"] == pytest.approx(1266.78)
    assert np.isnan(w.loc["2024-01-30", "VNINDEX"])  # không ffill


def test_read_cafef_index_long_keeps_text(index_files):
    res = read_cafef_index_long(index_files)
    long = res["index_long"]
    assert set(long.columns) == {"date", "index", "close", "change_text"}
    assert long.loc[long["date"] == pd.Timestamp("2024-01-31"), "change_text"].tolist()[0] == "1.103,87 (+0,58%)"
    assert len(res["files"]) == 3
    pd.testing.assert_frame_equal(index_wide(long), read_cafef_index(index_files))


def test_read_cafef_index_quarantines_zero_level(tmp_path):
    rows = _index_rows("VNINDEX", [("31/01/2024", "0,00 (0,00%)"), ("30/01/2024", "1.266,78 (-0,41%)")])
    p = _write(tmp_path / "CafeF_ThongKeDatLenh_VNINDEX_20240101-20240131.xlsx", rows, INDEX_HEADER)
    res = read_cafef_index_long([p])
    rej = res["index_rejected"]
    assert len(rej) == 1 and rej.loc[0, "date"] == pd.Timestamp("2024-01-31")
    assert rej.loc[0, "change_text"] == "0,00 (0,00%)"
    w = index_wide(res["index_long"])
    assert np.isnan(w.loc["2024-01-31", "VNINDEX"])
    assert w.loc["2024-01-30", "VNINDEX"] == pytest.approx(1266.78)


def _quarantine(path, body):
    path.write_text("index,date,reason,source\n" + body, encoding="utf-8")
    return load_index_quarantine(path)


def test_index_manual_quarantine_in_middle_of_series(tmp_path):
    """Ô cách ly giữa chuỗi: điểm NaN, ghi index_rejected; lợi suất phiên sau tính từ phiên có điểm
    liền trước (bỏ qua ô cách ly), không NaN và không dùng điểm bị cách ly."""
    rows = _index_rows("VN30INDEX", [
        ("02/02/2024", "1.079,70 (+4,84%)"),
        ("01/02/2024", "1.549,81 (+0,79%)"),   # điểm sai
        ("31/01/2024", "1.048,31 (+3,74%)"),
        ("30/01/2024", "1.010,50 (-0,10%)"),
    ])
    p = _write(tmp_path / "CafeF_ThongKeDatLenh_VN30INDEX_20240101-20240229.xlsx", rows, INDEX_HEADER)
    q = _quarantine(tmp_path / "q.csv", "VN30,2024-02-01,điểm sai,tay\n")
    res = read_cafef_index_long([p], q)
    rej = res["index_rejected"]
    assert len(rej) == 1
    r = rej.iloc[0]
    assert (r["index"], r["date"], r["close"], r["reason"], r["source"]) == (
        "VN30", pd.Timestamp("2024-02-01"), 1549.81, "điểm sai", "tay")
    w = index_wide(res["index_long"])
    assert np.isnan(w.loc["2024-02-01", "VN30"])
    ret = returns(w)["VN30"]
    assert np.isnan(ret.loc["2024-02-01"])
    assert ret.loc["2024-02-02"] == pytest.approx(1079.70 / 1048.31 - 1)   # từ 31/01, không NaN
    assert ret.loc["2024-01-31"] == pytest.approx(1048.31 / 1010.50 - 1)


def test_index_quarantine_must_match_data(tmp_path, index_files):
    q = _quarantine(tmp_path / "q.csv", "VN30,2024-03-15,không có ngày này,tay\n")
    with pytest.raises(DataValidationError, match="không có trong dữ liệu"):
        read_cafef_index_long(index_files, q)


def test_read_cafef_index_rejects_unknown_code_and_duplicates(tmp_path):
    p = _write(tmp_path / "CafeF_ThongKeDatLenh_HNXINDEX_20240101-20240131.xlsx",
               _index_rows("HNXINDEX", [("31/01/2024", "230,00 (+0,10%)")]), INDEX_HEADER)
    with pytest.raises(DataValidationError, match="không hỗ trợ"):
        read_cafef_index([p])
    q = _write(tmp_path / "CafeF_ThongKeDatLenh_VNINDEX_20240101-20240131.xlsx",
               _index_rows("VNINDEX", [("31/01/2024", "1,00 (+0,10%)")] * 2), INDEX_HEADER)
    with pytest.raises(DataValidationError, match="trùng"):
        read_cafef_index([q])


# --- listings, rổ chỉ số, lưu/đọc ---------------------------------------------


def test_build_listings(loaded):
    lst = build_listings(loaded["bars"]).set_index("ticker")
    assert lst.loc["AAA", "list_date"] == pd.Timestamp("2024-01-30")
    assert pd.isna(lst.loc["AAA", "delist_date"])
    assert lst.loc["CCC", "delist_date"] == pd.Timestamp("2024-01-31")  # hết giá trước ngày cuối dữ liệu
    assert (lst["exchange"] == "HOSE").all()


def test_load_index_membership(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("ticker,index,start_date,end_date\nAAA,VN30,2024-01-01,\nBBB,VN30,2024-01-01,2024-06-30\n",
                 encoding="utf-8")
    m = load_index_membership(p)
    assert list(m.columns) == ["ticker", "index", "start_date", "end_date"]
    assert pd.isna(m.loc[0, "end_date"]) and m.loc[1, "end_date"] == pd.Timestamp("2024-06-30")


def test_save_and_load_processed_roundtrip(tmp_path, loaded, index_files):
    tables = {
        "bars": loaded["bars"],
        "bars_rejected": loaded["bars_rejected"],
        "index_close": read_cafef_index(index_files),
    }
    save_processed(tables, tmp_path / "processed")
    back = load_processed(list(tables), tmp_path / "processed")
    for name, df in tables.items():
        pd.testing.assert_frame_equal(back[name], df, check_freq=False)
    validate_bars(back["bars"])


# --- ngày thiếu dữ liệu toàn thị trường ------------------------------------------


MISSING_HEADER = "date,reason,source\n"


def test_load_missing_sessions(tmp_path):
    p = tmp_path / "missing.csv"
    p.write_text(MISSING_HEADER + "2026-01-30,thiếu giá,kiểm tra tay\n2025-02-03, sau Tết ,lịch HOSE\n",
                 encoding="utf-8")
    m = load_missing_sessions(p)
    assert list(m["date"]) == [pd.Timestamp("2025-02-03"), pd.Timestamp("2026-01-30")]  # sắp tăng dần
    assert m.loc[0, "reason"] == "sau Tết"


@pytest.mark.parametrize("body, match", [
    ("2025-02-03,a,b\n2025-02-03,c,d\n", "trùng"),       # trùng ngày
    ("2025-02-03,a,\n", "trống"),                         # thiếu source
    ("03/02/2025,a,b\n", None),                           # ngày sai định dạng
])
def test_load_missing_sessions_rejects_bad_rows(tmp_path, body, match):
    p = tmp_path / "missing.csv"
    p.write_text(MISSING_HEADER + body, encoding="utf-8")
    with pytest.raises((DataValidationError, ValueError), match=match):
        load_missing_sessions(p)


def test_load_missing_sessions_rejects_wrong_columns(tmp_path):
    p = tmp_path / "missing.csv"
    p.write_text("date,reason\n2025-02-03,a\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="cột"):
        load_missing_sessions(p)


def test_sessions_after_missing():
    dates = pd.Series(pd.to_datetime(["2025-01-24", "2025-02-04", "2025-02-04", "2025-02-05"]))
    flag = sessions_after_missing(dates, [pd.Timestamp("2025-02-03")])
    assert list(flag) == [False, True, True, False]
    # Ngày ghi là thiếu nhưng có dữ liệu → mâu thuẫn, báo lỗi.
    with pytest.raises(DataValidationError, match="có dữ liệu"):
        sessions_after_missing(dates, [pd.Timestamp("2025-02-04")])
    # Ngày thiếu sau phiên cuối cùng: không có phiên nào bị đánh dấu.
    assert not sessions_after_missing(dates, [pd.Timestamp("2025-03-01")]).any()


# --- biên độ và chọn giá tham chiếu chuẩn ------------------------------------------


def _bars_frame(rows):
    """rows: (date, ticker, close, ref_price_cafef, exchange)."""
    df = pd.DataFrame(rows, columns=["date", "ticker", "close", "ref_price", "exchange"])
    df["date"] = pd.to_datetime(df["date"])
    return df


@pytest.mark.parametrize("close, outside", [
    (10700.0, False),   # đúng trần (10.000 × 1,07)
    (10750.0, False),   # trần + 1 bước giá (50đ): trong dung sai
    (10800.0, True),    # trần + 2 bước giá
    (9290.0, False),    # sàn 9.300 − 1 bước giá (10đ)
    (9280.0, True),     # sàn − 2 bước giá
])
def test_outside_band_tolerance_one_tick(cfg, close, outside):
    b = _bars_frame([("2024-01-02", "AAA", close, 10000.0, "HOSE")])
    assert outside_band(b, b["ref_price"], cfg).iloc[0] == outside


def test_outside_band_skips_nan_ref_and_other_exchange(cfg):
    b = _bars_frame([
        ("2024-01-02", "AAA", 20000.0, np.nan, "HOSE"),
        ("2024-01-02", "BBB", 20000.0, 10000.0, "OTHER"),   # OTHER không có biên độ trong cấu hình
    ])
    assert not outside_band(b, b["ref_price"], cfg).any()


# Lịch: 02, 03, 04, 08/01/2024; ngày 05/01 thiếu dữ liệu toàn thị trường.
D0, D1, D2, D3 = "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-08"
MISSING_DAY = pd.Timestamp("2024-01-05")


@pytest.fixture
def ref_case():
    """Mỗi mã một tình huống. Cột: date, ticker, close, ref_price_cafef, exchange; ref_alt và first_day riêng."""
    rows, alt, first = [], [], []

    def add(ticker, data, first_flags=None):
        for i, (d, close, cafef, a, ex) in enumerate(data):
            rows.append((d, ticker, close, cafef, ex))
            alt.append(a)
            first.append(bool(first_flags and first_flags[i]))

    add("ALT", [(D0, 10000.0, 9990.0, np.nan, "HOSE"), (D1, 10200.0, 10000.0, 10000.0, "HOSE")])
    # ref_alt = close trước 20.000 → sàn 18.600; close 18.000 vượt. ref_cafef 19.000 → sàn 17.670: hợp lệ.
    add("SW", [(D0, 20000.0, 20000.0, np.nan, "HOSE"), (D1, 18000.0, 19000.0, 20000.0, "HOSE")])
    # Cả hai cùng làm close vượt biên độ → giữ ref_alt.
    add("BOTH", [(D0, 20000.0, 20000.0, np.nan, "HOSE"), (D1, 30000.0, 21000.0, 20000.0, "HOSE")])
    # Ngày sự kiện theo ref_alt (15.000 ≠ close trước 20.000) cũng áp dụng trọng tài: close 13.000 vượt sàn
    # 13.950 theo ref_alt, nằm trong biên độ theo ref_cafef 13.000 → chọn ref_cafef (sự kiện giả / lệch ngày).
    add("EVT", [(D0, 20000.0, 20000.0, np.nan, "HOSE"), (D1, 13000.0, 13000.0, 15000.0, "HOSE")])
    # Ngày sự kiện theo ref_alt, close 12.000 vượt biên độ theo cả hai (sàn theo ref_cafef 12.090) → giữ ref_alt.
    add("EVT2", [(D0, 20000.0, 20000.0, np.nan, "HOSE"), (D1, 12000.0, 13000.0, 15000.0, "HOSE")])
    # Phiên đầu trên HOSE: không áp dụng trọng tài.
    add("FIRST", [(D0, 20000.0, 20000.0, np.nan, "OTHER"), (D1, 18000.0, 19000.0, 20000.0, "HOSE")],
        first_flags=[False, True])
    # Sau tạm ngừng (D0 → D2, bỏ D1): không áp dụng trọng tài.
    add("SUSP", [(D0, 20000.0, 20000.0, np.nan, "HOSE"), (D2, 18000.0, 19000.0, 20000.0, "HOSE")])
    # Phiên OTHER: luôn giữ ref_alt.
    add("OTH", [(D0, 20000.0, 20000.0, np.nan, "OTHER"), (D1, 18000.0, 19000.0, 20000.0, "OTHER")])
    # Phiên D3 ngay sau ngày thiếu dữ liệu 05/01: không áp dụng trọng tài.
    add("MISS", [(D2, 20000.0, 20000.0, np.nan, "HOSE"), (D3, 18000.0, 19000.0, 20000.0, "HOSE")])
    # ref_price_cafef bị cách ly (NaN, phiên đầu trên HOSE) → ref_final NaN.
    add("NONE", [(D0, 20000.0, 20000.0, np.nan, "OTHER"), (D1, 20500.0, np.nan, 20000.0, "HOSE")],
        first_flags=[False, True])
    bars = _bars_frame(rows)
    return bars, pd.Series(alt, index=bars.index, dtype="float64"), pd.Series(first, index=bars.index)


def _final_at(bars, final, source, ticker, date):
    i = bars.index[(bars["ticker"] == ticker) & (bars["date"] == pd.Timestamp(date))]
    assert len(i) == 1
    return final[i[0]], source[i[0]]


def test_select_reference_rules(ref_case, cfg):
    bars, alt, first = ref_case
    before = bars.copy()
    final, source = select_reference(bars, alt, first, [MISSING_DAY], cfg)
    pd.testing.assert_frame_equal(bars, before)  # không sửa đầu vào
    expect = {
        ("ALT", D1): (10000.0, "alt"),     # mặc định ref_alt
        ("SW", D1): (19000.0, "price"),    # trọng tài chọn ref_price_cafef
        ("BOTH", D1): (20000.0, "alt"),
        ("EVT", D1): (13000.0, "price"),
        ("EVT2", D1): (15000.0, "alt"),
        ("FIRST", D1): (20000.0, "alt"),
        ("SUSP", D2): (20000.0, "alt"),
        ("OTH", D1): (20000.0, "alt"),
        ("MISS", D3): (20000.0, "alt"),
        ("ALT", D0): (9990.0, "price"),    # ref_alt trống (phiên đầu của mã) → ref_price_cafef
    }
    for (t, d), (value, src) in expect.items():
        assert _final_at(bars, final, source, t, d) == (value, src), (t, d)
    v, s = _final_at(bars, final, source, "NONE", D1)
    assert np.isnan(v) and s == "none"


def test_select_reference_without_missing_dates_arbitrates_after_gap(ref_case, cfg):
    # Không khai báo ngày thiếu: phiên D3 của MISS là phiên bình thường → trọng tài chọn ref_price_cafef.
    bars, alt, first = ref_case
    final, source = select_reference(bars, alt, first, None, cfg)
    assert _final_at(bars, final, source, "MISS", D3) == (19000.0, "price")


def test_session_kind(ref_case, cfg):
    bars, alt, first = ref_case
    kind = session_kind(bars, alt, first, cfg, [MISSING_DAY])
    k = {(t, d.strftime("%Y-%m-%d")): v for t, d, v in zip(bars["ticker"], bars["date"], kind)}
    assert k[("ALT", D1)] == KIND_NORMAL
    assert k[("EVT", D1)] == KIND_EVENT
    assert k[("FIRST", D1)] == KIND_FIRST_DAY
    assert k[("SUSP", D2)] == KIND_AFTER_SUSPENSION
    assert k[("MISS", D3)] == KIND_AFTER_MISSING
    assert k[("ALT", D0)] == KIND_NORMAL  # phiên đầu trong dữ liệu (không có phiên trước)


# Một file tháng 1/2024: EVT có sự kiện mà "Giá điều chỉnh" CafeF bỏ sót (kiểu MWG 2021-08-30);
# GAP tăng mạnh ngay sau ngày thiếu dữ liệu 05/01.
ARB_ROWS = [
    # Mã, Ngày, đóng cửa, điều chỉnh, thay đổi, KL khớp, GT khớp, KL TT, GT TT, mở, cao, thấp
    ["EVT", "08/01/2024", 63.0, 63.0, "+1,00 (+1,61%)", 1000, 0.06, 0, 0.0, 63.0, 63.0, 63.0],
    ["GAP", "08/01/2024", 56.0, 56.0, "+1,00 (+1,82%)", 1000, 0.06, 0, 0.0, 56.0, 56.0, 56.0],
    ["EVT", "04/01/2024", 62.0, 62.0, "+2,00 (+3,33%)", 1000, 0.06, 0, 0.0, 62.0, 62.0, 62.0],
    ["GAP", "04/01/2024", 50.0, 50.0, "0 (0,00%)", 1000, 0.05, 0, 0.0, 50.0, 50.0, 50.0],
    ["EVT", "03/01/2024", 100.0, 100.0, "0 (0,00%)", 1000, 0.1, 0, 0.0, 100.0, 100.0, 100.0],
    ["GAP", "03/01/2024", 50.0, 50.0, "0 (0,00%)", 1000, 0.05, 0, 0.0, 50.0, 50.0, 50.0],
]


@pytest.fixture
def arb_file(tmp_path):
    return [_write(tmp_path / JAN_NAME, ARB_ROWS, PRICE_HEADER)]


def test_read_prices_arbitration_restores_missed_event(arb_file, cfg, tmp_path):
    p = tmp_path / "missing.csv"
    p.write_text(MISSING_HEADER + "2024-01-05,thiếu dữ liệu,test\n", encoding="utf-8")
    res = read_cafef_prices(arb_file, cfg, missing_sessions=load_missing_sessions(p))
    bars, extra = res["bars"], res["bars_extra"]
    # EVT 04/01: ref_alt = 100.000 (CafeF không điều chỉnh) làm close 62.000 vượt sàn 93.000;
    # ref_price_cafef = 60.000 cho biên độ [55.800, 64.200] → ref_final = 60.000.
    e = _row(extra, "EVT", "2024-01-04")
    assert (e["ref_alt"], e["ref_price_cafef"], e["ref_source"]) == (100000.0, 60000.0, "price")
    assert _row(bars, "EVT", "2024-01-04")["ref_price"] == 60000.0
    ev = adjustment_factors(bars, cfg)
    evt = ev[ev["ticker"] == "EVT"]
    assert list(evt["ex_date"]) == [pd.Timestamp("2024-01-04")]
    assert evt["factor"].iloc[0] == pytest.approx(0.6)
    # GAP 08/01: ngay sau ngày thiếu dữ liệu → không trọng tài, giữ ref_alt = 50.000, không có sự kiện.
    g = _row(extra, "GAP", "2024-01-08")
    assert (g["ref_alt"], g["ref_price_cafef"], g["ref_source"]) == (50000.0, 55000.0, "alt")
    assert _row(bars, "GAP", "2024-01-08")["ref_price"] == 50000.0
    assert (ev["ticker"] != "GAP").all()
    validate_bars(bars)


def test_read_prices_without_missing_sessions_arbitrates_gap_day(arb_file, cfg):
    res = read_cafef_prices(arb_file, cfg)
    g = _row(res["bars_extra"], "GAP", "2024-01-08")
    assert g["ref_source"] == "price"
    assert _row(res["bars"], "GAP", "2024-01-08")["ref_price"] == 55000.0


# --- sự kiện quyền ghi tay -------------------------------------------------------


CA_HEADER = "ticker,ex_date,cash_per_share,stock_ratio,ref,source\n"


def _actions(tmp_path, body):
    p = tmp_path / "ca.csv"
    p.write_text(CA_HEADER + body, encoding="utf-8")
    return load_corporate_actions(p)


def test_load_corporate_actions(tmp_path):
    a = _actions(tmp_path, "MIS,2024-01-04,1000,0.5,,VSD link\nREF,2024-01-03,,,25000,HOSE link\n"
                           "STK,2024-01-05,,0.2,,link\n")
    assert list(a["ticker"]) == ["REF", "MIS", "STK"]  # sắp theo ngày
    mis = a[a["ticker"] == "MIS"].iloc[0]
    assert (mis["cash_per_share"], mis["stock_ratio"]) == (1000.0, 0.5) and np.isnan(mis["ref"])
    stk = a[a["ticker"] == "STK"].iloc[0]
    assert (stk["cash_per_share"], stk["stock_ratio"]) == (0.0, 0.2)  # ô trống trong cặp = 0
    ref = a[a["ticker"] == "REF"].iloc[0]
    assert ref["ref"] == 25000.0 and np.isnan(ref["cash_per_share"])


@pytest.mark.parametrize("body, match", [
    ("MIS,2024-01-04,1000,0.5,60000,src\n", "HOẶC"),      # cả ref lẫn tỷ lệ
    ("MIS,2024-01-04,,,,src\n", "HOẶC"),                  # không có gì
    ("MIS,2024-01-04,0,0,,src\n", "bằng 0"),
    ("MIS,2024-01-04,-500,,,src\n", "âm"),
    ("MIS,2024-01-04,,,0,src\n", "> 0"),
    ("MIS,2024-01-04,500,,,\n", "trống"),                 # thiếu nguồn
    ("MIS,2024-01-04,500,,,a\nMIS,2024-01-04,,0.5,,b\n", "trùng"),
])
def test_load_corporate_actions_rejects_bad_rows(tmp_path, body, match):
    with pytest.raises(DataValidationError, match=match):
        _actions(tmp_path, body)


# MIS: sự kiện ngày 04/01 mà cả "Thay đổi" lẫn "Giá điều chỉnh" CafeF đều bỏ sót (kiểu MWG 2021-08-30).
MANUAL_ROWS = [
    ["MIS", "05/01/2024", 63.0, 63.0, "+1,00 (+1,61%)", 1000, 0.06, 0, 0.0, 63.0, 63.0, 63.0],
    ["MIS", "04/01/2024", 62.0, 62.0, f"{MINUS}38,00 ({MINUS}38,00%)", 1000, 0.06, 0, 0.0, 62.0, 62.0, 62.0],
    ["MIS", "03/01/2024", 100.0, 100.0, "0 (0,00%)", 1000, 0.1, 0, 0.0, 100.0, 100.0, 100.0],
]


@pytest.fixture
def manual_file(tmp_path):
    d = tmp_path / "prices"
    d.mkdir()
    return [_write(d / JAN_NAME, MANUAL_ROWS, PRICE_HEADER)]


def test_read_prices_applies_manual_action(manual_file, cfg, tmp_path):
    without = read_cafef_prices(manual_file, cfg)
    e = _row(without["bars_extra"], "MIS", "2024-01-04")
    assert (e["ref_price_cafef"], e["ref_alt"]) == (100000.0, 100000.0)  # cả hai nguồn bỏ sót
    assert len(adjustment_factors(without["bars"], cfg)) == 0

    acts = _actions(tmp_path, "MIS,2024-01-04,1000,0.5,,test\n")
    res = read_cafef_prices(manual_file, cfg, manual_actions=acts)
    # (100.000 − 1.000) / 1,5 = 66.000 (đúng bước giá 100)
    assert _row(res["bars"], "MIS", "2024-01-04")["ref_price"] == 66000.0
    assert _row(res["bars_extra"], "MIS", "2024-01-04")["ref_source"] == "manual"
    assert _row(res["bars"], "MIS", "2024-01-04")["close"] == 62000.0  # phiên không bị cách ly
    ev = adjustment_factors(res["bars"], cfg)
    assert list(ev["ex_date"]) == [pd.Timestamp("2024-01-04")]
    assert ev["factor"].iloc[0] == pytest.approx(0.66)
    validate_bars(res["bars"])


def test_manual_action_rounds_to_tick_and_accepts_ref(manual_file, cfg, tmp_path):
    # (100.000 − 500) / 1,5 = 66.333 → làm tròn bước giá 100 → 66.300
    res = read_cafef_prices(manual_file, cfg, manual_actions=_actions(tmp_path, "MIS,2024-01-04,500,0.5,,t\n"))
    assert _row(res["bars"], "MIS", "2024-01-04")["ref_price"] == 66300.0
    res = read_cafef_prices(manual_file, cfg, manual_actions=_actions(tmp_path, "MIS,2024-01-04,,,64000,t\n"))
    assert _row(res["bars"], "MIS", "2024-01-04")["ref_price"] == 64000.0


@pytest.mark.parametrize("body, match", [
    ("MIS,2024-01-08,1000,0.5,,t\n", "không có phiên"),    # không có phiên ngày đó
    ("MIS,2024-01-03,1000,0.5,,t\n", "phiên đầu"),         # không có close trước
])
def test_manual_action_rejects_missing_session(manual_file, cfg, tmp_path, body, match):
    with pytest.raises(DataValidationError, match=match):
        read_cafef_prices(manual_file, cfg, manual_actions=_actions(tmp_path, body))


def test_manual_action_rejects_when_cafef_has_event(arb_file, cfg, tmp_path):
    # EVT 04/01: ref_price_cafef = 60.000 ≠ close trước → CafeF đã có sự kiện → dòng ghi tay mâu thuẫn.
    with pytest.raises(DataValidationError, match="CafeF đã có sự kiện"):
        read_cafef_prices(arb_file, cfg, manual_actions=_actions(tmp_path, "EVT,2024-01-04,1000,0.5,,t\n"))


def test_apply_manual_actions_none_is_noop(ref_case, cfg):
    bars, alt, first = ref_case
    final, source = select_reference(bars, alt, first, None, cfg)
    f2, s2 = apply_manual_actions(bars, alt, final, source, None, cfg)
    pd.testing.assert_series_equal(f2, final)
    pd.testing.assert_series_equal(s2, source)
