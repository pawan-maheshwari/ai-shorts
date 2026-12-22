"""Scout — the strategy-research agent.

The other agents can only filter, size or exit the signals they are given. Scout looks for better signals:
it generates thousands of candidate intraday strategies (9 setup families × their parameters × side, market,
volume, stop-size and target filters), simulates every one with the same fills, stop-first rule and costs as
the live engine, and keeps only those that

  1. were profitable on the DISCOVERY days (the older ~60% of history), and
  2. stayed profitable on the CONFIRMATION days (the newest ~40%), which played no part in choosing them.

The confirmed best can be proposed as the new signal engine; it goes live only after a human approves it.
`day_signals` turns an approved strategy into live signals in the same format as the classic engine.
"""
import json
import math
from datetime import time as dtime
from itertools import product

import numpy as np
import pandas as pd

LAST_ENTRY = 14 * 60 + 30          # no entries after 14:30
FCB_LAST_ENTRY = 14 * 60 + 40      # the first-candle specialist's own cut-off
FCB_BUF = 0.001                    # "a few points" beyond the stop level: 0.1% of price
FCB_STOP_TXT = {"vwap": "beyond VWAP or the breakout candles, whichever is further, plus a small buffer",
                "bars": "just beyond the breakout candles",
                "range": "at the far side of the 9:15 candle"}
EXIT_MIN = 15 * 60 + 15            # everything closed at 15:15
RRS = [1.0, 1.5, 2.0, 3.0]
# The panel (first-to-fire) picks its R:R from these only. 14 Dec 2026 study (58 sessions, top-20 heavyweights,
# stops >= 0.8%): a 3R target was further than the stock's typical move from the signal to 15:15 on 97% of
# signals and was reached on under 1% of them, so 3R trades almost always ended at the 15:15 close, "missing
# target". Walk-forward without 3R: +0.18R/trade (46 trades) vs +0.14R (42). RRS still feeds raw_signals' columns.
PANEL_RRS = [1.0, 1.5, 2.0]
# Fewest 5-minute bars of a session that generate() needs. Every input it uses is point-in-time (VWAP, volume
# baselines, Nifty move and breadth are all "so far"), and each family checks its own bars, so a signal found
# on a partial session is the same one the full-day backtest finds. Was 15: on 14 Dec 2026 the live scan
# could not show the 09:20 GAP-FADE signals until 10:26, after TITAN and ULTRACEMCO had made their move.
MIN_SESSION_BARS = 2

FAMILIES = {   # family: (short code shown on cards, plain description, list of parameter dicts)
    "orb": ("ORB", "Opening-range breakout: a 5-min close beyond the first {nb_min} minutes' range, above/below "
                   "VWAP, on rising volume. Stop at the {stop_txt} of the range.",
            [dict(nb=nb, stop=s) for nb in (3, 6) for s in ("far", "mid")]),
    "vwap": ("VWAP", "VWAP pullback: price has held above (below) VWAP for {k_min} minutes, dips to VWAP and closes "
                     "back on the trend side. Stop just beyond the pullback bar.",
             [dict(k=k) for k in (6, 12)]),
    "gapgo": ("GAP-GO", "Gap-and-go: the stock gaps at least {g}% and the first {nb_min} minutes close further in the "
                        "gap's direction. Trade with the gap; stop beyond that opening move.",
              [dict(g=g, nb=nb) for g in (0.5, 1.0) for nb in (1, 3)]),
    "gapfade": ("GAP-FADE", "Gap fade: the stock gaps at least {g}% but the first {nb_min} minutes close back against "
                            "the gap. Trade against the gap; stop beyond the opening extreme.",
                [dict(g=g, nb=nb) for g in (0.5, 1.0) for nb in (1, 3)]),
    "trend": ("TREND", "Trend day: by {T_txt} the stock is up (down) at least {m}% from the open and on the right "
                       "side of VWAP. Enter in that direction; stop just beyond VWAP.",
              [dict(T=T, m=m) for T in (630, 690, 780) for m in (0.5, 1.0)]),
    "hod": ("HOUR-BRK", "First-hour breakout: after 10:15, a close beyond the first hour's high (low) on rising "
                        "volume. Stop at the {stop_txt} of the first-hour range.",
            [dict(stop=s) for s in ("far", "mid")]),
    "revert": ("REVERT", "Stretch reversal: after 11:00 price is at least {k}× its normal bar size away from VWAP and "
                         "a bar closes back toward it. Trade back toward VWAP; stop beyond the last 3 bars.",
               [dict(k=k) for k in (3, 5)]),
    "fcb": ("1ST-CANDLE", "First-candle breakout: mark the 9:15 candle's high and low and ignore everything inside. "
                          "{nc} 5-min closes in a row beyond that range, on the right side of VWAP, the last one on "
                          "above-average volume. Stop {stop_txt}. No new entries after 14:40.",
            [dict(nc=nc, stop=st_) for nc in (2, 3) for st_ in ("vwap", "bars", "range")]),
    "rs": ("REL-STR", "Relative strength: by {T_txt} the stock has beaten (lagged) Nifty by at least {d}% and is on the "
                      "right side of VWAP. Trade in that direction; stop at the day's low (high) so far.",
           [dict(T=T, d=d) for T in (600, 630) for d in (0.7, 1.2)]),
}
SIDES = ["long", "short", "both"]
NIFTY = ["any", "with", "strong"]
# "broad" (breadth) is supported by every filter but left out of the search: walk-forward on 58 sessions it
# cut trades and did not help (Selector −0.6R vs +3.9R), while "strong" lifted the Selector from +3.9R to
# +7.1R and first-to-fire from +1.8R to +6.2R (top 10). Add it back here only if a re-run study supports it.
# Market filters (study, 18 Nov 2026: the market's move after entry decides most trades, and Nifty's opening
# direction persists on ~69% of days). Fixed thresholds — not tuned — so they add no search of their own:
#   with   = Nifty moving the trade's way at the signal (> 0.1% from the open)
#   strong = Nifty's 9:15→9:55 move (or the move so far, before 10:00) is ≥ STRONG_PCT the trade's way,
#            and Nifty is still on that side of its open at the signal
#   broad  = watchlist breadth: (stocks above their open − stocks below) / all ≥ BROAD_NET the trade's way
STRONG_PCT = 0.4
BROAD_NET = 0.4
TREND_BAR = 8          # the 09:55 bar
RELVOL = [0.0, 1.2, 1.5]
MINSTOP = [0.0, 0.4, 0.8]
OBJECTIVES = {"win": "Highest win rate (must still be profitable)", "exp": "Most profit per trade",
              "month": "Most profit per month"}


def _hm(m):
    return f"{m // 60}:{m % 60:02d}"


def describe(spec):
    """Plain-English rules of a strategy."""
    fam = spec["fam"]
    p = dict(spec["prm"])
    p.update(nb_min=p.get("nb", 0) * 5, k_min=p.get("k", 0) * 5, T_txt=_hm(p.get("T", 0)),
             stop_txt={"far": "far side", "mid": "middle", **(FCB_STOP_TXT if fam == "fcb" else {})}.get(p.get("stop"), ""))
    rules = FAMILIES[fam][1].format(**p)
    f = [{"long": "Longs only", "short": "Shorts only", "both": "Longs and shorts"}[spec["side"]]]
    if spec["nifty"] == "with":
        f.append("only when Nifty is moving the same way")
    elif spec["nifty"] == "strong":
        f.append(f"only when Nifty's opening trend (to 9:55) is at least {STRONG_PCT:g}% the same way")
    elif spec["nifty"] == "broad":
        f.append(f"only when market breadth leans the same way (net {BROAD_NET * 100:.0f}% of the watchlist)")
    if spec["relvol"]:
        f.append(f"opening volume ≥ {spec['relvol']:g}× normal")
    if spec["minstop"]:
        f.append(f"stop at least {spec['minstop']:g}% away (keeps costs small relative to risk)")
    f.append(f"target {spec['rr']:g}× risk, otherwise out at 15:15")
    return rules + " " + "; ".join(f) + "."


def label(spec):
    p = spec["prm"]
    bits = {"orb": lambda: f"{p['nb'] * 5}-min range, {p['stop']} stop", "vwap": lambda: f"{p['k'] * 5}-min trend",
            "gapgo": lambda: f"gap ≥{p['g']}%, {p['nb'] * 5}-min confirm", "gapfade": lambda: f"gap ≥{p['g']}%, {p['nb'] * 5}-min fail",
            "trend": lambda: f"by {_hm(p['T'])}, ≥{p['m']}%", "hod": lambda: f"{p['stop']} stop",
            "revert": lambda: f"{p['k']}× stretch",
            "fcb": lambda: f"{p['nc']} closes, {p['stop']} stop", "rs": lambda: f"by {_hm(p['T'])}, ≥{p['d']}% vs Nifty"}[spec["fam"]]()
    f = [spec["side"]]
    if spec["nifty"] in ("with", "strong", "broad"):
        f.append({"with": "with Nifty", "strong": "strong Nifty trend", "broad": "broad breadth"}[spec["nifty"]])
    if spec["relvol"]:
        f.append(f"vol ≥{spec['relvol']:g}×")
    if spec["minstop"]:
        f.append(f"stop ≥{spec['minstop']:g}%")
    f.append(f"{spec['rr']:g}R")
    return f"{FAMILIES[spec['fam']][0]} ({bits}) · " + " · ".join(f)


