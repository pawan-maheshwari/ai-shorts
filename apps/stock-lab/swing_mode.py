"""
SWING MODE — what Stock Lab shows and how its agents work when the switch at the top is set to 📈 Swing.

Intraday mode is unchanged. Swing mode follows swing-trading practice (India trading skills: backtest-lab,
position-sizing, trading-costs, event-calendar) instead of intraday practice:

  Scanner   reads daily candles after the close (not 5-minute bars) for the 8 setups in swing_proof, across the
            Nifty 200 (not the 35-stock intraday watchlist).
  Proof     the same ladder as the intraday desk (Research → Paper → Live → Off), on unseen quarters, with India's
            delivery costs (≈ 0.35% a round trip). Only a setup that passes AND that the admin approves gives
            recommendations; everything else is practice.
  Market    the Nifty trend filter each setup chose on its own record (any / above the 50-day / above the 200-day).
  Risk      position size from the stop and the costs (risk % of capital per trade), at most 25% of capital in one
            stock, at most 8 positions and 6% of capital at risk across open positions, and the loss if the stock
            opens 3% below the stop (overnight gaps do not respect stops).
  Sentinel  results due inside the planned hold, from NSE board-meeting dates. Shown as event risk, not a veto: on the
            unseen trades, holding through results did not do worse (see the study).
  Exit      each setup's own exit (target, trailing average, time stop); entries at the next open; stops kept as GTT
            orders because exchange stop orders only last a day.

Educational tool. Not investment advice.
"""
import html
import io
import math

import numpy as np
import pandas as pd

import research as rs
import swing as sw
import swing_proof as sp

MODES = {"intraday": "⚡ Intraday", "swing": "📈 Swing"}
DATA_URL = "https://raw.githubusercontent.com/pawan-maheshwari/ai-shorts/stocklab-swing"
MAX_POS = 8              # open swing positions at most
HEAT_PCT = 6.0           # % of capital at risk across open positions at most
GAP_PCT = 0.03           # planned overnight gap beyond the stop (large caps; position-sizing skill)
MAX_FRAC = 0.25          # of capital in one stock at most
JOURNAL_KEY = "swing_journal"
JOURNAL_MAX = 600

# Nifty 200 constituents (NSE ind_nifty200list.csv, 22 Dec 2026). Today's list: older history flatters long setups a
# little, because stocks that fell out of the index are missing.
NIFTY200 = tuple("""
360ONE ABB ABCAPITAL ADANIENSOL ADANIENT ADANIGREEN ADANIPORTS ADANIPOWER AMBUJACEM APARINDS APLAPOLLO
APOLLOHOSP ASHOKLEY ASIANPAINT ASTRAL ATGL AUBANK AUROPHARMA AXISBANK BAJAJ-AUTO BAJAJFINSV BAJAJHLDNG
BAJFINANCE BANKBARODA BANKINDIA BDL BEL BHARATFORG BHARTIARTL BHEL BIOCON BLUESTARCO BOSCHLTD BPCL BRITANNIA
BSE CANBK CGPOWER CHOLAFIN CIPLA COALINDIA COCHINSHIP COFORGE COLPAL CONCOR CUMMINSIND DABUR DIVISLAB DIXON
DLF DMART DRREDDY EICHERMOT ENRIN ETERNAL EXIDEIND FEDERALBNK FORTIS GAIL GLENMARK GMRAIRPORT GODFRYPHLP
GODREJCP GODREJPROP GRASIM GROWW GVT&D HAL HAVELLS HCLTECH HDFCAMC HDFCBANK HDFCLIFE HEROMOTOCO HINDALCO
HINDCOPPER HINDPETRO HINDUNILVR HINDZINC HYUNDAI ICICIAMC ICICIBANK ICICIGI IDEA IDFCFIRSTB INDHOTEL INDIANB
INDIGO INDUSINDBK INDUSTOWER INFY IOC IRCTC IREDA IRFC ITC JINDALSTEL JIOFIN JSWENERGY JSWSTEEL JUBLFOOD
KALYANKJIL KEI KOTAKBANK LAURUSLABS LENSKART LGEINDIA LICHSGFIN LICI LODHA LT LTF LTM LUPIN M&M M&MFIN
MAHABANK MANKIND MARICO MARUTI MAXHEALTH MAZDOCK MCX MEESHO MFSL MOTHERSON MOTILALOFS MPHASIS MRF MUTHOOTFIN
NATIONALUM NAUKRI NESTLEIND NHPC NLCINDIA NMDC NTPC NYKAA OBEROIRLTY OFSS OIL ONGC PAGEIND PATANJALI PAYTM
PERSISTENT PFC PHOENIXLTD PIDILITIND PIIND PNB POLICYBZR POLYCAB POWERGRID POWERINDIA PREMIERENE PRESTIGE
RADICO RECLTD RELIANCE RVNL SAIL SBICARD SBILIFE SBIN SHRIRAMFIN SIEMENS SOLARINDS SRF SUNPHARMA SUPREMEIND
SUZLON SWIGGY TATACAP TATACOMM TATACONSUM TATAPOWER TATASTEEL TCS TECHM TIINDIA TITAN TMCV TMPV TORNTPHARM
TRENT TVSMOTOR ULTRACEMCO UNIONBANK UNITDSPR UPL VAML VBL VEDL VMM VOLTAS WAAREEENER WIPRO YESBANK ZYDUSLIFE
""".split())

