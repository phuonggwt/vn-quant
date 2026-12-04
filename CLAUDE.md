# CLAUDE.md · Dự án quant cổ phiếu Việt Nam (vn-quant)

## Mục tiêu dự án
Chiến lược "Danh mục VN100 kỷ luật", phiên bản 1: chỉ mua, tái cân bằng hằng tháng.
Tín hiệu momentum 12-1 và biến động thấp → chọn top 20 → phân bổ (chia đều / ERC / HRP)
→ nhắm mục tiêu biến động → backtest theo luật Việt Nam → tearsheet.
Phiên bản 1 ưu tiên đúng và đơn giản: KHÔNG dùng ML, CPPI, Black-Litterman.

## Môi trường
- Windows, PowerShell, conda env `finance`. Đường dẫn dùng pathlib, không viết cứng dấu "\".
- Thư viện: pandas, numpy, scipy, scikit-learn, matplotlib, pyarrow, pytest, pyyaml, vnstock.
- Dữ liệu lưu dạng parquet trong data/processed/ (không đưa lên Git).

## Cấu trúc
- src/data.py (tầng 1) · src/signals.py (2) · src/risk_model.py (3) · src/portfolio.py (4)
- src/risk_control.py (5) · src/backtest.py (6) · src/metrics.py (7)
- src/evaluation.py: đánh giá tín hiệu (lợi suất tháng sau, IC Spearman, nhóm hạng)
- config/market.yaml: luật giao dịch · config/signals.yaml: tham số tín hiệu (cố định, không tối ưu)
- tests/: pytest · notebooks/: khám phá
- logs/experiments.csv: nhật ký mọi lần chạy backtest

## Dữ liệu
- Giá thô, giá tham chiếu (ref_price = ref_final), khối lượng, sàn: bảng bars (data/processed/bars.parquet, dạng dài) — dùng cho lô, bước giá, trần/sàn, ADV. Cột phụ (ref_price_cafef, ref_alt, ref_source, giá trị GD…): bars_extra.
- Giá điều chỉnh: KHÔNG lưu sẵn; lấy close_adj = data.to_wide(bars)["close_adj"] (chỉ để tính lợi suất).
- Không bao giờ dùng giá thô để tính lợi suất, không dùng giá điều chỉnh để kiểm tra trần/sàn.
- Vũ trụ theo thời điểm: data.universe(index_membership, dates, "VN30") (True/False, ngày × mã), nguồn config/vn30_membership.csv. Không dùng danh sách mã hiện tại cho quá khứ.
- Bảng khác trong data/processed/: listings, index_close (benchmark), index_long, bars_rejected / index_rejected (ô bị cách ly), exchange_history, missing_sessions, corporate_actions_manual, price_files / index_files. Tạo bằng scripts/build_processed.py từ data/raw/ + file ghi tay trong config/.
- Không ffill/fillna giá hoặc lợi suất nếu chưa hỏi. Ngày tạm ngừng giữ NaN và đánh dấu.
- Bảng dữ liệu dạng rộng: index là ngày giao dịch (DatetimeIndex, tăng dần), cột là mã.
- Giá điều chỉnh chứa thông tin sự kiện tương lai: chỉ dùng để tính lợi suất. Mọi đặc trưng dựa trên MỨC giá (ngưỡng giá, bước giá, trần/sàn) phải dùng giá thô.
- Lợi suất chỉ tính bằng data.returns(); không dùng pct_change trực tiếp trên bảng rộng ở bất kỳ module nào (ngày quay lại sau tạm ngừng phải gộp cả biến động thời gian ngừng).

## Hợp đồng dữ liệu (từ mốc 2 trở đi)
- Chỉ đọc dữ liệu qua loaders.load_processed() từ data/processed/. KHÔNG đọc data/raw, KHÔNG tự tính lại giá điều chỉnh.
- Lợi suất: chỉ dùng close_adj (data.to_wide(bars)["close_adj"], dựa trên ref_final = bars.ref_price) qua data.returns().
- Khả năng giao dịch (trần/sàn, lô, bước giá): dùng close thô + ref_final + data.flags.
- Vũ trụ: config/vn30_membership.csv (bảng index_membership) theo thời điểm.
- Benchmark: index_close, VN30INDEX là chính, VNINDEX là phụ; ô bị cách ly là NaN.
- Thêm/sửa dữ liệu: sửa file trong config/ → chạy scripts/build_processed.py → scripts/data_quality_report.py. Gặp bất thường mới → dừng, báo người dùng.
- Giới hạn đã biết: xem docs/NHAT_KY_DU_AN.md.

## Chống look-ahead
- Tín hiệu, tỷ trọng tính tại đóng cửa ngày t chỉ được giao dịch từ phiên t+1.
- Ước lượng (Σ, chuẩn hóa, fit mô hình) chỉ dùng cửa sổ dữ liệu quá khứ.
- Không dùng shift(-k), rolling(center=True), bfill ngoài hàm tạo nhãn.
- Mọi hàm tín hiệu phải có test "phá dữ liệu tương lai": làm hỏng dữ liệu sau ngày D thì kết quả trước D không đổi.

## Luật giao dịch Việt Nam
- Đọc từ config/market.yaml, không viết cứng trong code.
- Chỉ mua, không bán khống. Lô 100 cổ phiếu. Mua ngày T: hàng về, bán được từ chiều T+2.
- Giá đóng cửa bằng giá sàn: không bán được. Bằng giá trần: không mua được.
- Phí mua, phí bán, thuế bán 0,1% là ba tham số riêng.
- Lệnh mỗi mã không vượt max_pct_adv × ADV.

## Quy trình làm việc
- Lập kế hoạch và liệt kê giả định trước khi viết code; chờ duyệt với việc lớn.
- Mỗi lần chỉ làm một module. Chỉ sửa các file được nêu tên.
- Không ghi hay sửa file trong dự án bằng lệnh shell (cat >>, echo >, New-Item, Set-Content…); chỉ dùng công cụ sửa file (Edit/Write) để người duyệt xem được diff.
- Mỗi hàm mới có test pytest. Chạy toàn bộ test trước khi báo xong.
- Không tự tối ưu tham số để tăng Sharpe. Mọi lần chạy backtest ghi một dòng vào logs/experiments.csv, kể cả khi kết quả xấu.
- Gặp lỗi: không bọc try/except để bỏ qua, không tắt cảnh báo; báo lại nguyên nhân.
- Kết thúc mỗi phiên: tóm tắt đã làm gì, còn gì chưa làm, giả định nào cần xác nhận.
- Viết chú thích và báo cáo bằng tiếng Việt; tên biến, tên hàm bằng tiếng Anh.

## Chia giai đoạn dữ liệu (chống overfitting)
- Trong mẫu (thiết kế, chọn tham số): 2021-02-01 → 2024-12-31.
- Ngoài mẫu (NIÊM PHONG): 2025-01-01 → hết dữ liệu. Không chạy, không vẽ, không in kết quả chiến lược trên giai đoạn này nếu chưa được yêu cầu rõ ràng bằng câu "chạy ngoài mẫu".
- Chạy ngoài mẫu đúng một lần ở cuối dự án; ghi kết quả vào logs kể cả khi xấu.