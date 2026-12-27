"""
Stock Lab order-flow engine — reads the order book and the trade flow, builds signals, and puts them through the
same proof gate as every other Stock Lab model (Dec 2026). Research and personal-use practice only.

Data, plainly
  NSE's raw order-by-order feed (every add, cancel and modify) is a licensed product: about ₹53 lakh a year live and
  ₹6.25–12.5 lakh a year for history (NSE pricing file, Mar 2026). Stock Lab cannot use it. What it can use for free:
    * INDstocks quotes: 5 price levels a side (price + quantity, no order counts), total pending buy / sell quantity,
      last price and the day's cumulative volume. No history is kept anywhere, so tools/stocklab_orderbook_record.py
      records snapshots every few seconds during market hours and this module turns them into features.
    * a year of INDstocks 5-minute bars (the stocklab-study export): enough for the trade-flow half of the engine
      (signed volume estimated from each bar's move), which can be tested on the whole year today.

Methods
  From the Vibe-Trading market-microstructure skill: order-book imbalance (level 1 and 5-level depth asymmetry),
  VPIN with bulk volume classification, Kyle's lambda, quoted / effective spread, Amihud, the spread-spike pause
  (> 5× normal) and avoiding the first 15 minutes.
  Added here (not in the skill):
    * multi-level order-flow imbalance (Cont, Kukanov & Stoikov 2014; Xu et al. 2019): how the queues at each of the
      5 levels grew or shrank between snapshots, which leads price better than a static imbalance
    * microprice (Stoikov 2018): the mid-price pulled toward the thinner side, so its tilt says where the next tick is
      more likely to go
    * absorption: heavy selling into a bid that does not move and keeps refilling (a hidden buyer), or the reverse
    * liquidity withdrawal: depth that disappears without trading against it (orders pulled before price reaches
      them — "phantom" depth), per side
    * intent divergence: price makes a new high for the day while the signed flow under it turns down (or the reverse)
    * flow confirmation: keep an existing Stock Lab signal only when the flow agrees with it, chosen walk-forward

Everything uses only data the engine would have had at the time: features at a bar use that bar and earlier ones,
entries are at the next bar's open, thresholds are fixed in advance (or chosen on earlier months), and every
variant tested is counted when the proof deflates the result.
"""
import math
from statistics import NormalDist

import numpy as np
import pandas as pd

LEVELS = 5
LEVEL_W = np.array([1.0, 0.8, 0.6, 0.4, 0.2])      # nearer levels count more
FIRST_ENTRY = 9 * 60 + 30                           # skill: skip the first 15 minutes of the session
LAST_ENTRY = 14 * 60 + 30
MIN_STOP_PCT = 0.8                                  # same floor as the panel: costs stay ≈ 0.12R a round trip
SPREAD_SPIKE = 5.0                                  # skill: pause when the spread is > 5× its normal width
_ND = NormalDist()


def _ndtr(x):
    """Standard normal CDF, vectorised."""
    try:
        from scipy.special import ndtr
        return ndtr(np.asarray(x, float))
    except Exception:
        return np.array([_ND.cdf(float(v)) for v in np.ravel(x)]).reshape(np.shape(x))

BAR_FAMILIES = {   # code: (name, plain rule)
    "absorb": ("Absorption reversal",
               "A heavy-volume bar after a fall (or rise) that barely moves and closes near its high (or low): someone "
               "is soaking up the selling (or buying). Enter the other way at the next bar."),
    "diverge": ("Intent divergence",
                "Price makes a new high (low) for the day while the signed flow of the last 30 minutes points down "
                "(up). Fade the move at the next bar."),
    "flowmo": ("Calm flow momentum",
               "Signed flow since the open is strongly one way, price is on that side of VWAP and flow toxicity "
               "(VPIN) is below its usual level. Join the flow at the next bar."),
}
DEPTH_FAMILIES = {
    "book": ("Book pressure",
             "Order-flow imbalance across 5 levels, 5-level depth imbalance and microprice tilt all point the same way "
             "strongly for the last 5 minutes, with a normal spread. Join them at the next bar."),
    "iceberg": ("Hidden buyer / seller",
                "Selling (buying) keeps hitting the best bid (ask), the price does not give and the queue refills, "
                "while price is flat. Enter with the hidden side at the next bar."),
    "vacuum": ("Liquidity vacuum",
               "Orders on one side are being pulled without trades against them while the other side holds: the "
               "path of least resistance opens. Enter toward the thin side at the next bar."),
}
FILTERS = ("flow_with", "vpin_calm", "absorb_with", "book_with")


