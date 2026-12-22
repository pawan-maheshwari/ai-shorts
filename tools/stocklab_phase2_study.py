"""
Desk redesign, phase 2 — do NSE positioning and flow data give the specialists a real edge? Research only.

Joins point-in-time features to every candidate signal of the year and asks, walk-forward, whether keeping only the
signals a feature favours turns a losing setup into one that passes the proof (research.proof: likely real after
deflating for every test run, and earning at least twice its costs before costs).

Inputs: the stocklab-study export (raw_signals.csv.gz, bars.csv.gz) and the stocklab-nse archive (fo_oi.csv,
delivery.csv, participant.csv, indices.csv, results.csv). Every end-of-day number is used only from the NEXT session.

Features, each "with the trade" (+1), "against" (−1) or neutral (0) for a signal's side:
  oi_build      previous day's stock-futures OI rose and price moved the trade's way (fresh positions behind the move)
  oi_unwind     previous day's OI fell (positions closed) — +1 means price moved the trade's way on covering
  delivery      previous day's delivery % above (+1) / below (−1) its own 20-day median, with price moving the trade's way
  pcr           previous day's put/call OI ratio high (bullish crowd hedged) for longs / low for shorts, by tercile
  fii_index     FII net index-futures position (long − short) rose the previous day the trade's way
  sector_day    the stock's sector index moved the trade's way the previous day
  sector_now    the stock's sector peers (watchlist) moved the trade's way from the open to the signal bar
  results       a results day or the day after (+1 on those days, 0 otherwise)
  votes         the other views combined: +1 when at least 3 more point with the trade than against it

Walk-forward: each month, a feature's rule ("keep +1", "keep −1" or "keep all") is chosen on the months before it,
then applied to that month. Only those out-of-sample months are scored.

Usage: python tools/stocklab_phase2_study.py STUDY_DIR NSE_DIR [OUT.md]
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import agents as ag  # noqa: E402
import research as rs  # noqa: E402

COST_PCT = 0.10
RR = "r2"
MINSTOP = rs.PANEL_MINSTOP
SECTOR_INDEX = {"Banks": "Nifty Bank", "Finance": "Nifty Financial Services", "Insurance": "Nifty Financial Services",
                "IT": "Nifty IT", "Auto": "Nifty Auto", "Metals": "Nifty Metal", "Energy": "Nifty Energy",
                "Power": "Nifty Energy", "FMCG": "Nifty FMCG", "Pharma": "Nifty Pharma", "Cement": "Nifty Commodities",
                "Consumer": "Nifty India Consumption", "Capital goods": "Nifty Infrastructure", "Telecom": "Nifty Media",
                "Realty": "Nifty Realty", "Adani": "Nifty Commodities"}
FEATURES = ["oi_build", "oi_unwind", "delivery", "pcr", "fii_index", "sector_day", "sector_now", "results"]
TESTED = FEATURES + ["votes"]


def prev_session(days):
    """{session: the session before it}."""
    d = sorted(days)
    return dict(zip(d[1:], d[:-1]))


def load(study, nse):
    raw = pd.read_csv(f"{study}/raw_signals.csv.gz")
    raw["day"] = raw.day.astype(str)
    raw = raw[(raw.stop_pct >= MINSTOP) & (raw.vi == 0) & ~raw.fam.isin(rs.PANEL_EXCLUDE)].copy()
    raw["cost"] = COST_PCT / raw.stop_pct
    raw["net"] = raw[RR]
    raw["gross"] = raw.net + raw.cost
    nse_ = {k: (pd.read_csv(f"{nse}/{k}.csv") if os.path.exists(f"{nse}/{k}.csv") and os.path.getsize(f"{nse}/{k}.csv") > 5
                else pd.DataFrame()) for k in ("fo_oi", "delivery", "participant", "indices", "results")}
    for k, v in nse_.items():
        if len(v) and "date" in v:
            v["date"] = pd.to_datetime(v.date).dt.date.astype(str)
    return raw, nse_


def stock_daily(nse_):
    fo, dl = nse_["fo_oi"], nse_["delivery"]
    if not len(fo) or not len(dl):
        return pd.DataFrame()
    x = fo.merge(dl, on=["date", "symbol"], how="outer").sort_values(["symbol", "date"])
    x["px_chg"] = np.sign(x.close - x.prev_close)
    x["oi_chg"] = np.sign(x.fut_oi_chg)
    x["deliv_med"] = x.groupby("symbol").deliv_per.transform(lambda s: s.rolling(20, min_periods=10).median().shift(1))
    x["deliv_hi"] = np.sign(x.deliv_per - x.deliv_med)
    x["pcr"] = x.pe_oi / x.ce_oi.replace(0, np.nan)
    return x


def sector_now(raw, study):
    """Peers' move from the open to the signal bar, per (day, symbol, bar), from the 5-minute bars."""
    b = pd.read_csv(f"{study}/bars.csv.gz", parse_dates=["ts"])
    b["day"] = b.ts.dt.date.astype(str)
    b["bar"] = b.groupby(["symbol", "day"]).cumcount()
    op = b.groupby(["symbol", "day"]).Open.transform("first")
    b["mv"] = b.Close / op - 1
    b["sector"] = b.symbol.map(ag.SECTOR)
    piv = b.pivot_table(index=["day", "bar"], columns="symbol", values="mv")
    out = {}
    for (d, s, i) in set(zip(raw.day, raw.symbol, raw.i)):
        sec = ag.SECTOR.get(s)
        peers = [p for p in piv.columns if ag.SECTOR.get(p) == sec and p != s]
        if not peers or (d, int(i)) not in piv.index:
            continue
        v = piv.loc[(d, int(i)), peers].mean()
        if np.isfinite(v):
            out[(d, s, int(i))] = float(v)
    return out


