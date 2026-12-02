# Báo cáo chất lượng dữ liệu CafeF (mốc 1b)

Tạo ngày 2026-12-03 bởi `scripts/data_quality_report.py`. Chỉ đánh giá DỮ LIỆU, không có kết quả chiến lược. Giai đoạn trong mẫu: 2021-02-01 → 2024-12-31 (cột `trong_mau`). Không có số liệu nào bị sửa; ô sai đã được cách ly (NaN) và ghi lại.


## 1. Tổng quan

- Số mã: **460**; số phiên (lịch cổ phiếu): **1719**; số dòng: **690,568**; khoảng ngày: 2020-01-02 → 2026-11-27.

- Mã từng thuộc VN30 theo membership: 46.

- File giá (khoảng theo tên file đã kiểm tra nối liền, không trùng (mã, ngày)):

| file | range_start | range_end | first_date | last_date | rows | sessions | codes |
|---|---|---|---|---|---|---|---|
| CafeF_LichSuGia_HOSE_20200101-20201231.xlsx | 2020-01-01 | 2020-12-31 | 2020-01-02 | 2020-12-31 | 100646 | 252 | 406 |
| CafeF_LichSuGia_HOSE_20210101-20211231.xlsx | 2021-01-01 | 2021-12-31 | 2021-01-04 | 2021-12-31 | 102646 | 250 | 415 |
| CafeF_LichSuGia_HOSE_20220101-20221231.xlsx | 2022-01-01 | 2022-12-31 | 2022-01-04 | 2022-12-30 | 101756 | 249 | 418 |
| CafeF_LichSuGia_HOSE_20230101-20231231.xlsx | 2023-01-01 | 2023-12-31 | 2023-01-03 | 2023-12-29 | 99649 | 249 | 409 |
| CafeF_LichSuGia_HOSE_20240101-20241231.xlsx | 2024-01-01 | 2024-12-31 | 2024-01-02 | 2024-12-31 | 99111 | 250 | 407 |
| CafeF_LichSuGia_HOSE_20250101-20251231.xlsx | 2025-01-01 | 2025-12-31 | 2025-01-02 | 2025-12-31 | 97469 | 248 | 406 |
| CafeF_LichSuGia_HOSE_20260101-20261128.xlsx | 2026-01-01 | 2026-11-28 | 2026-01-05 | 2026-11-27 | 89291 | 221 | 419 |

- File chỉ số:

| file | range_start | range_end | first_date | last_date | rows | sessions | codes |
|---|---|---|---|---|---|---|---|
| CafeF_ThongKeDatLenh_VN30INDEX_20200101-20201231.xlsx | 2020-01-01 | 2020-12-31 | 2020-01-02 | 2020-12-31 | 256 | 256 | 1 |
| CafeF_ThongKeDatLenh_VN30INDEX_20210101-20211231.xlsx | 2021-01-01 | 2021-12-31 | 2021-01-04 | 2021-12-31 | 248 | 248 | 1 |
| CafeF_ThongKeDatLenh_VN30INDEX_20220101-20221231.xlsx | 2022-01-01 | 2022-12-31 | 2022-01-04 | 2022-12-30 | 243 | 243 | 1 |
| CafeF_ThongKeDatLenh_VN30INDEX_20230101-20231231.xlsx | 2023-01-01 | 2023-12-31 | 2023-01-03 | 2023-12-29 | 244 | 244 | 1 |
| CafeF_ThongKeDatLenh_VN30INDEX_20240101-20241231.xlsx | 2024-01-01 | 2024-12-31 | 2024-01-02 | 2024-12-31 | 247 | 247 | 1 |
| CafeF_ThongKeDatLenh_VN30INDEX_20250101-20251231.xlsx | 2025-01-01 | 2025-12-31 | 2025-01-02 | 2025-12-31 | 203 | 203 | 1 |
| CafeF_ThongKeDatLenh_VN30INDEX_20260101-20261128.xlsx | 2026-01-01 | 2026-11-28 | 2026-01-05 | 2026-11-27 | 223 | 223 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20200101-20201231.xlsx | 2020-01-01 | 2020-12-31 | 2020-01-02 | 2020-12-31 | 247 | 247 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20210101-20211231.xlsx | 2021-01-01 | 2021-12-31 | 2021-01-04 | 2021-12-31 | 248 | 248 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20220101-20221231.xlsx | 2022-01-01 | 2022-12-31 | 2022-01-04 | 2022-12-30 | 244 | 244 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20230101-20231231.xlsx | 2023-01-01 | 2023-12-31 | 2023-01-03 | 2023-12-29 | 246 | 246 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20240101-20241231.xlsx | 2024-01-01 | 2024-12-31 | 2024-01-02 | 2024-12-31 | 247 | 247 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20250101-20251231.xlsx | 2025-01-01 | 2025-12-31 | 2025-01-02 | 2025-12-31 | 248 | 248 | 1 |
| CafeF_ThongKeDatLenh_VNINDEX_20260101-20261128.xlsx | 2026-01-01 | 2026-11-28 | 2026-01-05 | 2026-11-27 | 223 | 223 | 1 |


### Phiên đầu trên HOSE trong dữ liệu (niêm yết mới / chuyển sàn)

69 mã có phiên đầu trên HOSE sau ngày đầu dữ liệu; trong đó 9 phiên CafeF ghi 'Thay đổi' = giá đóng cửa (ref bị cách ly). Mã chuyển sàn: các phiên trước được gán exchange = OTHER.

| first_hose_day | ticker | other_sessions | other_from | loai | ref_bi_cach_ly |
|---|---|---|---|---|---|
| 2020-12-31 | BKG |  |  | niem_yet_moi | có |
| 2021-01-06 | TNH |  |  | niem_yet_moi | có |
| 2021-01-08 | VIX | 248 | 2020-01-02 | chuyen_san | có |
| 2021-01-21 | MIG | 257 | 2020-01-02 | chuyen_san | có |
| 2021-01-21 | NHA | 258 | 2020-01-02 | chuyen_san | có |
| 2023-12-01 | SBG |  |  | niem_yet_moi | có |
| 2024-01-12 | HNA |  |  | niem_yet_moi | có |
| 2024-01-18 | QNP |  |  | niem_yet_moi | có |
| 2024-01-26 | TCI | 995 | 2020-01-02 | chuyen_san | có |

Chi tiết: `reports/data_quality/first_hose_day.csv`

- Mã ngừng có giá trước ngày cuối dữ liệu (hủy niêm yết / chuyển sàn đi): 48. Chi tiết: `reports/data_quality/delisted.csv`


## 1b. Lịch sử sàn (config/exchange_history.csv) và mã nghi chuyển sàn

Sàn của mỗi phiên lấy từ file ghi tay có nguồn; phiên không thuộc giai đoạn nào là HOSE. Dòng source = 'CẦN TRA' chưa có ngày nên CHƯA dùng để gán sàn.