# ======================================================================================== snapshots (live depth)
def _num(x):
    """INDstocks sends numbers as strings, sometimes with Indian digit grouping ("5,82,909")."""
    if x is None:
        return np.nan
    if isinstance(x, (int, float, np.number)):
        return float(x)
    try:
        return float(str(x).replace(",", "").strip() or "nan")
    except ValueError:
        return np.nan


def parse_quote(code, q):
    """One INDstocks /market/quotes/full entry → a flat snapshot dict (prices, quantities, totals), or None.
    Depth may sit at q['market_depth'][code] or q['market_depth'] directly; levels as [{'buy': {...}, 'sell': {...}}]."""
    if not isinstance(q, dict):
        return None
    md = q.get("market_depth") or q.get("depth") or {}
    if isinstance(md, dict) and code in md and isinstance(md[code], dict):
        md = md[code]
    lv = md.get("depth") if isinstance(md, dict) else md
    agg = md.get("aggregate", {}) if isinstance(md, dict) else {}
    row = dict(ltp=_num(q.get("live_price", q.get("ltp"))), vol=_num(q.get("volume")),
               tbq=_num(agg.get("total_buy")), tsq=_num(agg.get("total_sell")))
    for k in range(LEVELS):
        b = s = {}
        if isinstance(lv, list) and k < len(lv) and isinstance(lv[k], dict):
            b, s = lv[k].get("buy") or {}, lv[k].get("sell") or {}
        row[f"bp{k + 1}"], row[f"bq{k + 1}"] = _num(b.get("price")), _num(b.get("quantity"))
        row[f"ap{k + 1}"], row[f"aq{k + 1}"] = _num(s.get("price")), _num(s.get("quantity"))
    if not (row["bp1"] > 0 and row["ap1"] > 0 and row["ap1"] >= row["bp1"]):
        return None                                   # no two-sided book (pre-open, circuit, halted)
    return row


SNAP_COLS = ["ts", "symbol", "ltp", "vol", "tbq", "tsq"] + [f"{p}{k}" for k in range(1, LEVELS + 1)
                                                              for p in ("bp", "bq", "ap", "aq")]


def snapshot_features(S):
    """Per-snapshot features for one symbol's snapshots (sorted by time). Adds columns in place on a copy."""
    S = S.sort_values("ts").reset_index(drop=True).copy()
    bp = S[[f"bp{k}" for k in range(1, LEVELS + 1)]].to_numpy(float)
    bq = S[[f"bq{k}" for k in range(1, LEVELS + 1)]].to_numpy(float)
    ap = S[[f"ap{k}" for k in range(1, LEVELS + 1)]].to_numpy(float)
    aq = S[[f"aq{k}" for k in range(1, LEVELS + 1)]].to_numpy(float)
    bq, aq = np.nan_to_num(bq), np.nan_to_num(aq)
    mid = (bp[:, 0] + ap[:, 0]) / 2
    S["mid"] = mid
    S["spread_bps"] = (ap[:, 0] - bp[:, 0]) / mid * 1e4
    den1 = bq[:, 0] + aq[:, 0]
    S["micro"] = np.where(den1 > 0, (ap[:, 0] * bq[:, 0] + bp[:, 0] * aq[:, 0]) / np.where(den1 > 0, den1, 1), mid)
    S["micro_bps"] = (S.micro - mid) / mid * 1e4
    S["oir1"] = np.where(den1 > 0, (bq[:, 0] - aq[:, 0]) / np.where(den1 > 0, den1, 1), 0.0)
    wb, wa = bq @ LEVEL_W, aq @ LEVEL_W
    S["oir5"] = np.where(wb + wa > 0, (wb - wa) / np.where(wb + wa > 0, wb + wa, 1), 0.0)
    tb, ts_ = S.tbq.to_numpy(float), S.tsq.to_numpy(float)
    S["oir_all"] = np.where((tb + ts_) > 0, (tb - ts_) / np.where((tb + ts_) > 0, tb + ts_, 1), np.nan)
    depth = (bq.sum(1) + aq.sum(1)) / 2
    # multi-level order-flow imbalance (Cont-Kukanov-Stoikov per level, weighted, scaled by average depth)
    ofi = np.zeros(len(S))
    if len(S) > 1:
        e = np.zeros((len(S) - 1, LEVELS))
        b0, b1, q0, q1 = bp[:-1], bp[1:], bq[:-1], bq[1:]
        e += np.where(b1 > b0, q1, np.where(b1 < b0, -q0, q1 - q0))
        a0, a1, r0, r1 = ap[:-1], ap[1:], aq[:-1], aq[1:]
        e -= np.where(a1 < a0, r1, np.where(a1 > a0, -r0, r1 - r0))
        dn = np.maximum((depth[:-1] + depth[1:]) / 2, 1)
        ofi[1:] = (np.nan_to_num(e) @ LEVEL_W) / dn / LEVEL_W.sum()
    S["ofi"] = ofi
    # traded volume since the previous snapshot, signed by where it printed against the previous mid (Lee-Ready),
    # with the tick rule when it printed at the mid
    dv = np.r_[0.0, np.clip(np.diff(S.vol.to_numpy(float)), 0, None)]
    dv = np.nan_to_num(dv)
    pm = np.r_[mid[0], mid[:-1]]
    ltp = S.ltp.to_numpy(float)
    tick = np.sign(np.r_[0.0, np.diff(ltp)])
    side = np.where(ltp > pm, 1.0, np.where(ltp < pm, -1.0, tick))
    S["buy_vol"], S["sell_vol"] = dv * (side > 0), dv * (side < 0)
    S["dv"] = dv
    # absorption: volume sold into a best bid that did not move and kept (≥ 80% of) its queue — and the mirror
    same_b = np.r_[False, bp[1:, 0] == bp[:-1, 0]]
    same_a = np.r_[False, ap[1:, 0] == ap[:-1, 0]]
    refill_b = np.r_[False, bq[1:, 0] >= 0.8 * bq[:-1, 0]]
    refill_a = np.r_[False, aq[1:, 0] >= 0.8 * aq[:-1, 0]]
    S["absorb_bid"] = np.where(same_b & refill_b, S.sell_vol, 0.0)
    S["absorb_ask"] = np.where(same_a & refill_a, S.buy_vol, 0.0)
    # withdrawal: 5-level depth that vanished on a side beyond what traded against that side
    if len(S) > 1:
        db = np.r_[0.0, bq[:-1].sum(1) - bq[1:].sum(1)]
        da = np.r_[0.0, aq[:-1].sum(1) - aq[1:].sum(1)]
        S["pull_bid"] = np.clip(db - S.sell_vol, 0, None)
        S["pull_ask"] = np.clip(da - S.buy_vol, 0, None)
    else:
        S["pull_bid"] = S["pull_ask"] = 0.0
    S["depth"] = depth
    return S