LADDER_TXT = {"research": "Research", "paper": "Paper", "live": "Passed", "off": "Off"}


# ----------------------------------------------------------------------------- data
def _get(url, timeout=25):
    import requests
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    return r.content


def nse_results():
    """NSE board meetings with results (past and announced), from the stocklab-swing branch. None if unreachable."""
    try:
        df = pd.read_csv(io.BytesIO(_get(f"{DATA_URL}/results.csv")))
        return df if len(df) else None
    except Exception:
        return None


def nse_daily():
    """NSE bhavcopy prices (split-adjusted) + Nifty from the stocklab-swing branch: {symbol: frame} incl. sw.BENCH."""
    try:
        daily = pd.read_csv(io.BytesIO(_get(f"{DATA_URL}/daily.csv.gz", 60)), compression="gzip")
        nifty = pd.read_csv(io.BytesIO(_get(f"{DATA_URL}/nifty.csv")))
    except Exception:
        return {}
    daily = daily[daily.date.isin(set(nifty.date))]
    data = sp.adjust(daily)
    data[sw.BENCH] = sp.nifty_frame(nifty)
    return data


def parse_vkey(k):
    ex, hold, rr, mkt = str(k).split("/")
    return dict(exit=ex, hold=int(hold), rr=float(rr), mkt=mkt)


def next_results(results, symbol, after, hold_sessions):
    """First announced results meeting for `symbol` within the planned hold (≈ 1.45 calendar days per session)."""
    if results is None or not len(results):
        return None
    r = results[(results.symbol == symbol) & results.results.astype(str).str.lower().isin(("true", "1"))]
    if not len(r):
        return None
    d = pd.to_datetime(r.date, errors="coerce").dropna()
    after = pd.Timestamp(after)
    end = after + pd.Timedelta(days=int(math.ceil(hold_sessions * 1.45)) + 1)
    d = d[(d > after) & (d <= end)].sort_values()
    return d.iloc[0] if len(d) else None


# ----------------------------------------------------------------------------- the desk
def chosen_variants(study):
    """{setup: variant key} each setup picked for the newest quarter (None = standing aside)."""
    pk = study.get("picks") if study else None
    if pk is None or not len(pk):
        return {}
    last = pk.sort_values("quarter").groupby("setup").tail(1)
    return {r.setup: (r.variant if isinstance(r.variant, str) else None) for r in last.itertuples()}


