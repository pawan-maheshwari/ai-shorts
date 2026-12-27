"""
Stock Lab proof cards — one honest card per strategy, every book (Dec 2026).

A card per strategy (return, drawdown, minimum capital, backtest and live record), done honestly: every result
after ALL costs, every losing trade listed, the backtest and the live practice record side by side so a gap
between them shows, and a plain verdict on what the evidence supports.

  * claude-trading-skills / trading-strategy-auditor: the verdict (validation.disposition) is always research only —
    the card says "not authorised to trade" whatever the numbers are
  * claude-trading-skills / signal-postmortem: live practice trades are classed right call / wrong call / no move,
    plus losses bigger than the planned risk (gaps and slippage)
  * vectorbt-backtesting-skills: robustness scorecard lines (validation.scorecard)
A card is a dict, so the same card feeds the app (html) and the explainer page (json).
"""
import html

import numpy as np
import pandas as pd

import validation as vd

STATUS = {"research": ("Research", "#5b6470"), "paper": ("Paper", "#b26b00"), "live": ("Passed", "#0f7b3f"),
          "off": ("Off", "#c2181f")}
DISP_COL = {"INVALID_BACKTEST": "#c2181f", "INSUFFICIENT_EVIDENCE": "#5b6470", "ARCHIVE": "#c2181f",
            "HOLD": "#b26b00", "SHADOW_REVIEW_CANDIDATE": "#0f7b3f"}


def card(key, book, name, rules, unit, status, why, back, back_r, back_when, live_r=None, live_when=None,
         live_labels=None, scorecard=None, disposition=None, disp_why="", min_capital="", kill="", source="",
         extra=None):
    """Assemble one card. back_r / live_r: per-trade (or per-month) results after costs in `unit`."""
    back_r = np.asarray(back_r if back_r is not None else [], float)
    live_r = np.asarray(live_r if live_r is not None else [], float)
    losers = []
    if len(live_r):
        lab = list(live_labels or [""] * len(live_r))
        lw = list(pd.to_datetime(pd.Series(live_when)).dt.strftime("%d %b %Y")) if live_when is not None else [""] * len(live_r)
        losers = [dict(day=d, what=w, r=float(x)) for d, w, x in zip(lw, lab, live_r) if x < 0]
    return dict(key=key, book=book, name=name, rules=rules, unit=unit, status=status, why=why,
                back=dict(back or {}, curve=[float(x) for x in np.cumsum(back_r)][-200:]),
                back_from=str(pd.Timestamp(min(back_when)).date()) if back_when is not None and len(back_when) else "",
                live=dict(vd.record(live_r), curve=[float(x) for x in np.cumsum(live_r)][-200:]),
                postmortem=vd.postmortem(live_r) if unit == "R" else None, losers=losers,
                scorecard=[(t, ok, d) for t, ok, d in (scorecard or [])], disposition=disposition, disp_why=disp_why,
                min_capital=min_capital, kill=kill, source=source, extra=extra or {})