def minute_bars(snaps):
    """All symbols' snapshots → one row per (symbol, minute): OHLC of the last price, volume, signed volume and the
    book features (means of levels, sums of flows). Times are IST wall-clock, naive."""
    if snaps is None or not len(snaps):
        return pd.DataFrame()
    df = snaps.copy()
    df["ts"] = pd.to_datetime(df.ts)
    out = []
    for sym, g in df.groupby("symbol"):
        F = snapshot_features(g)
        F["minute"] = F.ts.dt.floor("min")
        a = F.groupby("minute").agg(
            open=("ltp", "first"), high=("ltp", "max"), low=("ltp", "min"), close=("ltp", "last"),
            volume=("dv", "sum"), buy_vol=("buy_vol", "sum"), sell_vol=("sell_vol", "sum"),
            mid=("mid", "last"), spread_bps=("spread_bps", "mean"), micro_bps=("micro_bps", "mean"),
            oir1=("oir1", "mean"), oir5=("oir5", "mean"), oir_all=("oir_all", "mean"), ofi=("ofi", "sum"),
            absorb_bid=("absorb_bid", "sum"), absorb_ask=("absorb_ask", "sum"), pull_bid=("pull_bid", "sum"),
            pull_ask=("pull_ask", "sum"), depth=("depth", "mean"), n_snaps=("ltp", "size")).reset_index()
        a.insert(0, "symbol", sym)
        out.append(a)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def to_5min(m):
    """Minute rows of one symbol → 5-minute bars on the NSE grid (09:15, 09:20, …) with the book features."""
    if m is None or not len(m):
        return pd.DataFrame()
    g = m.set_index(pd.to_datetime(m.minute)).sort_index()
    r = g.resample("5min", origin="start_day", offset="15min", label="left", closed="left")
    b = pd.DataFrame({"Open": r.open.first(), "High": r.high.max(), "Low": r.low.min(), "Close": r.close.last(),
                      "Volume": r.volume.sum(), "buy_vol": r.buy_vol.sum(), "sell_vol": r.sell_vol.sum(),
                      "spread_bps": r.spread_bps.mean(), "micro_bps": r.micro_bps.mean(), "oir5": r.oir5.mean(),
                      "oir1": r.oir1.mean(), "ofi": r.ofi.sum(), "absorb_bid": r.absorb_bid.sum(),
                      "absorb_ask": r.absorb_ask.sum(), "pull_bid": r.pull_bid.sum(), "pull_ask": r.pull_ask.sum(),
                      "depth": r.depth.mean()})
    return b.dropna(subset=["Open", "Close"])


