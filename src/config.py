"""Đọc cấu hình luật giao dịch Việt Nam từ config/market.yaml."""

import math
import numbers
from pathlib import Path

import yaml

DEFAULT_MARKET_CONFIG = Path(__file__).resolve().parents[1] / "config" / "market.yaml"

# Bí danh tên sàn: nhiều nguồn dữ liệu dùng "HSX" thay cho "HOSE".
# "OTHER": sàn cũ chưa rõ (HNX hoặc UPCoM) của mã chuyển sang HOSE; dùng tick_size_other như HNX/UPCoM.
_EXCHANGE_ALIASES = {"HOSE": "HOSE", "HSX": "HOSE", "HNX": "HNX", "UPCOM": "UPCOM", "OTHER": "OTHER"}


def load_market_config(path: Path | None = None) -> dict:
    """Đọc file cấu hình thị trường (mặc định config/market.yaml) và trả về dict."""
    path = DEFAULT_MARKET_CONFIG if path is None else Path(path)
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def tick_size(price: float, exchange: str, config: dict | None = None) -> int:
    """Trả bước giá (đồng) cho một mức giá trên một sàn, theo cấu hình.

    HOSE: chọn bậc đầu tiên có price < max_price (max_price = null nghĩa là không giới hạn trên).
    HNX, UPCOM, OTHER (sàn cũ chưa rõ của mã chuyển sàn): dùng tick_size_other.
    """
    if not isinstance(price, numbers.Real) or not math.isfinite(price) or price <= 0:
        raise ValueError(f"Giá không hợp lệ: {price!r}")
    key = str(exchange).upper()
    if key not in _EXCHANGE_ALIASES:
        raise ValueError(f"Sàn không hợp lệ: {exchange!r}")
    if config is None:
        config = load_market_config()

    if _EXCHANGE_ALIASES[key] == "HOSE":
        for band in config["tick_size_hose"]:
            if band["max_price"] is None or price < band["max_price"]:
                return band["tick"]
        raise ValueError(f"Cấu hình tick_size_hose không phủ mức giá {price!r}")
    return config["tick_size_other"]
