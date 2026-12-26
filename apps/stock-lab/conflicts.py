"""
Stock Lab conflicts check — do two books disagree, or pile onto the same bet? (Dec 2026)

Stock Lab runs several books side by side:
intraday signals and shadow trades, swing picks, the monthly basket and the options lab's structure. Each can be
right on its own and still, together, (a) bet opposite ways on one stock, (b) take the same bet twice, (c) crowd
one industry, or (d) lean the same way on the whole market. This module only reads positions and reports; it
never blocks or changes a trade. Same spirit as the Risk agent's sector cap (agents.max_per_sector).
"""
import html

SECTOR_SHARE = 0.30          # one industry above this share of stock positions (with at least SECTOR_MIN names)
SECTOR_MIN = 3
LEVELS = {"conflict": ("Opposite bets", "#c2181f"), "warn": ("Same bet twice", "#b26b00"),
          "info": ("Worth knowing", "#5b6470")}


def check(positions, sectors=None):
    """positions: [dict(book, symbol, side: +1 long / −1 short, note='')]; symbol 'NIFTY' = an index view.
    Returns (findings, summary). Each finding: dict(level, title, detail, books)."""
    sectors = sectors or {}
    out = []
    stocks = [p for p in positions if p.get("symbol") and p["symbol"] != "NIFTY" and p.get("side")]
    by_sym = {}
    for p in stocks:
        by_sym.setdefault(p["symbol"], []).append(p)
    for s, ps in sorted(by_sym.items()):
        longs = sorted({p["book"] for p in ps if p["side"] > 0})
        shorts = sorted({p["book"] for p in ps if p["side"] < 0})
        if longs and shorts:
            out.append(dict(level="conflict", title=f"{s}: long in {', '.join(longs)}, short in {', '.join(shorts)}",
                            detail="Two books bet opposite ways on the same stock, so together they mostly pay costs.",
                            books=longs + shorts))
        for side, books in ((1, longs), (-1, shorts)):
            if len(books) >= 2:
                out.append(dict(level="warn", title=f"{s}: {'long' if side > 0 else 'short'} in {len(books)} books "
                                f"({', '.join(books)})",
                                detail="The same bet is taken more than once, so one bad day hits every book.",
                                books=books))
    # industries
    uniq = {}
    for p in stocks:
        uniq.setdefault((p["symbol"], 1 if p["side"] > 0 else -1), p)
    for side in (1, -1):
        names = [s for (s, sd) in uniq if sd == side]
        if len(names) < SECTOR_MIN:
            continue
        cnt = {}
        for s in names:
            sec = sectors.get(s)
            if sec:
                cnt.setdefault(sec, []).append(s)
        for sec, ss in sorted(cnt.items(), key=lambda kv: -len(kv[1])):
            if len(ss) >= SECTOR_MIN and len(ss) / len(names) > SECTOR_SHARE:
                out.append(dict(level="warn", title=f"{sec}: {len(ss)} of {len(names)} {'long' if side > 0 else 'short'} "
                                f"stock positions", detail=f"One industry move would hit {', '.join(sorted(ss)[:8])}"
                                + ("…" if len(ss) > 8 else "") + ".", books=sorted({uniq[(s, side)]["book"] for s in ss})))
    # the market as a whole
    idx = [p for p in positions if p.get("symbol") == "NIFTY" and p.get("side")]
    net = sum(1 if p["side"] > 0 else -1 for p in uniq.values())
    for p in idx:
        if net and (net > 0) == (p["side"] > 0):
            out.append(dict(level="info", title=f"{p['book']} leans {'up' if p['side'] > 0 else 'down'} on the Nifty, "
                            f"like the stock books (net {abs(net)} {'long' if net > 0 else 'short'})",
                            detail="Both sides win or lose together on a broad market move.", books=[p["book"]]))
        elif net:
            out.append(dict(level="info", title=f"{p['book']} leans {'up' if p['side'] > 0 else 'down'} on the Nifty, "
                            f"against the stock books (net {abs(net)} {'long' if net > 0 else 'short'})",
                            detail="It partly offsets a broad market move — a hedge, not a conflict.", books=[p["book"]]))
    summ = dict(positions=len(positions), books=len({p["book"] for p in positions}),
                conflict=sum(f["level"] == "conflict" for f in out), warn=sum(f["level"] == "warn" for f in out),
                info=sum(f["level"] == "info" for f in out))
    order = {"conflict": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda f: order[f["level"]]), summ


def html_report(findings, summ, names=True):
    """names=False (general visitors): the counts only, since findings name the practice basket's stocks."""
    if not summ["positions"]:
        return '<div class="sl note">No open or planned positions in any book right now, so nothing can clash.</div>'
    head = (f'<div class="sl note"><b>{summ["positions"]} positions across {summ["books"]} books.</b> '
            + (f'{summ["conflict"]} opposite bet{"s" if summ["conflict"] != 1 else ""}, ' if summ["conflict"] else "No opposite bets, ")
            + (f'{summ["warn"]} repeated or crowded bet{"s" if summ["warn"] != 1 else ""}.' if summ["warn"] else "nothing taken twice.")
            + '</div>')
    if not names:
        return head + ('<div class="sl" style="font-size:13px;color:var(--meta)">Which stocks are involved shows only to '
                       'a signed-in reviewer.</div>' if findings else "")
    rows = []
    for f in findings:
        lab, col = LEVELS[f["level"]]
        rows.append(f'<div class="sl" style="border-left:3px solid {col};padding:6px 10px;margin:6px 0">'
                    f'<b style="color:{col}">{lab}</b> · {html.escape(f["title"])}'
                    f'<div style="font-size:13px;color:var(--meta)">{html.escape(f["detail"])}</div></div>')
    return head + "".join(rows)