# ======================================================================================== bar-level trade flow
def bar_flow(g, sigma=None, adv=None):
    """Trade-flow features for one session of 5-minute OHLCV bars (DataFrame on a time index). `sigma` = typical
    5-minute return spread and `adv` = average session volume, both from EARLIER sessions. Returns a DataFrame with
    one row per bar; every value uses that bar and the ones before it only."""
    o, h, l, c, v = (g[k].to_numpy(float) for k in ["Open", "High", "Low", "Close", "Volume"])
    n = len(g)
    v = np.nan_to_num(v)
    prev = np.r_[o[0], c[:-1]]
    ret = np.where(prev > 0, c / prev - 1, 0.0)
    if not sigma or not np.isfinite(sigma) or sigma <= 0:
        sigma = max(float(np.std(ret)) if n > 2 else 0.002, 1e-4)
    bf = _ndtr(ret / sigma)                                             # bulk volume classification: share bought
    if "buy_vol" in g and "sell_vol" in g and (g.buy_vol + g.sell_vol).sum() > 0:
        bv, sv = g.buy_vol.to_numpy(float), g.sell_vol.to_numpy(float)   # real signed volume from the book recorder
        delta = bv - sv
    else:
        delta = v * (2 * bf - 1)
    cv = np.cumsum(v)
    cd = np.cumsum(delta)
    dnorm = np.where(cv > 0, cd / np.maximum(cv, 1), 0.0)
    # VPIN, bar-volume approximation: |imbalance| over volume across the last 10 bars (≈ 50 buckets a day)
    win = 10
    absd = pd.Series(np.abs(delta)).rolling(win, min_periods=4).sum().to_numpy()
    vs = pd.Series(v).rolling(win, min_periods=4).sum().to_numpy()
    vpin = np.where(vs > 0, absd / np.where(vs > 0, vs, 1), np.nan)
    # Kyle's lambda: return per unit of signed volume (as a share of average session volume), last 24 bars
    x = delta / (adv if adv and adv > 0 else max(cv[-1], 1))
    xs_, ys_ = pd.Series(x), pd.Series(ret)
    mx, my = xs_.rolling(25, min_periods=9).mean(), ys_.rolling(25, min_periods=9).mean()
    cxy = (xs_ * ys_).rolling(25, min_periods=9).mean() - mx * my
    vx = (xs_ * xs_).rolling(25, min_periods=9).mean() - mx * mx
    lam = np.where(vx.to_numpy() > 1e-18, (cxy / vx.where(vx > 1e-18)).to_numpy(), np.nan)
    tp = (h + l + c) / 3
    vwap = np.where(cv > 0, np.cumsum(tp * v) / np.maximum(cv, 1), c)
    rng = np.where(h > l, h - l, np.nan)
    clv = np.where(np.isfinite(rng), (2 * c - h - l) / np.where(np.isfinite(rng), rng, 1), 0.0)
    vmean = pd.Series(v).shift(1).expanding(min_periods=3).mean().to_numpy()
    relv = np.where(vmean > 0, v / np.where(vmean > 0, vmean, 1), np.nan)
    from_open = c / o[0] - 1
    hi_so_far = np.maximum.accumulate(h)
    lo_so_far = np.minimum.accumulate(l)
    d6 = pd.Series(delta).rolling(6, min_periods=3).sum().to_numpy()
    tm = g.index.hour.to_numpy() * 60 + g.index.minute.to_numpy()
    return pd.DataFrame(dict(tm=tm, o=o, h=h, l=l, c=c, v=v, ret=ret, z=ret / sigma, delta=delta, dnorm=dnorm,
                             vpin=vpin, lam=lam, vwap=vwap, clv=clv, relv=relv, from_open=from_open,
                             new_hi=h >= hi_so_far, new_lo=l <= lo_so_far, d6=d6), index=g.index)


def _stop(entry, side, level):
    """Structure stop, pushed out to at least MIN_STOP_PCT from the entry."""
    floor = entry * (1 - side * MIN_STOP_PCT / 100)
    if level is None or not np.isfinite(level) or (entry - level) * side <= 0:
        return floor
    return min(level, floor) if side == 1 else max(level, floor)


