# Phân tích bổ sung — mốc 7a (TRONG MẪU)

Tạo lúc 2026-12-06T08:41:28 bằng `scripts/robustness_report.py`, commit `7d1a03f` (có thay đổi chưa commit).

- Giai đoạn: 2021-02-01 → 2024-12-31; dữ liệu cắt ở 2024-12-31 ngay khi đọc. Chưa chạy ngoài mẫu.
- 3 chiến lược đã khai báo ở mốc 6, cùng bộ máy và luật giao dịch VN. Lãi suất phi rủi ro 0; năm hóa 252 phiên.
- Kiểm tra: chạy lại ở mức chi phí ×1 và ×0 khớp NAV sau chi phí / gộp của mốc 6 (`reports/backtest/nav.csv`), sai lệch tương đối lớn nhất 2.2e-16.

## 1. Chỉ số hiệu quả (sau chi phí)

| Chiến lược | Lợi suất năm hóa | Vol | Sharpe | Sortino | Max drawdown | Đỉnh → đáy | Phiên đáy → hồi phục | Đợt dưới đỉnh dài nhất (phiên) | Calmar | Tháng thắng | Skew | Kurtosis |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 8.92% | 20.34% | 0.52 | 0.71 | -39.99% | 06/04/2022 → 15/11/2022 | chưa hồi phục | 686 (chưa hồi phục) | 0.22 | 66% | -0.61 | 6.16 |
| (b) Momentum · ERC, nhắm vol 15% | 6.07% | 15.56% | 0.46 | 0.62 | -34.08% | 06/04/2022 → 31/10/2023 | chưa hồi phục | 686 (chưa hồi phục) | 0.18 | 62% | -0.64 | 6.25 |
| (c) Momentum · ERC, không nhắm vol | 10.46% | 20.64% | 0.59 | 0.81 | -40.49% | 06/04/2022 → 31/10/2023 | chưa hồi phục | 686 (chưa hồi phục) | 0.26 | 62% | -0.44 | 6.22 |
| VN30INDEX (chỉ số giá, không cổ tức) | 6.75% | 20.49% | 0.42 | 0.57 | -42.46% | 25/11/2021 → 15/11/2022 | chưa hồi phục | 760 (chưa hồi phục) | 0.16 | 57% | -0.52 | 5.99 |

- Sortino: độ lệch phía dưới so với 0 trên mọi phiên. Calmar = lợi suất năm hóa / |max drawdown|.
- Tháng thắng: tỷ lệ tháng lịch có lợi suất NAV > 0 (tháng 02/2021 tính từ NAV khởi đầu 29/01).
- Skew / kurtosis của lợi suất ngày, ước lượng không bias; kurtosis KHÔNG trừ 3 (chuẩn = 3).
- VN30INDEX: lợi suất gộp qua 17 phiên không có điểm (xem mốc 6).

## 2. Deflated Sharpe Ratio (Bailey & López de Prado 2014)

DSR = xác suất Sharpe thật > Sharpe lớn nhất kỳ vọng do may mắn trong N lần thử (SR₀), có hiệu chỉnh skew và kurtosis. SR₀ = √V·[(1−γ)Φ⁻¹(1−1/N) + γΦ⁻¹(1−1/(Ne))], V = 1/(T−1) (phương sai Sharpe ước lượng dưới H0, giả định các lần thử độc lập). Sharpe tính trên lợi suất ngày, cột năm hóa × √252 chỉ để đọc.

**Cách đếm N:** mỗi cấu hình (tín hiệu × vũ trụ × cách chia × nhắm vol) đã xem hiệu quả trong mẫu tính 1 lần, khử trùng, đọc từ `logs/experiments.csv` (`metrics.count_trials`). N thực tế = **12**: m2_signal_ic +2, m4_portfolio +8, m5_risk_control +2, m6_backtest +0. Không tính m3 (mô hình rủi ro) và các phân tích 7a.

| Chiến lược | N | Sharpe năm hóa | SR₀ năm hóa | Skew | Kurtosis | PSR (SR > 0) | DSR |
|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 12 (thực tế) | 0.52 | 0.85 | -0.61 | 6.16 | 0.846 | 0.265 |
| (a) Core · chia đều, không nhắm vol | 10 (độ nhạy) | 0.52 | 0.80 | -0.61 | 6.16 | 0.846 | 0.295 |
| (a) Core · chia đều, không nhắm vol | 20 (độ nhạy) | 0.52 | 0.97 | -0.61 | 6.16 | 0.846 | 0.194 |
| (b) Momentum · ERC, nhắm vol 15% | 12 (thực tế) | 0.46 | 0.85 | -0.64 | 6.25 | 0.814 | 0.224 |
| (b) Momentum · ERC, nhắm vol 15% | 10 (độ nhạy) | 0.46 | 0.80 | -0.64 | 6.25 | 0.814 | 0.252 |
| (b) Momentum · ERC, nhắm vol 15% | 20 (độ nhạy) | 0.46 | 0.97 | -0.64 | 6.25 | 0.814 | 0.161 |
| (c) Momentum · ERC, không nhắm vol | 12 (thực tế) | 0.59 | 0.85 | -0.44 | 6.22 | 0.873 | 0.306 |
| (c) Momentum · ERC, không nhắm vol | 10 (độ nhạy) | 0.59 | 0.80 | -0.44 | 6.22 | 0.873 | 0.338 |
| (c) Momentum · ERC, không nhắm vol | 20 (độ nhạy) | 0.59 | 0.97 | -0.44 | 6.22 | 0.873 | 0.229 |

