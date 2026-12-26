"""
Stock Lab monthly basket — a Nifty 200 portfolio that changes once a month, so costs stay small (Dec 2026).

Idea from Returns Wealth's model portfolios. Intraday setups lose ~0.2R a trade to costs and the swing setups did
not pass either; a basket that trades about 20 names once a month pays roughly 0.1–0.3% a month in costs instead.
Practice only: a published portfolio is research advice and needs SEBI RA registration.

Rules (VectorBT India skill momentum / dual-momentum templates, Indian delivery costs):
  * on the last session of each month, rank the Nifty 200 by STRENGTH = return from L months ago to 1 month ago
    (the most recent month is skipped: it tends to reverse) and, for "strength + steady", add the rank of LOW
    volatility over the last 6 months (a price-only stand-in for quality: no fundamentals are in the data)
  * buy the top N in equal amounts at the NEXT session's open; hold to the next month's rebalance
  * costs: delivery charges + 0.05% slippage per side on the part of the basket that changes, ₹20 per order
  * judged against the Nifty 50 (price index, open to open) month by month, after costs
Variants: score × N (10/20/30) × L (6/9/12 months) = 18; DEFAULT is declared before testing.
Survivorship: today's Nifty 200 list, which flatters any long-only basket a little.
"""

import numpy as np
import pandas as pd

import validation as vd

BENCH = "^NSEI"
CAPITAL = 500000.0
KINDS = {"mom": "Strength", "mom_steady": "Strength + steady"}
TOPS = (10, 20, 30)
LOOKS = (6, 9, 12)
DEFAULT = dict(kind="mom_steady", top=20, look=6)
MIN_N = 36            # months of unseen record before the basket can be judged
VOL_N = 126
M = 21                # sessions in a month


def vkey(kind, top, look):
    return f"{kind}/{top}/{look}"


def variants():
    return [(k, n, l_) for k in KINDS for n in TOPS for l_ in LOOKS]


def frames(data):
    """Wide Close and Open frames (dates × symbols) and the benchmark's open."""
    syms = [s for s in data if s != BENCH]
    C = pd.DataFrame({s: data[s]["Close"] for s in syms}).sort_index()
    O = pd.DataFrame({s: data[s]["Open"] for s in syms}).reindex(C.index)
    C.index = O.index = pd.to_datetime(C.index).tz_localize(None) if getattr(C.index, "tz", None) else pd.to_datetime(C.index)
    b = data.get(BENCH)
    bo = None
    if b is not None:
        bi = pd.to_datetime(b.index)
        bi = bi.tz_localize(None) if getattr(bi, "tz", None) else bi
        # the NSE Nifty file keeps closes only: the previous close stands in for the open (index gaps are small)
        op = b["Open"].values if "Open" in b else b["Close"].shift(1).bfill().values
        bo = pd.Series(op, index=bi).reindex(C.index).ffill()
    return C, O, bo


def month_ends(idx):
    s = pd.Series(idx, index=idx)
    return list(s.groupby([idx.year, idx.month]).max())


def rank_at(C, i, kind, look):
    """Scores on session i using closes up to and including i only. Higher = better."""
    a, b = i - M, i - M - look * M
    if b < 0 or i - VOL_N < 0:
        return pd.Series(dtype=float)
    mom = C.iloc[a] / C.iloc[b] - 1
    if kind == "mom":
        sc = mom.rank()
    else:
        vol = np.log(C.iloc[i - VOL_N: i + 1]).diff().std()
        sc = mom.rank() + (-vol).rank()
    ok = C.iloc[i].notna() & mom.notna()
    return sc[ok].dropna()


def picks_at(C, i, kind, top, look):
    sc = rank_at(C, i, kind, look)
    return list(sc.sort_values(ascending=False).index[:top]) if len(sc) >= top else []


def backtest(data, variant_list=None, delay=0, capital=CAPITAL):
    """Month-by-month record of each variant. delay = extra sessions before buying (robustness test)."""
    C, O, bo = frames(data)
    idx = C.index
    ends = [idx.get_loc(d) for d in month_ends(idx)]
    rows = []
    for kind, top, look in variant_list or variants():
        prev = []
        for k in range(len(ends) - 1):
            i, j = ends[k], ends[k + 1]
            e0, e1 = i + 1 + delay, j + 1 + delay
            if e1 >= len(idx):
                break
            P = picks_at(C, i, kind, top, look)
            if not P:
                continue
            o0, o1 = O.iloc[e0][P], O.iloc[e1][P]
            o1 = o1.fillna(C.iloc[e1 - 1][P])                 # delisted/suspended: last close
            ret = (o1 / o0 - 1).dropna()
            if not len(ret):
                continue
            changed = len(set(P) ^ set(prev)) if prev else len(P)
            turnover = capital * changed / top                  # ₹ bought + sold this rebalance (equal weights)
            cost = vd.delivery_costs(turnover, changed) / capital
            gross = float(ret.mean())
            bench = float(bo.iloc[e1] / bo.iloc[e0] - 1) if bo is not None else 0.0
            rows.append(dict(variant=vkey(kind, top, look), kind=kind, top=top, look=look, month=idx[i],
                             start=idx[e0], end=idx[e1], gross=gross, cost=cost, net=gross - cost, bench=bench,
                             excess=gross - cost - bench, n=len(ret), changed=changed, picks=",".join(P)))
            prev = P
    return pd.DataFrame(rows)