def bar_signals(F, vpin_ref=None):
    """First signal of each bar family and side in one session's flow frame F. Returns [(fam, side, i0, entry, stop)]
    with i0 = the entry bar (the bar AFTER the signal bar), entry = its open. The signal bar is never the last row,
    so a still-forming last bar can only be an entry bar."""
    out, seen = [], set()
    n = len(F)
    if n < 5:
        return out
    a = {k: F[k].to_numpy() for k in ("tm", "o", "h", "l", "c", "v", "z", "dnorm", "vpin", "vwap", "clv", "relv",
                                       "from_open", "new_hi", "new_lo", "d6")}
    vpf = a["vpin"].astype(float)
    vref = vpin_ref if vpin_ref is not None and np.isfinite(vpin_ref) else (
        np.nanmedian(vpf) if np.isfinite(vpf).any() else np.nan)
    v6 = pd.Series(a["v"].astype(float)).rolling(6, min_periods=6).sum().to_numpy()
    for i in range(3, n - 1):
        t_next = a["tm"][i + 1]
        if t_next < FIRST_ENTRY or t_next > LAST_ENTRY:
            continue
        entry = float(a["o"][i + 1])
        lo3, hi3 = float(a["l"][max(0, i - 2):i + 1].min()), float(a["h"][max(0, i - 2):i + 1].max())
        cands = []
        # absorption: heavy bar (≥ 2× the session's average bar so far), small move (|z| < 0.5) after ≥ 0.5% away
        # from the open, closing in the top (bottom) 30% of its range → reversal
        if a["relv"][i] >= 2.0 and abs(a["z"][i]) < 0.5:
            if a["from_open"][i] <= -0.005 and a["clv"][i] >= 0.4:
                cands.append(("absorb", 1, lo3))
            if a["from_open"][i] >= 0.005 and a["clv"][i] <= -0.4:
                cands.append(("absorb", -1, hi3))
        # divergence: new session high (low) on this bar while the last 30 minutes of signed flow point the other way
        if i >= 6 and np.isfinite(a["d6"][i]) and np.isfinite(v6[i]):
            if a["new_hi"][i] and a["d6"][i] < -0.15 * v6[i]:
                cands.append(("diverge", -1, float(a["h"][i])))
            if a["new_lo"][i] and a["d6"][i] > 0.15 * v6[i]:
                cands.append(("diverge", 1, float(a["l"][i])))
        # calm flow momentum
        if np.isfinite(vpf[i]) and np.isfinite(vref) and vpf[i] < vref:
            if a["dnorm"][i] >= 0.25 and a["c"][i] > a["vwap"][i]:
                cands.append(("flowmo", 1, lo3))
            if a["dnorm"][i] <= -0.25 and a["c"][i] < a["vwap"][i]:
                cands.append(("flowmo", -1, hi3))
        for fam, side, lvl in cands:
            if (fam, side) in seen:
                continue
            seen.add((fam, side))
            out.append((fam, side, i + 1, entry, _stop(entry, side, lvl)))
    return out


def depth_signals(B, ref):
    """Signals from 5-minute bars that carry recorded book features (to_5min). `ref` = medians / spreads of the
    features from EARLIER recorded sessions (depth_reference). Returns [(fam, side, i0, entry, stop)]."""
    out, seen = [], set()
    n = len(B)
    if n < 4 or not ref:
        return out
    tm = B.index.hour.to_numpy() * 60 + B.index.minute.to_numpy()
    z = {k: (B[k].to_numpy(float) - ref[k][0]) / (ref[k][1] or 1) for k in ("ofi", "oir5", "micro_bps")}
    vol = np.nan_to_num(B.Volume.to_numpy(float))
    flat = np.abs(B.Close.to_numpy(float) / B.Open.to_numpy(float) - 1) < 0.001
    o, h, l = (B[k].to_numpy(float) for k in ("Open", "High", "Low"))
    spread_ok = B.spread_bps.to_numpy(float) <= SPREAD_SPIKE * ref["spread_bps"][0]
    pull_b, pull_a = np.nan_to_num(B.pull_bid.to_numpy(float)), np.nan_to_num(B.pull_ask.to_numpy(float))
    ab_b, ab_a = np.nan_to_num(B.absorb_bid.to_numpy(float)), np.nan_to_num(B.absorb_ask.to_numpy(float))
    depth = np.nan_to_num(B.depth.to_numpy(float))
    for i in range(2, n - 1):
        if tm[i + 1] < FIRST_ENTRY or tm[i + 1] > LAST_ENTRY or not spread_ok[i]:
            continue
        entry = float(o[i + 1])
        cands = []
        zs = [z["ofi"][i], z["oir5"][i], z["micro_bps"][i]]
        if all(np.isfinite(zs)):
            if min(zs) >= 1.0 and sum(zs) >= 4.0:
                cands.append(("book", 1, float(l[max(0, i - 2):i + 1].min())))
            if max(zs) <= -1.0 and sum(zs) <= -4.0:
                cands.append(("book", -1, float(h[max(0, i - 2):i + 1].max())))
        if flat[i] and vol[i] > 0:
            if ab_b[i] >= 0.35 * vol[i] and ab_b[i] > 2 * ab_a[i]:
                cands.append(("iceberg", 1, float(l[max(0, i - 2):i + 1].min())))
            if ab_a[i] >= 0.35 * vol[i] and ab_a[i] > 2 * ab_b[i]:
                cands.append(("iceberg", -1, float(h[max(0, i - 2):i + 1].max())))
        if depth[i] > 0:
            pb, pa = pull_b[i] / depth[i], pull_a[i] / depth[i]
            if pa >= ref["pull"][1] and pa > 3 * pb:
                cands.append(("vacuum", 1, float(l[max(0, i - 2):i + 1].min())))
            if pb >= ref["pull"][1] and pb > 3 * pa:
                cands.append(("vacuum", -1, float(h[max(0, i - 2):i + 1].max())))
        for fam, side, lvl in cands:
            if (fam, side) in seen:
                continue
            seen.add((fam, side))
            out.append((fam, side, i + 1, entry, _stop(entry, side, lvl)))
    return out