# ------------------------------------------------------------------------------------------------ book builders
def intraday(panel, shadow):
    """Cards for the intraday specialists: backtest = their unseen-day record in the proof gate (research.panel),
    live = closed shadow-book practice trades (last 60 days)."""
    import research as rs
    out = []
    if not panel or panel.get("specialists") is None:
        return out
    sh = shadow if shadow is not None and len(shadow) else pd.DataFrame()
    if len(sh):
        sh = sh[sh.status != "OPEN"].copy()
        code_to_fam = {v[0]: k for k, v in rs.FAMILIES.items()}
        sh["fam_"] = sh["fam"] if "fam" in sh else sh.code.map(code_to_fam)
    killed = panel.get("killed", {}).get("race", {})
    for r in panel["specialists"].itertuples():
        pr = r.proof if isinstance(r.proof, dict) else {}
        back = dict(n=pr.get("n", 0), mean=pr.get("net"), gross=pr.get("gross"), cost=pr.get("cost"), dsr=pr.get("dsr"),
                    trials=pr.get("trials"))
        L = sh[sh.fam_ == r.fam].sort_values("day") if len(sh) else pd.DataFrame()
        lr = L.r.values if len(L) else []
        labels = [f"{'LONG' if s == 1 else 'SHORT'} {sym}" for s, sym in zip(L.side, L.symbol)] if len(L) else []
        status = "off" if r.fam in killed else r.ladder
        n = int(pr.get("n", 0) or 0)
        disp, dwhy = vd.disposition(n, rs.PROOF_MIN_N, pr.get("net", 0) or 0, r.ladder, [])
        out.append(card(f"i_{r.fam}", "Intraday", r.name, rs.FAMILIES[r.fam][1].split(":")[0], "R", status,
                        r.ladder_why or "", back, [], None, lr, L.day.values if len(L) else None, labels,
                        disposition=disp, disp_why=dwhy, kill=(f"Kill switch: {killed[r.fam][1]}" if r.fam in killed else ""),
                        min_capital="Sized to risk a set % of capital a trade",
                        source="Unseen-day record from the proof gate; practice = shadow book, last 60 days"))
    return out


def swing(study, journal):
    """Cards for the swing setups: backtest = trades on unseen quarters (swing_proof walk-forward), live = the swing
    journal's closed practice picks."""
    import swing_proof as sp
    out = []
    if not study or study.get("ladder") is None:
        return out
    oos = study.get("oos", pd.DataFrame())
    J = journal if journal is not None and len(journal) else pd.DataFrame()
    for r in study["ladder"].itertuples():
        if r.setup == "all":
            continue
        g = oos[oos.setup == r.setup].sort_values("day") if len(oos) else pd.DataFrame()
        back = dict(n=int(r.n), mean=r.net, gross=r.gross, cost=r.cost, dsr=r.dsr, win=r.win,
                    maxdd=vd.max_drawdown(g.r.values) if len(g) else None, worst=float(g.r.min()) if len(g) else None)
        L = J[(J.setup == r.setup) & (J.status == "closed")].sort_values("day") if len(J) else pd.DataFrame()
        lines = vd.scorecard(g.r.values, g.day.values, None, None, None) if len(g) else []
        disp, dwhy = vd.disposition(int(r.n), 60, r.net if r.n else 0, r.status, lines)
        out.append(card(f"s_{r.setup}", "Swing", r.name, sp.SETUPS.get(r.setup, (r.name, ""))[1] if r.setup in sp.SETUPS else "",
                        "R", r.status, r.why, back, g.r.values if len(g) else [], g.day.values if len(g) else None,
                        L.r.values if len(L) else [], L.day.values if len(L) else None,
                        list(L.symbol) if len(L) else None, lines, disp, dwhy,
                        min_capital="Sized to risk a set % of capital a trade",
                        source="Walk-forward on unseen quarters (Nifty 200, delivery costs); practice = swing journal"))
    return out


def options(study):
    """One card per option structure, at its declared setting (200-point wing, first session of the week)."""
    import options_lab as ol
    out = []
    lad = study.get("ladder") if study else None
    if lad is None or not len(lad):
        return out
    T = study["trades"]
    for r in lad[lad.default].itertuples():
        g = T[T.variant == r.variant].sort_values("day")
        back = dict(n=int(r.n), mean=r.mean, gross=r.gross, cost=r.cost, dsr=r.dsr, win=r.win, maxdd=r.maxdd,
                    worst=r.worst, trials=study["n_trials"])
        best = lad[lad.kind == r.kind].sort_values("mean").iloc[-1]
        out.append(card(f"o_{r.kind}", "Options", r.name, ol.KINDS[r.kind][1], "R", r.status, r.why, back,
                        g.r.values, g.day.values, scorecard=r.scorecard, disposition=r.disposition, disp_why=r.disp_why,
                        min_capital=f"₹{r.risk_rs:,.0f} most it can lose per lot (median), plus broker margin",
                        source=f"Nifty weekly options, {study['first']:%b %Y}–{study['last']:%b %Y}, per lot of {ol.LOT}",
                        extra=dict(avg_rs=r.net_rs, best_variant=best.variant, best_mean=float(best["mean"]))))
    return out