def spec_id(spec):
    return json.dumps(spec, sort_keys=True)


# ------------------------------------------------------------------ per stock-day arrays and signal generators
def _arrays(g, pc, avg, idx_day=None, br_day=None):
    o, h, l, c, v = (g[k].values.astype(float) for k in ["Open", "High", "Low", "Close", "Volume"])
    tm = g.index.hour.values * 60 + g.index.minute.values
    cv = np.cumsum(v)
    tp = (h + l + c) / 3
    vwap = np.where(cv > 0, np.cumsum(tp * v) / np.maximum(cv, 1), c)
    n = len(g)
    # Yahoo reports zero volume for the 09:15 bar on most days (real volume on the rest), so volume baselines
    # leave that bar out: "above the session's average so far" = above the mean of the 09:20+ bars before it.
    cv1 = np.cumsum(np.r_[0.0, v[1:]]) if n else np.array([])
    mean_prev = np.r_[np.nan, np.nan, cv1[1:-1] / np.arange(1, n - 1)] if n >= 2 else np.full(n, np.nan)
    rng_ = np.where(c > 0, (h - l) / c, np.nan)
    atr = np.cumsum(np.nan_to_num(rng_)) / np.arange(1, n + 1) * c        # running average bar size, in price
    nm = np.full(n, np.nan)                                                  # Nifty % move from open, at bar close
    if idx_day is not None and len(idx_day):
        it = idx_day.index.hour.values * 60 + idx_day.index.minute.values
        ic = idx_day.Close.values.astype(float)
        io = float(idx_day.Open.iloc[0])
        k = np.searchsorted(it, tm, side="right") - 1
        ok = k >= 0
        nm[ok] = (ic[k[ok]] / io - 1) * 100
    br = np.full(n, np.nan)                                                  # net watchlist breadth at bar close
    if br_day is not None and len(br_day[0]):
        k = np.searchsorted(br_day[0], tm, side="right") - 1
        ok = k >= 0
        br[ok] = br_day[1][k[ok]]
    gap = (o[0] / pc - 1) * 100 if pc else np.nan
    relvol = v[1:4].sum() / avg if avg and avg > 0 else np.nan     # opening volume from 09:20 (see above)
    orh, orl = h[:3].max(), l[:3].min()
    info = dict(gap_pct=gap, relvol=relvol, or_high=orh, or_low=orl, or_pct=(orh - orl) / o[0] * 100,
                last=c[-1], vwap=vwap[-1], prev_close=pc, chg_pct=(c[-1] / pc - 1) * 100 if pc else np.nan,
                last_bar=g.index[-1])
    return dict(o=o, h=h, l=l, c=c, v=v, tm=tm, vwap=vwap, n=n, vol_ok=v > mean_prev, atr=atr, nm=nm, br=br,
                gap=gap, relvol=relvol), info


def _first(mask):
    k = int(np.argmax(mask)) if len(mask) else 0
    return k if len(mask) and mask[k] else None


def _entry_ok(A, last=LAST_ENTRY):
    """Signal bar i is allowed if bar i+1 exists and starts by the cut-off (14:30 unless a family sets its own)."""
    ok = np.zeros(A["n"], bool)
    ok[:-1] = A["tm"][1:] <= last
    return ok


def market_flags(A, i0, side):
    """(with, strong, broad) at the bar before entry — None where the data to judge is missing."""
    j = i0 - 1
    nm = A["nm"]
    nmv = nm[j] if 0 <= j < len(nm) else np.nan
    w = st = None
    if np.isfinite(nmv):
        w = bool(nmv * side > 0.1)
        base = nm[TREND_BAR] if j >= TREND_BAR and np.isfinite(nm[TREND_BAR]) else nmv
        st = bool(base * side >= STRONG_PCT and nmv * side > 0)
    brv = A["br"][j] if "br" in A and 0 <= j < len(A["br"]) else np.nan
    bd = bool(brv * side >= BROAD_NET) if np.isfinite(brv) else None
    return w, st, bd


def market_ok(nf, flags):
    if nf == "any":
        return True
    w, st, bd = flags
    return {"with": w, "strong": st, "broad": bd}.get(nf) is True


def market_mask(nf, nw, ns, nb):
    """Vectorised market_ok over raw-signal columns."""
    if nf == "with":
        return nw == True                                                       # noqa: E712
    if nf == "strong":
        return ns == True                                                       # noqa: E712
    if nf == "broad":
        return nb == True                                                       # noqa: E712
    return np.ones(len(nw), bool)


def breadth_by_day(data):
    """{date: (minute-of-day array, net breadth array)} across every stock in `data`: at each 5-minute bar,
    (stocks above their day's open − stocks below) / stocks with that bar. Point in time: bar closes only."""
    acc = {}
    for _, df in (data or {}).items():
        for d, g in _sessions(df):
            tm = g.index.hour.values * 60 + g.index.minute.values
            sgn = np.sign(g.Close.values.astype(float) - float(g.Open.iloc[0]))
            a = acc.setdefault(d, {})
            for t_, s_ in zip(tm, sgn):
                x = a.setdefault(int(t_), [0.0, 0])
                x[0] += s_
                x[1] += 1
    out = {}
    for d, a in acc.items():
        ks = np.array(sorted(a))
        out[d] = (ks, np.array([a[k][0] / a[k][1] for k in ks]))
    return out


def generate(fam, prm, side, A):
    """First signal of one family/variant/side for a stock-day → (i_entry, entry, stop) or None."""
    o, h, l, c, tm, vw, n = A["o"], A["h"], A["l"], A["c"], A["tm"], A["vwap"], A["n"]
    if n < MIN_SESSION_BARS or not np.isfinite(A["gap"]) or abs(A["gap"]) > 4:
        return None
    ok = _entry_ok(A)
    idx = np.arange(n)
    s = side
    if fam == "orb":
        nb = prm["nb"]
        hi, lo = h[:nb].max(), l[:nb].min()
        pct = (hi - lo) / o[0] * 100
        if not (0.3 <= pct <= (2.0 if nb == 3 else 3.0)):
            return None
        brk = (c > hi) & (c > vw) if s == 1 else (c < lo) & (c < vw)
        i = _first(brk & A["vol_ok"] & ok & (idx >= nb))
        if i is None:
            return None
        stop = (lo if s == 1 else hi) if prm["stop"] == "far" else (hi + lo) / 2
        return i + 1, o[i + 1], stop
    if fam == "vwap":
        k = prm["k"]
        if n <= k + 1:
            return None
        d = (c - vw) * s
        win = np.lib.stride_tricks.sliding_window_view(d, k)          # win[j] = d[j:j+k]
        prev_min = np.full(n, -np.inf)
        prev_min[k:] = win[:n - k].min(axis=1)                       # min of d[i-k:i]
        vw_up = np.zeros(n, bool)
        vw_up[k:] = (vw[k:] - vw[:-k]) * s > 0
        touch = (l <= vw * 1.001) & (c > vw) if s == 1 else (h >= vw * 0.999) & (c < vw)
        i = _first((prev_min > 0) & vw_up & touch & ok & (tm >= 600) & (idx >= max(k, 6)))
        if i is None:
            return None
        stop = min(l[i], vw[i]) * 0.999 if s == 1 else max(h[i], vw[i]) * 1.001
        if abs(o[i + 1] - stop) / o[i + 1] * 100 > 2.0:
            return None
        return i + 1, o[i + 1], stop
    if fam in ("gapgo", "gapfade"):
        g, nb = prm["g"], prm["nb"]
        want = np.sign(A["gap"]) * (1 if fam == "gapgo" else -1)
        if n <= nb or abs(A["gap"]) < g or want != s or not ok[nb - 1]:
            return None
        if (c[nb - 1] - o[0]) * s <= 0:
            return None
        stop = l[:nb].min() if s == 1 else h[:nb].max()
        return nb, o[nb], stop
    if fam == "trend":
        i = _first(tm >= prm["T"] - 5)
        if i is None or not ok[i]:
            return None
        if (c[i] / o[0] - 1) * 100 * s < prm["m"] or (c[i] - vw[i]) * s <= 0:
            return None
        return i + 1, o[i + 1], vw[i] * (1 - s * 0.001)
    if fam == "hod":
        if n < 14:
            return None
        hi, lo = h[:12].max(), l[:12].min()
        if (hi - lo) / o[0] * 100 > 3.0:
            return None
        brk = (c > hi) if s == 1 else (c < lo)
        i = _first(brk & A["vol_ok"] & ok & (idx >= 12))
        if i is None:
            return None
        stop = (lo if s == 1 else hi) if prm["stop"] == "far" else (hi + lo) / 2
        return i + 1, o[i + 1], stop
    if fam == "revert":
        stretch = (vw - c) * s / np.maximum(A["atr"], 1e-9)
        turn = (c > o) if s == 1 else (c < o)
        i = _first((stretch >= prm["k"]) & turn & ok & (tm >= 660) & (idx >= 3))
        if i is None:
            return None
        stop = l[i - 2:i + 1].min() * 0.999 if s == 1 else h[i - 2:i + 1].max() * 1.001
        return i + 1, o[i + 1], stop
    if fam == "fcb":
        nc = prm["nc"]
        hi, lo = h[0], l[0]
        pct = (hi - lo) / o[0] * 100
        if prm.get("rng", True) and not (0.2 <= pct <= 2.5):   # a sliver of a candle breaks on noise; a huge one
            return None                                        # leaves the trade already stretched
        out = (c > hi) if s == 1 else (c < lo)
        run = out.copy()
        for j in range(1, nc):                                 # nc closes in a row beyond the range, ending at bar i
            run[j:] &= out[:-j]
            run[:j] = False
        cond = run & ((c - vw) * s > 0) & _entry_ok(A, FCB_LAST_ENTRY) & (idx >= nc)
        if prm.get("vol", True):
            cond &= A["vol_ok"]
        i = _first(cond)
        if i is None:
            return None
        bars = l[i - nc + 1:i + 1].min() if s == 1 else h[i - nc + 1:i + 1].max()
        if prm["stop"] == "vwap":
            lvl = min(bars, vw[i]) if s == 1 else max(bars, vw[i])
        elif prm["stop"] == "bars":
            lvl = bars
        else:
            lvl = lo if s == 1 else hi
        stop = lvl * (1 - s * FCB_BUF)
        entry = o[i + 1]
        if (entry - stop) * s <= 0 or abs(entry - stop) / entry * 100 > 2.5:
            return None
        return i + 1, entry, stop
    if fam == "rs":
        i = _first(tm >= prm["T"] - 5)
        if i is None or not ok[i] or not np.isfinite(A["nm"][i]):
            return None
        rel = ((c[i] / o[0] - 1) * 100 - A["nm"][i]) * s
        if rel < prm["d"] or (c[i] - vw[i]) * s <= 0:
            return None
        return i + 1, o[i + 1], (l[:i + 1].min() if s == 1 else h[:i + 1].max())
    raise ValueError(fam)


