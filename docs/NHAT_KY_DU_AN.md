# Nhật ký dự án vn-quant

Mốc 1 (dữ liệu): ghi lại các quyết định xử lý dữ liệu CafeF ở mốc 1. Số liệu lấy từ `reports/data_quality.md`.
Nguồn: 7 file giá HOSE (2020-01-02 → 2026-11-27; 460 mã, 1.719 phiên, 690.568 dòng) và 14 file chỉ số VN30/VNINDEX.
Giai đoạn trong mẫu: 2021-02-01 → 2024-12-31.

Nguyên tắc chung:
- Không sửa số liệu nguồn và không suy đoán.
- Ô sai thì cách ly (đặt NaN) và ghi giá trị gốc cùng lý do vào bảng `*_rejected`.
- Thông tin lấy từ ngoài CafeF đi qua file ghi tay trong `config/`, có cột `source`. Dòng chưa có nguồn ghi "CẦN TRA" và không được dùng.

---

## 1. Cách ly theo ô với giá mở/cao/thấp (OHL)

- **Vấn đề:** Nhiều dòng có giá mở/cao/thấp ≤ 0 hoặc mâu thuẫn với giá mở và đóng cửa (high < max(open, close), low > min(open, close)).
- **Bằng chứng:**
  - 223 dòng: high sai 120, low sai 100, giá ≤ 0 là 3.
  - Lỗi dồn vào vài ngày: 2020-12-30 (41 dòng), 2021-02-08 (40), 2021-02-09 (19), 2025-05-05 → 08 (78).
  - Ở các dòng này, giá đóng cửa, giá tham chiếu và khối lượng vẫn hợp lệ.
- **Phương án:**
  - (a) Bỏ cả dòng.
  - (b) Sửa OHL theo open/close.
  - (c) Cách ly riêng ô OHL.
- **Chọn (c):**
  - Đặt open/high/low = NaN; giữ nguyên close, ref và volume.
  - Giá trị gốc và lý do ghi vào `bars_rejected`.
  - `validate_bars` cho phép OHL trống.
  - Lý do: lợi suất chỉ dùng close. Bỏ cả dòng sẽ tạo lỗ hổng giả trong chuỗi giá, còn sửa OHL là tự bịa số liệu.

## 2. ref = 0 ở phiên đầu trên HOSE (niêm yết mới và chuyển sàn)

- **Vấn đề:** Ở 9 phiên, CafeF ghi "Thay đổi" đúng bằng giá đóng cửa, nên ref = close − thay đổi = 0.
- **Bằng chứng:**
  - Cả 9 phiên đều là phiên đầu của mã trên HOSE.
  - 5 mã niêm yết mới: BKG, TNH, SBG, HNA, QNP.
  - 4 mã chuyển sàn: MIG, NHA, VIX, TCI. File "HOSE" của CafeF vẫn chứa lịch sử các mã này ở sàn cũ: MIG 257 phiên, NHA 258, VIX 248, TCI 995.
- **Phương án:**
  - (a) Lấy ref = close phiên trước.
  - (b) Suy sàn cũ bằng heuristic.
  - (c) Cách ly ô ref, còn sàn lấy từ file ghi tay.
- **Chọn (c):**
  - ref = NaN chỉ được phép ở phiên đầu trên một sàn; phiên này được gắn cờ `is_first_hose_day`.
  - Sàn của từng phiên lấy từ `config/exchange_history.csv`. Phiên trước ngày lên HOSE của 4 mã trên ghi `OTHER`.
  - Gặp ref ≤ 0 ở phiên không phải phiên đầu thì báo lỗi và yêu cầu khai báo lịch sử sàn.
  - `list_date` = phiên đầu trên HOSE.
  - Lý do: ngày đầu trên sàn có biên độ riêng, không có giá tham chiếu thật. Đoán sàn bằng heuristic không truy vết được.

## 3. Luật UPCoM: giá tham chiếu = giá bình quân

- **Vấn đề:** Ở các phiên thuộc sàn cũ, ref thường khác close phiên trước. Nếu coi đó là HOSE thì sẽ ra rất nhiều "sự kiện" và vi phạm biên độ giả.
- **Bằng chứng:**
  - 1.758 phiên được ghi OTHER.
  - Heuristic tìm thêm 40 mã có quý với ≥ 60% phiên ref ≠ close trước, hoặc có ≥ 3 phiên biến động > 7,5% trong khi ref = close trước.
  - 7 mã từng thuộc VN30 cũng có dấu hiệu này: MCH, BCM, VIB, SHB, ACB, LPB, DGC.
- **Phương án:**
  - (a) Tự gán sàn theo heuristic.
  - (b) Heuristic chỉ dùng để liệt kê, sàn ghi tay có nguồn.
- **Chọn (b):**
  - Ở UPCoM, giá tham chiếu là bình quân gia quyền phiên trước, nên ref ≠ close là bình thường. Các phiên UPCOM/OTHER được tách khỏi chẩn đoán giá tham chiếu và kiểm tra biên độ.
  - 7 mã VN30 nằm trong `exchange_history.csv` với nguồn "CẦN TRA"; 40 mã còn lại chỉ được liệt kê.
  - Thêm phép kiểm: mã đang trong VN30 phải ở HOSE. Kết quả hiện tại: 0 vi phạm.

## 4. Cột "Thay đổi" của CafeF nhiễu hàng loạt

- **Vấn đề:** ref_price_cafef = close − "Thay đổi" thường không bằng close phiên trước ở những ngày không có sự kiện.
- **Bằng chứng:**
  - 69.803 phiên HOSE có ref ≠ close trước. Nhiều nhất năm 2022 (34.107, trong đó 22.384 lệch đúng 1 bước giá) và 2023 (20.979).
  - Dùng ref_price_cafef thì ra 67.578 sự kiện điều chỉnh; mã VN30 trung bình 18 sự kiện/mã/năm, thực tế chỉ khoảng 1–3.
  - Nhiễu tập trung từ T12/2021 đến T8/2023 và trong năm 2026.
- **Phương án:**
  - (a) Dùng nguyên ref_price_cafef.
  - (b) Bỏ qua lệch ≤ 1 bước giá.
  - (c) Suy ref_alt từ "Giá điều chỉnh" của CafeF: ref_alt = close trước × bước nhảy của tỷ lệ adj/close, chỉ khi bước nhảy vượt sai số làm tròn ±5đ.
- **Chọn:** tính cả hai cách rồi so sánh (xem mục 5). Với ref_alt: 2.613 sự kiện, mã VN30 khoảng 1,0 sự kiện/mã/năm.

## 5. Chọn ref_final: ref_alt, dùng biên độ làm trọng tài

- **Vấn đề:** Mỗi nguồn đều có chỗ sai.
  - ref_alt đôi khi bỏ sót sự kiện, đặt sự kiện lệch ngày, hoặc có bước nhảy giả. Ví dụ: PDN 2023-06-14 bị đặt sớm 1 ngày; MWG 2025-07-24 có sự kiện giả 10%.
  - ref_price_cafef thì nhiễu như mục 4.
- **Bằng chứng** (vi phạm biên độ ±7% + 1 bước giá, phiên thường, trong mẫu):
  - Tính trên toàn thị trường: ref_price_cafef 333, ref_alt 491.
  - Riêng nhóm không dính nghi vấn chuyển sàn:
    - ref_price_cafef: 107 phiên.
    - ref_alt: 60 phiên.
    - Ở 44/45 phiên mà chỉ ref_alt vi phạm, close nằm trong biên độ tính từ ref_price_cafef. Trong đó 23 phiên close đúng bằng trần hoặc sàn.
- **Phương án:**
  - (a) Chỉ dùng ref_price_cafef.
  - (b) Chỉ dùng ref_alt.
  - (c) Kết hợp hai nguồn.
