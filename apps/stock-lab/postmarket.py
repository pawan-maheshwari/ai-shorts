"""
Post-market debrief — at 15:45 IST the desk reviews the day against its own plan, then hands lessons to tomorrow.

Steps:
  1. The day vs the plan: the 08:30 regime prior and implied open vs what Nifty did; each stock's 08:30 bias and
     09:30 view vs its move.
  2. Why calls missed — each losing call gets one cause, because each needs a different fix:
       priced in (the gap took the move), costs (move too small to pay for the round trip), regime miss (the call
       went with the regime read and the market went the other way), news (Sentinel flagged the stock), faded
       after the first hour (right at 10:30, wrong by 15:15), wrong read (none of the above).
  3. Which step added value today: 08:30 brief, open check, 09:30 revision, paper trades, Risk blocks (blocked
     trades are shadow-tested, so a block that dodged a loss counts as a save).
  4. Notes for tomorrow: lessons (rules always; an LLM write-up when a key is set) and a watchlist built from
     today's completed session. The lessons go into tomorrow's 08:30 brief.
A rolling five-session roll-up and a cue scoreboard (which global cues have called the Indian open well) are
built in the app from the stored debriefs.

Everything here reviews a finished session, so it may use all of today's data. Shadow mode: nothing here
changes a live trade or a setting.
"""
import json
import re
from datetime import datetime, time as dtime, timezone

import numpy as np
import pandas as pd

import premarket as pm

CAUSES = {"priced_in": "Priced in by the gap", "costs": "Move too small for costs", "regime": "Regime miss",
          "news": "News / event", "faded": "Faded after the first hour", "wrong": "Wrong read"}
FIXES = {"priced_in": "require 'room left' at the open before acting on an overnight idea",
         "costs": "skip calls whose expected move is under about three times the round-trip cost",
         "regime": "size down when the regime read rests on a small overnight move",
         "news": "stand aside on stocks the Sentinel flags, or wait for the first hour",
         "faded": "take part profits or trail the stop after the first hour",
         "wrong": "look again at the thesis inputs that misled — the read itself was off"}


# ============================================================================ outcomes
def day_moves(df, d):
    """One stock on day d: gap %, open→15:15 %, 09:30→15:15 %, 09:30→10:30 %. NaN when missing."""
    nan = dict(gap=np.nan, mo=np.nan, m30=np.nan, m1h=np.nan)
    if df is None or df.empty:
        return nan
    oo = pm.open_outcomes(df).get(d)
    if not oo:
        return nan
    g = df[df.index.date == d]
    g = g[(g.index.time >= dtime(9, 15)) & (g.index.time < dtime(15, 30))]
    a, b = g[g.index.time < dtime(9, 30)], g[g.index.time < dtime(10, 30)]
    m1h = (float(b.Close.iloc[-1]) / float(a.Close.iloc[-1]) - 1) * 100 if len(a) and len(b) > len(a) else np.nan
    return dict(gap=oo[0], mo=oo[1], m30=oo[2], m1h=m1h)


def realised_regime(nifty_mo, breadth):
    """What the session turned out to be, on the same labels as the 08:30 prior."""
    if not np.isfinite(nifty_mo):
        return "—"
    if nifty_mo > 0.4 and (not np.isfinite(breadth) or breadth >= 0.55):
        return "risk_on"
    if nifty_mo < -0.4 and (not np.isfinite(breadth) or breadth <= 0.45):
        return "risk_off"
    return "mixed"


def cause(side, plan, mv, nifty_mo, regime, sentinel, cost, stage):
    """One cause for one losing call. stage '0830' is scored from the open, '0930' from 09:30."""
    m = mv["mo"] if stage == "0830" else mv["m30"]
    if not np.isfinite(m):
        return None
    if sentinel in ("HIGH", "MEDIUM"):
        return "news"
    if stage == "0830" and plan and np.isfinite(mv["gap"]) and side * mv["gap"] > plan.get("cap", 0.5):
        return "priced_in"
    if abs(m) < 2 * cost:
        return "costs"
    if stage == "0930" and np.isfinite(mv["m1h"]) and side * mv["m1h"] > cost:
        return "faded"
    reg_side = {"risk_on": 1, "risk_off": -1}.get(regime, 0)
    if reg_side == side and np.isfinite(nifty_mo) and nifty_mo * side < -0.3:
        return "regime"
    return "wrong"


