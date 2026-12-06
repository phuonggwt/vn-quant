# Tearsheet — Trong mẫu 02/2021 – 12/2024

Tạo lúc 2026-12-06T08:43:55 bằng `scripts/tearsheet.py`, commit `7d1a03f` (có thay đổi chưa commit). Nguồn: `reports/backtest/nav.csv` (mốc 6, sau chi phí, luật giao dịch VN); không chạy lại backtest. **Chưa chạy ngoài mẫu.**

| Chỉ số | (a) Core · chia đều | (b) Momentum · ERC, nhắm vol 15% | (c) Momentum · ERC | VN30INDEX (chỉ số giá) |
|---|---|---|---|---|
| Lợi suất năm hóa | 8.92% | 6.07% | 10.46% | 6.75% |
| Tổng lợi suất | 39.3% | 25.7% | 47.1% | 28.3% |
| Vol năm hóa | 20.34% | 15.56% | 20.64% | 20.49% |
| Sharpe (rf = 0) | 0.52 | 0.46 | 0.59 | 0.42 |
| Sortino | 0.71 | 0.62 | 0.81 | 0.57 |
| Max drawdown | -39.99% | -34.08% | -40.49% | -42.46% |
| Calmar | 0.22 | 0.18 | 0.26 | 0.16 |
| Tháng thắng | 66% | 62% | 62% | 57% |
| Skew ngày | -0.61 | -0.64 | -0.44 | -0.52 |
| Kurtosis ngày (chuẩn = 3) | 6.16 | 6.25 | 6.22 | 5.99 |
| Đáy drawdown lớn nhất | 15/11/2022 | 31/10/2023 | 31/10/2023 | 15/11/2022 |
| Hồi phục | chưa hồi phục | chưa hồi phục | chưa hồi phục | chưa hồi phục |

VN30INDEX là chỉ số GIÁ, không gồm cổ tức → so sánh thiên lệch có lợi cho chiến lược; so sánh công bằng là với (a). Sharpe, Sortino dùng lãi suất phi rủi ro 0.

## NAV (trục log)

![NAV](figures/nav_log.png)

## Drawdown

![Drawdown](figures/drawdown.png)

## Lợi suất theo tháng

![Lợi suất tháng](figures/monthly_heatmap.png)

Tháng 02/2021 tính từ NAV khởi đầu 29/01/2021. Thang màu đối xứng quanh 0: xanh dương = lãi, đỏ = lỗ.

## Sharpe cuốn chiếu 12 tháng

![Sharpe 12 tháng](figures/rolling_sharpe_12m.png)

## Exposure của (b)

![Exposure (b)](figures/exposure_b.png)

Exposure (b): TB 0.79, thấp nhất 0.36, cao nhất 1.00.

Lần chạy ghi 1 dòng `logs/experiments.csv` (experiment = `m7a_tearsheet`).