- **Chọn (c), `select_reference`:**
  - Mặc định ref_final = ref_alt.
  - Ở phiên HOSE (ngày thường hoặc ngày sự kiện theo ref_alt): nếu close vượt biên độ tính từ ref_alt mà nằm trong biên độ tính từ ref_price_cafef thì dùng ref_price_cafef.
  - Không áp dụng trọng tài ở phiên đầu trên HOSE, phiên sau tạm ngừng và phiên ngay sau ngày thiếu dữ liệu.
  - Nguồn được chọn ghi ở `bars_extra.ref_source`; cả hai giá gốc đều được giữ lại.
  - `bars.ref_price` = ref_final, nên `adjustment_factors`, `close_adj` và các cờ trần/sàn đều dùng giá này.
- **Kết quả:**
  - Trọng tài đổi 157 phiên (107 trong mẫu).
  - Vi phạm phiên thường ở nhóm còn lại: 14 trong mẫu, 28 toàn bộ.
  - Mã VN30: trung vị 1 sự kiện/mã/năm, tối đa 5.
- **Lý do:** biên độ ±7% là luật sàn, kiểm chứng được mà không cần nguồn ngoài. Không có nguồn nào đúng hoàn toàn.

## 6. Sự kiện ghi tay: MWG 2021-08-30

- **Vấn đề:** Phiên có sự kiện thật nhưng cả hai nguồn CafeF cùng bỏ sót.
- **Bằng chứng:** Close giảm từ 164.500 xuống 110.600 (−32,8%), trong khi ref_price_cafef = ref_alt = 164.500. Đây là mã VN30.
- **Phương án:**
  - (a) Cách ly phiên.
  - (b) Thêm sự kiện ghi tay có nguồn.
- **Chọn (b):** `config/corporate_actions_manual.csv`.
  - Nội dung: cổ tức tiền 500đ/cp và cổ phiếu tỷ lệ 2:1, cùng ngày GDKHQ.
  - Nguồn: VSD https://vsd.vn/en/ad/143977.
  - ref = (164.500 − 500) / 1,5 = 109.300 (đã làm tròn bước giá), hệ số 0,6644.
  - Đối chiếu: giá thực hiện chứng quyền CMWG2107 được điều chỉnh từ 165.000 xuống 109.632, hệ số ≈ 0,664.
  - Quy tắc: dòng ghi tay chỉ dùng khi cả hai nguồn CafeF bỏ sót sự kiện; nếu CafeF đã có sự kiện ở phiên đó thì báo lỗi. Phiên không bị cách ly.
  - Thêm phép kiểm: mã đang trong VN30 không được có lợi suất close_adj một ngày vượt 7% + 1 bước giá. Kết quả hiện tại: 0 phiên.

## 7. Điểm VN30 ngày 01/02/2021

- **Vấn đề:** Điểm chỉ số sai rõ ràng.
- **Bằng chứng:**
  - Điểm ghi 1.549,81: tăng +47,8% so với phiên trước rồi giảm −30,3% ở phiên sau.
  - Phần % CafeF ghi kèm là +0,79%, mâu thuẫn với chính điểm số.
  - Ngoài ra có 10 điểm chỉ số ghi "0,00".
- **Phương án:**
  - (a) Tính ngược điểm từ %.
  - (b) Cách ly ô.
- **Chọn (b):**
  - Điểm = NaN; ngày này ghi tay trong `config/index_quarantine.csv`.
  - `index_rejected` có 11 dòng.
  - Lợi suất VN30 ngày 02/02/2021 tính từ 29/01 (1.048,31) đến 02/02 (1.079,70) = +2,99%.
  - Sau khi cách ly, không còn phiên chỉ số nào có |lợi suất| > 7%.

## 8. Ngày thiếu dữ liệu toàn thị trường

- **Vấn đề:** Một số phiên giao dịch không có dữ liệu cổ phiếu. Lịch chung không chứa ngày đó, nên phiên kế tiếp trông như một phiên bình thường, dù lợi suất thực ra gộp 2–3 phiên.
- **Bằng chứng:**
  - 2025-02-03 (thứ Hai sau Tết): thiếu cả giá cổ phiếu lẫn điểm chỉ số.
  - 2026-01-29 và 2026-01-30: chỉ số có điểm nhưng cổ phiếu không có giá.
  - 49 vi phạm biên độ theo ref_alt rơi vào 2025-02-04 và 2026-02-02.
- **Phương án:**
  - (a) Coi phiên kế tiếp là phiên thường.
  - (b) Ghi tay các ngày thiếu và đánh dấu phiên kế tiếp.
- **Chọn (b):**
  - Danh sách ngày nằm trong `config/missing_sessions.csv`.
  - Phiên kế tiếp được xếp loại `sau_ngay_thieu_du_lieu`: không áp dụng trọng tài và không tính là lỗi trong phép kiểm VN30.
  - Không điền dữ liệu cho các ngày thiếu.

---

## Giới hạn đã biết

1. **Close nghi sai ở các ngày cụm** (chưa cách ly, chỉ liệt kê ở mục 6b của báo cáo).
   - Các ngày 2022-01-20 (24 mã), 2022-01-21 (5 mã) và 2024-03-07 (8 mã) bị trọng tài đổi sang ref_price_cafef.
   - Hôm đó có 261–322 mã có ref ≠ close trước, trong khi bình thường chỉ khoảng 40–70.
   - Nghi close phiên trước (2022-01-19/20, 2024-03-06) của CafeF sai.
2. **Sàn giao dịch chưa xác minh.**
   - 7 mã VN30 ghi "CẦN TRA" (MCH, BCM, VIB, SHB, ACB, LPB, DGC) và 40 mã nghi chuyển sàn vẫn đang được tính là HOSE.
   - Các phiên ở sàn cũ của chúng làm tăng số vi phạm biên độ và số sự kiện, và có thể khiến trọng tài chọn sai.
3. **30 phiên ngoài VN30 mà cả hai nguồn đều bỏ sót** (16 trong mẫu).
   - Lợi suất close_adj một ngày vượt 7% + 1 bước giá, trong khi giá tham chiếu ở cả hai nguồn đều không có sự kiện.
   - Ví dụ: PDN 2023-06-15 (−47,4%), TN1 2021-07-23 (+45,6%), ABT, ASG, CAV, L10, LGC, DTT.
   - Chưa sửa. Danh sách nằm ở mục 9 của báo cáo.
4. **MWG 2025-07-24** (ngoài mẫu).
   - ref_alt có sự kiện giả 10%. Trọng tài đã chọn ref_price_cafef = 69.500, nhưng giá này bằng chính close vì CafeF ghi "Thay đổi" = 0.
   - Kết quả: lợi suất ngày đó là 0% thay vì −1,4%, và có thêm một sự kiện giả với hệ số 0,986.
5. **Chỉ số không gồm cổ tức.** VN30INDEX và VNINDEX là chỉ số giá, nên so sánh với chiến lược (có tính cổ tức qua close_adj) sẽ thiên lệch có lợi cho chiến lược.

---

## Mốc 2: tín hiệu

Code: `src/signals.py`, đánh giá trong `src/evaluation.py`, báo cáo `reports/signals.md` (`scripts/signal_report.py`, experiment `m2_signal_ic`).
Đánh giá trong mẫu: tín hiệu tại 47 phiên cuối tháng (01/2021 → 11/2024), lợi suất tháng sau từ close phiên đầu đến close phiên cuối (02/2021 → 12/2024), rổ VN30 theo thời điểm (30 mã/tháng).

### Tham số cố định (`config/signals.yaml`, không tối ưu)

- **Momentum 12-1:** lợi suất tích lũy từ phiên t−252 đến t−21 (bỏ ~1 tháng gần nhất).
- **Low-vol:** −(độ lệch chuẩn lợi suất ngày 252 phiên, ddof = 1).
- Tối thiểu 200 lợi suất hợp lệ trong cửa sổ, thiếu → NaN.
- Lợi suất từ close_adj (gồm cổ tức) qua `data.returns`; tín hiệu chuẩn hóa hạng → z-score trong rổ.
- IC = tương quan hạng Spearman mỗi tháng, cần ≥ 10 mã; chia 3 nhóm hạng (tercile).

