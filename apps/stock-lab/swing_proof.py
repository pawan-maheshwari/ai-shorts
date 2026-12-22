"""
SWING PROOF — the same strict proof ladder the intraday desk uses, for daily-chart swing setups (Swing mode).

Swing best practice built in (India trading skills: backtest-lab, position-sizing, trading-costs, event-calendar):
  • Decide on the daily close, fill at the next session's open — never at the close that produced the signal.
  • Stops rest in the market overnight: a gap below the stop fills at the open (the gap loss is counted in full).
    A day that touches both stop and target counts as the stop. A plan whose stop is already above the next open
    is not entered.
  • Delivery costs: STT 0.1% each side, stamp duty, exchange and DP charges ≈ 0.24% a round trip, plus about
    0.05% slippage on each fill → COST_PCT = 0.35% of the entry price, charged in R.
  • Long only (an Indian cash-market short has to be closed the same day; multi-day shorts need futures).
  • Event risk: whether a results board meeting fell inside the holding window is recorded per trade, so the
    veto "don't hold through results" can be judged on its own record.

Setups (all long, daily bars):
  pullback  pullback to the 20-day EMA in an uptrend           (existing swing agent)
  breakout  20-day breakout on 1.5× volume                      (existing swing agent)
  rsi2      2-day RSI below 10 above the 200-day average        (existing swing agent)
  hi52      new 52-week closing high on 1.5× volume in an uptrend, trailed out
  donchian  55-day breakout above the 200-day average, trailed out on the 20-day low
  momentum  weekly top 10 by six-month return (skipping the last week) above the 200-day average, out when it
            drops out of the top 30
  pead      results-day reaction: up 4%+ on 2× volume closing near the high, within 2 sessions of a results meeting
  delivery  delivery % at 1.5× its 20-day average on a 2%+ up day above the 50-day average (needs NSE delivery data)

Proof (identical rules to research.proof): every setup has a handful of exit/filter variants. Walk forward one
quarter (63 sessions) at a time: on the trades that had closed before the quarter starts (up to two years back),
each setup picks its variant with the best mean minus one standard error (at least 20 trades); only that variant's
trades in the next quarter count as unseen. A setup leaves Research at 60 unseen trades, and goes Live only if the
deflated Sharpe (after comparing every variant of every setup) is at least 90% and it earns at least twice its
costs before costs. Nothing goes live as a recommendation without the admin's approval.

Educational tool. Not investment advice.
"""
import math

import numpy as np
import pandas as pd

import research as rs
import swing as sw

COST_PCT = 0.35          # % of entry per delivery round trip (charges ≈ 0.24% + slippage ≈ 0.05% per fill)
MAX_STOP = 0.10
ATR_MULT = 2.0
WARMUP = 252             # sessions before the first signal (52-week high needs a year)
QUARTER = 63
TRAIN_Q = 4              # quarters of trades a setup needs before its first unseen quarter
TRAIN_LOOKBACK = 504     # sessions of closed trades the walk-forward choice looks back over
MIN_N_PICK = 20
GAP_ALERT = 0.03         # a gap of 3%+ through the stop is reported as an overnight shock

SETUPS = {
    "pullback": ("Pullback", "Pullback to the 20-day EMA inside an uptrend"),
    "breakout": ("Breakout", "20-day breakout on 1.5× volume"),
    "rsi2": ("RSI-2 dip", "Sharp 2-day dip (RSI-2 < 10) above the 200-day average"),
    "hi52": ("52-week high", "New 52-week high on 1.5× volume in an uptrend, trailed out"),
    "donchian": ("55-day trend", "55-day breakout above the 200-day average, out on the 20-day low"),
    "momentum": ("Momentum top 10", "Weekly top 10 by 6-month return above the 200-day average, out of the top 30"),
    "pead": ("Results drift", "Up 4%+ on 2× volume near the high within 2 sessions of results"),
    "delivery": ("Delivery surge", "Delivery % at 1.5× normal on a 2%+ up day above the 50-day average"),
}
EXISTING = ("pullback", "breakout", "rsi2")


