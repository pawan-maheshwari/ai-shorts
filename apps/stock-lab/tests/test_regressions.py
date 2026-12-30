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


def test_arming_bar_is_a_setting():
    # 4 Dec 2026: first-to-fire armed only REL-STR for days (one check a day on 20 stocks) → no signals at all.
    # A specialist with a positive but thin record (ORB here, +0.1R) misses the strict 1-SE bar; arm_z=0 arms it.
    import research as rs
    # (proof ladder off: one stock gives each specialist too few unseen-day trades to leave Research)
    raw = _raw({"rs": 0.4, "orb": 0.1}, days=45, syms=("HDFCBANK",))
    strict = rs.panel(raw, focus_n=10, cap=3, arm_z=1.0, proof_on=False)
    loose = rs.panel(raw, focus_n=10, cap=3, arm_z=0.0, proof_on=False)
    assert {a["fam"] for a in strict["armed"]} == {"rs"}, strict["armed"]
    assert {a["fam"] for a in loose["armed"]} == {"rs", "orb"}, loose["armed"]
    assert rs.panel(raw, focus_n=10, cap=3)["settings"]["arm_z"] == 1.0          # default = the Selector's bar
    assert ag.merged({})["arm_z"] == 0.0 and ag.merged({"arm_z": 1.0})["arm_z"] == 1.0
    assert ag.engine_key({}) == ag.engine_key({"arm_z": 1.0})          # not an engine key: history keeps its id
    # a family missing from the raw table, or a negative one, is never armed however loose the bar
    neg = rs.panel(_raw({"rs": 0.4, "orb": -0.2}, days=45, syms=("HDFCBANK",)), focus_n=10, cap=3, arm_z=0.0,
                   proof_on=False)
    assert {a["fam"] for a in neg["armed"]} == {"rs"}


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



# ------------------------------------------------------------------ 04 Dec 2026: INDstocks data source
def test_indstocks_totp_rfc6238():
    import indstocks as ind
    seed = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"            # RFC 6238 SHA-1 test key "12345678901234567890"
    assert ind.totp(seed, t=59, digits=8) == "94287082"
    assert ind.totp(seed, t=1111111109, digits=8) == "07081804"
    assert ind.totp(seed, t=59) == "287082"


def test_indstocks_token_expiry_and_source():
    import base64, json
    import indstocks as ind
    from datetime import datetime, timezone

    def tok(exp):
        b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
        return f"{b({'alg': 'HS512'})}.{b({'exp': exp, 'iss': 'indmoney'})}.sig"
    now = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)
    live, dead = tok(int(now.timestamp()) + 3600), tok(int(now.timestamp()) - 60)
    assert ind.token_valid(live, now) and not ind.token_valid(dead, now) and not ind.token_valid("junk", now)

    class KV:
        def __init__(self, v): self.v = v
        def kv_get(self, k, d=None): return self.v if k == ind.KV_KEY else d
    far = tok(4102444800)                                # year 2100
    assert ind.token_from(KV({"token": far}), {}) == far
    assert ind.token_from(KV({"token": tok(1000000000)}), {}) is None      # 2001
    assert ind.token_from(None, {"INDSTOCKS_TOKEN": far}) == far


def test_indstocks_candles_on_ist_index():
    import indstocks as ind
    # 09:15 IST on 03 Dec 2026 = 03:45 UTC; ts as true epoch seconds
    t0 = int(pd.Timestamp("2026-12-03 03:45", tz="UTC").timestamp())
    c = [dict(ts=t0 + 300 * k, o=100 + k, h=101 + k, l=99 + k, c=100.5 + k, v=1000) for k in range(75)]
    df = ind.candles_frame(c)
    assert str(df.index[0]) == "2026-12-03 09:15:00" and len(df) == 75 and df.index.tz is None
    # the same bars if the API sends IST wall-clock seconds instead
    t1 = int(pd.Timestamp("2026-12-03 09:15").timestamp() + 0)   # naive → treated as UTC by pandas
    df2 = ind.candles_frame([dict(x, ts=t1 + 300 * k) for k, x in enumerate(c)])
    assert str(df2.index[0]) == "2026-12-03 09:15:00"
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]


def test_indstocks_nse_codes_prefer_eq():
    import indstocks as ind
    csv = ("EXCH,SEGMENT,SECURITY_ID,TRADING_SYMBOL,SERIES\n"
           "NSE,E,9999,RELIANCE,BE\nNSE,E,2885,RELIANCE,EQ\nBSE,E,500325,RELIANCE,A\nNSE,E,1333,HDFCBANK,EQ\n")
    codes = ind.nse_codes(ind.parse_instruments(csv.encode()), ["RELIANCE", "HDFCBANK", "NOPE"])
    assert codes == {"RELIANCE": "NSE_2885", "HDFCBANK": "NSE_1333"}, codes


def test_shadow_trade_carries_rupee_pnl():
    # 07 Dec 2026: the shadow book saved only R — no exit price, quantity or ₹ P&L, so its P&L column was blank
    import argparse
    import research as rs
    a = argparse.Namespace(capital=200000.0, risk_pct=0.5, leverage=5.0, cost_pct=0.1)
    x = rs.shadow_result(entry=100.0, stop=99.0, side=1, exit_px=101.5, a=a)
    assert x["qty"] == 1000 and x["exit"] == 101.5
    assert abs(x["pnl"] - (1000 * 1.5 - 1000 * 100 * 0.001)) < 1e-6      # ₹1,400 after costs
    assert abs(x["r"] - x["pnl"] / (1000 * 1.0)) < 1e-6                  # R and ₹ agree
    s = rs.shadow_result(entry=100.0, stop=101.0, side=-1, exit_px=101.0, a=a)   # short stopped out
    assert s["pnl"] < 0 and abs(s["r"] - (-1.1)) < 1e-6
    assert rs.shadow_result(entry=100.0, stop=100.0, side=1, exit_px=101.0, a=a) is None


def test_panel_unready_stands_aside_not_classic():
    # 07 Dec 2026: the panel was not ready on one visit, so the engine fell back to the classic ORB + VWAP engine and
    # logged three VWAP-pullback buys (a family the panel never arms — stops ≈ 0.2%) that two stop-outs followed.
    import research as rs
    on = {"panel": True, "panel_mode": "race"}
    assert rs.panel_stands_aside(on, None)
    assert rs.panel_stands_aside(on, {"armed": []})
    assert not rs.panel_stands_aside(on, {"armed": [dict(spec={}, label="x", name="HOUR-BRK", lcb=0.1)]})
    assert rs.panel_stands_aside({"panel": True, "panel_mode": "selector"}, {"pick": None})
    assert not rs.panel_stands_aside({"panel": False}, None)          # panel off: the classic engine is the plan


def test_risk_counts_trades_logged_by_other_engines():
    # 07 Dec 2026: at 11:10 Risk said "0 open, 0 taken" although three paper trades were already logged that morning
    # (by a visit on another engine), so the 3-trades-a-day cap could be passed.
    paper = pd.DataFrame([
        dict(key=f"k{i}", day="2026-12-07", symbol=s, status=st_,
             rec_time=pd.Timestamp(f"2026-12-07 {t}", tz="Asia/Kolkata"),
             data=dict(side=1, entry=100.0, qty=10, r=r_, pnl=r_ * 1000.0, setup="VWAP",
                       exit_time=(f"2026-12-07T{x}:00+05:30" if x else None)))
        for i, (s, st_, t, x, r_) in enumerate([("TCS", "CLOSED", "10:25", "10:40", -1.1),
                                                 ("INFY", "CLOSED", "10:20", "10:35", -1.1),
                                                 ("HCLTECH", "OPEN", "10:15", None, 0.4),
                                                 ("ITC", "SKIPPED", "10:30", "10:50", -1.0),
                                                 ("LT", "CLOSED", "10:05", "10:30", 1.0)])])
    paper.loc[4, "day"] = "2026-12-04"                                     # another day: ignored
    book = ag.book_from_paper(paper, "2026-12-07", skip_keys={"k2x"}, capital=200000.0, risk_rs=1000.0)
    assert sorted(b["symbol"] for b in book) == ["HCLTECH", "INFY", "TCS"]
    assert all(b["t"].tzinfo is None for b in book)                       # same clock as the engine's bars
    cfg = dict(risk_enabled=True, daily_loss_R=2.0, max_trades=3, max_open=3, paused_setups=[], max_exposure_x=5.0, corr_limit=0.7)
    c = dict(symbol="HCLTECH", side=1, setup="HOUR-BRK", t=pd.Timestamp("2026-12-07 11:10"), exp_r=0.4,
             sentinel=None, value_x=0.2)
    v, _, why = ag.risk_check(c, book, cfg, {})
    assert v == "BLOCK", why
    # a candidate earlier than every logged trade is not blocked by trades that came after it
    c0 = dict(c, symbol="SBIN", t=pd.Timestamp("2026-12-07 10:00"))
    assert ag.risk_check(c0, book, cfg, {})[0] != "BLOCK"


def _gap_fade_session(n_bars):
    """A stock that gaps up 1% and whose 09:15 candle closes back below its open: a GAP-FADE short at 09:20."""
    t = pd.date_range("2026-12-14 09:15", periods=n_bars, freq="5min")
    o = np.array([101.0, 100.6, 100.4, 100.2, 100.0, 99.9][:n_bars] + [99.8] * max(0, n_bars - 6))
    g = pd.DataFrame(dict(Open=o, High=o + 0.2, Low=o - 0.3, Close=o - 0.1, Volume=1000.0), index=t)
    g.loc[t[0], ["High", "Close"]] = [101.4, 100.6]
    return g


def test_live_scan_sees_early_signals_without_waiting_for_15_bars():
    # 14 Dec 2026: GAP-FADE shorts on ULTRACEMCO, M&M and TITAN fired at 09:20, but the live scan read nothing
    # until 15 bars existed (10:26). TITAN reached 2R by 09:50 and ULTRACEMCO 1R by 09:45, so by the time the
    # card showed the trade the move was over; the backtest had entered at 09:20. A signal must show as soon
    # as the bars it needs exist.
    import argparse
    import research as rs
    import cheetah_engine as ce
    spec = dict(fam="gapfade", prm=dict(g=0.5, nb=1), side="short", nifty="any", relvol=0.0, minstop=0.0, rr=2.0)
    p = argparse.Namespace(strategy=spec, race=None, idx_bars=None, breadth=None, min_stop_pct=0)
    early, _ = rs.day_signals(_gap_fade_session(3), 100.0, 3000.0, p)
    full, _ = rs.day_signals(_gap_fade_session(75), 100.0, 3000.0, p)
    assert len(full) == 1 and full[0]["time"].strftime("%H:%M") == "09:20"
    assert len(early) == 1, "the 09:20 signal is not visible at 09:25"
    assert early[0]["entry"] == full[0]["entry"] and early[0]["stop"] == full[0]["stop"]
    a = argparse.Namespace(strategy=None, race=[dict(spec=spec)], or_bars=3)
    assert ce.bars_needed(a) <= 3


def test_panel_targets_stay_within_reach():
    # 14 Dec 2026: the panel armed GAP-FADE and others at 3R. In the 58-session study a 3R target with the
    # panel's 0.8%+ stops sat beyond the stock's typical remaining move in 97% of signals and was reached on
    # under 1% of them, so trades closed at 15:15 "missing target". The panel picks its R:R from 1R–2R.
    import research as rs
    assert max(rs.PANEL_RRS) <= 2.0
    assert set(rs.PANEL_RRS) <= set(rs.RRS)          # raw_signals has an R column for each


def test_carbon_index_follows_green_llm_bands():
    # 16 Dec 2026: Carbon Index = g CO2e per agent run on the GREEN-LLM "G" bands (0.05 / 0.5 / 2 / 8 g).
    import carbon as cb
    assert cb.carbon_index(0.001) == 100 and cb.carbon_index(100) == 0
    assert cb.carbon_index(0.05) == 80 and cb.carbon_index(0.5) == 60 and cb.carbon_index(2) == 40
    assert cb.grade(cb.carbon_index(0.01))[0] == "A" and cb.grade(cb.carbon_index(1.0))[0] == "C"
    assert cb.grade(cb.carbon_index(20))[0] == "E"
    assert cb.carbon_index(0.2) > cb.carbon_index(0.3)               # monotone inside a band