def depth_reference(bars_by_day):
    """{feature: (median, spread)} from earlier sessions' 5-minute book bars; spread = 1.4826 × MAD. 'pull' holds the
    median and the 90th percentile of depth pulled per bar as a share of depth."""
    if not bars_by_day:
        return None
    B = pd.concat(bars_by_day)
    if len(B) < 30:
        return None
    ref = {}
    for k in ("ofi", "oir5", "micro_bps", "spread_bps"):
        x = B[k].to_numpy(float)
        x = x[np.isfinite(x)]
        if not len(x):
            return None
        med = float(np.median(x))
        ref[k] = (med, float(1.4826 * np.median(np.abs(x - med))) or float(np.std(x)) or 1.0)
    p = (np.nan_to_num(B.pull_bid.to_numpy(float)) + np.nan_to_num(B.pull_ask.to_numpy(float))) / 2 / \
        np.maximum(np.nan_to_num(B.depth.to_numpy(float)), 1)
    ref["pull"] = (float(np.median(p)), float(np.quantile(p, 0.9)) or 1.0)
    return ref


# ======================================================================================== flow as a filter
def filter_values(F, i0, side, B=None):
    """With (+1) / against (−1) / neutral (0) for an existing signal entering at bar i0 on `side`, from the bar just
    before it. F = bar_flow frame of the session; B = its recorded book bars if any."""
    k = i0 - 1
    if k < 0 or k >= len(F):
        return {f: 0 for f in FILTERS}
    r = F.iloc[k]
    out = dict(flow_with=int(np.sign(r.dnorm) * side) if abs(r.dnorm) >= 0.05 else 0)
    vp = F.vpin.iloc[:k + 1].to_numpy(float)
    vp = vp[np.isfinite(vp)]
    out["vpin_calm"] = (1 if r.vpin <= np.median(vp) else -1) if len(vp) >= 4 and np.isfinite(r.vpin) else 0
    ab = 0
    for j in range(max(0, k - 2), k + 1):
        rv, zz, cl = F.relv.iat[j], F.z.iat[j], F.clv.iat[j]
        if rv >= 2.0 and abs(zz) < 0.5 and abs(cl) >= 0.4:
            ab = int(np.sign(cl) * side)
    out["absorb_with"] = ab
    bw = 0
    if B is not None and len(B) > k and "oir5" in B:
        s = np.nansum([np.sign(B.ofi.iloc[k]), np.sign(B.oir5.iloc[k]), np.sign(B.micro_bps.iloc[k])])
        bw = int(np.sign(s) * side) if abs(s) >= 2 else 0
    out["book_with"] = bw
    return out


def walk_forward(g, feat, months, min_n=30, warm=3):
    """Monthly walk-forward: month m keeps the group (feature +1, −1 or all) with the best net R per trade on the
    months before it (a group needs `min_n` trades). Only months after the first `warm` are scored."""
    kept = []
    for k, m in enumerate(months):
        if k < warm:
            continue
        past = g[g.month < m]
        best, rule = (past.net.mean() if len(past) else -9), 0
        for v in (1, -1):
            sub = past[past[feat] == v]
            if len(sub) >= min_n and sub.net.mean() > best:
                best, rule = sub.net.mean(), v
        cur = g[g.month == m]
        kept.append(cur if rule == 0 else cur[cur[feat] == rule])
    return pd.concat(kept) if kept else g.iloc[:0]


# ======================================================================================== the study
def _sim(F, i0, side, entry, stop, cost_pct, rr):
    import research as rs
    A = dict(o=F.o.to_numpy(float), h=F.h.to_numpy(float), l=F.l.to_numpy(float), tm=F.tm.to_numpy())
    s = rs.simulate(A, i0, side, entry, stop, cost_pct, rrs=[rr])
    return None if s is None else s[0][0]


