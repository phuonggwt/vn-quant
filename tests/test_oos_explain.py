"""Test hàm thuần của scripts/oos_explain.py bằng dữ liệu tổng hợp (không đọc dữ liệu thật, không chạy main())."""

import numpy as np
import pandas as pd
import pytest

from scripts import oos_explain as ex


def test_membership_periods():
    d = pd.bdate_range("2025-01-01", periods=5)
    m = pd.DataFrame({"A": [1, 1, 1, 0, 0], "B": [1, 1, 0, 0, 1], "C": [0, 0, 1, 1, 1]}, index=d).astype(bool)
    assert ex.membership_periods(m) == [(d[0], d[1], ("A", "B")), (d[2], d[2], ("A", "C")),
                                        (d[3], d[3], ("C",)), (d[4], d[4], ("B", "C"))]


def test_implied_weights_recovers_known_weights():
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(0, 0.02, (200, 4)), columns=list("ABCD"),
                     index=pd.bdate_range("2025-01-01", periods=200))
    true = pd.Series([0.5, 0.3, 0.2, 0.0], index=X.columns)
    fit = ex.implied_weights(X @ true, X)
    assert fit["weights"].to_numpy() == pytest.approx(true.to_numpy(), abs=1e-6)
    assert fit["r2"] == pytest.approx(1.0) and fit["n_obs"] == 200
    assert (fit["weights"] >= 0).all() and fit["weights"].sum() == pytest.approx(1.0, abs=1e-6)


def test_implied_weights_rejects_nan_target():
    X = pd.DataFrame({"A": [0.01, 0.02]}, index=pd.bdate_range("2025-01-01", periods=2))
    with pytest.raises(ValueError):
        ex.implied_weights(pd.Series([np.nan, 0.01], index=X.index), X)


def test_daily_weights_apply_after_exec_date():
    days = pd.bdate_range("2025-01-01", periods=6)
    sig = pd.DatetimeIndex([pd.Timestamp("2024-12-31"), days[2]])
    target = pd.DataFrame({"A": [1.0, 0.0], "B": [0.0, 1.0]}, index=sig)
    sched = pd.Series(sig, index=pd.DatetimeIndex([days[0], days[3]]))
    w = ex.daily_weights(target, sched, days)
    assert w["A"].tolist() == [0, 1, 1, 1, 0, 0]  # khớp ở close d0 → lợi suất của d0 thuộc danh mục cũ
    assert w["B"].tolist() == [0, 0, 0, 0, 1, 1]


def test_contribution_table():
    d = pd.bdate_range("2025-01-01", periods=2)
    r = pd.DataFrame({"A": [0.10, 0.10], "B": [0.0, np.nan]}, index=d)
    wi = pd.DataFrame({"A": [0.8, 0.8], "B": [0.2, 0.2]}, index=d)
    wa = pd.DataFrame({"A": [0.5, 0.5], "B": [0.5, 0.5]}, index=d)
    t = ex.contribution_table(r, wi, wa)
    assert t.index[0] == "A"
    assert t.loc["A", "contrib_idx"] == pytest.approx(0.16) and t.loc["A", "active"] == pytest.approx(-0.06)
    assert t.loc["A", "total_return"] == pytest.approx(0.21) and t.loc["B", "contrib_a"] == 0


def test_replace_section_idempotent():
    base = "# R\n\n## 9. X\n\nabc\n"
    once = ex.replace_section(base, ex.SECTION, ex.SECTION + "\n\nv1")
    twice = ex.replace_section(once, ex.SECTION, ex.SECTION + "\n\nv2")
    assert once.startswith(base.rstrip("\n")) and "v1" in once
    assert twice.count(ex.SECTION) == 1 and "v2" in twice and "v1" not in twice
