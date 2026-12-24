"""
Stock Lab health check — run after the close by .github/workflows/stocklab-health.yml.

Checks that every part of the daily loop actually ran today and says plainly what is missing:
  database reachable · settings readable · 08:30 pre-market brief · agent cycle activity during the session ·
  post-market debrief · learning-loop pass.
Writes a short table to the GitHub run summary, keeps the last 60 results in Supabase kv 'health_log'
(the app's 🩺 status line reads it) and exits 1 when something failed, so GitHub emails the owner.
Market holidays (no Nifty bar today) are recorded as "market closed" and pass.
"""
import os
import sys
from datetime import datetime, time as dtime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "stock-lab"))

from store import Store  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))


def env(k):
    v = os.environ.get(k)
    return v.strip() if v and v.strip() else None


def market_open_today(today):
    """True if NSE traded today (a Nifty daily bar exists), None if we cannot tell."""
    try:
        import yfinance as yf
        h = yf.Ticker("^NSEI").history(period="7d", interval="1d")
        return bool(len(h)) and h.index[-1].date() == today
    except Exception:
        return None


def check(store, now):
    today, out = now.date(), []

    def add(name, ok, detail):
        out.append(dict(check=name, status="ok" if ok is True else "warn" if ok is None else "fail", detail=detail))

    h = store.health(force=True)
    # name each table that failed and why, so a red Database line says what to look at (it used to say only
    # "unreachable", whatever the cause)
    bad_t = [f"{t}: {v.get('note') or v.get('status')}" for t, v in (h.get("tables") or {}).items() if v.get("status") != "ok"]
    add("Database", bool(h.get("ok")) and h.get("key_ok") is not False,
        "reachable" if h.get("ok") else "; ".join((h.get("notes") or []) + bad_t) or "unreachable")
    cfg = store.kv_get("agent_config", None)
    add("Settings", bool(cfg), f"v{cfg.get('version')}" if cfg else "agent_config missing")

    pre = store.kv_get("premarket_log", []) or []
    p = next((e for e in pre if str(e.get("day")) == str(today)), None)
    add("Pre-market brief (08:30)", bool(p), ("written" + (" with AI" if p.get("llm") else " (rules only — no AI key?)"))
        if p else "not written today")

    try:
        ev = store.events(days=1)
        ev = ev[ev.ts.astype(str).str[:10] == str(today)] if len(ev) else ev
        n = len(ev)
    except Exception as e:
        n = None
        add("Agent cycle", False, f"events unreadable: {type(e).__name__}")
    if n is not None:
        add("Agent cycle (session)", n > 0, f"{n} agent events today" if n else "no agent activity logged today")

    if now.time() >= dtime(15, 50):
        post = store.kv_get("postmarket_log", []) or []
        q = next((e for e in post if str(e.get("day")) == str(today)), None)
        add("Post-market debrief (15:45)", bool(q), ("written" + (" with AI" if q.get("llm") else " (rules only)"))
            if q else "not written yet")
    loop = store.kv_get("learning_loop", None) or {}
    last = loop.get("last_day")
    prev = str(today - timedelta(days=3 if today.weekday() == 0 else 1))
    add("Learning loop", None if not loop else bool(last and last >= prev),
        f"last pass for {last}" if last else "not started yet (runs from 🎯 Agent scores / the headless cycle)")
    return out


def main():
    now = datetime.now(IST).replace(tzinfo=None)
    if not (env("SUPABASE_URL") and env("SUPABASE_KEY")):
        print("No SUPABASE_URL/SUPABASE_KEY — add them as repository secrets (Settings → Secrets → Actions).")
        sys.exit(1)
    store = Store(env("SUPABASE_URL"), env("SUPABASE_KEY"))
    if now.weekday() >= 5:
        print("Weekend — nothing to check.")
        return
    if now.time() < dtime(15, 50) and os.environ.get("STOCKLAB_FORCE") != "1":
        # GitHub often starts schedules hours late; a run landing the next morning must not report "today" as missing
        print("Before 15:50 IST — too early to judge today (late-starting schedule?). Nothing to check.")
        return
    is_open = market_open_today(now.date())
    if is_open is False:
        rows = [dict(check="Market", status="ok", detail="market closed today (holiday)")]
    else:
        rows = check(store, now)
        if is_open is None:
            rows.append(dict(check="Market", status="warn", detail="could not confirm the market was open"))
    bad = [r for r in rows if r["status"] == "fail"]
    icon = {"ok": "✅", "warn": "⚠️", "fail": "❌"}
    lines = [f"### Stock Lab health · {now:%a %d %b %Y %H:%M} IST", "", "| | Check | Detail |", "|---|---|---|"]
    lines += [f"| {icon[r['status']]} | {r['check']} | {r['detail']} |" for r in rows]
    text = "\n".join(lines)
    print(text)
    if env("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")
    log = [e for e in (store.kv_get("health_log", []) or []) if e.get("day") != str(now.date())]
    log.append(dict(day=str(now.date()), ts=now.isoformat(timespec="minutes"), ok=not bad, rows=rows))
    store.kv_set("health_log", log[-60:])
    store.flush()
    if bad:
        print(f"FAILED: {', '.join(r['check'] for r in bad)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