def variants():
    """{setup: [variant dict]} — the small grid each setup chooses from walk-forward."""
    out = {}
    for s in ("pullback", "breakout", "pead", "delivery"):
        out[s] = [dict(exit="fixed", hold=h, rr=r, mkt=m) for h in (10, 20) for r in (2.0, 3.0) for m in ("any", "50", "200")]
    out["rsi2"] = [dict(exit=e, hold=h, rr=r, mkt=m) for e, h, r in (("fixed", 5, 2.0), ("fixed", 10, 2.0),
                                                                     ("sma5", 10, 0.0), ("sma5", 5, 0.0))
                   for m in ("any", "50", "200")]
    for s, trails in (("hi52", ("sma50", "low20")), ("donchian", ("low20", "sma50")), ("momentum", ("rank30", "sma50"))):
        out[s] = [dict(exit=t, hold=h, rr=0.0, mkt=m) for t in trails for h in (40, 60) for m in ("any", "200")]
    return out


DEFAULT = dict(exit="fixed", hold=sw.HOLD, rr=sw.RR, mkt="any")     # today's live swing settings


def vkey(v):
    return f"{v['exit']}/{v['hold']}/{v['rr']:g}/{v['mkt']}"


def vlabel(v):
    ex = {"fixed": (f"target {v['rr']:g}R" if v["rr"] else "no target"), "sma5": "out above the 5-day average",
          "sma50": "out below the 50-day average", "low20": "out below the 20-day low",
          "rank30": "out of the top 30"}[v["exit"]]
    mk = {"any": "any market", "50": "Nifty above its 50-day", "200": "Nifty above its 200-day"}[v["mkt"]]
    return f"{ex} · up to {v['hold']} sessions · {mk}"


# ----------------------------------------------------------------------------- data
def adjust(daily):
    """NSE bhavcopy rows → {symbol: OHLCV frame} back-adjusted for splits and bonuses. NSE sets PREV_CLOSE to the
    adjusted base price on an ex-date, so prev_close / yesterday's close is the adjustment factor."""
    out = {}
    d = daily.copy()
    d["date"] = pd.to_datetime(d["date"])
    for sym, g in d.sort_values("date").groupby("symbol"):
        g = g.dropna(subset=["open", "high", "low", "close"])
        g = g[(g.close > 0) & (g.open > 0)]
        if len(g) < WARMUP + 20:
            continue
        f = (g.prev_close / g.close.shift(1)).fillna(1.0).values
        f = np.where((np.abs(f - 1) > 0.002) & (f > 0.05) & (f < 20), f, 1.0)
        mult = np.ones(len(g))                                    # factor applies to every day BEFORE the ex-date
        acc = 1.0
        for k in range(len(g) - 1, -1, -1):
            mult[k] = acc
            acc *= f[k]
        fr = pd.DataFrame(dict(Open=g.open.values * mult, High=g.high.values * mult, Low=g.low.values * mult,
                               Close=g.close.values * mult, Volume=g.volume.values / mult), index=g.date.values)
        if "deliv_per" in g:
            fr["Deliv"] = pd.to_numeric(g.deliv_per, errors="coerce").values
        out[sym] = fr[~fr.index.duplicated()]
    return out


def nifty_frame(nifty):
    n = nifty.copy()
    n["date"] = pd.to_datetime(n["date"])
    n = n.drop_duplicates("date").set_index("date").sort_index()
    c = pd.to_numeric(n["close"], errors="coerce")
    return pd.DataFrame(dict(Close=c))


def results_map(results):
    """{symbol: sorted array of results meeting dates}."""
    if results is None or not len(results):
        return {}
    r = results[results.results.astype(str).str.lower().isin(("true", "1"))].copy()
    r["date"] = pd.to_datetime(r["date"], errors="coerce")
    return {s: np.sort(g.date.dropna().values) for s, g in r.groupby("symbol")}


# ----------------------------------------------------------------------------- signals
def momentum_ranks(data):
    """Weekly ranks (1 = strongest) by 6-month return skipping the last week, among stocks above their 200-day
    average; NaN on other days and for stocks outside the trend filter."""
    closes = pd.DataFrame({s: g.Close for s, g in data.items()}).sort_index()
    ret = closes.shift(5) / closes.shift(131) - 1
    up = closes > closes.rolling(200).mean()
    wk = pd.Series(closes.index, index=closes.index)
    last_of_week = wk.groupby(closes.index.to_period("W")).transform("max") == wk
    r = ret.where(up).rank(axis=1, ascending=False)
    return r.where(np.repeat(last_of_week.values[:, None], r.shape[1], axis=1))


