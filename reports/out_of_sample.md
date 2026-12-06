# Kết quả NGOÀI MẪU — mốc 7b

**Chạy đúng 1 lần** (lần chạy số 1). Số lần chạy lại: 0 (đây là lần chạy duy nhất).

- Tag `pre-oos`: commit `9fe6a4c34cf54642ead345d6c463dbb1f4a08780` (tag object `5f8ceae76cf232760863fd8820082468c5b738e7`, đã có trên origin). Code và tham số khóa tại tag này TRƯỚC khi đọc dữ liệu ngoài mẫu; script dừng nếu HEAD khác tag hoặc working tree bẩn.
- Ngày chạy: 2026-12-06T10:12:25, `scripts/oos_report.py --out-of-sample`.
- Giai đoạn: 2025-01-01 → 2026-11-27 (phiên cuối của dữ liệu; tháng 11/2026 thiếu phiên 30/11 (dữ liệu dừng ở 27/11/2026)). Dữ liệu cắt ở 2026-11-27 ngay khi đọc.
- Tái cân bằng: 23 lần, tín hiệu 2024-12-31 → 2026-10-30, khớp ở close phiên đầu tháng sau 2025-01-02 → 2026-11-02. NAV bắt đầu 2024-12-31 = 10 tỷ đồng tiền mặt (không nối tiếp danh mục trong mẫu). Tín hiệu và Σ dùng cửa sổ 252 phiên trước mỗi ngày tín hiệu (gồm dữ liệu 2024 — quá khứ).
- Cùng bộ máy, luật giao dịch VN và chi phí ×1 như mốc 6 (`config/backtest.yaml`, `config/market.yaml` không đổi). Sharpe với lãi suất phi rủi ro 0. Báo cáo nêu số liệu nguyên trạng, không chọn lại chiến lược: (b) là ứng viên chính đã khai báo trước.

## 1. Hiệu quả ngoài mẫu (sau chi phí)

| Chiến lược | Lợi suất năm hóa | Tổng lợi suất | Vol | Sharpe | Sortino | Max drawdown | Đỉnh → đáy | Calmar | Tháng thắng | Exposure TB | Vòng quay/năm | Chi phí %NAV/năm |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 13.72% | 27.0% | 19.96% | 0.74 | 1.02 | -18.21% | 20/01/2026 → 26/11/2026 | 0.75 | 61% | 0.99 | 46% | 0.34% |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | 0.75% | 1.4% | 18.55% | 0.13 | 0.18 | -22.54% | 16/10/2025 → 26/11/2026 | 0.03 | 48% | 0.79 | 241% | 1.32% |
| (c) Momentum · ERC, không nhắm vol | 11.18% | 21.8% | 22.53% | 0.58 | 0.81 | -21.65% | 10/03/2025 → 09/04/2025 | 0.52 | 52% | 1.00 | 223% | 1.23% |
| VN30INDEX (chỉ số giá, không cổ tức) — chuẩn chính | 17.13% | 30.4% | 21.96% | 0.83 | 1.19 | -17.55% | 07/01/2026 → 26/11/2026 | 0.98 | 48% | — | — | — |
| VNINDEX (chỉ số giá, không cổ tức) — chuẩn phụ | 15.44% | 30.6% | 20.55% | 0.80 | 1.09 | -18.11% | 17/03/2025 → 09/04/2025 | 0.85 | 57% | — | — | — |

- Số phiên lợi suất: chiến lược 469; VN30INDEX 423, VNINDEX 468 (lợi suất gộp qua phiên không có điểm).
- **Vol, Sharpe, Sortino của VN30INDEX bị méo:** 46 phiên không có điểm, trong đó 37 phiên liên tiếp 04/11/2025 → 24/12/2025 trở thành MỘT lợi suất gộp. Lợi suất năm hóa, tổng lợi suất dựa trên điểm đầu/cuối nên không bị ảnh hưởng; max drawdown có thể bỏ sót biến động trong khoảng trống. VNINDEX chỉ thiếu 1 phiên.
- Chỉ số là chỉ số GIÁ, không gồm cổ tức; chiến lược định giá theo close_adj (gồm cổ tức) → so sánh với chỉ số thiên lệch có lợi cho chiến lược. So sánh công bằng là với (a).

