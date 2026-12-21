"""
Who sees what in Stock Lab, and the hover notes that explain it.

General users get a short set of tabs; the admin gets every tab. The check runs on the server: tabs a visitor is not
allowed to see are never built, so nothing of them is sent to the browser.

Admin is any one of:
- signed in (Streamlit `st.login`, e.g. Google) with an admin email. Emails are stored here only as SHA-256 hashes,
  so the address is not published in this public repository. `ADMIN_EMAILS` in Secrets (comma-separated) replaces the
  built-in list.
- unlocked with the reviewer PIN (`ADMIN_PIN` in Secrets), from Settings → Admin.
- no lock configured at all (no `ADMIN_PIN`, no sign-in): local runs and the offline CI, exactly as editing worked
  before.

Pure functions only (no Streamlit import) so they are tested offline.
"""
import hashlib
import html
import math

# sha256 of the owner's sign-in email (lower-case). Replace via ADMIN_EMAILS in Secrets rather than editing this.
OWNER_EMAIL_SHA256 = "fedf44f955380a4a48d275ddb314def4ee7933def916c5e755e5e3acfd4589d0"

# (key, label, who): "all" = every visitor, "admin" = admin only. Order is the tab order.
TABS = [
    ("i", "⚡ Today", "all"),
    ("t", "📒 Trade log", "all"),
    ("g", "🎯 Agents", "all"),
    ("s", "📈 Swing picks", "all"),
    ("gold", "🪙 Gold", "all"),
    ("r", "🔭 Strategy lab", "admin"),
    ("p", "🌅 Pre-market", "admin"),
    ("q", "🌇 Post-market", "admin"),
    ("d", "🧠 Analyst desk", "admin"),
    ("b", "🧪 Backtest", "admin"),
    ("a", "🗂 Audit log", "admin"),
]
ADMIN_LABELS = {"i": "⚡ Intraday", "g": "🎯 Agent scores"}   # admins keep the names they know


def email_hash(email):
    return hashlib.sha256(str(email or "").strip().lower().encode("utf-8")).hexdigest()


def admin_hashes(secret_value=None):
    """Hashes of admin emails: from ADMIN_EMAILS in Secrets (plain emails, comma-separated) or the built-in owner."""
    if secret_value:
        items = secret_value if isinstance(secret_value, (list, tuple)) else str(secret_value).split(",")
        hs = {email_hash(e) for e in items if str(e).strip()}
        if hs:
            return hs
    return {OWNER_EMAIL_SHA256}


def is_admin(email=None, pin_ok=False, pin_set=False, auth_set=False, hashes=None):
    """True when this session may see every tab and change shared settings."""
    if email and email_hash(email) in (hashes or admin_hashes()):
        return True
    if pin_set and pin_ok:
        return True
    return not pin_set and not auth_set


def visible_tabs(admin):
    """[(key, label)] in tab order for this session."""
    return [(k, (ADMIN_LABELS.get(k, lab) if admin else lab)) for k, lab, who in TABS if admin or who == "all"]


# ============================================================================ hover notes
def tip(text):
    """Attributes for a hover note on any HTML element: data-tip (styled bubble) + tabindex so a tap shows it on
    phones. Line breaks become real line breaks in the bubble."""
    t = html.escape(str(text or "").strip(), quote=True).replace("\n", "&#10;")
    return f' data-tip="{t}" tabindex="0"' if t else ""


