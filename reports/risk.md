# Báo cáo mô hình rủi ro Σ — mốc 3 (TRONG MẪU)

Tạo lúc 2026-12-05T03:06:28 bằng `scripts/risk_report.py`, commit `3c9d703` (có thay đổi chưa commit).

- Giai đoạn: 2021-02-01 → 2024-12-31. Dữ liệu cắt ở 2024-12-31 trước mọi tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.
- Ngày ước lượng Σ: phiên cuối tháng, 2021-01-29 → 2024-11-29 (47 tháng). Vol thực hiện: lợi suất ngày ở phiên thứ 2 … cuối tháng sau (cùng quy ước mốc 2).
- Rổ: VN30 theo thời điểm (config/vn30_membership.csv); mã ngoài rổ không có trong Σ. Số mã trong rổ/tháng: 30–30; trong Σ: 30–30.
- Tham số (config/risk.yaml, cố định): cửa sổ 252 phiên (t−251 … t); mã có < 200 lợi suất hợp lệ bị loại; EWMA λ = 0.94; năm hóa × 252.
- Ô thiếu của mã được giữ: trừ trung bình của mã trên ngày có dữ liệu rồi điền 0 (cả 3 cách dùng chung). Ngày quay lại sau tạm ngừng mang lợi suất gộp (data.returns).
- Ledoit–Wolf 2004, mục tiêu tương quan không đổi, δ tính theo công thức bài báo (tự viết, không dùng sklearn).
- Danh mục thử trên các mã của Σ: chia đều; 100 danh mục ngẫu nhiên Dirichlet(1,…,1) (seed 20210201, cùng tỷ trọng cho 3 cách); phương sai tối thiểu long-only (không trần tỷ trọng). Tỷ trọng cố định trong tháng; ô thiếu trong tháng sau tính lợi suất 0.
- Vol thực hiện = std(ddof=1) lợi suất ngày danh mục × √252 (~20 phiên/tháng → nhiễu lớn). Bias ratio = vol thực hiện / vol dự báo (lý tưởng ≈ 1); QLIKE = RV/F − ln(RV/F) − 1 và MSE = (RV − F)² trên phương sai năm hóa. Mỗi chỉ số lấy TB theo tháng (danh mục ngẫu nhiên: TB 100 danh mục trong tháng trước).

## 1. Chẩn đoán Σ

| Cách | Số điều kiện TB | Số điều kiện max | λmin nhỏ nhất (năm hóa) | % tháng xác định dương |
|---|---|---|---|---|
| Mẫu | 113.9 | 160.3 | 8.530e-03 | 100% |
| Ledoit–Wolf (tương quan không đổi) | 65.0 | 94.5 | 1.418e-02 | 100% |
| EWMA λ = 0.94 | 630.2 | 2169.4 | 7.419e-04 | 100% |

Hệ số co Ledoit–Wolf δ: TB 0.275, trung vị 0.274, min 0.161 (2023-05-31), max 0.409 (2024-03-29).

## 2. Mã bị loại khỏi Σ (thiếu dữ liệu)

Không có mã nào bị loại.

## 3. Ô thiếu trong cửa sổ của mã được giữ

- 56 / 1410 (mã, tháng) có ít nhất một ô thiếu (8 mã).
- Số ngày thiếu của các (mã, tháng) đó: trung vị 1, max 5 (giới hạn 52).
- Ảnh hưởng: phương sai của mã bị kéo thấp khoảng tỷ lệ ngày thiếu / 252 (điền 0 sau khi trừ TB).

(Mã, tháng) thiếu > 20 ngày:

Không có.

## 4. Dự báo vol tháng sau

### Chia đều

| Cách | Vol dự báo TB | Vol thực hiện TB | Bias ratio TB | Bias ratio trung vị | QLIKE TB | MSE TB | Số tháng |
|---|---|---|---|---|---|---|---|
| Mẫu | 21.52% | 18.50% | 0.870 | 0.774 | 0.3980 | 1.874e-03 | 47 |
| Ledoit–Wolf (tương quan không đổi) | 21.46% | 18.50% | 0.873 | 0.775 | 0.3983 | 1.871e-03 | 47 |
| EWMA λ = 0.94 | 19.76% | 18.50% | 0.999 | 0.904 | 0.3821 | 1.750e-03 | 47 |

### 100 danh mục ngẫu nhiên

