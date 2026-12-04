# Báo cáo phân bổ danh mục — mốc 4 (TRONG MẪU)

Tạo lúc 2026-12-05T03:26:48 bằng `scripts/portfolio_report.py`, commit `04e8b3d` (có thay đổi chưa commit).

- Giai đoạn: 2021-02-01 → 2024-12-31. Dữ liệu (giá và chỉ số) cắt ở 2024-12-31 trước mọi tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.
- Ngày tính tỷ trọng: phiên cuối tháng, 2021-01-29 → 2024-11-29 (47 tháng); chỉ dùng thông tin ≤ ngày đó. Kỳ nắm giữ: phiên thứ 2 … cuối tháng sau (quy ước mốc 2/3).
- Rổ: VN30 theo thời điểm; mã ngoài rổ có tỷ trọng 0. Số mã trong rổ/tháng: 30–30.
- Σ: Ledoit–Wolf (tương quan không đổi) của mốc 3, cửa sổ 252 phiên, năm hóa. Vũ trụ momentum dùng khối con của Σ cả rổ.
- Tham số (config/portfolio.yaml, cố định): trần 10%/mã, momentum top 15 theo z-score momentum 12-1 (mốc 2), long-only, tổng tỷ trọng = 1.
- Cách chia: chia đều; nghịch đảo vol (w ∝ 1/σ_i); ERC (thuật toán tọa độ vòng, hội tụ khi max |RC_i − 1/n| < 1e-10, tối đa 10000 vòng, không hội tụ → dừng); HRP (López de Prado 2016: d = √((1−ρ)/2), single linkage, quasi-diagonal, chia đôi đệ quy theo inverse-variance).
- Trần áp SAU khi chia: phần vượt chia lại tỷ lệ cho các mã chưa chạm trần, lặp đến khi thỏa. Khi trần ràng buộc, ERC không còn đóng góp rủi ro bằng nhau chính xác.

## 1. Chẩn đoán rủi ro (TB theo tháng)

RC = tỷ lệ đóng góp rủi ro w_i(Σw)_i / wᵀΣw; n hiệu dụng = 1/Σw²; tỷ lệ đa dạng hóa = Σw_iσ_i / √(wᵀΣw). Vol dự báo theo Σ Ledoit–Wolf (năm hóa).

| Vũ trụ | Cách chia | Số mã | n hiệu dụng | Vol dự báo | RC max | RC min | Tỷ lệ đa dạng hóa | Tỷ trọng lớn nhất | Số tháng trần ràng buộc | Số mã chạm trần TB |
|---|---|---|---|---|---|---|---|---|---|---|
| Core (cả rổ VN30) | Chia đều | 30.0 | 30.0 | 21.46% | 5.31% | 1.48% | 1.55 | 3.33% | 0/47 | 0.0 |
| Core (cả rổ VN30) | Nghịch đảo vol | 30.0 | 28.9 | 20.44% | 4.01% | 2.02% | 1.57 | 5.81% | 0/47 | 0.0 |
| Core (cả rổ VN30) | ERC | 30.0 | 27.3 | 19.72% | 3.33% | 3.33% | 1.60 | 8.77% | 0/47 | 0.0 |
| Core (cả rổ VN30) | HRP | 30.0 | 22.1 | 18.45% | 6.06% | 1.93% | 1.63 | 10.00% | 14/47 | 0.5 |
| Momentum (top 15) | Chia đều | 15.0 | 15.0 | 22.80% | 10.00% | 3.44% | 1.48 | 6.67% | 0/47 | 0.0 |
| Momentum (top 15) | Nghịch đảo vol | 15.0 | 14.5 | 21.83% | 7.70% | 4.64% | 1.49 | 10.00% | 5/47 | 0.1 |
| Momentum (top 15) | ERC | 15.0 | 14.2 | 21.45% | 6.76% | 5.76% | 1.51 | 10.00% | 38/47 | 1.1 |
| Momentum (top 15) | HRP | 15.0 | 13.4 | 20.95% | 8.90% | 4.58% | 1.52 | 10.00% | 46/47 | 3.0 |

## 2. Vòng quay (turnover)

Turnover tháng = ½ Σ|w_t − w_{t−1} đã trôi theo lợi suất kỳ nắm giữ|. Tháng đầu (xây từ tiền mặt) không tính. Lợi suất phiên đầu mỗi tháng không đưa vào phần trôi (quy ước kỳ nắm giữ), nên turnover hơi thấp hơn thực tế.

| Vũ trụ | Cách chia | Turnover TB/tháng | Turnover năm hóa (× 12) | Số tháng |
|---|---|---|---|---|
| Core (cả rổ VN30) | Chia đều | 3.37% | 40% | 46 |
| Core (cả rổ VN30) | Nghịch đảo vol | 3.76% | 45% | 46 |
| Core (cả rổ VN30) | ERC | 4.05% | 49% | 46 |
| Core (cả rổ VN30) | HRP | 6.92% | 83% | 46 |
| Momentum (top 15) | Chia đều | 13.91% | 167% | 46 |
| Momentum (top 15) | Nghịch đảo vol | 14.69% | 176% | 46 |
| Momentum (top 15) | ERC | 15.20% | 182% | 46 |
| Momentum (top 15) | HRP | 16.79% | 202% | 46 |

