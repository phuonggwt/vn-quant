# Báo cáo backtest — mốc 6 (TRONG MẪU)

Tạo lúc 2026-12-05T22:23:27 bằng `scripts/backtest_report.py`, commit `345ac0d` (có thay đổi chưa commit).

- Giai đoạn: 2021-02-01 → 2024-12-31. Dữ liệu cắt ở 2024-12-31 ngay khi đọc; không dữ liệu nào sau ngày kết thúc đi vào phép tính.
- Tái cân bằng: 47 lần, tín hiệu phiên cuối tháng 2021-01-29 → 2024-11-29, khớp ở close phiên đầu tháng sau 2021-02-01 → 2024-12-02. NAV bắt đầu 2021-01-29 = 10 tỷ đồng tiền mặt.
- Tỷ trọng: mốc 4 (VN30 theo thời điểm, Σ Ledoit–Wolf, trần 10%; momentum = top 15 z-score 12-1) × exposure mốc 5 (vol mục tiêu 15%, Σ EWMA).
- Chi phí (config/market.yaml + config/backtest.yaml): phí môi giới 0.15% mua / 0.15% bán, thuế bán 0.10%, trượt giá 0.05% mỗi chiều — đều tính trên số CP × close thô.
- Luật: lô 100 (làm tròn XUỐNG), không mua ở giá trần / không bán ở giá sàn, không khớp khi tạm ngừng hoặc volume 0, T+2, mỗi mã mỗi phiên ≤ 10% × ADV (TB giá trị khớp lệnh 20 phiên trước phiên khớp), thử lại tối đa 5 phiên rồi hủy. Bán trước, mua sau; tiền bán dùng mua ngay cùng ngày.
- **Định giá theo close_adj** (cổ tức tiền và cổ phiếu coi như tái đầu tư ngay tại ngày GDKHQ, KHÔNG trừ thuế cổ tức 5%); số lượng và giá trị lệnh theo giá THÔ.
- **Sharpe với lãi suất phi rủi ro 0** (TB lợi suất ngày × 252 / vol). Tiền mặt lợi suất 0.

## 1. Hiệu quả sau chi phí

| Chiến lược | Lợi suất năm hóa | Tổng lợi suất | Vol | Sharpe (rf = 0) | Max drawdown | Exposure TB | Vòng quay/năm | Chi phí %NAV/năm |
|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 8.92% | 39.3% | 20.34% | 0.52 | -39.99% | 0.99 | 39% | 0.24% |
| (b) Momentum · ERC, nhắm vol 15% | 6.07% | 25.7% | 15.56% | 0.46 | -34.08% | 0.79 | 184% | 0.93% |
| (c) Momentum · ERC, không nhắm vol | 10.46% | 47.1% | 20.64% | 0.59 | -40.49% | 1.00 | 180% | 0.95% |
| VN30INDEX (chỉ số giá, KHÔNG gồm cổ tức) | 6.75% | 28.3% | 20.49% | 0.42 | -42.46% | — | — | — |

Vòng quay một chiều = ½ Σ (giá trị mua + bán) / NAV, năm hóa, KHÔNG tính lần xây danh mục đầu (giống mốc 4); bảng 3 có cả số tính lần đầu. Exposure = giá trị cổ phiếu / NAV, TB theo ngày.

## 2. Lợi suất gộp (không chi phí) và sau chi phí

Gộp = cùng bộ máy, cùng luật (lô, trần/sàn, T+2, ADV), chi phí = 0.

| Chiến lược | Năm hóa gộp | Năm hóa sau chi phí | Chi phí ăn (điểm %/năm) | Tổng gộp | Tổng sau chi phí | Sharpe gộp | Sharpe sau chi phí |
|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 9.18% | 8.92% | 0.26% | 40.6% | 39.3% | 0.53 | 0.52 |
| (b) Momentum · ERC, nhắm vol 15% | 7.07% | 6.07% | 1.00% | 30.4% | 25.7% | 0.52 | 0.46 |
| (c) Momentum · ERC, không nhắm vol | 11.51% | 10.46% | 1.05% | 52.6% | 47.1% | 0.63 | 0.59 |

## 3. Chi phí giao dịch

| Chiến lược | Phí môi giới %NAV/năm | Thuế bán %NAV/năm | Trượt giá %NAV/năm | Tổng %NAV/năm | Tổng (triệu đồng) | Vòng quay/năm (gồm lần đầu) | Số lệnh khớp |
|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 0.154% | 0.038% | 0.051% | 0.243% | 114.9 | 51% | 1239 |
| (b) Momentum · ERC, nhắm vol 15% | 0.566% | 0.177% | 0.189% | 0.931% | 422.9 | 189% | 768 |
| (c) Momentum · ERC, không nhắm vol | 0.579% | 0.181% | 0.193% | 0.953% | 497.7 | 193% | 773 |

## 4. Lệnh bị chặn

Số lần một lệnh không khớp đủ trong một phiên, theo lý do (một lệnh bị chặn nhiều phiên được đếm nhiều lần; chi tiết `blocked.csv`).

| Chiến lược | tạm ngừng / không có giá | không có giao dịch | giá trần (mua) | giá sàn (bán) | T+2 | thanh khoản (ADV) | thiếu tiền mặt | Bán bắt buộc do hủy niêm yết |
|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 0 | 0 | 9 | 2 | 0 | 0 | 0 | 0 |
| (b) Momentum · ERC, nhắm vol 15% | 0 | 0 | 4 | 1 | 0 | 0 | 0 | 0 |
| (c) Momentum · ERC, không nhắm vol | 0 | 0 | 3 | 0 | 0 | 2 | 8 | 0 |