### Kết quả IC (theo tháng, không năm hóa)

| Tín hiệu | IC TB | Độ lệch chuẩn | IC-IR | t-stat | % tháng IC > 0 | Chênh lệch nhóm 3 − 1 / tháng (t) |
|---|---|---|---|---|---|---|
| Momentum 12-1 | 0,047 | 0,313 | 0,15 | 1,03 | 51,1% | 1,15% (1,33) |
| Low-vol (−σ 252 phiên) | −0,010 | 0,285 | −0,03 | −0,23 | 51,1% | −0,47% (−0,62) |
| Phụ: lợi suất tháng vừa qua (không phải tín hiệu) | 0,017 | 0,256 | 0,07 | 0,46 | 51,1% | — |

- Tương quan hạng cắt ngang giữa momentum và low-vol: TB −0,12 (min −0,69, max 0,59).
- Lợi suất tháng vừa qua có IC ≈ 0: không thấy rõ đảo chiều hay tiếp diễn ngắn hạn.

### Kết luận

Momentum dương nhưng chưa có ý nghĩa thống kê, low-vol không dự báo được trên VN30 2021–2024; không tối ưu lại tham số.
Chỉ có 47 tháng nên t-stat chỉ mang tính tham khảo.

---

## Mốc 3: mô hình rủi ro Σ

Code: `src/risk_model.py`, đánh giá trong `src/evaluation.py`, báo cáo `reports/risk.md` (`scripts/risk_report.py`).
Tham số cố định trong `config/risk.yaml`: cửa sổ 252 phiên, tối thiểu 200 lợi suất hợp lệ, EWMA λ = 0,94, năm hóa × 252.
Đánh giá trong mẫu: Σ tại 47 phiên cuối tháng (01/2021 → 11/2024), dự báo vol tháng sau (02/2021 → 12/2024), rổ VN30 theo thời điểm.

### Quyết định (người dùng xác nhận 2026-12-05)

- **Tầng 4 (phân bổ: chia đều / ERC / HRP) dùng Σ Ledoit–Wolf** (co về tương quan không đổi, Ledoit & Wolf 2004).
  - Số điều kiện TB 65, so với 114 (mẫu) và 630 (EWMA).
  - Danh mục phương sai tối thiểu long-only có vol thực hiện thấp nhất (14,20%) và dự báo chỉ hơi cao (bias ratio 0,945).
  - Hệ số co δ: TB 0,275, trong khoảng 0,16–0,41.
- **Tầng 5 (nhắm mục tiêu biến động) dùng EWMA để ước lượng mức rủi ro danh mục.**
  - Với danh mục không tối ưu trên chính Σ (chia đều, ngẫu nhiên), bias ratio ≈ 1,00; QLIKE và MSE thấp nhất trong 3 cách.
  - Chỉ dùng EWMA để đo vol của danh mục do tầng 4 chọn, không dùng để tối ưu tỷ trọng: ở danh mục phương sai tối thiểu, EWMA dự báo 10,97% nhưng vol thực hiện 14,88% (bias ratio 1,48), tức là tối ưu hóa khai thác nhiễu của EWMA.

**Bias ratio TB** (vol thực hiện / vol dự báo, lý tưởng ≈ 1; TB 47 tháng):

| Cách | Chia đều | 100 danh mục ngẫu nhiên | Phương sai tối thiểu | Vol thực hiện phương sai tối thiểu |
|---|---|---|---|---|
| Mẫu | 0,870 | 0,874 | 1,006 | 14,28% |
| Ledoit–Wolf (tương quan không đổi) | 0,873 | 0,876 | 0,945 | 14,20% |
| EWMA λ = 0,94 | 0,999 | 1,000 | 1,482 | 14,88% |

### Giả định (đã xác nhận 2026-12-05)

1. **Ô thiếu:** mã có < 200 lợi suất hợp lệ trong cửa sổ bị loại khỏi Σ tháng đó. Mã được giữ: trừ TB của mã trên ngày có dữ liệu rồi điền 0; cả 3 cách dùng chung ma trận này nên Σ luôn nửa xác định dương. Trong mẫu: không mã nào bị loại; 56/1.410 (mã, tháng) có ô thiếu, tối đa 5 ngày.
2. **EWMA trừ TB mẫu**, không giả định TB = 0 như RiskMetrics, để dùng chung ma trận với 2 cách kia.
3. **Vol thực hiện:** tỷ trọng cố định trong tháng; ô thiếu trong tháng sau (tạm ngừng, hủy niêm yết) tính lợi suất 0.
4. **Danh mục phương sai tối thiểu** (chỉ để đánh giá Σ) không có trần tỷ trọng.

Ngoài ra: Ledoit–Wolf tự viết vì `sklearn.covariance.LedoitWolf` co về đơn vị nhân hệ số, không phải tương quan không đổi; test khớp với bản tính tay theo công thức bài báo. Vol thực hiện mỗi tháng chỉ từ ~20 lợi suất ngày nên bias ratio TB hơi < 1 ngay cả khi dự báo đúng.

---

## Mốc 4: phân bổ danh mục

Code: `src/portfolio.py`, báo cáo `reports/portfolio.md` + `reports/portfolio/*.csv` (`scripts/portfolio_report.py`, experiment `m4_portfolio`).
Trong mẫu: tỷ trọng tại 47 phiên cuối tháng (01/2021 → 11/2024), nắm giữ tháng sau (02/2021 → 12/2024), rổ VN30 theo thời điểm, Σ Ledoit–Wolf của mốc 3.

### Tham số cố định (`config/portfolio.yaml`, không tối ưu)

- Trần 10%/mã (giống quy tắc giới hạn tỷ trọng của rổ VN30), long-only, tổng tỷ trọng = 1.
- Hai vũ trụ: **core** = cả rổ VN30 hôm đó; **momentum** = 15 mã z-score momentum 12-1 cao nhất (hòa → theo tên mã).
- Bốn cách chia: chia đều; nghịch đảo vol (w ∝ 1/σ_i); ERC (thuật toán tọa độ vòng, hội tụ khi max |RC_i − 1/n| < 1e-10, không hội tụ → dừng); HRP (López de Prado 2016).

### Giả định (người dùng xác nhận 2026-12-05)

1. **Trần áp sau khi chia**, kể cả ERC/HRP: phần vượt chia lại tỷ lệ cho các mã chưa chạm trần, lặp đến khi thỏa. Khi trần ràng buộc, ERC không còn đóng góp rủi ro bằng nhau chính xác; chẩn đoán RC là sau trần.
2. **HRP dùng trực tiếp d = √((1−ρ)/2)** cho single linkage (không thêm bước khoảng cách Euclid trên các cột của d như bài báo gốc).
3. **Σ của vũ trụ momentum là khối con của Σ cả rổ VN30** (δ, r̄ chung), không ước lượng lại trên 15 mã.
4. **Kỳ nắm giữ theo quy ước mốc 2/3** (close phiên đầu → close phiên cuối tháng sau): lợi suất phiên đầu mỗi tháng bị bỏ qua, nên vòng quay và lợi suất tích lũy hơi lệch so với thực tế. Ô thiếu trong kỳ → lợi suất 0. Vòng quay tính với tỷ trọng cũ đã trôi theo lợi suất kỳ nắm giữ; tháng đầu không tính.
5. **VN30INDEX tháng 02/2021 tính từ close 29/01** vì điểm 01/02/2021 đã bị cách ly (mục 7).

Mã trong rổ thiếu dữ liệu Σ hoặc thiếu tín hiệu → tỷ trọng 0, ghi trong `selection.csv`. Trong mẫu: 0 trường hợp.