Gộp (chi phí = 0, cùng luật) và sau chi phí:

| Chiến lược | Năm hóa gộp | Năm hóa sau chi phí | Chi phí ăn (điểm %/năm) | Sharpe gộp | Sharpe sau chi phí |
|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 14.09% | 13.72% | 0.37% | 0.76 | 0.74 |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | 2.06% | 0.75% | 1.31% | 0.20 | 0.13 |
| (c) Momentum · ERC, không nhắm vol | 12.52% | 11.18% | 1.34% | 0.64 | 0.58 |

So với chuẩn (cùng các phiên cả hai có giá trị; chủ động TB = TB (r − r_chuẩn) ngày × 252; TE = std × √252; IR = chủ động TB / TE):

| Chiến lược | Chuẩn | Lợi suất vượt | Chủ động TB/năm | Tracking error | IR | Số phiên |
|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | VN30INDEX | -1.82% | -1.85% | 7.80% | -0.24 | 423 |
| (a) Core · chia đều, không nhắm vol | VNINDEX | -1.69% | -1.60% | 7.50% | -0.21 | 468 |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | (a) — so sánh công bằng | -12.96% | -12.37% | 6.70% | -1.85 | 469 |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | VN30INDEX | -16.29% | -15.49% | 8.67% | -1.79 | 423 |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | VNINDEX | -14.68% | -13.99% | 8.48% | -1.65 | 468 |
| (c) Momentum · ERC, không nhắm vol | (a) — so sánh công bằng | -2.54% | -1.71% | 7.41% | -0.23 | 469 |
| (c) Momentum · ERC, không nhắm vol | VN30INDEX | -4.66% | -3.72% | 8.30% | -0.45 | 423 |
| (c) Momentum · ERC, không nhắm vol | VNINDEX | -4.24% | -3.31% | 9.00% | -0.37 | 468 |

Hình: `reports/figures/oos_nav.png`, `reports/figures/oos_drawdown.png`.

## 2. So sánh trong mẫu và ngoài mẫu

Trong mẫu: 2021-01-29 → 2024-12-31 (`reports/robustness/metrics.csv`, `reports/backtest/summary.csv`, `reports/risk_control/var_tests.csv` — các file đã commit tại tag; VNINDEX trong mẫu tính lại cùng cách). Ngoài mẫu: 2024-12-31 → 2026-11-27. Chênh = ngoài − trong.

| Chiến lược / chuẩn | Lợi suất năm hóa (trong → ngoài) | Vol | Sharpe | Max drawdown | Chi phí %NAV/năm | Vòng quay/năm | Tỷ lệ vượt VaR 95% | Tỷ lệ vượt VaR 99% |
|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 8.92% → 13.72% | 20.34% → 19.96% | 0.52 → 0.74 | -39.99% → -18.21% | 0.24% → 0.34% | 39% → 46% | 4.62% → 5.61% | 0.75% → 1.12% |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | 6.07% → 0.75% | 15.56% → 18.55% | 0.46 → 0.13 | -34.08% → -22.54% | 0.93% → 1.32% | 184% → 241% | 5.05% → 6.50% | 0.75% → 1.12% |
| (c) Momentum · ERC, không nhắm vol | 10.46% → 11.18% | 20.64% → 22.53% | 0.59 → 0.58 | -40.49% → -21.65% | 0.95% → 1.23% | 180% → 223% | 5.05% → 6.50% | 0.75% → 1.12% |
| VN30INDEX (chỉ số giá, không cổ tức) — chuẩn chính | 6.75% → 17.13% | 20.49% → 21.96% | 0.42 → 0.83 | -42.46% → -17.55% | — | — | — | — |
| VNINDEX (chỉ số giá, không cổ tức) — chuẩn phụ | 4.86% → 15.44% | 19.26% → 20.55% | 0.34 → 0.80 | -40.34% → -18.11% | — | — | — | — |

