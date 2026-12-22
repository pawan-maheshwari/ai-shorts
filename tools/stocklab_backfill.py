"""
Backfill Stock Lab's learning memory with a year of INDstocks (INDmoney) history.

The app replays only the last ~59 sessions each day and remembers finished sessions in the database (memory kinds
'sig', 'study', 'corr', 'dstat'), so the agents' history grows one day at a time. This fills that memory back as
far as STOCKLAB_BACKFILL_DAYS calendar days (default 365) in one go, with the same replay the app runs:
  • 5-minute bars from INDstocks for the live watchlist (Yahoo only for a stock INDstocks misses);
  • Nifty from Yahoo where it has 5-minute bars, before that NIFTYBEES scaled to the day's Nifty close;
  • exactly the settings and engine ids the app recorded for its own replay (kv 'learning_engines': the live,
    reviewer-approved settings with that day's panel overlay), so the Coach, the agent scores, the learning loop and the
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
from store import Store  # noqa: E402
from stocklab_export import ind_token, _env  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
CHUNK = 400


class Chunked:
    """Store wrapper that writes memory in chunks (one request per CHUNK rows) and can be made read-only."""
    def __init__(self, store, dry):
        self.s, self.dry, self.wrote, self.failed = store, dry, 0, 0

    def memory_upsert(self, kind, eng, rows):
        if self.dry:
            return True
        ok = True
        for i in range(0, len(rows), CHUNK):
            part = rows[i:i + CHUNK]
            if self.s.memory_upsert(kind, eng, part):
                self.wrote += len(part)
            else:
                self.failed += len(part)
                ok = False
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
    le = store.kv_get("learning_engines", None) or {}
    if not (le.get("sig") and le.get("study") and le.get("cfg")):
        print("The app has not recorded its engine ids yet — open Stock Lab once after this change, then re-run.")
        return 1
    cfg = ag.merged(le["cfg"])            # exactly the settings (and today's panel overlay) the app replays with
    eng, seng = le["sig"], le["study"]
    print(f"Engine ids from the app ({le.get('day')}): signals {eng}, practice {seng}")

    tok = ind_token()
    if not tok:
        print("No INDstocks token — the backfill needs INDstocks history.")
        return 1
    today = f"{datetime.now(IST):%Y-%m-%d}"
    syms = sorted({str(x).strip().upper() for x in cfg["watchlist"] if str(x).strip()})
    got = ind.intraday(tok, list(dict.fromkeys(syms + [ind.NIFTY_PROXY])), days=days)
    proxy = got.get(ind.NIFTY_PROXY)
    if days > 59 and (proxy is None or not len(proxy)):
        print(f"No {ind.NIFTY_PROXY} bars from INDstocks, so Nifty can't be rebuilt before Yahoo's last ~59 sessions "
              "— stopping rather than writing a year of signals with no market data.")
        return 1
    data = {s: df for s, df in got.items() if s in syms}
    missing = [s for s in syms if s not in data]
    if missing:
        data.update(ce.yahoo_intraday(missing, 59))
    idx = index_for(data, days, proxy)
    n_days = len({d for df in data.values() for d in df.index.date})
    print(f"Bars: {len(data)} of {len(syms)} stocks ({len(missing)} from Yahoo), {n_days} sessions since "
          f"{min(df.index.min() for df in data.values()):%Y-%m-%d}")

    mem = Chunked(store, dry)
    a = ag.engine_args(cfg)
    rows, corr = ag.replay(data, idx, a)
    srcs = {s: getattr(df, "attrs", {}).get("source", "yahoo") for s, df in data.items()}
    for r in rows:
        r["features"] = dict(r["features"], _src=srcs.get(r["symbol"]))
    ln.tag_engine(rows, eng)
    merged, info = ln.remember_replay(mem, "sig", eng, rows, today=today)
    ln.remember_corr(mem, corr, today=today)
    ln.remember_day_stats(mem, ag.day_stats(data).to_dict("records"), today=today)
    print(f"Signals: {len(rows)} replayed over {info['fresh_days']} sessions; memory "
          f"{'would hold' if dry else 'now holds'} {info['n']} since {info['first_day']}")
    sa = ag.study_args(cfg)
    srows = ag.replay(data, idx, sa)[0]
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
    if dry:
        print("Dry run: nothing written.")
        return 0
    print(f"Wrote {mem.wrote} memory rows" + (f"; {mem.failed} rows FAILED to save" if mem.failed else "") + ".")
    return 1 if mem.failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ind.IndError as e:
        print(f"INDstocks error: {e}")
        sys.exit(1)