def simulate(A, i0, side, entry, stop, cost_pct, rrs=RRS):
    """R after costs for each target multiple, with the live engine's rules: stop checked before target inside a
    bar, target filled at the better of open/target after the entry bar, out at the 15:15 bar's open.
    Returns (list of R, list of exit bar index) or None if the session ended before an exit (still running)."""
    o, h, l, tm = A["o"][i0:], A["h"][i0:], A["l"][i0:], A["tm"][i0:]
    risk = abs(entry - stop)
    if risk <= 0 or (entry - stop) * side <= 0:
        return None
    cost = entry * cost_pct / 100 / risk
    m = len(o)
    big = m + 10
    jx = _first(tm >= EXIT_MIN)
    jx = big if jx is None else jx
    hit_s = (l <= stop) if side == 1 else (h >= stop)
    js = _first(hit_s)
    js = big if js is None else js
    out_r, out_j = [], []
    for rr in rrs:
        tgt = entry + side * rr * risk
        hit_t = (h >= tgt) if side == 1 else (l <= tgt)
        jt = _first(hit_t)
        jt = big if jt is None else jt
        j = min(js, jt, jx)
        if j >= big:
            return None
        if j == jx and jx <= min(js, jt):
            px = o[j]
        elif js <= jt:
            px = min(o[j], stop) if side == 1 else max(o[j], stop)
        else:
            px = ((max(o[j], tgt) if side == 1 else min(o[j], tgt)) if j > 0 else tgt)
        out_r.append((px - entry) * side / risk - cost)
        out_j.append(i0 + j)
    return out_r, out_j


# ------------------------------------------------------------------ research run
def _sessions(df):
    df = df[(df.index.time >= dtime(9, 15)) & (df.index.time < dtime(15, 30))]
    return [(d, g) for d, g in df.groupby(df.index.date)]


def raw_signals(data, idx, cost_pct):
    """Every first signal of every family/variant/side on every stock-day, with filter fields and R per target."""
    ib = (idx or {}).get("intraday")
    ib = ib if ib is not None and len(ib) else None
    idays = {d: g for d, g in ib.groupby(ib.index.date)} if ib is not None else {}
    bdays = breadth_by_day(data)
    rows = []
    for sym, df in data.items():
        days = _sessions(df)
        or_vols, pc = [], None
        for d, g in days:
            avg = np.mean(or_vols[-10:]) if or_vols else np.nan
            if pc is not None and len(g) >= 15:
                A, info = _arrays(g, pc, avg, idays.get(d), bdays.get(d))
                for fam, (_, _, variants) in FAMILIES.items():
                    for vi, prm in enumerate(variants):
                        for side in (1, -1):
                            sg = generate(fam, prm, side, A)
                            if sg is None:
                                continue
                            i0, entry, stop = sg
                            sim = simulate(A, i0, side, entry, stop, cost_pct)
                            if sim is None:
                                continue
                            w_, s_, b_ = market_flags(A, i0, side)
                            rows.append((d, sym, fam, vi, side, i0, float(entry), float(stop),
                                         info["relvol"], w_, s_, b_,
                                         abs(entry - stop) / entry * 100, *sim[0]))
            or_vols.append(g.Volume.values[1:4].sum())     # from 09:20 — see _arrays
            pc = g.Close.values[-1]
    cols = ["day", "symbol", "fam", "vi", "side", "i", "entry", "stop", "relvol", "nwith", "nstrong", "nbroad",
            "stop_pct"] + \
           [f"r{rr:g}" for rr in RRS]
    return pd.DataFrame(rows, columns=cols)


def _m(r):
    n = len(r)
    if not n:
        return dict(n=0, win=np.nan, exp=np.nan, total=0.0, z=0.0)
    sd = r.std(ddof=1) if n > 1 else 0.0
    return dict(n=n, win=float((r > 0).mean()), exp=float(r.mean()), total=float(r.sum()),
                z=float(r.mean() / (sd / math.sqrt(n))) if sd > 0 else 0.0)


def _score(m, objective, per_month):
    """Ranking score with a penalty for small samples (lower confidence bound), so lucky handfuls don't win."""
    if not m["n"]:
        return -np.inf
    se_w = math.sqrt(max(m["win"] * (1 - m["win"]), 1e-6) / m["n"])
    se_r = abs(m["exp"]) / max(abs(m["z"]), 1e-6) if m["z"] else 1.0
    if objective == "win":
        return m["win"] - se_w if m["exp"] - se_r * 0.5 > 0 else -np.inf
    if objective == "exp":
        return m["exp"] - se_r
    return (m["exp"] - se_r) * per_month