def basket(study, cur=None):
    """The monthly basket card at its declared setting (strength + steady, 20 stocks, 6 months)."""
    lad = study.get("ladder") if study else None
    if lad is None or not len(lad):
        return []
    r = lad[lad.default].iloc[0]
    T = study["months"]
    g = T[T.variant == r.variant].sort_values("month")
    back = dict(n=int(r.n), mean=r["mean"], gross=r.gross, cost=r.cost, dsr=r.dsr, win=r.beat, maxdd=r.maxdd,
                worst=r.worst, trials=study["n_trials"])
    extra = dict(cum=r.cum, cum_bench=r.cum_bench, turnover=r.turnover)
    if cur:
        extra.update(held=cur["held"], joins=cur["joins"], leaves=cur["leaves"], as_of=str(pd.Timestamp(cur["as_of"]).date()))
    return [card("b_basket", "Basket", f"Monthly {r['name'].lower()} basket",
                 f"Top {r.top} of the Nifty 200 by {r['name'].lower()} ({r.look}-month strength), bought at the next "
                 "open after each month-end, held a month. Judged by how much it beats the Nifty after costs.", "% vs Nifty a month", r.status, r.why, back,
                 g.excess.values, g.month.values, scorecard=r.scorecard, disposition=r.disposition, disp_why=r.disp_why,
                 min_capital=(f"About ₹{cur['min_capital']:,.0f} to buy one share of each pick" if cur and cur.get("min_capital")
                              == cur.get("min_capital") else ""),
                 source=f"Nifty 200 daily, {study['first']:%b %Y}–{study['last']:%b %Y}, delivery costs; today's index list",
                 extra=extra)]


def orderflow(js):
    """One card per order-flow signal family (trade flow on 5-minute bars, and order-book signals from the recorder),
    from the study published by stocklab-orderflow-study.yml. The existing setups' rows are already on the Intraday
    cards; the side-by-side table is shown under the cards."""
    import orderflow as of
    out = []
    if not js or not js.get("rows"):
        return out
    fams = dict(of.BAR_FAMILIES, **of.DEPTH_FAMILIES)
    for r in js["rows"]:
        if r.get("kind") not in ("flow", "depth"):
            continue
        n = int(r.get("n") or 0)
        key = f'{r["kind"]}:{r["code"]}'
        curve = (js.get("curves") or {}).get(key, [])
        back = dict(n=n, mean=r.get("net"), gross=r.get("gross"), cost=r.get("cost"), dsr=r.get("dsr"),
                    trials=js.get("n_tests"))
        if curve:
            back.update(win=float(np.mean(np.asarray(curve) > 0)), maxdd=vd.max_drawdown(curve),
                        worst=float(min(curve)))
        disp, dwhy = vd.disposition(n, 60, r.get("net") or 0, r.get("status") or "research", [])
        src = ("INDstocks 5-minute bars, signed volume estimated from each bar's move (bulk volume classification)"
               if r["kind"] == "flow" else
               f'INDstocks 5-level order book recorded every 5 seconds, {js.get("notes", {}).get("depth_days", 0)} days so far')
        first = (js.get("first_day") or {}).get(key)
        out.append(card(f"f_{r['code']}", "Order flow", fams.get(r["code"], (r.get("name") or r["code"],))[0],
                        fams.get(r["code"], ("", ""))[1], "R", r.get("status") or "research", r.get("why") or "", back,
                        curve, [first] if first else None, disposition=disp, disp_why=dwhy,
                        min_capital="Sized to risk a set % of capital a trade", source=src))
    return out