TIP_CSS = """<style>
[data-tip]{position:relative;cursor:help}
[data-tip]:hover::after,[data-tip]:focus::after,[data-tip]:focus-within::after{content:attr(data-tip);position:absolute;
 left:0;top:calc(100% + 6px);z-index:9999;width:max-content;max-width:min(380px,86vw);white-space:pre-line;
 background:#121212;color:#fff;font:500 12.5px/1.5 "Libre Franklin",system-ui,sans-serif;letter-spacing:0;
 text-transform:none;text-align:left;padding:9px 11px;border-radius:6px;box-shadow:0 6px 20px rgba(0,0,0,.22);
 pointer-events:none}
[data-tip]:focus{outline:none}
.kpi[data-tip] label::after,.scard[data-tip] .sh2 b::after{content:" ⓘ";color:var(--meta);font-weight:500}
.hov{width:100%;border-collapse:collapse;font:13px/1.35 "Libre Franklin",system-ui,sans-serif;margin:2px 0 8px}
.hov th{text-align:left;font-size:10.5px;letter-spacing:1px;text-transform:uppercase;color:var(--meta);
 border-bottom:2px solid var(--ink);padding:6px 8px;white-space:nowrap}
.hov td{border-bottom:1px solid var(--rule);padding:7px 8px;white-space:nowrap}
.hov tr.rt{cursor:help}
.hov tr.rt td:first-child{position:relative}
.hov tr.rt:hover td,.hov tr.rt:focus td{background:var(--paper2)}
.hov tr.rt:focus{outline:none}
.hov tr.rt:hover td:first-child::after,.hov tr.rt:focus td:first-child::after{
 content:attr(data-row-tip);position:absolute;left:0;top:calc(100% + 2px);z-index:9999;width:max-content;
 max-width:min(420px,86vw);white-space:pre-line;background:#121212;color:#fff;
 font:500 12.5px/1.5 "Libre Franklin",system-ui,sans-serif;padding:9px 11px;border-radius:6px;
 box-shadow:0 6px 20px rgba(0,0,0,.22);pointer-events:none}
.kpi:nth-child(n+4)[data-tip]:hover::after,.kpi:nth-child(n+4)[data-tip]:focus::after,
.scard:nth-child(3n)[data-tip]:hover::after,.scard:nth-child(3n)[data-tip]:focus::after{left:auto;right:0}
.hov .num{text-align:right}
.hovwrap{margin-bottom:6px}
@media (max-width:760px){.hov .opt{display:none}.hov td,.hov th{padding:6px 5px;font-size:12px}}
</style>"""


def row_tip(text):
    """Row-level hover note for .hov tables: the bubble hangs under the row's first cell (so wide tables don't clip
    it), and the row is focusable for phones."""
    t = html.escape(str(text or "").strip(), quote=True).replace("\n", "&#10;")
    return f' class="rt" data-row-tip="{t}" tabindex="0"' if t else ""