### Chẩn đoán (TB theo tháng)

| Vũ trụ | Cách chia | n hiệu dụng | Vol dự báo | RC max / min | Số tháng trần ràng buộc | Vòng quay TB/tháng | Vòng quay năm hóa |
|---|---|---|---|---|---|---|---|
| Core | Chia đều | 30,0 | 21,46% | 5,31% / 1,48% | 0/47 | 3,37% | 40% |
| Core | Nghịch đảo vol | 28,9 | 20,44% | 4,01% / 2,02% | 0/47 | 3,76% | 45% |
| Core | ERC | 27,3 | 19,72% | 3,33% / 3,33% | 0/47 | 4,05% | 49% |
| Core | HRP | 22,1 | 18,45% | 6,06% / 1,93% | 14/47 | 6,92% | 83% |
| Momentum | Chia đều | 15,0 | 22,80% | 10,00% / 3,44% | 0/47 | 13,91% | 167% |
| Momentum | Nghịch đảo vol | 14,5 | 21,83% | 7,70% / 4,64% | 5/47 | 14,69% | 176% |
| Momentum | ERC | 14,2 | 21,45% | 6,76% / 5,76% | 38/47 | 15,20% | 182% |
| Momentum | HRP | 13,4 | 20,95% | 8,90% / 4,58% | 46/47 | 16,79% | 202% |

- Momentum: TB 1,8 mã mới mỗi tháng (min 0, max 5) → vòng quay gấp ~4 lần core.

### Lợi suất tháng GỘP — CHƯA PHẢI KẾT QUẢ BACKTEST

**Chưa phí, chưa thuế, chưa luật giao dịch VN (lô, trần/sàn, T+2, ADV). Chỉ để kiểm tra hợp lý; số chính thức ở mốc 6.**

| Danh mục | TB/tháng | Độ lệch chuẩn/tháng | Vol năm hóa | Tích lũy | Tháng xấu nhất | Tháng tốt nhất |
|---|---|---|---|---|---|---|
| Core · Chia đều | 0,53% | 5,38% | 18,64% | 20,2% | −11,50% | 12,39% |
| Core · Nghịch đảo vol | 0,49% | 5,13% | 17,77% | 18,3% | −11,11% | 12,04% |
| Core · ERC | 0,40% | 5,03% | 17,42% | 13,9% | −10,76% | 10,91% |
| Core · HRP | 0,28% | 4,81% | 16,66% | 8,2% | −9,97% | 10,20% |
| Momentum · Chia đều | 0,92% | 5,92% | 20,50% | 42,1% | −9,83% | 18,69% |
| Momentum · Nghịch đảo vol | 0,90% | 5,71% | 19,79% | 41,8% | −9,69% | 18,07% |
| Momentum · ERC | 0,84% | 5,69% | 19,71% | 38,1% | −9,56% | 17,48% |
| Momentum · HRP | 0,85% | 5,52% | 19,11% | 39,2% | −9,48% | 16,17% |
| VN30INDEX (chỉ số giá, không gồm cổ tức) | 0,52% | 5,32% | 18,43% | 19,6% | −11,26% | 11,95% |

### Nhận xét

- Các phép kiểm hợp lý đều đạt: core chia đều gần VN30INDEX, ERC core có đóng góp rủi ro đúng 1/30, vol dự báo giảm dần từ chia đều → HRP như kỳ vọng.
- Vòng quay của momentum cao (~170–200%/năm): chênh lệch lợi suất gộp so với core phải được kiểm lại sau phí và thuế ở mốc 6.
- Chỉ 47 tháng; không chọn cách chia hay tham số dựa trên lợi suất gộp ở đây.

---

## Mốc 5: kiểm soát rủi ro (nhắm vol, VaR / ES)

Code: `src/risk_control.py`, báo cáo `reports/risk_control.md` + `reports/risk_control/*.csv` (`scripts/risk_control_report.py`, experiment `m5_risk_control`).
Trong mẫu: áp tại 47 phiên cuối tháng (01/2021 → 11/2024), nắm giữ tháng sau (02/2021 → 12/2024); 2 danh mục đại diện của mốc 4: Core · chia đều (cơ sở) và Momentum · ERC (ứng viên), mỗi cái có / không nhắm vol.

### Tham số cố định (`config/risk_control.yaml`, không tối ưu)

- Vol mục tiêu 15%/năm; exposure e = min(1, 15% / √(wᵀΣ_EWMA w)); tỷ trọng cuối = e·w, phần còn lại tiền mặt.
- **Tiền mặt lợi suất 0 — giả định thận trọng.** Code chỉ chấp nhận 0 (khác 0 → lỗi, vì cần quy đổi ngày/tháng).
- VaR / ES 1 ngày ở mức 95% và 99%, cửa sổ 252 phiên; Σ EWMA λ = 0,94 của mốc 3 (λ, min_obs lấy từ `config/risk.yaml`).
- VaR lịch sử: 252 lợi suất danh mục mô phỏng với tỷ trọng hiện tại. VaR Gauss: σ từ Σ_EWMA ngày.
- Kiểm định: Kupiec (POF), Christoffersen (độc lập), coverage có điều kiện LR_cc = LR_pof + LR_ind.

### Quyết định (người dùng xác nhận 2026-12-05)

- **Mốc 6 dùng VaR lịch sử.** VaR Gauss bị bác ở mức 99% do đuôi dày: tỷ lệ vượt 2,58% (core) và 2,36% (momentum) so với kỳ vọng 1%, p Kupiec ≈ 0,000. VaR lịch sử đạt ở cả 95% và 99%.
- Vol targeting 15% dùng Σ EWMA như đã chọn ở mốc 3.

### Giả định (đã xác nhận 2026-12-05)

1. **Σ EWMA của momentum** là khối con của Σ EWMA cả rổ VN30.
2. **VaR Gauss: μ = 0.** VaR lịch sử dùng lợi suất thô (có TB); ô thiếu trong cửa sổ → 0. Mã có tỷ trọng mà < 200 lợi suất hợp lệ → dừng với lỗi.
3. **VaR lịch sử theo thống kê thứ tự**, không nội suy: lỗ xếp giảm dần, k = ⌈n(1−α)⌉, VaR = lỗ thứ k, ES = TB k lỗ lớn nhất (n = 252: k = 13 ở 95%, k = 3 ở 99%).
4. **Backtest VaR cuốn chiếu hằng ngày:** tỷ trọng (và exposure) cố định từ cuối tháng t; mỗi phiên d trong kỳ nắm giữ (phiên thứ 2 … cuối tháng sau), VaR tính tại phiên liền trước d (chỉ thông tin < d). Vượt khi r < −VaR. Chuỗi vượt nối các tháng theo thời gian (bỏ phiên đầu mỗi tháng).
5. **Tiền mặt lợi suất 0** → nhắm vol chỉ co giãn VaR và lợi suất theo exposure, nên cờ vượt và p-value có/không nhắm vol trùng hệt (script kiểm tra, khác → dừng).
6. **Tỷ trọng cố định trong tháng** (không trôi) khi tính vol thực hiện và lợi suất ngày; ô thiếu trong kỳ nắm giữ → lợi suất 0.
7. **Không đổi vol mục tiêu** theo kết quả trong mẫu.

### Nhắm vol (TB 47 tháng)

| Danh mục | Biến thể | Exposure TB (min–max) | Tháng e = 1 | Vol dự báo TB | Vol thực hiện TB | TB (thực hiện − 15%) | RMSE so với 15% | Bias ratio |
|---|---|---|---|---|---|---|---|---|
| Core · chia đều | không nhắm vol | 1 | 47/47 | 19,76% | 18,50% | +3,50% | 9,47% | 0,999 |
| Core · chia đều | nhắm vol 15% | 0,80 (0,39–1,00) | 18/47 | 14,15% | 13,98% | −1,02% | 6,32% | 0,999 |
| Momentum · ERC | không nhắm vol | 1 | 47/47 | 19,61% | 18,76% | +3,76% | 9,72% | 1,013 |
| Momentum · ERC | nhắm vol 15% | 0,79 (0,36–1,00) | 13/47 | 14,16% | 14,17% | −0,83% | 6,53% | 1,013 |

