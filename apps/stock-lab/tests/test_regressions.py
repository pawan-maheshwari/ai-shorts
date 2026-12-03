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


# ------------------------------------------------------------------ 03 Dec 2026: why the agents kept losing
def _raw(fam_r, days=40, syms=("HDFCBANK", "ICICIBANK", "RELIANCE", "INFY"), stop=1.0, seed=0):
    """Synthetic raw-signal table: one signal per (day, symbol, family, side) with mean R given per family
    (a dict fam -> mean, or fam -> (long mean, short mean))."""
    import research as rs
    rng = np.random.default_rng(seed)
    rows = []
    for k, d in enumerate(pd.bdate_range("2026-09-01", periods=days)):
        for s in syms:
            for fam, mu in fam_r.items():
                for side in (1, -1):
                    m = mu if not isinstance(mu, tuple) else (mu[0] if side == 1 else mu[1])
                    r = float(m + rng.normal(0, 0.3))
                    rows.append(dict(day=d.date(), symbol=s, fam=fam, vi=0, side=side, i=10 + k % 5, entry=100.0,
                                     stop=100 - side * stop, relvol=2.0, nwith=True, nstrong=True, nbroad=True,
                                     stop_pct=stop, **{f"r{x:g}": r for x in rs.RRS}))
    return pd.DataFrame(rows)


def test_panel_never_arms_vwap_or_revert():
    # VWAP pullback and Stretch reversal have median stops ≈ 0.2%: costs eat ~0.47R a trade (study, 19 Nov)
    import research as rs
    res = rs.panel(_raw({"vwap": 0.6, "revert": 0.6, "rs": 0.3}))
    assert res is not None
    names = {a["fam"] for a in res["armed"]}
    assert names == {"rs"}, names
    assert not set(res["specialists"].fam) & {"vwap", "revert"}


def test_panel_family_and_side_filters():
    import research as rs
    raw = _raw({"rs": (-0.4, 0.5), "orb": 0.4})
    only_rs = rs.panel(raw, fams=["rs"])
    assert {a["fam"] for a in only_rs["armed"]} == {"rs"}
    shorts = rs.panel(raw, sides=["short"])
    assert shorts["armed"] and all(a["spec"]["side"] == "short" for a in shorts["armed"])


def test_variant_must_beat_live_in_both_halves():
    import research as rs
    live = np.array([0.1] * 20)
    better = np.array([0.3] * 20)
    lucky = np.array([0.8] * 10 + [-0.2] * 10)          # all the gain in the first half
    assert rs.variant_better(live, better)
    assert not rs.variant_better(live, lucky)
    assert not rs.variant_better(live, live)


def test_variant_proposals_are_loop_trials():
    import research as rs
    raw = _raw({"rs": (-0.1, 0.5), "orb": (-0.3, 0.05)}, days=45)
    live = rs.panel(raw, focus_n=10, cap=3)
    props = rs.variant_proposals(raw, live, ag.merged({"panel": True}), focus_n=10, cap=3)
    ids = {p["id"] for p in props}
    assert ids <= {"Panel:fams:rs", "Panel:sides:short"}, ids
    for p in props:
        assert set(p["change"]) <= {"panel_fams", "panel_sides"} and p.get("whatif") is False
    # ORB fires first and crowds REL-STR out of the capped book → the REL-STR-only trial is proposed
    raw = _raw({"rs": (-0.3, 0.6), "orb": 0.12}, days=45, seed=1)
    raw.loc[raw.fam == "orb", "i"] = 5
    live = rs.panel(raw, focus_n=10, cap=3)
    props = rs.variant_proposals(raw, live, ag.merged({"panel": True}), focus_n=10, cap=3)
    assert [p["id"] for p in props] == ["Panel:fams:rs"], [p["id"] for p in props]
    assert rs.variant_proposals(raw, live, ag.merged({"panel": True, "panel_fams": ["rs"]}), focus_n=10, cap=3) == []


def test_merged_keeps_panel_variant_keys():
    c = ag.merged({"panel_fams": ["rs"], "panel_sides": ["short"]})
    assert c["panel_fams"] == ["rs"] and c["panel_sides"] == ["short"]
    assert ag.merged({})["panel_fams"] == [] and ag.merged({})["panel_sides"] == []
    # the new keys must not change the engine key (history and memory stay filed under the same id)
    assert ag.engine_key({}) == ag.engine_key({"panel_fams": ["rs"]})


def test_live_overlay_feeds_race_to_scoring():
    # The learning loop scored race-mode trials on the classic engine (race is never saved), so every trial was
    # compared classic-vs-race. The overlay rebuilds what the panel arms for those settings.
    import research as rs
    res = rs.panel(_raw({"rs": 0.4}), focus_n=10, cap=3)
    ov = rs.live_overlay({"panel": True, "panel_mode": "race"}, res)
    assert ov["strategy"] is None and ov["race"] and ov["race"][0]["name"] == "REL-STR"
    assert rs.live_overlay({"panel": False}, res) == {}
    assert rs.live_overlay({"panel": True, "panel_mode": "race"}, None) == {}


def test_desk_record_gate():
    import desk as dk
    def calls(n, days, net):
        return pd.DataFrame([dict(day=f"d{k % days}", symbol="X", view="long", confidence=0.6, net=net + (0.5 if k % 2 else -0.5),
                                  hit=net > 0) for k in range(n)])
    ok, why = dk.trusted(calls(31, 11, 0.28))          # the LLM PM's record on 02 Dec: too thin to trust
    assert not ok and "31" in why
    ok, _ = dk.trusted(calls(60, 20, 0.30))
    assert ok
    ok, why = dk.trusted(calls(60, 20, -0.10))
    assert not ok and "negative" in why
    assert not dk.trusted(pd.DataFrame())[0]


def test_desk_day_verdict():
    import desk as dk
    pm_ = dict(stance="normal", focus=[dict(symbol="X", side="long", size=1.0)])
    assert dk.day_verdict(pm_, True)[0] == "trade"
    assert dk.day_verdict(pm_, False)[0] == "practice"
    assert dk.day_verdict(dict(pm_, stance="stand_aside", focus=[]), True)[0] == "skip"
    assert dk.day_verdict(dict(pm_, focus=[]), True)[0] == "skip"


def test_desk_never_favours_tight_stop_families():
    import desk as dk
    for fav, _ in dk.REGIME_FAMS.values():
        assert not set(fav) & dk.EXCLUDED, fav


def test_swing_vs_intraday_comparison():
    import swing as sw
    c = sw.vs_intraday(dict(exp=0.22, trades=118, total=26.0), 51, dict(exp=-0.13, n=677, sessions=540))
    assert c["better"] == "intraday" and "Intraday" in c["text"]
    c = sw.vs_intraday(dict(exp=-0.1, trades=100, total=-10.0), 50, dict(exp=-0.13, n=677, sessions=540))
    assert c["better"] == "neither"
    c = sw.vs_intraday(dict(exp=0.0, trades=0, total=0.0), 50, None)
    assert c is None
    assert sw.vs_intraday(dict(exp=0.2, trades=10, total=2.0), 50, dict(exp=0.1, n=50, sessions=0)) is None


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