## 3. Chọn mã momentum

- Số mã momentum/tháng: 15–15. Số mã mới vào danh sách mỗi tháng: TB 1.8, min 0, max 5.
- (Mã, tháng) trong rổ bị loại khỏi Σ vì thiếu dữ liệu: 0. (Mã, tháng) trong Σ nhưng không có z-score momentum: 0.

## 4. Lợi suất tháng GỘP — CHƯA PHẢI KẾT QUẢ BACKTEST — chưa phí, chưa thuế, chưa luật giao dịch VN; số chính thức ở mốc 6.

Chỉ để kiểm tra hợp lý (dấu, cỡ, thứ tự). Lợi suất tháng = Σ w_i R_i, R_i = close_adj phiên đầu → phiên cuối tháng sau (gồm cổ tức); ô thiếu → 0. Lợi suất phiên đầu mỗi tháng bị bỏ qua, nên tích lũy không khớp một chuỗi giá liên tục.

| Danh mục | TB/tháng | Độ lệch chuẩn/tháng | Vol năm hóa (× √12) | Tích lũy | Tháng xấu nhất | Tháng tốt nhất | Số tháng |
|---|---|---|---|---|---|---|---|
| Core (cả rổ VN30) · Chia đều | 0.53% | 5.38% | 18.64% | 20.2% | -11.50% | 12.39% | 47 |
| Core (cả rổ VN30) · Nghịch đảo vol | 0.49% | 5.13% | 17.77% | 18.3% | -11.11% | 12.04% | 47 |
| Core (cả rổ VN30) · ERC | 0.40% | 5.03% | 17.42% | 13.9% | -10.76% | 10.91% | 47 |
| Core (cả rổ VN30) · HRP | 0.28% | 4.81% | 16.66% | 8.2% | -9.97% | 10.20% | 47 |
| Momentum (top 15) · Chia đều | 0.92% | 5.92% | 20.50% | 42.1% | -9.83% | 18.69% | 47 |
| Momentum (top 15) · Nghịch đảo vol | 0.90% | 5.71% | 19.79% | 41.8% | -9.69% | 18.07% | 47 |
| Momentum (top 15) · ERC | 0.84% | 5.69% | 19.71% | 38.1% | -9.56% | 17.48% | 47 |
| Momentum (top 15) · HRP | 0.85% | 5.52% | 19.11% | 39.2% | -9.48% | 16.17% | 47 |
| VN30INDEX (chỉ số giá, không gồm cổ tức) | 0.52% | 5.32% | 18.43% | 19.6% | -11.26% | 11.95% | 47 |

**CHƯA PHẢI KẾT QUẢ BACKTEST — chưa phí, chưa thuế, chưa luật giao dịch VN; số chính thức ở mốc 6.**

## 5. Giả định và giới hạn

- Trần áp sau khi chia (cả ERC/HRP); chẩn đoán RC là sau trần.
- HRP dùng trực tiếp d = √((1−ρ)/2) cho single linkage (không thêm bước khoảng cách Euclid trên các cột của d như bài báo gốc).
- Σ của vũ trụ momentum là khối con của Σ Ledoit–Wolf ước lượng trên cả rổ VN30 (δ, r̄ chung).
- Kỳ nắm giữ theo quy ước mốc 2/3 (close phiên đầu → close phiên cuối tháng sau); thời điểm khớp lệnh, phí, thuế, lô, trần/sàn, ADV để mốc 6. Ô thiếu trong kỳ nắm giữ → lợi suất 0.
- Mã trong rổ thiếu dữ liệu Σ hoặc thiếu tín hiệu → tỷ trọng 0 (ghi trong `selection.csv`).
- VN30INDEX: chỉ số giá (không gồm cổ tức) → so sánh thiên lệch có lợi cho danh mục; điểm 2021-02-01 bị cách ly nên lợi suất tháng 02/2021 của chỉ số tính từ close 29/01 (gồm cả phiên 01/02).
- Close CafeF nghi sai ở 2022-01-19/20 và 2024-03-06 (chưa cách ly); 7 mã VN30 chưa xác minh ngày chuyển sàn.
- Chỉ 47 tháng; không chọn cách chia hay tham số dựa trên lợi suất gộp ở đây.

Chi tiết: `reports/portfolio/weights_{core|momentum}_{method}.csv` (tỷ trọng từng tháng), `reports/portfolio/diagnostics.csv`, `reports/portfolio/gross_returns.csv`, `reports/portfolio/selection.csv`. Lần chạy được ghi vào `logs/experiments.csv` (experiment = `m4_portfolio`).