# ============================================================================ the debrief
def build(d, data, nifty_df, pre_entry, desk_views, desk_by, paper, sentinel, cost, breadth_syms=None):
    """Rule debrief for day d.
    data: {symbol: 5-min bars incl. day d}. nifty_df: Nifty 5-min bars. pre_entry: today's premarket_log entry or
    None. desk_views: today's 09:30 views [{symbol, view, confidence, thesis}]. paper: DataFrame from
    Store.paper_list for day d. sentinel: {symbol: level}."""
    nm = day_moves(nifty_df, d)
    syms = sorted(set(data) | {v["symbol"] for v in desk_views or []})
    mvs = {s: day_moves(data.get(s), d) for s in syms}
    ups = [mvs[s]["mo"] > 0 for s in (breadth_syms or syms) if np.isfinite(mvs.get(s, {}).get("mo", np.nan))]
    breadth = float(np.mean(ups)) if ups else np.nan
    pb = (pre_entry or {}).get("llm") or (pre_entry or {}).get("rules")
    plans = {p["symbol"]: p for p in (pb or {}).get("plans", [])}
    regime_prior = (pb or {}).get("regime")
    real = realised_regime(nm["mo"], breadth)
    dv = {v["symbol"]: v for v in desk_views or []}
    rows, causes = [], []
    tot = dict(pre=0.0, pre_n=0, gated=0.0, gated_n=0, desk=0.0, desk_n=0, rev=0.0)
    for s in sorted(set(plans) | set(dv)):
        mv = mvs.get(s) or day_moves(None, d)
        p, v = plans.get(s), dv.get(s)
        b = (p or {}).get("bias", "none")
        sp = {"long": 1, "short": -1}.get(b, 0)
        sd = {"long": 1, "short": -1}.get((v or {}).get("view", "none"), 0)
        npre = sp * mv["mo"] - cost if sp and np.isfinite(mv["mo"]) else (0.0 if not sp else np.nan)
        ndesk = sd * mv["m30"] - cost if sd and np.isfinite(mv["m30"]) else (0.0 if not sd else np.nan)
        ok = bool(p) and pm.check_ok(p, mv["gap"])
        if sp and np.isfinite(npre):
            tot["pre"] += npre
            tot["pre_n"] += 1
            if ok:
                tot["gated"] += npre
                tot["gated_n"] += 1
        if sd and np.isfinite(ndesk):
            tot["desk"] += ndesk
            tot["desk_n"] += 1
        # revision: both held 09:30 → 15:15
        if (sp or sd) and np.isfinite(mv["m30"]):
            a = sp * mv["m30"] - cost if sp else 0.0
            tot["rev"] += (ndesk if np.isfinite(ndesk) else 0.0) - a
        c_pre = cause(sp, p, mv, nm["mo"], regime_prior, sentinel.get(s), cost, "0830") \
            if sp and np.isfinite(npre) and npre < 0 else None
        c_desk = cause(sd, p, mv, nm["mo"], regime_prior, sentinel.get(s), cost, "0930") \
            if sd and np.isfinite(ndesk) and ndesk < 0 else None
        causes += [dict(stage="08:30", symbol=s, cause=c_pre, net=npre)] if c_pre else []
        causes += [dict(stage="09:30", symbol=s, cause=c_desk, net=ndesk)] if c_desk else []
        rows.append(dict(symbol=s, bias=b, check=pm.check(p, mv["gap"]) if p else "—",
                         view=(v or {}).get("view", ""), gap=mv["gap"], mo=mv["mo"], m30=mv["m30"],
                         net_pre=npre, net_desk=ndesk, cause_pre=c_pre, cause_desk=c_desk))
    # paper trades and the Risk agent's blocks (skipped trades are shadow-tested, so their R is what was avoided)
    pt = dict(n=0, r=0.0, blocked=0, saved=0, missed=0, saved_r=0.0, by_setup={})
    if paper is not None and len(paper):
        for r in paper.itertuples():
            dd = r.data or {}
            rr = dd.get("r")
            if rr is None or not np.isfinite(rr):
                continue
            if r.status == "CLOSED":
                pt["n"] += 1
                pt["r"] += rr
                su = dd.get("setup") or "?"
                n0, r0 = pt["by_setup"].get(su, (0, 0.0))
                pt["by_setup"][su] = (n0 + 1, r0 + rr)
            elif r.status == "SKIPPED" and dd.get("exit_price") is not None:
                pt["blocked"] += 1
                pt["saved" if rr < 0 else "missed"] += 1
                pt["saved_r"] += -rr
    cc = pd.Series([c["cause"] for c in causes]).value_counts().to_dict() if causes else {}
    lessons = rule_lessons(cc, tot, pt, regime_prior, real, (pb or {}).get("implied_gap"), nm["gap"], cost)
    return dict(day=str(d), ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                nifty=dict(gap=nm["gap"], mo=nm["mo"], m30=nm["m30"], breadth=breadth),
                regime_prior=regime_prior, regime_real=real, implied_gap=(pb or {}).get("implied_gap"),
                pre_by=("llm" if (pre_entry or {}).get("llm") else "rules") if pb else None, desk_by=desk_by,
                totals=tot, paper=pt, causes=causes, cause_counts=cc, rows=rows, lessons=lessons, llm=None)