def orderflow_table(js):
    """The study's side-by-side table as a plain DataFrame for display (every row, existing setups included)."""
    if not js or not js.get("rows"):
        return pd.DataFrame()
    kind = {"existing": "Existing setup", "flow": "Trade flow (new)", "existing+flow": "Existing + flow filter",
            "depth": "Order book (new)"}
    T = pd.DataFrame(js["rows"])
    st_ = {"research": "Not enough trades", "paper": "Fails the proof", "live": "Passes the proof"}
    return pd.DataFrame({"Model": T.kind.map(kind).fillna(T.kind), "Name": T.name, "Unseen trades": T.n.fillna(0).astype(int),
                         "R after costs": T.net.astype(float).round(3), "R before costs": T.gross.astype(float).round(3),
                         "Costs (R)": T.cost.astype(float).round(3), "Likely real": T.dsr.astype(float).round(2),
                         "Verdict": T.status.map(st_).fillna(T.status)})


# ------------------------------------------------------------------------------------------------ html
def _spark(curve, w=150, h=34):
    if not curve or len(curve) < 2:
        return ""
    y = np.asarray(curve, float)
    lo, hi = min(0.0, y.min()), max(0.0, y.max())
    sp_ = hi - lo or 1.0
    pts = " ".join(f"{i * w / (len(y) - 1):.1f},{h - (v - lo) / sp_ * h:.1f}" for i, v in enumerate(y))
    z = h - (0 - lo) / sp_ * h
    col = "#0f7b3f" if y[-1] >= 0 else "#c2181f"
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true">'
            f'<line x1="0" y1="{z:.1f}" x2="{w}" y2="{z:.1f}" stroke="#ccc" stroke-dasharray="2,2"/>'
            f'<polyline fill="none" stroke="{col}" stroke-width="1.6" points="{pts}"/></svg>')


def _v(x, unit, dp=2):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    if unit == "R":
        return f"{x:+.{dp}f}R"
    return f"{x * 100:+.{dp}f}%"


def _side_block(title, rec, unit, aside=""):
    if not rec or not rec.get("n"):
        return (f'<div class="pc-col"><div class="pc-h">{title}</div><div class="pc-empty">No closed results yet'
                f'{" · " + html.escape(aside) if aside else ""}</div></div>')
    cells = [("Results", f'{rec["n"]}'), ("Average after costs", _v(rec.get("mean"), unit)),
             ("Won" if unit == "R" else "Beat Nifty", f'{rec["win"] * 100:.0f}%' if rec.get("win") is not None else "—"),
             ("Worst fall", _v(-rec["maxdd"], unit, 1) if rec.get("maxdd") is not None else "—")]
    if rec.get("cost") is not None:
        cells.append(("Costs paid", _v(-rec["cost"], unit)))
    if rec.get("dsr") is not None and rec.get("dsr") == rec.get("dsr"):
        cells.append(("Likely real", f'{rec["dsr"] * 100:.0f}%'))
    kp = "".join(f'<div><small>{html.escape(k)}</small><b>{v}</b></div>' for k, v in cells)
    return (f'<div class="pc-col"><div class="pc-h">{title}{" · " + html.escape(aside) if aside else ""}</div>'
            f'<div class="pc-k">{kp}</div>{_spark(rec.get("curve"))}</div>')


