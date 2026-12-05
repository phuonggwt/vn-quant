# Báo cáo kiểm soát rủi ro — mốc 5 (TRONG MẪU)

Tạo lúc 2026-12-05T20:03:21 bằng `scripts/risk_control_report.py`, commit `8531428` (có thay đổi chưa commit).

- Giai đoạn: 2021-02-01 → 2024-12-31. Dữ liệu cắt ở 2024-12-31 trước mọi tính toán; ngoài mẫu (2025+) không được đọc vào phép tính.
- Ngày áp tầng 5: phiên cuối tháng, 2021-01-29 → 2024-11-29 (47 tháng); chỉ dùng thông tin ≤ ngày đó. Kỳ nắm giữ: phiên thứ 2 … cuối tháng sau (quy ước mốc 2/3/4).
- Danh mục: tỷ trọng tầng 4 của mốc 4 (Σ Ledoit–Wolf, trần 10%) — Core · chia đều (cơ sở) và Momentum · ERC (ứng viên chiến lược).
- Tham số (config/risk_control.yaml, cố định): vol mục tiêu 15%/năm, exposure tối đa 1.0 (long-only, không đòn bẩy), VaR/ES 1 ngày ở mức 95%, 99%, cửa sổ 252 phiên.
- **Tiền mặt lợi suất 0% — giả định thận trọng** (không tính lãi tiền gửi).
- Σ đo rủi ro: EWMA λ = 0.94 trên cửa sổ 252 phiên, trừ TB mẫu (quyết định mốc 3); Σ của momentum là khối con của Σ cả rổ VN30.
- Exposure e = min(1, 15% / √(wᵀΣ_EWMA w)); tỷ trọng cuối = e·w, phần còn lại tiền mặt.

## 1. Nhắm mục tiêu biến động

Vol thực hiện tháng sau = độ lệch chuẩn lợi suất ngày của danh mục (tỷ trọng cuối cố định trong tháng, gồm tiền mặt) × √252; ô thiếu → 0. Chỉ ~20 lợi suất/tháng nên vol thực hiện từng tháng nhiễu.

| Danh mục | Biến thể | Exposure TB | min | max | Tháng e = 1 | Vol dự báo TB | Vol thực hiện TB | Độ lệch chuẩn vol thực hiện | TB (thực hiện − 15%) | RMSE so với 15% | Tháng > 15% | Bias ratio TB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Core · chia đều | không nhắm vol | 1.000 | 1.000 | 1.000 | 47/47 | 19.76% | 18.50% | 8.90% | 3.50% | 9.47% | 24/47 | 0.999 |
| Core · chia đều | nhắm vol 15% | 0.798 | 0.389 | 1.000 | 18/47 | 14.15% | 13.98% | 6.30% | -1.02% | 6.32% | 17/47 | 0.999 |
| Momentum · ERC | không nhắm vol | 1.000 | 1.000 | 1.000 | 47/47 | 19.61% | 18.76% | 9.06% | 3.76% | 9.72% | 27/47 | 1.013 |
| Momentum · ERC | nhắm vol 15% | 0.793 | 0.359 | 1.000 | 13/47 | 14.16% | 14.17% | 6.54% | -0.83% | 6.53% | 14/47 | 1.013 |

Bias ratio = vol thực hiện / vol dự báo (sau exposure), TB theo tháng; lý tưởng ≈ 1 (hơi < 1 vì ~20 quan sát).

## 2. Backtest VaR 1 ngày

VaR cuốn chiếu hằng ngày: tỷ trọng cuối cố định từ cuối tháng t; với mỗi phiên d trong kỳ nắm giữ, VaR tính tại phiên liền trước d (chỉ thông tin < d) và so với lợi suất danh mục ngày d. Vượt khi r < −VaR.
- Lịch sử: 252 lợi suất danh mục mô phỏng với tỷ trọng hiện tại (lợi suất thô, ô thiếu → 0); thống kê thứ tự k = ⌈n(1−α)⌉, không nội suy; ES = TB k lỗ lớn nhất.
- Gauss: μ = 0, σ từ Σ_EWMA ngày; VaR = z_α σ, ES = σ φ(z_α)/(1−α).
- Kupiec (POF): tỷ lệ vượt = kỳ vọng, χ²(1). Christoffersen (độc lập): xác suất vượt không phụ thuộc hôm trước có vượt hay không, χ²(1); coverage có điều kiện LR_cc = LR_pof + LR_ind, χ²(2). Chuỗi vượt nối các tháng theo thời gian (bỏ phiên đầu mỗi tháng).
- **Vì tiền mặt lợi suất 0, vol targeting nhân cả VaR lẫn lợi suất với cùng exposure → cờ vượt và p-value trùng hệt biến thể không nhắm vol (đã kiểm tra trong script).** Bảng dưới chỉ ghi một lần; mức VaR/ES TB khác nhau ở mục 3.

Số phiên kiểm định mỗi danh mục: 931.