Trạng thái cuối của lệnh (chi tiết `orders.csv`):

| Chiến lược | khớp đủ |
|---|---|
| (a) Core · chia đều, không nhắm vol | 1239 |
| (b) Momentum · ERC, nhắm vol 15% | 768 |
| (c) Momentum · ERC, không nhắm vol | 763 |

## 5. So sánh với cơ sở (a) và VN30INDEX (sau chi phí)

Lợi suất vượt = chênh lệch lợi suất năm hóa (cùng khoảng); lợi suất chủ động TB = TB (r − r_chuẩn) ngày × 252; tracking error = std lợi suất chủ động ngày × √252; IR = chủ động TB / TE.

| Chiến lược | Chuẩn | Lợi suất vượt | Chủ động TB/năm | Tracking error | IR |
|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | VN30INDEX — thiên lệch có lợi cho chiến lược | 2.34% | 2.17% | 4.69% | 0.46 |
| (b) Momentum · ERC, nhắm vol 15% | (a) Core · chia đều — so sánh công bằng | -2.85% | -3.52% | 9.15% | -0.38 |
| (b) Momentum · ERC, nhắm vol 15% | VN30INDEX — thiên lệch có lợi cho chiến lược | -0.57% | -1.40% | 9.39% | -0.15 |
| (c) Momentum · ERC, không nhắm vol | (a) Core · chia đều — so sánh công bằng | 1.54% | 1.46% | 6.66% | 0.22 |
| (c) Momentum · ERC, không nhắm vol | VN30INDEX — thiên lệch có lợi cho chiến lược | 3.91% | 3.67% | 7.04% | 0.52 |

**VN30INDEX là chỉ số GIÁ, không gồm cổ tức** trong khi chiến lược được định giá theo close_adj (gồm cổ tức) → so sánh với VN30INDEX thiên lệch có lợi cho chiến lược (cỡ lợi suất cổ tức rổ VN30, ~2–3%/năm). So sánh công bằng là với (a). VN30INDEX không có điểm ở 17 phiên có giá cổ phiếu (1 ô cách ly; còn lại file VN30INDEX của CafeF thiếu dòng, khai báo trong `config/benchmark_gaps.csv`): lợi suất được gộp qua khoảng trống ở cả hai phía khi so sánh, không điền dữ liệu.

## 6. Đối chiếu với lợi suất gộp mốc 4/5

Bản frictionless (chi phí 0, số CP thực, không trần/sàn/ADV/T+2) chạy trên cùng tỷ trọng; lợi suất NAV từ close phiên khớp đến close phiên cuối tháng phải khớp `risk_control.monthly_gross_returns` (cùng cửa sổ mốc 2–5). Sai lệch tuyệt đối lớn nhất: 4.80e-15 (ngưỡng 1e-10) trên 141 (chiến lược, tháng); 0 tháng bỏ qua vì mã có tỷ trọng không có giá ở phiên khớp (chi tiết `reconciliation.csv`).

## 7. Giả định và giới hạn

- Lệnh ATC khớp tại close phiên đầu tháng; số CP tính bằng NAV và close của chính phiên đó (lý tưởng hóa: thực tế phải đặt lệnh trước khi biết close).
- Phí, thuế, trượt cùng tính trên số CP × close thô; trượt là chi phí cố định 0,05%, không mô hình tác động giá theo cỡ lệnh.
- Tiền bán được dùng mua ngay trong ngày (như ứng trước tiền bán); thiếu tiền → co tỷ lệ mọi lệnh mua rồi làm tròn xuống lô, phần thiếu thử lại các phiên sau.
- Mục tiêu CP làm tròn xuống lô, chênh lệch Δ cũng làm tròn xuống lô → luôn còn một ít tiền mặt dư và tỷ trọng thực hơi lệch mục tiêu.
- Cổ tức tái đầu tư qua close_adj, không trừ thuế cổ tức 5% → thiên lệch có lợi ~0,1–0,15%/năm. Số CP tương đương có thể lẻ sau sự kiện quyền; bán toàn bộ thì bán cả phần lẻ.
- Mã hủy niêm yết khi đang giữ: bán toàn bộ ở close phiên cuối, bỏ qua trần/sàn/ADV/T+2. Ngày hủy niêm yết sau ngày kết thúc không được dùng.
- Cờ trần/sàn tính từ ref_final (bars.ref_price); phiên đầu trên HOSE và phiên sàn OTHER không có cờ. Close CafeF nghi sai (2022-01-19/20, 2024-03-06) và 7 mã VN30 sàn "CẦN TRA" có thể làm sai cờ trần/sàn.
- ADV = TB giá trị khớp lệnh (bars_extra.value_matched, không gồm thỏa thuận) của các phiên có dữ liệu trong 20 phiên trước phiên khớp.
- Vốn bắt đầu từ tiền mặt ở đầu khoảng chạy (lần chạy ngoài mẫu không nối tiếp danh mục trong mẫu).
- Chỉ 47 lần tái cân bằng; không chọn chiến lược hay tham số theo kết quả ở đây.

Chi tiết: `reports/backtest/nav.csv` (NAV sau chi phí và gộp, tiền mặt, exposure, chi phí ngày, VN30), `trades.csv`, `blocked.csv`, `orders.csv`, `summary.csv`, `reconciliation.csv`, `benchmark_gaps.csv`. Lần chạy được ghi vào `logs/experiments.csv` (experiment = `m6_backtest`).