| ticker | exchange | start_date | end_date | source | dang_dung |
|---|---|---|---|---|---|
| MIG | OTHER |  | 2021-01-12 | CafeF ref=0 ngày lên HOSE 2021-01-21; sàn cũ cần xác minh | có |
| NHA | OTHER |  | 2021-01-12 | CafeF ref=0 ngày lên HOSE 2021-01-21; sàn cũ cần xác minh | có |
| VIX | OTHER |  | 2020-12-28 | CafeF ref=0 ngày lên HOSE 2021-01-08; sàn cũ cần xác minh | có |
| TCI | OTHER |  | 2024-01-12 | CafeF ref=0 ngày lên HOSE 2024-01-26; sàn cũ cần xác minh | có |
| MCH | OTHER |  |  | CẦN TRA | không |
| BCM | OTHER |  |  | CẦN TRA | không |
| VIB | OTHER |  |  | CẦN TRA | không |
| SHB | OTHER |  |  | CẦN TRA | không |
| ACB | OTHER |  |  | CẦN TRA | không |
| LPB | OTHER |  |  | CẦN TRA | không |
| DGC | OTHER |  |  | CẦN TRA | không |

Mã VN30 đang chờ tra ngày chuyển sàn (7): ACB, BCM, DGC, LPB, MCH, SHB, VIB. Các phiên ở sàn cũ của những mã này hiện vẫn tính là HOSE.


### Kiểm tra nhất quán: mã đang trong VN30 phải ở sàn HOSE

0 phiên vi phạm.

_(không có dòng nào)_


### Mã nghi chuyển sàn, chưa xác minh (heuristic, chỉ để liệt kê)

Dấu hiệu UPCoM: quý có ≥ 60% phiên ref ≠ close trước (bỏ các quý cột 'Thay đổi' nhiễu: 2021Q4–2023Q3, 2026). Biên độ lớn: ≥ 3 phiên |biến động| > 7,5% khi ref = close trước (HOSE chỉ ±7%; có thể là báo động giả ở ngày GDKHQ 2020–2021). Chỉ xét phiên đang ghi HOSE. Mã đã có trong exchange_history (kể cả dòng chờ) không lặp lại ở đây.

40 mã (0 mã từng thuộc VN30).

| ticker | quy_dau | quy_cuoi | so_quy | ty_le_tb | ngay_nghi_chuyen | so_ngay_bien_do_lon | bien_do_tu | bien_do_den | vn30 | trang_thai |
|---|---|---|---|---|---|---|---|---|---|---|
| ABR |  |  |  |  |  | 70 | 2020-02-07 | 2022-01-19 | không | nghi chuyển sàn, chưa xác minh |
| ACG | 2021Q3 | 2021Q3 | 1 | 0.9487 | 2021-10-01 |  |  |  | không | nghi chuyển sàn, chưa xác minh |
| ADG | 2020Q1 | 2020Q4 | 4 | 0.8449 | 2021-01-04 |  |  |  | không | nghi chuyển sàn, chưa xác minh |
| BBC |  |  |  |  |  | 7 | 2021-04-01 | 2021-08-16 | không | nghi chuyển sàn, chưa xác minh |
| BSI |  |  |  |  |  | 13 | 2021-05-10 | 2021-08-16 | không | nghi chuyển sàn, chưa xác minh |
| CTR | 2020Q1 | 2021Q3 | 7 | 0.913 | 2021-10-01 |  |  |  | không | nghi chuyển sàn, chưa xác minh |
| DBT |  |  |  |  |  | 18 | 2020-03-05 | 2020-10-14 | không | nghi chuyển sàn, chưa xác minh |
| DC4 |  |  |  |  |  | 8 | 2020-02-07 | 2020-09-25 | không | nghi chuyển sàn, chưa xác minh |
| DSC | 2021Q1 | 2024Q3 | 7 | 0.7804 | 2024-10-01 | 65 | 2020-01-22 | 2023-12-14 | không | nghi chuyển sàn, chưa xác minh |
| EVF | 2020Q1 | 2021Q3 | 4 | 0.6538 | 2021-10-01 | 6 | 2020-01-07 | 2021-09-07 | không | nghi chuyển sàn, chưa xác minh |
| GSP |  |  |  |  |  | 3 | 2020-07-23 | 2021-08-20 | không | nghi chuyển sàn, chưa xác minh |
| HAP |  |  |  |  |  | 6 | 2020-06-23 | 2021-08-23 | không | nghi chuyển sàn, chưa xác minh |
| HAX |  |  |  |  |  | 3 | 2020-04-17 | 2022-07-21 | không | nghi chuyển sàn, chưa xác minh |
| HHV | 2021Q3 | 2021Q3 | 1 | 0.7812 | 2021-10-01 | 55 | 2020-01-06 | 2021-06-02 | không | nghi chuyển sàn, chưa xác minh |
| HPX |  |  |  |  |  | 4 | 2020-03-27 | 2024-03-20 | không | nghi chuyển sàn, chưa xác minh |
| HTG | 2021Q1 | 2021Q1 | 1 | 0.6364 | 2021-04-01 | 9 | 2020-03-12 | 2021-08-16 | không | nghi chuyển sàn, chưa xác minh |
| KHG |  |  |  |  |  | 5 | 2021-07-20 | 2021-07-26 | không | nghi chuyển sàn, chưa xác minh |
| LAF |  |  |  |  |  | 8 | 2021-04-16 | 2021-07-16 | không | nghi chuyển sàn, chưa xác minh |
| NAB | 2021Q1 | 2023Q4 | 4 | 0.7477 | 2023-12-28 | 3 | 2020-10-21 | 2021-11-03 | không | nghi chuyển sàn, chưa xác minh |
| NHT | 2020Q4 | 2021Q2 | 3 | 0.6933 | 2021-06-30 | 8 | 2020-01-03 | 2021-10-27 | không | nghi chuyển sàn, chưa xác minh |
| NTC | 2020Q1 | 2025Q3 | 15 | 0.9575 | 2025-10-01 |  |  |  | không | nghi chuyển sàn, chưa xác minh |
| NTL |  |  |  |  |  | 3 | 2020-03-30 | 2023-12-15 | không | nghi chuyển sàn, chưa xác minh |
| ORS | 2020Q4 | 2021Q3 | 4 | 0.7778 | 2021-10-01 | 13 | 2020-03-03 | 2024-01-18 | không | nghi chuyển sàn, chưa xác minh |
| PAN |  |  |  |  |  | 4 | 2020-01-31 | 2021-08-20 | không | nghi chuyển sàn, chưa xác minh |
| PGV | 2020Q4 | 2021Q3 | 4 | 0.7893 | 2021-09-30 | 14 | 2020-01-21 | 2021-07-06 | không | nghi chuyển sàn, chưa xác minh |
| PJT |  |  |  |  |  | 3 | 2020-07-29 | 2024-07-24 | không | nghi chuyển sàn, chưa xác minh |
| PVP | 2021Q1 | 2021Q3 | 3 | 0.7336 | 2021-09-30 | 12 | 2020-04-17 | 2022-12-28 | không | nghi chuyển sàn, chưa xác minh |
| QBS |  |  |  |  |  | 6 | 2021-05-17 | 2021-07-30 | không | nghi chuyển sàn, chưa xác minh |
| SIP | 2020Q1 | 2021Q3 | 7 | 0.9488 | 2021-09-30 |  |  |  | không | nghi chuyển sàn, chưa xác minh |
| SSC |  |  |  |  |  | 18 | 2021-03-31 | 2022-06-24 | không | nghi chuyển sàn, chưa xác minh |
| TAL | 2024Q1 | 2025Q2 | 6 | 0.7126 | 2025-07-01 | 4 | 2024-05-13 | 2025-02-07 | không | nghi chuyển sàn, chưa xác minh |
| TCD |  |  |  |  |  | 4 | 2020-08-25 | 2024-07-08 | không | nghi chuyển sàn, chưa xác minh |
| TCL |  |  |  |  |  | 3 | 2020-03-24 | 2021-07-15 | không | nghi chuyển sàn, chưa xác minh |
| TDP |  |  |  |  |  | 16 | 2020-01-31 | 2024-01-26 | không | nghi chuyển sàn, chưa xác minh |
| THG |  |  |  |  |  | 3 | 2020-06-25 | 2023-06-15 | không | nghi chuyển sàn, chưa xác minh |
| TVB |  |  |  |  |  | 11 | 2020-12-10 | 2021-08-18 | không | nghi chuyển sàn, chưa xác minh |
| VCG |  |  |  |  |  | 6 | 2020-08-12 | 2023-06-14 | không | nghi chuyển sàn, chưa xác minh |
| VFG |  |  |  |  |  | 6 | 2021-04-01 | 2021-08-09 | không | nghi chuyển sàn, chưa xác minh |
| VND |  |  |  |  |  | 12 | 2021-04-05 | 2021-08-03 | không | nghi chuyển sàn, chưa xác minh |
| VPG |  |  |  |  |  | 3 | 2020-04-13 | 2021-07-01 | không | nghi chuyển sàn, chưa xác minh |