def run(data, idx, cost_pct, objective="win", split=0.6, min_disc=30, min_conf=15, top_k=25, per_family=3,
        current=None, raw=None):
    """Discover on the older days, confirm on the newest days. Returns a dict for the UI and the proposals.
    current = the active spec (dict) or None for the classic ORB + VWAP engine. raw = raw_signals(...) if cached."""
    raw = raw_signals(data, idx, cost_pct) if raw is None else raw
    if raw.empty:
        return None
    days = sorted(raw.day.unique())
    if len(days) < 15:
        return None
    cut = days[int(len(days) * split)]
    disc_mask = (raw.day < cut).values
    n_disc_days, n_conf_days = int((np.array(days) < cut).sum()), int((np.array(days) >= cut).sum())
    rows, by_id = [], {}
    has_idx = raw.nwith.notna().any()
    for (fam, vi), sub in raw.groupby(["fam", "vi"]):
        prm = FAMILIES[fam][2][vi]
        side = sub.side.values
        rv = sub.relvol.values
        nw = sub.nwith.values
        ns_ = sub.nstrong.values if "nstrong" in sub else np.full(len(sub), None)
        nb_ = sub.nbroad.values if "nbroad" in sub else np.full(len(sub), None)
        sp = sub.stop_pct.values
        dm = disc_mask[sub.index.values]
        R = {rr: sub[f"r{rr:g}"].values for rr in RRS}
        for sd, nf, rl, ms in product(SIDES, NIFTY if has_idx else ["any"], RELVOL, MINSTOP):
            m = np.ones(len(sub), bool)
            if sd != "both":
                m &= side == (1 if sd == "long" else -1)
            if nf != "any":
                m &= market_mask(nf, nw, ns_, nb_)
            if rl:
                m &= np.nan_to_num(rv, nan=0) >= rl
            if ms:
                m &= sp >= ms
            if m.sum() < min_disc:
                continue
            for rr in RRS:
                spec = dict(fam=fam, prm=prm, side=sd, nifty=nf, relvol=rl, minstop=ms, rr=rr)
                r = R[rr]
                md, mc, ma = _m(r[m & dm]), _m(r[m & ~dm]), _m(r[m])
                rows.append(dict(id=spec_id(spec), fam=fam, spec=spec, d_n=md["n"], d_win=md["win"], d_exp=md["exp"],
                                 d_z=md["z"], c_n=mc["n"], c_win=mc["win"], c_exp=mc["exp"], c_z=mc["z"],
                                 c_total=mc["total"], all_n=md["n"] + mc["n"],
                                 all_win=ma["win"], all_exp=ma["exp"], all_z=ma["z"],
                                 d_pm=md["n"] / n_disc_days * 21, c_pm=mc["n"] / max(n_conf_days, 1) * 21,
                                 score=_score(md, objective, md["n"] / n_disc_days * 21)))
                by_id[rows[-1]["id"]] = (sub.index.values[m], rr)
    C = pd.DataFrame(rows)
    tested = len(C)
    C = C[C.d_n >= min_disc]
    C["nfilt"] = C.spec.map(lambda x: (x["side"] != "both") + (x["nifty"] != "any") + (x["relvol"] > 0) + (x["minstop"] > 0))
    shortlist = C[np.isfinite(C.score)].sort_values(["score", "nfilt"], ascending=[False, True])
    # a filter that removes no trades gives the same trades under another name — keep the simplest version only
    shortlist = shortlist.drop_duplicates(["fam", "d_n", "c_n", "d_exp", "c_exp"])
    shortlist["rule"] = shortlist.spec.map(lambda x: spec_id(dict(x, rr=None)))
    shortlist = shortlist.drop_duplicates("rule")          # best target size per rule; other sizes are close cousins
    shortlist = shortlist.groupby("fam", sort=False).head(per_family).head(top_k).copy()
    shortlist["held"] = (shortlist.c_n >= min_conf) & (shortlist.c_exp > 0)
    if objective == "win":
        shortlist["held"] &= shortlist.c_win >= shortlist.d_win - 0.12
    shortlist["label"] = shortlist.spec.map(label)
    conf = shortlist[shortlist.held].copy()
    if len(conf):
        conf["final"] = [_score(dict(n=r.all_n, win=r.all_win, exp=r.all_exp, z=r.all_z), objective,
                                (r.d_pm + r.c_pm) / 2) for r in conf.itertuples()]
        conf = conf.sort_values(["final", "c_exp"], ascending=False)

    # the classic engine on the same days, for comparison (ORB 15-min range + VWAP 30-min trend, longs, vol ≥ 1.5, 2R)
    cm = ((raw.fam == "orb") & (raw.vi == 0)) | ((raw.fam == "vwap") & (raw.vi == 0))
    cm &= (raw.side == 1) & (np.nan_to_num(raw.relvol.values, nan=0) >= 1.5)
    classic = dict(label="Classic engine (ORB + VWAP pullback, longs, volume ≥ 1.5×, 2R)",
                   d=_m(raw.r2[cm & disc_mask].values), c=_m(raw.r2[cm & ~disc_mask].values))
    cur = None
    if current:
        cid = spec_id(current)
        hit = C[C.id == cid] if len(C) else C
        if len(hit):
            h_ = hit.iloc[0]
            cur = dict(label=label(current), d=dict(n=h_.d_n, win=h_.d_win, exp=h_.d_exp),
                       c=dict(n=h_.c_n, win=h_.c_win, exp=h_.c_exp, z=h_.c_z))
    curves = {}
    curves["classic"] = raw[cm].groupby("day").r2.sum()
    keep = set(shortlist.id) | ({spec_id(current)} if current else set())
    for i_ in keep:
        if i_ in by_id:
            ix, rr = by_id[i_]
            t = raw.loc[ix]
            curves[i_] = t.groupby("day")[f"r{rr:g}"].sum()
    return dict(candidates=C, shortlist=shortlist, confirmed=conf, classic=classic, current=cur, tested=tested,
                days=len(days), cut=str(cut), period=(str(days[0]), str(days[-1])), n_disc_days=n_disc_days,
                n_conf_days=n_conf_days, objective=objective, curves=curves, n_raw=len(raw), has_idx=bool(has_idx),
                held_rate=float(shortlist.held.mean()) if len(shortlist) else np.nan)


def adopt_change(spec):
    """Settings change for adopting a strategy: Scout's results assume holding to stop / target / 15:15."""
    return {"strategy": spec, "paper_window_min": 0, "exit_policy": "fixed", "panel": False}


def proposal(res, cfg):
    """Scout's proposal for the shared settings, or None. Same shape as agents.proposals entries."""
    if not res:
        return None
    cur_spec = cfg.get("strategy")
    conf = res["confirmed"]
    base = res["current"]["c"] if (cur_spec and res["current"]) else res["classic"]["c"]
    base_exp = base["exp"] if base["n"] else -np.inf
    if len(conf):
        b = conf.iloc[0]
        if spec_id(b.spec) != (spec_id(cur_spec) if cur_spec else None) and b.c_exp >= (
                base_exp if np.isfinite(base_exp) else -9) + 0.05 and b.all_exp > 0:
            why = (f"Tested {res['tested']:,} strategies. Chosen on {res['n_disc_days']} older sessions "
                   f"(won {b.d_win * 100:.0f}%, {b.d_exp:+.2f}R per trade) and then checked on the newest "
                   f"{res['n_conf_days']} sessions it had never seen: won {b.c_win * 100:.0f}%, {b.c_exp:+.2f}R per trade "
                   f"over {int(b.c_n)} trades, vs {base['win'] * 100:.0f}% and {base_exp:+.2f}R for the current engine. "
                   f"About {b.c_pm:.0f} signals a month before the Risk agent's caps. Rules: {describe(b.spec)} "
                   f"Scout tested it held to its stop, target or 15:15, so approving also sets the execution window "
                   f"to 'hold' and the exit to fixed — otherwise live trades would not match what was tested.")
            return dict(id="Scout:" + b.id, agent="Scout", title=f"Switch the signal engine to: {b.label}", why=why,
                        change=adopt_change(b.spec))
    if cur_spec and res["current"] and (res["current"]["c"]["n"] >= 15 and res["current"]["c"]["exp"] <= 0):
        return dict(id="Scout:revert:" + spec_id(cur_spec), agent="Scout", title="Return to the classic signal engine",
                    why=f"The approved strategy lost money on the newest {res['n_conf_days']} sessions "
                        f"({res['current']['c']['exp']:+.2f}R per trade over {int(res['current']['c']['n'])} trades) and "
                        f"no other strategy held up well enough to replace it.", change={"strategy": None})
    return None


# ------------------------------------------------------------------ live use of an approved strategy
def day_signals(g, prev_close, avg_or_vol, p):
    """Drop-in replacement for cheetah_engine.day_signals when a Scout strategy is approved (p.strategy)."""
    spec = p.strategy
    if len(g) < MIN_SESSION_BARS or prev_close is None:
        return [], {}
    ib = getattr(p, "idx_bars", None)
    idd = None
    if ib is not None and len(ib):
        d = g.index[0].date()
        idd = ib[ib.index.date == d]
    bd = getattr(p, "breadth", None)
    A, info = _arrays(g, prev_close, avg_or_vol, idd, bd.get(g.index[0].date()) if bd else None)
    rv = info["relvol"]
    if spec["relvol"] and not (np.isfinite(rv) and rv >= spec["relvol"]):
        return [], info
    sigs = []
    for side in ((1,) if spec["side"] == "long" else (-1,) if spec["side"] == "short" else (1, -1)):
        sg = generate(spec["fam"], spec["prm"], side, A)
        if sg is None:
            continue
        i0, entry, stop = sg
        if abs(entry - stop) / entry * 100 < max(spec["minstop"], float(getattr(p, "min_stop_pct", 0) or 0)):
            continue
        if spec["nifty"] != "any" and not market_ok(spec["nifty"], market_flags(A, i0, side)):
            continue
        risk = abs(entry - stop)
        sigs.append(dict(setup=FAMILIES[spec["fam"]][0], side=side, i=i0, entry=float(entry), stop=float(stop),
                         target=float(entry + side * spec["rr"] * risk), time=g.index[i0],
                         strategy=label(spec), sid=spec_id(spec), fam=spec["fam"]))
    return sigs, info


# ---------------------------------------------------------------- first-to-fire (race) mode
# Phase 1 universe: the Nifty 50 heavyweights, in index-weight order (NSE free-float weights, late Sep 2026 —
# refresh after each rebalance). Together they are ~53% of the index.
FOCUS_TOP = ["HDFCBANK", "ICICIBANK", "RELIANCE", "BHARTIARTL", "LT", "SBIN", "INFY", "AXISBANK", "KOTAKBANK", "M&M",
             "BAJFINANCE", "ITC", "TCS", "HINDUNILVR", "MARUTI", "SUNPHARMA", "HCLTECH", "NTPC", "TITAN", "ULTRACEMCO"]