def walk_forward(T, window=12, min_months=6):
    """Each month, follow the variant with the best mean excess over the last `window` COMPLETED months (≥
    min_months of them), else the declared default. Months complete only once their holding period has ended."""
    if not len(T):
        return pd.DataFrame()
    dflt = vkey(**DEFAULT)
    out = []
    for m, g in T.groupby("month"):
        start = g.start.iloc[0]
        past = T[T.end <= start]
        choice = dflt
        if len(past):
            last = past[past.month >= past.month.max() - pd.DateOffset(months=window)]
            sc = last.groupby("variant").excess.agg(["mean", "size"])
            sc = sc[sc["size"] >= min_months]
            if len(sc):
                choice = sc["mean"].idxmax()
        row = g[g.variant == choice]
        if len(row):
            out.append(dict(row.iloc[0].to_dict(), chosen=choice))
    return pd.DataFrame(out)


def judge(r, cost, n_trials):
    """The basket's own proof (months instead of trades): ≥ MIN_N months, deflated Sharpe of monthly excess ≥ 0.90
    after comparing n_trials variants, and excess before costs at least twice the costs."""
    import research as rs
    r = np.asarray(r, float)
    n = len(r)
    if n < MIN_N:
        return "research", [f"{n} months of record — needs {MIN_N} before it can be judged"], dict(n=n)
    sr = vd.sharpe(r)
    dsr = rs.deflated_sharpe(sr, n, n_trials)
    c = float(np.mean(cost))
    gross = float(r.mean()) + c
    why = []
    if dsr < rs.PROOF_DSR:
        why.append(f"{dsr * 100:.0f}% likely to be real after comparing {n_trials} variants (needs {rs.PROOF_DSR * 100:.0f}%)")
    if gross < rs.PROOF_COST_X * c:
        why.append(f"beats the Nifty by {gross * 100:+.2f}% a month before costs against {c * 100:.2f}% of costs")
    return ("paper" if why else "live"), why, dict(n=n, dsr=dsr, sr=sr)


def study(data):
    T = backtest(data)
    if not len(T):
        return dict(months=T, ladder=pd.DataFrame(), desk=pd.DataFrame(), n_trials=0)
    D = backtest(data, delay=1)
    n_trials = T.variant.nunique()
    means = T.groupby("variant").excess.mean()
    rows = []
    for v, g in T.groupby("variant"):
        kind, top, look = v.split("/")
        g = g.sort_values("month")
        status, why, st = judge(g.excess.values, g.cost.values, n_trials)
        nb = [means[vkey(k2, t2, l2)] for k2 in KINDS for t2 in TOPS for l2 in LOOKS
              if sum([k2 != kind, str(t2) != top, str(l2) != look]) == 1 and vkey(k2, t2, l2) in means]
        dl = D[D.variant == v].excess.values if len(D) else []
        lines = vd.scorecard(g.excess.values, g.month.values, nb, dl, g.cost.values, min_n=12)
        disp, dwhy = vd.disposition(len(g), MIN_N, g.excess.mean(), status, lines)
        cum = float(np.prod(1 + g.net.values) - 1)
        cum_b = float(np.prod(1 + g.bench.values) - 1)
        rows.append(dict(variant=v, kind=kind, name=KINDS[kind], top=int(top), look=int(look), status=status,
                         why="; ".join(why), dsr=st.get("dsr", float("nan")), disposition=disp, disp_why=dwhy,
                         scorecard=lines, cum=cum, cum_bench=cum_b, beat=float((g.excess > 0).mean()),
                         turnover=float(g.changed.mean() / int(top)),
                         default=(kind, int(top), int(look)) == (DEFAULT["kind"], DEFAULT["top"], DEFAULT["look"]),
                         **vd.record(g.excess.values, g.cost.values)))
    lad = pd.DataFrame(rows).sort_values(["kind", "top", "look"]).reset_index(drop=True)
    return dict(months=T, ladder=lad, desk=walk_forward(T), n_trials=int(n_trials), first=T.month.min(),
                last=T.month.max())


def current(data, kind=DEFAULT["kind"], top=DEFAULT["top"], look=DEFAULT["look"]):
    """The practice basket from the latest month-end in the data, and what the next rebalance would hold if it
    were done at the last close. Minimum capital = enough to buy one share of the dearest pick per slot."""
    C, O, _ = frames(data)
    if not len(C):
        return None
    idx = C.index
    ends = [idx.get_loc(d) for d in month_ends(idx)]
    month_done = (idx[-1] + pd.offsets.BDay(1)).month != idx[-1].month      # the last session is its month's last
    last_end = ends[-1] if month_done or len(ends) < 2 else ends[-2]
    held = picks_at(C, last_end, kind, top, look)
    nxt = picks_at(C, len(idx) - 1, kind, top, look)
    px = C.iloc[-1]
    min_cap = float(px[held].max() * top) if held else float("nan")
    return dict(as_of=idx[last_end], last=idx[-1], held=held, next=nxt, joins=[s for s in nxt if s not in held],
                leaves=[s for s in held if s not in nxt], min_capital=min_cap, name=KINDS[kind], top=top, look=look)
