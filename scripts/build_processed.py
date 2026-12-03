"""Đọc dữ liệu thô CafeF trong data/raw/, chuẩn hóa và lưu parquet vào data/processed/.

Chạy: python scripts/build_processed.py
Dữ liệu tham chiếu ghi tay (có nguồn) đọc từ config/: exchange_history.csv, index_quarantine.csv,
vn30_membership.csv, missing_sessions.csv, corporate_actions_manual.csv.
Các bảng lưu ra: exchange_history, missing_sessions, corporate_actions_manual, bars, bars_extra,
bars_rejected, price_files, listings, index_long, index_rejected, index_close, index_files, index_membership.
Không sửa số liệu nguồn (xem src/loaders.py); bars.ref_price là ref_final (select_reference).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_market_config  # noqa: E402
from src.loaders import (  # noqa: E402
    CORPORATE_ACTIONS_PATH,
    EXCHANGE_HISTORY_PATH,
    INDEX_QUARANTINE_PATH,
    MEMBERSHIP_PATH,
    MISSING_SESSIONS_PATH,
    PROCESSED_DIR,
    RAW_DIR,
    build_listings,
    index_wide,
    load_corporate_actions,
    load_exchange_history,
    load_index_membership,
    load_index_quarantine,
    load_missing_sessions,
    read_cafef_index_long,
    read_cafef_prices,
    save_processed,
)


def main() -> None:
    cfg = load_market_config()
    price_paths = sorted((RAW_DIR / "cafef").glob("CafeF_LichSuGia_HOSE_*.xlsx"))
    index_paths = sorted((RAW_DIR / "cafef_index").glob("CafeF_ThongKeDatLenh_*.xlsx"))
    print(f"Đọc {len(price_paths)} file giá, {len(index_paths)} file chỉ số...")

    history = load_exchange_history(EXCHANGE_HISTORY_PATH)
    missing = load_missing_sessions(MISSING_SESSIONS_PATH)
    actions = load_corporate_actions(CORPORATE_ACTIONS_PATH)
    prices = read_cafef_prices(price_paths, cfg, history, missing, actions)
    index = read_cafef_index_long(index_paths, load_index_quarantine(INDEX_QUARANTINE_PATH))
    tables = {
        "exchange_history": history,
        "missing_sessions": missing,
        "corporate_actions_manual": actions,
        "bars": prices["bars"],
        "bars_extra": prices["bars_extra"],
        "bars_rejected": prices["bars_rejected"],
        "price_files": prices["files"],
        "listings": build_listings(prices["bars"]),
        "index_long": index["index_long"],
        "index_rejected": index["index_rejected"],
        "index_close": index_wide(index["index_long"]),
        "index_files": index["files"],
        "index_membership": load_index_membership(MEMBERSHIP_PATH),
    }
    for path in save_processed(tables, PROCESSED_DIR):
        print(f"  {path.relative_to(ROOT)}: {len(tables[path.stem]):,} dòng")


if __name__ == "__main__":
    main()
