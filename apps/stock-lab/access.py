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

# (key, label, who): "all" = every visitor, "admin" = admin only, "user" = the simple view only. Order is the tab order.
TABS = [
    ("home", "🏠 Dashboard", "user"),
    ("i", "⚡ Today", "all"),
    ("t", "📒 Trade log", "all"),
    ("g", "🎯 Agents", "all"),
    ("s", "📈 Swing picks", "all"),
    ("gold", "🪙 Gold", "all"),
    ("pc", "🧾 Proof cards", "all"),
    ("r", "🔭 Strategy lab", "admin"),
    ("p", "🌅 Pre-market", "admin"),
    ("q", "🌇 Post-market", "admin"),
    ("d", "🧠 Analyst desk", "admin"),
    ("b", "🧪 Backtest", "admin"),
    ("a", "🗂 Audit log", "admin"),
]
ADMIN_LABELS = {"i": "⚡ Intraday", "g": "🎯 Agent scores"}   # admins keep the names they know
# Swing mode (the ⚡ Intraday / 📈 Swing switch at the top): its own tabs. Gold and the Audit log stay; the intraday
# tabs are still built in Swing mode but hidden (so intraday behaviour does not change), the admin-only intraday tabs
# are skipped.
TABS_SWING = [
    ("home", "🏠 Dashboard", "user"),
    ("sw_desk", "📈 Swing desk", "all"),
    ("sw_log", "📒 Swing trades", "all"),
    ("sw_agents", "🎯 Swing agents", "all"),
    ("gold", "🪙 Gold", "all"),
    ("pc", "🧾 Proof cards", "all"),
    ("sw_lab", "🔭 Swing lab", "admin"),
    ("a", "🗂 Audit log", "admin"),
]
INTRADAY_ONLY = ("i", "t", "g", "s", "r", "p", "q", "d", "b")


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


def personal_ok(admin, pin_set=False, auth_set=False, friend=False):
    """True for a reviewer who signed in with the PIN or an admin account, or a friend who entered the preview PIN
    (FRIEND_PIN). With no PIN and no sign-in set up, everyone counts as admin, so personal-use picks stay hidden then:
    they must never reach a general visitor."""
    return bool(friend) or bool(admin and (pin_set or auth_set))


def pin_matches(entered, pin):
    """Constant-time PIN check; an unset or empty PIN never matches."""
    import hmac
    return bool(pin) and bool(entered) and hmac.compare_digest(str(entered).encode(), str(pin).encode())


def visible_tabs(admin, mode="intraday"):
    """[(key, label)] in tab order for this session and trading mode ('intraday' or 'swing')."""
    tabs = TABS_SWING if mode == "swing" else TABS
    return [(k, (ADMIN_LABELS.get(k, lab) if admin and mode != "swing" else lab)) for k, lab, who in tabs
            if who == "all" or who == ("admin" if admin else "user")]


# ============================================================================ hover notes
def tip(text):
    """Attributes for a hover note on any HTML element: data-tip (styled bubble) + tabindex so a tap shows it on
    phones. Line breaks become real line breaks in the bubble."""
    t = html.escape(str(text or "").strip(), quote=True).replace("\n", "&#10;")
    return f' data-tip="{t}" tabindex="0"' if t else ""


def tip_icon(text, label="What this means"):
    """A small ⓘ button (an "i" in a circle drawn in CSS, so it shows whatever fonts the device has) that carries its own
    hover note. Used where the note belongs to a big block (an agent score
    card): a note on the whole block hangs under its bottom edge, often off screen, so it seemed not to work. Inside a
    .scard the bubble opens just under the card's header, across the card's width. Tap or keyboard focus opens it on
    phones."""
    t = html.escape(str(text or "").strip(), quote=True).replace("\n", "&#10;")
    lab = html.escape(str(label or ""), quote=True)
    return (f'<span class="tipi" role="button" aria-label="{lab}" data-tip="{t}" tabindex="0">i</span>'
            if t else "")


