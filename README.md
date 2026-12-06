# vn-quant — Kiểm định chiến lược định lượng trên rổ VN30

*Momentum, phân bổ theo rủi ro và mô phỏng luật thị trường Việt Nam.*

> **English summary.** A long-only, monthly-rebalanced equity strategy on the point-in-time VN30 universe
> (Vietnam, HOSE), built as a 7-layer pipeline: data → signals (12-1 momentum, low volatility) → risk model
> (Ledoit–Wolf, EWMA) → allocation (equal weight, ERC, HRP) → volatility targeting → a backtest that simulates
> Vietnamese market rules (100-share lots, price limits, T+2, fees and sell tax, ADV caps) → metrics.
> Parameters were fixed in advance, every run is logged, code was frozen under the git tag `pre-oos`, and the
> out-of-sample period (2025-01 → 2026-11) was run exactly once. **Result: the pre-declared candidate
> (momentum · ERC · vol target) failed out of sample (+0.75 %/yr, Sharpe 0.13) while the naive equal-weight
> baseline (13.72 %/yr, Sharpe 0.74) was not beaten** — consistent with DeMiguel, Garlappi & Uppal (2009).

Dự án dùng Claude Code hỗ trợ viết code; các quyết định phương pháp và tài chính do tác giả đưa ra, ghi trong
`docs/NHAT_KY_DU_AN.md`.

**Dự án nghiên cứu cá nhân, không phải khuyến nghị đầu tư.**

---

## 1. Mục tiêu và kết quả tóm tắt

Kiểm tra một quy trình đầu tư định lượng **đơn giản, đúng luật thị trường Việt Nam và chống thiên lệch**: chỉ
mua, tái cân bằng hằng tháng trên rổ VN30 theo thời điểm. Ba chiến lược được khai báo TRƯỚC khi xem kết quả
backtest:

| Mã | Chiến lược | Vai trò |
|---|---|---|
| (a) | Core · chia đều 30 mã, không nhắm vol | Cơ sở |
| (b) | Momentum 12-1 top 15 · ERC · nhắm vol 15% | **Ứng viên chính** |
| (c) | Momentum 12-1 top 15 · ERC, không nhắm vol | Đối chứng |

Kết quả, viết đúng như dữ liệu cho thấy:

1. **Ứng viên chính (b) thất bại ngoài mẫu:** +0,75%/năm, Sharpe 0,13, thấp hơn cơ sở (a) 12,96 điểm %/năm.
   Bootstrap cho khoảng tin cậy 90% của chênh lệch Sharpe (b) − (a) là [−1,11; −0,10], không chứa 0.
2. **Chia đều khó bị đánh bại.** (a) có Sharpe cao nhất ngoài mẫu (0,74) và chỉ thấp hơn (c) không đáng kể
   trong mẫu. Kết quả này phù hợp với DeMiguel, Garlappi & Uppal (2009): sai số ước lượng làm mất lợi ích của
   tối ưu hóa so với danh mục 1/N.
3. **Không chiến lược nào thắng chỉ số ngoài mẫu.** Cả ba đều kém VN30INDEX và VNINDEX trong giai đoạn
   2025–11/2026, dù hai chỉ số này là chỉ số giá (không gồm cổ tức). Deflated Sharpe trong mẫu (0,22–0,31) đã
   cảnh báo trước rằng Sharpe trong mẫu chưa phân biệt được với may mắn do chọn lọc.

> DeMiguel, V., Garlappi, L., & Uppal, R. (2009). Optimal Versus Naive Diversification: How Inefficient Is the
> 1/N Portfolio Strategy? *The Review of Financial Studies*, 22(5), 1915–1953.

## 2. Quy trình 7 tầng

```mermaid
flowchart LR
    A["1 · Dữ liệu<br/>src/data.py, loaders.py"] --> B["2 · Tín hiệu<br/>momentum 12-1, low-vol"]
    B --> C["3 · Mô hình rủi ro Σ<br/>Ledoit–Wolf, EWMA"]
    C --> D["4 · Phân bổ<br/>chia đều / ERC / HRP"]
    D --> E["5 · Kiểm soát rủi ro<br/>nhắm vol 15%, VaR"]
    E --> F["6 · Backtest<br/>luật thị trường VN"]
    F --> G["7 · Đánh giá<br/>chỉ số, DSR, bootstrap"]
```