def sessions(bars):
    """bars (ts, symbol, OHLCV) → {symbol: [(day, DataFrame)]} inside 09:15–15:30."""
    b = bars.copy()
    b["ts"] = pd.to_datetime(b.ts)
    b = b[(b.ts.dt.hour * 60 + b.ts.dt.minute >= 555) & (b.ts.dt.hour * 60 + b.ts.dt.minute < 930)]
    out = {}
    for sym, g in b.groupby("symbol"):
        g = g.set_index("ts").sort_index()
        out[sym] = [(str(d), x) for d, x in g.groupby(g.index.date) if len(x) >= 15]
    return out


def bar_study(bars, cost_pct=0.10, rr=2.0, raw=None):
    """Run the trade-flow half on every session: (signals DataFrame with net R per trade, flow frames by
    (day, symbol) for the filter study). Rolling sigma / volume / VPIN references come from the 10 earlier sessions."""
    rows, frames = [], {}
    for sym, days in sessions(bars).items():
        rets, vols, vps = [], [], []
        for d, g in days:
            sig = float(np.median(rets[-10:])) if rets else None
            adv = float(np.mean(vols[-10:])) if vols else None
            vref = float(np.median(vps[-10:])) if vps else None
            F = bar_flow(g, sig, adv)
            frames[(d, sym)] = F
            if sig is not None:
                for fam, side, i0, entry, stop in bar_signals(F, vref):
                    r = _sim(F, i0, side, entry, stop, cost_pct, rr)
                    if r is None:
                        continue
                    sp = abs(entry - stop) / entry * 100
                    rows.append((d, sym, fam, side, i0, entry, stop, sp, r))
            p = np.r_[g.Open.iloc[0], g.Close.to_numpy(float)[:-1]]
            rets.append(float(np.std(g.Close.to_numpy(float) / p - 1)))
            vols.append(float(g.Volume.sum()))
            vv = F.vpin.to_numpy(float)
            if np.isfinite(vv).any():
                vps.append(float(np.nanmedian(vv)))
    S = pd.DataFrame(rows, columns=["day", "symbol", "fam", "side", "i", "entry", "stop", "stop_pct", "net"])
    if len(S):
        S["cost"] = cost_pct / S.stop_pct
        S["gross"] = S.net + S.cost
        S["month"] = S.day.str[:7]
    return S, frames


def judge(t, n_tests):
    import research as rs
    if t is None or not len(t):
        return dict(n=0, status="research", why="no trades")
    st_, why, ps = rs.proof(len(t), t.net.sum(), (t.net ** 2).sum(), t.cost.sum(), n_tests)
    ps.update(status=st_, why="; ".join(why) or "passes the proof gate")
    return ps