TIP_CSS = """<style>
[data-tip]{position:relative;cursor:help}
[data-tip]:hover::after,[data-tip]:focus::after,[data-tip]:focus-within::after{content:attr(data-tip);position:absolute;
 left:0;top:calc(100% + 6px);z-index:9999;width:max-content;max-width:min(380px,86vw);white-space:pre-line;
 background:#121212;color:#fff;font:500 12.5px/1.5 "Libre Franklin",system-ui,sans-serif;letter-spacing:0;
 text-transform:none;text-align:left;padding:9px 11px;border-radius:6px;box-shadow:0 6px 20px rgba(0,0,0,.22);
 pointer-events:none}
[data-tip]:focus{outline:none}
.kpi[data-tip] label::after{content:" ⓘ";color:var(--meta);font-weight:500}
.tipi{display:inline-flex;align-items:center;justify-content:center;width:17px;height:17px;margin-left:5px;
 box-sizing:border-box;border:1.5px solid currentColor;border-radius:50%;color:var(--meta);
 font:italic 700 11px/1 Georgia,"Times New Roman",serif;vertical-align:2px;
 cursor:help;user-select:none;-webkit-tap-highlight-color:transparent}
.tipi:hover,.tipi:focus{color:var(--ink);background:var(--paper2)}
@media (hover:none){.tipi{cursor:pointer}}
.scard{position:relative}
.scard .tipi{position:static}
.scard .tipi:hover::after,.scard .tipi:focus::after{left:10px;right:10px;top:46px;width:auto;max-width:none}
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
.kpi:nth-child(n+4)[data-tip]:hover::after,.kpi:nth-child(n+4)[data-tip]:focus::after{left:auto;right:0}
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


# ============================================================================ dashboard (simple view's landing tab)
def trades_summary(L, days=7):
    """Paper trades of the last `days` days (from the newest logged day): counts, win rate, net P&L, average R."""
    if L is None or len(L) == 0:
        return dict(n=0)
    import pandas as pd
    d = pd.to_datetime(L.day)
    V = L[d >= d.max() - pd.Timedelta(days=days - 1)]
    ex = V[V.status == "CLOSED"]
    last = L.sort_values("rec_time", ascending=False).iloc[0]
    return dict(n=int((V.status != "SKIPPED").sum()), open=int((V.status == "OPEN").sum()), closed=len(ex),
                win=float((ex.r > 0).mean()) if len(ex) else None, pnl=float(ex.pnl.sum()) if len(ex) else 0.0,
                avg_r=float(ex.r.mean()) if len(ex) else None, days=days,
                last=dict(symbol=_s(last.get("symbol")), side=last.get("side"), status=_s(last.get("status")),
                          r=_num(last.get("r")), time=last.get("rec_time")))


DASH_CSS = """<style>
.dash-h{font-family:"Newsreader",Georgia,serif;font-size:20px;font-weight:600;margin:4px 0 2px}
.dash-s{font-size:13px;color:var(--meta);margin-bottom:10px}
.dash{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin:0 0 10px}
.dash>.tile{grid-column:span 2}
/* no empty slots: a last row of two cards takes half the width each, a lone last card the full width */
.dash>.tile:nth-last-child(2):nth-child(3n+1),.dash>.tile:last-child:nth-child(3n+2){grid-column:span 3}
.dash>.tile:last-child:nth-child(3n+1){grid-column:1/-1}
@media (max-width:900px){.dash{grid-template-columns:repeat(2,1fr)}
 .dash>.tile,.dash>.tile:nth-last-child(2):nth-child(3n+1),.dash>.tile:last-child:nth-child(3n+2){grid-column:auto}
 .dash>.tile:last-child:nth-child(odd){grid-column:1/-1}}
@media (max-width:620px){.dash{grid-template-columns:1fr}.dash>.tile:last-child:nth-child(odd){grid-column:auto}}
.tile{border:1px solid var(--rule);background:#fff;padding:13px 14px 11px;display:flex;flex-direction:column;
 cursor:pointer;transition:box-shadow .15s,border-color .15s;min-height:150px;font-family:"Libre Franklin",sans-serif}