- Vol thực hiện TB thấp hơn 15% một chút vì exposure bị chặn ở 1 trong 13–18 tháng (không đòn bẩy).
- Độ lệch chuẩn vol thực hiện giảm từ ~9% xuống ~6,4%/năm.

### Backtest VaR 1 ngày (931 phiên mỗi danh mục)

| Danh mục | Cách | Mức | Tỷ lệ vượt | p Kupiec | p Christoffersen | p cc |
|---|---|---|---|---|---|---|
| Core · chia đều | Lịch sử | 95% | 4,62% | 0,589 | 0,056 | 0,138 |
| Core · chia đều | Lịch sử | 99% | 0,75% | 0,426 | 0,745 | 0,691 |
| Core · chia đều | Gauss | 95% | 5,26% | 0,715 | 0,154 | 0,338 |
| Core · chia đều | Gauss | 99% | 2,58% | 0,000 | 0,259 | 0,000 |
| Momentum · ERC | Lịch sử | 95% | 5,05% | 0,946 | 0,113 | 0,283 |
| Momentum · ERC | Lịch sử | 99% | 0,75% | 0,426 | 0,745 | 0,691 |
| Momentum · ERC | Gauss | 95% | 5,26% | 0,715 | 0,154 | 0,338 |
| Momentum · ERC | Gauss | 99% | 2,36% | 0,000 | 0,302 | 0,001 |

- VaR 1 ngày TB tại cuối tháng (không nhắm vol, core): lịch sử 2,46% / 4,41% (95% / 99%), Gauss 2,05% / 2,90%.
- Mức 99% chỉ có ~9 lần vượt kỳ vọng nên sức mạnh kiểm định thấp.

### Lợi suất tháng GỘP — CHƯA PHẢI KẾT QUẢ BACKTEST

**Chưa phí, chưa thuế, chưa luật giao dịch VN. Chỉ để kiểm tra hợp lý; số chính thức ở mốc 6.**

| Danh mục | Biến thể | TB/tháng | Vol năm hóa | Tích lũy | Tháng xấu nhất |
|---|---|---|---|---|---|
| Core · chia đều | không nhắm vol | 0,53% | 18,64% | 20,2% | −11,50% |
| Core · chia đều | nhắm vol 15% | 0,34% | 15,01% | 12,3% | −11,50% |
| Momentum · ERC | không nhắm vol | 0,84% | 19,71% | 38,1% | −9,56% |
| Momentum · ERC | nhắm vol 15% | 0,58% | 15,04% | 25,9% | −9,56% |

### Nhận xét

- Phép kiểm hợp lý đạt: biến thể không nhắm vol trùng lợi suất gộp mốc 4; vol dự báo EWMA của core chia đều trùng mốc 3 (bias ratio 0,999).
- Nhắm vol đưa vol năm hóa về ~15% nhưng không giảm tháng xấu nhất (tháng đó exposure = 1) và giảm lợi suất TB theo exposure; đánh giá sau phí ở mốc 6.
- Không chỉnh vol mục tiêu hay tham số theo kết quả ở đây.

---

## Mốc 6: backtest theo luật Việt Nam

Code: `src/backtest.py`, báo cáo `reports/backtest.md` + `reports/backtest/*.csv` (`scripts/backtest_report.py`, experiment `m6_backtest`).
Trong mẫu: 47 lần tái cân bằng, tín hiệu phiên cuối tháng 01/2021 → 11/2024, khớp ở close phiên đầu tháng sau 2021-02-01 → 2024-12-02; NAV từ 2021-01-29 (10 tỷ đồng tiền mặt) đến 2024-12-31.

### Tham số cố định (`config/backtest.yaml` + `config/market.yaml`, không tối ưu)

- Vốn 10 tỷ đồng; phí môi giới 0,15% mỗi chiều, thuế bán 0,1%, trượt giá 0,05% mỗi chiều (ba tham số riêng, cùng tính trên số CP × close thô).
- Lô 100 (làm tròn XUỐNG), T+2, mỗi mã mỗi phiên ≤ 10% × ADV; thử lại 5 phiên; tiền mặt lợi suất 0.
- 3 chiến lược đã chốt từ mốc 4/5: (a) Core · chia đều, không nhắm vol (cơ sở); (b) Momentum · ERC, nhắm vol 15% (ứng viên chính); (c) Momentum · ERC, không nhắm vol. Benchmark VN30INDEX.

### Quyết định (người dùng xác nhận 2026-12-05)

1. **Cổ tức:** định giá theo close_adj = cổ tức tiền và cổ phiếu tái đầu tư ngay tại ngày GDKHQ; KHÔNG trừ thuế cổ tức 5% (hệ số điều chỉnh gộp không tách được tiền / cổ phiếu) → thiên lệch có lợi ~0,1–0,15%/năm.
2. **ADV** ở phiên khớp d = TB `bars_extra.value_matched` (khớp lệnh) các phiên có dữ liệu trong d−20 … d−1 (không gồm d). Không có phiên nào → chặn.
3. **Thử lại:** lệnh sống ở d0 và tối đa 5 phiên sau, giữ nguyên số CP còn lại; hết hạn → hủy, ghi lại.
4. **Tiền âm cực nhỏ** (< 1e-9 × NAV, sai số dấu phẩy động) chỉ được đặt về 0 ở chế độ đối chiếu frictionless; chế độ thật tiền âm → dừng với lỗi (có test).
5. **VN30INDEX thiếu dòng:** 16 phiên trong mẫu có giá cổ phiếu nhưng file VN30INDEX của CafeF không có dòng (3 phiên VNINDEX vẫn có). Ghi tay ở `config/benchmark_gaps.csv` (lý do "CafeF thiếu dòng", có nguồn), KHÔNG điền dữ liệu; lợi suất gộp qua khoảng trống khi so sánh. Script dừng nếu gặp phiên trống chưa khai báo.

### Giả định (đã xác nhận 2026-12-05)

- Lệnh ATC khớp ở close phiên đầu tháng; số CP tính bằng NAV và close của chính phiên đó (lý tưởng hóa).
- Bán trước, mua sau; tiền bán dùng mua ngay cùng ngày. Thiếu tiền → co tỷ lệ mọi lệnh mua rồi làm tròn xuống lô.
- Số CP tương đương có thể lẻ sau sự kiện quyền; bán toàn bộ thì bán cả phần lẻ.
- Mã hủy niêm yết khi đang giữ: bán toàn bộ ở close phiên cuối, bỏ qua trần/sàn/ADV/T+2.
- Mỗi khoảng chạy bắt đầu lại từ tiền mặt (mốc 7 không nối tiếp danh mục trong mẫu).
- Rào niêm phong: `backtest.check_period` từ chối khoảng ngoài 2021-02-01 → 2024-12-31 nếu không có cờ `--out-of-sample` (có test).

### Kết quả trong mẫu (sau chi phí; Sharpe với lãi suất phi rủi ro 0)

| Chiến lược | Năm hóa | Năm hóa gộp | Vol | Sharpe | Max drawdown | Vòng quay/năm | Chi phí %NAV/năm |
|---|---|---|---|---|---|---|---|
| (a) Core · chia đều | 8,92% | 9,18% | 20,34% | 0,52 | −39,99% | 39% | 0,24% |
| (b) Momentum · ERC, nhắm vol 15% | 6,07% | 7,07% | 15,56% | 0,46 | −34,08% | 184% | 0,93% |
| (c) Momentum · ERC, không nhắm vol | 10,46% | 11,51% | 20,64% | 0,59 | −40,49% | 180% | 0,95% |
| VN30INDEX (chỉ số giá, không cổ tức) | 6,75% | — | 20,49% | 0,42 | −42,46% | — | — |