| Tín hiệu | IC TB (trong → ngoài) | t-stat | % tháng IC > 0 | Số tháng |
|---|---|---|---|---|
| Momentum 12-1 | 0.047 → 0.062 | 1.03 → 0.92 | 51.1% → 63.6% | 47 → 22 |
| Low-vol (−σ 252 phiên) | -0.010 → -0.037 | -0.23 → -0.62 | 51.1% → 40.9% | 47 → 22 |

- Giai đoạn ngoài mẫu ngắn (~1,9 năm, 23 lần tái cân bằng, 22 tháng IC): sai số thống kê của mọi chỉ số ở đây lớn.

## 3. IC ngoài mẫu

Tín hiệu phiên cuối tháng 2024-12-31 → 2026-09-30 (22 tháng); lợi suất tháng sau từ close phiên đầu → close phiên cuối (01/2025 → 10/2026). Tháng 11/2026 KHÔNG vào IC vì thiếu phiên 30/11. Rổ VN30 theo thời điểm; tham số `config/signals.yaml`; IC cần ≥ 10 mã; 3 nhóm hạng.

| Tín hiệu | IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Số tháng | Nhóm 1 | Nhóm 2 | Nhóm 3 | Chênh 3 − 1 / tháng (t) |
|---|---|---|---|---|---|---|---|---|---|---|
| Momentum 12-1 | 0.062 | 0.315 | 0.20 | 0.92 | 63.6% | 22 | 1.66% | 0.32% | 2.07% | 0.40% (0.21) |
| Low-vol (−σ 252 phiên) | -0.037 | 0.278 | -0.13 | -0.62 | 40.9% | 22 | 1.69% | 0.89% | 1.42% | -0.27% (-0.18) |

## 4. VaR lịch sử 1 ngày — backtest cuốn chiếu

Như mốc 5: tỷ trọng cuối (đã nhân exposure) cố định trong tháng; VaR tại phiên liền trước mỗi phiên d (cửa sổ 252 phiên, thống kê thứ tự); vượt khi r < −VaR. Phiên thứ 2 … cuối mỗi tháng nắm giữ, đến 2026-11-27 (tháng 11/2026 thiếu phiên 30/11 (dữ liệu dừng ở 27/11/2026)).

| Chiến lược | Mức | Số phiên | Số lần vượt | Tỷ lệ vượt | Kỳ vọng | p Kupiec | p Christoffersen | p cc | VaR TB | Lỗ TB khi vượt |
|---|---|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 95% | 446 | 25 | 5.61% | 5% | 0.565 | 0.000 | 0.000 | 1.57% | 3.01% |
| (a) Core · chia đều, không nhắm vol | 99% | 446 | 5 | 1.12% | 1% | 0.801 | 0.736 | 0.915 | 4.19% | 5.89% |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | 95% | 446 | 29 | 6.50% | 5% | 0.163 | 0.000 | 0.000 | 1.36% | 2.60% |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | 99% | 446 | 5 | 1.12% | 1% | 0.801 | 0.736 | 0.915 | 3.42% | 5.59% |
| (c) Momentum · ERC, không nhắm vol | 95% | 446 | 29 | 6.50% | 5% | 0.163 | 0.000 | 0.000 | 1.74% | 3.18% |
| (c) Momentum · ERC, không nhắm vol | 99% | 446 | 5 | 1.12% | 1% | 0.801 | 0.736 | 0.915 | 4.48% | 6.12% |

## 5. Chi phí và lệnh bị chặn

| Chiến lược | Phí môi giới %NAV/năm | Thuế bán | Trượt giá | Tổng | Tổng (triệu đồng) | Số lệnh khớp | tạm ngừng / không có giá | không có giao dịch | giá trần (mua) | giá sàn (bán) | T+2 | thanh khoản (ADV) | thiếu tiền mặt | Bán do hủy niêm yết |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| (a) Core · chia đều, không nhắm vol | 0.218% | 0.046% | 0.073% | 0.336% | 75.8 | 620 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| (b) Momentum · ERC, nhắm vol 15% — ứng viên chính | 0.804% | 0.244% | 0.268% | 1.316% | 264.3 | 386 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 |
| (c) Momentum · ERC, không nhắm vol | 0.751% | 0.224% | 0.250% | 1.225% | 278.3 | 388 | 0 | 0 | 5 | 2 | 0 | 0 | 8 | 0 |