Chi tiết: `reports/data_quality/suspect_transfers.csv`


## 2. Lịch giao dịch cổ phiếu so với chỉ số

| index | status | so_ngay | trong_mau |
|---|---|---|---|
| VN30 | chi_so_co_co_phieu_khong | 2 | 0 |
| VN30 | co_phieu_co_chi_so_khong | 66 | 17 |
| VNINDEX | chi_so_co_co_phieu_khong | 2 | 0 |
| VNINDEX | co_phieu_co_chi_so_khong | 20 | 14 |

| date | index | status | trong_mau |
|---|---|---|---|
| 2020-01-06 | VN30 | co_phieu_co_chi_so_khong | không |
| 2020-01-07 | VN30 | co_phieu_co_chi_so_khong | không |
| 2020-02-19 | VN30 | co_phieu_co_chi_so_khong | không |
| 2021-02-01 | VN30 | co_phieu_co_chi_so_khong | có |
| 2021-08-30 | VN30 | co_phieu_co_chi_so_khong | có |
| 2021-11-15 | VN30 | co_phieu_co_chi_so_khong | có |
| 2022-01-18 | VN30 | co_phieu_co_chi_so_khong | có |
| 2022-02-15 | VN30 | co_phieu_co_chi_so_khong | có |
| 2022-05-31 | VN30 | co_phieu_co_chi_so_khong | có |
| 2022-07-01 | VN30 | co_phieu_co_chi_so_khong | có |
| 2022-07-04 | VN30 | co_phieu_co_chi_so_khong | có |
| 2022-07-05 | VN30 | co_phieu_co_chi_so_khong | có |
| 2023-03-15 | VN30 | co_phieu_co_chi_so_khong | có |
| 2023-03-16 | VN30 | co_phieu_co_chi_so_khong | có |
| 2023-04-19 | VN30 | co_phieu_co_chi_so_khong | có |
| 2023-04-26 | VN30 | co_phieu_co_chi_so_khong | có |
| 2023-11-02 | VN30 | co_phieu_co_chi_so_khong | có |
| 2024-07-23 | VN30 | co_phieu_co_chi_so_khong | có |
| 2024-08-09 | VN30 | co_phieu_co_chi_so_khong | có |
| 2024-11-15 | VN30 | co_phieu_co_chi_so_khong | có |
| 2025-03-13 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-05-08 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-05-23 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-05-27 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-08-14 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-08-15 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-08-18 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-08-19 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-08-28 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-04 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-05 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-06 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-07 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-10 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-11 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-12 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-13 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-14 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-17 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-18 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-19 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-20 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-21 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-24 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-25 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-26 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-27 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-11-28 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-01 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-02 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-03 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-04 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-05 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-08 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-09 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-10 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-11 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-12 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-15 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-16 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-17 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-18 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-19 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-22 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-23 | VN30 | co_phieu_co_chi_so_khong | không |
| 2025-12-24 | VN30 | co_phieu_co_chi_so_khong | không |
| 2026-01-29 | VN30 | chi_so_co_co_phieu_khong | không |
| 2026-01-30 | VN30 | chi_so_co_co_phieu_khong | không |
| 2020-01-14 | VNINDEX | co_phieu_co_chi_so_khong | không |
| 2020-01-15 | VNINDEX | co_phieu_co_chi_so_khong | không |
| 2020-03-13 | VNINDEX | co_phieu_co_chi_so_khong | không |
| 2020-03-16 | VNINDEX | co_phieu_co_chi_so_khong | không |
| 2020-03-17 | VNINDEX | co_phieu_co_chi_so_khong | không |
| 2021-08-30 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2021-11-15 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2022-01-18 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2022-05-31 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2022-07-01 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2022-07-04 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2022-07-05 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2023-04-19 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2023-04-26 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2023-11-02 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2024-05-17 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2024-07-23 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2024-08-09 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2024-11-15 | VNINDEX | co_phieu_co_chi_so_khong | có |
| 2025-03-13 | VNINDEX | co_phieu_co_chi_so_khong | không |
| 2026-01-29 | VNINDEX | chi_so_co_co_phieu_khong | không |
| 2026-01-30 | VNINDEX | chi_so_co_co_phieu_khong | không |

Chi tiết: `reports/data_quality/calendar_diff.csv`


### Ô chỉ số bị cách ly (điểm = NaN): điểm 0,00 và cách ly tay (config/index_quarantine.csv)

| date | index | close | change_text | reason | source | trong_mau |
|---|---|---|---|---|---|---|
| 2020-01-06 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2020-01-07 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2020-01-24 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2020-01-27 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2020-01-28 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2020-02-19 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2020-04-02 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2021-02-01 | VN30 | 1,550 | 1.549,81 (+0,79%) | Điểm 1.549,81: +47,8% so với 29/01 (1.048,31) rồi −30,3% ngày 02/02 (1.079,70); % ghi kèm +0,79% mâu thuẫn; VNINDEX cùng ngày −2,0% | Kiểm tra tay mốc 1b | có |
| 2025-02-03 | VN30 | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |
| 2024-05-17 | VNINDEX | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | có |
| 2025-02-03 | VNINDEX | 0 | 0,00 (0,00%) | diem_chi_so<=0 (thiếu số liệu) | tự động | không |


### Phiên chỉ số có |lợi suất| > 7% (so với phiên có điểm liền trước)

0 phiên. Chỉ số GIÁ gồm các mã bị giới hạn ±7%/phiên nên vượt 7% là đáng nghi (trừ khi gộp nhiều phiên do thiếu điểm — xem prev_date).

_(không có dòng nào)_