def market_now(mkt):
    if mkt is None or not len(mkt):
        return dict(close=None, above50=None, above200=None)
    c = mkt.Close.dropna()
    return dict(close=float(c.iloc[-1]), above50=bool(c.iloc[-1] > c.rolling(50).mean().iloc[-1]),
                above200=bool(c.iloc[-1] > c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else None,
                day=c.index[-1])


def status_of(setup, lad, approved, killed):
    """Ladder status shown on the desk: 'live' only when passed AND approved AND not killed."""
    st = lad.set_index("setup").status.get(setup, "research") if lad is not None and len(lad) else "research"
    if setup in killed:
        return "off"
    if st == "live" and setup not in approved:
        return "passed"            # passed the proof, waiting for the admin's approval
    return st


def desk(study, data, results, capital, risk_pct, approved=(), killed=()):
    """Today's swing picks with every agent's verdict. Pure function (no Streamlit)."""
    mkt = data.get(sw.BENCH)
    lad = study.get("ladder")
    picks = sp.current_picks(data, mkt, None, lad, results)
    m = market_now(mkt)
    chosen = chosen_variants(study)
    if picks is None or not len(picks):
        return dict(picks=pd.DataFrame(), market=m, chosen=chosen, heat=0.0, n_live=0)
    rows = []
    for p in picks.itertuples():
        vk = chosen.get(p.setup)
        v = parse_vkey(vk) if vk else dict(sp.DEFAULT)
        st = status_of(p.setup, lad, set(approved), set(killed))
        vetoes, notes = [], []
        if v["mkt"] == "50" and m["above50"] is False:
            vetoes.append("Market: Nifty is below its 50-day average, and this setup only trades above it")
        if v["mkt"] == "200" and m["above200"] is False:
            vetoes.append("Market: Nifty is below its 200-day average, and this setup only trades above it")
        if not vk:
            vetoes.append("Proof: this setup has no variant with enough closed trades, so it stands aside")
        nr = next_results(results, p.symbol, m.get("day") or pd.Timestamp.today(), v["hold"])
        if nr is not None:
            notes.append(f"Sentinel: results due {nr:%d %b}, inside the hold (event risk, a gap either way)")
        qty, gap_loss = sp.size(capital, risk_pct, p.close, p.stop, GAP_PCT, MAX_FRAC)
        risk_rs = qty * (p.close - p.stop + sp.COST_PCT / 100 * p.close)
        target = p.close + v["rr"] * (p.close - p.stop) if v["exit"] == "fixed" and v["rr"] else None
        rows.append(dict(symbol=p.symbol, setup=p.setup, name=p.name, close=p.close, stop=p.stop,
                         stop_pct=p.stop_pct, target=target, exit=sp.vlabel(v), variant=vk, status=st,
                         qty=qty, risk_rs=risk_rs, gap_loss=gap_loss, vetoes=vetoes, notes=notes,
                         results=nr))
    D = pd.DataFrame(rows)
    rank = {"live": 0, "passed": 1, "paper": 2, "research": 3, "off": 4}
    net = lad.set_index("setup").net.to_dict() if lad is not None and len(lad) else {}
    D["rank"] = D.status.map(rank).fillna(5) + D.vetoes.map(lambda x: 10 if x else 0)
    D["edge"] = D.setup.map(net).fillna(-9)
    D = D.sort_values(["rank", "edge"], ascending=[True, False]).reset_index(drop=True)
    # one card per stock: the best-ranked setup leads, the others are listed with it
    also = D.groupby("symbol").name.agg(lambda x: list(x)[1:])
    D = D.drop_duplicates("symbol").reset_index(drop=True)
    D["also"] = D.symbol.map(also)
    # Risk agent: positions and heat, in rank order, over picks without a veto
    heat, n = 0.0, 0
    full = []
    for i, r in D.iterrows():
        if r.vetoes:
            full.append(False)
            continue
        if n >= MAX_POS or heat + r.risk_rs > capital * HEAT_PCT / 100:
            full.append(True)
            continue
        heat += r.risk_rs
        n += 1
        full.append(False)
    D["portfolio_full"] = full
    D["action"] = [("Skip" if r.vetoes else "No room" if r.portfolio_full else
                    "Recommendation" if r.status == "live" else "Practice") for r in D.itertuples()]
    return dict(picks=D, market=m, chosen=chosen, heat=heat, n_live=int((D.action == "Recommendation").sum()))


def practice_reason(lad, approved):
    if lad is None or not len(lad):
        return "the swing proof has not run yet"
    passed = lad[(lad.setup != "all") & (lad.status == "live")]
    if not len(passed):
        best = lad[(lad.setup != "all") & lad.n.ge(rs.PROOF_MIN_N)]
        best = best.sort_values("net", ascending=False)
        tail = (f" The closest is {best.iloc[0]['name']} at {best.iloc[0].net:+.2f}R per trade after costs."
                if len(best) else "")
        return "no swing setup has passed the proof on unseen quarters." + tail
    if not set(passed.setup) & set(approved):
        return "a setup has passed the proof, but the admin has not approved it yet."
    return ""


# ----------------------------------------------------------------------------- agents (swing working)
def agent_cards(study, D, approved=(), killed=()):
    """Six swing agents: what each does in Swing mode and what it says today."""
    lad = study.get("ladder")
    m = D.get("market") or {}
    picks = D.get("picks")
    n = 0 if picks is None else len(picks)
    passed = [] if lad is None or not len(lad) else list(lad[(lad.setup != "all") & (lad.status == "live")].name)
    allr = lad.set_index("setup").loc["all"] if lad is not None and len(lad) and "all" in set(lad.setup) else None
    ov = sp.overlays(study.get("oos", pd.DataFrame()))
    res_line = ""
    if len(ov) and ov.n.iloc[0] >= 20 and ov.n.iloc[1] >= 20:
        o = ov.set_index("group")
        a, b = o.loc[o.index[0]], o.loc[o.index[1]]
        res_line = (f"On the unseen trades, trades with results due in the hold made {a.net:+.2f}R each against "
                    f"{b.net:+.2f}R for the rest, so results are flagged, not vetoed.")
    mk = ("—" if m.get("close") is None else
          f"Nifty {m['close']:,.0f}: {'above' if m.get('above50') else 'below'} its 50-day, "
          f"{'above' if m.get('above200') else 'below'} its 200-day average.")
    vetoed = 0 if picks is None or not len(picks) else int(picks.vetoes.map(bool).sum())
    flagged = 0 if picks is None or not len(picks) else int(picks.notes.map(bool).sum())
    return [
        dict(icon="🔎", name="Scanner", job="Reads daily candles after the close for 8 swing setups across the Nifty 200. "
             "Signals are decided on the close and entered at the next open.",
             today=f"{n} setups triggered on the last close." if n else "No setup triggered on the last close."),
        dict(icon="⚖️", name="Proof", job="Walk-forward on unseen quarters with India's delivery costs (≈ 0.35% a round "
             "trip). A setup needs 60 unseen trades, a 90% chance its edge is real after comparing every variant, "
             "and to earn twice its costs before it can give recommendations.",
             today=(f"Passed: {', '.join(passed)}." if passed else
                    f"Nothing passed. All setups together: {allr.net:+.2f}R per trade on {int(allr.n)} unseen trades."
                    if allr is not None else "The proof needs more history.")),
        dict(icon="🌡️", name="Market", job="Applies the Nifty trend filter each setup chose on its own record: any "
             "market, above the 50-day, or above the 200-day average.", today=mk
             + (f" {vetoed} pick(s) skipped by a filter." if vetoed else "")),
        dict(icon="🛡️", name="Risk", job=f"Sizes each position from its stop and the costs at your risk per trade, "
             f"at most {int(MAX_FRAC * 100)}% of capital in one stock, at most {MAX_POS} positions and "
             f"{HEAT_PCT:g}% of capital at risk in total, and shows the loss if a stock opens "
             f"{GAP_PCT * 100:.0f}% below its stop.",
             today=f"Open risk if all picks are taken: ₹{D.get('heat', 0):,.0f}."),
        dict(icon="📅", name="Sentinel", job="Checks NSE board-meeting dates for results due inside the planned hold.",
             today=(f"{flagged} pick(s) have results due in the hold. " if flagged else "No pick has results due. ")
             + res_line),
        dict(icon="🚪", name="Exit", job="Uses each setup's own exit: a target, a trailing average or a time stop. "
             "Exchange stop orders last one day, so keep stops as GTT orders with your broker.",
             today="Each pick below shows its exit rule."),
    ]


# ----------------------------------------------------------------------------- practice journal
def journal_add(log, D, day):
    """Today's picks appended once (by day, symbol and setup) to the practice journal (kv JOURNAL_KEY)."""
    log = list(log or [])
    have = {(x.get("day"), x.get("symbol"), x.get("setup")) for x in log}
    picks = D.get("picks")
    if picks is None or not len(picks):
        return log, False
    added = False
    for r in picks.itertuples():
        k = (str(day), r.symbol, r.setup)
        if k in have or r.action == "Skip":
            continue
        log.append(dict(day=str(day), symbol=r.symbol, setup=r.setup, close=float(r.close), stop=float(r.stop),
                        variant=r.variant or sp.vkey(sp.DEFAULT), action=r.action))
        added = True
    return log[-JOURNAL_MAX:], added


def journal_score(log, data, cost_pct=sp.COST_PCT):
    """Each journal entry replayed on the prices since its day: entry next open, the setup's own exit."""
    rows = []
    for x in log or []:
        g = data.get(x.get("symbol"))
        if g is None or not len(g):
            continue
        day = pd.Timestamp(x["day"])
        pos = np.flatnonzero(g.index <= day)
        if not len(pos):
            continue
        i = int(pos[-1])
        v = parse_vkey(x.get("variant") or sp.vkey(sp.DEFAULT))
        ex = None
        if v["exit"] != "fixed":
            f = sw.features(g)
            c = g.Close.values
            ex = {"sma5": c > pd.Series(c).rolling(5).mean().values, "sma50": c < f.sma50.values,
                  "low20": c < pd.Series(g.Low.values).shift(1).rolling(20).min().values}.get(v["exit"])
        o, h, l_, c = (g[k].values.astype(float) for k in ("Open", "High", "Low", "Close"))
        t = sp.simulate(o, h, l_, c, i, x["stop"], v["rr"], v["hold"], ex, cost_pct)
        base = dict(day=day, symbol=x["symbol"], setup=x["setup"], action=x.get("action", "Practice"))
        if t is None:
            last = float(c[-1])
            rows.append(dict(base, status="open" if i + 1 < len(g) else "waiting", entry=float(o[i + 1]) if i + 1 < len(g) else np.nan,
                             exit=np.nan, r=(last - o[i + 1]) / max(o[i + 1] - x["stop"], 1e-9) if i + 1 < len(g) else np.nan,
                             why=""))
            continue
        entry, risk, px, j, why, cost_r = t
        rows.append(dict(base, status="closed", entry=entry, exit=px, r=(px - entry) / risk - cost_r, why=why,
                         exit_day=g.index[j]))
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- HTML pieces
def esc(x):
    return html.escape(str(x))


def ladder_html(lad, approved=(), killed=()):
    if lad is None or not len(lad):
        return '<div class="sl empty">The swing proof has not run yet.</div>'
    rows = []
    for r in lad.itertuples():
        st = status_of(r.setup, lad, set(approved), set(killed)) if r.setup != "all" else r.status
        lab = {"live": "Live", "passed": "Passed, awaiting approval", "paper": "Paper", "research": "Research",
               "off": "Off (kill switch)"}.get(st, st)
        f = lambda v, p="+.2f": "—" if v is None or (isinstance(v, float) and not np.isfinite(v)) else format(v, p)  # noqa: E731
        rows.append(f"<tr><td><b>{esc(r.name)}</b><br><small>{esc(sp.SETUPS.get(r.setup, ('', 'Every setup together'))[1])}"
                    f"</small></td><td>{int(r.n)}</td><td>{f(r.gross)}R</td><td>{f(r.cost, '.2f')}R</td>"
                    f"<td><b>{f(r.net)}R</b></td><td>{'—' if not np.isfinite(r.win) else f'{r.win * 100:.0f}%'}</td>"
                    f"<td>{lab}</td></tr>")
    return ('<div class="sl hovwrap"><table class="hov"><thead><tr><th>Setup</th><th>Unseen trades</th>'
            '<th>Before costs</th><th>Costs</th><th>After costs</th><th>Won</th><th>Status</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>")


def picks_html(P, rs_fmt):
    if P is None or not len(P):
        return '<div class="sl empty">No swing setup triggered on the last close. Check back after today\'s close.</div>'
    out = []
    tone = {"Recommendation": "#0f7b3f", "Practice": "#8a5a00", "No room": "#555", "Skip": "#c2181f"}
    for r in P.itertuples():
        lines = [f"Buy at the next open (last close {rs_fmt(r.close)}) · stop {rs_fmt(r.stop)} ({r.stop_pct * 100:+.1f}%)"
                 + (f" · target {rs_fmt(r.target)}" if r.target else ""),
                 f"Exit: {esc(r.exit)}",
                 f"Size: <b>{r.qty}</b> shares · risk {rs_fmt(r.risk_rs)} incl. costs · if it opens "
                 f"{GAP_PCT * 100:.0f}% below the stop: {rs_fmt(r.gap_loss)}"]
        if r.also:
            lines.append("Also triggered: " + esc(", ".join(r.also)))
        lines += [esc(x) for x in r.vetoes] + [esc(x) for x in r.notes]
        if r.portfolio_full:
            lines.append(f"Risk: the swing book is full ({MAX_POS} positions or {HEAT_PCT:g}% of capital at risk)")
        out.append(f'<div class="tl-card" style="margin-bottom:8px"><h4>{esc(r.symbol)} · {esc(r.name)} '
                   f'<span style="float:right;font-size:12px;color:{tone.get(r.action, "#555")}">{esc(r.action)}</span>'
                   f'</h4><div style="font-size:13px;line-height:1.6">' + "<br>".join(lines) + "</div></div>")
    return "".join(out)


def agents_html(cards):
    out = []
    for c in cards:
        out.append(f'<div class="tl-card" style="margin-bottom:8px"><h4>{c["icon"]} {esc(c["name"])}</h4>'
                   f'<div style="font-size:13px;color:#444;line-height:1.5">{esc(c["job"])}</div>'
                   f'<div class="tl-box" style="margin-top:6px"><b class="h">Today</b>{esc(c["today"])}</div></div>')
    return '<div class="tl-grid">' + "".join(out) + "</div>"


def dashboard_tiles(D, study, journal, labels, tile, col, rs_fmt):
    """Swing mode's dashboard cards (desk, trades, agents) in the simple view's tile style."""
    P = D.get("picks") if D else None
    n = 0 if P is None else len(P)
    lad = study.get("ladder") if study else None
    allr = lad.set_index("setup").loc["all"] if lad is not None and len(lad) and "all" in set(lad.setup) else None
    tiles = [tile("sw_desk", labels, "Swing desk", "last close",
                  [("Picks", n), ("Recommendations", 0 if not D else D.get("n_live", 0))],
                  [f'<b>{esc(r.symbol)}</b> · {esc(r.name)} · {esc(r.action)}' for r in (P.head(4).itertuples() if n else [])]
                  or ["No swing setup triggered on the last close."],
                  "<b>Practice only</b>: no swing setup has passed the proof." if not D or not D.get("n_live") else "",
                  "Daily-chart positional trades across the Nifty 200, entered at the next open, with stop, exit and "
                  "size from the swing agents.")]
    J = journal if journal is not None else pd.DataFrame()
    cl = J[J.status == "closed"] if len(J) else J
    tiles.append(tile("sw_log", labels, "Swing trades", "practice journal",
                      [("Logged", len(J)), ("Closed", len(cl)),
                       ("Average", col(float(cl.r.mean()), f"{cl.r.mean():+.2f}R") if len(cl) else "—")],
                      [], "", "Every swing pick is logged on its day and replayed on the prices since, after costs."))
    tiles.append(tile("sw_agents", labels, "Swing agents", "unseen quarters",
                      [("All setups", col(float(allr.net), f"{allr.net:+.2f}R") if allr is not None else "—"),
                       ("Trades", int(allr.n) if allr is not None else "—")],
                      [], "", "Scanner, Proof, Market, Risk, Sentinel and Exit, working to swing rules."))
    return tiles