| Cách | Vol dự báo TB | Vol thực hiện TB | Bias ratio TB | Bias ratio trung vị | QLIKE TB | MSE TB | Số tháng |
|---|---|---|---|---|---|---|---|
| Mẫu | 22.00% | 19.00% | 0.874 | 0.776 | 0.3831 | 2.023e-03 | 47 |
| Ledoit–Wolf (tương quan không đổi) | 21.95% | 19.00% | 0.876 | 0.779 | 0.3833 | 2.018e-03 | 47 |
| EWMA λ = 0.94 | 20.26% | 19.00% | 1.000 | 0.894 | 0.3719 | 1.881e-03 | 47 |

## 5. Danh mục phương sai tối thiểu long-only

Σ tốt → vol thực hiện thấp và gần vol dự báo. Danh mục này chỉ để đánh giá Σ, không phải bộ phân bổ của chiến lược.

| Cách | Vol dự báo TB | Vol thực hiện TB | Bias ratio TB | QLIKE TB | Số mã tỷ trọng > 1% (TB) | Số tháng |
|---|---|---|---|---|---|---|
| Mẫu | 14.41% | 14.28% | 1.006 | 0.2811 | 9.1 | 47 |
| Ledoit–Wolf (tương quan không đổi) | 15.26% | 14.20% | 0.945 | 0.2722 | 9.0 | 47 |
| EWMA λ = 0.94 | 10.97% | 14.88% | 1.482 | 1.0431 | 8.3 | 47 |

## 6. Quyết định sử dụng Σ (người dùng xác nhận 2026-12-05)

Bias ratio TB (vol thực hiện / vol dự báo, lý tưởng ≈ 1):

| Cách | Chia đều | 100 danh mục ngẫu nhiên | Phương sai tối thiểu | Vol thực hiện phương sai tối thiểu |
|---|---|---|---|---|
| Mẫu | 0.870 | 0.874 | 1.006 | 14.28% |
| Ledoit–Wolf (tương quan không đổi) | 0.873 | 0.876 | 0.945 | 14.20% |
| EWMA λ = 0.94 | 0.999 | 1.000 | 1.482 | 14.88% |

- **Tầng 4 (phân bổ: chia đều / ERC / HRP) dùng Σ Ledoit–Wolf.** Số điều kiện thấp nhất; danh mục phương sai tối thiểu có vol thực hiện thấp nhất và dự báo không bị đánh giá thấp nhiều như EWMA → ít bị tối ưu hóa khai thác nhiễu.
- **Tầng 5 (nhắm mục tiêu biến động) dùng EWMA để ước lượng mức rủi ro danh mục.** Với danh mục không tối ưu trên chính Σ (chia đều, ngẫu nhiên), bias ratio ≈ 1 và QLIKE, MSE thấp nhất. Chỉ dùng EWMA để đo vol của danh mục do tầng 4 chọn, không dùng để tối ưu tỷ trọng (bias ratio phương sai tối thiểu ≈ 1,5).

## 7. Giả định (đã xác nhận 2026-12-05) và giới hạn (xem docs/NHAT_KY_DU_AN.md)

- EWMA trừ TB mẫu (không giả định TB = 0 kiểu RiskMetrics) để dùng chung ma trận với 2 cách kia.
- Vol thực hiện: tỷ trọng cố định trong tháng; ô thiếu trong tháng sau (tạm ngừng, hủy niêm yết) tính lợi suất 0.
- Danh mục phương sai tối thiểu long-only không có trần tỷ trọng.
- Vol thực hiện mỗi tháng chỉ từ ~20 lợi suất ngày: bias ratio TB hơi < 1 dù dự báo đúng (bất đẳng thức Jensen); so sánh giữa các cách quan trọng hơn mức tuyệt đối.
- Close CafeF nghi sai ở các ngày cụm 2022-01-19/20 và 2024-03-06 (chưa cách ly) nằm trong mẫu: ảnh hưởng Σ của các cửa sổ chứa các ngày đó và vol thực hiện tháng 01/2022, 03/2024.
- 7 mã VN30 chưa xác minh ngày chuyển sàn ("CẦN TRA"): phiên ở sàn cũ đang tính như HOSE.
- Chỉ 47 tháng; không chọn cách ước lượng hay tham số dựa trên một chỉ số đơn lẻ ở đây.

Chi tiết: `reports/risk/monthly.csv` (chẩn đoán, δ, vol từng tháng), `reports/risk/excluded.csv`, `reports/risk/missing.csv`. Lần chạy được ghi vào `logs/experiments.csv` (experiment = `m3_risk_model`).