def html_card(c):
    st_lab, st_col = STATUS.get(c["status"], (c["status"], "#5b6470"))
    disp = c.get("disposition") or "INSUFFICIENT_EVIDENCE"
    dcol = DISP_COL.get(disp, "#5b6470")
    sc = "".join(f'<li><span style="color:{"#0f7b3f" if ok else "#c2181f" if ok is False else "#5b6470"}">'
                 f'{"✓" if ok else "✗" if ok is False else "–"}</span> {html.escape(t)} <small>{html.escape(d)}</small></li>'
                 for t, ok, d in c["scorecard"])
    pm = c.get("postmortem")
    pm_txt = (f'<div class="pc-pm">Practice postmortem: {pm["right"]} right calls · {pm["wrong"]} wrong · {pm["flat"]} no move'
              + (f' · <b>{pm["gap"]} lost more than planned</b> (gap or slippage)' if pm["gap"] else "") + '</div>'
              if pm and (pm["right"] + pm["wrong"] + pm["flat"]) else "")
    los = c.get("losers") or []
    los_html = ""
    if los:
        li = "".join(f'<li>{html.escape(x["day"])} · {html.escape(x["what"])} · <b style="color:#c2181f">'
                     f'{_v(x["r"], c["unit"])}</b></li>' for x in los)
        los_html = f'<details class="pc-los"><summary>Every losing practice trade ({len(los)})</summary><ul>{li}</ul></details>'
    ex = c.get("extra") or {}
    extra = ""
    if "cum" in ex:
        extra += (f'<div class="pc-x">Whole period: basket {ex["cum"] * 100:+.1f}% after costs vs Nifty '
                  f'{ex["cum_bench"] * 100:+.1f}% · about {ex["turnover"] * 100:.0f}% of the basket changes a month</div>')
    if ex.get("held"):
        extra += (f'<div class="pc-x">Practice basket since {html.escape(ex.get("as_of", ""))}: '
                  f'{html.escape(", ".join(ex["held"]))}'
                  + (f' · next rebalance would add {html.escape(", ".join(ex["joins"]))}' if ex.get("joins") else "")
                  + (f' and drop {html.escape(", ".join(ex["leaves"]))}' if ex.get("leaves") else "") + '</div>')
    if "avg_rs" in ex:
        extra += (f'<div class="pc-x">Average ₹{ex["avg_rs"]:+,.0f} a week per lot after charges. Best setting tested: '
                  f'{html.escape(ex["best_variant"])} ({ex["best_mean"]:+.2f}R) — picking it after the fact is what the '
                  '"likely real" figure corrects for.</div>')
    return (f'<div class="pc" data-book="{html.escape(c["book"])}">'
            f'<div class="pc-top"><span class="pc-book">{html.escape(c["book"])}</span>'
            f'<b class="pc-name">{html.escape(c["name"])}</b>'
            f'<span class="pc-badge" style="background:{st_col}">{st_lab}</span></div>'
            f'<div class="pc-rules">{html.escape(c["rules"])}</div>'
            f'<div class="pc-verdict" style="border-color:{dcol}"><b style="color:{dcol}">'
            f'{html.escape(vd.DISPOSITIONS.get(disp, disp))}</b> · {html.escape(c.get("disp_why") or "")}'
            + (f'<br><small>{html.escape(c["why"])}</small>' if c.get("why") else "")
            + (f'<br><small style="color:#c2181f">{html.escape(c["kill"])}</small>' if c.get("kill") else "") + '</div>'
            f'<div class="pc-cols">{_side_block("Backtest on unseen data", c["back"], c["unit"], c.get("back_from") and "from " + c["back_from"])}'
            f'{_side_block("Live practice", c["live"], c["unit"])}</div>'
            + pm_txt + los_html + extra
            + (f'<ul class="pc-sc">{sc}</ul>' if sc else "")
            + f'<div class="pc-foot">{html.escape(c.get("min_capital") or "")}'
            f'{" · " if c.get("min_capital") else ""}{html.escape(c.get("source") or "")}'
            '<br><b>Research only — not authorised to trade, not investment advice.</b></div></div>')