## 6. Đối chiếu frictionless

Bản frictionless khớp lợi suất gộp mốc 4/5 (`risk_control.monthly_gross_returns`): sai lệch tuyệt đối lớn nhất 1.92e-14 (ngưỡng 1e-10) trên 69 (chiến lược, tháng); 0 tháng bỏ qua vì mã có tỷ trọng không có giá ở phiên khớp.

## 7. Khoảng trống benchmark

| Chỉ số | Phiên không có điểm | Ô cách ly | Khai báo thiếu dòng | Đợt dài nhất |
|---|---|---|---|---|
| VN30 | 46 | 0 | 46 | 37 phiên (04/11/2025 → 24/12/2025) |
| VNINDEX | 1 | 0 | 1 | 1 phiên (13/03/2025 → 13/03/2025) |

Khai báo trong `config/benchmark_gaps.csv` (nguồn `reports/data_quality/calendar_diff.csv`, thêm trước tag); không điền dữ liệu, lợi suất gộp qua khoảng trống.

## 8. Giới hạn dữ liệu ngoài mẫu đã biết

- MWG 2025-07-24: ref_alt có sự kiện giả 10%; trọng tài chọn ref_price_cafef = close → lợi suất ngày đó 0% thay vì −1,4% (nhật ký, giới hạn 4).
- Ngày thiếu dữ liệu toàn thị trường: 2025-02-03 (cả cổ phiếu và chỉ số), 2026-01-29/30 (cổ phiếu); phiên kế tiếp gộp lợi suất nhiều phiên, không điền.
- OHL cách ly 05/05 → 08/05/2025 (78 dòng): không ảnh hưởng lợi suất (chỉ dùng close).
- Tháng 11/2026 thiếu phiên 30/11 (dữ liệu dừng ở 27/11/2026): có trong backtest và VaR, không có trong IC.
- VN30INDEX thiếu 46 phiên (37 phiên liên tiếp); chỉ số không gồm cổ tức.
- Các giới hạn chung của dữ liệu (7 mã VN30 sàn "CẦN TRA", close CafeF nghi sai, sự kiện bị bỏ sót): xem `docs/NHAT_KY_DU_AN.md`.

## 9. Giả định

- Mọi giả định của mốc 6: khớp ATC tại close phiên đầu tháng, bán trước mua sau, lô 100 làm tròn xuống, T+2, ≤ 10% ADV, thử lại 5 phiên, cổ tức tái đầu tư không trừ thuế 5%, tiền mặt lợi suất 0.
- Vốn bắt đầu từ tiền mặt ở đầu giai đoạn ngoài mẫu (chi phí xây danh mục đầu nằm trong giai đoạn).
- Không đổi chiến lược, tham số hay ứng viên theo kết quả ở đây.

Chi tiết: `reports/out_of_sample/` (nav, trades, blocked, orders, summary, reconciliation, benchmark_gaps, ic_monthly, groups_monthly, var_daily, var_tests, comparison). Log: `logs/experiments.csv`, experiment `m7b_oos`.

## 10. Giải thích (sau OOS)

*Thêm SAU khi chạy ngoài mẫu, bằng `scripts/oos_explain.py` (commit `5960057`, 2026-12-06T10:39:39). Phân tích MÔ TẢ: không thay đổi chiến lược, tham số hay ứng viên; không chạy backtest. Các mục 1–9 giữ nguyên như lần chạy tại tag `pre-oos`.*

Giả thuyết: "(a) thua VN30INDEX do nắm ít mã vốn hóa lớn tăng mạnh".