| Danh mục | Cách | Mức | Số vượt | Tỷ lệ vượt | Kỳ vọng | p Kupiec | Vượt 2 ngày liền (n11) | p Christoffersen | p cc | Lỗ TB khi vượt |
|---|---|---|---|---|---|---|---|---|---|---|
| Core · chia đều | Lịch sử | 95% | 43/931 | 4.62% | 5% | 0.589 | 5 | 0.056 | 0.138 | 3.43% |
| Core · chia đều | Lịch sử | 99% | 7/931 | 0.75% | 1% | 0.426 | 0 | 0.745 | 0.691 | 4.93% |
| Core · chia đều | Gauss (EWMA) | 95% | 49/931 | 5.26% | 5% | 0.715 | 5 | 0.154 | 0.338 | 3.14% |
| Core · chia đều | Gauss (EWMA) | 99% | 24/931 | 2.58% | 1% | 0.000 | 0 | 0.259 | 0.000 | 3.57% |
| Momentum · ERC | Lịch sử | 95% | 47/931 | 5.05% | 5% | 0.946 | 5 | 0.113 | 0.283 | 3.30% |
| Momentum · ERC | Lịch sử | 99% | 7/931 | 0.75% | 1% | 0.426 | 0 | 0.745 | 0.691 | 4.98% |
| Momentum · ERC | Gauss (EWMA) | 95% | 49/931 | 5.26% | 5% | 0.715 | 5 | 0.154 | 0.338 | 3.08% |
| Momentum · ERC | Gauss (EWMA) | 99% | 22/931 | 2.36% | 1% | 0.000 | 0 | 0.302 | 0.001 | 3.70% |

p < 0,05: bác bỏ mô hình VaR ở mức ý nghĩa 5%. Lỗ TB khi vượt tính theo danh mục không nhắm vol.

## 3. Mức VaR / ES 1 ngày (TB tại cuối tháng)

| Danh mục | Biến thể | Cách | VaR 95% | ES 95% | VaR 99% | ES 99% |
|---|---|---|---|---|---|---|
| Core · chia đều | không nhắm vol | Lịch sử | 2.46% | 3.58% | 4.41% | 4.95% |
| Core · chia đều | không nhắm vol | Gauss (EWMA) | 2.05% | 2.57% | 2.90% | 3.32% |
| Core · chia đều | nhắm vol 15% | Lịch sử | 1.89% | 2.77% | 3.42% | 3.87% |
| Core · chia đều | nhắm vol 15% | Gauss (EWMA) | 1.47% | 1.84% | 2.07% | 2.38% |
| Momentum · ERC | không nhắm vol | Lịch sử | 2.29% | 3.40% | 4.24% | 4.79% |
| Momentum · ERC | không nhắm vol | Gauss (EWMA) | 2.03% | 2.55% | 2.87% | 3.29% |
| Momentum · ERC | nhắm vol 15% | Lịch sử | 1.79% | 2.65% | 3.31% | 3.74% |
| Momentum · ERC | nhắm vol 15% | Gauss (EWMA) | 1.47% | 1.84% | 2.08% | 2.38% |

## 4. Lợi suất tháng GỘP — CHƯA PHẢI KẾT QUẢ BACKTEST — chưa phí, chưa thuế, chưa luật giao dịch VN; số chính thức ở mốc 6.

Chỉ để kiểm tra hợp lý (dấu, cỡ). Lợi suất tháng = Σ e·w_i R_i + (1 − e)·0, R_i = close_adj phiên đầu → phiên cuối tháng sau (gồm cổ tức); ô thiếu → 0. Biến thể không nhắm vol trùng lợi suất gộp của mốc 4.

| Danh mục | Biến thể | TB/tháng | Độ lệch chuẩn/tháng | Vol năm hóa (× √12) | Tích lũy | Tháng xấu nhất | Tháng tốt nhất | Số tháng |
|---|---|---|---|---|---|---|---|---|
| Core · chia đều | không nhắm vol | 0.53% | 5.38% | 18.64% | 20.2% | -11.50% | 12.39% | 47 |
| Core · chia đều | nhắm vol 15% | 0.34% | 4.33% | 15.01% | 12.3% | -11.50% | 9.71% | 47 |
| Momentum · ERC | không nhắm vol | 0.84% | 5.69% | 19.71% | 38.1% | -9.56% | 17.48% | 47 |
| Momentum · ERC | nhắm vol 15% | 0.58% | 4.34% | 15.04% | 25.9% | -9.56% | 10.03% | 47 |

**CHƯA PHẢI KẾT QUẢ BACKTEST — chưa phí, chưa thuế, chưa luật giao dịch VN; số chính thức ở mốc 6.**

## 5. Giả định và giới hạn

- Tiền mặt lợi suất 0 (thận trọng). Exposure không vượt 1 (không đòn bẩy).
- Σ EWMA của momentum là khối con của Σ EWMA cả rổ VN30.
- VaR Gauss giả định μ = 0; VaR lịch sử dùng lợi suất thô (có TB) và ô thiếu trong cửa sổ → 0.
- Tỷ trọng cố định trong tháng (không trôi theo giá) khi tính vol thực hiện và lợi suất ngày của danh mục; ô thiếu trong kỳ nắm giữ → lợi suất 0.
- Kỳ nắm giữ theo quy ước mốc 2/3/4: lợi suất phiên đầu mỗi tháng không được đưa vào; thời điểm khớp lệnh, phí, thuế, lô, trần/sàn, T+2, ADV để mốc 6.
- Close CafeF nghi sai ở 2022-01-19/20 và 2024-03-06 (chưa cách ly) có thể tạo ngày vượt VaR giả.
- Chỉ 47 tháng / 931 phiên: kiểm định 99% có rất ít lần vượt kỳ vọng (~9), sức mạnh thống kê thấp. Không chỉnh vol mục tiêu hay tham số theo kết quả ở đây.

Chi tiết: `reports/risk_control/monthly.csv` (exposure, vol dự báo/thực hiện, VaR/ES tại cuối tháng, lợi suất gộp), `reports/risk_control/daily_var.csv` (VaR hằng ngày, lợi suất, cờ vượt), `reports/risk_control/var_tests.csv` (kiểm định, cả 2 biến thể). Lần chạy được ghi vào `logs/experiments.csv` (experiment = `m5_risk_control`).