- So với (a): (b) −2,85%/năm (TE 9,15%, IR −0,38); (c) +1,54%/năm (TE 6,66%, IR 0,22).
- Lệnh bị chặn ít: 5–13 lần mỗi chiến lược, chủ yếu mua ở giá trần; không có tạm ngừng, T+2 hay hủy niêm yết ràng buộc.
- Đối chiếu: bản frictionless khớp lợi suất gộp mốc 4/5, sai lệch tối đa 4,8e-15 trên 141 (chiến lược, tháng). Vòng quay khớp mốc 4.

### Nhận xét

- Ứng viên chính (b) đã khai báo trước, thua cơ sở (a) trong mẫu; KHÔNG đổi ứng viên sau khi xem kết quả; mốc 7 chạy ngoài mẫu cả 3 chiến lược đã khai báo.
- Chi phí ăn ~1 điểm %/năm của momentum (vòng quay ~180%/năm) so với 0,26 điểm % của core.
- Nhắm vol giảm vol (15,6% so với 20,6%) và max drawdown (−34,1% so với −40,5%) nhưng Sharpe thấp hơn (0,46 so với 0,59); chưa phân tích nguyên nhân.
- So với VN30INDEX thiên lệch có lợi cho chiến lược (chỉ số không gồm cổ tức); so sánh công bằng là với (a).
- logs/experiments.csv có 3 dòng `m6_backtest` (lần 2 sửa lời mô tả khoảng trống VN30, lần 3 thêm kiểm tra `benchmark_gaps.csv`); số liệu giống nhau.

---

## Mốc 7a: phân tích bổ sung (trong mẫu)

Code: `src/metrics.py` (chỉ số + Deflated Sharpe), `src/pipeline.py` (đường nạp dữ liệu → tỷ trọng → thị trường dùng chung), `evaluation.survivorship_biased_universe`, tham số `cost_scale` trong `src/backtest.py`.
Báo cáo: `reports/robustness.md` + `reports/robustness/*.csv` (`scripts/robustness_report.py`, experiment `m7a_metrics_dsr`, `m7a_cost_sensitivity`, `m7a_survivorship`); `reports/tearsheet.md` + `reports/figures/*.png` (`scripts/tearsheet.py`, experiment `m7a_tearsheet`, đọc NAV mốc 6, không chạy lại backtest).
Chưa chạy ngoài mẫu.

### Quyết định (người dùng xác nhận 2026-12-05 / 06)

1. **Đếm số lần thử N:** mỗi cấu hình (tín hiệu × vũ trụ × cách chia × nhắm vol) đã xem hiệu quả trong mẫu tính 1 lần, khử trùng, đọc từ `logs/experiments.csv` (`metrics.count_trials`, quy tắc trong `TRIAL_RULES`): m2 +2 tín hiệu, m4 +8 danh mục, m5 +2 bản nhắm vol, m6 +0 → **N = 12**. Không tính m3 và các phân tích 7a. Experiment lạ trong log → dừng.
2. **V[SR] trong DSR = 1/(T−1)**: phương sai Sharpe ước lượng dưới H0 (SR thật = 0, lần thử độc lập).
3. **Độ nhạy chi phí:** chỉ nhân phí môi giới và trượt giá; thuế bán 0,1% giữ nguyên (luật); riêng ×0 bỏ cả thuế (= lợi suất gộp mốc 6). Chỉ để phân tích, KHÔNG dùng để chọn.
4. **Giả định chỉ số:** skew / kurtosis không bias (kurtosis không trừ 3); tháng thắng theo tháng lịch, 02/2021 tính từ NAV 29/01; drawdown chưa hồi phục ghi "chưa hồi phục", không cắt ngắn; Sharpe cuốn chiếu cần đủ 252 phiên.

### Deflated Sharpe Ratio (Bailey & López de Prado 2014)

| Chiến lược | Sharpe năm hóa | SR₀ năm hóa (N = 12) | PSR (SR > 0) | DSR N = 12 | DSR N = 10 | DSR N = 20 |
|---|---|---|---|---|---|---|
| (a) Core · chia đều | 0,52 | 0,85 | 0,846 | 0,265 | 0,295 | 0,194 |
| (b) Momentum · ERC, nhắm vol 15% | 0,46 | 0,85 | 0,814 | 0,224 | 0,252 | 0,161 |
| (c) Momentum · ERC, không nhắm vol | 0,59 | 0,85 | 0,873 | 0,306 | 0,338 | 0,229 |

- Không chiến lược nào gần ngưỡng DSR 0,95: với ~4 năm lợi suất ngày và 12 lần thử, Sharpe trong mẫu chưa phân biệt được với may mắn do chọn lọc.
- Lợi suất ngày lệch trái (skew −0,44 … −0,64) và đuôi dày (kurtosis 6,2), làm DSR thấp hơn so với giả định chuẩn.
- Test khớp ví dụ số của bài báo (SR₀ ≈ 0,1132, DSR ≈ 0,9004).

### Độ nhạy theo chi phí (lợi suất năm hóa sau chi phí)

| Chiến lược | ×0 | ×0,5 | ×1 | ×2 | ×3 |
|---|---|---|---|---|---|
| (a) Core · chia đều | 9,18% | 9,02% | 8,92% | 8,72% | 8,54% |
| (b) Momentum · ERC, nhắm vol 15% | 7,07% | 6,48% | 6,07% | 5,29% | 4,48% |
| (c) Momentum · ERC, không nhắm vol | 11,51% | 10,88% | 10,46% | 9,61% | 8,76% |

- Momentum mất ~0,8 điểm %/năm mỗi lần chi phí tăng thêm ×1 (vòng quay ~180%/năm); core chỉ ~0,2 điểm %.
- Sharpe ×3: (a) 0,51, (b) 0,36, (c) 0,51. Ở ×3, (c) và (a) có Sharpe ngang nhau.
- Kiểm tra: mức ×1 và ×0 khớp NAV sau chi phí / gộp của mốc 6 (sai lệch tương đối ≤ 1e-9).

### Thí nghiệm thiên lệch sống sót — minh họa lỗi, không phải chiến lược

Vũ trụ SAI: 30 mã VN30 tại 2024-12-31 áp ngược cho mọi tháng từ 01/2021; 8/30 mã này chưa thuộc VN30 ở tháng tín hiệu đầu.

| Chiến lược | Lợi suất năm hóa đúng → SAI | Sharpe đúng → SAI | Max drawdown đúng → SAI |
|---|---|---|---|
| (a) Core · chia đều | 8,92% → 11,07% (+2,15 điểm %) | 0,52 → 0,61 | −39,99% → −37,73% |
| (c) Momentum · ERC | 10,46% → 16,85% (+6,39 điểm %) | 0,59 → 0,83 | −40,49% → −28,95% |

- Lỗi vũ trụ làm lợi suất năm hóa của momentum tăng ~1,6 lần (+6,39 điểm %), gấp ~3 lần ảnh hưởng lên core (+2,15 điểm %).
- Riêng ở (c), chênh lệch do lỗi vũ trụ (6,39 điểm %) lớn hơn chênh lệch lớn nhất giữa 3 chiến lược đã khai báo (4,39 điểm %, (c) − (b)) → xác nhận vũ trụ theo thời điểm là bắt buộc.

### Drawdown (sau chi phí)