**Dữ liệu dự án KHÔNG có vốn hóa, số cổ phiếu lưu hành hay free-float** (chỉ có giá, khối lượng, giá trị giao dịch, thành phần rổ). Tỷ trọng VN30INDEX vì vậy được **xấp xỉ** bằng hồi quy: mỗi giai đoạn rổ cố định, tìm w ≥ 0, Σw = 1 để Σ wᵢ·rᵢ khớp nhất lợi suất ngày của VN30INDEX (NNLS). Giới hạn của cách xấp xỉ:
- tỷ trọng cố định trong giai đoạn (chỉ số thật trôi theo giá);
- lợi suất mã lấy từ close_adj (gồm cổ tức), trong khi chỉ số là chỉ số giá;
- bỏ các phiên mà chỉ số hoặc phiên trước không có điểm, và phiên ngay sau ngày thiếu dữ liệu;
- tỷ trọng tự do, chưa áp trần của rổ, nên có thể dồn vào vài mã tương quan cao (đa cộng tuyến).

Tỷ trọng (a) là tỷ trọng MỤC TIÊU (≈ 1/30 mỗi mã có dữ liệu), áp cho các phiên sau phiên khớp; bỏ qua lô, tiền mặt dư, trôi giá và chi phí. Đóng góp = Σ_ngày w·r, cộng dồn số học trên 2025-01-02 → 2026-11-27.

### Độ khớp của tỷ trọng chỉ số xấp xỉ

| Giai đoạn rổ | Số mã | Số phiên hồi quy | R² | Sai số theo dõi/năm | Mã tỷ trọng ≈ 0 | Tỷ trọng lớn nhất | 5 tỷ trọng lớn nhất |
|---|---|---|---|---|---|---|---|
| 07/08/2023 → 24/01/2025 | 30 | 362 | 0.994 | 1.24% | 0 | 9.7% | FPT 9.7%; TCB 8.2%; ACB 7.7%; VPB 7.6%; HPG 7.1% |
| 04/02/2025 → 01/08/2025 | 30 | 116 | 0.985 | 2.82% | 3 | 10.1% | FPT 10.1%; VHM 9.3%; ACB 8.5%; TCB 8.0%; HPG 7.0% |
| 04/08/2025 → 28/01/2026 | 30 | 79 | 0.989 | 2.48% | 4 | 10.1% | VIC 10.1%; FPT 9.1%; HPG 8.3%; VHM 7.9%; MWG 6.6% |
| 02/02/2026 → 12/05/2026 | 30 | 63 | 0.968 | 4.84% | 13 | 12.9% | VIC 12.9%; FPT 11.4%; MSN 11.1%; HPG 10.5%; ACB 9.8% |
| 13/05/2026 → 31/07/2026 | 30 | 58 | 0.990 | 1.41% | 6 | 10.9% | VIC 10.9%; HPG 9.6%; FPT 7.7%; MBB 7.3%; MWG 7.3% |
| 03/08/2026 → 27/11/2026 | 30 | 81 | 0.982 | 2.10% | 6 | 10.4% | HPG 10.4%; VIC 9.2%; MSN 8.6%; TCB 7.9%; VHM 7.2% |

Trên 414 phiên ngoài mẫu dùng được: tương quan bản sao với chỉ số 0.991; tổng lợi suất ngày cộng dồn bản sao 23.93%, chỉ số 16.20%. Giai đoạn đầu (bắt đầu trước 2025) được hồi quy cả trên phiên 2024.

### 5 mã đóng góp lớn nhất vào VN30INDEX (theo tỷ trọng xấp xỉ)