def rule_lessons(cc, tot, pt, prior, real, ig, ngap, cost):
    out = []
    n = sum(cc.values())
    if n:
        top, k = max(cc.items(), key=lambda kv: kv[1])
        out.append(f"{k} of {n} losing calls: {CAUSES[top].lower()} — {FIXES[top]}.")
    if prior and real != "—":
        out.append(f"Regime prior {pm.REGIME_TXT.get(prior, prior)}, session turned out "
                   f"{pm.REGIME_TXT.get(real, real)}" + (" — the prior held." if prior == real else
                                                         " — weigh the open more than the overnight cues tomorrow."))
    if ig is not None and np.isfinite(ngap):
        out.append(f"Implied open {ig:+.2f}%, Nifty opened {ngap:+.2f}% "
                   + ("(close)." if abs(ngap - ig) < 0.25 else "(off by more than 0.25 pp)."))
    if tot["pre_n"] and tot["gated_n"] < tot["pre_n"]:
        d = tot["gated"] - tot["pre"]
        out.append(f"The open check {'helped' if d > 0 else 'cost'} {abs(d):.2f}% today by "
                   f"{'skipping' if d > 0 else 'blocking'} {tot['pre_n'] - tot['gated_n']} bias(es).")
    if tot["pre_n"] or tot["desk_n"]:
        out.append(f"09:30 revision {'added' if tot['rev'] > 0 else 'lost'} {abs(tot['rev']):.2f}% against the 08:30 view.")
    if pt["blocked"]:
        out.append(f"Risk blocked {pt['blocked']} trade(s): {pt['saved']} would have lost, {pt['missed']} would have won "
                   f"({pt['saved_r']:+.1f}R net for the blocks).")
    return out[:5]


# ============================================================================ the LLM write-up
SYSTEM = ("You are the head of an Indian (NSE) intraday desk writing the post-market debrief at 15:45 IST. You get "
          "the day's plan, what happened and the scored calls. Be specific and short: what worked, what did not and "
          "why, and at most three lessons the 08:30 strategist should apply tomorrow. Describe, never promise "
          "returns. Reply with JSON only.")


def llm_debrief(entry, watch, api_key):
    import agents as ag
    t, pt, nf = entry["totals"], entry["paper"], entry["nifty"]
    rows = "\n".join(f"- {r['symbol']}: 08:30 {r['bias']} ({r['check']}), 09:30 {r['view'] or 'n/a'}; gap {r['gap']:+.2f}%, "
                     f"open→15:15 {r['mo']:+.2f}%, 09:30→15:15 {r['m30']:+.2f}%"
                     + (f"; 08:30 miss: {CAUSES[r['cause_pre']]}" if r["cause_pre"] else "")
                     + (f"; 09:30 miss: {CAUSES[r['cause_desk']]}" if r["cause_desk"] else "")
                     for r in entry["rows"] if r["bias"] != "none" or r["view"] in ("long", "short")
                     if all(np.isfinite(x) for x in (r["gap"], r["mo"], r["m30"])))
    prompt = (f"DAY {entry['day']}: Nifty gap {nf['gap']:+.2f}%, open→15:15 {nf['mo']:+.2f}%, breadth "
              f"{np.nan_to_num(nf['breadth'] if nf['breadth'] is not None else np.nan) * 100:.0f}% up. Regime prior {entry['regime_prior']}, turned out {entry['regime_real']}; "
              f"implied open {entry['implied_gap']}.\nTOTALS: 08:30 biases {t['pre']:+.2f}% over {t['pre_n']}; with open check "
              f"{t['gated']:+.2f}% over {t['gated_n']}; 09:30 views {t['desk']:+.2f}% over {t['desk_n']}; revision "
              f"{t['rev']:+.2f}%. Paper trades {pt['n']} closed, {pt['r']:+.1f}R; Risk blocked {pt['blocked']} "
              f"({pt['saved']} saves).\nCALLS:\n{rows or '- none'}\nRULE LESSONS:\n" + "\n".join(f"- {x}" for x in entry["lessons"])
              + f"\nTOMORROW'S WATCHLIST (from today's close): {watch or 'n/a'}\n\n"
              'Return {"summary":"<=90 words","lessons":["<=25 words", ...at most 3],"watch":"<=40 words on what to watch at tomorrow\'s open"}')
    txt, err = ag.llm_call(prompt, api_key, 900, SYSTEM, tier="smart")
    m = re.search(r"\{.*\}", txt or "", re.S)
    try:
        js = json.loads(m.group(0)) if m else None
    except Exception:
        js = None
    if not js or not js.get("summary"):
        return None, err or "unreadable reply"
    return dict(summary=str(js["summary"])[:700], lessons=[str(x)[:200] for x in (js.get("lessons") or [])][:3],
                watch=str(js.get("watch", ""))[:300]), None


