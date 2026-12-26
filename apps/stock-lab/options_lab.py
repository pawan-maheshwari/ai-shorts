"""
Stock Lab options lab — hedged Nifty weekly option structures, tested the same way as every other strategy (Dec 2026).

Idea from Returns Wealth (Optibase), whose "Alpha series" sells weekly Nifty structures with a fixed worst case:
an ATM credit spread with a 200-point protective wing, butterflies, condors. Stock Lab only RESEARCHES them:
paper results, never orders, never advice (SEBI: advice to the public needs RA registration).

How a trade is built (HKUDS/Vibe-Trading options-payoff + options-strategy skills):
  * every weekly cycle, on the first session after the previous expiry ("start") or two sessions before expiry
    ("late"), the legs are bought / sold at that session's closing price ± SLIP_OPT_PTS points of slippage
  * the structure is held to expiry and cash-settled at the Nifty close on expiry day (NSE index options are
    European and cash-settled), so the worst case is known at entry: the minimum of the expiry payoff
  * trend = Nifty close vs its 20-session average on the entry day; directional structures lean with it
  * result in R = net ₹ after all charges ÷ the most the trade could lose (₹), per lot of LOT units
Charges come from validation.option_costs (VectorBT India cost model). Data: NSE F&O bhavcopy (UDiFF) Nifty
option closes, collected by tools/stocklab_options_archive.py to the stocklab-research branch. Demo mode prices a
synthetic chain with Black-Scholes (Vibe-Trading's model) so the app and tests run offline.
"""
import math

import numpy as np
import pandas as pd

import validation as vd

LOT = 65                      # NIFTY contract size (units per lot) from 31 Dec 2025; results are shown per lot at it
STEP = 50                     # NIFTY strike interval
DATA_URL = "https://raw.githubusercontent.com/pawan-maheshwari/ai-shorts/stocklab-research"
MIN_N = 60                    # weekly trades before a structure can be judged (same bar as the intraday proof gate)
TREND_N = 20

KINDS = {
    "trend_spread": ("Trend credit spread",
                     "Sell the at-the-money put (Nifty above its 20-day average) or call (below), buy the strike one "
                     "wing further out. Collects premium; the wing fixes the worst case."),
    "condor": ("Iron condor",
               "Sell a put and a call about 1% out of the money, buy one wing further out on each side. Earns when "
               "Nifty stays inside the short strikes."),
    "iron_fly": ("Iron butterfly",
                 "Sell the at-the-money put and call, buy one wing out on each side. Bigger credit, narrower range."),
    "trend_fly": ("Trend butterfly",
                  "Buy 1 at the money, sell 2 half a wing out, buy 1 a wing out, in the trend's direction (calls up, "
                  "puts down). Small fixed cost; pays most if Nifty ends at the sold strikes."),
}
WINGS = (100, 200, 300)
ENTRIES = ("start", "late")
DEFAULT = dict(w=200, entry="start")     # declared before testing (Returns' 200-point wing); cards show this one


def vkey(kind, w, entry):
    return f"{kind}/{w}/{entry}"


def variants():
    return [(k, w, e) for k in KINDS for w in WINGS for e in ENTRIES]


def rnd(x):
    return float(round(float(x) / STEP) * STEP)


def legs_for(kind, S, up, w):
    """[(type, strike, qty)] — qty +n bought, −n sold."""
    a = rnd(S)
    if kind == "trend_spread":
        return [("PE", a, -1), ("PE", a - w, 1)] if up else [("CE", a, -1), ("CE", a + w, 1)]
    if kind == "condor":
        d = max(STEP, rnd(S * 0.01))
        return [("PE", a - d, -1), ("PE", a - d - w, 1), ("CE", a + d, -1), ("CE", a + d + w, 1)]
    if kind == "iron_fly":
        return [("PE", a, -1), ("CE", a, -1), ("PE", a - w, 1), ("CE", a + w, 1)]
    if kind == "trend_fly":
        h = w / 2
        if up:
            return [("CE", a, 1), ("CE", a + h, -2), ("CE", a + w, 1)]
        return [("PE", a, 1), ("PE", a - h, -2), ("PE", a - w, 1)]
    raise ValueError(kind)