DSR ≥ 0,95 mới coi là có bằng chứng ở mức 5% rằng Sharpe không phải do chọn lọc. Chỉ ~4 năm lợi suất ngày.

## 3. Độ nhạy theo chi phí — CHỈ ĐỂ PHÂN TÍCH, KHÔNG DÙNG ĐỂ CHỌN

Phí môi giới (0,15%) và trượt giá (0,05%) nhân hệ số; thuế bán 0,1% giữ nguyên (luật). Riêng ×0 bỏ cả thuế (= lợi suất gộp mốc 6). Lô, trần/sàn, T+2, ADV giữ nguyên.

| Chiến lược | ×0 lợi suất năm hóa | ×0.5 lợi suất năm hóa | ×1 lợi suất năm hóa | ×2 lợi suất năm hóa | ×3 lợi suất năm hóa | ×0 Sharpe | ×0.5 Sharpe | ×1 Sharpe | ×2 Sharpe | ×3 Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 9.18% | 9.02% | 8.92% | 8.72% | 8.54% | 0.53 | 0.53 | 0.52 | 0.51 | 0.51 |
| (b) Momentum · ERC, nhắm vol 15% | 7.07% | 6.48% | 6.07% | 5.29% | 4.48% | 0.52 | 0.48 | 0.46 | 0.41 | 0.36 |
| (c) Momentum · ERC, không nhắm vol | 11.51% | 10.88% | 10.46% | 9.61% | 8.76% | 0.63 | 0.60 | 0.59 | 0.55 | 0.51 |

Chi phí %NAV/năm theo mức:

| Chiến lược | ×0 | ×0.5 | ×1 | ×2 | ×3 |
|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 0.00% | 0.14% | 0.24% | 0.45% | 0.65% |
| (b) Momentum · ERC, nhắm vol 15% | 0.00% | 0.55% | 0.93% | 1.69% | 2.44% |
| (c) Momentum · ERC, không nhắm vol | 0.00% | 0.57% | 0.95% | 1.72% | 2.49% |

## 4. Thí nghiệm thiên lệch sống sót — MINH HỌA LỖI, KHÔNG PHẢI CHIẾN LƯỢC

Vũ trụ SAI: 30 mã thuộc VN30 tại 2024-12-31 (phiên cuối dữ liệu trong mẫu), áp ngược cho mọi tháng từ 01/2021 — tức là dùng thông tin tương lai về việc mã nào "sống sót" trong rổ. Vũ trụ đúng: rổ VN30 theo thời điểm. Cùng tín hiệu, Σ, cách chia, luật giao dịch và chi phí.

| Chiến lược | Vũ trụ | Lợi suất năm hóa | Sharpe | Vol | Max drawdown | Tổng lợi suất | Số mã TB | Số mã ít nhất |
|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | đúng (theo thời điểm) | 8.92% | 0.52 | 20.34% | -39.99% | 39.3% | 30.0 | 30 |
| (a) Core · chia đều, không nhắm vol | SAI (danh sách cuối kỳ) | 11.07% | 0.61 | 20.62% | -37.73% | 50.3% | 29.7 | 29 |
| (c) Momentum · ERC, không nhắm vol | đúng (theo thời điểm) | 10.46% | 0.59 | 20.64% | -40.49% | 47.1% | 15.0 | 15 |
| (c) Momentum · ERC, không nhắm vol | SAI (danh sách cuối kỳ) | 16.85% | 0.83 | 21.54% | -28.95% | 83.0% | 15.0 | 15 |

Chênh lệch (SAI − đúng):

- (a) Core · chia đều, không nhắm vol: lợi suất năm hóa +2.15 điểm %, Sharpe +0.09.
- (c) Momentum · ERC, không nhắm vol: lợi suất năm hóa +6.39 điểm %, Sharpe +0.25.

- 8/30 mã của danh sách cuối kỳ KHÔNG thuộc VN30 ở tháng tín hiệu đầu (2021-01-29). Mã chưa đủ 200 lợi suất bị loại khỏi Σ (tỷ trọng 0): TB 0.3 mã/tháng, tối đa 1. Chi tiết `survivorship_universe.csv`.
- Dấu và cỡ chênh lệch chỉ đúng cho giai đoạn và rổ này; thiên lệch sống sót không nhất thiết làm lợi suất cao hơn ở mọi giai đoạn, nhưng luôn là dùng thông tin không có tại thời điểm quyết định.

## 5. Giả định và giới hạn

- Mọi giả định của mốc 6 (khớp ATC close phiên đầu tháng, cổ tức tái đầu tư không thuế, tiền mặt 0, …).
- DSR giả định các lần thử độc lập (V dưới H0); các cấu hình thực tế tương quan cao nên N hiệu dụng có thể nhỏ hơn N đếm được. Bảng N = 10, 20 cho độ nhạy.
- Độ nhạy chi phí và thí nghiệm sống sót KHÔNG được dùng để chọn hay đổi chiến lược (ứng viên chính vẫn là (b)).

Chi tiết: `reports/robustness/metrics.csv`, `dsr.csv`, `cost_sensitivity.csv`, `survivorship.csv`, `survivorship_universe.csv`. Lần chạy ghi 3 dòng vào `logs/experiments.csv` (m7a_metrics_dsr, m7a_cost_sensitivity, m7a_survivorship).