def focus_symbols(available, n=10):
    """The top-n Nifty heavyweights that are in `available`, in weight order. Demo symbols are not Nifty names,
    so with no overlap the first n of `available` (sorted) stand in for them."""
    av = list(dict.fromkeys(available))
    if not n or n <= 0:
        return sorted(av)
    hit = [s for s in FOCUS_TOP if s in set(av)][:n]
    return hit if hit else sorted(av)[:n]


def race_signals(g, prev_close, avg_or_vol, p):
    """First-to-fire: every armed specialist (positive confidence-adjusted record) watches the stock at once;
    all their signals are returned, earliest first, ties going to the specialist with the stronger record.
    The scan then takes the earliest one, so a stock is traded the moment any armed strategy fires on it."""
    import argparse
    out, info = [], {}
    for a in p.race:
        q = argparse.Namespace(**{**vars(p), "race": None, "strategy": a["spec"]})
        sg, inf = day_signals(g, prev_close, avg_or_vol, q)
        info = info or inf
        for x in sg:
            out.append(dict(x, strategy=a.get("label") or label(a["spec"]), lcb=float(a.get("lcb") or 0)))
    out.sort(key=lambda x: (x["time"], -x["lcb"]))
    return out, info


# ====================================================================== shadow book
# Every family's plain signal, paper-traded for practice and learning only — never a recommendation and
# never counted in the panel's records. Armed strategies stack filters on 10 heavyweights and sit idle on most
# days (30 of 37 in the 19 Nov study), so on its own the live book teaches the agents very slowly; the shadow
# book shows every day's trade options and builds a record ~10x faster.
SHADOW_MINSTOP = 0.3      # tighter stops than this cost more than ~0.33R a round trip
SHADOW_RR = 1.5
SHADOW_LAST = "14:40"     # no new shadow entries after this


def shadow_specs():
    """One plain spec per family: its first variant, both sides, no market / volume filter."""
    return [dict(fam=f, prm=v[2][0], side="both", nifty="any", relvol=0.0, minstop=SHADOW_MINSTOP, rr=SHADOW_RR)
            for f, v in FAMILIES.items()]


def shadow_signals(g, prev_close, avg_or_vol, p):
    """The first signal of each family on this stock today: [dict(signal..., fam, code)]."""
    import argparse
    out = []
    last = dtime(*map(int, SHADOW_LAST.split(":")))
    for spec in shadow_specs():
        q = argparse.Namespace(**{**vars(p), "race": None, "strategy": spec})
        sg, _ = day_signals(g, prev_close, avg_or_vol, q)
        sg = [x for x in sg if pd.Timestamp(x["time"]).time() <= last]
        if sg:
            out.append(dict(sg[0], fam=spec["fam"], code=FAMILIES[spec["fam"]][0]))
    return out


def shadow_result(entry, stop, side, exit_px, a):
    """One shadow trade's outcome at the live book's sizing: exit price, quantity, R and ₹ P&L after costs.
    None when the stop sits on the entry (no risk to size on)."""
    import cheetah_engine as ce
    risk = abs(entry - stop)
    if not risk:
        return None
    qty = ce.size(entry, stop, a)
    r = (exit_px - entry) * side / risk - a.cost_pct / 100 * entry / risk
    pnl = qty * (exit_px - entry) * side - qty * entry * a.cost_pct / 100
    return dict(exit=round(float(exit_px), 2), qty=int(qty), r=round(float(r), 3), pnl=round(float(pnl), 2))


def study_spec(spec):
    """A looser version of a strategy for the models' practice set: both sides, no volume / stop / market filter."""
    return dict(spec, side="both", nifty="any", relvol=0.0, minstop=0.0)


# ====================================================================== recommendation panel
# The specialist sub-agents (one per setup family) each nominate their best variant every day; a Selector
# picks one specialist — or stands aside. The whole procedure only ever looks at days before the one it acts on,
# so its record is out-of-sample end to end (both the specialists' tuning and the Selector's choice).
PANEL_MINSTOP = 0.8      # stops at least 0.8% away: round-trip costs stay ≈ 0.12R instead of 0.3R+
# Families the panel never arms (they stay in the shadow book, so their record keeps building). VWAP pullback and
# Stretch reversal stop out within ≈ 0.2% (median, study 19 Nov 2026), so 0.1% costs take ≈ 0.47R a trade:
# −0.42R and −0.61R per trade net over 1,800 / 870 first signals, and the ≥ 0.8% stop rule leaves too few to tune on.
PANEL_EXCLUDE = ("vwap", "revert")
SPEC_WIN = 15            # sessions a specialist looks back over to tune itself
CHIEF_WIN = 20           # sessions of specialist track record the Selector compares
MIN_N_SPEC = 8           # trades a variant needs in the window to be eligible
MIN_N_CHIEF = 8          # trades of track record a specialist needs to be picked
Z_LCB = 1.0              # confidence haircut: mean − 1 standard error
# Panel settings, tested walk-forward on 58 sessions (study, 18 Nov 2026):
#  * Z_SPEC, the haircut when a specialist tunes itself: 1.5 SE beat 1 SE on the first data pull, but the
#    advantage reversed once opening volume was cleaned of the 09:15 artefact — i.e. the difference was noise.
#    Kept at 1 SE (the original) until a longer record says otherwise.
#  * LONG_MIN_N: arming also needs a positive long-run unseen-day record (>= 15 trades), not only a good
#    recent streak. Neutral-to-slightly-lower on both data pulls; kept as a guard against lucky streaks.
#  * Z_SEL='auto' (haircut scaled for comparing 9 specialists) was worse on both pulls — not used.
# Results swing a lot with small changes in the signal set: re-run the study (stocklab-study workflow)
# before changing these, and judge on 190+ trades.
Z_SPEC = 1.0
Z_SEL = 1.0
ALPHA_SEL = 0.20
LONG_MIN_N = 15


def z_select(F, alpha=ALPHA_SEL):
    """One-sided normal quantile for comparing F specialists at family-wise level alpha (Šidák)."""
    from statistics import NormalDist
    F = max(int(F), 1)
    return float(NormalDist().inv_cdf((1 - alpha) ** (1.0 / F)))


def _lcb(n, s, q, z=Z_LCB):
    """Lower confidence bound of the mean R (vectorised); -inf where n < 2."""
    n = np.asarray(n, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = s / n
        var = np.maximum(q / n - mean ** 2, 0) * n / np.maximum(n - 1, 1)
        out = mean - z * np.sqrt(var / n)
    return np.where(n >= 2, out, -np.inf)


# ---------------------------------------------------------------------- proof gate and kill switch (Dec 2026)
# How a trading desk keeps a strategy on (ML4T: walk-forward, deflated Sharpe, cost feasibility, kill switch).
# Each specialist moves along a ladder:
#   Research — fewer than PROOF_MIN_N trades on days it was not tuned on: too little to judge
#   Paper    — enough trades, but the record fails the proof: its signals are shadow-traded only
#   Live     — the record passes the proof: it may be armed (it still needs the usual positive recent record)
#   Off      — the kill switch tripped on the trades it actually took; only the admin can switch it back on
# A year of INDstocks data (245 sessions, 22 Dec 2026): every family earned +0.02R to +0.04R before costs against
# ≈ 0.08R of costs at stops ≥ 0.8%, and the first-to-fire record (+0.04R on 57 trades) swung between −0.25R and
# +0.13R with small changes to the panel's windows — the gate exists so that kind of record cannot go live.
PROOF_MIN_N = 60         # unseen-day trades before a specialist leaves Research
PROOF_DSR = 0.90         # deflated Sharpe: probability the record beats the best of N specialists with no skill
PROOF_COST_X = 2.0       # R earned before costs must be at least this many times the R paid in costs
KILL_WIN = 60            # the kill switch looks at the last KILL_WIN trades actually taken…
KILL_DD_R = 8.0          # …and at the drop from the best point of everything taken since the last reset
LADDER = {"research": "Research", "paper": "Paper", "live": "Live", "off": "Off"}


def deflated_sharpe(sr, n_obs, n_trials, skew=0.0, kurt=3.0):
    """Probability that a per-trade Sharpe ratio `sr` over `n_obs` trades reflects real skill after picking the best of
    `n_trials` (Bailey & López de Prado; the ML4T deflated-Sharpe skill). Under no skill the spread of the trials'
    Sharpe ratios is about 1/√(n−1), which is what the expected maximum is scaled by."""
    from statistics import NormalDist
    nd = NormalDist()
    n_obs = int(n_obs)
    if n_obs < 3 or not np.isfinite(sr):
        return 0.0
    sr_std = 1.0 / math.sqrt(n_obs - 1)
    N = max(int(n_trials), 1)
    if N > 1:
        g = 0.5772156649
        e_max = sr_std * ((1 - g) * nd.inv_cdf(1 - 1 / N) + g * nd.inv_cdf(1 - 1 / (N * math.e)))
    else:
        e_max = 0.0
    se = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-9) / (n_obs - 1))
    return float(nd.cdf((sr - e_max) / se))