def intrinsic(t, K, S):
    return max(S - K, 0.0) if t == "CE" else max(K - S, 0.0)


def payoff(legs, prices, S):
    """Expiry P&L in index points of the whole structure at Nifty = S (Vibe-Trading compute_expiry_payoff)."""
    return sum(q * (intrinsic(t, K, S) - p) for (t, K, q), p in zip(legs, prices))


def payoff_curve(legs, prices, lo=None, hi=None, n=121):
    ks = [K for _, K, _ in legs]
    lo = lo if lo is not None else min(ks) - 400
    hi = hi if hi is not None else max(ks) + 400
    xs = np.linspace(lo, hi, n)
    return xs, np.array([payoff(legs, prices, x) for x in xs])


def worst_case(legs, prices):
    """Most the structure can lose at expiry (points, ≥ 0): the payoff is piecewise linear, so its minimum is at a
    strike or at the far ends; an unbounded side (never built here) shows as a huge number."""
    ks = sorted({K for _, K, _ in legs})
    pts = ks + [ks[0] - 5000, ks[-1] + 5000]
    return max(0.0, -min(payoff(legs, prices, x) for x in pts))


def breakevens(legs, prices):
    xs, ys = payoff_curve(legs, prices, n=801)
    out = []
    for i in range(len(xs) - 1):
        if ys[i] == 0 or ys[i] * ys[i + 1] < 0:
            x = xs[i] if ys[i] == 0 else xs[i] - ys[i] * (xs[i + 1] - xs[i]) / (ys[i + 1] - ys[i])
            out.append(round(float(x)))
    return sorted(set(out))