def signals(g, f, sym, mkt, ranks=None, res_dates=None):
    """{setup: (signal bool array, stop array, exit-signal arrays by exit kind)} for one stock."""
    c, h, l_, v = g.Close.values, g.High.values, g.Low.values, g.Volume.values
    n = len(g)
    atr = f.atr.values
    base_stop = c - ATR_MULT * atr
    hh252 = pd.Series(h).shift(1).rolling(252).max().values
    hh55 = pd.Series(h).shift(1).rolling(55).max().values
    ll20 = pd.Series(l_).shift(1).rolling(20).min().values
    sma5 = pd.Series(c).rolling(5).mean().values
    sma50, sma200 = f.sma50.values, f.sma200.values
    vol20 = f.vol20.values
    with np.errstate(invalid="ignore"):
        up200 = c > sma200
        trend = up200 & (sma50 > sma200)
        sig = {
            "pullback": f.pullback.fillna(False).values.astype(bool),
            "breakout": f.breakout.fillna(False).values.astype(bool),
            "rsi2": f.rsi2_sig.fillna(False).values.astype(bool),
            "hi52": trend & (c > hh252) & (v >= 1.5 * vol20),
            "donchian": up200 & (c > hh55),
        }
        rng_ok = c >= l_ + 0.67 * (h - l_)
        prev = np.r_[np.nan, c[:-1]]
        day_ret = c / prev - 1
        if ranks is not None and sym in ranks:
            rk = ranks[sym].reindex(g.index).values
            sig["momentum"] = rk <= 10
            out30 = (rk > 30) | (np.isnan(rk) & ~np.isnan(ranks[sym].reindex(g.index).ffill().values) & ~up200)
        else:
            sig["momentum"] = np.zeros(n, bool)
            out30 = np.zeros(n, bool)
        pead = np.zeros(n, bool)
        pead_stop = base_stop.copy()
        if res_dates is not None and len(res_dates):
            pos = np.searchsorted(g.index.values, res_dates)        # first session on/after each meeting date
            near = np.zeros(n, bool)
            for p in pos:
                for k in (p, p + 1):
                    if 0 <= k < n:
                        near[k] = True
            pead = near & (day_ret >= 0.04) & (v >= 2 * vol20) & rng_ok
            pead_stop = np.where(pead, l_ * 0.998, base_stop)
        sig["pead"] = pead
        if "Deliv" in g:
            dl = g.Deliv.values.astype(float)
            dl20 = pd.Series(dl).shift(1).rolling(20).mean().values
            sig["delivery"] = (dl >= 1.5 * dl20) & (day_ret >= 0.02) & (c > sma50) & (c >= l_ + 0.7 * (h - l_))
        else:
            sig["delivery"] = np.zeros(n, bool)
        exits = {"sma5": c > sma5, "sma50": c < sma50, "low20": c < ll20, "rank30": out30}
    mk = {"any": np.ones(n, bool)}
    if mkt is not None:
        nc = mkt.Close.reindex(g.index).ffill()
        mk["50"] = (nc > mkt.Close.rolling(50).mean().reindex(g.index).ffill()).values
        mk["200"] = (nc > mkt.Close.rolling(200).mean().reindex(g.index).ffill()).values
    else:
        mk["50"] = mk["200"] = np.ones(n, bool)
    stops = {s: base_stop for s in sig}
    stops["pead"] = pead_stop
    return sig, stops, exits, mk


def simulate(o, h, l_, c, i, stop, rr, hold, exit_sig=None, cost_pct=COST_PCT):
    """One long trade from signal bar i (entry at bar i+1's open). None if it cannot be entered."""
    n = len(o)
    if i + 1 >= n:
        return None
    entry = float(o[i + 1])
    if not (entry > 0) or not np.isfinite(stop) or entry <= stop:          # gapped below the plan's stop: skip
        return None
    stop = max(float(stop), entry * (1 - MAX_STOP))
    risk = entry - stop
    target = entry + rr * risk if rr else np.inf
    cost_r = cost_pct / 100 * entry / risk
    last = min(i + hold, n - 1)
    for j in range(i + 1, last + 1):
        if j > i + 1 and o[j] <= stop:
            return entry, risk, float(o[j]), j, "gap", cost_r
        if l_[j] <= stop:
            return entry, risk, stop, j, "stop", cost_r
        if j > i + 1 and o[j] >= target:
            return entry, risk, float(o[j]), j, "target", cost_r
        if h[j] >= target:
            return entry, risk, target, j, "target", cost_r
        if exit_sig is not None and exit_sig[j] and j < last:
            return entry, risk, float(o[j + 1]), j + 1, "trail", cost_r
    if last < i + hold:
        return None                                                      # still open at the end of the data
    return entry, risk, float(c[last]), last, "time", cost_r