### % thay đổi CafeF ghi so với % tính lại từ điểm (lệch > 0,01%)

93 dòng lệch (lệch ngay sau phiên thiếu điểm là do % tính lại gộp nhiều phiên).

| date | index | change_text | pct_reported | pct_calc | diff | trong_mau |
|---|---|---|---|---|---|---|
| 2020-07-06 | VN30 | 803,46 (+2,27%) | 0.0227 | 0.01721 | 0.005495 | không |
| 2020-11-25 | VN30 | 960,63 (+0,11%) | 0.0011 | 0.000625 | 0.000475 | không |
| 2021-02-02 | VN30 | 1.079,70 (+4,84%) | 0.0484 | 0.02994 | 0.01846 | có |
| 2021-02-18 | VN30 | 1.187,94 (+1,69%) | 0.0169 | 0.01109 | 0.00581 | có |
| 2021-08-31 | VN30 | 1.428,66 (-0,17%) | -0.0017 | 0.007113 | -0.008813 | có |
| 2021-11-16 | VN30 | 1.517,22 (-0,75%) | -0.0075 | -0.007016 | -0.000484 | có |
| 2022-01-19 | VN30 | 1.482,55 (+0,37%) | 0.0037 | 0.002665 | 0.001035 | có |
| 2022-02-16 | VN30 | 1.521,47 (-0,39%) | -0.0039 | 0.0109 | -0.0148 | có |
| 2022-04-19 | VN30 | 1.440,61 (-5,10%) | -0.051 | -0.01883 | -0.03217 | có |
| 2022-04-21 | VN30 | 1.426,87 (-0,95%) | -0.0095 | -0.006012 | -0.003488 | có |
| 2022-06-01 | VN30 | 1.335,49 (+0,49%) | 0.0049 | -0.005496 | 0.0104 | có |
| 2022-07-06 | VN30 | 1.211,94 (-2,42%) | -0.0242 | -0.02961 | 0.00541 | có |
| 2022-08-01 | VN30 | 1.256,25 (+1,82%) | 0.0182 | 0.01968 | -0.001483 | có |
| 2022-10-28 | VN30 | 1.029,49 (-0,22%) | -0.0022 | 0.0009626 | -0.003163 | có |
| 2023-03-17 | VN30 | 1.047,71 (+0,07%) | 0.0007 | 0.009987 | -0.009287 | có |
| 2023-04-20 | VN30 | 1.053,61 (-0,24%) | -0.0024 | -0.01028 | 0.007877 | có |
| 2023-04-27 | VN30 | 1.041,54 (-0,35%) | -0.0035 | 0.004339 | -0.007839 | có |
| 2023-11-03 | VN30 | 1.086,19 (-0,12%) | -0.0012 | 0.03284 | -0.03404 | có |
| 2024-07-24 | VN30 | 1.280,51 (+0,14%) | 0.0014 | -0.01447 | 0.01587 | có |
| 2024-08-12 | VN30 | 1.271,44 (+0,52%) | 0.0052 | 0.02263 | -0.01743 | có |
| 2024-11-18 | VN30 | 1.270,23 (-0,08%) | -0.0008 | -0.01276 | 0.01196 | có |
| 2025-03-14 | VN30 | 1.387,03 (-0,02%) | -0.0002 | -0.003849 | 0.003649 | không |
| 2025-05-09 | VN30 | 1.352,25 (+0,09%) | 0.0009 | 0.02072 | -0.01982 | không |
| 2025-05-26 | VN30 | 1.423,85 (+1,03%) | 0.0103 | 0.01014 | 0.0001621 | không |
| 2025-05-28 | VN30 | 1.432,19 (+0,33%) | 0.0033 | 0.005857 | -0.002557 | không |
| 2025-05-30 | VN30 | 1.423,68 (-0,55%) | -0.0055 | -0.00581 | 0.0003101 | không |
| 2025-08-01 | VN30 | 1.630,78 (+0,59%) | 0.0059 | 0.009627 | -0.003727 | không |
| 2025-08-20 | VN30 | 1.828,46 (+0,99%) | 0.0099 | 0.04262 | -0.03272 | không |
| 2025-08-29 | VN30 | 1.865,38 (+0,22%) | 0.0022 | 0.008859 | -0.006659 | không |
| 2025-12-25 | VN30 | 1.976,21 (-2,32%) | -0.0232 | 0.06383 | -0.08703 | không |
| 2026-03-05 | VN30 | 1.942,76 (-0,70%) | -0.007 | 0.01723 | -0.02423 | không |
| 2026-05-12 | VN30 | 2.053,97 (+1.514,38%) | 15.14 | 0.006596 | 15.14 | không |
| 2026-06-18 | VN30 | 1.967,22 (+1.448,14%) | 14.48 | 0.005135 | 14.48 | không |
| 2026-07-06 | VN30 | 1.991,00 (-0,58%) | -0.0058 | -0.005991 | 0.000191 | không |
| 2026-07-09 | VN30 | 1.987,00 (-0,57%) | -0.0057 | -0.005506 | -0.0001945 | không |
| 2026-07-13 | VN30 | 1.940,00 (-1,56%) | -0.0156 | -0.01573 | 0.0001281 | không |
| 2026-07-14 | VN30 | 1.946,00 (+0,32%) | 0.0032 | 0.003093 | 0.0001072 | không |
| 2026-07-31 | VN30 | 1.886,27 (+2,01%) | 0.0201 | 0 | 0.0201 | không |
| 2026-08-03 | VN30 | 1.917,69 (+2,44%) | 0.0244 | 0.01666 | 0.007743 | không |
| 2026-09-30 | VN30 | 1.890,57 (-0,85%) | -0.0085 | -0.01242 | 0.003922 | không |

_… còn 53 dòng, xem file CSV._

Chi tiết: `reports/data_quality/index_pct_mismatch.csv`

Lưu ý: VN30INDEX, VNINDEX là chỉ số GIÁ, không gồm cổ tức.


## 3. Mã VN30 thiếu giá khi đang ở trong rổ

Lịch xét = lịch cổ phiếu ∪ ngày VNINDEX có điểm (để thấy cả phiên thiếu toàn thị trường).

Tổng 76 (mã, ngày) thiếu ở 33 mã.

| ticker | so_phien_thieu | trong_mau | ngay_dau | ngay_cuoi |
|---|---|---|---|---|
| ACB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| BCM | 2 | 0 | 2026-01-29 | 2026-01-30 |
| BID | 2 | 0 | 2026-01-29 | 2026-01-30 |
| CTG | 2 | 0 | 2026-01-29 | 2026-01-30 |
| DGC | 2 | 0 | 2026-01-29 | 2026-01-30 |
| EIB | 1 | 0 | 2020-11-24 | 2020-11-24 |
| FPT | 3 | 0 | 2020-11-24 | 2026-01-30 |
| GAS | 2 | 0 | 2026-01-29 | 2026-01-30 |
| GVR | 2 | 0 | 2026-01-29 | 2026-01-30 |
| HDB | 3 | 0 | 2020-11-24 | 2026-01-30 |
| HPG | 3 | 0 | 2020-03-11 | 2026-01-30 |
| LPB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| MBB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| MSN | 2 | 0 | 2026-01-29 | 2026-01-30 |
| MWG | 2 | 0 | 2026-01-29 | 2026-01-30 |
| NVL | 2 | 1 | 2020-11-24 | 2021-02-09 |
| PLX | 2 | 0 | 2026-01-29 | 2026-01-30 |
| SAB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| SHB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| SSB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| SSI | 2 | 0 | 2026-01-29 | 2026-01-30 |
| STB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| TCB | 2 | 0 | 2026-01-29 | 2026-01-30 |
| TCH | 1 | 0 | 2020-11-27 | 2020-11-27 |
| TPB | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VCB | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VHM | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VIB | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VIC | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VJC | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VNM | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VPB | 3 | 0 | 2025-08-14 | 2026-01-30 |
| VRE | 3 | 0 | 2025-08-14 | 2026-01-30 |