```
config/      tham số cố định (*.yaml) và file ghi tay có nguồn (*.csv): rổ VN30, sàn, sự kiện quyền, khoảng trống chỉ số
src/         data · loaders · signals · risk_model · portfolio · risk_control · backtest · metrics · evaluation · pipeline
scripts/     mỗi mốc một script tạo báo cáo (build_processed → … → oos_report, bootstrap_report, make_report_pdf)
tests/       pytest: test tính tay, test "phá dữ liệu tương lai", test rào niêm phong
reports/     báo cáo Markdown + CSV chi tiết + hình (reports/figures/), báo cáo PDF
logs/        experiments.csv — nhật ký MỌI lần chạy, kể cả kết quả xấu
docs/        NHAT_KY_DU_AN.md — nhật ký quyết định theo mốc
data/        (không đưa lên Git) raw/ = file CafeF; processed/ = parquet
```

## 3. Phương pháp chống thiên lệch

- **Vũ trụ theo thời điểm:** rổ VN30 lấy theo từng kỳ (`config/vn30_membership.csv`), không dùng danh sách mã
  hiện tại cho quá khứ. Một thí nghiệm cố ý dùng vũ trụ sai làm lợi suất năm hóa tăng thêm +2,15 điểm % ở (a) và
  +6,39 điểm % ở (c).
- **Không nhìn trước:**
  - Tín hiệu và tỷ trọng tính ở đóng cửa phiên cuối tháng t, khớp lệnh ở phiên sau.
  - Σ và chuẩn hóa chỉ dùng cửa sổ quá khứ.
  - Không dùng `shift(-k)`, `bfill` hay cửa sổ căn giữa.
  - Giá điều chỉnh chỉ dùng để tính lợi suất; giá thô dùng cho trần/sàn, lô và ngưỡng giá.
- **Test "phá dữ liệu tương lai":** làm hỏng dữ liệu sau ngày D thì kết quả trước D phải không đổi. Mọi hàm
  tín hiệu đều có test này.
- **Tham số cố định, không tối ưu:** cửa sổ 252 phiên, top 15, trần 10%/mã, vol mục tiêu 15%, phí.
- **Nhật ký thử nghiệm:** mỗi lần chạy ghi một dòng vào `logs/experiments.csv`. Số lần thử N = 12 được đếm
  từ nhật ký này để tính Deflated Sharpe.
- **Niêm phong ngoài mẫu:**
  - Code và tham số khóa tại tag `pre-oos` (đã push trước khi chạy).
  - Script ngoài mẫu từ chối chạy nếu HEAD khác tag hoặc working tree chưa sạch.
  - Giai đoạn 2025-01-01 → 2026-11-27 chạy **đúng 1 lần**, báo cáo nguyên trạng.
- **Deflated Sharpe** (Bailey & López de Prado 2014) và **bootstrap khối** để đo độ bất định.
- Mọi phân tích làm sau khi xem kết quả ngoài mẫu đều ghi rõ "sau OOS" và không được dùng để đổi chiến lược.

## 4. Luật thị trường Việt Nam được mô phỏng

- Chỉ mua; **lô 100 cổ phiếu** (làm tròn xuống).
- **Không mua ở giá trần, không bán ở giá sàn**; tính từ giá tham chiếu và giá thô.
- **T+2:** cổ phiếu mua ngày T bán được từ T+2.
- **Phí môi giới 0,15% mỗi chiều, thuế bán 0,1%, trượt giá 0,05% mỗi chiều:** ba tham số riêng
  (`config/market.yaml`, `config/backtest.yaml`).
- **Thanh khoản:** mỗi mã mỗi phiên không vượt 10% × ADV 20 phiên (giá trị khớp lệnh). Lệnh chưa khớp được thử
  lại 5 phiên.
- Khớp lệnh ở giá đóng cửa phiên đầu tháng (ATC, lý tưởng hóa); cổ tức tái đầu tư qua giá điều chỉnh.

## 5. Kết quả chính

Sau chi phí, Sharpe với lãi suất phi rủi ro 0. Trong mẫu: 01/2021 → 12/2024. Ngoài mẫu: 01/2025 → 27/11/2026.