def proof(n, s, q, c, n_trials):
    """Ladder step from an unseen-day record: n trades, s = sum of R after costs, q = sum of R², c = sum of the cost
    in R. Returns (status, reasons, stats) with status 'research', 'paper' or 'live'."""
    n = int(n)
    if n < PROOF_MIN_N:
        return "research", [f"{n} trades on unseen days — needs {PROOF_MIN_N} before it can be judged"], dict(n=n)
    mean = s / n
    sd = math.sqrt(max(q / n - mean ** 2, 0) * n / (n - 1))
    sr = mean / sd if sd > 0 else 0.0
    dsr = deflated_sharpe(sr, n, n_trials)
    cost = c / n
    gross = mean + cost
    st = dict(n=n, net=mean, gross=gross, cost=cost, dsr=dsr, trials=int(n_trials))
    why = []
    if dsr < PROOF_DSR:
        why.append(f"{dsr * 100:.0f}% likely to be real"
                   + (f" after comparing {int(n_trials)} specialists" if n_trials > 1 else "")
                   + f" (needs {PROOF_DSR * 100:.0f}%)")
    if gross < PROOF_COST_X * cost:
        why.append(f"earns {gross:+.2f}R before costs against {cost:.2f}R of costs (needs {PROOF_COST_X:g}× its costs)")
    return ("paper" if why else "live"), why, st


def kill_check(r):
    """Kill switch on the trades a specialist actually took (since its last reset): the reason it trips, or None."""
    r = np.asarray(r, float)
    if len(r) >= KILL_WIN and r[-KILL_WIN:].sum() < 0:
        return f"its last {KILL_WIN} trades lost {r[-KILL_WIN:].sum():+.1f}R after costs"
    if len(r):
        cum = np.concatenate([[0.0], np.cumsum(r)])
        drop = float(cum.max() - cum[-1])
        if drop >= KILL_DD_R:
            return f"it is {drop:.1f}R below its best point (limit {KILL_DD_R:g}R)"
    return None


