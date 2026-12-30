"""
Order-book recorder — saves INDstocks market depth for the watchlist every few seconds during market hours, because
no free source keeps a history of it. Read only: quotes, never orders.

Each snapshot holds, per stock: last price, the day's cumulative volume, total pending buy / sell quantity and
5 price levels a side (price and quantity). At the end of the window the snapshots are turned into one row per stock
per minute (orderflow.minute_bars: price OHLC, signed volume, imbalance, order-flow imbalance, microprice tilt,
absorption, pulled depth) for the order-flow study.

Runs as a job of stocklab-market-hours.yml, next to the agent cycle, in the same two windows (it stops at
STOCKLAB_UNTIL, IST). Exits cleanly (code 0) outside market hours, on weekends and without a token.
Output (OUT_DIR, default orderbook-out/):
  raw/YYYY-MM-DD-HHMM.csv.gz      every snapshot of this window (kept as an Actions artifact for 90 days)
  minute/YYYY-MM-DD-HHMM.csv.gz   the minute rows (committed to the stocklab-orderbook branch by the workflow)
When INDstocks refuses the token mid-session (the daily token job made a new one, which ends the old one), the
recorder picks up the newly saved token and carries on instead of stopping.
Env: SUPABASE_URL / SUPABASE_KEY (token saved by the morning token job) or INDSTOCKS_TOKEN; STOCKLAB_UNTIL (HH:MM IST,
default 15:35); OB_EVERY seconds between snapshots (default 5); OUT_DIR.
"""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import cheetah_engine as ce  # noqa: E402
import indstocks as ind  # noqa: E402
import orderflow as of  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
OPEN, CLOSE = (9, 15), (15, 30)


def _env(k, d=None):
    v = os.environ.get(k)
    return v.strip() if v and v.strip() else d


_STORE = []


def _store():
    if not _STORE:
        st = None
        if _env("SUPABASE_URL") and _env("SUPABASE_KEY"):
            try:
                from store import Store
                st = Store(_env("SUPABASE_URL"), _env("SUPABASE_KEY"))
            except Exception as e:
                print(f"Store not reachable ({type(e).__name__})")
        _STORE.append(st)
    return _STORE[0]


def _mask(tok):
    if tok and os.environ.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{tok}")
    return tok


def token():
    return _mask(ind.token_from(_store(), {"INDSTOCKS_TOKEN": _env("INDSTOCKS_TOKEN")}))


def newer_token(refused):
    """A valid token other than the one INDstocks just refused: the one the token job saved most recently (the
    store first, since a pasted INDSTOCKS_TOKEN secret does not change during the day), else the secret. None if
    nothing new is there yet."""
    cands = []
    st = _store()
    if st is not None:
        try:
            cands.append((st.kv_get(ind.KV_KEY, None) or {}).get("token"))
        except Exception:
            pass
    cands.append(_env("INDSTOCKS_TOKEN"))
    for t in cands:
        if t and t != refused and ind.token_valid(t):
            return _mask(t)
    return None


TOKEN_WAIT_S = 10       # when INDstocks refuses the token, look for the new one this often…
TOKEN_TRIES = 18        # …for up to 3 minutes (the token job saves its new token within about a minute)


def record(cl, codes, end, every, get_new_token=newer_token, make_client=ind.Client, now_fn=None, sleep_fn=time.sleep,
           log=print):
    """Snapshot rows from now until `end`. When INDstocks refuses the token (the daily token job made a new one,
    which ends the old one), wait for the newly saved token, switch to it and carry on; stop only if none comes."""
    now_fn = now_fn or (lambda: datetime.now(IST))
    rows, fails, last_print = [], 0, 0.0
    while True:
        t0 = time.time()
        now = now_fn()
        if now >= end:
            break
        try:
            rows += snap_rows(cl, codes, now)
            fails = 0
        except ind.IndError as e:
            fails += 1
            log(f"{now:%H:%M:%S} quote failed: {str(e)[:120]}")
            if "refused the token" in str(e):
                new = None
                for _ in range(TOKEN_TRIES):
                    new = get_new_token(cl.token)
                    if new or now_fn() >= end:
                        break
                    sleep_fn(TOKEN_WAIT_S)
                if not new:
                    log("Stopping: INDstocks refused the token and no new token was saved.")
                    break
                cl = make_client(new)
                fails = 0
                log(f"{now_fn():%H:%M:%S} switched to the newly saved token; recording carries on.")
                continue
            if fails >= 30:
                log("Stopping: quotes kept failing.")
                break
        except Exception as e:
            fails += 1
            log(f"{now:%H:%M:%S} quote failed ({type(e).__name__})")
            if fails >= 30:
                break
        if time.time() - last_print > 900:
            log(f"{now:%H:%M} IST · {len(rows):,} snapshots so far")
            last_print = time.time()
        sleep_fn(max(0.0, every - (time.time() - t0)))
    return rows


def until(now):
    h, m = map(int, _env("STOCKLAB_UNTIL", "15:35").split(":"))
    end = now.replace(hour=h, minute=m, second=0, microsecond=0)
    close = now.replace(hour=CLOSE[0], minute=CLOSE[1], second=0, microsecond=0)
    return min(end, close)


def snap_rows(cl, codes, now):
    q = cl.depth(list(codes.values()))
    rows = []
    for sym, code in codes.items():
        r = of.parse_quote(code, q.get(code))
        if r:
            rows.append(dict(ts=now.replace(tzinfo=None).isoformat(timespec="seconds"), symbol=sym, **r))
    return rows


def main():
    now = datetime.now(IST)
    if now.weekday() >= 5:
        print("Weekend — nothing to record.")
        return 0
    end = until(now)
    start = now.replace(hour=OPEN[0], minute=OPEN[1], second=0, microsecond=0)
    if now >= end:
        print(f"Window already over ({end:%H:%M} IST) — nothing to record.")
        return 0
    tok = token()
    if not tok:
        print("No valid INDstocks token — nothing recorded (the morning token job saves one at about 07:00 IST).")
        return 0
    cl = ind.Client(tok)
    codes = ind.nse_codes(cl.instruments("equity"), list(ce.WATCHLIST))
    if not codes:
        print("Could not map the watchlist to INDstocks codes — nothing recorded.")
        return 0
    every = max(2.0, float(_env("OB_EVERY", "5")))
    out = _env("OUT_DIR", "orderbook-out")
    os.makedirs(f"{out}/raw", exist_ok=True)
    os.makedirs(f"{out}/minute", exist_ok=True)
    while datetime.now(IST) < start:
        time.sleep(min(30, (start - datetime.now(IST)).total_seconds() + 1))
    tag = f"{datetime.now(IST):%Y-%m-%d-%H%M}"
    print(f"Recording {len(codes)} stocks every {every:g}s until {end:%H:%M} IST.", flush=True)
    rows = record(cl, codes, end, every, log=lambda m: print(m, flush=True))
    if not rows:
        print("No snapshots taken.")
        return 0
    S = pd.DataFrame(rows)[of.SNAP_COLS]
    S.to_csv(f"{out}/raw/{tag}.csv.gz", index=False)
    M = of.minute_bars(S)
    M.to_csv(f"{out}/minute/{tag}.csv.gz", index=False)
    print(f"Saved {len(S):,} snapshots and {len(M):,} minute rows for {S.symbol.nunique()} stocks ({tag}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