def watchlist(data, top=8):
    """Tomorrow's watchlist from today's completed session (the Morning setup's conditions)."""
    import morning
    T = morning.table(data, None)
    if T.empty:
        return []
    T = T[T.focus > 0].head(top)
    return [dict(symbol=r.symbol, why=r.why, close=round(float(r.prev_close), 2), chg=round(float(r.prev_chg), 2))
            for r in T.itertuples()]


def lessons_text(entry):
    """Yesterday's lessons as lines for the 08:30 brief (the LLM's if there are any, then the rules')."""
    if not entry:
        return None
    ls = ((entry.get("llm") or {}).get("lessons") or []) + entry.get("lessons", [])[:3]
    w = (entry.get("llm") or {}).get("watch")
    return "\n".join(f"- {x}" for x in ls[:5]) + (f"\n- Watch: {w}" if w else "") if ls or w else None


def finish(entry, data, api_key=None):
    """Add the watchlist and (with a key) the LLM write-up. Returns (entry, error or None)."""
    entry["watch"] = watchlist(data)
    err = None
    if api_key:
        wtxt = "; ".join(f"{w['symbol']} ({w['why']})" for w in entry["watch"])
        lb, err = llm_debrief(entry, wtxt, api_key)
        entry["llm"] = lb
    return entry, err


# ============================================================================ roll-ups (computed in the app)
def rollup(entries, n=5):
    """The last n debriefs added up: stage totals, causes, setups."""
    es = sorted(entries, key=lambda e: e["day"])[-n:]
    if not es:
        return None
    t = {k: sum(e["totals"].get(k, 0) for e in es) for k in ("pre", "pre_n", "gated", "gated_n", "desk", "desk_n", "rev")}
    cc, su = {}, {}
    for e in es:
        for k, v in (e.get("cause_counts") or {}).items():
            cc[k] = cc.get(k, 0) + v
        for k, (a, b) in ((e.get("paper") or {}).get("by_setup") or {}).items():
            n0, r0 = su.get(k, (0, 0.0))
            su[k] = (n0 + a, r0 + b)
    pr = [e for e in es if e.get("regime_prior") and e.get("regime_real") not in (None, "—")]
    return dict(days=[e["day"] for e in es], totals=t, causes=cc, setups=su,
                regime_hits=sum(e["regime_prior"] == e["regime_real"] for e in pr), regime_n=len(pr),
                paper_r=sum((e.get("paper") or {}).get("r", 0) for e in es),
                blocks=sum((e.get("paper") or {}).get("blocked", 0) for e in es),
                block_r=sum((e.get("paper") or {}).get("saved_r", 0) for e in es))


def cue_scoreboard(hist_moves_by_day, nifty_oo):
    """Which global cues have called the Indian session: how often each cue's overnight direction (signed the
    way the brief reads it) matched the Nifty gap and the Nifty open→15:15 move. hist_moves_by_day: {day: moves}."""
    rows = []
    for k, c in pm.CUE.items():
        sign = np.sign(pm.GLOBAL_W.get(k, 1.0)) or 1.0
        g_hit, d_hit, n = [], [], 0
        for d, mv in hist_moves_by_day.items():
            if k not in mv or d not in nifty_oo:
                continue
            gap, mo, _ = nifty_oo[d]
            x = sign * mv[k]["chg"]
            if abs(x) < 1e-9:
                continue
            n += 1
            if np.isfinite(gap):
                g_hit.append(np.sign(x) == np.sign(gap))
            if np.isfinite(mo):
                d_hit.append(np.sign(x) == np.sign(mo))
        if n >= 8:
            rows.append(dict(cue=c["label"], read=("as is" if sign > 0 else "inverted"), sessions=n,
                             gap_hit=float(np.mean(g_hit)) if g_hit else np.nan,
                             day_hit=float(np.mean(d_hit)) if d_hit else np.nan))
    return pd.DataFrame(rows).sort_values("gap_hit", ascending=False) if rows else pd.DataFrame()
