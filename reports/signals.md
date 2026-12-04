# Báo cáo tín hiệu — mốc 2 (TRONG MẪU)

Tạo lúc 2026-12-04T08:40:54 bằng `scripts/signal_report.py`, commit `b0b6a72` (có thay đổi chưa commit).

- Giai đoạn: 2021-02-01 → 2024-12-31. Dữ liệu cắt ở 2024-12-31 trước mọi tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.
- Ngày tín hiệu: phiên cuối tháng, 2021-01-29 → 2024-11-29 (47 tháng). Lợi suất tương lai: close phiên đầu → close phiên cuối tháng sau (tháng 02/2021 → 12/2024).
- Rổ: VN30 theo thời điểm (config/vn30_membership.csv); mã ngoài rổ không có tín hiệu. Số mã trong rổ/tháng: 30–30.
- Tham số (config/signals.yaml, cố định): momentum t−252 → t−21 phiên; low-vol 252 phiên; tối thiểu 200 lợi suất hợp lệ trong cửa sổ; IC cần ≥ 10 mã; 3 nhóm.
- Lợi suất từ close_adj (gồm cổ tức) qua `data.returns`. Tín hiệu chuẩn hóa rank → z-score trong rổ.
- IC = tương quan hạng Spearman mỗi tháng. IC-IR = mean/std và t = mean/(std/√n) theo tháng, không năm hóa.

## 1. IC

| Tín hiệu | IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Số tháng | Số mã/tháng (min–max) |
|---|---|---|---|---|---|---|---|
| Momentum 12-1 | 0.047 | 0.313 | 0.15 | 1.03 | 51.1% | 47 | 30–30 |
| Low-vol (−σ 252 phiên) | -0.010 | 0.285 | -0.03 | -0.23 | 51.1% | 47 | 30–30 |

## 2. Lợi suất theo nhóm hạng (tercile, chia đều, TB tháng)

Nhóm 1 = tín hiệu thấp nhất, nhóm 3 = cao nhất. Chênh lệch = nhóm 3 − nhóm 1 (chưa trừ phí).

| Tín hiệu | Nhóm 1 | Nhóm 2 | Nhóm 3 | Chênh lệch 3 − 1 | t-stat chênh lệch | Số tháng |
|---|---|---|---|---|---|---|
| Momentum 12-1 | -0.24% | 0.94% | 0.90% | 1.15% | 1.33 | 47 |
| Low-vol (−σ 252 phiên) | 0.80% | 0.47% | 0.33% | -0.47% | -0.62 | 47 |

## 3. Phân tích phụ: đảo chiều hay tiếp diễn ngắn hạn (KHÔNG phải tín hiệu)

IC Spearman giữa lợi suất tháng vừa qua (close cuối tháng t−1 → close cuối tháng t) và lợi suất tháng sau, trong rổ VN30 tại t. IC âm = đảo chiều, IC dương = tiếp diễn.

| IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Số tháng |
|---|---|---|---|---|---|
| 0.017 | 0.256 | 0.07 | 0.46 | 51.1% | 47 |

## 4. Tương quan hạng cắt ngang giữa momentum và low-vol

| TB | Min | Max | Số tháng |
|---|---|---|---|
| -0.118 | -0.694 | 0.590 | 47 |

## 5. Giới hạn dữ liệu liên quan (xem docs/NHAT_KY_DU_AN.md)

- Close CafeF nghi sai ở các ngày cụm 2022-01-19/20 và 2024-03-06 (chưa cách ly) nằm trong mẫu: ảnh hưởng lợi suất ngày, low-vol và lợi suất tháng 01/2022, 03/2024.
- 7 mã VN30 chưa xác minh ngày chuyển sàn ("CẦN TRA"): phiên ở sàn cũ đang tính như HOSE.
- Số tháng ít (~47): t-stat chỉ mang tính tham khảo; không chọn tham số dựa trên bảng này.

Chi tiết từng tháng: `reports/signals/ic_monthly.csv`, `reports/signals/groups_monthly.csv`. Lần chạy được ghi vào `logs/experiments.csv` (experiment = `m2_signal_ic`).