def test_carbon_llm_estimate_uses_tokens_and_model_class():
    import carbon as cb
    # frontier: 1,000 output tokens = 0.85 Wh; input tokens at 1/30
    assert abs(cb.llm_wh("claude-sonnet-5-5", 0, 1000) - 0.85) < 1e-9
    assert abs(cb.llm_wh("claude-sonnet-5-5", 3000, 0) - 0.085) < 1e-9
    assert cb.model_class("openai/gpt-oss-120b") == "mid"
    assert cb.llm_wh("openai/gpt-oss-120b", 0, 1000) < cb.llm_wh("claude-sonnet-5-5", 0, 1000)
    assert cb.usage_tokens({"prompt_tokens": 10, "completion_tokens": 5}) == (10, 5, True)
    assert cb.usage_tokens({"input_tokens": 7, "output_tokens": 3}) == (7, 3, True)
    assert cb.usage_tokens(None, 400, 80) == (100, 20, False)


def test_carbon_nested_runs_and_llm_calls_are_counted_once():
    import carbon as cb
    cb.RUNS.clear()
    cb._UNFLUSHED.clear()
    with cb.run("Outer", measure=False):
        with cb.run("Inner", measure=False):
            cb.add_llm("groq", "openai/gpt-oss-120b", {"prompt_tokens": 1000, "completion_tokens": 500})
    cb.add_llm("groq", "openai/gpt-oss-120b", {"prompt_tokens": 10, "completion_tokens": 10})   # outside any run
    runs = list(cb.RUNS)
    assert [r["agent"] for r in runs] == ["Outer", "Other LLM call"]
    assert runs[0]["tok_out"] == 500 and runs[0]["llm_calls"] == 1 and runs[0]["g_llm"] > 0
    assert runs[0]["measured"] is False and runs[0]["g_total"] == runs[0]["g_llm"]


def test_carbon_flush_adds_to_daily_log():
    import carbon as cb

    class FakeStore:
        def __init__(self):
            self.kv = {}

        def kv_get(self, key, default=None, strict=False):
            return self.kv.get(key, default)

        def kv_set(self, key, value):
            self.kv[key] = value
            return True

    st_ = FakeStore()
    cb.RUNS.clear()
    cb._UNFLUSHED.clear()
    for _ in range(2):
        with cb.run("Scout", measure=False):
            cb.add_llm("groq", "openai/gpt-oss-120b", {"prompt_tokens": 100, "completion_tokens": 100})
    assert cb.flush(st_) and not cb._UNFLUSHED
    with cb.run("Scout", measure=False):
        pass
    assert cb.flush(st_)
    rows = st_.kv["carbon_log"]
    assert len(rows) == 1 and rows[0]["runs"] == 3 and rows[0]["llm_calls"] == 2
    assert cb.daily(rows, rows[0]["day"])["runs"] == 3


def test_carbon_measures_locally_or_says_it_did_not():
    # CodeCarbon installed → the run is measured; missing or failing → recorded as "not measured", never raises.
    import carbon as cb
    cb.RUNS.clear()
    with cb.run("Local work"):
        sum(i * i for i in range(200000))
    r = cb.RUNS[-1]
    if cb._codecarbon() is not None and r["measured"]:
        assert r["kwh_local"] >= 0 and r["g_local"] >= 0
    else:
        assert r["g_local"] == 0


def test_learning_loop_state_saves_on_the_day_a_shadow_trial_starts():
    # From 4 Dec 2026 the health check showed "Learning loop · last pass for 2026-12-04": a trial that passed the
    # gate started shadow trading with stats of NaN (no sessions yet), NaN is not valid JSON, Supabase refused the
    # save, and the next run repeated the same pass. The state must now be plain JSON.
    import json
    import loop as lp
    from store import _jsonable
    days = pd.bdate_range("2026-11-01", periods=24)

    def sc(per):
        return {"curves": pd.DataFrame({"ts": days, lp.CURVE: np.cumsum([per] * len(days))})}

    S, changed = lp.step(None, [dict(id="p1", title="t", change={"x": 1})], sc(0.0),
                         lambda prm: sc(0.1 if prm.get("x") else 0.0),
                         dict(version=3, active={}, history=[]), "2026-12-04", str(days[-1].date()))
    assert changed and S["trials"]["p1"]["status"] == "shadow"
    json.dumps(S, default=str, allow_nan=False)
    assert _jsonable({"a": float("nan"), "b": [float("inf"), 1.5]}) == {"a": None, "b": [None, 1.5]}


def test_health_retries_a_slow_table_before_calling_the_database_unreachable():
    # 22 and 23 Dec 2026: the health check said "Database · unreachable" while every other check read the database
    # fine. Each table was probed once, with an exact row count and no retry, so one slow answer failed the day.
    import requests
    import store as stm
    calls = {"n": 0}

    class R:
        def __init__(self, code, rng="0-0/12"):
            self.status_code, self.text, self.headers = code, "", {"Content-Range": rng}

    def fake_get(url, headers=None, params=None, timeout=None):
        calls["n"] += 1
        assert headers["Prefer"] == "count=estimated"
        if url.endswith("/stocklab_memory") and calls.setdefault("mem", 0) < 2:
            calls["mem"] += 1
            raise requests.Timeout("slow")
        if url.endswith("/stocklab_events") and not calls.get("ev"):
            calls["ev"] = 1
            return R(504)
        return R(206)

    real = stm.requests.get
    stm.requests.get = fake_get
    try:
        S = stm.Store("https://x.supabase.co", "sb_secret_test")
        S._probe_sleep = False
        h = S.health(force=True)
        assert h["ok"], h
        assert all(v["status"] == "ok" for v in h["tables"].values())

        # still down after the retries: named per table, the rest skipped, and the report says which and why
        stm.requests.get = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("down"))
        S2 = stm.Store("https://x.supabase.co", "sb_secret_test")
        S2._probe_sleep = False
        h2 = S2.health(force=True)
        assert not h2["ok"] and "unreachable: ConnectionError (after 3 tries)" in h2["tables"]["stocklab_events"]["note"]
    finally:
        stm.requests.get = real


# ---------------------------------------------------------------------------- 🪙 Gold tab (gold.py), offline
class _Resp:
    def __init__(self, text="", status=200, js=None):
        self.text, self.status_code, self._js = text, status, js
        self.content = text.encode()

    def json(self):
        return self._js


_GR_PAGE = """<html><head><title>Todays Gold Rate in Bangalore, 18, 22 &amp; 24 Carat Gold Price on 20 December 2026</title>
<script>var x = "₹1 per gram for 22 karat";</script></head><body>
<p>Today's gold price in Bangalore stands at <strong>&#8377;12,748</strong> per gram for 24 karat gold (99.9% purity),
<strong>&#8377;11,685</strong> per gram for 22 karat gold (91.6% purity), and <strong>&#8377;9,561</strong> per gram
for 18 karat gold (75% purity).</p>
<table><tr><th>Date</th><th>24K</th><th>22K</th></tr>
<tr><td>Dec 20, 2026</td><td>&#8377;12,748<br><span>(0)</span></td><td>&#8377;11,685<br><span>(0)</span></td></tr>
<tr><td>Dec 19, 2026</td><td>&#8377;12,748<br><span>(+11)</span></td><td>&#8377;11,685<br><span>(+10)</span></td></tr>
<tr><td>Dec 18, 2026</td><td>&#8377;12,737<br><span>(-27)</span></td><td>&#8377;11,675<br><span>(-25)</span></td></tr>
</table></body></html>"""


def test_gold_city_page_parses_rates_date_and_history():
    import gold as gd
    from datetime import date
    out = gd.fetch_city_rate("Bengaluru", get=lambda url, **k: _Resp(_GR_PAGE))
    assert (out["24K"], out["22K"], out["18K"]) == (12748, 11685, 9561), out
    assert out["date"] == date(2026, 12, 20), out["date"]
    assert [h[0].day for h in out["history"]] == [18, 19, 20] and out["history"][0][2] == 11675
    assert out["source"] == "GoodReturns" and out["url"].endswith("/bangalore.html")
    assert gd.fetch_city_rate("Bengaluru", get=lambda url, **k: _Resp("", 503)) is None
    assert gd.parse_city_page("<html>no rates here</html>") is None


def test_gold_ibja_parses_india_api_answer():
    import gold as gd
    body = {"data": {"date": "2026-12-19", "rates": [
        {"metal": "gold", "purity": "999", "karat": "24K", "rupees": 127000, "unit": "10 g", "perGram": 12700},
        {"metal": "gold", "purity": "916", "karat": "22K", "rupees": 116332, "unit": "10 g", "perGram": 11633.2,
         "change": -120},
        {"metal": "silver", "purity": "999", "rupees": 150000, "unit": "1 kg", "perGram": 150}]}}
    out = gd.parse_ibja(body)
    assert out["22K"] == 11633.2 and out["24K"] == 12700 and out["date"] == "2026-12-19" and out["change22"] == -12
    assert gd.parse_ibja({"error": {"code": "x"}}) is None


def test_gold_nearest_city_stays_local_and_flags_far_away():
    import gold as gd
    assert gd.nearest_city(12.93, 77.62)[0] == "Bengaluru"           # Koramangala
    assert gd.nearest_city(9.97, 76.28)[0] == "Kochi"
    c, km = gd.nearest_city(-33.92, 18.42)                            # Cape Town
    assert km > gd.FAR_KM
    assert gd.nearest_city("x", None) == (None, None) and gd.nearest_city(200, 0) == (None, None)


def test_gold_backtest_never_peeks_at_the_day_it_predicts():
    # Changing the last actual value must not change the prediction made for that day
    import gold as gd
    s = gd.demo_history(400)
    f1, _ = gd.backtest(s, n_test=10)
    s2 = s.copy()
    s2.iloc[-1] *= 1.10
    f2, sm2 = gd.backtest(s2, n_test=10)
    assert abs(f1.predicted.iloc[-1] - f2.predicted.iloc[-1]) < 1e-6
    assert f2.actual.iloc[-1] == s2.iloc[-1] and not f2.hit.iloc[-1]   # a 10% jump is a red miss
    assert len(f1) == 10 and set(f1.columns) >= {"date", "actual", "predicted", "naive", "err_pct", "hit"}
    assert 0 <= sm2["hit_rate"] <= 100 and sm2["band"] == gd.BAND_PCT


def test_gold_hit_is_within_band_of_actual():
    import gold as gd
    s = pd.Series(np.full(200, 10000.0) + np.arange(200) * 0.0, index=pd.bdate_range("2026-01-01", periods=200))
    f, sm = gd.backtest(s, n_test=10, band=0.5)
    assert f.hit.all() and sm["hit_rate"] == 100                     # a flat line is predicted exactly


def test_gold_live_log_keeps_first_prediction_and_scores_it():
    import gold as gd
    from datetime import date, timedelta
    today = gd.now_ist().date()
    d1, d2 = today - timedelta(days=1), today
    log = gd.record_prediction({}, "Chennai", d1, 10000, 9990, made_at="x")
    log = gd.record_prediction(log, "Chennai", d1, 12345, 9990)        # a later visit cannot rewrite it
    log = gd.record_prediction(log, "Chennai", d2, 10100, 10000)
    log = gd.record_prediction(log, "Mumbai", d2, 10100, 10000)
    rows = gd.score_log(log, "Chennai", {d1: 10040})
    assert [r["status"] for r in rows] == ["hit", "waiting"], rows     # 10000 vs 10040 = -0.4%: inside ±0.5%
    rows = gd.score_log(log, "Chennai", {d1: 10100}, band=0.5)
    assert rows[0]["status"] == "miss" and round(rows[0]["err_pct"], 2) == -0.99
    old = gd.record_prediction({}, "Chennai", today - timedelta(days=400), 1, 1)
    assert old == {}                                                  # pruned after LOG_KEEP_DAYS


