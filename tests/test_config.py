"""Kiểm tra src/config.py: đọc phí/thuế và bước giá."""

import pytest

from src.config import load_market_config, tick_size


@pytest.fixture(scope="module")
def cfg():
    return load_market_config()


def test_fees_loaded(cfg):
    fees = cfg["fees"]
    assert fees["buy_fee"] == pytest.approx(0.0015)
    assert fees["sell_fee"] == pytest.approx(0.0015)
    assert fees["sell_tax"] == pytest.approx(0.001)


@pytest.mark.parametrize(
    "price, exchange, expected",
    [
        (9_990, "HOSE", 10),
        (10_000, "HOSE", 50),
        (49_950, "HOSE", 50),
        (50_000, "HOSE", 100),
        (15_000, "HNX", 100),
        (15_000, "HSX", 50),
        (15_000, "UPCOM", 100),
        (15_000, "hose", 50),
        (5_000, "OTHER", 100),
    ],
)
def test_tick_size(cfg, price, exchange, expected):
    assert tick_size(price, exchange, cfg) == expected


def test_tick_size_loads_default_config():
    assert tick_size(9_990, "HOSE") == 10


def test_tick_size_invalid_exchange(cfg):
    with pytest.raises(ValueError):
        tick_size(15_000, "NYSE", cfg)


@pytest.mark.parametrize("price", [0, -100, float("nan"), float("inf")])
def test_tick_size_invalid_price(cfg, price):
    with pytest.raises(ValueError):
        tick_size(price, "HOSE", cfg)