CSS = """<style>
.pcs{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:12px}
.pc{border:1px solid var(--line,#e4e4e0);border-radius:10px;padding:12px 14px;background:var(--card,#fff)}
.pc-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pc-book{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--meta,#5b6470)}
.pc-name{font-size:16px;flex:1}
.pc-badge{color:#fff;font-size:11px;padding:2px 8px;border-radius:10px}
.pc-rules{font-size:13px;color:var(--meta,#5b6470);margin:4px 0 8px}
.pc-verdict{border-left:3px solid;padding:4px 8px;font-size:13px;margin-bottom:8px}
.pc-cols{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.pc-h{font-size:12px;font-weight:600;margin-bottom:4px}
.pc-k{display:grid;grid-template-columns:1fr 1fr;gap:4px 8px;font-size:12px}
.pc-k small{display:block;color:var(--meta,#5b6470);font-size:11px}
.pc-empty{font-size:12px;color:var(--meta,#5b6470)}
.pc-pm,.pc-x{font-size:12px;margin-top:6px}
.pc-los{font-size:12px;margin-top:6px}.pc-los ul{max-height:160px;overflow:auto;margin:4px 0;padding-left:18px}
.pc-sc{font-size:12px;margin:8px 0 0;padding-left:0;list-style:none}.pc-sc small{color:var(--meta,#5b6470)}
.pc-foot{font-size:11px;color:var(--meta,#5b6470);margin-top:8px;border-top:1px dashed var(--line,#e4e4e0);padding-top:6px}
@media (max-width:640px){.pc-cols{grid-template-columns:1fr}}
</style>"""


def html_cards(cards):
    return CSS + '<div class="sl pcs">' + "".join(html_card(c) for c in cards) + "</div>"


# ------------------------------------------------------------------ personal-use picks (reviewer only)
# The owner's own internal test: what each book would pick today, next to its test status. Shown only to a signed-in
# reviewer (access.personal_ok), never to a general visitor or on the public page: a published pick is research advice
# and needs SEBI RA registration whatever the label says. Never sends an order anywhere.
PERSONAL = "Developed for Personal Use, trading is not recommended"
PUBLIC_DROP = ("held", "joins", "leaves")          # basket names: kept off the general view
_RANK = {"SHADOW_REVIEW_CANDIDATE": 0, "HOLD": 1, "INSUFFICIENT_EVIDENCE": 2, "ARCHIVE": 3, "INVALID_BACKTEST": 4}


def public(c):
    """A card with the practice basket's stock names taken out, for every visitor who is not a reviewer."""
    ex = {k: v for k, v in (c.get("extra") or {}).items() if k not in PUBLIC_DROP}
    return dict(c, extra=ex)


def _status(cards, key=None, book=None):
    """(disposition, label) of the card with this key, or the best card of this book."""
    pool = [c for c in cards if (key and c["key"] == key) or (book and not key and c["book"] == book)]
    if not pool:
        return "INSUFFICIENT_EVIDENCE", "Not tested yet"
    c = min(pool, key=lambda c: _RANK.get(c["disposition"], 9))
    return c["disposition"], vd.DISPOSITIONS.get(c["disposition"], c["disposition"])