def test_gold_offer_extraction_and_validity():
    import gold as gd
    from datetime import date
    today = date(2026, 12, 20)
    assert gd.extract_offer("Joyalukkas: up to 50% off making charges")[:2] == (50, "making")
    assert gd.extract_offer("Kalyan offers flat 25% off on making charges")[:2] == (25, "making")
    assert gd.extract_offer("Zero making charges on gold coins")[1] == "zero_making"
    assert gd.extract_offer("Tanishq launches new bridal collection") is None
    assert gd.parse_valid_until("Offer Valid Until 2 January 2027", today) == date(2027, 1, 2)
    assert gd.parse_valid_until("sale till 5 Jan", today) == date(2027, 1, 5)
    assert gd.parse_valid_until("offer till 6 December", today) == date(2026, 12, 6)
    # expired, foreign and other-jeweller hits are dropped
    assert gd.make_deal("Joyalukkas", "Joyalukkas sale: 40% off making charges till 6 December 2026", "", "", "x",
                        None, "Google News", today) is None
    assert gd.make_deal("Joyalukkas", "Joyalukkas Dubai: 50% off making charges", "", "", "x", None, "g", today) is None
    assert gd.make_deal("Tanishq", "Kalyan Jewellers: 25% off on making charges", "", "", "x", None, "g", today) is None
    d = gd.make_deal("Malabar Gold and Diamonds", "Malabar Gold announces 30% off on making charges", "",
                     "https://example.com/a", "Goodreturns", "Fri, 18 Dec 2026 10:00:00 GMT", "Google News", today)
    assert d["strength"] == 30 and d["reported_by"] == "Goodreturns" and d["published"] == "2026-12-18"
    own = gd.make_deal("Tanishq", "Tanishq: 20% off on making charges", "", "https://www.tanishq.co.in/offers",
                       "tanishq.co.in", None, "Firecrawl search", today)
    assert own["reported_by"] == "Tanishq (own site)"


_RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Joyalukkas Biggest Jewellery Sale: save 40% on making charges till 2 January 2027 - Goodreturns</title>
<link>https://news.example/1</link><pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate><source>Goodreturns</source>
<description>&lt;a href="x"&gt;Joyalukkas sale&lt;/a&gt;</description></item>
<item><title>Joyalukkas opens new showroom - The Hindu</title><link>https://news.example/2</link>
<pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate><source>The Hindu</source></item>
</channel></rss>"""


def test_gold_deals_from_news_rss_and_optional_firecrawl():
    import gold as gd
    from datetime import date
    seen = {"get": [], "post": []}

    def get(url, **k):
        seen["get"].append(url)
        return _Resp(_RSS if "Joyalukkas" in url else "<rss><channel></channel></rss>")

    def post(url, json=None, headers=None, **k):
        seen["post"].append((url, headers.get("Authorization")))
        return _Resp(js={"success": True, "data": {"web": [
            {"url": "https://www.tanishq.co.in/offers", "title": "Tanishq offers",
             "description": "Tanishq: flat 15% off on making charges on gold jewellery"}]}})

    deals, at, src = gd.gather_deals("Bengaluru", get=get, post=post, today=date(2026, 12, 20))
    assert [d["jeweller"] for d in deals] == ["Joyalukkas"] and deals[0]["valid_until"] == "2027-01-02"
    assert not seen["post"] and src == ["Google News"]                 # no key → Firecrawl never called
    deals, at, src = gd.gather_deals("Bengaluru", firecrawl_key="k", get=get, post=post, today=date(2026, 12, 20))
    assert {d["jeweller"] for d in deals} == {"Joyalukkas", "Tanishq"} and "Firecrawl search" in src
    assert deals[0]["strength"] >= deals[-1]["strength"]
    assert seen["post"][0] == ("https://api.firecrawl.dev/v2/search", "Bearer k")
    # a dead feed gives no deals, not an error
    assert gd.gather_deals("Bengaluru", get=lambda u, **k: _Resp("", 500), today=date(2026, 12, 20))[0] == []


def test_gold_calibration_lines_history_up_with_city_rate():
    import gold as gd
    from datetime import date
    h = pd.Series([100.0, 101.0, 102.0], index=pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-19"]))
    rate = {"22K": 1020.0, "history": [(date(2026, 12, 18), 1100, 1000.0), (date(2026, 12, 19), 1110, 1010.0),
                                       (date(2026, 12, 20), 1120, 1020.0)]}
    s, f, basis = gd.calibrate(h, rate)
    assert abs(f - 10.0) < 1e-9 and basis.startswith("median of 3")
    assert gd.calibrate(h, {"22K": 1020.0})[1] == 10.0


def test_loop_table_survives_stats_saved_as_null():
    # 20 Dec 2026: stats saved with NaN came back from Supabase as null; round(None) crashed the Agent scores page
    import loop as lp
    rows = lp.trial_rows([dict(title="t", status="shadow", gate={"reason": "ok"},
                               stats={"days": 0, "champ": None, "chall": None, "z": None}),
                          dict(title="u", status="waiting", gate={}, stats=None),
                          dict(title="v", status="retired", gate={"reason": "x"},
                               stats={"days": 12, "champ": 0.1234, "chall": "0.2", "z": float("nan")})])
    assert rows[0]["Unseen sessions"] == 0 and np.isnan(rows[0]["R/session · live"])
    assert rows[1]["Stage"] == "Waiting for enough history" and np.isnan(rows[1]["z"])
    assert rows[2]["R/session · live"] == 0.123 and rows[2]["R/session · idea"] == 0.2 and np.isnan(rows[2]["z"])
    assert f"{lp.num(None, 0):+.3f}" == "+0.000"


def test_every_local_module_app_imports_is_reloaded_on_redeploy():
    # 20 Dec 2026: loop.py was missing from _fresh_local_modules, so after a redeploy Streamlit Cloud kept the old
    # loop module in memory and app.py crashed on lp.trial_rows (AttributeError) until the app was rebooted
    src = open(os.path.join(HERE, "..", "app.py"), encoding="utf-8").read()
    listed = set(re.findall(r'"(\w+)"', re.search(r"for name in \(([^)]*)\)", src).group(1)))
    local = {f[:-3] for f in os.listdir(os.path.join(HERE, "..")) if f.endswith(".py") and f != "app.py"}
    imported = set(re.findall(r"^import (\w+)", src, re.M)) | set(re.findall(r"^from (\w+) import", src, re.M))
    missing = (imported & local) - listed
    assert not missing, f"add to _fresh_local_modules: {sorted(missing)}"


def test_admin_view_needs_admin_email_or_pin():
    # 21 Dec 2026: general users get the simple view; the full view needs the admin sign-in or the reviewer PIN
    import access as ax
    owner = ax.admin_hashes()
    assert ax.OWNER_EMAIL_SHA256 in owner and "@" not in ax.OWNER_EMAIL_SHA256      # only the hash is in the repo
    assert not ax.is_admin("someone@example.com", False, pin_set=True, auth_set=True, hashes=owner)
    assert not ax.is_admin(None, False, pin_set=True, auth_set=False, hashes=owner)
    assert ax.is_admin(None, True, pin_set=True, auth_set=False, hashes=owner)            # PIN unlocked
    assert not ax.is_admin(None, True, pin_set=False, auth_set=True, hashes=owner)        # stray flag, no PIN set
    assert ax.is_admin(None, False, pin_set=False, auth_set=False)                         # nothing configured: as before
    hs = ax.admin_hashes("Boss@Example.com, second@example.com")
    assert ax.is_admin(" boss@example.com ", False, True, True, hs) and ax.is_admin("SECOND@example.com", False, True, True, hs)
    assert not ax.is_admin("x@example.com", False, True, True, hs)


def test_general_users_get_the_short_tab_list():
    import access as ax
    user = [k for k, _ in ax.visible_tabs(False)]
    admin = [k for k, _ in ax.visible_tabs(True)]
    assert user == ["home", "i", "t", "g", "s", "gold", "pc"]          # landing dashboard first (simple view only)
    assert set(admin) == {"i", "t", "r", "p", "q", "d", "g", "b", "s", "gold", "pc", "a"} and len(admin) == 12
    src = open(os.path.join(HERE, "..", "app.py"), encoding="utf-8").read()
    assert "home" not in admin
    for k in set(admin) - set(user):          # every admin-only tab body is skipped when its tab is not built
        assert re.search(rf"^if tab_{k} is not None:\n    with tab_{k}:", src, re.M), f"tab_{k} is not gated"


def test_hover_notes_escape_text_and_survive_missing_values():
    import access as ax
    t = ax.tip('Says "hi" <b>\nline two')
    assert '"hi"' not in t and "<b>" not in t and "&#10;" in t and 'tabindex="0"' in t
    row = dict(rec_time=pd.Timestamp("2026-12-21 09:31"), symbol="TITAN", side=-1.0, strategy="GAP-FADE",
               entry=3400.0, stop=3420.0, target=3360.0, qty=float("nan"), deadline=float("nan"),
               exit_time="2026-12-21T10:05:00", exit_price=3360.0, reason="target", r=2.0, pnl=1950.0,
               status="CLOSED", skip_reason=float("nan"), verdict="", last_price=None,
               factors=[{"kind": "pos", "text": "Market fell"}, {"kind": "neg", "text": "<script>x</script>"}])
    tip_ = ax.trade_tip(row, lambda x: pd.Timestamp(x).strftime("%H:%M"))
    assert "TITAN · SELL · GAP-FADE" in tip_ and "hit the target" in tip_ and "+2.00R" in tip_ and "nan" not in tip_
    assert "Helped: Market fell" in tip_ and "Close by the plan time" in tip_
    tbl = ax.trade_table_html([row, dict(row, status="SKIPPED", r=None, pnl=None, side=1)])
    assert tbl.count('class="rt"') == 2 and "<script>" not in tbl and "▼ SELL" in tbl and "Skipped" in tbl
    tr = ax.trials_table_html([{"title": "Wider stop", "status": "shadow",
                                "stats": {"days": 4, "champ": 0.1, "chall": None, "z": float("nan")}}],
                              {"shadow": "Shadow trading"}, 10)
    assert "Shadow trading" in tr and "4 of 10 needed" in tr and "nan" not in tr
    card = ax.agent_tip("Coach", {"n": 120, "n_label": "trades", "z": 1.4, "vs": "no filter"})
    assert "Coach:" in card and "120 trades" in card and "Compared with: no filter" in card


def test_agent_card_note_sits_on_its_icon_and_opens_under_the_header():
    # 22 Dec 2026: the agent score note was on the whole card and hung off its bottom edge, so on a laptop it opened
    # off screen and the ⓘ looked dead. Now the ⓘ is a focusable button carrying the note, and inside a card the
    # bubble opens just under the header, across the card (test_browser.py checks it in a real browser).
    import access as ax
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app.py"), encoding="utf-8").read()
    assert 'class="scard"{ax.tip(' not in src and "ax.tip_icon(ax.agent_tip(" in src
    icon = ax.tip_icon('Exit: <b>"x"</b>\nmore', "What the Exit score means")
    assert 'class="tipi"' in icon and 'tabindex="0"' in icon and 'role="button"' in icon
    assert "<b>" not in icon and "&#10;" in icon and 'aria-label="What the Exit score means"' in icon
    assert ax.tip_icon("") == ""
    css = ax.TIP_CSS
    assert ".scard .tipi{position:static}" in css and ".scard{position:relative}" in css
    assert ".scard .tipi:hover::after,.scard .tipi:focus::after{left:10px;right:10px;top:46px" in css
    assert ".scard[data-tip]" not in css


def test_dashboard_has_a_card_per_tab_that_opens_it():
    # 21 Dec 2026: the simple view lands on a dashboard summing up every tab, each card opening its tab
    import access as ax
    labels = dict(ax.visible_tabs(False))
    L = pd.DataFrame([dict(day="2026-12-19", symbol="TITAN", status="CLOSED", rec_time=pd.Timestamp("2026-12-19 09:40"),
                           side=-1, r=1.5, pnl=1400.0),
                      dict(day="2026-12-01", symbol="OLD", status="CLOSED", rec_time=pd.Timestamp("2026-12-01 10:05"),
                           side=1, r=-1.0, pnl=-900.0)])
    tr = ax.trades_summary(L)
    assert tr["n"] == 1 and tr["pnl"] == 1400.0 and tr["win"] == 1.0          # only the last 7 days count
    full = ax.dashboard_html(
        dict(market="Market open", at=pd.Timestamp("2026-12-21 10:30"), n=1, open=1, practice=False, adv=3, dec=2,
             top=[dict(symbol="TITAN", side=-1, entry=3400, stop=3420, target=3360, open=True)]), tr,
        dict(days=40, base=-0.05, sys=0.12, trades=80, best="Coach", best_score=63, tested=9, shadow=2, ready=1, confirmed=3),
        dict(n=1, fav=1, active=0, as_of=pd.Timestamp("2026-12-19"), exp=0.3, trades=50,
             picks=[dict(symbol="HDFCBANK", setup="pullback", verdict="Favourable")]),
        dict(city="Bengaluru", rate22=12450.0, next_val=12510.0, next_day=pd.Timestamp("2026-12-22"), next_pct=0.48,
             hit=61.0), labels)
    empty = ax.dashboard_html(None, None, None, None, None, labels)
    for h_ in (full, empty):
        assert h_.count('class="tile"') == 6
        for k in ("i", "t", "g", "s", "gold", "pc"):
            assert f'data-goto="{labels[k]}"' in h_
    assert "TITAN" in full and "+₹1,400" in full and "Coach" in full and "HDFCBANK" in full and "Bengaluru" in full
    assert "$" not in full and "\n" not in full           # no LaTeX markers or line breaks for Streamlit's markdown


def _choice_frame(days=30, per_day=4, seed=3, **means):
    """Trades over `days` sessions, one column of R per option, each option with its own mean R."""
    rng = np.random.default_rng(seed)
    n = days * per_day
    T = pd.DataFrame({"day": np.repeat(pd.bdate_range("2026-10-01", periods=days).date, per_day)})
    for col, mu in means.items():
        T[col] = mu + rng.normal(0, 0.3, n)
    return T


def test_exit_and_trader_are_no_longer_scored_against_their_own_setting():
    # 22 Dec 2026: Exit and Trader sat at 50 for good because each was compared with the very setting it had chosen
    # (fixed exit vs fixed exit, holding vs holding). They are now compared with the typical (median) option.
    T = _choice_frame(r_fixed=0.20, r_trail=-0.10, r_time=-0.20)
    cur, pick, avg, ok, share = ag._wf_choice(T, ["r_fixed", "r_trail", "r_time"], "r_fixed")
    ev, eff = ag._choice_evidence(cur, pick, avg, ok)
    assert ev["score"] > 75 and eff > 0.2 and share > 0.9


def test_choice_score_is_50_when_options_are_the_same():
    T = _choice_frame(a=0.0)
    T["b"] = T["a"]
    T["c"] = T["a"]
    ev, eff = ag._choice_evidence(*ag._wf_choice(T, ["a", "b", "c"], "a")[:4])
    assert ev["score"] == 50 and abs(eff) < 1e-12


def test_choice_score_is_low_when_the_traded_setting_is_worse_than_average():
    # its own picks would be good, but the setting actually traded is the worst option: the weaker result counts
    T = _choice_frame(w_0=0.30, w_15=0.0, w_30=-0.30)
    ev, eff = ag._choice_evidence(*ag._wf_choice(T, ["w_0", "w_15", "w_30"], "w_30")[:4])
    assert ev["score"] < 25 and eff < 0


def test_choice_picks_never_peek_at_the_day_they_trade():
    # option b wins only on the last day; the pick for that day must still be a, the winner on earlier days
    T = _choice_frame(days=12, a=0.2, b=0.0)
    last = T.day == T.day.max()
    T.loc[last, "b"] = 5.0
    cur, pick, avg, ok, share = ag._wf_choice(T, ["a", "b"], "b")
    assert (pick[last.values] == T.loc[last, "a"].values).all()
    assert not ok[:5 * 4].any() and ok[-4:].all()          # the first 5 sessions are history only


def test_scorecard_exit_and_trader_compare_with_typical_option():
    import cheetah_engine as ce
    data = ce.demo_intraday(days=45)
    rows, corr = ag.replay(data, ag.fetch_index(True, data), ag.engine_args(ag.merged({})))
    sc = ag.scorecard(rows, ag.merged({}), None, corr)
    for name in ("Exit", "Trader"):
        a = sc["agents"][name]
        assert a["score"] is not None and a["z"] != 0.0, name
        assert "typical" in a["vs"] and "typical" in a["effect_label"], name
        assert np.isnan(a["rs_month"]), name           # a gain over a typical option is not rupees earned
    assert "vs fixed" not in sc["agents"]["Exit"]["effect_label"]


def test_one_very_bad_option_does_not_make_an_ordinary_choice_look_good():
    # review: against a plain average, keeping the default scored high just because one option was terrible
    # options are scored on the same trades, so their results move together; one is far worse than the rest
    rng = np.random.default_rng(5)
    T = _choice_frame(a=0.05)
    for c in "bcd":
        T[c] = T["a"] + rng.normal(0, 0.02, len(T))
    T["e"] = T["a"] - 3.0
    ev, eff = ag._choice_evidence(*ag._wf_choice(T, list("abcde"), "a")[:4])
    assert ev["score"] == 50 and abs(eff) < ag.CHOICE_MIN_R


def test_choice_score_skips_trades_with_a_missing_result():
    T = _choice_frame(a=0.2, b=0.0)
    T.loc[T.index[-1], "b"] = np.nan
    cur, pick, mid, ok, share = ag._wf_choice(T, ["a", "b"], "a")
    ev, eff = ag._choice_evidence(cur, pick, mid, ok)
    assert not ok[-1] and ev["score"] is not None and np.isfinite(eff)


def test_switch_back_warning_never_sits_under_a_high_score():
    ev = ag.evidence(3.0, 100)
    assert ag._cap_at(ev, -1.5)["score"] < 50


# ---------------------------------------------------------------- per-trade exits (22 Dec 2026)
def _exit_rows(days=40, per_day=6, signal=0.5, seed=3):
    """Replay-shaped rows. With signal > 0 the trailing exit adds `signal` R on trades with a positive gap and
    loses it on the others; the other policies trail the fixed exit. With signal = 0 nothing tells them apart."""
    rng = np.random.default_rng(seed)
    out = []
    for k, d in enumerate(pd.bdate_range("2026-09-01", periods=days).date):
        for j in range(per_day):
            gap = float(rng.choice([-1.0, 1.0]))
            base = float(rng.normal(0.1, 0.8))
            r = {"fixed": base, "breakeven": base - 0.15, "partial": base - 0.2, "time": base - 0.1,
                 "trail": base + (signal * gap if signal else float(rng.normal(0, 0.3)))}
            ts = pd.Timestamp(f"{d} 10:{j:02d}")
            pw = {f"{p}|{w}": [round(v, 4), ts.isoformat()] for p, v in r.items() for w in ag.WINDOWS}
            x = {f: float(rng.normal()) for f in ag.ml.FEATURES}
            x["gap"] = gap
            out.append(dict(key=f"{d}|S{j}|ORB|L", ts=ts, day=d, source="backtest", symbol=f"S{j}", setup="ORB", side=1,
                            entry=100.0, stop=99.0, target=102.0, exit=100.0, r=r["fixed"], status="stop",
                            features={"_x": x, "_pw": pw, "_exits": {p: pw[f"{p}|0"] for p in r}}))
    return out


def test_per_trade_exit_learns_which_exit_fits_each_trade():
    xp_ = ag.fit_exit_picker(_exit_rows(), ag.merged({}))
    t = xp_["test"]
    assert xp_["live"] and t["gain"] > 0.2 and t["z"] >= 1, t["why"]
    assert xp_["picker"].pick({"gap": 1.0})[0] == "trail"
    assert xp_["picker"].pick({"gap": -1.0})[0] == "fixed"          # below the margin it keeps the single exit


def test_per_trade_exit_stays_off_when_it_cannot_beat_the_single_exit():
    xp_ = ag.fit_exit_picker(_exit_rows(signal=0.0), ag.merged({}))
    assert not xp_["live"] and "didn't clearly beat" in xp_["why"]


def test_per_trade_exit_needs_enough_unseen_trades():
    xp_ = ag.fit_exit_picker(_exit_rows(days=14), ag.merged({}))
    assert not xp_["live"] and "needs" in xp_["why"]


def test_per_trade_exit_never_peeks_at_the_day_it_chooses_for():
    import exitpick as xpk
    rows = _exit_rows()
    df, _, _ = ag._prep(rows, ag.merged({}))
    pols = list(ag.EXIT_POLICIES)
    X = ag.ml.matrix([f["_x"] for f in df.features])
    R = df[["r_" + p for p in pols]].to_numpy(float)
    a = xpk.walk_forward(X, R, df.day.values, pols, "fixed")
    last = (df.day == df.day.max()).values
    R2 = R.copy()
    R2[last, pols.index("breakeven")] += 50.0                 # a huge result on the last day only
    b = xpk.walk_forward(X, R2, df.day.values, pols, "fixed")
    assert (a[last] == b[last]).all()
    first = (df.day < sorted(df.day.unique())[10]).values
    assert all(v is None for v in a[first])                   # the first 10 sessions are history only


def test_scorecard_trades_per_trade_picks_only_when_live_and_switched_on():
    import cheetah_engine as ce
    data = ce.demo_intraday(days=45)
    rows, corr = ag.replay(data, ag.fetch_index(True, data), ag.engine_args(ag.merged({})))
    on = ag.scorecard(rows, ag.merged({}), None, corr)
    off = ag.scorecard(rows, ag.merged({"exit_per_trade": False}), None, corr)
    em = on["exit_model"]
    assert em is not None and on["agents"]["Exit"]["per_trade_live"] == em["live"]
    assert not off["agents"]["Exit"]["per_trade_live"] and "Per-trade" in off["agents"]["Exit"]["detail"]
    if not em["live"]:                                         # not proven: the system trades the single exit
        assert on["system"] == off["system"]


def test_modules_imported_by_agents_are_reloaded_too():
    # exitpick is imported by agents.py, not app.py: a stale copy after a redeploy would run new agents on old picks
    src = open(os.path.join(HERE, "..", "app.py"), encoding="utf-8").read()
    listed = re.findall(r'"(\w+)"', re.search(r"for name in \(([^)]*)\)", src).group(1))
    ag_src = open(os.path.join(HERE, "..", "agents.py"), encoding="utf-8").read()
    local = {f[:-3] for f in os.listdir(os.path.join(HERE, "..")) if f.endswith(".py")}
    for m in (set(re.findall(r"^import (\w+)", ag_src, re.M)) & local):
        assert m in listed and listed.index(m) < listed.index("agents"), m


def _curve_sc(day_r):
    """A minimal scorecard whose system curve gives these R per session."""
    days = sorted(day_r)
    ts = pd.to_datetime(days) + pd.Timedelta(hours=10)
    return {"curves": pd.DataFrame({"ts": ts, "With agents (active config)": np.cumsum([day_r[d] for d in days])})}


def test_requested_trials_cover_the_three_fixes_and_stop_once_live():
    # 22 Dec 2026: the reviewer asked to paper-test a minimum stop, the Coach acting on trades, and skipping
    # risk-off / volatile markets
    P = ag.requested_trials(ag.merged({}))
    changes = [p["change"] for p in P]
    assert {"min_stop_pct": 0.5} in changes and {"coach_filter": True, "edge_sizing": True} in changes
    mood = next(c for c in changes if "mults" in c)
    assert mood["mults"] == {"Risk-off": 0.0, "Volatile": 0.0}
    import loop as lp
    live = ag.merged({"mults": dict(ag.DEFAULT_MULTS, Choppy=0.5)})
    after = ag.merged(lp.apply_change(live, mood))       # the other moods keep their live multipliers
    assert after["mults"]["Choppy"] == 0.5 and after["mults"]["Risk-off"] == 0 and after["mults"]["Risk-on"] == 1.0
    assert all(p["shadow"] and p["id"].startswith("Requested:") for p in P)
    done = ag.merged({"min_stop_pct": 0.5, "coach_filter": True, "edge_sizing": True, "exit_policy": "breakeven",
                      "mults": dict(ag.DEFAULT_MULTS, **{"Risk-off": 0.0, "Volatile": 0.0})})
    assert ag.requested_trials(done) == []


def test_breakeven_exit_is_a_requested_trial_until_it_is_the_live_exit():
    # 22 Dec 2026: the reviewer asked to paper-test moving the stop to entry at +1R beside the Coach filter trial
    P = ag.requested_trials(ag.merged({}))
    be = [p for p in P if p["change"] == {"exit_policy": "breakeven"}]
    assert len(be) == 1 and be[0]["shadow"] and be[0]["id"].startswith("Requested:")
    assert {"coach_filter": True, "edge_sizing": True} in [p["change"] for p in P]     # runs beside the Coach trial
    assert all("exit_policy" not in p["change"] for p in ag.requested_trials(ag.merged({"exit_policy": "breakeven"})))
    assert any(p["change"] == {"exit_policy": "breakeven"}             # another single exit is still compared
               for p in ag.requested_trials(ag.merged({"exit_policy": "trail"})))


def test_breakeven_trial_is_scored_on_breakeven_results_and_paper_traded_even_if_history_disagrees():
    import loop as lp
    rows = _exit_rows(signal=0.0)                       # here breakeven makes 0.15R a trade less than the fixed exit
    score = lambda prm: ag.scorecard(rows, ag.merged({**prm, "exit_per_trade": False}))
    fixed, be = score({}), score({"exit_policy": "breakeven"})
    assert be["system"]["exp"] < fixed["system"]["exp"] - 0.1
    props = [p for p in ag.requested_trials(ag.merged({})) if p["change"] == {"exit_policy": "breakeven"}]
    done = max(lp.daily_r(fixed).index)
    S, _ = lp.step(None, props, fixed, score, {"version": 1, "active": {}}, done, done)
    t = S["trials"][props[0]["id"]]
    assert t["gate_ok"] is False and t["status"] == "shadow" and "paper-traded anyway" in t["gate"]["reason"]
    assert t["change"] == {"exit_policy": "breakeven"}  # nothing in the live settings changes until a reviewer approves


def test_one_trial_per_change_and_the_requested_one_wins():
    import loop as lp
    req = dict(id='Requested:{"exit_policy": "breakeven"}', agent="Reviewer", change={"exit_policy": "breakeven"}, shadow=True)
    dup = dict(id='Exit:{"exit_policy": "breakeven"}', agent="Exit", change={"exit_policy": "breakeven"})
    other = dict(id="Coach:x", agent="Coach", change={"coach_filter": True})
    assert lp.unique_changes([req, dup, other]) == [req, other]
    assert lp.unique_changes([]) == []


def test_requested_trial_is_paper_traded_even_if_the_history_check_fails():
    import loop as lp
    days = [str(d.date()) for d in pd.bdate_range("2026-10-01", periods=30)]
    champ = _curve_sc({d: 0.1 for d in days})
    worse = _curve_sc({d: 0.0 for d in days})
    props = [dict(id="Requested:x", title="asked for", change={"x": 1}, shadow=True),
             dict(id="Agent:y", title="found by an agent", change={"y": 1})]
    S, changed = lp.step(None, props, champ, lambda prm: worse, {"version": 1, "active": {}}, days[-1], days[-1])
    assert changed
    assert S["trials"]["Requested:x"]["status"] == "shadow"
    assert "paper-traded anyway" in S["trials"]["Requested:x"]["gate"]["reason"]
    assert S["trials"]["Agent:y"]["status"] == "retired"
    assert lp.maturity(S)["passed_gate"] == 0             # paper-traded on request is not a pass


def test_requested_trials_do_not_take_the_agents_shadow_slots_or_come_back_forced():
    import loop as lp
    days = [str(d.date()) for d in pd.bdate_range("2026-10-01", periods=30)]
    champ = _curve_sc({d: 0.0 for d in days})
    better = _curve_sc({d: 0.1 for d in days})
    worse = _curve_sc({d: -0.1 for d in days})
    props = [dict(id=f"Requested:{i}", title=f"asked {i}", change={"r": i}, shadow=True) for i in range(3)]
    props += [dict(id=f"Agent:{i}", title=f"idea {i}", change={"a": i}) for i in range(lp.MAX_SHADOWS)]
    score = lambda prm: better if "a" in prm else worse
    S, _ = lp.step(None, props, champ, score, {"version": 1, "active": {}}, days[-1], days[-1])
    st = {k: t["status"] for k, t in S["trials"].items()}
    assert all(st[f"Agent:{i}"] == "shadow" for i in range(lp.MAX_SHADOWS)), st
    assert all(st[f"Requested:{i}"] == "shadow" for i in range(3)), st
    # after a failed shadow run and the cooldown, a requested trial goes through the normal history check
    t = S["trials"]["Requested:0"]
    t.update(status="retired", until="2000-01-01")
    S["last_day"] = None
    S, _ = lp.step(S, props[:1], champ, score, {"version": 1, "active": {}}, days[-1], days[-1])
    assert S["trials"]["Requested:0"]["status"] == "retired"


def test_export_nifty_uses_yahoo_where_it_can_and_scaled_proxy_before():
    # 22 Dec 2026: the study export can now reach back a year on INDstocks, but Yahoo's Nifty 5-min bars stop at
    # ~59 sessions, so earlier days use NIFTYBEES bars scaled to that day's Nifty close
    import stocklab_export as ex
    t1 = pd.date_range("2026-06-01 09:15", periods=3, freq="5min")
    t2 = pd.date_range("2026-06-02 09:15", periods=3, freq="5min")
    proxy = pd.DataFrame({"Open": [250, 251, 252, 260, 261, 262.0], "High": 0, "Low": 0, "Close": [250, 251, 250, 260, 262, 261.0],
                          "Volume": 1}, index=t1.append(t2))
    proxy[["High", "Low"]] = proxy[["Close", "Close"]].values
    yahoo = pd.DataFrame({"Open": 26000.0, "High": 26010.0, "Low": 25990.0, "Close": 26005.0, "Volume": 0.0}, index=t2)
    daily = pd.Series([25000.0, 26005.0], index=pd.to_datetime(["2026-06-01", "2026-06-02"]))
    out = ex.nifty_intraday(yahoo, proxy, daily)
    d1 = out[out.index.date == t1[0].date()]
    assert abs(d1.Close.iloc[-1] - 25000.0) < 1e-6 and abs(d1.Close.iloc[0] - 25000.0) < 1e-6
    assert (out[out.index.date == t2[0].date()].Close == 26005.0).all()     # Yahoo's real bars win


def test_loop_gate_compares_only_sessions_both_histories_cover():
    # 22 Dec 2026: the live settings now remember a year of sessions, while a trial under a new engine starts with
    # ~59 fresh sessions; the days before it must not count as 0R for the trial
    import loop as lp
    days = [str(d.date()) for d in pd.bdate_range("2026-01-01", periods=120)]
    champ = pd.Series(0.0, index=days)
    chall = pd.Series(0.1, index=days[-40:])
    assert not lp.gate(champ, chall, days[-1])[0]                      # whole year: trial looks worse
    ok, g = lp.gate(champ, chall, days[-1], start=days[-40])           # only what both cover
    assert ok, g
    # a trial that simply sits out early sessions keeps them: coverage comes from the history, not from trades
    sc = {"period": (days[0], days[-1])}
    assert lp.covers_from(sc) == days[0] and lp.covers_from(None) == ""


def test_backfill_files_rows_under_the_apps_engine_ids_and_dry_run_writes_nothing():
    import stocklab_backfill as bf
    import learning as ln
    from store import Store
    import tempfile
    st_ = Store(path=os.path.join(tempfile.mkdtemp(), "t.db"))
    dry = bf.Chunked(st_, dry=True)
    assert dry.memory_upsert("sig", "e", [dict(key="k", day="2026-01-02", data={})]) and dry.wrote == 0
    wet = bf.Chunked(st_, dry=False)
    rows = [dict(key=f"k{i}", day="2026-01-02", data={"x": i}) for i in range(bf.CHUNK + 5)]
    assert wet.memory_upsert("sig", "e", rows) and wet.wrote == len(rows)
    assert len(st_.memory_list("sig", "e", days=10000)) == len(rows)
    sa = ag.study_args(ag.merged({}))
    assert ag.study_key(sa).startswith(str(ag.CACHE_VERSION))


# ------------------------------------------------------------------ 22 Dec 2026: desk phase 1 (proof, kill switch, vetoes)
def test_proof_ladder_research_paper_live():
    import research as rs
    # too few unseen-day trades → Research
    assert rs.proof(30, 6.0, 30.0, 1.5, 7)[0] == "research"
    # 200 trades at +0.30R (sd ≈ 0.5), costs 0.05R → Live
    n, m, sd, c = 200, 0.30, 0.5, 0.05
    st_, why, ps = rs.proof(n, n * m, n * (sd ** 2 + m ** 2), n * c, 7)
    assert st_ == "live" and not why and ps["dsr"] > rs.PROOF_DSR, (st_, why, ps)
    # a thin edge (+0.03R, sd 1R) is not likely real once 7 specialists are compared → Paper
    m, sd = 0.03, 1.0
    st_, why, ps = rs.proof(n, n * m, n * (sd ** 2 + m ** 2), n * c, 7)
    assert st_ == "paper" and any("likely to be real" in w for w in why), why
    # a solid record that earns under twice its costs before costs → Paper (INDstocks year: +0.02R vs 0.08R)
    m, sd, c = 0.10, 0.3, 0.20
    st_, why, ps = rs.proof(n, n * m, n * (sd ** 2 + m ** 2), n * c, 7)
    assert st_ == "paper" and any("before costs" in w for w in why), why


def test_deflated_sharpe_is_stricter_with_more_specialists_and_kinder_with_more_trades():
    import research as rs
    assert rs.deflated_sharpe(0.1, 300, 1) > rs.deflated_sharpe(0.1, 300, 7) > rs.deflated_sharpe(0.1, 300, 50)
    assert rs.deflated_sharpe(0.1, 1000, 7) > rs.deflated_sharpe(0.1, 100, 7)
    assert rs.deflated_sharpe(0.0, 500, 7) < 0.5


def test_kill_switch_trips_on_losing_run_or_deep_drop_only():
    import research as rs
    assert rs.kill_check([0.2] * 80) is None
    assert "last 60 trades" in rs.kill_check([0.5] * 20 + [-0.1] * 60)
    assert "below its best point" in rs.kill_check([1.0] * 10 + [-1.0] * 9)
    assert rs.kill_check([1.0] * 10 + [-1.0] * 7) is None


def test_panel_arms_only_specialists_that_passed_the_proof():
    import research as rs
    raw = _raw({"rs": 0.5, "orb": 0.0}, days=60, syms=("HDFCBANK", "ICICIBANK", "RELIANCE", "INFY", "TCS"))
    rng = np.random.default_rng(3)
    m = raw.fam == "orb"
    noise = pd.Series(rng.normal(0, 1.0, m.sum()), index=raw.index[m])
    noise = noise - noise.groupby(raw.side[m]).transform("mean") + 0.02   # thin edge, noisy: must stay on paper
    for c in [f"r{x:g}" for x in rs.RRS]:
        raw.loc[m, c] = noise
    on = rs.panel(raw, focus_n=10, cap=3, arm_z=0.0)
    lad = dict(zip(on["specialists"].fam, on["specialists"].ladder))
    assert lad["rs"] == "live" and lad["orb"] in ("paper", "research"), lad
    assert {a["fam"] for a in on["armed"]} == {"rs"}, on["armed"]
    assert on["proof_on"] and on["n_live"] == 1
    # the classic engine is judged by the same proof
    assert on["base"]["ladder"] in ("research", "paper", "live")


def test_kill_switch_latches_until_admin_resets_it():
    import research as rs
    syms = ("HDFCBANK", "ICICIBANK", "RELIANCE", "INFY", "TCS")
    raw = _raw({"rs": 0.6}, days=70, syms=syms, seed=2)
    days = sorted(raw.day.unique())
    late = raw.day.isin(days[-10:])
    for c in [f"r{x:g}" for x in rs.RRS]:
        raw.loc[late, c] = -1.0                                   # the edge vanishes: every trade a full loss
    res = rs.panel(raw, focus_n=10, cap=3, arm_z=0.0)
    assert "rs" in res["killed"]["race"], res["killed"]
    assert not res["armed"]                                       # killed → not armed, whatever its record says
    again = rs.panel(raw, focus_n=10, cap=3, arm_z=0.0, resets={"rs": "2099-01-01"})
    assert "rs" not in again["killed"]["race"]                    # the admin switched it back on today


def test_vetoes_block_risk_off_and_sentinel_high_until_released():
    cfg = ag.merged({})
    assert cfg["vetoes"] is True
    t = pd.Timestamp("2026-12-01 10:00")
    c = dict(symbol="INFY", side=1, setup="ORB", t=t, exp_r=None, value_x=1.0)
    v, m, why = ag.risk_check(dict(c, mood="Risk-off"), [], cfg, {})
    assert v == "BLOCK" and "Risk veto" in why[0]
    v, m, why = ag.risk_check(dict(c, mood="Volatile"), [], cfg, {})
    assert v == "BLOCK"
    v, m, why = ag.risk_check(dict(c, sentinel="HIGH"), [], cfg, {})
    assert v == "BLOCK" and "Sentinel veto" in why[0]
    assert ag.risk_check(dict(c, mood="Risk-on"), [], cfg, {})[0] == "ALLOW"
    assert ag.risk_check(dict(c, mood="Risk-off"), [], dict(cfg, veto_released=["Risk-off"]), {})[0] == "ALLOW"
    assert ag.risk_check(dict(c, mood="Risk-off", sentinel="HIGH"), [], dict(cfg, vetoes=False), {})[0] == "ALLOW"
    # a veto never adds size: whatever it does not block keeps the size the other rules gave it
    assert ag.risk_check(dict(c, mood="Choppy"), [], cfg, {})[1] <= 1.0


def test_veto_audit_releases_a_veto_whose_blocked_trades_did_not_lose():
    def row(i, mood, r):
        ex = {p: [r, "2026-12-01T11:00:00"] for p in ag.EXIT_POLICIES}
        return dict(key=f"k{i}", day=f"2026-11-{1 + i % 28:02d}", ts="2026-12-01T10:00:00", symbol="INFY", setup="ORB",
                    side=1, entry=100.0, stop=99.0, r=r, features=dict(mood=mood, _exits=ex))
    rows = [row(i, "Risk-off", -0.5) for i in range(25)] + [row(100 + i, "Volatile", 0.3) for i in range(25)]
    rows += [row(200 + i, "Risk-on", 0.1) for i in range(10)]
    out = ag.veto_audit(rows, ag.merged({}))
    assert out["checks"]["Risk-off"]["keep"] and "Volatile" in out["released"]
    assert out["checks"]["Sentinel"]["keep"]                      # nothing to judge it on yet → kept
    paper = pd.DataFrame({"data": [dict(status="SKIPPED", skip_reason="Sentinel veto: news risk rated HIGH", r=0.4)] * 20})
    assert "Sentinel" in ag.veto_audit(rows, ag.merged({}), paper)["released"]


# ============================================================================ Intraday / Swing switch (22 Dec 2026)
def test_swing_trade_fills_next_open_and_a_gap_below_the_stop_fills_at_the_open():
    import swing_proof as sp
    o = np.array([100, 101, 95, 96.0]); h = np.array([101, 102, 96, 97.0]); l_ = np.array([99, 100, 94, 95.0])
    c = np.array([100, 101.5, 95, 96.0])
    entry, risk, px, j, why, cost = sp.simulate(o, h, l_, c, 0, 98.0, 2.0, 10, cost_pct=0.35)
    assert entry == 101 and j == 2 and why == "gap" and px == 95.0          # stop 98, opened at 95: the gap is lost
    assert abs(cost - 0.35 / 100 * 101 / 3) < 1e-9
    assert sp.simulate(np.array([100, 97.0]), np.array([101, 98.0]), np.array([99, 96.0]), np.array([100, 97.0]),
                       0, 98.0, 2.0, 10) is None                            # opened below the plan's stop: not entered


def test_swing_trade_counts_the_stop_when_one_day_touches_both():
    import swing_proof as sp
    o = np.array([100, 100, 100.0]); h = np.array([100, 100.5, 110.0]); l_ = np.array([100, 99.5, 90.0])
    c = np.array([100, 100, 100.0])
    t = sp.simulate(o, h, l_, c, 0, 98.0, 2.0, 10)
    assert t[4] == "stop" and t[2] == 98.0


def test_swing_prices_are_adjusted_for_a_split_from_nse_prev_close():
    import swing_proof as sp
    n = sp.WARMUP + 30
    days = pd.bdate_range("2024-01-01", periods=n)
    close = np.r_[np.full(n // 2, 200.0), np.full(n - n // 2, 100.0)]          # 1:2 split halfway
    prev = np.r_[np.nan, close[:-1]]
    prev[n // 2] = 100.0                                                       # NSE's adjusted base price on the ex-date
    d = pd.DataFrame(dict(date=days.strftime("%Y-%m-%d"), symbol="X", open=close, high=close, low=close, close=close,
                          prev_close=prev, volume=1000.0))
    g = sp.adjust(d)["X"]
    assert np.allclose(g.Close.values, 100.0) and np.isclose(g.Volume.iloc[0], 2000.0)


def test_swing_results_risk_is_judged_on_the_planned_hold_not_the_actual_one():
    # 22 Dec 2026: flagging results only when a trade was still open on results day counted only the trades that had
    # survived until then, which made holding through results look +0.5R better than it was
    import swing_proof as sp
    n = sp.WARMUP + 40
    days = pd.bdate_range("2024-01-01", periods=n)
    c = np.full(n, 100.0); c[sp.WARMUP] = 99.0
    g = pd.DataFrame(dict(Open=c, High=c + 0.2, Low=c - 0.2, Close=c, Volume=1e6), index=days)
    g.iloc[sp.WARMUP + 2, g.columns.get_loc("Low")] = 80.0                     # stopped out on day 2
    res = pd.DataFrame([dict(symbol="X", date=str(days[sp.WARMUP + 6].date()), results=True)])
    grid = {"rsi2": [dict(exit="fixed", hold=10, rr=2.0, mkt="any")]}
    sig = np.zeros(n, bool); sig[sp.WARMUP] = True
    import swing as sw
    orig = sp.signals

    def fake(g_, f, sym, mkt, ranks=None, res_dates=None):
        s_, st_, ex, mk = orig(g_, f, sym, mkt, ranks, res_dates)
        s_["rsi2"] = sig
        return s_, {k: np.full(n, 95.0) for k in s_}, ex, mk
    sp.signals = fake
    try:
        T = sp.replay({"X": g}, None, res, setups=["rsi2"], grid=grid)
    finally:
        sp.signals = orig
    assert len(T) == 1 and T.why.iloc[0] in ("stop", "gap") and bool(T.results_in_hold.iloc[0])


def test_swing_walk_forward_chooses_only_from_trades_closed_before_the_quarter():
    import swing_proof as sp
    ses = pd.bdate_range("2023-01-02", periods=sp.WARMUP + 8 * sp.QUARTER)
    rows = []
    for i in range(sp.WARMUP, len(ses) - 3, 2):
        late = i >= sp.WARMUP + 6 * sp.QUARTER
        rows.append(dict(setup="pullback", variant="A", day=ses[i], exit_day=ses[i + 2], r=0.1 if not late else -1.0,
                         gross=0.2, cost=0.1, days=2, why="time", results_in_hold=False))
        rows.append(dict(setup="pullback", variant="B", day=ses[i], exit_day=ses[i + 2], r=-0.2 if not late else 2.0,
                         gross=0.0, cost=0.1, days=2, why="time", results_in_hold=False))
    oos, picks = sp.walk_forward(pd.DataFrame(rows), ses)
    q6 = ses[sp.WARMUP + 6 * sp.QUARTER]
    assert (picks[picks.quarter <= q6].variant == "A").all()                   # B's future was never peeked at
    assert oos.day.min() >= ses[sp.WARMUP + sp.TRAIN_Q * sp.QUARTER]


def test_swing_mode_has_its_own_tabs_and_intraday_tabs_are_unchanged():
    import access as ax
    assert [k for k, _ in ax.visible_tabs(False)] == ["home", "i", "t", "g", "s", "gold", "pc"]
    assert [k for k, _ in ax.visible_tabs(False, "swing")] == ["home", "sw_desk", "sw_log", "sw_agents", "gold", "pc"]
    assert [k for k, _ in ax.visible_tabs(True, "swing")] == ["sw_desk", "sw_log", "sw_agents", "gold", "pc", "sw_lab", "a"]
    assert dict(ax.visible_tabs(True))["i"] == "⚡ Intraday"


def _swing_desk_case(status="paper", approved=(), n=12):
    import swing_proof as sp
    import swing_mode as smode
    import swing as sw
    days = pd.bdate_range("2025-01-01", periods=260)
    nifty = pd.DataFrame(dict(Close=np.linspace(100, 130, 260)), index=days)
    data = {sw.BENCH: nifty}
    picks = pd.DataFrame([dict(symbol=f"S{i}", setup="rsi2", name="RSI-2 dip", close=100.0, stop=95.0, stop_pct=-0.05,
                               atr=2.5, status=status) for i in range(n)])
    lad = pd.DataFrame([dict(setup="rsi2", name="RSI-2 dip", n=80, net=0.2, gross=0.3, cost=0.07, win=0.5, dsr=0.95,
                             days=5, status=status, why=""), dict(setup="all", name="All", n=80, net=0.2, gross=0.3,
                                                                  cost=0.07, win=0.5, dsr=0.95, days=5, status=status, why="")])
    study = dict(ladder=lad, picks=pd.DataFrame([dict(setup="rsi2", quarter=days[-1], variant="fixed/10/2/any",
                                                      train_lcb=0.1, train_n=40)]), oos=pd.DataFrame())
    orig = sp.current_picks
    sp.current_picks = lambda *a, **k: picks
    try:
        return smode.desk(study, data, None, 200000.0, 0.5, approved)
    finally:
        sp.current_picks = orig


def test_swing_desk_gives_recommendations_only_for_passed_and_approved_setups():
    assert set(_swing_desk_case("paper")["picks"].action) <= {"Practice", "No room"}
    assert "Recommendation" not in set(_swing_desk_case("live")["picks"].action)            # passed, not approved
    assert "Recommendation" in set(_swing_desk_case("live", approved=("rsi2",))["picks"].action)


def test_swing_risk_agent_caps_positions_and_total_risk():
    import swing_mode as smode
    D = _swing_desk_case("paper", n=12)
    P = D["picks"]
    taken = P[~P.portfolio_full & ~P.vetoes.map(bool)]
    assert len(taken) <= smode.MAX_POS and D["heat"] <= 200000.0 * smode.HEAT_PCT / 100 + 1e-6
    assert len(taken) < len(P) and (P.qty * 100.0 <= 200000.0 * smode.MAX_FRAC).all()


def test_swing_dashboard_has_a_card_per_swing_tab():
    import access as ax
    import swing_mode as smode
    labels = dict(ax.visible_tabs(False, "swing"))
    D = _swing_desk_case("paper", n=3)
    col = lambda v, t: t  # noqa: E731
    tiles = smode.dashboard_tiles(D, dict(ladder=None), pd.DataFrame(), labels, ax._tile, col, str)
    tiles.append(ax.gold_tile(None, labels, col))
    tiles.append(ax.proof_tile(None, labels, col))
    h_ = ax.dash_wrap(tiles)
    assert h_.count('class="tile"') == 5 and all(f'data-goto="{labels[k]}"' in h_ for k in ("sw_desk", "sw_log", "sw_agents", "gold", "pc"))
    assert "\n" not in h_


# ------------------------------------------------------------------ Proof cards, options lab, basket, conflicts (26 Dec 2026)
def test_option_charges_follow_the_india_cost_model():
    import validation as vd
    # ₹10,000 premium sold, ₹4,000 bought, 2 orders, nothing exercised
    c = vd.option_costs(4000, 10000, 2)
    brk, exch = 40.0, vd.EXCH_OPT * 14000
    want = brk + vd.STT_OPT_SELL * 10000 + exch + vd.GST * (brk + exch) + vd.SEBI_FEE * 14000 + vd.STAMP_OPT_BUY * 4000
    assert abs(c - want) < 1e-9
    assert vd.option_costs(4000, 0, 1) < vd.option_costs(0, 4000, 1)          # STT is charged on the sell side


def test_iron_condor_worst_case_is_the_wing_less_the_credit():
    import options_lab as ol
    legs = [("PE", 23800.0, -1), ("PE", 23600.0, 1), ("CE", 24200.0, -1), ("CE", 24400.0, 1)]
    prices = [60.0, 30.0, 55.0, 25.0]                               # credit 60 points
    assert abs(ol.worst_case(legs, prices) - (200 - 60)) < 1e-9
    assert abs(ol.payoff(legs, prices, 24000) - 60) < 1e-9
    assert ol.breakevens(legs, prices) == [23740, 24260]


def test_options_walk_forward_only_uses_trades_that_already_expired():
    import options_lab as ol
    rng = np.random.default_rng(5)
    days = pd.bdate_range("2025-01-06", periods=60, freq="W-MON")
    rows = [dict(variant=v, day=d, expiry=d + pd.Timedelta(days=8), r=float(rng.normal(0.2 if v == "a" else 0.0, 0.5)))
            for d in days for v in ("a", "b")]
    T = pd.DataFrame(rows)
    D1 = ol.walk_forward(T)
    T2 = T.copy()
    late = T2.day > days[40]
    T2.loc[late & (T2.variant == "b"), "r"] = 5.0                   # a future that makes "b" look great
    D2 = ol.walk_forward(T2)
    early1 = D1[D1.day <= days[40]].variant.tolist()
    early2 = D2[D2.day <= days[40]].variant.tolist()
    assert early1 == early2 and len(early1) > 0


def test_options_study_runs_on_a_black_scholes_chain():
    import options_lab as ol
    days = pd.bdate_range("2025-01-01", periods=180)
    close = pd.Series(24000 * np.exp(np.cumsum(np.random.default_rng(2).normal(0, 0.008, len(days)))), index=days)
    S = ol.study(ol.demo_chain(close))
    lad = S["ladder"]
    assert S["n_trials"] == len(ol.variants()) and lad.default.sum() == len(ol.KINDS)
    assert {"disposition", "scorecard", "dsr"} <= set(lad.columns)
    T = S["trades"]
    assert (T.day < T.expiry).all() and (T.r >= -1.0001).all()     # never loses more than its stated worst case
    x = ol.latest(ol.demo_chain(close), "condor")
    assert x and x["expiry"] > x["day"] and x["worst_rs"] > 0


def test_basket_ranks_use_no_price_after_the_rebalance_day():
    import basket as bk
    import swing as sw
    _, px, _ = __import__("cheetah_engine").demo_swing(panel=False)
    data = sw.demo_ohlcv(px, n=40)
    C, O, _ = bk.frames(data)
    i = len(C) - 60
    before = bk.picks_at(C, i, "mom_steady", 10, 6)
    C2 = C.copy()
    C2.iloc[i + 1:] = C2.iloc[i + 1:] * np.random.default_rng(1).uniform(0.5, 1.5, C2.iloc[i + 1:].shape)
    assert bk.picks_at(C2, i, "mom_steady", 10, 6) == before and len(before) == 10


def test_basket_charges_the_whole_basket_on_the_first_month_only_changes_after():
    import basket as bk
    import swing as sw
    _, px, _ = __import__("cheetah_engine").demo_swing(panel=False)
    T = bk.backtest(sw.demo_ohlcv(px, n=40), [("mom", 10, 6)])
    assert T.changed.iloc[0] == 10 and (T.changed.iloc[1:] <= 20).all()
    assert (T.cost > 0).all() and abs(T.excess - (T.net - T.bench)).max() < 1e-12
    assert (T.start > T.month).all()                              # bought after the month-end close, not on it


def test_conflicts_flag_opposite_repeated_and_crowded_bets():
    import conflicts as cf
    pos = [dict(book="Intraday", symbol="TCS", side=-1), dict(book="Basket", symbol="TCS", side=1),
           dict(book="Swing", symbol="INFY", side=1), dict(book="Basket", symbol="INFY", side=1),
           dict(book="Basket", symbol="WIPRO", side=1), dict(book="Basket", symbol="SBIN", side=1),
           dict(book="Options lab", symbol="NIFTY", side=-1)]
    f, s = cf.check(pos, {"TCS": "IT", "INFY": "IT", "WIPRO": "IT", "SBIN": "Banks"})
    assert s["conflict"] == 1 and f[0]["level"] == "conflict" and "TCS" in f[0]["title"]
    assert any("INFY" in x["title"] and x["level"] == "warn" for x in f)
    assert any(x["title"].startswith("IT:") for x in f)
    assert any(x["level"] == "info" and "against" in x["title"] for x in f)
    assert cf.check([], {})[1]["positions"] == 0


def test_verdicts_follow_the_auditor_order_and_never_authorise_trading():
    import validation as vd
    import cards as cd
    assert vd.disposition(10, 60, 0.5, "live", [])[0] == "INSUFFICIENT_EVIDENCE"
    assert vd.disposition(80, 60, -0.1, "paper", [])[0] == "ARCHIVE"
    assert vd.disposition(80, 60, 0.1, "paper", [])[0] == "HOLD"
    assert vd.disposition(80, 60, 0.1, "live", [("x", False, "")])[0] == "HOLD"
    assert vd.disposition(80, 60, 0.1, "live", [("x", True, "")])[0] == "SHADOW_REVIEW_CANDIDATE"
    assert vd.disposition(80, 60, 0.1, "live", [], leak_free=False)[0] == "INVALID_BACKTEST"
    c = cd.card("k", "Swing", "Test", "rules", "R", "paper", "", dict(n=3, mean=0.1), [0.5, -1.0, 0.2],
                pd.bdate_range("2026-01-01", periods=3), [0.4, -1.3, -0.2, 0.1], pd.bdate_range("2026-02-01", periods=4),
                ["A", "B", "C", "D"], disposition="HOLD", disp_why="x")
    h_ = cd.html_cards([c])
    assert len(c["losers"]) == 2 and "Every losing practice trade (2)" in h_ and "not authorised to trade" in h_
    assert c["postmortem"]["gap"] == 1 and "\n" not in cd.html_card(c)



def test_scorecard_survives_signals_saved_without_a_price_and_empty_settings():
    # live crash 26 Dec 2026: TypeError in scorecard's sizing line when real history held a signal with no stop
    import cheetah_engine as ce
    data = ce.demo_intraday(days=45)
    rows, corr = ag.replay(data, ag.fetch_index(True, data), ag.engine_args(ag.merged({})))
    bad = [dict(r) for r in rows]
    bad[3]["stop"], bad[7]["entry"], bad[11]["stop"] = None, None, float("nan")
    bad[15]["entry"] = "n/a"
    sc = ag.scorecard(bad, ag.merged({"leverage": None, "risk_pct": None}), None, corr)
    assert sc is not None and sc["agents"]["Coach"] is not None
    ok = ag.scorecard(rows, ag.merged({}), None, corr)
    assert set(sc["agents"]) == set(ok["agents"])
    assert ag._num(None, 5) == 5.0 and ag._num("x", 0.5) == 0.5 and ag._num(float("nan"), 2) == 2.0 and ag._num("3", 1) == 3.0


def test_personal_picks_only_for_a_signed_in_reviewer():
    import access as ax
    assert ax.personal_ok(True, pin_set=True) and ax.personal_ok(True, auth_set=True)
    assert not ax.personal_ok(False, pin_set=True)
    assert not ax.personal_ok(True)                       # nothing set up: everyone is "admin", so nobody sees picks
    assert ax.personal_ok(False, friend=True)             # friend preview PIN unlocks the picks only
    assert ax.pin_matches("4821", "4821") and not ax.pin_matches("4822", "4821")
    assert not ax.pin_matches("", "") and not ax.pin_matches("x", None)
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")).read()
    i = src.index("cd.personal_picks(")
    assert "if _personal:" in src[src.rindex("_personal = ax.personal_ok(", 0, i):i]
    assert 'FRIEND_PIN = _secret("FRIEND_PIN")' in src and "IS_ADMIN = ax.is_admin(" in src
    assert "friend" not in src[src.index("IS_ADMIN = ax.is_admin("):src.index("IS_ADMIN = ax.is_admin(") + 200]
    j = src.index('section("🧩 Options lab at the last close"')
    assert "_personal" in src[src.rindex("if _olat", 0, j):j]


def test_personal_picks_carry_the_label_and_test_status_and_skip_archived():
    import cards as cd
    cards = [dict(key="o_condor", book="Options", disposition="HOLD"),
             dict(key="o_trend_spread", book="Options", disposition="ARCHIVE"),
             dict(key="b_basket", book="Basket", disposition="INSUFFICIENT_EVIDENCE"),
             dict(key="i_gap", book="Intraday", disposition="ARCHIVE")]
    L = dict(name="Iron condor", expiry=pd.Timestamp("2026-12-29"), legs=[("PE", 23800.0, -1), ("PE", 23600.0, 1)],
             prices=[60.0, 30.0], worst_rs=11050.0, best_rs=1950.0, breakevens=[23770])
    olat = {"condor": L, "trend_spread": dict(L, name="Trend spread")}
    bcur = dict(as_of=pd.Timestamp("2026-11-30"), held=["TCS", "INFY"], joins=["SBIN"], leaves=["INFY"])
    top = [dict(symbol="ULTRACEMCO", side=-1, entry=100.0, stop=101.0, target=98.0, time=pd.Timestamp("2026-12-26 09:25"))]
    P = cd.personal_picks(cards, olat, bcur, top)
    assert [p["book"] for p in P] == ["Options", "Basket", "Intraday"]        # archived trend spread left out
    assert P[0]["status"] == "On hold — not proven" and "Sell 1 23800 PE @ 60.0" in P[0]["detail"]
    assert "TCS, INFY" in P[1]["detail"] and "add SBIN" in P[1]["detail"]
    assert P[2]["what"] == "Sell short ULTRACEMCO" and P[2]["disposition"] == "ARCHIVE"
    h_ = cd.html_personal(P)
    assert h_.count(cd.PERSONAL) == 3 and cd.PERSONAL == "Developed for Personal Use, trading is not recommended"
    assert "No picks right now" in cd.html_personal([])


def test_general_visitors_see_no_basket_names_or_conflict_stocks():
    import cards as cd
    import conflicts as cf
    c = cd.card("b_basket", "Basket", "Monthly basket", "rules", "%", "paper", "", dict(n=3, mean=0.1), [], None,
                extra=dict(cum=0.1, cum_bench=0.2, turnover=0.3, held=["TCS", "INFY"], joins=["SBIN"], leaves=[],
                           as_of="2026-11-30"), disposition="HOLD", disp_why="x")
    assert "TCS" in cd.html_card(c)
    h_ = cd.html_card(cd.public(c))
    assert "TCS" not in h_ and "SBIN" not in h_ and "Whole period" in h_
    f, s = cf.check([dict(book="Intraday", symbol="TCS", side=-1), dict(book="Basket", symbol="TCS", side=1)])
    assert "TCS" in cf.html_report(f, s) and "TCS" not in cf.html_report(f, s, names=False)


# ------------------------------------------------------------------ order-flow engine (27 Dec 2026)
def _of_snaps(n=120, sym="TEST", day="2026-12-28", start="09:15:00", every=5, seed=1, bid_push=0.0):
    """Synthetic INDstocks snapshots: a random-walk mid with 5 levels a side; bid_push > 0 tilts the book to bids."""
    rng = np.random.default_rng(seed)
    t0 = pd.Timestamp(f"{day} {start}")
    mid, vol, rows = 1000.0, 0.0, []
    for k in range(n):
        mid += rng.normal(0, 0.05)
        bp1 = round(mid - 0.05, 2)
        vol += float(rng.integers(100, 400))
        r = dict(ts=(t0 + pd.Timedelta(seconds=every * k)).isoformat(), symbol=sym, ltp=round(mid, 2), vol=vol,
                 tbq=5000 * (1 + bid_push), tsq=5000.0)
        for j in range(1, 6):
            r[f"bp{j}"], r[f"ap{j}"] = bp1 - 0.05 * (j - 1), bp1 + 0.1 + 0.05 * (j - 1)
            r[f"bq{j}"], r[f"aq{j}"] = float(rng.integers(50, 150)) * (1 + bid_push), float(rng.integers(50, 150))
        rows.append(r)
    return pd.DataFrame(rows)


def test_orderflow_parses_indstocks_depth_strings():
    import orderflow as of
    q = {"live_price": 788.8, "volume": 3546732,
         "market_depth": {"NSE_3045": {"aggregate": {"total_buy": "5,82,909", "total_sell": "11,01,938"},
                                       "depth": [{"buy": {"quantity": "6.00", "price": "788.95"},
                                                  "sell": {"quantity": "21.00", "price": "789.00"}}] * 5}}}
    r = of.parse_quote("NSE_3045", q)
    assert r["tbq"] == 582909 and r["tsq"] == 1101938 and r["bp1"] == 788.95 and r["aq1"] == 21.0 and r["vol"] == 3546732
    one_sided = {"live_price": 10, "market_depth": {"depth": [{"buy": {"quantity": "5", "price": "10"}, "sell": {}}]}}
    assert of.parse_quote("X", one_sided) is None and of.parse_quote("X", None) is None


def test_orderflow_ofi_signing_absorption_and_pulled_depth():
    import orderflow as of
    base = dict(ts="2026-12-28T09:30:00", symbol="T", ltp=100.0, vol=1000.0, tbq=1000.0, tsq=1000.0)
    for j in range(1, 6):
        base.update({f"bp{j}": 99.95 - 0.05 * (j - 1), f"ap{j}": 100.05 + 0.05 * (j - 1), f"bq{j}": 100.0, f"aq{j}": 100.0})
    a = dict(base, ts="2026-12-28T09:30:05", bq1=180.0)                               # bid queue grows: buying pressure
    b = dict(a, ts="2026-12-28T09:30:10", ltp=99.95, vol=1300.0, bq1=170.0)           # 300 sold into an unmoved bid that refilled
    c = dict(b, ts="2026-12-28T09:30:15", aq1=10.0, aq2=10.0, aq3=10.0)               # asks pulled, nothing bought
    F = of.snapshot_features(pd.DataFrame([base, a, b, c]))
    assert F.ofi.iloc[1] > 0, "a growing bid queue must read as buying pressure"
    assert F.sell_vol.iloc[2] == 300 and F.buy_vol.iloc[2] == 0, "a print below the previous mid is a sell"
    assert F.absorb_bid.iloc[2] == 300, "selling into a bid that holds and refills is absorption"
    assert F.pull_ask.iloc[3] == 270 and F.pull_bid.iloc[3] == 0, "depth gone with no trade against it is pulled"
    assert F.micro_bps.iloc[3] > 0, "a thin ask side tilts the microprice up"


def test_orderflow_bar_features_never_look_ahead():
    import cheetah_engine as ce
    import orderflow as of
    data = ce.demo_intraday(days=3)
    g = next(iter(data.values()))
    g = g[g.index.date == sorted(set(g.index.date))[-1]]
    F1 = of.bar_flow(g, 0.002, 1e6)
    g2 = g.copy()
    g2.iloc[40:, g2.columns.get_loc("Close")] *= 1.05
    g2.iloc[40:, g2.columns.get_loc("Volume")] *= 9
    F2 = of.bar_flow(g2, 0.002, 1e6)
    cols = ["delta", "dnorm", "vpin", "lam", "vwap", "relv", "d6"]
    assert np.allclose(F1[cols].iloc[:40].fillna(-9).to_numpy(), F2[cols].iloc[:40].fillna(-9).to_numpy()), \
        "a feature at a bar changed when later bars changed"
    for fam, side, i0, entry, stop in of.bar_signals(F1):
        assert 0 < i0 < len(F1) and entry == F1.o.iloc[i0], "entries are at the next bar's open"
        assert of.FIRST_ENTRY <= F1.tm.iloc[i0] <= of.LAST_ENTRY
        assert abs(entry - stop) / entry * 100 >= of.MIN_STOP_PCT - 1e-9 and (entry - stop) * side > 0


def test_orderflow_recorder_rows_to_5min_bars_and_depth_study():
    import orderflow as of
    snaps = pd.concat([_of_snaps(n=6 * 60 * 12 // 5 * 5, day=f"2026-12-{d}", seed=d, bid_push=0.5 if d % 2 else 0)
                       for d in (21, 22, 23, 24, 28)])
    M = of.minute_bars(snaps)
    assert {"ofi", "oir5", "micro_bps", "absorb_bid", "pull_ask", "buy_vol"} <= set(M.columns)
    B = of.to_5min(M[pd.to_datetime(M.minute).dt.date == pd.Timestamp("2026-12-28").date()])
    assert B.index[0] == pd.Timestamp("2026-12-28 09:15") and (B.index.minute % 5 == 0).all()
    depth5 = {}
    for (sym, d), g in M.groupby(["symbol", pd.to_datetime(M.minute).dt.date]):
        depth5[(str(d), sym)] = of.to_5min(g)
    ref = of.depth_reference([depth5[k] for k in sorted(depth5)[:2]])
    assert ref and set(ref) >= {"ofi", "oir5", "micro_bps", "spread_bps", "pull"}
    for fam, side, i0, entry, stop in of.depth_signals(depth5[sorted(depth5)[-1]], ref):
        assert fam in of.DEPTH_FAMILIES and side in (1, -1)
    import cheetah_engine as ce
    import agents as ag
    import research as rs
    data = ce.demo_intraday(days=30)
    bars = pd.concat([d_.assign(symbol=s_).rename_axis("ts").reset_index() for s_, d_ in data.items()])
    res = of.compare(bars, rs.raw_signals(data, ag.fetch_index(True, data), 0.1), depth5, warm=1)
    T = res["table"]
    assert set(T.kind) == {"existing", "flow", "existing+flow", "depth"}
    assert res["n_tests"] == len(T), "every row is counted when the result is deflated"
    assert (T[T.n.fillna(0) < 60].status != "live").all(), "nothing passes with fewer than 60 unseen trades"


def test_orderflow_cards_and_picks_stay_personal_use():
    import cards as cd
    js = dict(n_tests=4, notes=dict(depth_days=2), rows=[
        dict(kind="existing", code="orb", name="ORB", n=100, net=-0.07, gross=0.01, cost=0.08, dsr=0.0, status="paper", why="x"),
        dict(kind="flow", code="absorb", name="Absorption reversal", n=80, net=-0.1, gross=0.0, cost=0.1, dsr=0.0,
             status="paper", why="fails"),
        dict(kind="depth", code="book", name="Book pressure", n=3, net=None, gross=None, cost=None, dsr=None,
             status="research", why="3 trades")], curves={"flow:absorb": [-0.5, 0.3, -1.1]})
    C = cd.orderflow(js)
    assert [c["key"] for c in C] == ["f_absorb", "f_book"] and C[0]["disposition"] == "ARCHIVE"
    assert C[1]["disposition"] == "INSUFFICIENT_EVIDENCE"
    T = cd.orderflow_table(js)
    assert len(T) == 3 and "Verdict" in T
    P = cd.personal_picks(C, flow=[dict(symbol="TCS", fam="absorb", name="Absorption reversal", side=1, entry=100.0,
                                        stop=99.0, target=102.0, time=pd.Timestamp("2026-12-28 10:05"),
                                        book=dict(oir1=0.4, agrees=True))])
    assert P[0]["book"] == "Order flow" and "agrees" in P[0]["detail"] and P[0]["status"].startswith("Archived")
    assert cd.html_personal(P).count(cd.PERSONAL) == 1


def test_indstocks_depth_falls_back_to_the_mkt_quote():
    import indstocks as ind

    class C(ind.Client):
        def __init__(self):
            self.calls = []

        def get(self, path, params=None, raw=False):
            self.calls.append(path)
            if path.endswith("/full"):
                return {"data": {"NSE_1": {"live_price": 10, "volume": 5, "market_depth": {"NSE_1": {"aggregate": {}, "depth": []}}}}}
            return {"data": {"NSE_1": {"market_depth": {"NSE_1": {"aggregate": {"total_buy": "1,000"}, "depth": [
                {"buy": {"quantity": "5", "price": "9.95"}, "sell": {"quantity": "7", "price": "10.05"}}]}}}}}
    c = C()
    q = c.depth(["NSE_1"])
    import orderflow as of
    r = of.parse_quote("NSE_1", q["NSE_1"])
    assert c.calls == ["/market/quotes/full", "/market/quotes/mkt"] and r["vol"] == 5 and r["bq1"] == 5 and r["tbq"] == 1000


def test_orderbook_recorder_carries_on_with_a_new_token():
    # 28 and 29 Dec 2026: the late daily token job made a new INDstocks token at about 14:20 IST, INDstocks refused
    # the recorder's old one and the afternoon recording stopped, losing the last 70 minutes
    import importlib
    from datetime import datetime, timedelta
    import indstocks as ind
    rec = importlib.import_module("stocklab_orderbook_record")
    q = {"live_price": 100.0, "volume": 10, "market_depth": {"NSE_1": {"aggregate": {}, "depth": [
        {"buy": {"quantity": "5", "price": "99.95"}, "sell": {"quantity": "7", "price": "100.05"}}]}}}
    clock = [datetime(2026, 12, 29, 14, 18, tzinfo=rec.IST)]
    end = clock[0] + timedelta(minutes=2)

    class Fake:
        def __init__(self, tok):
            self.token = tok

        def depth(self, codes):
            if self.token == "old" and clock[0] >= datetime(2026, 12, 29, 14, 19, tzinfo=rec.IST):
                raise ind.IndError("INDstocks refused the token (HTTP 403) — it may have expired at 07:00 IST")
            return {"NSE_1": q}

    def sleep(s):
        clock[0] += timedelta(seconds=max(s, 1))
    saved = {"tok": None}

    def newer(refused):
        assert refused == "old"
        return saved["tok"]
    log = []

    def slow_job(s):          # the token job saves its new token 20 seconds after the refusal
        sleep(s)
        if clock[0] >= datetime(2026, 12, 29, 14, 19, 20, tzinfo=rec.IST):
            saved["tok"] = "new"
    rows = rec.record(Fake("old"), {"T": "NSE_1"}, end, 5, get_new_token=newer, make_client=Fake,
                      now_fn=lambda: clock[0], sleep_fn=slow_job, log=log.append)
    assert any("switched to the newly saved token" in m for m in log), log
    assert max(r["ts"] for r in rows) >= "2026-12-29T14:19:50", "recording stopped at the token change"
    clock[0] = datetime(2026, 12, 29, 14, 18, tzinfo=rec.IST)
    log.clear()
    rows = rec.record(Fake("old"), {"T": "NSE_1"}, end, 5, get_new_token=lambda r: None, make_client=Fake,
                      now_fn=lambda: clock[0], sleep_fn=sleep, log=log.append)
    assert any("no new token was saved" in m for m in log), "without a new token it stops and says why"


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