def panel(raw, today=None, minstop=PANEL_MINSTOP, has_idx=None, focus_n=None, cap=None, spec_win=None,
          chief_win=None, z_spec=None, z_sel=None, long_min=None, min_n_chief=None, fams=None, sides=None,
          exclude=PANEL_EXCLUDE, arm_z=None, cost_pct=0.10, proof_on=True, resets=None):
    """Run the panel over every session. Returns today's decision, each specialist's state and the walk-forward
    record of the panel vs the classic engine, or None if there are too few sessions.
    fams / sides narrow which specialists and which trade directions may be armed (learning-loop trials);
    `exclude` lists families that are never armed.
    arm_z is the haircut for arming in first-to-fire mode (None = Z_SEL, the Selector's own bar): a specialist is
    armed when mean − arm_z × standard error of its recent unseen-day R is above 0. 0 = a positive average after
    costs is enough. The recent-trades and long-run-record guards apply either way.
    proof_on: a specialist may be picked or armed only while its whole unseen-day record passes `proof` (Live), and
    the kill switch watches what it actually traded. cost_pct (the engine's round-trip cost, % of price) splits each R
    into before-cost and cost parts. resets: {family: 'YYYY-MM-DD'} — the day the admin switched a killed specialist
    back on; its kill-switch record starts again from that day."""
    if raw is None or raw.empty:
        return None
    SPEC_WIN_ = int(spec_win or SPEC_WIN)
    CHIEF_WIN_ = int(chief_win or CHIEF_WIN)
    Z_SPEC_ = float(Z_SPEC if z_spec is None else z_spec)
    LONG_MIN_ = int(LONG_MIN_N if long_min is None else long_min)
    MIN_N_CHIEF_ = int(MIN_N_CHIEF if min_n_chief is None else min_n_chief)
    raw = raw.reset_index(drop=True)
    days_all = sorted(raw.day.unique())
    today = today or days_all[-1]
    days = [d for d in days_all if str(d) < str(today)]       # decisions never use the day being decided
    D = len(days)
    if D < SPEC_WIN_ + 5:
        return None
    di = {d: i for i, d in enumerate(days)}
    keep = raw.day.map(di).notna().values
    raw = raw[keep].reset_index(drop=True)
    dix = raw.day.map(di).astype(int).values
    has_idx = raw.nwith.notna().any() if has_idx is None else has_idx
    sp_all = raw.stop_pct.values.astype(float)
    cost_all = np.where(sp_all > 0, float(cost_pct) / np.where(sp_all > 0, sp_all, 1.0), 0.0)   # cost of a trade in R

    def daily(ix, rr):
        r = raw[f"r{rr:g}"].values[ix]
        d = dix[ix]
        return (np.bincount(d, minlength=D).astype(float), np.bincount(d, r, D), np.bincount(d, r * r, D),
                np.bincount(d, (r > 0).astype(float), D))

    def dcost(ix):
        return np.bincount(dix[ix], cost_all[ix], D)

    def cum(a):
        return np.concatenate([np.zeros(a.shape[:-1] + (1,)), np.cumsum(a, axis=-1)], axis=-1)

    specs = {}
    sides_ = [x for x in SIDES if not sides or x in sides]
    for fam, sub in raw.groupby("fam", sort=False):
        if fam in (exclude or ()) or (fams and fam not in fams):
            continue
        cand, cvi, N, S, Q, W, C = [], [], [], [], [], [], []
        for vi, s2 in sub.groupby("vi"):
            prm = FAMILIES[fam][2][vi]
            side, rv, nw, sp = s2.side.values, np.nan_to_num(s2.relvol.values, nan=0), s2.nwith.values, s2.stop_pct.values
            ns_ = s2.nstrong.values if "nstrong" in s2 else np.full(len(s2), None)
            nb_ = s2.nbroad.values if "nbroad" in s2 else np.full(len(s2), None)
            for sd, nf, rl in product(sides_, NIFTY if has_idx else ["any"], RELVOL):
                m = sp >= minstop
                if sd != "both":
                    m &= side == (1 if sd == "long" else -1)
                if nf != "any":
                    m &= market_mask(nf, nw, ns_, nb_)
                if rl:
                    m &= rv >= rl
                ix = s2.index.values[m]
                if len(ix) < MIN_N_SPEC:
                    continue
                cc = dcost(ix)
                for rr in PANEL_RRS:
                    n, s_, q, w = daily(ix, rr)
                    cand.append(dict(fam=fam, prm=prm, side=sd, nifty=nf, relvol=rl, minstop=minstop, rr=rr))
                    cvi.append(int(vi))
                    N.append(n), S.append(s_), Q.append(q), W.append(w), C.append(cc)
        if cand:
            specs[fam] = dict(cand=cand, vi=cvi, N=np.array(N), S=np.array(S), Q=np.array(Q), W=np.array(W),
                              C=np.array(C))
    if not specs:
        return None

    # specialists: tune on the trailing SPEC_WIN_ sessions, act on the next one
    fams = list(specs)
    F = len(fams)
    rec = {k: np.zeros((F, D)) for k in "nsqwc"}
    pick_ix = np.full((F, D + 1), -1)
    for f, fam in enumerate(fams):
        sp_ = specs[fam]
        cN, cS, cQ = cum(sp_["N"]), cum(sp_["S"]), cum(sp_["Q"])
        for d in range(SPEC_WIN_, D + 1):
            a = d - SPEC_WIN_
            n, s_, q = cN[:, d] - cN[:, a], cS[:, d] - cS[:, a], cQ[:, d] - cQ[:, a]
            sc = np.where(n >= MIN_N_SPEC, _lcb(n, s_, q, Z_SPEC_), -np.inf)
            if not np.isfinite(sc).any():
                continue
            k = int(np.argmax(sc))
            pick_ix[f, d] = k
            if d < D:
                rec["n"][f, d], rec["s"][f, d] = sp_["N"][k, d], sp_["S"][k, d]
                rec["q"][f, d], rec["w"][f, d] = sp_["Q"][k, d], sp_["W"][k, d]
                rec["c"][f, d] = sp_["C"][k, d]

    # Selector: compare specialists on their own out-of-sample records, pick one or stand aside
    cn, cs, cq = cum(rec["n"]), cum(rec["s"]), cum(rec["q"])
    start = SPEC_WIN_ + 5
    choice = np.full(D + 1, -1)
    trail = np.full((F, D + 1), -np.inf)
    zs_ = Z_SEL if z_sel is None else z_sel
    ZS = z_select(F) if zs_ == "auto" else float(zs_)
    ZA = ZS if arm_z is None else float(arm_z)
    trail_arm = np.full((F, D + 1), -np.inf)
    # proof ladder, decided each morning from the whole unseen-day record before that morning
    cc_ = cum(rec["c"])
    ladder = np.full((F, D + 1), "research", dtype=object)
    ladder_why = {}
    for d in range(start, D + 1):
        for f in range(F):
            st_, why_, ps_ = proof(cn[f, d] - cn[f, SPEC_WIN_], cs[f, d] - cs[f, SPEC_WIN_], cq[f, d] - cq[f, SPEC_WIN_],
                                   cc_[f, d] - cc_[f, SPEC_WIN_], F)
            ladder[f, d] = st_
            if d == D:
                ladder_why[f] = (why_, ps_)
    live_ok = ladder == "live"
    for d in range(start, D + 1):
        a = max(SPEC_WIN_, d - CHIEF_WIN_)
        n, s_, q = cn[:, d] - cn[:, a], cs[:, d] - cs[:, a], cq[:, d] - cq[:, a]
        ok = (n >= MIN_N_CHIEF_) & (pick_ix[:, d] >= 0)
        if LONG_MIN_:              # the long-run unseen-day record must be positive too, not just the recent streak
            ln_ = cn[:, d] - cn[:, SPEC_WIN_]
            ls_ = cs[:, d] - cs[:, SPEC_WIN_]
            ok &= (ln_ >= LONG_MIN_) & (ls_ > 0)
        if proof_on:
            ok &= live_ok[:, d]
        sc = np.where(ok, _lcb(n, s_, q, ZS), -np.inf)
        trail[:, d] = sc
        trail_arm[:, d] = np.where(ok, _lcb(n, s_, q, ZA), -np.inf)
        k = int(np.argmax(sc))
        if np.isfinite(sc[k]) and sc[k] > 0:
            choice[d] = k

    test = list(range(start, D))
    pn = np.array([rec["n"][choice[d], d] if choice[d] >= 0 else 0 for d in test])
    ps = np.array([rec["s"][choice[d], d] if choice[d] >= 0 else 0 for d in test])
    pw = np.array([rec["w"][choice[d], d] if choice[d] >= 0 else 0 for d in test])

    def summ(n, s_, w):
        N_ = float(np.sum(n))
        return dict(n=int(N_), exp=float(np.sum(s_) / N_) if N_ else np.nan, win=float(np.sum(w) / N_) if N_ else np.nan,
                    total=float(np.sum(s_)))
    record = summ(pn, ps, pw)
    record.update(days=len(test), aside_days=int(sum(choice[d] < 0 for d in test)),
                  first=str(days[start]) if test else None, last=str(days[D - 1]))
    # the classic engine on the same days, for comparison
    cm = ((raw.fam == "orb") & (raw.vi == 0)) | ((raw.fam == "vwap") & (raw.vi == 0))
    cm &= (raw.side == 1) & (np.nan_to_num(raw.relvol.values, nan=0) >= 1.5)
    cix = np.where(cm.values)[0]
    bn, bs, bq, bw = daily(cix, 2.0)
    base = summ(bn[start:D], bs[start:D], bw[start:D])
    # the classic engine is held to the same proof (one engine, so nothing to deflate for)
    c_st, c_why, c_ps = proof(bn[start:D].sum(), bs[start:D].sum(), bq[start:D].sum(), dcost(cix)[start:D].sum(), 1)
    base.update(ladder=c_st, ladder_why=c_why, proof=c_ps)
    curve = pd.DataFrame({"day": [str(days[d]) for d in test], "Panel": np.cumsum(ps), "Classic engine": np.cumsum(bs[start:D]),
                          "picked": [FAMILIES[fams[choice[d]]][0] if choice[d] >= 0 else "stand aside" for d in test]})

    rows = []
    for f, fam in enumerate(fams):
        k = pick_ix[f, D]
        sp_ = specs[fam]
        mine = [d for d in test if choice[d] == f]
        own = summ(rec["n"][f, start:D], rec["s"][f, start:D], rec["w"][f, start:D])
        a = max(SPEC_WIN_, D - CHIEF_WIN_)
        tn, ts_ = cn[f, D] - cn[f, a], cs[f, D] - cs[f, a]
        rows.append(dict(fam=fam, name=FAMILIES[fam][0], spec=sp_["cand"][k] if k >= 0 else None,
                         label=label(sp_["cand"][k]) if k >= 0 else "— no eligible variant",
                         trail_n=int(tn), trail_exp=float(ts_ / tn) if tn else np.nan,
                         trail_lcb=float(trail[f, D]) if np.isfinite(trail[f, D]) else np.nan,
                         rec_n=own["n"], rec_exp=own["exp"], rec_win=own["win"], chosen_days=len(mine),
                         selected=bool(choice[D] == f)))
    spec_tab = pd.DataFrame(rows).sort_values(["selected", "trail_lcb"], ascending=False, na_position="last")

    # ---- execution-faithful records: only the focus stocks, earliest signal per stock, at most `cap` a day.
    # "First to fire" arms every specialist whose record (as known that morning) is positive after the haircut;
    # "Selector, capped" is the one-pick panel under the same limits, so the two compare like for like.
    fset = set(focus_symbols(raw.symbol.unique(), focus_n)) if focus_n else None
    by_day = {d: np.where(dix == d)[0] for d in range(D)}
    sym_a, i_a, side_a = raw.symbol.values, raw.i.values, raw.side.values
    rv_a, nw_a, sp_a, vi_a = np.nan_to_num(raw.relvol.values, nan=0), raw.nwith.values, raw.stop_pct.values, raw.vi.values
    fam_a = raw.fam.values
    ns_a = raw.nstrong.values if "nstrong" in raw else np.full(len(raw), None)
    nb_a = raw.nbroad.values if "nbroad" in raw else np.full(len(raw), None)

    def rows_for(f, d):
        k = pick_ix[f, d]
        sp_ = specs[fams[f]]
        c = sp_["cand"][k]
        ix = by_day.get(d, np.array([], int))
        m = (fam_a[ix] == c["fam"]) & (vi_a[ix] == sp_["vi"][k]) & (sp_a[ix] >= c["minstop"])
        if c["side"] != "both":
            m &= side_a[ix] == (1 if c["side"] == "long" else -1)
        if c["nifty"] != "any":
            m &= market_mask(c["nifty"], nw_a[ix], ns_a[ix], nb_a[ix])
        if c["relvol"]:
            m &= rv_a[ix] >= c["relvol"]
        if fset is not None:
            m &= np.isin(sym_a[ix], list(fset))
        ix = ix[m]
        return [(sym_a[j], int(i_a[j]), float(trail_arm[f, d]), float(raw[f"r{c['rr']:g}"].values[j]), fams[f]) for j in ix]

    fidx = {fam: f for f, fam in enumerate(fams)}
    reset_ix = {}
    for fam, day_ in (resets or {}).items():
        if fam in fidx:
            reset_ix[fidx[fam]] = next((d for d in range(D) if str(days[d]) >= str(day_)), D)

    def executed(armed_by_day):
        """Trades the live book would have taken, day by day, with each specialist's kill switch watching only the
        trades it actually took. Returns (record, cumulative R, kill state at today's open {f: (day, reason)})."""
        n_, s_, w_, daily_r, used = [], [], [], [], {}
        hist, off = {f: [] for f in range(F)}, {}
        for d in test:
            for f, ri in reset_ix.items():
                if ri == d:
                    hist[f], _ = [], off.pop(f, None)
            armed_d = [f for f in armed_by_day(d) if not (proof_on and f in off)]
            cands = [x for f in armed_d for x in rows_for(f, d)]
            cands.sort(key=lambda x: (x[1], -x[2]))
            seen, took = set(), []
            for x in cands:
                if x[0] in seen:
                    continue
                seen.add(x[0])
                took.append(x)
                if cap and len(took) >= cap:
                    break
            rr_ = [x[3] for x in took]
            for x in took:
                used[x[4]] = used.get(x[4], 0) + 1
                hist[fidx[x[4]]].append(x[3])
            for f in {fidx[x[4]] for x in took}:
                why_k = kill_check(hist[f])
                if why_k and f not in off:
                    off[f] = (str(days[d]), why_k)
            n_.append(len(rr_)), s_.append(sum(rr_)), w_.append(sum(r > 0 for r in rr_)), daily_r.append(sum(rr_))
        for f, ri in reset_ix.items():
            if ri >= D:                       # switched back on today, after the last session in the record
                off.pop(f, None)
        out = summ(np.array(n_), np.array(s_), np.array(w_))
        out.update(days=len(test), idle_days=int(sum(1 for n in n_ if n == 0)),
                   by_fam={FAMILIES[k][0]: v for k, v in sorted(used.items(), key=lambda kv: -kv[1])})
        return out, (np.cumsum(daily_r) if daily_r else np.array([])), off

    def armed_at(d):
        return [f for f in range(F) if pick_ix[f, d] >= 0 and np.isfinite(trail_arm[f, d]) and trail_arm[f, d] > 0]
    race, race_cum, race_off = executed(armed_at)
    sel_cap, sel_cum, sel_off = executed(lambda d: [choice[d]] if choice[d] >= 0 else [])
    if len(curve):
        curve["First to fire"] = race_cum
        curve["Selector (capped)"] = sel_cum
    def kill_txt(off, f):
        return f"since {off[f][0]}: {off[f][1]}" if f in off else ""
    by_fam = {fams[f]: f for f in range(F)}
    spec_tab["ladder"] = spec_tab.fam.map(lambda x: ladder[by_fam[x], D])
    spec_tab["ladder_why"] = spec_tab.fam.map(lambda x: "; ".join(ladder_why.get(by_fam[x], ([], {}))[0]))
    spec_tab["proof"] = spec_tab.fam.map(lambda x: ladder_why.get(by_fam[x], ([], {}))[1])
    spec_tab["killed_race"] = spec_tab.fam.map(lambda x: kill_txt(race_off, by_fam[x]))
    spec_tab["killed_sel"] = spec_tab.fam.map(lambda x: kill_txt(sel_off, by_fam[x]))
    armed = []
    for f in sorted(armed_at(D), key=lambda f: -trail_arm[f, D]):
        if proof_on and f in race_off:        # kill switch: no longer armed until the admin switches it back on
            continue
        c = specs[fams[f]]["cand"][pick_ix[f, D]]
        a = max(SPEC_WIN_, D - CHIEF_WIN_)
        tn, ts_ = cn[f, D] - cn[f, a], cs[f, D] - cs[f, a]
        armed.append(dict(fam=fams[f], name=FAMILIES[fams[f]][0], spec=c, label=label(c), lcb=float(trail_arm[f, D]),
                          trail_exp=float(ts_ / tn) if tn else np.nan, trail_n=int(tn)))
    pick = None
    if choice[D] >= 0 and not (proof_on and choice[D] in sel_off):
        r0 = spec_tab.iloc[0]
        pick = dict(fam=r0.fam, name=r0["name"], spec=r0.spec, label=r0.label, lcb=r0.trail_lcb, trail_exp=r0.trail_exp,
                    trail_n=int(r0.trail_n), rules=describe(r0.spec))
    race["daily"] = [float(x) for x in np.diff(np.concatenate([[0.0], race_cum]))] if len(race_cum) else []
    return dict(pick=pick, specialists=spec_tab, record=record, base=base, curve=curve, sessions=D,
                today=str(today), minstop=minstop, n_candidates=int(sum(len(v["cand"]) for v in specs.values())),
                armed=armed, race=race, sel_capped=sel_cap, focus=sorted(fset) if fset else None, cap=cap,
                proof_on=bool(proof_on), n_live=int(sum(live_ok[:, D])),
                killed=dict(race={fams[f]: v for f, v in race_off.items()}, selector={fams[f]: v for f, v in sel_off.items()}),
                settings=dict(spec_win=SPEC_WIN_, chief_win=CHIEF_WIN_, z_spec=Z_SPEC_, z_sel=round(ZS, 2),
                              long_min=LONG_MIN_, min_n_chief=MIN_N_CHIEF_, arm_z=round(ZA, 2)))