| Mã | Tỷ trọng TB chỉ số (xấp xỉ) | Tỷ trọng TB (a) | Lợi suất của mã | Đóng góp vào chỉ số | Đóng góp vào (a) | Chủ động (a − chỉ số) | Số tháng nắm (a) / (b) / (c) |
|---|---|---|---|---|---|---|---|
| VIC | 8.8% | 3.3% | 1059.1% | 22.94% | 8.91% | -14.03% | 23 / 19 / 19 |
| VHM | 6.7% | 3.3% | 206.9% | 9.24% | 4.47% | -4.76% | 23 / 19 / 19 |
| TCB | 7.1% | 3.3% | 28.4% | 2.99% | 1.16% | -1.84% | 23 / 16 / 16 |
| STB | 3.7% | 3.3% | 86.7% | 2.51% | 2.45% | -0.06% | 23 / 23 / 23 |
| HDB | 3.9% | 3.3% | 41.4% | 2.11% | 1.52% | -0.59% | 23 / 23 / 23 |
| **Cộng 5 mã** | 30.2% | 16.7% | — | 39.79% | 18.52% | -21.27% | — |
| **Cộng mọi mã** | 100.0% | 99.8% | — | 38.82% | 26.56% | -12.25% | — |

### 5 mã có đóng góp chủ động âm nhất của (a)

| Mã | Tỷ trọng TB chỉ số (xấp xỉ) | Tỷ trọng TB (a) | Lợi suất của mã | Đóng góp vào chỉ số | Đóng góp vào (a) | Chủ động (a − chỉ số) | Số tháng nắm (a) / (b) / (c) |
|---|---|---|---|---|---|---|---|
| VIC | 8.8% | 3.3% | 1059.1% | 22.94% | 8.91% | -14.03% | 23 / 19 / 19 |
| VHM | 6.7% | 3.3% | 206.9% | 9.24% | 4.47% | -4.76% | 23 / 19 / 19 |
| TCB | 7.1% | 3.3% | 28.4% | 2.99% | 1.16% | -1.84% | 23 / 16 / 16 |
| DGC | 0.3% | 1.3% | -67.6% | -0.65% | -2.20% | -1.55% | 9 / 0 / 0 |
| MSN | 6.6% | 3.3% | -1.6% | 0.91% | 0.19% | -0.72% | 23 / 1 / 1 |

### Kết quả kiểm tra giả thuyết

- Thực tế (mục 1): tổng lợi suất (a) 27.0%, VN30INDEX 30.4% (chênh -3.4%; (a) gồm cổ tức và chi phí, chỉ số không).
- Theo mô hình xấp xỉ: đóng góp chủ động cộng dồn của (a) so với chỉ số là -12.25%; riêng 5 mã đóng góp lớn nhất vào chỉ số chiếm -21.27% (174% của tổng chủ động).
- 5 mã này chiếm TB 30.2% chỉ số (xấp xỉ) nhưng chỉ 16.7% danh mục (a).
- **Độ lớn từ mô hình KHÔNG đáng tin, chỉ có hướng:** bản sao khớp theo ngày (tương quan 0.991) nhưng tổng lợi suất ngày cộng dồn của bản sao (23.93%) cao hơn chỉ số (16.20%) 7.73% điểm — do tỷ trọng cố định trong giai đoạn (không trôi, không áp trần khi mã tăng mạnh) và cổ tức trong close_adj. Vì vậy chủ động −12.25% của mô hình lớn hơn nhiều chênh lệch thực tế -3.4%.
- Lợi suất của mã lấy từ close_adj (data.returns), chưa đối chiếu độc lập với nguồn ngoài.
- Kết luận chỉ đúng trong giới hạn của tỷ trọng xấp xỉ ở trên; cần dữ liệu vốn hóa / free-float thật để khẳng định. Không dùng phân tích này để đổi chiến lược.

Chi tiết: `reports/out_of_sample/explain_tickers.csv` (mọi mã), `explain_periods.csv` (độ khớp từng giai đoạn). Log: `logs/experiments.csv`, experiment `m7b_explain`.

## 11. Phân bổ (sau OOS)

*Thêm SAU khi chạy ngoài mẫu bằng `scripts/oos_allocation.py` (commit `95fb7dc`, có thay đổi chưa commit, 2026-12-06T10:53:17). Mô tả; không chạy lại backtest, không đổi chiến lược.*