def compare(bars, raw, depth5=None, cost_pct=0.10, rr_col="r2", minstop=MIN_STOP_PCT, exclude=("vwap", "revert"),
            warm=3):
    """Side-by-side proof of: Stock Lab's existing setups (unseen months), the bar-flow signals, the existing setups
    kept only when flow agrees (walk-forward), and the recorded-depth signals. All rows are deflated together.
    depth5 = {(day, symbol): 5-minute book bars} from the recorder (may be empty).
    Returns dict(table=DataFrame, trades=DataFrame of every scored trade, n_tests, notes)."""
    import research as rs
    rr = float(rr_col[1:])
    S, frames = bar_study(bars, cost_pct, rr, raw)
    R = raw.copy()
    R["day"] = R.day.astype(str)
    R = R[(R.stop_pct >= minstop) & (R.vi == 0) & ~R.fam.isin(list(exclude))].copy()
    R["cost"] = cost_pct / R.stop_pct
    R["net"] = R[rr_col]
    R["gross"] = R.net + R.cost
    R["month"] = R.day.str[:7]
    months = sorted(set(R.month) | (set(S.month) if len(S) else set()))
    oos = months[warm:]
    # flow values for every existing signal
    vals = {f: [] for f in FILTERS}
    for d, sym, i0, side in zip(R.day, R.symbol, R.i, R.side):
        F = frames.get((d, sym))
        fv = filter_values(F, int(i0), int(side), (depth5 or {}).get((d, sym))) if F is not None else {f: 0 for f in FILTERS}
        for f in FILTERS:
            vals[f].append(fv[f])
    for f in FILTERS:
        R[f] = vals[f]
    feats = [f for f in FILTERS if R[f].abs().sum() > 0]
    fams = sorted(R.fam.unique())
    # depth signals on recorded days (thresholds fixed in advance; each day is scored against the days before it)
    D = pd.DataFrame()
    if depth5:
        drows = []
        by_day = {}
        for (d, sym), B in depth5.items():
            by_day.setdefault(d, []).append((sym, B))
        dlist = sorted(by_day)
        for k, d in enumerate(dlist):
            ref = depth_reference([B for dd in dlist[:k] for _, B in by_day[dd]])
            if ref is None:
                continue
            for sym, B in by_day[d]:
                Fb = pd.DataFrame(dict(o=B.Open, h=B.High, l=B.Low, tm=B.index.hour * 60 + B.index.minute), index=B.index)
                for fam, side, i0, entry, stop in depth_signals(B, ref):
                    r = _sim(Fb, i0, side, entry, stop, cost_pct, rr)
                    if r is not None:
                        sp = abs(entry - stop) / entry * 100
                        drows.append((d, sym, fam, side, i0, entry, stop, sp, r))
        D = pd.DataFrame(drows, columns=["day", "symbol", "fam", "side", "i", "entry", "stop", "stop_pct", "net"])
        if len(D):
            D["cost"] = cost_pct / D.stop_pct
            D["gross"] = D.net + D.cost
    n_tests = len(fams) + len(BAR_FAMILIES) + len(fams) * len(feats) + len(DEPTH_FAMILIES)
    rows, trades = [], []

    def add(kind, code, name, t):
        ps = judge(t, n_tests)
        rows.append(dict(kind=kind, code=code, name=name, **{k: ps.get(k) for k in
                                                             ("n", "net", "gross", "cost", "dsr", "status", "why")}))
        if t is not None and len(t):
            trades.append(t.assign(kind=kind, code=code)[["day", "symbol", "side", "net", "cost", "kind", "code"]])

    for fam in fams:
        add("existing", fam, rs.FAMILIES[fam][0] if fam in rs.FAMILIES else fam, R[(R.fam == fam) & R.month.isin(oos)])
    for fam, (name, _) in BAR_FAMILIES.items():
        t = S[(S.fam == fam) & S.month.isin(oos)] if len(S) else None
        add("flow", fam, name, t)
    for fam in fams:
        g = R[R.fam == fam]
        for f in feats:
            add("existing+flow", f"{fam}|{f}", f"{rs.FAMILIES[fam][0] if fam in rs.FAMILIES else fam} + {f}",
                walk_forward(g, f, months, warm=warm, min_n=30 if warm >= 3 else 10))
    for fam, (name, _) in DEPTH_FAMILIES.items():
        add("depth", fam, name, D[D.fam == fam] if len(D) else None)
    T = pd.DataFrame(rows)
    notes = dict(sessions=int(R.day.nunique()), signals=int(len(R)), flow_signals=int(len(S)),
                 depth_days=int(len({d for d, _ in (depth5 or {})})), months=months, oos_from=oos[0] if oos else None,
                 features=feats, cost_pct=cost_pct, rr=rr)
    return dict(table=T, trades=pd.concat(trades, ignore_index=True) if trades else pd.DataFrame(), n_tests=n_tests,
                notes=notes)


# ======================================================================================== today (personal-use picks)
def today_picks(data, depth_now=None, history=None):
    """Bar-flow signals on today's 5-minute bars for each symbol (practice picks for the reviewer section only).
    data = {symbol: OHLCV DataFrame incl. earlier sessions}; depth_now = {symbol: snapshot dict} from a live quote.
    Returns a list of dicts (symbol, fam, name, side, entry, stop, target, time, book)."""
    out = []
    for sym, df in (data or {}).items():
        if df is None or len(df) < 30:
            continue
        df = df[(df.index.hour * 60 + df.index.minute >= 555) & (df.index.hour * 60 + df.index.minute < 930)]
        days = [(d, g) for d, g in df.groupby(df.index.date)]
        if len(days) < 2:
            continue
        past = days[-11:-1]
        rets = [float(np.std(g.Close.to_numpy(float) / np.r_[g.Open.iloc[0], g.Close.to_numpy(float)[:-1]] - 1))
                for _, g in past]
        sig, adv = float(np.median(rets)), float(np.mean([g.Volume.sum() for _, g in past]))
        d, g = days[-1]
        if len(g) < 5:
            continue
        F = bar_flow(g, sig, adv)
        # the signal bar is always a closed bar; the entry bar (its open) may be the one still forming
        for fam, side, i0, entry, stop in bar_signals(F):
            risk = abs(entry - stop)
            book = None
            if depth_now and sym in depth_now and depth_now[sym]:
                s = depth_now[sym]
                den = (s.get("bq1") or 0) + (s.get("aq1") or 0)
                book = dict(oir1=((s.get("bq1") or 0) - (s.get("aq1") or 0)) / den if den else None,
                            agrees=None)
                if book["oir1"] is not None:
                    book["agrees"] = bool(np.sign(book["oir1"]) == side)
            out.append(dict(symbol=sym, fam=fam, name=BAR_FAMILIES[fam][0], side=int(side), entry=float(entry),
                            stop=float(stop), target=float(entry + side * 2 * risk), time=F.index[i0], book=book))
    return sorted(out, key=lambda x: x["time"], reverse=True)