def race_trusted(res, min_trades=20):
    """First-to-fire signals count as recommendations only when its own capped walk-forward record is positive."""
    return bool(res and res.get("armed") and res["race"]["n"] >= min_trades and res["race"]["exp"] > 0)


def panel_trusted(res, min_trades=20):
    """The panel's picks are only treated as real recommendations when its own walk-forward record is positive."""
    return bool(res and res["pick"] and res["record"]["n"] >= min_trades and res["record"]["exp"] > 0)


def live_overlay(cfg, res):
    """What the panel adds to the saved settings for a session: the armed specialists (race mode) or the Selector's
    pick. The app applies it to today's settings, and the learning loop applies it to every trial — race and pick
    are never saved, so without it a race-mode trial was scored on the classic engine."""
    if not cfg.get("panel") or not res:
        return {}
    if cfg.get("panel_mode", "race") == "race":
        if not res.get("armed"):
            return {}
        return {"strategy": None, "race": [dict(spec=a["spec"], label=a["label"], name=a["name"], lcb=round(a["lcb"], 4))
                                           for a in res["armed"]]}
    return {"strategy": res["pick"]["spec"]} if res.get("pick") else {}


def panel_stands_aside(cfg, res):
    """True when the panel is switched on but has nothing to trade today (not built yet, failed, or no specialist /
    pick reliably positive). The live engine must then stand aside — never fall back to the classic ORB + VWAP engine,
    whose VWAP pullback the panel excludes for its ≈ 0.2% stops (7 Dec 2026: three such buys, two stop-outs)."""
    return bool(cfg.get("panel")) and not live_overlay(cfg, res)


VARIANT_MIN_TRADES = 20
VARIANT_MARGIN = 0.02      # R per session a variant must add in each half of the test days


def variant_better(live_daily, var_daily, margin=VARIANT_MARGIN):
    """A panel variant counts as better only if it beats the live panel by `margin` R per session in BOTH halves of
    the walk-forward test days (same rule as the learning loop's history gate)."""
    a, b = np.asarray(live_daily, float), np.asarray(var_daily, float)
    n = min(len(a), len(b))
    if n < 6:
        return False
    a, b = a[-n:], b[-n:]
    h = n // 2
    return bool((b[:h] - a[:h]).mean() >= margin and (b[h:] - a[h:]).mean() >= margin)


VARIANTS = [   # (id, change, panel kwargs, title, reason)
    ("Panel:fams:rs", {"panel_fams": ["rs"]}, dict(fams=["rs"]), "Arm only the relative-strength specialist",
     "Relative strength was the only family close to break-even after costs across 34,583 study signals "
     "(19 Nov 2026), with the short side the strongest."),
    ("Panel:sides:short", {"panel_sides": ["short"]}, dict(sides=["short"]), "Let the specialists trade the short side only",
     "Short signals beat long ones in every family before costs on the 19 Nov study (+0.09R vs −0.02R per trade)."),
]


def variant_proposals(raw, live, cfg, today=None, focus_n=None, cap=None, runner=None):
    """Learning-loop trials for narrower panels (REL-STR only, shorts only). A trial is proposed only when the
    variant's own capped walk-forward record (days it was never tuned on) is positive over enough trades and beats
    the live panel in both halves of those days. Nothing changes until a human approves it in the loop.
    runner(change) -> panel result lets the app reuse its cached panels; by default the panel is run here."""
    if not live or not cfg.get("panel") or (runner is None and (raw is None or raw.empty)):
        return []
    lr = live.get("race") or {}
    out = []
    for pid, change, kw, title, reason in VARIANTS:
        if all(cfg.get(k) == v for k, v in change.items()):
            continue
        res = runner(change) if runner else panel(raw, today=today, focus_n=focus_n, cap=cap, **kw)
        vr = (res or {}).get("race") or {}
        if not vr.get("n") or vr["n"] < VARIANT_MIN_TRADES or not (vr["exp"] > 0):
            continue
        if not variant_better(lr.get("daily") or [0.0] * len(vr.get("daily") or []), vr.get("daily") or []):
            continue
        why = (f"{reason} Run walk-forward over {vr['days']} sessions it never tuned on, capped like the live book: "
               f"{vr['n']} trades, won {vr['win'] * 100:.0f}%, {vr['exp']:+.2f}R per trade ({vr['total']:+.1f}R) vs "
               f"{lr.get('exp', float('nan')):+.2f}R per trade ({lr.get('total', 0):+.1f}R) for the live panel — better in "
               "both halves of those days. The learning loop shadow-trades it on new sessions before it can be approved.")
        out.append(dict(id=pid, agent="Selector", title=title, why=why, change=dict(change), whatif=False))
    return out


def panel_proposal(res, cfg):
    if not res or cfg.get("panel"):
        return None
    r, b = res["record"], res["base"]
    if r["n"] < 20 or not (r["exp"] > 0) or not (r["exp"] >= (b["exp"] if b["n"] else -9) + 0.05):
        return None
    why = (f"{len(FAMILIES)} specialist sub-agents (one per setup family) tune themselves daily on the last {SPEC_WIN} sessions, and "
           f"the Selector picks the specialist with the best confidence-adjusted record — or stands aside. Run "
           f"walk-forward over {r['days']} sessions it never peeked at: {r['n']} trades, won {r['win'] * 100:.0f}%, "
           f"{r['exp']:+.2f}R per trade ({r['total']:+.1f}R total), standing aside on {r['aside_days']} days — vs "
           f"{b['exp']:+.2f}R for the classic engine on the same days. All stops ≥ {res['minstop']:g}% so costs stay small. "
           f"Approving lets the panel choose the strategy each morning; trades are held to stop, target or 15:15, as tested.")
    return dict(id="Panel:on", agent="Selector", title="Let the recommendation panel pick the strategy each day",
                why=why, change={"panel": True, "paper_window_min": 0, "exit_policy": "fixed"}, whatif=False)