Tỷ trọng THỰC = giá trị từng mã / NAV, dựng lại từ `trades.csv` theo đúng kế toán của bộ máy (V ← V·(1 + r) mỗi phiên, cộng/trừ q·P khi khớp lệnh). Kiểm chứng: Σ giá trị = NAV − tiền mặt của `nav.csv` ở mọi phiên, sai lệch tương đối lớn nhất (a) 4.7e-16, (b) 7.4e-16, (c) 6.2e-16.

### Danh mục tại cuối phiên khớp gần nhất (02/11/2026, tín hiệu cuối 10/2026)

| Mã | (a) Core · chia đều | (b) Momentum · ERC, nhắm vol 15% | (c) Momentum · ERC |
|---|---:|---:|---:|
| SSB | 3.32% | 9.84% | 9.84% |
| MCH | 3.28% | 8.78% | 8.71% |
| VNM | 3.28% | 8.72% | 8.71% |
| ACB | 3.33% | 8.70% | 8.70% |
| SAB | 3.34% | 8.39% | 8.40% |
| HDB | 3.33% | 6.82% | 6.81% |
| STB | 3.30% | 6.68% | 6.71% |
| BID | 3.31% | 6.16% | 6.16% |
| VPL | 3.32% | 5.84% | 5.88% |
| VPB | 3.32% | 5.86% | 5.87% |
| VIC | 3.16% | 5.15% | 5.07% |
| GAS | 3.27% | 4.93% | 5.00% |
| BSR | 3.33% | 4.88% | 4.89% |
| GVR | 3.31% | 4.50% | 4.50% |
| VHM | 3.26% | 4.49% | 4.47% |
| MBB | 3.34% | — | — |
| TCB | 3.34% | — | — |
| VIB | 3.33% | — | — |
| HPG | 3.33% | — | — |
| SHB | 3.33% | — | — |
| SSI | 3.32% | — | — |
| MWG | 3.32% | — | — |
| CTG | 3.32% | — | — |
| VRE | 3.32% | — | — |
| MSN | 3.31% | — | — |
| TCX | 3.31% | — | — |
| LPB | 3.30% | — | — |
| FPT | 3.29% | — | — |
| VJC | 3.26% | — | — |
| VCB | 3.25% | — | — |
| **Số mã** | 30 | 15 | 15 |
| **Cổ phiếu (exposure)** | 99.16% | 99.75% | 99.71% |
| **Tiền mặt** | 0.84% | 0.25% | 0.29% |

- (b) nhắm vol 15%: exposure 99.75%, tiền mặt 0.25% tại phiên này. Tiền mặt của (a), (c) là phần dư do làm tròn lô.
- Lệnh chưa khớp hết ở phiên này được thử lại các phiên sau (xem `orders.csv`).

### 10 mã có tỷ trọng thực TB lớn nhất ngoài mẫu

TB theo ngày, 02/01/2025 → 27/11/2026 (tỷ trọng 0 khi không nắm).

| # | (a) mã | (a) tỷ trọng TB | (b) mã | (b) tỷ trọng TB | (c) mã | (c) tỷ trọng TB |
|---:|---|---:|---|---:|---|---:|
| 1 | VIC | 3.48% | STB | 5.26% | STB | 6.61% |
| 2 | VHM | 3.37% | HDB | 4.98% | HDB | 6.22% |
| 3 | MBB | 3.35% | LPB | 4.81% | LPB | 6.13% |
| 4 | VPB | 3.35% | MBB | 4.65% | MBB | 6.09% |
| 5 | HDB | 3.35% | CTG | 4.46% | CTG | 5.77% |
| 6 | STB | 3.35% | MWG | 4.26% | VIC | 5.21% |
| 7 | SSI | 3.34% | VIC | 3.86% | MWG | 5.19% |
| 8 | TCB | 3.33% | ACB | 3.50% | VHM | 4.66% |
| 9 | SHB | 3.33% | VHM | 3.43% | TCB | 4.59% |
| 10 | SSB | 3.33% | TCB | 3.37% | VJC | 4.09% |

Chi tiết: `reports/out_of_sample/allocation_latest.csv`, `allocation_top_mean.csv`, `allocation_daily_weights.csv`. Log: `logs/experiments.csv`, experiment `m7c_allocation`.