Theo ngày (ngày thiếu nhiều mã cùng lúc là phiên thiếu toàn thị trường):

| date | so_ma |
|---|---|
| 2026-01-30 | 30 |
| 2026-01-29 | 30 |
| 2025-08-14 | 9 |
| 2020-11-24 | 4 |
| 2020-03-11 | 1 |
| 2020-11-27 | 1 |
| 2021-02-09 | 1 |

Chi tiết: `reports/data_quality/vn30_missing.csv`


## 4. Ô bị cách ly trong bars

232 dòng có ô bị cách ly (giá trị gốc trong bars_rejected).

| reason | so_dong |
|---|---|
| high<max(open,close) | 120 |
| low>min(open,close) | 100 |
| ref<=0 (phiên đầu trên HOSE) | 9 |
| gia_mo_cao_thap_<=0 | 3 |

Ngày có nhiều dòng OHL bị cách ly nhất:

| date | so_dong |
|---|---|
| 2020-12-30 | 41 |
| 2021-02-08 | 40 |
| 2025-05-06 | 26 |
| 2025-05-07 | 23 |
| 2025-05-08 | 20 |
| 2021-02-09 | 19 |
| 2020-11-25 | 10 |
| 2021-08-10 | 9 |
| 2025-05-05 | 9 |
| 2023-12-18 | 3 |

_… còn 18 dòng, xem file CSV._

Dòng thuộc mã đang trong VN30 tại ngày đó:

| date | ticker | exchange | open | high | low | close | ref_price | volume | reason | lech_dong | vn30_tai_ngay |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2020-12-30 | PNJ | HOSE | 78,500 | 81,300 | 79,000 | 80,400 | 78,500 | 1345200 | low>min(open,close) | 500 | có |
| 2021-08-10 | NVL | HOSE | 106,000 | 107,000 | 104,700 | 104,600 | 106,000 | 3114300 | low>min(open,close) | 100 | có |
| 2025-05-06 | STB | HOSE | 39,400 | 39,700 | 39,050 | 38,850 | 39,500 | 8137000 | low>min(open,close) | 200 | có |
| 2025-05-08 | MWG | HOSE | 60,100 | 60,200 | 58,900 | 60,300 | 60,100 | 9463100 | high<max(open,close) | 100 | có |
| 2025-05-08 | SSB | HOSE | 18,550 | 18,650 | 18,400 | 18,700 | 18,550 | 2035800 | high<max(open,close) | 50 | có |

Chi tiết: `reports/data_quality/bars_rejected.csv`


## 5. Chẩn đoán giá tham chiếu: ref so với close phiên trước

Trên HOSE (và HNX), giá tham chiếu = close phiên trước, trừ ngày GDKHQ. Lệch nhiều ở ngày thường → cột nguồn nhiễu. Ở UPCoM giá tham chiếu = bình quân gia quyền phiên trước nên ref ≠ close là BÌNH THƯỜNG: các phiên UPCOM/OTHER (theo exchange_history) bị tách khỏi mục này.

Số phiên bị tách ra (UPCOM/OTHER): 1,758. Lưu ý: mã nghi chuyển sàn chưa có ngày trong exchange_history (mục 1b) vẫn đang tính là HOSE nên còn nằm trong mục này.

| year | cach | so_dong | ref_khac_close_truoc | lech_dung_1_buoc | lech_hon_1_buoc |
|---|---|---|---|---|---|
| 2020 | ref_price (close − thay đổi) | 99247 | 2521 | 158 | 2363 |
| 2021 | ref_price (close − thay đổi) | 102376 | 4061 | 944 | 3117 |
| 2022 | ref_price (close − thay đổi) | 101506 | 34107 | 22384 | 11723 |
| 2023 | ref_price (close − thay đổi) | 99398 | 20979 | 11845 | 9134 |
| 2024 | ref_price (close − thay đổi) | 99093 | 1436 | 123 | 1312 |
| 2025 | ref_price (close − thay đổi) | 97458 | 1262 | 113 | 1149 |
| 2026 | ref_price (close − thay đổi) | 89272 | 5437 | 920 | 1178 |
| 2020 | ref_alt | 99247 | 367 | 0 | 367 |
| 2021 | ref_alt | 102376 | 399 | 0 | 399 |
| 2022 | ref_alt | 101506 | 399 | 0 | 399 |
| 2023 | ref_alt | 99398 | 345 | 0 | 345 |
| 2024 | ref_alt | 99093 | 378 | 0 | 378 |
| 2025 | ref_alt | 97458 | 348 | 0 | 348 |
| 2026 | ref_alt | 89272 | 374 | 2 | 372 |


## 6. Kiểm tra biên độ ±7% (dung sai 1 bước giá)

Chỉ xét sàn HOSE (bỏ phiên OTHER). Phân loại: phiên đầu trên HOSE (biên độ ngày đầu khác), sau tạm ngừng, ngày GDKHQ (theo chính cách tính ref đó), bình thường. Cách đáng tin hơn là cách có ít vi phạm 'bình thường' hơn.

| kind | cach | so_phien | trong_mau | ma_vn30 |
|---|---|---|---|---|
| binh_thuong | ref_price | 734 | 333 | 89 |
| ngay_GDKHQ | ref_price | 1705 | 1481 | 84 |
| phien_dau_tren_HOSE | ref_price | 25 | 4 | 1 |
| sau_tam_ngung | ref_price | 22 | 12 | 3 |
| binh_thuong | ref_alt | 1018 | 491 | 107 |
| ngay_GDKHQ | ref_alt | 21 | 13 | 3 |
| sau_tam_ngung | ref_alt | 55 | 30 | 8 |

Vi phạm 'bình thường' theo ref_price, mã từng thuộc VN30:

| date | ticker | prev_close | ref | close | floor | ceiling | pct_vs_ref | kind | trong_mau | vn30 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2020-01-10 | SHB | 6,500 | 6,500 | 7,100 | 6,050 | 6,950 | 0.09231 | binh_thuong | không | có |
| 2020-02-05 | SHB | 6,800 | 6,800 | 7,400 | 6,330 | 7,270 | 0.08824 | binh_thuong | không | có |
| 2020-02-12 | ACB | 23,700 | 23,700 | 25,600 | 22,050 | 25,350 | 0.08017 | binh_thuong | không | có |
| 2020-02-26 | SHB | 7,300 | 7,300 | 8,000 | 6,790 | 7,810 | 0.09589 | binh_thuong | không | có |
| 2020-02-27 | SHB | 8,000 | 8,000 | 8,800 | 7,440 | 8,560 | 0.1 | binh_thuong | không | có |
| 2020-02-28 | SHB | 8,800 | 8,800 | 9,600 | 8,190 | 9,410 | 0.09091 | binh_thuong | không | có |
| 2020-03-02 | SHB | 9,600 | 9,600 | 10,500 | 8,930 | 10,250 | 0.09375 | binh_thuong | không | có |
| 2020-03-03 | SHB | 10,500 | 10,500 | 11,300 | 9,770 | 11,200 | 0.07619 | binh_thuong | không | có |
| 2020-03-05 | SHB | 12,000 | 12,000 | 12,900 | 11,200 | 12,800 | 0.075 | binh_thuong | không | có |
| 2020-03-09 | ACB | 25,300 | 25,300 | 23,300 | 23,550 | 27,050 | -0.07905 | binh_thuong | không | có |
| 2020-03-09 | SHB | 12,400 | 12,400 | 11,200 | 11,550 | 13,250 | -0.09677 | binh_thuong | không | có |
| 2020-03-10 | SHB | 11,200 | 11,200 | 10,100 | 10,450 | 11,950 | -0.09821 | binh_thuong | không | có |
| 2020-03-11 | SHB | 10,100 | 10,100 | 11,100 | 9,400 | 10,800 | 0.09901 | binh_thuong | không | có |
| 2020-03-23 | ACB | 21,400 | 21,400 | 19,300 | 19,950 | 22,850 | -0.09813 | binh_thuong | không | có |
| 2020-03-23 | VIB | 14,700 | 14,700 | 13,100 | 13,700 | 15,700 | -0.1088 | binh_thuong | không | có |
| 2020-03-30 | ACB | 19,700 | 19,700 | 18,200 | 18,350 | 21,050 | -0.07614 | binh_thuong | không | có |
| 2020-03-30 | PLX | 39,500 | 39,500 | 35,800 | 36,750 | 42,250 | -0.09367 | binh_thuong | không | có |
| 2020-04-01 | LPB | 5,600 | 5,600 | 6,100 | 5,210 | 5,990 | 0.08929 | binh_thuong | không | có |
| 2020-04-06 | ACB | 19,100 | 19,100 | 20,600 | 17,800 | 20,400 | 0.07853 | binh_thuong | không | có |
| 2020-04-06 | DGC | 19,900 | 19,900 | 21,400 | 18,550 | 21,250 | 0.07538 | binh_thuong | không | có |
| 2020-04-06 | LPB | 6,000 | 6,000 | 6,500 | 5,580 | 6,420 | 0.08333 | binh_thuong | không | có |
| 2020-04-06 | SHB | 13,300 | 13,300 | 14,600 | 12,400 | 14,200 | 0.09774 | binh_thuong | không | có |
| 2020-04-09 | SSI | 14,350 | 14,350 | 13,200 | 13,350 | 15,350 | -0.08014 | binh_thuong | không | có |
| 2020-04-15 | LPB | 6,500 | 6,500 | 7,100 | 6,050 | 6,950 | 0.09231 | binh_thuong | không | có |
| 2020-04-16 | BCM | 19,100 | 19,100 | 21,500 | 17,800 | 20,400 | 0.1257 | binh_thuong | không | có |

_… còn 64 dòng, xem file CSV._

Chi tiết: `reports/data_quality/band_violations_ref_price.csv`

Vi phạm 'bình thường' theo ref_alt, mã từng thuộc VN30:

| date | ticker | prev_close | ref | close | floor | ceiling | pct_vs_ref | kind | trong_mau | vn30 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2020-01-10 | SHB | 6,500 | 6,500 | 7,100 | 6,050 | 6,950 | 0.09231 | binh_thuong | không | có |
| 2020-02-03 | BCM | 28,000 | 28,000 | 24,200 | 26,050 | 29,950 | -0.1357 | binh_thuong | không | có |
| 2020-02-05 | BCM | 25,000 | 25,000 | 27,000 | 23,250 | 26,750 | 0.08 | binh_thuong | không | có |
| 2020-02-05 | SHB | 6,800 | 6,800 | 7,400 | 6,330 | 7,270 | 0.08824 | binh_thuong | không | có |
| 2020-02-12 | ACB | 23,700 | 23,700 | 25,600 | 22,050 | 25,350 | 0.08017 | binh_thuong | không | có |
| 2020-02-26 | SHB | 7,300 | 7,300 | 8,000 | 6,790 | 7,810 | 0.09589 | binh_thuong | không | có |
| 2020-02-27 | SHB | 8,000 | 8,000 | 8,800 | 7,440 | 8,560 | 0.1 | binh_thuong | không | có |
| 2020-02-28 | SHB | 8,800 | 8,800 | 9,600 | 8,190 | 9,410 | 0.09091 | binh_thuong | không | có |
| 2020-03-02 | LPB | 7,100 | 7,100 | 7,900 | 6,610 | 7,590 | 0.1127 | binh_thuong | không | có |
| 2020-03-02 | SHB | 9,600 | 9,600 | 10,500 | 8,930 | 10,250 | 0.09375 | binh_thuong | không | có |
| 2020-03-03 | LPB | 7,900 | 7,900 | 8,700 | 7,350 | 8,450 | 0.1013 | binh_thuong | không | có |
| 2020-03-03 | SHB | 10,500 | 10,500 | 11,300 | 9,770 | 11,200 | 0.07619 | binh_thuong | không | có |
| 2020-03-05 | SHB | 12,000 | 12,000 | 12,900 | 11,200 | 12,800 | 0.075 | binh_thuong | không | có |
| 2020-03-09 | ACB | 25,300 | 25,300 | 23,300 | 23,550 | 27,050 | -0.07905 | binh_thuong | không | có |
| 2020-03-09 | LPB | 8,500 | 8,500 | 7,200 | 7,910 | 9,090 | -0.1529 | binh_thuong | không | có |
| 2020-03-09 | SHB | 12,400 | 12,400 | 11,200 | 11,550 | 13,250 | -0.09677 | binh_thuong | không | có |
| 2020-03-09 | VIB | 18,200 | 18,200 | 16,100 | 16,950 | 19,450 | -0.1154 | binh_thuong | không | có |
| 2020-03-10 | SHB | 11,200 | 11,200 | 10,100 | 10,450 | 11,950 | -0.09821 | binh_thuong | không | có |
| 2020-03-11 | SHB | 10,100 | 10,100 | 11,100 | 9,400 | 10,800 | 0.09901 | binh_thuong | không | có |
| 2020-03-23 | ACB | 21,400 | 21,400 | 19,300 | 19,950 | 22,850 | -0.09813 | binh_thuong | không | có |
| 2020-03-23 | BCM | 18,600 | 18,600 | 17,000 | 17,300 | 19,900 | -0.08602 | binh_thuong | không | có |
| 2020-03-23 | LPB | 6,800 | 6,800 | 5,900 | 6,330 | 7,270 | -0.1324 | binh_thuong | không | có |
| 2020-03-23 | VIB | 14,700 | 14,700 | 13,100 | 13,700 | 15,700 | -0.1088 | binh_thuong | không | có |
| 2020-03-24 | MCH | 54,000 | 54,000 | 60,000 | 50,300 | 57,700 | 0.1111 | binh_thuong | không | có |
| 2020-03-25 | BCM | 16,100 | 16,100 | 17,900 | 15,000 | 17,200 | 0.1118 | binh_thuong | không | có |

