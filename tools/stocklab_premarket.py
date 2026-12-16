"""
Write Stock Lab's 08:30 IST pre-market brief (apps/stock-lab/premarket.py) to the store, before the open.

Run by .github/workflows/stocklab-premarket.yml on weekdays. It waits for 08:31 IST if started early, builds the
rule brief and (with an LLM key) the LLM brief from global cues that had closed by 08:30, and saves the entry
under kv 'premarket_log' — where the app's 🌅 Pre-market tab and the 09:30 Analyst desk read it.

Secrets from the environment, as for tools/stocklab_cycle.py: SUPABASE_URL + SUPABASE_KEY (required — without
them there is nowhere to write, exit 3), and the LLM key the desk uses (optional; rules only without it).
STOCKLAB_FORCE=1 runs outside the 08:30–09:15 window (testing; the cues are still cut at 08:30).
"""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import agents as ag  # noqa: E402
import carbon as cb  # noqa: E402
import cheetah_engine as ce  # noqa: E402
import desk as dk  # noqa: E402
import nse_mcp as nsemcp  # noqa: E402
import premarket as pm  # noqa: E402
import research as rs  # noqa: E402
from store import Store  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
FORCE = os.environ.get("STOCKLAB_FORCE") == "1"


def env(k):
    v = os.environ.get(k)
    return v.strip() if v and v.strip() else None


def main():
    store = Store(env("SUPABASE_URL"), env("SUPABASE_KEY"))
    if not store.remote:
        print("No SUPABASE_URL/SUPABASE_KEY — nowhere to write the brief.")
        sys.exit(3)
    now = datetime.now(IST)
    if now.weekday() >= 5 and not FORCE:
        print("Weekend — no brief.")
        return
    start = now.replace(hour=8, minute=31, second=0, microsecond=0)
    if now < start and not FORCE:
        print(f"Waiting until 08:31 IST ({(start - now).seconds}s)…", flush=True)
        time.sleep((start - now).seconds)
        now = datetime.now(IST)
    if now.time() >= datetime.strptime("09:15", "%H:%M").time() and not FORCE:
        print("After 09:15 IST — too late for a pre-market brief.")
        return
    today = now.date()
    log = store.kv_get("premarket_log", []) or []
    have = next((e for e in log if str(e.get("day")) == str(today)), None)
    if have and (have.get("llm") or not env_key()):
        print("Today's brief is already written.")
        return

    keys = {"anthropic": env("ANTHROPIC_API_KEY"), "groq": env("GROQ_API_KEY"), "gemini": env("GEMINI_API_KEY")}
    prov = (env("LLM_PROVIDER") or "").lower()
    prov = prov if prov in keys else next((p for p in ("anthropic", "groq", "gemini") if keys[p]), "anthropic")
    ag.configure_llm(prov, env("LLM_MODEL_FAST"), env("LLM_MODEL_SMART"))
    cb.setup_from_env(env, source="premarket job")
    api_key = keys[prov]
    nsemcp.configure(enabled=(env("NSE_MCP") or "on").lower() not in ("off", "0", "false", "no"),
                     bhavcopy_url=env("NSE_BHAVCOPY_MCP_URL"), live_url=env("NSE_LIVE_MCP_URL"))

    state = store.kv_get("agent_config", {}) or {}
    cfg = ag.merged(state.get("active") or {})          # the shared, reviewer-approved settings
    syms = sorted({str(s).strip().upper() for s in cfg["watchlist"] if str(s).strip()})
    focus = rs.focus_symbols(syms, int(cfg.get("focus_n") or 20) or 20)
    cost = float(cfg["cost_pct"])

    idx = ag.fetch_index(False)
    days = sorted({d.date() for d in pd.to_datetime(idx["daily"].index)})
    prev = [d for d in days if d < today]
    if not prev:
        print("No previous NSE session found.")
        sys.exit(1)
    vix = float(idx["vix"].iloc[-1]) if len(idx.get("vix", [])) else None
    series = pm.fetch_cues()
    print(f"cues: {len(series)} of {len(pm.CUE)}", flush=True)
    hist = pm.history_moves(series, prev)

    # the LLM's own record so far: its biases scored open → 15:15
    record = "no scored briefs yet"
    try:
        data = ce.yahoo_intraday(focus, 59)
        oo = {(d, s): v for s, df in data.items() for d, v in pm.open_outcomes(df).items()}
        S = dk.summary(dk.score(pm.calls_from(log, "llm"), {k: v[1] for k, v in oo.items() if np.isfinite(v[1])}, cost))
        record = dk.record_text(S).replace("calls", "biases")
    except Exception as e:
        print(f"record skipped: {e}")

    sent = {}
    try:
        sl = store.sentinel_list(days=3)
        for r in sl.sort_values("day").itertuples():
            sent[r.symbol] = dict(level=r.level, reasons=(r.data or {}).get("reasons"))
    except Exception:
        pass
    exch = None
    try:
        exch = nsemcp.desk_context(focus, str(today)).get("macro") or None
    except Exception:
        pass

    import postmarket as po
    plog = [e for e in (store.kv_get("postmarket_log", []) or []) if str(e.get("day")) < str(today)]
    lessons = po.lessons_text(plog[-1]) if plog else None
    with cb.run("Pre-market desk"):     # CodeCarbon + estimated LLM carbon → kv carbon_log (🌱 Carbon Index)
        entry, err = pm.build(series, today, prev[-1], focus, ag.SECTOR, hist, vix, sent, exch, record, api_key, cost,
                              prov, ag.llm_model("smart"), lessons)
    if not entry:
        print(f"No brief: {err}")
        sys.exit(1)
    entry["source"] = "scheduled job"
    log = sorted([e for e in log if str(e.get("day")) != str(today)] + [entry], key=lambda e: e["day"])[-90:]
    ok = store.kv_set("premarket_log", log)
    b = entry.get("llm") or entry["rules"]
    store.log("PreMarket", "brief", f"08:30 brief ({'LLM' if entry.get('llm') else 'rules'}): {pm.REGIME_TXT[b['regime']]}, "
              f"implied Nifty open {b['implied_gap']:+.2f}%, {sum(p['bias'] != 'none' for p in b['plans'])} biases"
              + (f" (LLM fell back: {err})" if err else ""), dkey=f"premarket|{today}")
    cb.flush(store)
    store.flush()
    print(("saved" if ok else "SAVE FAILED") + f" · {b['note']}")
    if not ok:
        sys.exit(1)


def env_key():
    return any(env(k) for k in ("ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"))


if __name__ == "__main__":
    main()