| Chiến lược | Năm hóa (trong) | Sharpe (trong) | Max DD (trong) | Năm hóa (ngoài) | Sharpe (ngoài) | Max DD (ngoài) | Chi phí %NAV/năm (trong → ngoài) |
|---|---:|---:|---:|---:|---:|---:|---:|
| (a) Core · chia đều | 8,92% | 0,52 | −39,99% | 13,72% | 0,74 | −18,21% | 0,24% → 0,34% |
| (b) Momentum · ERC · nhắm vol | 6,07% | 0,46 | −34,08% | 0,75% | 0,13 | −22,54% | 0,93% → 1,32% |
| (c) Momentum · ERC | 10,46% | 0,59 | −40,49% | 11,18% | 0,58 | −21,65% | 0,95% → 1,23% |
| VN30INDEX (chỉ số giá) | 6,75% | 0,42 | −42,46% | 17,13% | 0,83* | −17,55% | — |
| VNINDEX (chỉ số giá) | 4,86% | 0,34 | −40,34% | 15,44% | 0,80 | −18,11% | — |

\* Sharpe của VN30INDEX ngoài mẫu bị méo: 37 phiên liên tiếp thiếu điểm bị gộp thành một lợi suất.

**Độ tin cậy**

| Chiến lược | DSR (N = 12, trong mẫu) | KTC 90% Sharpe trong mẫu | KTC 90% Sharpe ngoài mẫu | Năm hóa trong mẫu, phí ×0 / ×1 / ×3 |
|---|---:|---:|---:|---:|
| (a) | 0,265 | [−0,29; 1,37] | [−0,49; 2,22] | 9,18% / 8,92% / 8,54% |
| (b) | 0,224 | [−0,36; 1,35] | [−1,13; 1,72] | 7,07% / 6,07% / 4,48% |
| (c) | 0,306 | [−0,22; 1,46] | [−0,73; 2,11] | 11,51% / 10,46% / 8,76% |

- Bootstrap khối vòng, khối 21 phiên, 5000 lần, seed cố định.
- Chênh lệch Sharpe (b) − (a): trong mẫu [−0,43; 0,29], ngoài mẫu [−1,11; −0,10].
- DSR ≥ 0,95 mới được coi là có bằng chứng. Ở đây cả ba chiến lược đều xa ngưỡng này.
- **Thiên lệch sống sót:** dùng rổ VN30 cuối kỳ áp ngược cho quá khứ (vũ trụ sai) làm lợi suất năm hóa tăng
  +2,15 điểm % ở (a) và +6,39 điểm % ở (c).

| Trong mẫu (NAV, trục log) | Ngoài mẫu (NAV) |
|---|---|
| ![NAV trong mẫu](reports/figures/nav_log.png) | ![NAV ngoài mẫu](reports/figures/oos_nav.png) |

![Drawdown ngoài mẫu](reports/figures/oos_drawdown.png)

Chi tiết: `reports/backtest.md`, `reports/robustness.md`, `reports/out_of_sample.md`, `reports/tearsheet.md`.

## 6. Phát hiện về dữ liệu (CafeF)

- **Cột "Thay đổi" nhiễu hàng loạt:** giá tham chiếu suy ra từ cột này cho tới 67.578 "sự kiện điều chỉnh" giả.
  Giá tham chiếu cuối cùng (`ref_final`) mặc định suy từ cột "Giá điều chỉnh"; khi đóng cửa vi phạm biên độ ±7%
  thì dùng biên độ làm trọng tài giữa hai nguồn.
- **Sự kiện quyền bị cả hai nguồn bỏ sót:** ví dụ MWG ngày 30/08/2021 (cổ tức tiền + chia cổ phiếu 2:1), được ghi
  tay kèm nguồn VSD trong `config/corporate_actions_manual.csv`.
- **Luật UPCoM:** giá tham chiếu là giá bình quân phiên trước. Các mã chuyển sàn có lịch sử sàn cũ nằm trong file
  "HOSE", nên sàn của từng phiên được ghi tay có nguồn (`config/exchange_history.csv`).
- **Khoảng trống chỉ số:** file VN30INDEX thiếu dòng ở 16 phiên trong mẫu và 46 phiên ngoài mẫu (có 37 phiên liên
  tiếp). Các phiên này được khai báo trong `config/benchmark_gaps.csv` và không điền dữ liệu.
- Nguyên tắc chung: ô sai thì **cách ly** (đặt NaN, ghi giá trị gốc và lý do), không sửa hay đoán số liệu nguồn.
  Chi tiết ở `reports/data_quality.md` và `docs/NHAT_KY_DU_AN.md`.

## 7. Cách tái lập

**Dữ liệu (tải thủ công từ CafeF; giao diện CafeF có thể thay đổi):**

1. **Giá cổ phiếu:** vào mục lịch sử giá, chọn sàn HOSE, xuất Excel theo từng năm từ 01/01 đến 31/12 (năm cuối
   đến ngày cuối dữ liệu). Lưu vào `data/raw/cafef/CafeF_LichSuGia_HOSE_YYYYMMDD-YYYYMMDD.xlsx`.