def replay(data, mkt=None, results=None, setups=None, grid=None, cost_pct=COST_PCT):
    """Every signal of every setup × variant, one position per stock per variant at a time. DataFrame of trades."""
    grid = grid or variants()
    use = [s for s in SETUPS if (setups is None or s in setups) and s in grid]
    ranks = momentum_ranks(data) if "momentum" in use else None
    rmap = results_map(results)
    rows = []
    for sym, g in data.items():
        if sym == sw.BENCH or len(g) < WARMUP + 2:
            continue
        f = sw.features(g)
        sig, stops, exits, mk = signals(g, f, sym, mkt, ranks, rmap.get(sym))
        o, h, l_, c = (g[k].values.astype(float) for k in ("Open", "High", "Low", "Close"))
        idx = g.index
        rd = rmap.get(sym)
        for s in use:
            cand = np.flatnonzero(sig[s][WARMUP:]) + WARMUP
            if not len(cand):
                continue
            for v in grid[s]:
                ex = exits.get(v["exit"]) if v["exit"] != "fixed" else None
                m = mk[v["mkt"]]
                busy = -1
                for i in cand:
                    if i <= busy or not m[i]:
                        continue
                    t = simulate(o, h, l_, c, i, stops[s][i], v["rr"], v["hold"], ex, cost_pct)
                    if t is None:
                        continue
                    entry, risk, px, j, why, cost_r = t
                    gross = (px - entry) / risk
                    # results meeting inside the PLANNED hold (known at entry: boards announce the date in
                    # advance). Judging by the actual hold would only count trades that survived until results.
                    jp = min(i + v["hold"], len(idx) - 1)
                    res_in = bool(rd is not None and len(rd) and
                                  ((rd > idx[i].to_datetime64()) & (rd <= idx[jp].to_datetime64())).any())
                    rows.append((s, vkey(v), sym, idx[i], idx[j], j - i, why, gross, cost_r, gross - cost_r,
                                 risk / entry, res_in, why == "gap" and (entry - risk - px) / entry >= GAP_ALERT))
                    busy = j
    cols = ["setup", "variant", "symbol", "day", "exit_day", "days", "why", "gross", "cost", "r", "stop_pct",
            "results_in_hold", "gap_shock"]
    return pd.DataFrame(rows, columns=cols)


# ----------------------------------------------------------------------------- walk-forward proof
def _lcb(r):
    r = np.asarray(r, float)
    if len(r) < 2:
        return -np.inf
    return float(r.mean() - r.std(ddof=1) / math.sqrt(len(r)))


def walk_forward(trades, sessions, grid=None):
    """Unseen-quarter trades per setup (the variant each setup chose from earlier, already-closed trades)."""
    grid = grid or variants()
    sessions = pd.DatetimeIndex(sorted(sessions))
    start = WARMUP
    q_starts = list(range(start + TRAIN_Q * QUARTER, len(sessions), QUARTER))
    oos, picks = [], []
    for s in trades.setup.unique():
        T = trades[trades.setup == s]
        for qs in q_starts:
            q0 = sessions[qs]
            q1 = sessions[min(qs + QUARTER, len(sessions) - 1)] if qs + QUARTER < len(sessions) else sessions[-1] + pd.Timedelta(days=1)
            lb = sessions[max(qs - TRAIN_LOOKBACK, 0)]
            past = T[(T.exit_day < q0) & (T.day >= lb)]
            best, best_v, best_n = -np.inf, None, 0
            for vk, gv in past.groupby("variant"):
                if len(gv) >= MIN_N_PICK:
                    sc = _lcb(gv.r)
                    if sc > best:
                        best, best_v, best_n = sc, vk, len(gv)
            picks.append(dict(setup=s, quarter=q0, variant=best_v, train_lcb=best if best_v else np.nan, train_n=best_n))
            if best_v is None:
                continue
            oos.append(T[(T.variant == best_v) & (T.day >= q0) & (T.day < q1)])
    oos = pd.concat(oos, ignore_index=True) if oos else trades.iloc[0:0]
    return oos, pd.DataFrame(picks)


def ladder(oos, n_trials):
    """Ladder step per setup and for all swing setups together (rs.proof — the same gate as the intraday desk)."""
    rows = []
    groups = [(s, oos[oos.setup == s]) for s in SETUPS] + [("all", oos)]
    for s, g in groups:
        r, cst = g.r.values, g.cost.values
        status, why, st = rs.proof(len(r), r.sum(), (r ** 2).sum(), cst.sum(), n_trials)
        rows.append(dict(setup=s, name=SETUPS[s][0] if s in SETUPS else "All swing setups", n=len(r),
                         net=st.get("net", r.mean() if len(r) else np.nan),
                         gross=st.get("gross", g.gross.mean() if len(r) else np.nan),
                         cost=st.get("cost", cst.mean() if len(r) else np.nan),
                         win=float((r > 0).mean()) if len(r) else np.nan, dsr=st.get("dsr", np.nan),
                         days=float(g.days.mean()) if len(r) else np.nan,
                         status=status, why="; ".join(why)))
    return pd.DataFrame(rows)