# ------------------------------------------------------------------------------------------------- Black-Scholes
def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(t, S, K, T, sigma, r=0.065):
    if T <= 0 or sigma <= 0:
        return intrinsic(t, K, S)
    d1 = (math.log(S / K) + (r + sigma * sigma / 2) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if t == "CE":
        return S * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


def demo_chain(close, weekday=1, width=0.06):
    """Synthetic weekly Nifty chain priced with Black-Scholes from the closes (IV = 20-session realised vol × 1.15).
    Expiry every `weekday` (1 = Tuesday). Same columns as the NSE archive."""
    close = pd.Series(close, dtype=float).dropna()
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    vol = (np.log(close).diff().rolling(20).std() * math.sqrt(252) * 1.15).bfill().clip(0.08, 0.6)
    days = list(close.index)
    exps = [d for d in days if d.weekday() == weekday]
    exps += [d for d in pd.date_range(days[-1] + pd.Timedelta(days=1), periods=14) if d.weekday() == weekday]
    rows = []
    for i, d in enumerate(days):
        nxt = [e for e in exps if e >= d][:2]
        S = float(close.iloc[i])
        for e in nxt:
            T = max((e - d).days, 0) / 365.0 + (0.5 / 365 if e != d else 0.0)
            for K in np.arange(rnd(S * (1 - width)), rnd(S * (1 + width)) + STEP, STEP):
                for t in ("CE", "PE"):
                    p = bs(t, S, float(K), T, float(vol.iloc[i])) if e != d else intrinsic(t, float(K), S)
                    rows.append((d, e, float(K), t, round(max(p, 0.05), 2), 1.0, S))
    return pd.DataFrame(rows, columns=["date", "expiry", "strike", "type", "close", "oi", "under"])


# ------------------------------------------------------------------------------------------------- the backtest
def _prep(chain):
    c = chain.copy()
    c["date"] = pd.to_datetime(c.date).dt.normalize()
    c["expiry"] = pd.to_datetime(c.expiry).dt.normalize()
    c = c[(c.close > 0) & (c.expiry >= c.date)]
    under = c.groupby("date").under.median().sort_index()
    near = c.groupby("date").expiry.min().sort_index()
    px = {(d, e, K, t): p for d, e, K, t, p in zip(c.date, c.expiry, c.strike, c.type, c.close)}
    strikes = {}
    for (d, e), g in c.groupby(["date", "expiry"]):
        strikes[(d, e)] = np.array(sorted(g.strike.unique()))
    return under, near, px, strikes


def cycles(near):
    """[(expiry, [sessions of that weekly cycle in order])] — sessions whose nearest expiry is that expiry."""
    out = {}
    for d, e in near.items():
        out.setdefault(e, []).append(d)
    return sorted(out.items())


def entry_day(sessions, entry, delay=0):
    """Index into a cycle's sessions (expiry day excluded) for the entry, or None."""
    base = 0 if entry == "start" else max(len(sessions) - 3, 0)     # "late" = two sessions before expiry day
    i = base + delay
    return i if i < len(sessions) - 1 else None       # the last session of a cycle is expiry day itself


def one_trade(kind, w, d, e, under, px, strikes, slip=vd.SLIP_OPT_PTS):
    S = float(under.get(d, np.nan))
    if not np.isfinite(S) or e not in under.index:
        return None, "no price"
    hist = under[:d].tail(TREND_N)
    up = bool(S >= hist.mean()) if len(hist) >= TREND_N // 2 else True
    legs = legs_for(kind, S, up, w)
    ks = strikes.get((d, e))
    if ks is None or not len(ks):
        return None, "no chain"
    got, raw = [], []
    for t, K, q in legs:
        p = px.get((d, e, K, t))
        if p is None:                                 # nearest listed strike within one step
            j = ks[np.argmin(np.abs(ks - K))]
            if abs(j - K) > STEP:
                return None, "strike missing"
            p = px.get((d, e, float(j), t))
            K = float(j)
            if p is None:
                return None, "strike missing"
        got.append((t, K, q))
        raw.append(float(p))
    adj = [p + slip if q > 0 else max(p - slip, 0.05) for (t, K, q), p in zip(got, raw)]
    S_e = float(under[e])
    pts = payoff(got, adj, S_e)
    risk_pts = worst_case(got, adj)
    if risk_pts <= 0:
        return None, "no risk"
    buy_v = sum(q * p for (t, K, q), p in zip(got, raw) if q > 0) * LOT
    sell_v = sum(-q * p for (t, K, q), p in zip(got, raw) if q < 0) * LOT
    ex_v = sum(q * intrinsic(t, K, S_e) for t, K, q in got if q > 0) * LOT
    charges = vd.option_costs(buy_v, sell_v, len(got), ex_v)
    slip_rs = sum(abs(q) for _, _, q in got) * slip * LOT
    risk = risk_pts * LOT + charges
    net = pts * LOT - charges
    credit = -sum(q * p for (t, K, q), p in zip(got, adj))
    return dict(day=d, expiry=e, S=S, S_e=S_e, up=up, legs=" ".join(f"{'+' if q > 0 else ''}{q} {int(K)}{t}" for t, K, q in got),
                credit=credit, risk=risk, net=net, r=net / risk, cost_r=(charges + slip_rs) / risk), None


def backtest(chain, variant_list=None, delay=0, slip=vd.SLIP_OPT_PTS):
    """Every variant's weekly trades. Returns (trades DataFrame, skipped counts)."""
    under, near, px, strikes = _prep(chain)
    rows, skipped = [], {}
    cyc = cycles(near)
    for kind, w, entry in variant_list or variants():
        for e, sess in cyc:
            if e not in under.index:
                continue
            i = entry_day(sess, entry, delay)
            if i is None:
                continue
            t, why = one_trade(kind, w, sess[i], e, under, px, strikes, slip)
            if t is None:
                skipped[why] = skipped.get(why, 0) + 1
                continue
            rows.append(dict(variant=vkey(kind, w, entry), kind=kind, w=w, entry=entry, **t))
    T = pd.DataFrame(rows)
    if len(T):
        T = T.sort_values(["day", "variant"]).reset_index(drop=True)
    return T, skipped


def walk_forward(T, min_prior=20, z=1.0):
    """Each week, pick the variant whose trades that ALREADY EXPIRED before this entry have the best mean − z·SE
    (> 0, at least min_prior of them); otherwise stand aside. Only past expiries are used, so it never peeks."""
    if not len(T):
        return pd.DataFrame()
    out = []
    for d, g in T.groupby("day"):
        past = T[T.expiry < d]
        best, best_l = None, 0.0
        for v, h in past.groupby("variant"):
            if len(h) < min_prior:
                continue
            lcb = h.r.mean() - z * h.r.std(ddof=1) / math.sqrt(len(h))
            if lcb > best_l:
                best, best_l = v, lcb
        if best is not None and (g.variant == best).any():
            out.append(g[g.variant == best].iloc[0].to_dict())
    return pd.DataFrame(out)


def study(chain):
    """Everything the cards and the lab show: trades, per-variant ladder with robustness, the walk-forward desk."""
    import research as rs
    T, skipped = backtest(chain)
    if not len(T):
        return dict(trades=T, ladder=pd.DataFrame(), desk=pd.DataFrame(), skipped=skipped, n_trials=0)
    D, _ = backtest(chain, delay=1)
    n_trials = T.variant.nunique()
    means = T.groupby("variant").r.mean()
    rows = []
    for v, g in T.groupby("variant"):
        kind, w, entry = v.split("/")
        g = g.sort_values("day")
        status, why, st = rs.proof(len(g), g.r.sum(), (g.r ** 2).sum(), g.cost_r.sum(), n_trials)
        nb = [means[vkey(kind, w2, e2)] for w2 in WINGS for e2 in ENTRIES
              if (str(w2), e2) != (w, entry) and vkey(kind, w2, e2) in means]
        dl = D[D.variant == v].r.values if len(D) else []
        lines = vd.scorecard(g.r.values, g.day.values, nb, dl, g.cost_r.values)
        disp, dwhy = vd.disposition(len(g), MIN_N, g.r.mean(), status, lines)
        rec = vd.record(g.r.values, g.cost_r.values)
        rows.append(dict(variant=v, kind=kind, name=KINDS[kind][0], w=int(w), entry=entry, status=status,
                         why="; ".join(why), dsr=st.get("dsr", float("nan")), disposition=disp, disp_why=dwhy,
                         scorecard=lines, risk_rs=float(g.risk.median()), net_rs=float(g.net.mean()),
                         default=(int(w) == DEFAULT["w"] and entry == DEFAULT["entry"]), **rec))
    lad = pd.DataFrame(rows).sort_values(["kind", "w", "entry"]).reset_index(drop=True)
    return dict(trades=T, ladder=lad, desk=walk_forward(T), skipped=skipped, n_trials=int(n_trials),
                first=T.day.min(), last=T.day.max())


def latest(chain, kind, w=DEFAULT["w"]):
    """The structure the lab would open at the last close in the chain (practice only), with its payoff numbers."""
    under, near, px, strikes = _prep(chain)
    if not len(under):
        return None
    d = under.index[-1]
    later = sorted(e for (d_, e) in strikes if d_ == d and e > d)    # never the contract expiring today
    if not later:
        return None
    e = later[0]
    S = float(under[d])
    up = bool(S >= under[:d].tail(TREND_N).mean())
    legs = legs_for(kind, S, up, w)
    prices = []
    for t, K, q in legs:
        p = px.get((d, e, K, t))
        if p is None:
            return None
        prices.append(float(p))
    worst = worst_case(legs, prices)
    best = max(payoff(legs, prices, x) for x in sorted({K for _, K, _ in legs}))
    side = 0 if kind in ("condor", "iron_fly") else (1 if up else -1)
    return dict(kind=kind, name=KINDS[kind][0], day=d, expiry=e, S=S, up=up, legs=legs, prices=prices,
                credit=-sum(q * p for (t, K, q), p in zip(legs, prices)), worst_rs=worst * LOT, best_rs=best * LOT,
                breakevens=breakevens(legs, prices), side=side)


def load_chain():
    """NSE Nifty option closes from the stocklab-research branch (options.csv.gz), or None."""
    import io

    import requests
    try:
        r = requests.get(f"{DATA_URL}/options.csv.gz", timeout=40)
        if r.status_code != 200:
            return None
        return pd.read_csv(io.BytesIO(r.content), compression="gzip", parse_dates=["date", "expiry"])
    except Exception:
        return None