def _num(v):
    try:
        v = float(v)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def _s(v):
    """Text of a value, '' for None / NaN."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v)


def _rs(v, sign=False):
    v = _num(v)
    if v is None:
        return "—"
    return (f"{'+' if v > 0 else '−' if v < 0 else ''}₹{abs(v):,.0f}" if sign else f"₹{v:,.2f}")


AGENT_HELP = {
    "Coach": "Learns from past signals which ones tend to work and can skip the weak ones before they are traded.",
    "Exit": "Decides how a trade is closed: at the target, at the stop, by trailing the price or at the end of the window.",
    "Trader": "Paper-trades every recommendation at its stated time and price, so the results are real, not hindsight.",
    "Risk": "Caps trades per day, open positions and the daily loss, so one bad day can't sink the account.",
    "Pulse": "Reads the market's mood (Nifty trend, VWAP, breadth) and trims position size on weak days.",
    "Sentinel": "Reads exchange filings and news, and flags results days, F&O bans and other big events.",
    "Narrator": "Writes a plain-English explanation of each signal.",
    "Swing": "Looks for 1–2 week trades on daily charts: pullbacks, breakouts and short dips.",
}
SCORE_HELP = ("Score out of 100: 50 means no measurable effect. Above 50, this agent improved results on days it had "
              "not learned from; below 50, the alternative shown would have done better.")


def agent_tip(name, card):
    """Hover note for an agent score card."""
    lines = [f"{name}: {AGENT_HELP.get(name, '')}".strip(), "", SCORE_HELP]
    if card.get("n"):
        lines.append(f"Based on {card['n']} {card.get('n_label', 'trades')}"
                     + (f"; evidence z = {card['z']:+.1f} (above 2 is strong)." if card.get("z") is not None else "."))
    if card.get("vs"):
        lines.append(f"Compared with: {card['vs']}.")
    return "\n".join(lines)


LOOP_KPI_HELP = {
    "Ideas tested": "Every change the agents propose is first replayed on stored sessions. It passes the history check "
                    "only if it does better in both the earlier and the later part of that history.",
    "Shadow trading": "Ideas that passed the history check are traded on paper, side by side with the live settings, "
                      "on new sessions they have never seen. Nothing real changes during this stage.",
    "Ready for you": "Ideas that beat the live settings on enough unseen sessions. Only a reviewer can switch them on.",
    "Changes confirmed": "After a change goes live it is audited against the version it replaced. If it does worse, "
                         "a revert is offered.",
}


def trial_tip(t, shadow_min=10):
    """Hover note for one learning-loop idea (a trial dict from loop.py)."""
    s = t.get("stats") or {}
    stage = {"waiting": "Waiting for enough history to test it.",
             "queued": "Passed the history check; waiting for a free shadow-trading slot.",
             "shadow": f"Shadow trading on unseen sessions: {int(_num(s.get('days')) or 0)} of {shadow_min} needed.",
             "ready": "Proven on unseen sessions; waiting for a reviewer's approval.",
             "retired": "Retired: it did not do better, so the live settings stay."}.get(t.get("status"), "")
    lines = [t.get("title", "Idea"), stage]
    reason = (t.get("gate") or {}).get("reason")
    if reason:
        lines.append(f"History check: {reason}.")
    ch, cl = _num(s.get("champ")), _num(s.get("chall"))
    if ch is not None and cl is not None and _num(s.get("days")):
        lines.append(f"Per session: live settings {ch:+.3f}R, this idea {cl:+.3f}R.")
    z = _num(s.get("z"))
    if z is not None:
        lines.append(f"Evidence z = {z:+.1f} (1.0 or more is needed before it is offered).")
    lines.append("1R = the amount risked on one trade.")
    return "\n".join(x for x in lines if x)


REASON_TXT = {"target": "hit the target", "stop": "hit the stop", "window": "closed at the end of its window",
              "time": "closed at 15:15", "time-stop": "closed by the time-stop"}
VERDICT_TXT = {"agree": "👍 agree", "disagree": "👎 disagree", "unsure": "🤔 unsure"}


def trade_tip(r, hm=lambda x: str(x or "—")):
    """Hover note for one paper trade (a row of app.paper_frame)."""
    side = {1: "BUY", -1: "SELL"}.get(r.get("side"), "")
    rt = r.get("rec_time")
    when = rt.strftime("%d %b %H:%M") if hasattr(rt, "strftime") else str(rt or "")
    lines = [f"{_s(r.get('symbol'))} · {side} · {_s(r.get('strategy')) or _s(r.get('setup'))}".strip(" ·"),
             f"Recommended {when}"]
    e, s_, t_ = _num(r.get("entry")), _num(r.get("stop")), _num(r.get("target"))
    if e is not None:
        lines.append(f"Entry {_rs(e)} · stop {_rs(s_)} · target {_rs(t_)}")
        if s_ is not None and _num(r.get("qty")):
            lines.append(f"Quantity {int(_num(r.get('qty'))):,} · risk {_rs(abs(e - s_) * _num(r.get('qty')))} "
                         "if the stop is hit")
    dl = _s(r.get("deadline"))
    lines.append(f"Close by {hm(dl) if dl else 'the plan time'}")
    st_ = r.get("status")
    if st_ == "CLOSED":
        lines.append(f"Closed {hm(r.get('exit_time'))} at {_rs(r.get('exit_price'))}: "
                     f"{REASON_TXT.get(r.get('reason'), 'closed')}.")
        rv, pv = _num(r.get("r")), _num(r.get("pnl"))
        if rv is not None:
            lines.append(f"Result {rv:+.2f}R ({_rs(pv, sign=True)} after costs). 1R = the amount risked.")
    elif st_ == "OPEN":
        lp_ = _num(r.get("last_price"))
        lines.append("Still open" + (f", last price {_rs(lp_)}." if lp_ is not None else "."))
    elif st_ == "SKIPPED":
        lines.append("Skipped by the agents" + (f": {_s(r.get('skip_reason'))}." if _s(r.get("skip_reason")) else ".")
                     + " It is shadow-tested to check that skipping was right.")
    fac = r.get("factors") if isinstance(r.get("factors"), list) else []
    pos = [f.get("text", "") for f in fac if isinstance(f, dict) and f.get("kind") == "pos"][:2]
    neg = [f.get("text", "") for f in fac if isinstance(f, dict) and f.get("kind") == "neg"][:2]
    if pos:
        lines.append("Helped: " + "; ".join(pos))
    if neg:
        lines.append("Hurt: " + "; ".join(neg))
    if _s(r.get("verdict")):
        lines.append(f"Reviewer's view: {VERDICT_TXT.get(r.get('verdict'), _s(r.get('verdict')))}")
    return "\n".join(lines)


TRADE_COL_HELP = {
    "Time": "When the agents recommended the trade (IST).",
    "Side": "▲ BUY expects the price to rise; ▼ SELL expects it to fall.",
    "Entry ₹": "Price the paper trade was filled at.",
    "Exit ₹": "Price it closed at, or — while it is open.",
    "R": "Result in R. 1R = the amount risked on the trade, so +2R made twice the risk.",
    "P&L ₹": "Profit or loss in rupees after costs.",
    "Status": "OPEN, CLOSED, or SKIPPED (blocked by the agents and shadow-tested).",
}


def trade_table_html(rows, hm=lambda x: str(x or "—"), up="#0f7b3f", down="#c2181f"):
    """Compact trade log for everyone: 8 columns, every other detail in the row's hover note.
    rows: list of dicts (paper_frame rows), newest first."""
    head = "".join(f'<th{tip(TRADE_COL_HELP.get(c, ""))}{" class=num" if c.endswith("₹") or c == "R" else ""}>'
                   f'{html.escape(c)}</th>' for c in ["Time", "Symbol", "Side", "Entry ₹", "Exit ₹", "R", "P&L ₹", "Status"])
    body = []
    for r in rows:
        rt = r.get("rec_time")
        side = r.get("side")
        rv, pv = _num(r.get("r")), _num(r.get("pnl"))
        col = lambda v: f' style="color:{up if v > 0 else down};font-weight:600"' if v else ""
        cells = [
            html.escape(rt.strftime("%d %b %H:%M") if hasattr(rt, "strftime") else str(rt or "")),
            f"<b>{html.escape(_s(r.get('symbol')))}</b>",
            (f'<span style="color:{up};font-weight:600">▲ BUY</span>' if side == 1 else
             f'<span style="color:{down};font-weight:600">▼ SELL</span>' if side == -1 else "—"),
            f'<span class="num">{_rs(r.get("entry"))}</span>',
            f'<span class="num">{_rs(r.get("exit_price"))}</span>',
            f'<span class="num"{col(rv)}>{f"{rv:+.2f}" if rv is not None else "—"}</span>',
            f'<span class="num"{col(pv)}>{_rs(pv, sign=True) if pv is not None else "—"}</span>',
            html.escape(_s(r.get("status")).title()),
        ]
        tds = "".join(f'<td{" class=num" if i in (3, 4, 5, 6) else ""}>{c}</td>' for i, c in enumerate(cells))
        body.append(f'<tr{row_tip(trade_tip(r, hm))}>{tds}</tr>')
    return f'<div class="sl hovwrap"><table class="hov"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def trials_table_html(trials, stages, shadow_min=10):
    """Learning-loop ideas as a compact table with a hover note per idea."""
    head = "".join(f'<th{tip(h_)}>{html.escape(c)}</th>' for c, h_ in [
        ("Idea", "A change one of the agents proposed."),
        ("Stage", "Where the idea is in the loop: history check → shadow trading → ready → audited."),
        ("Unseen sessions", f"New sessions it has been shadow-traded on ({shadow_min} needed)."),
        ("Live vs idea", "Average result per session in R: the live settings, then this idea, on the same sessions.")])
    body = []
    for t in trials:
        s = t.get("stats") or {}
        ch, cl = _num(s.get("champ")), _num(s.get("chall"))
        cells = [f"<b>{html.escape(str(t.get('title', '')))}</b>",
                 html.escape(stages.get(t.get("status"), str(t.get("status", "")))),
                 str(int(_num(s.get("days")) or 0)),
                 (f"{ch:+.3f} vs {cl:+.3f}" if ch is not None and cl is not None and _num(s.get("days")) else "—")]
        body.append(f'<tr{row_tip(trial_tip(t, shadow_min))}>'
                    + "".join(f'<td style="white-space:normal">{c}</td>' if i == 0 else f"<td>{c}</td>"
                              for i, c in enumerate(cells)) + "</tr>")
    return f'<div class="sl hovwrap"><table class="hov"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'