| Chiến lược | Max drawdown | Đỉnh → đáy | Hồi phục đến 31/12/2024 | Drawdown ngày 31/12/2024 | Calmar |
|---|---|---|---|---|---|
| (a) Core · chia đều | −39,99% | 06/04/2022 → 15/11/2022 | chưa | −11,0% | 0,22 |
| (b) Momentum · ERC, nhắm vol 15% | −34,08% | 06/04/2022 → 31/10/2023 | chưa | −13,6% | 0,18 |
| (c) Momentum · ERC, không nhắm vol | −40,49% | 06/04/2022 → 31/10/2023 | chưa | −18,2% | 0,26 |
| VN30INDEX (chỉ số giá) | −42,46% | 25/11/2021 → 15/11/2022 | chưa | −14,5% | 0,16 |

- Cả 3 chiến lược ở dưới đỉnh 06/04/2022 suốt 686 phiên đến hết giai đoạn trong mẫu.
- Nhắm vol giảm độ sâu drawdown của momentum (−34% so với −40%) nhưng không rút ngắn thời gian dưới đỉnh.

### Nhận xét

- Kết quả 7a KHÔNG đổi ứng viên hay tham số: (b) vẫn là ứng viên chính đã khai báo; mốc 7 chạy ngoài mẫu cả 3 chiến lược.
- DSR thấp nghĩa là kết quả ngoài mẫu là bằng chứng chính; cần đọc nó với kỳ vọng thấp.
- Chạy lại `scripts/backtest_report.py` sau khi chuyển sang `src/pipeline.py`: `nav.csv`, `trades.csv`, `blocked.csv`, `orders.csv`, `reconciliation.csv` giống từng byte bản mốc 6; `summary.csv` chỉ thêm cột chỉ số mới. Log có thêm 1 dòng `m6_backtest` (tổng 4).

---

## Mốc 7b: chạy ngoài mẫu (một lần)

Code: `scripts/oos_report.py` (chạy ngoài mẫu), `scripts/oos_explain.py` (giải thích sau OOS). Báo cáo `reports/out_of_sample.md` + `reports/out_of_sample/*.csv` + `reports/figures/oos_{nav,drawdown}.png`; experiment `m7b_oos` (1 dòng), `m7b_explain` (2 dòng).
Giai đoạn: 2025-01-01 → 2026-11-27 (phiên cuối dữ liệu). 23 lần tái cân bằng, tín hiệu 31/12/2024 → 30/10/2026, khớp 02/01/2025 → 02/11/2026; NAV từ 31/12/2024 (10 tỷ tiền mặt); chi phí ×1.

### Khóa trước khi xem dữ liệu

- Tag `pre-oos` (annotated, object `5f8ceae`) tại commit `9fe6a4c` "Mốc 7b: chuẩn bị chạy ngoài mẫu", đã push trước khi chạy.
- Commit chuẩn bị chỉ gồm: script + test; khai báo dữ liệu trong `config/benchmark_gaps.csv`; `TRIAL_RULES` thêm `m7b_oos`. KHÔNG đổi tham số `config/*.yaml` hay code chiến lược.
- Script dừng nếu thiếu cờ `--out-of-sample`, HEAD khác tag, tag chưa có trên origin, tree bẩn, hoặc log đã có `m7b_oos` mà không có `--rerun-reason`.

### Quyết định (người dùng xác nhận 2026-12-06, trước khi chạy)

1. **Benchmark thiếu dòng:** ngoài mẫu VN30INDEX không có điểm ở 46 phiên mà cổ phiếu có giá (37 phiên liên tiếp 04/11 → 24/12/2025); VNINDEX 1 phiên (13/03/2025). Khai báo trong `config/benchmark_gaps.csv` (nguồn `reports/data_quality/calendar_diff.csv`), không điền; lợi suất gộp qua khoảng trống. VN30INDEX vẫn là chuẩn chính, VNINDEX là chuẩn phụ. Khai báo thêm 14 phiên VNINDEX trong mẫu để tính VNINDEX trong mẫu cho bảng so sánh.
2. **Tháng 11/2026 thiếu phiên 30/11:** IC chỉ tính tín hiệu đến 30/09/2026 (22 tháng, tháng sau trọn phiên); backtest và VaR chạy đến 27/11/2026.
3. Tag đặt sau commit chuẩn bị (script cũng bị khóa); chạy với git_dirty = False.

### Sự cố khi chạy (ghi nguyên trạng)

- Lần chạy duy nhất (2026-12-06T10:12:25) dừng ở lệnh `print` cuối cùng với `UnicodeEncodeError` (console Windows cp1252 không in được tiếng Việt), SAU khi đã ghi xong báo cáo, CSV, hình và dòng log `m7b_oos`. Kết quả đầy đủ, KHÔNG chạy lại.
- Đầu ra được commit nguyên trạng (`c655a1a`). Sửa script bằng commit riêng sau tag (`716174f`: `sys.stdout.reconfigure(encoding="utf-8")`): sửa sau OOS, không ảnh hưởng kết quả, không chạy lại.

### Kết quả ngoài mẫu (sau chi phí, nguyên trạng)

| Chiến lược | Năm hóa | Vol | Sharpe | Max drawdown | Vòng quay/năm | Chi phí %NAV/năm |
|---|---|---|---|---|---|---|
| (a) Core · chia đều | 13,72% | 19,96% | 0,74 | −18,21% | 46% | 0,34% |
| **(b) Momentum · ERC, nhắm vol 15% (ứng viên chính)** | **0,75%** | 18,55% | **0,13** | −22,54% | 241% | 1,32% |
| (c) Momentum · ERC, không nhắm vol | 11,18% | 22,53% | 0,58 | −21,65% | 223% | 1,23% |
| VN30INDEX (chỉ số giá) | 17,13% | 21,96%* | 0,83* | −17,55% | — | — |
| VNINDEX (chỉ số giá) | 15,44% | 20,55% | 0,80 | −18,11% | — | — |

\* Vol/Sharpe VN30INDEX bị méo vì 37 phiên liên tiếp gộp thành một lợi suất.

- So với (a): (b) −12,96%/năm (IR −1,85); (c) −2,54%/năm (IR −0,23). Cả 3 chiến lược thua cả hai chỉ số giá (dù chiến lược gồm cổ tức): (a) −1,82%/năm so với VN30INDEX.
- Trong → ngoài mẫu, Sharpe: (a) 0,52 → 0,74; (b) 0,46 → 0,13; (c) 0,59 → 0,58. Vòng quay (b) 184% → 241%/năm.
- IC (22 tháng): momentum 0,062 (t 0,92; trong mẫu 0,047, t 1,03); low-vol −0,037 (t −0,62). Không có ý nghĩa thống kê.
- VaR lịch sử (446 phiên): 99% vượt 1,12% ở cả 3 (p Kupiec 0,80); 95% vượt 5,61% / 6,50% / 6,50%, Kupiec đạt nhưng **Christoffersen bác (p ≈ 0,000)**: lần vượt dồn cụm.
- Đối chiếu frictionless khớp lợi suất gộp, sai lệch tối đa 1,9e-14.

### Giải thích sau OOS (mô tả, không đổi chiến lược)

- Câu hỏi: (a) thua VN30INDEX có phải do nắm ít mã vốn hóa lớn tăng mạnh?
- **Không có dữ liệu vốn hóa / free-float** → tỷ trọng VN30INDEX xấp xỉ bằng NNLS (w ≥ 0, Σw = 1) theo giai đoạn rổ. R² 0,968–0,994; bản sao tương quan 0,991 với chỉ số theo ngày, nhưng tổng lợi suất ngày cộng dồn cao hơn chỉ số 7,7 điểm % → **chỉ tin hướng, không tin độ lớn**.
- 5 mã đóng góp lớn nhất vào chỉ số: VIC (lợi suất close_adj +1059%), VHM (+207%), TCB, STB, HDB. Chúng chiếm ~30% chỉ số (xấp xỉ) nhưng 16,7% của (a). Riêng VIC và VHM tạo phần lớn chủ động âm (−14,0 và −4,8 điểm % theo mô hình).
- Kết quả phù hợp về hướng với giả thuyết; độ lớn thật (−3,4 điểm % tổng lợi suất so với VN30INDEX) nhỏ hơn nhiều so với mô hình (−12,3). Lợi suất VIC chưa đối chiếu nguồn ngoài.
- Ghi chú: (b) và (c) nắm VIC/VHM 19/23 tháng nhưng vẫn kém (a); phần chênh này chưa được phân tích.
- `oos_explain.py` chạy 2 lần (log 2 dòng `m7b_explain`): lần 2 chỉ thêm cảnh báo về độ lớn và sửa định dạng; số liệu giống lần 1.