def study(data, mkt=None, results=None, cost_pct=COST_PCT, setups=None):
    """Everything the swing study reports. Pure function of the prices, so the app and the research tool agree."""
    grid = variants()
    if setups is not None:
        grid = {k: v for k, v in grid.items() if k in setups}
    trades = replay(data, mkt, results, setups=list(grid), grid=grid, cost_pct=cost_pct)
    sessions = sorted(set().union(*[set(g.index) for s, g in data.items() if s != sw.BENCH]))
    if trades.empty:
        return dict(trades=trades, oos=trades, picks=pd.DataFrame(), ladder=pd.DataFrame(), default=pd.DataFrame(),
                    sessions=sessions, n_trials=0)
    present = [s for s in grid if (trades.setup == s).any()]
    n_trials = int(sum(len(grid[s]) for s in present))
    oos, picks = walk_forward(trades, sessions, grid)
    lad = ladder(oos, n_trials)
    # the existing swing agent's own settings, pre-specified, over every tested session (no choosing → 3 trials)
    dk = vkey(DEFAULT)
    dflt = trades[(trades.variant == dk) & trades.setup.isin(EXISTING)]
    d_lad = ladder(dflt, len(EXISTING))
    d_lad = d_lad[d_lad.setup.isin(list(EXISTING) + ["all"])]
    return dict(trades=trades, oos=oos, picks=picks, ladder=lad, default=d_lad, sessions=sessions,
                n_trials=n_trials, oos_from=oos.day.min() if len(oos) else None)


def overlays(oos):
    """What the swing vetoes would have done on the unseen trades."""
    out = []
    if not len(oos):
        return pd.DataFrame()
    for name, mask in (("Results due inside the planned hold", oos.results_in_hold), ("No results due in the hold", ~oos.results_in_hold),
                       ("Gap through the stop (overnight)", oos.why == "gap")):
        g = oos[mask]
        out.append(dict(group=name, n=len(g), net=g.r.mean() if len(g) else np.nan,
                        share=len(g) / len(oos)))
    return pd.DataFrame(out)


def by_year(oos):
    if not len(oos):
        return pd.DataFrame()
    g = oos.assign(year=oos.day.dt.year).groupby(["year"])
    return g.r.agg(["count", "mean", "sum"]).reset_index()


def current_picks(data, mkt, res, lad, results=None, grid=None):
    """Today's signals (last close) for setups, with each setup's ladder status. Swing mode's pick list."""
    grid = grid or variants()
    st = lad.set_index("setup") if lad is not None and len(lad) else None
    ranks = momentum_ranks(data)
    rmap = results_map(results)
    rows = []
    for sym, g in data.items():
        if sym == sw.BENCH or len(g) < WARMUP + 2:
            continue
        f = sw.features(g)
        sig, stops, exits, mk = signals(g, f, sym, mkt, ranks, rmap.get(sym))
        i = len(g) - 1
        for s in grid:
            if not sig[s][i]:
                continue
            close, stop = float(g.Close.iat[i]), float(max(stops[s][i], g.Close.iat[i] * (1 - MAX_STOP)))
            rows.append(dict(symbol=sym, setup=s, name=SETUPS[s][0], close=close, stop=stop,
                             stop_pct=stop / close - 1, atr=float(f.atr.iat[i]),
                             status=st.loc[s, "status"] if st is not None and s in st.index else "research"))
    return pd.DataFrame(rows)


def size(capital, risk_pct, entry, stop, gap_pct=0.03, max_frac=0.25):
    """Shares to buy: risk_pct of capital to the stop (costs included), capped by max_frac of capital; also the loss
    if the stock opens gap_pct below the stop (position-sizing skill: plan for the gap, not just the stop)."""
    rps = entry - stop + COST_PCT / 100 * entry
    if not (rps > 0):
        return 0, 0.0
    q = int(max(0, min(capital * risk_pct / 100 / rps, capital * max_frac / entry)))
    gap_loss = q * (entry - stop * (1 - gap_pct)) + q * COST_PCT / 100 * entry
    return q, float(gap_loss)