_… còn 82 dòng, xem file CSV._

Chi tiết: `reports/data_quality/band_violations_ref_alt.csv`


## 7. Sự kiện điều chỉnh (adjustment_factors) — hai cách tính ref

Toàn thị trường: cách A (ref_price) 67,578 sự kiện; cách B (ref_alt) 2,613 sự kiện.

Mã VN30, trung bình sự kiện/mã/năm: A = 18.0; B = 1.0 (thực tế khoảng 1–3).

| ticker | A_2020 | A_2021 | A_2022 | A_2023 | A_2024 | A_2025 | A_2026 | B_2020 | B_2021 | B_2022 | B_2023 | B_2024 | B_2025 | B_2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ACB | 2 | 4 | 93 | 49 | 2 | 2 | 2 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| BCM | 129 | 4 | 3 | 0 | 2 | 1 | 2 | 1 | 2 | 1 | 1 | 1 | 0 | 1 |
| BID | 0 | 2 | 66 | 40 | 2 | 2 | 5 | 1 | 1 | 0 | 1 | 1 | 1 | 2 |
| BSR | 0 | 0 | 0 | 0 | 0 | 3 | 2 | 0 | 0 | 0 | 0 | 0 | 1 | 1 |
| BVH | 0 | 4 | 9 | 31 | 2 | 2 | 2 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| CTD | 0 | 2 | 22 | 25 | 2 | 3 | 2 | 1 | 1 | 0 | 1 | 1 | 2 | 1 |
| CTG | 0 | 5 | 97 | 37 | 1 | 3 | 2 | 1 | 2 | 0 | 1 | 0 | 2 | 1 |
| DGC | 1 | 2 | 3 | 1 | 2 | 2 | 10 | 2 | 2 | 2 | 1 | 1 | 1 | 1 |
| EIB | 0 | 5 | 73 | 51 | 2 | 1 | 0 | 0 | 0 | 0 | 2 | 1 | 0 | 0 |
| FPT | 1 | 1 | 4 | 2 | 3 | 4 | 4 | 2 | 2 | 2 | 2 | 2 | 3 | 3 |
| GAS | 0 | 2 | 2 | 2 | 2 | 2 | 2 | 1 | 1 | 1 | 2 | 1 | 1 | 1 |
| GVR | 32 | 5 | 89 | 45 | 2 | 2 | 2 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| HDB | 2 | 4 | 81 | 60 | 3 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 1 | 1 |
| HPG | 1 | 3 | 75 | 35 | 2 | 2 | 3 | 1 | 1 | 1 | 0 | 1 | 1 | 2 |
| KDH | 0 | 1 | 53 | 48 | 2 | 2 | 2 | 1 | 1 | 1 | 1 | 1 | 1 | 0 |
| LPB | 119 | 5 | 101 | 63 | 1 | 2 | 12 | 2 | 1 | 2 | 1 | 1 | 0 | 1 |
| MBB | 0 | 5 | 82 | 55 | 1 | 3 | 3 | 1 | 1 | 1 | 2 | 1 | 2 | 2 |
| MCH | 197 | 215 | 218 | 211 | 232 | 226 | 3 | 1 | 2 | 0 | 1 | 3 | 2 | 2 |
| MSN | 0 | 2 | 4 | 0 | 1 | 0 | 1 | 1 | 2 | 2 | 0 | 0 | 0 | 0 |
| MWG | 0 | 1 | 19 | 31 | 1 | 2 | 3 | 1 | 0 | 2 | 0 | 1 | 1 | 1 |
| NVL | 1 | 3 | 21 | 61 | 0 | 1 | 6 | 0 | 3 | 0 | 0 | 0 | 0 | 2 |
| PDR | 0 | 2 | 17 | 43 | 1 | 2 | 1 | 2 | 2 | 1 | 0 | 1 | 1 | 0 |
| PLX | 0 | 1 | 48 | 47 | 2 | 2 | 2 | 2 | 1 | 1 | 1 | 1 | 1 | 1 |
| PNJ | 0 | 2 | 6 | 2 | 3 | 3 | 3 | 2 | 2 | 4 | 3 | 2 | 2 | 2 |
| POW | 0 | 7 | 105 | 58 | 1 | 2 | 1 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| REE | 0 | 0 | 5 | 1 | 2 | 3 | 9 | 1 | 0 | 2 | 2 | 2 | 2 | 2 |
| ROS | 0 | 5 | 109 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SAB | 0 | 1 | 4 | 2 | 3 | 2 | 18 | 2 | 1 | 3 | 3 | 3 | 1 | 2 |
| SBT | 0 | 6 | 93 | 49 | 1 | 2 | 2 | 1 | 0 | 1 | 1 | 0 | 1 | 1 |
| SHB | 1 | 3 | 98 | 54 | 1 | 4 | 1 | 1 | 2 | 1 | 1 | 1 | 3 | 1 |
| SSB | 0 | 8 | 91 | 59 | 2 | 1 | 2 | 0 | 2 | 2 | 1 | 1 | 0 | 1 |
| SSI | 0 | 4 | 88 | 47 | 2 | 3 | 2 | 2 | 2 | 1 | 1 | 1 | 2 | 1 |
| STB | 0 | 3 | 105 | 45 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| TCB | 0 | 6 | 77 | 45 | 3 | 2 | 3 | 0 | 0 | 0 | 0 | 2 | 1 | 2 |
| TCH | 1 | 6 | 127 | 90 | 0 | 2 | 2 | 2 | 1 | 3 | 1 | 0 | 2 | 1 |
| TCX | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
| TPB | 1 | 9 | 76 | 43 | 3 | 4 | 2 | 1 | 1 | 0 | 2 | 2 | 1 | 1 |
| VCB | 0 | 2 | 2 | 1 | 1 | 4 | 3 | 1 | 1 | 0 | 1 | 0 | 2 | 1 |
| VHM | 0 | 3 | 8 | 14 | 1 | 2 | 3 | 0 | 1 | 1 | 0 | 0 | 0 | 2 |
| VIB | 143 | 3 | 83 | 52 | 3 | 4 | 3 | 1 | 1 | 1 | 3 | 3 | 2 | 2 |
| VIC | 0 | 1 | 3 | 1 | 1 | 3 | 0 | 0 | 1 | 0 | 0 | 0 | 1 | 0 |
| VJC | 0 | 1 | 2 | 0 | 1 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| VNM | 0 | 0 | 5 | 2 | 4 | 4 | 3 | 2 | 3 | 3 | 2 | 3 | 2 | 2 |
| VPB | 0 | 6 | 88 | 54 | 2 | 3 | 3 | 0 | 1 | 1 | 1 | 1 | 1 | 2 |
| VPL | 0 | 0 | 0 | 0 | 0 | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| VRE | 0 | 3 | 90 | 35 | 1 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |


### 15 sự kiện lớn nhất của mã VN30 theo cách A (ref_price)

