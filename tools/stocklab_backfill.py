"""
Backfill Stock Lab's learning memory with a year of INDstocks (INDmoney) history.

The app replays only the last ~59 sessions each day and remembers finished sessions in the database (memory kinds
'sig', 'study', 'corr', 'dstat'), so the agents' history grows one day at a time. This fills that memory back as
far as STOCKLAB_BACKFILL_DAYS calendar days (default 365) in one go, with the same replay the app runs:
  • 5-minute bars from INDstocks for the live watchlist (Yahoo only for a stock INDstocks misses);
  • Nifty from Yahoo where it has 5-minute bars, before that NIFTYBEES scaled to the day's Nifty close;
  • the live, reviewer-approved settings (kv 'agent_config'), with today's panel overlay when the panel is on;
  • rows filed under the same engine ids the app uses, so the Coach, the agent scores, the learning loop and the
    per-trade exit model read them as their own history. Every replayed signal still only sees bars up to its
    own time, and the scorecard stays walk-forward (each day judged by agents trained on earlier days only).

Writes only learning memory (upserts by key; the app's own replay of recent days replaces those days daily).
It changes no settings and places no trades. STOCKLAB_BACKFILL_DRY=1 reads and replays but writes nothing.
The INDstocks token is masked and never printed.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))
sys.path.insert(0, HERE)

import agents as ag  # noqa: E402
import cheetah_engine as ce  # noqa: E402
import indstocks as ind  # noqa: E402
import learning as ln  # noqa: E402
import research as rs  # noqa: E402
from store import Store  # noqa: E402
from stocklab_export import ind_token, _env  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
CHUNK = 400


class Chunked:
    """Store wrapper that writes memory in chunks (one request per CHUNK rows) and can be made read-only."""
    def __init__(self, store, dry):
        self.s, self.dry, self.wrote = store, dry, 0

    def memory_upsert(self, kind, eng, rows):
        if self.dry:
            return True
        ok = True
        for i in range(0, len(rows), CHUNK):
            ok = self.s.memory_upsert(kind, eng, rows[i:i + CHUNK]) and ok
        self.wrote += len(rows) if ok else 0
        return ok

    def __getattr__(self, k):
        return getattr(self.s, k)


def index_for(data, days, proxy):
    idx = ag.fetch_index(False, data)
    import yfinance as yf
    d = yf.download(["^NSEI", "^INDIAVIX"], period=f"{days // 365 + 1}y", interval="1d", progress=False,
                    auto_adjust=True)["Close"]
    d.index = pd.to_datetime(d.index).tz_localize(None)
    idx["daily"], idx["vix"] = d["^NSEI"].dropna(), d["^INDIAVIX"].dropna()
    idx["intraday"] = ind.nifty_intraday(idx.get("intraday"), proxy, idx["daily"])
    return idx


def main():
    days = int(_env("STOCKLAB_BACKFILL_DAYS") or 365)
    dry = _env("STOCKLAB_BACKFILL_DRY") == "1"
    if not (_env("SUPABASE_URL") and _env("SUPABASE_KEY")):
        print("SUPABASE_URL / SUPABASE_KEY not set — nothing to backfill.")
        return 1
    store = Store(_env("SUPABASE_URL"), _env("SUPABASE_KEY"))
    state = store.kv_get("agent_config", strict=True)
    if not state or "active" not in state:
        print("No saved settings in the database — open the app once first.")
        return 1
    base = ag.merged(state["active"])
    tok = ind_token()
    if not tok:
        print("No INDstocks token — the backfill needs INDstocks history.")
        return 1
    today = f"{datetime.now(IST):%Y-%m-%d}"
    syms = sorted({str(x).strip().upper() for x in base["watchlist"] if str(x).strip()})
    got = ind.intraday(tok, syms + [ind.NIFTY_PROXY], days=days)
    proxy = got.pop(ind.NIFTY_PROXY, None)
    data = {s: df for s, df in got.items() if s in syms}
    missing = [s for s in syms if s not in data]
    if missing:
        data.update(ce.yahoo_intraday(missing, 59))
    idx = index_for(data, days, proxy)
    n_days = len({d for df in data.values() for d in df.index.date})
    print(f"Bars: {len(data)} of {len(syms)} stocks ({len(missing)} from Yahoo), {n_days} sessions since "
          f"{min(df.index.min() for df in data.values()):%Y-%m-%d}")

    cfg = base
    if base.get("panel"):              # settings as they trade today (the app does the same with today's panel)
        cut = pd.Timestamp(today) - pd.Timedelta(days=59)
        recent = {s: df[df.index >= cut] for s, df in data.items()}
        raw = rs.raw_signals(recent, idx, float(base["cost_pct"]))
        cap = int(base["max_trades"]) if base.get("risk_enabled", True) else None
        res = rs.panel(raw, today=today, focus_n=int(base.get("focus_n") or 0), cap=cap,
                       fams=list(base.get("panel_fams") or []) or None, sides=list(base.get("panel_sides") or []) or None,
                       arm_z=float(base.get("arm_z", 0.0)))
        cfg = ag.merged({**base, **rs.live_overlay(base, res)})
        print("Panel overlay:", ", ".join(x.get("name", "?") for x in (cfg.get("race") or [])) or cfg.get("strategy"))

    mem = Chunked(store, dry)
    a = ag.engine_args(cfg)
    rows, corr = ag.replay(data, idx, a)
    eng = ln.eng_id(ag.learning_key(cfg, base))
    ln.tag_engine(rows, eng)
    merged, info = ln.remember_replay(mem, "sig", eng, rows, today=today)
    ln.remember_corr(mem, corr, today=today)
    ln.remember_day_stats(mem, ag.day_stats(data).to_dict("records"), today=today)
    print(f"Signals: {len(rows)} replayed over {info['fresh_days']} sessions; memory now holds {info['n']} "
          f"since {info['first_day']}")
    sa = ag.study_args(cfg)
    srows = ag.replay(data, idx, sa)[0]
    seng = ln.eng_id("study|" + ag.study_key(sa))
    ln.tag_engine(srows, seng)
    ln.remember_replay(mem, "study", seng, srows, today=today)
    print(f"Practice signals: {len(srows)} replayed")
    sc = ag.scorecard(rows, cfg, None, corr)
    if sc:
        print(f"Scorecard on this history: {sc['trades']} trades over {sc['days']} sessions, "
              f"{sc['system']['exp']:+.3f}R a trade with the agents")
        for k, v in sc["agents"].items():
            if v.get("score") is not None:
                print(f"  {k}: {v['score']} — {v['grade']}")
    print("Dry run: nothing written." if dry else f"Wrote {mem.wrote} memory rows.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ind.IndError as e:
        print(f"INDstocks error: {e}")
        sys.exit(1)