2. **Chỉ số VN30INDEX và VNINDEX:** vào tab "Thống kê đặt lệnh". Mỗi lần xuất được 1 năm; bấm "Xem" trước rồi
   "Xuất". Lưu vào `data/raw/cafef_index/CafeF_ThongKeDatLenh_{VN30INDEX|VNINDEX}_YYYYMMDD-YYYYMMDD.xlsx`.
3. Rổ VN30 theo thời điểm và các file ghi tay có nguồn đã có sẵn trong `config/`.

**Môi trường:**

```bash
conda create -n finance python=3.11 -y
conda activate finance
pip install -r requirements.txt
```

**Chạy theo thứ tự** (mỗi script thêm một dòng vào `logs/experiments.csv`):

```bash
python scripts/build_processed.py        # data/raw → data/processed (parquet)
python scripts/data_quality_report.py    # mốc 1: chất lượng dữ liệu
python scripts/signal_report.py          # mốc 2: IC tín hiệu (trong mẫu)
python scripts/risk_report.py            # mốc 3: mô hình rủi ro
python scripts/portfolio_report.py       # mốc 4: phân bổ
python scripts/risk_control_report.py    # mốc 5: nhắm vol, VaR
python scripts/backtest_report.py        # mốc 6: backtest luật VN (trong mẫu)
python scripts/robustness_report.py      # mốc 7a: chỉ số, DSR, độ nhạy phí, thiên lệch sống sót
python scripts/tearsheet.py              # mốc 7a: hình trong mẫu
python scripts/bootstrap_report.py       # mốc 7c: bootstrap (đọc NAV đã commit)
python scripts/make_report_pdf.py        # báo cáo PDF từ các file kết quả
pytest                                   # toàn bộ test
```

**Ngoài mẫu:** `scripts/oos_report.py --out-of-sample` chỉ chạy khi HEAD đúng tag `pre-oos`, working tree sạch,
và log chưa có dòng `m7b_oos`. Đã chạy đúng 1 lần, nên lần chạy sau cần thêm `--rerun-reason` và sẽ được ghi
lại. Hai script phân tích sau OOS là `scripts/oos_explain.py --out-of-sample` và
`scripts/oos_allocation.py --out-of-sample`.

## 8. Giả định và giới hạn đã biết

- **Chỉ số so sánh là chỉ số giá, không gồm cổ tức**, trong khi chiến lược tính cả cổ tức, nên phép so sánh
  thiên lệch có lợi cho chiến lược. So sánh công bằng là với (a).
- Cổ tức tái đầu tư ngay tại ngày GDKHQ và **không trừ thuế cổ tức 5%** (lệch có lợi khoảng 0,1–0,15%/năm).
- **Khớp lệnh ở giá đóng cửa** phiên đầu tháng, với số cổ phiếu tính bằng chính giá đóng cửa đó (lý tưởng hóa).
  Trượt giá là hằng số 0,05%, không mô hình tác động giá.
- **7 mã VN30 có lịch sử sàn ghi "CẦN TRA"** (ACB, BCM, DGC, LPB, MCH, SHB, VIB). Ngoài ra có một số giá đóng cửa
  CafeF nghi sai chưa được cách ly. Cả hai có thể làm sai cờ trần/sàn.
- Tiền mặt có lợi suất 0. Giai đoạn ngoài mẫu ngắn (~1,9 năm, 23 lần tái cân bằng), nên khoảng tin cậy rộng.
- **Phần giải thích sau OOS là xấp xỉ:** dự án không có dữ liệu vốn hóa hay free-float, nên tỷ trọng VN30INDEX được
  ước lượng bằng hồi quy. Kết quả chỉ đáng tin về hướng, không đáng tin về độ lớn.

## 9. Hướng phát triển

Mọi thay đổi từ đây là **sau OOS** và phải ghi rõ như vậy. Giai đoạn 2025–11/2026 đã dùng rồi, không còn là
ngoài mẫu cho các thay đổi mới.

- Báo cáo tài chính có **ngày công bố** (point-in-time), để thêm nhân tố giá trị và chất lượng.
- **Giảm vòng quay:** vùng đệm khi đổi mã, tái cân bằng theo ngưỡng.
- **Kết hợp nhân tố** thay cho momentum đơn lẻ.
- **Forward test từ 12/2026** với tham số khóa trước, làm nguồn bằng chứng ngoài mẫu mới.