def personal_picks(cards, olat=None, bcur=None, intraday=None, swing=None, max_swing=5, flow=None, max_flow=6):
    """One row per pick: book, what, detail, disposition, status. Options: every structure whose card is not
    archived, closest first. Basket: the practice basket and the next rebalance. Intraday: today's top signals.
    Swing: the best-ranked picks without a veto."""
    out = []
    for k, L in sorted(((k, L) for k, L in (olat or {}).items() if L),
                       key=lambda kv: _RANK.get(_status(cards, key=f"o_{kv[0]}")[0], 9)):
        d, s = _status(cards, key=f"o_{k}")
        if d in ("ARCHIVE", "INVALID_BACKTEST"):
            continue
        legs = ", ".join(f'{"Buy" if q > 0 else "Sell"} {abs(q)} {int(K)} {t} @ {p:.1f}'
                         for (t, K, q), p in zip(L["legs"], L["prices"]))
        be = ", ".join(f"{b:,.0f}" for b in L.get("breakevens") or [])
        out.append(dict(book="Options", what=f'{L["name"]} · Nifty expiry {pd.Timestamp(L["expiry"]):%d %b}',
                        detail=f'{legs} (per lot). Most it can lose ₹{L["worst_rs"]:,.0f}, most it can make '
                               f'₹{L["best_rs"]:,.0f}' + (f", breakeven {be}" if be else "") + ".",
                        disposition=d, status=s))
    if bcur and bcur.get("held"):
        d, s = _status(cards, key="b_basket")
        det = f'Held since {pd.Timestamp(bcur["as_of"]):%d %b %Y}: {", ".join(bcur["held"])}.'
        if bcur.get("joins") or bcur.get("leaves"):
            det += (f' Next month-end would add {", ".join(bcur["joins"]) or "none"} and drop '
                    f'{", ".join(bcur["leaves"]) or "none"}.')
        out.append(dict(book="Basket", what=f'Monthly basket · {len(bcur["held"])} stocks', detail=det,
                        disposition=d, status=s))
    for x in intraday or []:
        d, s = _status(cards, book="Intraday")
        out.append(dict(book="Intraday", what=f'{"Buy" if x["side"] == 1 else "Sell short"} {x["symbol"]}',
                        detail=f'Entry {x["entry"]:,.2f}, stop {x["stop"]:,.2f}, target {x["target"]:,.2f}'
                               + (f' · signal at {pd.Timestamp(x["time"]):%H:%M}' if x.get("time") is not None else "") + ".",
                        disposition=d, status=s))
    for x in (flow or [])[:max_flow]:
        d, s = _status(cards, key=f'f_{x["fam"]}')
        bk = x.get("book") or {}
        live = ("" if bk.get("agrees") is None else
                " Live order book " + ("agrees" if bk["agrees"] else "disagrees") +
                f' (best bid vs ask queue {bk["oir1"]:+.2f}).')
        out.append(dict(book="Order flow", what=f'{"Buy" if x["side"] == 1 else "Sell short"} {x["symbol"]} · {x["name"]}',
                        detail=f'Entry {x["entry"]:,.2f}, stop {x["stop"]:,.2f}, target {x["target"]:,.2f}'
                               f' · entry bar {pd.Timestamp(x["time"]):%H:%M}.' + live,
                        disposition=d, status=s))
    if swing is not None and len(swing):
        S = swing[swing.vetoes.map(lambda v: not v)] if "vetoes" in swing else swing
        for r in S.head(max_swing).itertuples():
            d, s = _status(cards, key=f"s_{r.setup}")
            tgt = getattr(r, "target", None)
            out.append(dict(book="Swing", what=f"Buy {r.symbol} · {r.name}",
                            detail=f"Close {r.close:,.2f}, stop {r.stop:,.2f}"
                                   + (f", target {tgt:,.2f}" if tgt == tgt and tgt is not None else "")
                                   + f", exit {r.exit}.", disposition=d, status=s))
    return out


def html_personal(picks):
    if not picks:
        return ('<div class="sl note">No picks right now: no book has a structure, basket or signal to show.</div>')
    rows = "".join(
        f'<div class="pp"><div class="pp-top"><span class="pc-book">{html.escape(p["book"])}</span>'
        f'<b>{html.escape(p["what"])}</b><span class="pp-st" style="color:{DISP_COL.get(p["disposition"], "#5b6470")}">'
        f'{html.escape(p["status"])}</span></div><div class="pp-d">{html.escape(p["detail"])}</div>'
        f'<div class="pp-l">{html.escape(PERSONAL)}</div></div>' for p in picks)
    return ("<style>.pps{display:grid;gap:8px}.pp{border:1px dashed #b26b00;border-radius:10px;padding:10px 12px}"
            ".pp-top{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.pp-st{margin-left:auto;font-size:.85em}"
            ".pp-d{margin-top:4px;font-size:.92em}.pp-l{margin-top:4px;font-size:.8em;color:#b26b00;font-weight:600}"
            "</style>" + f'<div class="sl pps">{rows}</div>')