.tile:hover,.tile:focus{border-color:var(--ink);box-shadow:0 4px 14px rgba(0,0,0,.08);outline:none}
.tile .th{display:flex;justify-content:space-between;align-items:baseline;font-weight:800;font-size:15px}
.tile .th span{font-size:11px;font-weight:600;color:var(--meta);letter-spacing:.4px}
.tile .big{display:flex;gap:16px;margin:8px 0 4px}
.tile .big div{display:flex;flex-direction:column}
.tile .big b{font-size:22px;font-weight:800;line-height:1.1}
.tile .big small{font-size:10.5px;letter-spacing:1px;text-transform:uppercase;color:var(--meta);font-weight:700}
.tile ul{list-style:none;padding:0;margin:4px 0 0;font-size:13px;line-height:1.55}
.tile li{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tile .tn{font-size:12.5px;color:#444;margin-top:4px;line-height:1.45}
.tile .go{margin-top:auto;padding-top:8px;font-size:12.5px;font-weight:700;color:var(--blue)}
</style>"""


def gold_tile(gold, labels, col):
    """The 🪙 Gold card (shared by the Intraday and Swing dashboards)."""
    g = gold or {}
    if g:
        big = [("22K today", _rs(g["rate22"]).replace(".00", "") if g.get("rate22") else "—")]
        if g.get("next_val") is not None:
            big.append((f'Predicted {_when(g.get("next_day"), "%d %b")}',
                        col(g["next_pct"], _rs(g["next_val"]).replace(".00", ""))))
        lines = []
        if g.get("next_pct") is not None:
            mv = g["next_pct"]
            lines.append(col(mv, ("▲" if mv > 0 else "▼" if mv < 0 else "•") + f" {mv:+.2f}%") + " expected move")
        if g.get("hit") is not None:
            lines.append(f'Past predictions right {g["hit"]:.0f}% of days')
        return _tile("gold", labels, "Gold", html.escape(str(g.get("city", ""))) + " · ₹/gram", big, lines, "",
                     "Live 22K gold rate for your city and a next-day prediction with its track record. "
                     "Rates are before GST and making charges.")
    return _tile("gold", labels, "Gold", "", [("22K today", "—")], (), "The rate could not be read just now.",
                 "Live gold rate for your city.")


def _when(t, fmt="%d %b %H:%M"):
    return t.strftime(fmt) if hasattr(t, "strftime") else ""


def proof_tile(proof, labels, col):
    """Dashboard card for 🧾 Proof cards: how many strategies, the verdicts, and any clash between books."""
    p = proof or {}
    if not p:
        return _tile("pc", labels, "Proof cards", "", [("Strategies", "—")], (), "Open the tab to load the cards.",
                     "One card per strategy with its record after all costs, backtest beside live practice.")
    lines = [f'{p.get("hold", 0)} on hold · {p.get("archive", 0)} archived · {p.get("few", 0)} need more data']
    if p.get("conflict") or p.get("warn"):
        lines.append(col(-1, f'{p.get("conflict", 0)} opposite bets · {p.get("warn", 0)} repeated or crowded bets'))
    else:
        lines.append("No book bets against another")
    return _tile("pc", labels, "Proof cards", "research only", [("Strategies", p.get("n", 0)),
                 ("Ready for review", col(1 if p.get("ready") else 0, str(p.get("ready", 0))))], lines,
                 "No verdict is a go-ahead to trade.",
                 "Every strategy's record after brokerage, taxes and slippage, the backtest beside live practice, every "
                 "losing trade listed, and a check that the books do not bet against each other.")


def _tile(key, labels, title, aside, big, lines=(), note="", help_=""):
    lab = labels.get(key, title)
    bigs = "".join(f"<div><b>{v}</b><small>{html.escape(k)}</small></div>" for k, v in big)
    lis = "".join(f"<li>{x}</li>" for x in lines)
    return (f'<div class="tile" role="button" data-goto="{html.escape(lab, quote=True)}"{tip(help_)}>'
            f'<div class="th">{html.escape(title)}<span>{html.escape(aside)}</span></div>'
            f'<div class="big">{bigs}</div>' + (f"<ul>{lis}</ul>" if lis else "")
            + (f'<div class="tn">{note}</div>' if note else "")
            + f'<div class="go">Open {html.escape(lab)} →</div></div>')


def dashboard_html(today, trades, agents, swing, gold, labels, up="#0f7b3f", down="#c2181f", proof=None):
    """Landing page of the simple view: one card per tab with its headline numbers. A card's data-goto names the
    tab it opens (the page script clicks that tab)."""
    def col(v, txt):
        return f'<span style="color:{up if v > 0 else down if v < 0 else "inherit"}">{txt}</span>' if v is not None else txt

    def side(sd):
        return (f'<b style="color:{up}">BUY</b>' if sd == 1 else f'<b style="color:{down}">SELL</b>' if sd == -1 else "")

    tiles = []
    # today
    t = today or {}
    if t:
        lines = [f'{side(x["side"])} <b>{html.escape(x["symbol"])}</b> at {_rs(x["entry"])} · stop {_rs(x["stop"])} · '
                 f'target {_rs(x["target"])}' + (" · open" if x.get("open") else "") for x in t.get("top") or []]
        note = html.escape(t.get("note", "")) or ("<b>Practice only</b>: these signals are not recommendations yet."
                                                    if t.get("practice") and t.get("n") else
                                                    "" if t.get("n") else "No signals yet today.")
        tiles.append(_tile("i", labels, "Today", f'{t.get("market", "")} · {_when(t.get("at"), "%H:%M")}',
                           [("Signals", t.get("n", 0)), ("Open now", t.get("open", 0))]
                           + ([("Up / down", f'{col(1, t["adv"])} / {col(-1, t["dec"])}')] if "adv" in t else []),
                           lines, note, "Today's intraday signals with entry, stop-loss and target, refreshed during "
                           "market hours. Open the tab for the charts and why each signal was given."))
    else:
        tiles.append(_tile("i", labels, "Today", "", [("Signals", "—")], (), "Open the tab to load today's prices.",
                           "Today's intraday signals with entry, stop-loss and target."))
    # trade log
    tr = trades or {}
    if tr.get("n") or tr.get("closed"):
        l_ = tr.get("last") or {}
        avg_txt = f'{tr["avg_r"]:+.2f}R' if tr.get("avg_r") is not None else ""
        last_r = f'{l_["r"]:+.2f}R' if l_.get("r") is not None else ""
        tiles.append(_tile("t", labels, "Trade log", f'last {tr.get("days", 7)} days',
                           [("Trades", tr["n"]),
                            ("Won", f'{tr["win"] * 100:.0f}%' if tr.get("win") is not None else "—"),
                            ("Net P&L", col(tr.get("pnl"), _rs(tr.get("pnl"), sign=True)))],
                           [f'Average {col(tr["avg_r"], avg_txt)} per closed trade'
                            if tr.get("avg_r") is not None else "No closed trades yet",
                            f'Latest: {side(l_.get("side"))} <b>{html.escape(l_.get("symbol", ""))}</b> '
                            f'{_when(l_.get("time"))} · {html.escape(l_.get("status", "").title())}'
                            + (f' · {col(l_["r"], last_r)}' if last_r else "")],
                           "", "Every recommendation is paper-traded at its stated time and price, and the result "
                           "is recorded here after costs. 1R = the amount risked on one trade."))
    else:
        tiles.append(_tile("t", labels, "Trade log", "", [("Trades", 0)], (),
                           "No paper trades yet. They appear once Today gives a recommendation.",
                           "Every recommendation is paper-traded and recorded here."))
    # agents
    ag_ = agents or {}
    if ag_:
        tiles.append(_tile("g", labels, "Agents", f'{ag_["days"]} test days',
                           [("With agents", col(ag_["sys"], f'{ag_["sys"]:+.2f}R')),
                            ("Without", col(ag_["base"], f'{ag_["base"]:+.2f}R'))],
                           ([f'Strongest agent: <b>{html.escape(ag_["best"])}</b> · {ag_["best_score"]}/100']
                            if ag_.get("best") else [])
                           + [f'Learning: {ag_["tested"]} ideas tested · {ag_["shadow"]} in trial · '
                              f'{ag_["ready"]} ready for review'],
                           "", "Average result per trade with the agents' filters and sizing, against the raw signals "
                           "without them, on days the agents had not learned from. The learning loop tests new ideas "
                           "on unseen days before a reviewer can switch them on."))
    else:
        tiles.append(_tile("g", labels, "Agents", "", [("Score", "—")], (),
                           "Not enough history yet to score the agents.", "How much the agents improve the signals."))
    # swing
    sw_ = swing or {}
    if sw_:
        exp_txt = f'{sw_["exp"]:+.2f}R' if sw_.get("exp") is not None else ""
        tiles.append(_tile("s", labels, "Swing picks", f'{_when(sw_.get("as_of"), "%d %b")} close',
                           [("New picks", sw_["n"]), ("Favourable", sw_["fav"]), ("Still open", sw_["active"])],
                           [f'<b>{html.escape(str(p["symbol"]))}</b> · {html.escape(str(p["setup"]))} · '
                            f'{col(1 if p["verdict"] == "Favourable" else -1 if p["verdict"] == "Avoid" else 0, html.escape(str(p["verdict"])))}'
                            for p in sw_.get("picks") or []]
                           or ["No swing setup triggered on the last close."],
                           (f'Past record {col(sw_["exp"], exp_txt)} per trade over '
                            f'{sw_["trades"]} trades.' if sw_.get("exp") is not None else ""),
                           "Positional trades held up to about 2 weeks, from daily charts. Each pick is graded by "
                           "its setup's own past record."))
    else:
        tiles.append(_tile("s", labels, "Swing picks", "", [("New picks", "—")], (),
                           "Daily prices could not be loaded just now.", "1–2 week positional picks."))
    tiles.append(gold_tile(gold, labels, col))
    if "pc" in labels:
        tiles.append(proof_tile(proof, labels, col))
    return dash_wrap(tiles)


def dash_wrap(tiles, title="Your Stock Lab at a glance"):
    return (f'<div class="sl"><div class="dash-h">{html.escape(title)}</div>'
            '<div class="dash-s">Tap a card to open its tab. Hover a card for what it shows.</div>'
            f'<div class="dash">{"".join(tiles)}</div></div>')