### Nhận xét

- Ứng viên chính (b) đã khai báo trước gần như không sinh lời ngoài mẫu (+1,4% tổng) và kém cơ sở (a). Kết quả được ghi nguyên trạng; không chạy lại và không đổi chiến lược.
- DSR trong mẫu thấp (mốc 7a) và kết quả ngoài mẫu đều không ủng hộ lớp momentum + nhắm vol so với core chia đều.

## Mốc 7c: độ tin cậy, phân bổ, tài liệu công khai (sau OOS)

Toàn bộ mốc này chạy SAU OOS, chỉ trên NAV và lệnh đã có. KHÔNG đổi chiến lược hay tham số, KHÔNG chạy lại ngoài mẫu. Commit `cdbf59e`, `3787d7f`, `a2aa401`, `2876951`.

### Quyết định (người dùng xác nhận 2026-12-06)

1. Bootstrap khối vòng (Politis–Romano), khối 21 phiên, 5000 lần lấy mẫu, seed cố định 20261206. KTC 90% tính riêng trong mẫu và ngoài mẫu. Ba chiến lược dùng chung chỉ số khối, để KTC của chênh lệch Sharpe giữ được tương quan giữa các chiến lược.
2. Bảng phân bổ dùng tỷ trọng THỰC, dựng lại từ `trades.csv` và kiểm chứng với NAV. Không dùng tỷ trọng mục tiêu.
3. Dữ liệu tái lập: tải thủ công từ CafeF (hướng dẫn trong README mục 7); vnstock không dùng.
4. Email: commit mới dùng email noreply của GitHub (`git config` chỉ cho repo này). KHÔNG viết lại lịch sử, để giữ hash của tag `pre-oos`; vì vậy các commit đến `95fb7dc` vẫn mang email cũ.
5. CLAUDE.md giữ công khai. README và PDF ghi rõ: "Dự án dùng Claude Code hỗ trợ viết code; các quyết định phương pháp và tài chính do tác giả đưa ra, ghi trong docs/NHAT_KY_DU_AN.md."

### Bootstrap khối (`scripts/bootstrap_report.py`, experiment `m7c_bootstrap`)

Kết quả ghi trong `reports/robustness.md` mục 6 và `reports/robustness/bootstrap.csv`.

| | (a) Sharpe [KTC 90%] | (b) Sharpe [KTC 90%] | (c) Sharpe [KTC 90%] | (b) − (a) | (c) − (a) |
|---|---|---|---|---|---|
| Trong mẫu (978 phiên) | 0,52 [−0,29; 1,37] | 0,46 [−0,36; 1,35] | 0,59 [−0,22; 1,46] | −0,07 [−0,43; 0,29] | 0,06 [−0,28; 0,38] |
| Ngoài mẫu (469 phiên) | 0,74 [−0,49; 2,22] | 0,13 [−1,13; 1,72] | 0,58 [−0,73; 2,11] | **−0,61 [−1,11; −0,10]** | −0,16 [−0,69; 0,33] |

- KTC của Sharpe và CAGR từng chiến lược đều chứa 0 ở cả hai giai đoạn. Ví dụ CAGR ngoài mẫu của (a): 13,72% [−11,88%; 47,55%]. Từng chiến lược riêng lẻ không phân biệt được với 0.
- Chênh lệch Sharpe (b) − (a) ngoài mẫu là kết quả duy nhất có KTC không chứa 0; tỷ lệ mẫu bootstrap có chênh lệch > 0 là 2,4%.
- Test mới: cùng seed cho cùng kết quả; chuỗi hằng số cho KTC độ rộng 0; dữ liệu NaN bị từ chối.

### Bảng phân bổ (`scripts/oos_allocation.py`, experiment `m7c_allocation`)

Kết quả ghi trong `reports/out_of_sample.md` mục 11 và `reports/out_of_sample/allocation_*.csv`.

- Giá trị vị thế được dựng lại theo đúng thứ tự hạch toán của bộ máy: mỗi phiên V ← V·(1 + r), rồi cộng hoặc trừ q·P khi khớp lệnh. Σ giá trị = NAV − tiền mặt ở mọi phiên, lệch tương đối tối đa 7,4e-16.
- Lần tái cân bằng cuối khớp ngày 02/11/2026: (a) 30 mã, (b) 15 mã, (c) 15 mã. Exposure 99,16% / 99,75% / 99,71%; phần còn lại là tiền mặt. Ở thời điểm này (b) gần như đầu tư hết vốn.
- **Chạy 2 lần (log 2 dòng):** lần 1 còn vị thế "bụi" (31 mã, tỷ trọng 0,00%) vì cột qty trong `trades.csv` chỉ lưu 8 chữ số có nghĩa, nên bán hết vẫn còn dư một phần rất nhỏ. Đã thêm ngưỡng `DUST_SHARES` = 0,001 cổ phiếu và chạy lại. Lần 2 là kết quả dùng.

### Tài liệu công khai

- `README.md`: viết bằng tiếng Việt, đầu file có tóm tắt tiếng Anh. Gồm:
  - kết quả trung thực, dẫn DeMiguel, Garlappi & Uppal 2009;
  - sơ đồ mermaid 7 bước;
  - các cách chống thiên lệch và luật thị trường VN được mô phỏng;
  - các bảng kết quả;
  - các phát hiện về dữ liệu, cách tái lập và giới hạn;
  - hướng phát triển, mọi thay đổi được đánh dấu "sau OOS".

  KHÔNG đưa con số chưa đối chiếu nguồn ngoài; ví dụ lợi suất +1059% của VIC đã bị bỏ.
- `requirements.txt`: ghi đủ phiên bản đang cài. Thêm ghi chú rằng vnstock không dùng và PDF chỉ cần matplotlib.
- `reports/vn-quant_bao_cao.pdf` (6 trang), tạo bằng `scripts/make_report_pdf.py`. Không cài thêm thư viện: env không có reportlab nên dùng matplotlib PdfPages.
  - Mọi con số đọc từ file kết quả. Thiếu số → dừng.
  - Câu kết luận viết sẵn được kiểm tra với số liệu, không khớp → dừng.
  - Tràn lề hoặc tràn cột → dừng.
  - Hình vẽ trực tiếp từ `nav.csv`, dùng bảng màu tearsheet.
  - Khi soát ảnh từng trang đã phải sửa: chữ tràn hộp sơ đồ, bảng quá rộng, tiêu đề cột quá dài, nhãn trục chồng chú giải, một vài số còn gõ tay (đã đổi sang đọc từ config).
  - Lần tạo PDF không ghi log, vì không phải backtest (người dùng xác nhận).
- Kiểm tra trước khi công khai: các file git đang theo dõi không có `data/`, `.env`, khóa API, token hay đường dẫn máy. Email cá nhân chỉ còn trong metadata của các commit cũ (xem quyết định 4).

### Nhận xét

- Bootstrap xác nhận điều DSR (mốc 7a) đã cảnh báo: với khoảng 4 năm trong mẫu và 1,9 năm ngoài mẫu, Sharpe của từng chiến lược không đủ chính xác để kết luận. Bằng chứng duy nhất rõ ràng là chiều tiêu cực: (b) kém (a) ngoài mẫu.
- Bằng chứng ngoài mẫu mới chỉ có thể đến từ forward test với tham số khóa trước, vì giai đoạn 2025 → 11/2026 đã dùng.
