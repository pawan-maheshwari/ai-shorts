"""
Write Stock Lab's post-market debrief (apps/stock-lab/postmarket.py) to the store after the close.

Run by .github/workflows/stocklab-postmarket.yml on weekdays from 15:45 IST. It reviews the finished session against
the 08:30 brief (kv 'premarket_log') and the 09:30 desk (kv 'desk_llm_log', or the rule desk rebuilt here), scores
the paper trades and the Risk agent's blocks, writes lessons and tomorrow's watchlist, and saves the entry under
kv 'postmarket_log'. Tomorrow's 08:30 brief reads the lessons.

Secrets from the environment as for tools/stocklab_cycle.py: SUPABASE_URL + SUPABASE_KEY required (exit 3
without), LLM key optional (rule debrief only without it). STOCKLAB_FORCE=1 runs before 15:40 IST (testing).
"""
import os
import sys
from datetime import datetime, time as dtime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import agents as ag  # noqa: E402
import carbon as cb  # noqa: E402
import cheetah_engine as ce  # noqa: E402
import desk as dk  # noqa: E402
import postmarket as po  # noqa: E402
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
        print("No SUPABASE_URL/SUPABASE_KEY — nowhere to write the debrief.")
        sys.exit(3)
    now = datetime.now(IST)
    if (now.weekday() >= 5 or now.time() < dtime(15, 40)) and not FORCE:
        print("Not after a session's close — nothing to debrief.")
        return
    today = now.date()
    log = store.kv_get("postmarket_log", []) or []
    have = next((e for e in log if str(e.get("day")) == str(today)), None)
    keys = {"anthropic": env("ANTHROPIC_API_KEY"), "groq": env("GROQ_API_KEY"), "gemini": env("GEMINI_API_KEY")}
    if have and (have.get("llm") or not any(keys.values())):
        print("Today's debrief is already written.")
        return
    prov = (env("LLM_PROVIDER") or "").lower()
    prov = prov if prov in keys else next((p for p in ("anthropic", "groq", "gemini") if keys[p]), "anthropic")
    ag.configure_llm(prov, env("LLM_MODEL_FAST"), env("LLM_MODEL_SMART"))
    cb.setup_from_env(env, source="postmarket job")

    cfg = ag.merged((store.kv_get("agent_config", {}) or {}).get("active") or {})
    syms = sorted({str(s).strip().upper() for s in cfg["watchlist"] if str(s).strip()})
    focus = rs.focus_symbols(syms, int(cfg.get("focus_n") or 20) or 20)
    cost = float(cfg["cost_pct"])
    data = ce.yahoo_intraday(syms, 15)
    if not any(today in set(df.index.date) for df in data.values()):
        print("No bars for today — market holiday or data not ready.")
        sys.exit(0 if now.time() > dtime(17, 0) else 1)
    idx = ag.fetch_index(False)

    sent = {}
    try:
        sl = store.sentinel_list(days=2)
        for r in sl[sl.day == str(today)].itertuples():
            sent[r.symbol] = dict(level=r.level, reasons=(r.data or {}).get("reasons"))
    except Exception:
        pass
    pre = next((e for e in (store.kv_get("premarket_log", []) or []) if str(e.get("day")) == str(today)), None)
    dlog = next((e for e in (store.kv_get("desk_llm_log", []) or []) if str(e.get("day")) == str(today)), None)
    if dlog:
        views, by = dlog.get("views") or [], "llm"
    else:                                           # the rule desk, rebuilt point in time as the app does it
        P = {s: dk.prep(data[s]) for s in focus if s in data}
        briefs = {s: dk.brief(p, today) for s, p in P.items()}
        ib = idx.get("intraday")
        mac = dk.macro(dk.prep(ib) if isinstance(ib, pd.DataFrame) and len(ib) else None, briefs, idx.get("vix"), today)
        views = [dk.rule_view(s, b, mac, sent.get(s)) for s, b in briefs.items() if b]
        by = "rules"
    paper = store.paper_list(days=2)
    paper = paper[paper.day.astype(str) == str(today)] if len(paper) else paper

    with cb.run("Post-market debrief"):     # CodeCarbon + estimated LLM carbon → kv carbon_log (🌱 Carbon Index)
        entry = po.build(today, {s: data[s] for s in focus if s in data}, idx.get("intraday"), pre, views, by, paper,
                         {s: v["level"] for s, v in sent.items()}, cost)
        entry, err = po.finish(entry, {s: data[s] for s in syms if s in data}, keys[prov])
    entry["source"] = "scheduled job"
    if entry.get("llm"):
        entry.update(provider=prov, model=ag.llm_model("smart"))
    log = sorted([e for e in log if str(e.get("day")) != str(today)] + [entry], key=lambda e: e["day"])[-120:]
    ok = store.kv_set("postmarket_log", log)
    t = entry["totals"]
    store.log("PostMarket", "debrief", f"Debrief ({'LLM' if entry.get('llm') else 'rules'}): 08:30 {t['pre']:+.2f}% "
              f"over {t['pre_n']}, 09:30 {t['desk']:+.2f}% over {t['desk_n']}, revision {t['rev']:+.2f}%; "
              f"{len(entry['causes'])} misses" + (f" (LLM fell back: {err})" if err else ""), dkey=f"postmarket|{today}")
    cb.flush(store)
    store.flush()
    print(("saved" if ok else "SAVE FAILED") + " · " + " | ".join(entry["lessons"]))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