def features(raw, nse_, study):
    days = sorted(raw.day.unique())
    prev = prev_session(sorted(set(days) | set(nse_["delivery"].date if len(nse_["delivery"]) else [])))
    raw["pday"] = raw.day.map(prev)
    side = raw.side.values
    sd = stock_daily(nse_)
    if len(sd):
        k = sd.set_index(["date", "symbol"])
        j = raw[["pday", "symbol"]].merge(k, left_on=["pday", "symbol"], right_index=True, how="left")
        with_px = np.sign(j.px_chg.values) * side
        raw["oi_build"] = np.where(j.oi_chg.values > 0, with_px, 0)
        raw["oi_unwind"] = np.where(j.oi_chg.values < 0, with_px, 0)
        raw["delivery"] = np.where(j.deliv_hi.values > 0, with_px, np.where(j.deliv_hi.values < 0, -with_px, 0))
        q = sd.pcr.quantile([1 / 3, 2 / 3]).values
        lvl = np.where(j.pcr.values >= q[1], 1, np.where(j.pcr.values <= q[0], -1, 0))
        raw["pcr"] = lvl * side
    pt = nse_["participant"]
    if len(pt):
        f = pt[pt.participant.str.upper() == "FII"].copy()
        f["net"] = f.future_index_long - f.future_index_short
        f = f.sort_values("date")
        f["dnet"] = np.sign(f.net.diff())
        raw["fii_index"] = raw.pday.map(dict(zip(f.date, f.dnet))).fillna(0).values * side
    ix = nse_["indices"]
    if len(ix):
        ix["index_l"] = ix["index"].astype(str).str.lower()
        ix["chg_pct"] = pd.to_numeric(ix.chg_pct, errors="coerce")
        chg = {(r.date, r.index_l): r.chg_pct for r in ix.itertuples()}
        sec_idx = raw.symbol.map(lambda s: SECTOR_INDEX.get(ag.SECTOR.get(s), "")).str.lower()
        raw["sector_day"] = [np.sign(np.nan_to_num(chg.get((p, n), 0.0))) * sd_ for p, n, sd_ in zip(raw.pday, sec_idx, side)]
    sn = sector_now(raw, study)
    raw["sector_now"] = [np.sign(sn.get((d, s, int(i)), 0)) * sd_ for d, s, i, sd_ in
                         zip(raw.day, raw.symbol, raw.i, side)]
    rz = nse_["results"]
    if len(rz) and "results" in rz:
        rz = rz[rz.results.astype(str).str.lower() == "true"]
        on = set(zip(rz.date, rz.symbol))
        on |= {(prev_after, s) for d, s in list(on) for prev_after in [next((x for x in days if x > d), None)] if prev_after}
        raw["results"] = [1 if (d, s) in on else 0 for d, s in zip(raw.day, raw.symbol)]
    for f in FEATURES:
        if f in raw:
            raw[f] = pd.to_numeric(raw[f], errors="coerce").fillna(0).astype(int)
    # a first look at phase 3: do the views agree? +1 when at least 3 more point with the trade than against it
    tot = raw[[f for f in FEATURES if f in raw and f != "results"]].sum(axis=1)
    raw["votes"] = np.where(tot >= 3, 1, np.where(tot <= -3, -1, 0))
    return raw


