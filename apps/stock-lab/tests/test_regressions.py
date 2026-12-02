"""
Stock Lab regression checks — offline, no secrets, no network. Run:  python apps/stock-lab/tests/test_regressions.py

Every bug found in a live session gets a test here so it cannot come back unnoticed. CI
(.github/workflows/stocklab-ci.yml) runs this file plus a one-cycle demo of the whole app on every push that touches
Stock Lab.
"""
import os
import re
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))

import agents as ag  # noqa: E402


def _idx(day_chg_pct, close_vs_vwap, trend="up"):
    """Synthetic Nifty: 60 daily closes with the given trend, and one intraday session that ends `day_chg_pct`
    from the previous close, finishing above (+1) or below (-1) its intraday VWAP."""
    days = pd.bdate_range(end="2026-12-01", periods=60)
    step = {"up": 1.0, "down": -1.0, "flat": 0.0}[trend]
    daily = pd.Series(20000 + step * 10 * np.arange(60), index=days, dtype=float)
    prev = daily.iloc[-1]
    t = pd.date_range("2026-12-02 09:15", "2026-12-02 15:25", freq="5min", tz="Asia/Kolkata")
    end = prev * (1 + day_chg_pct / 100)
    # path: open at `end`, swing away from it, then return to `end` — VWAP sits on the far side of the close
    swing = -close_vs_vwap * abs(prev) * 0.004
    path = end + swing * np.sin(np.linspace(0, np.pi, len(t)))
    bars = pd.DataFrame({"Open": path, "High": path + 1, "Low": path - 1, "Close": path}, index=t)
    vix = pd.Series([15.0] * 60, index=days)
    return {"intraday": bars, "daily": daily, "vix": vix}


def test_pulse_down_day_bouncing_is_not_called_flat():
    # 02 Dec 2026: Nifty -0.86% but back above VWAP was shown as "Nifty flat-ish (-0.86%)"
    m = ag.pulse(_idx(-0.86, +1))
    line = m["reasons"][0]
    assert "flat" not in line.lower(), line
    assert "down 0.86%" in line, line


def test_pulse_up_day_fading_is_not_called_flat():
    line = ag.pulse(_idx(+0.9, -1))["reasons"][0]
    assert "flat" not in line.lower() and "up 0.90%" in line, line


def test_pulse_flat_day_still_flat():
    line = ag.pulse(_idx(+0.1, +1))["reasons"][0]
    assert line.startswith("Nifty flat"), line


def test_pulse_regimes_unchanged():
    # The wording fix must not move the regime (Pulse's score is built on these rules)
    assert ag.pulse(_idx(+0.6, +1))["regime"] == "Risk-on"
    assert ag.pulse(_idx(-0.6, -1, "down"))["regime"] == "Risk-off"
    assert ag.pulse(_idx(-0.86, +1))["regime"] == "Mildly positive"   # daily trend up, intraday mixed
    assert ag.pulse(_idx(+0.1, +1, "flat"))["regime"] == "Choppy"


def test_cycle_status_reads_signal_count():
    # The headless cycle log never printed the signal count: its regex expected "SIGNALS\n0", the app renders HTML
    import stocklab_cycle as cyc

    kpi = ('<div class="sl kpis"><div class="kpi"><label>Signals</label><b>3</b><small>triggered today</small>'
           '</div></div>')

    class Md:
        def __init__(self, v):
            self.value = v

    class At:
        exception = []
        markdown = [Md(kpi), Md('<b>🧭 Pulse · Choppy</b><span>x</span>')]
        info, warning = [], []

    line = cyc.status(At())
    assert "3 signals" in line and "Choppy" in line, line


def test_cycle_regex_matches_app_kpi_markup():
    # Guard against the app's KPI markup drifting away from the pattern the cycle log uses
    src = open(os.path.join(HERE, "..", "app.py"), encoding="utf-8").read()
    assert "<label>{html.escape(l)}</label><b>{v}</b>" in src, "kpis() markup changed — update stocklab_cycle.status"
    assert '("Signals", len(sig)' in src


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except Exception as e:
                fails += 1
                print(f"FAIL  {name}: {type(e).__name__}: {e}")
    print(f"{fails} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)