| ex_date | ticker | prev_close | ref_price | factor |
|---|---|---|---|---|
| 2022-06-03 | DGC | 233,600 | 107,600 | 0.4606 |
| 2023-09-14 | SAB | 166,800 | 83,400 | 0.5 |
| 2024-06-20 | TCB | 48,300 | 24,150 | 0.5 |
| 2025-12-05 | VIC | 267,000 | 133,500 | 0.5 |
| 2026-08-06 | VHM | 153,000 | 76,500 | 0.5 |
| 2022-06-16 | MWG | 147,700 | 73,900 | 0.5003 |
| 2021-10-07 | VPB | 61,600 | 34,230 | 0.5557 |
| 2025-10-29 | BSR | 26,000 | 16,100 | 0.6192 |
| 2026-04-23 | PNJ | 110,000 | 73,300 | 0.6664 |
| 2026-10-29 | TCB | 33,500 | 22,350 | 0.6672 |
| 2022-09-28 | VPB | 27,400 | 18,300 | 0.6679 |
| 2025-03-12 | VCB | 96,800 | 64,750 | 0.6689 |
| 2025-12-17 | CTG | 51,000 | 35,250 | 0.6912 |
| 2025-02-11 | MCH | 219,300 | 154,700 | 0.7054 |
| 2021-08-25 | VIB | 35,850 | 50,500 | 1.409 |


### 5 sự kiện lớn nhất của mã VN30 theo cách B (ref_alt) — để đối chiếu tay với tin cổ tức

| ex_date | ticker | prev_close | ref_price | factor | thay_doi_gia_tham_chieu |
|---|---|---|---|---|---|
| 2022-06-03 | DGC | 233,600 | 107,700 | 0.461 | -53.90% |
| 2024-06-20 | TCB | 48,300 | 24,150 | 0.5 | -50.00% |
| 2025-12-05 | VIC | 267,000 | 133,500 | 0.5 | -50.00% |
| 2023-09-14 | SAB | 166,800 | 83,400 | 0.5 | -50.00% |
| 2026-08-06 | VHM | 153,000 | 76,500 | 0.5 | -50.00% |


## 8. Đối chiếu lợi suất: close_adj của mình so với 'Giá điều chỉnh' CafeF (mã VN30)

Liệt kê ngày |lợi suất của mình − lợi suất CafeF| > 0.5%. Lợi suất tính bằng data.returns.

**Lưu ý:** cách B KHÔNG phải phép kiểm tra độc lập: ref_alt được suy từ chính 'Giá điều chỉnh' của CafeF, nên khớp CafeF gần như theo cấu tạo. Phép đối chiếu này chỉ kiểm tra được cách A; tính đúng của các sự kiện cách B phải đối chiếu tay với tin cổ tức (mục 7).

Cách A_ref_price: 1,350 (mã, ngày) lệch; 15 ngày lệch lớn nhất:

| date | ticker | ret_mine | ret_ref | diff | trong_mau |
|---|---|---|---|---|---|
| 2021-09-08 | SSI | -0.2674 | 0.06921 | -0.3366 | có |
| 2021-08-25 | DGC | 0.3321 | 0.003923 | 0.3282 | có |
| 2021-06-09 | VIB | -0.2489 | 0.05121 | -0.3001 | có |
| 2021-08-25 | VIB | -0.2673 | 0.03197 | -0.2993 | có |
| 2023-06-09 | TPB | -0.2715 | 0.01426 | -0.2857 | có |
| 2021-05-31 | HPG | -0.2146 | 0.06812 | -0.2827 | có |
| 2021-06-09 | NVL | -0.2184 | 0.06028 | -0.2787 | có |
| 2022-04-20 | PDR | -0.2599 | 0.008735 | -0.2686 | có |
| 2021-07-12 | MBB | -0.2879 | -0.03925 | -0.2487 | có |
| 2020-10-01 | HDB | -0.2077 | 0.03158 | -0.2392 | không |
| 2021-07-07 | CTG | -0.1948 | 0.03924 | -0.2341 | có |
| 2020-02-04 | SHB | 0.04615 | 0.2594 | -0.2133 | không |
| 2021-08-25 | POW | -0.1445 | 0.06651 | -0.211 | có |
| 2021-08-25 | LPB | -0.1983 | 0.00878 | -0.2071 | có |
| 2021-06-10 | ACB | -0.1967 | 0.004373 | -0.2011 | có |

Cách B_ref_alt: 0 (mã, ngày) lệch; 15 ngày lệch lớn nhất:

_(không có dòng nào)_

| ticker | A_ref_price_so_ngay | A_ref_price_trong_mau | B_ref_alt_so_ngay | B_ref_alt_trong_mau |
|---|---|---|---|---|
| ACB | 6 | 3 | 0 | 0 |
| BCM | 110 | 6 | 0 | 0 |
| BID | 6 | 3 | 0 | 0 |
| BSR | 2 | 0 | 0 | 0 |
| BVH | 4 | 2 | 0 | 0 |
| CTD | 2 | 0 | 0 | 0 |
| CTG | 5 | 3 | 0 | 0 |
| DGC | 9 | 4 | 0 | 0 |
| EIB | 4 | 3 | 0 | 0 |
| FPT | 8 | 4 | 0 | 0 |
| GAS | 5 | 2 | 0 | 0 |
| GVR | 36 | 2 | 0 | 0 |
| HDB | 8 | 4 | 0 | 0 |
| HPG | 5 | 2 | 0 | 0 |
| KDH | 9 | 5 | 0 | 0 |
| LPB | 133 | 10 | 0 | 0 |
| MBB | 6 | 3 | 0 | 0 |
| MCH | 593 | 413 | 0 | 0 |
| MSN | 6 | 4 | 0 | 0 |
| MWG | 7 | 2 | 0 | 0 |
| NVL | 9 | 7 | 0 | 0 |
| PDR | 10 | 6 | 0 | 0 |
| PLX | 5 | 2 | 0 | 0 |
| PNJ | 7 | 3 | 0 | 0 |
| POW | 10 | 8 | 0 | 0 |
| REE | 3 | 2 | 0 | 0 |
| ROS | 60 | 60 | 0 | 0 |
| SAB | 9 | 5 | 0 | 0 |
| SBT | 6 | 4 | 0 | 0 |
| SHB | 13 | 11 | 0 | 0 |
| SSB | 5 | 4 | 0 | 0 |
| SSI | 10 | 6 | 0 | 0 |
| STB | 3 | 2 | 0 | 0 |
| TCB | 3 | 1 | 0 | 0 |
| TCH | 46 | 42 | 0 | 0 |
| TCX | 1 | 0 | 0 | 0 |
| TPB | 9 | 3 | 0 | 0 |
| VCB | 7 | 3 | 0 | 0 |
| VHM | 6 | 3 | 0 | 0 |
| VIB | 127 | 5 | 0 | 0 |
| VIC | 8 | 6 | 0 | 0 |
| VJC | 5 | 2 | 0 | 0 |
| VNM | 9 | 3 | 0 | 0 |
| VPB | 6 | 3 | 0 | 0 |
| VPL | 3 | 0 | 0 | 0 |
| VRE | 6 | 3 | 0 | 0 |