def walk_forward(g, feat, months):
    """Monthly walk-forward: the rule for month m is the one (keep +1 / keep −1 / keep all) with the best net R per
    trade on the months before m (needs 30 trades in the kept group). Returns the out-of-sample trades kept."""
    kept = []
    for k, m in enumerate(months):
        if k < 3:
            continue
        past = g[g.month < m]
        best, rule = past.net.mean() if len(past) else -9, 0
        for v in (1, -1):
            sub = past[past[feat] == v]
            if len(sub) >= 30 and sub.net.mean() > best:
                best, rule = sub.net.mean(), v
        cur = g[g.month == m]
        kept.append(cur if rule == 0 else cur[cur[feat] == rule])
    return pd.concat(kept) if kept else g.iloc[:0]


def judge(t, n_tests):
    if not len(t):
        return dict(n=0)
    st_, why, ps = rs.proof(len(t), t.net.sum(), (t.net ** 2).sum(), t.cost.sum(), n_tests)
    ps.update(status=st_, why="; ".join(why))
    return ps


def main():
    study, nse, out = sys.argv[1], sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else None)
    raw, nse_ = load(study, nse)
    raw = features(raw, nse_, study)
    raw["month"] = raw.day.str[:7]
    months = sorted(raw.month.unique())
    feats = [f for f in TESTED if f in raw and raw[f].abs().sum() > 0]
    fams = sorted(raw.fam.unique())
    n_tests = len(feats) * len(fams)
    lines = [f"# Desk phase 2 — walk-forward feature study", "",
             f"{raw.day.nunique()} sessions, {len(raw):,} signals (first variant per family, stops ≥ {MINSTOP:g}%, "
             f"{RR[1:]}R target, {COST_PCT:g}% costs). Features with data: {', '.join(feats)}. "
             f"{n_tests} feature × family tests, deflated together.", ""]
    rows = []
    base_oos = raw[raw.month.isin(months[3:])]
    for fam in fams:
        g = raw[raw.fam == fam]
        b = judge(base_oos[base_oos.fam == fam], n_tests)
        rows.append(dict(family=rs.FAMILIES[fam][0], feature="(none)", **b))
        for f in feats:
            t = walk_forward(g, f, months)
            rows.append(dict(family=rs.FAMILIES[fam][0], feature=f, **judge(t, n_tests)))
    df = pd.DataFrame(rows)
    # descriptive (in-sample) split: R per trade when the feature is with / against the trade
    desc = []
    for f in feats:
        for v in (1, 0, -1):
            sub = raw[raw[f] == v]
            if len(sub):
                desc.append(dict(feature=f, value={1: "with", 0: "neutral", -1: "against"}[v], n=len(sub),
                                 gross=sub.gross.mean(), net=sub.net.mean()))
    dd = pd.DataFrame(desc)
    lines += ["## Out-of-sample (walk-forward) by family and feature", "",
              df.assign(net=df.net.round(3), gross=df.gross.round(3), cost=df.cost.round(3), dsr=df.dsr.round(2))
              [["family", "feature", "n", "net", "gross", "cost", "dsr", "status"]].to_string(index=False), "",
              "## Whole year, descriptive only (not walk-forward)", "",
              dd.round(3).to_string(index=False), ""]
    passed = df[(df.get("status") == "live") & (df.feature != "(none)")]
    lines.append(f"Passed the proof: {len(passed)} of {len(df[df.feature != '(none)'])}."
                 + ("" if not len(passed) else " " + ", ".join(f"{r.family}+{r.feature}" for r in passed.itertuples())))
    txt = "\n".join(lines)
    print(txt)
    if out:
        open(out, "w").write(txt + "\n")
        df.to_csv(out.replace(".md", ".csv"), index=False)
    print(json.dumps(dict(passed=len(passed), tests=n_tests)))


if __name__ == "__main__":
    main()
