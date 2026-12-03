"""Morning INDstocks token: make (or take) today's access token, check it with live data, store it for Stock Lab.

Run by .github/workflows/stocklab-indstocks-token.yml, started after 07:00 IST (tokens expire at 07:00 IST daily).
  • GitHub secrets INDSTOCKS_CLIENT_ID + INDSTOCKS_MPIN + INDSTOCKS_TOTP_SECRET → a new token via TOTP, every day.
  • Or INDSTOCKS_TOKEN → a token pasted by hand (valid until the next 07:00 IST).
The token goes to Supabase kv 'indstocks_token' and is masked in the log; it is never printed.
Exits 0 with a note when no credentials are set, 1 when the token cannot be made or does not work.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "stock-lab"))

import indstocks as ind  # noqa: E402
from store import Store  # noqa: E402

CHECK = ["RELIANCE", "HDFCBANK", "INFY"]


def env(k):
    v = os.environ.get(k)
    return v.strip() if v and v.strip() else None


def main():
    cid, mpin, seed, pasted = env("INDSTOCKS_CLIENT_ID"), env("INDSTOCKS_MPIN"), env("INDSTOCKS_TOTP_SECRET"), env("INDSTOCKS_TOKEN")
    if cid and mpin and seed:
        tok, how = ind.generate_token(cid, mpin, ind.totp(seed)), "generated with TOTP"
    elif pasted:
        tok, how = pasted, "pasted token"
    else:
        print("No INDstocks credentials set (INDSTOCKS_CLIENT_ID + INDSTOCKS_MPIN + INDSTOCKS_TOTP_SECRET, or "
              "INDSTOCKS_TOKEN) — Stock Lab keeps using Yahoo.")
        return 0
    print(f"::add-mask::{tok}")
    exp = ind.token_exp(tok)
    ist = timezone(timedelta(hours=5, minutes=30))
    print(f"Token: {how}, expires {exp.astimezone(ist):%d %b %H:%M IST}" if exp else f"Token: {how}, expiry unreadable")
    if not ind.token_valid(tok):
        print("This token has already expired (07:00 IST) — generate a new one.")
        return 1

    cl = ind.Client(tok)
    codes = ind.nse_codes(cl.instruments("equity"), CHECK)
    print("Instrument codes:", codes or "none found")
    if not codes:
        return 1
    px = cl.ltp(list(codes.values()))
    print("Live prices:", {s: px.get(c) for s, c in codes.items()})
    now = datetime.now(ist)
    bars = cl.candles([codes[CHECK[0]]], "5minute", now - timedelta(days=5), now).get(codes[CHECK[0]])
    if bars is not None and len(bars):
        print(f"{CHECK[0]} 5-min bars, last 5 days: {len(bars)} · first {bars.index[0]} · last {bars.index[-1]} · "
              f"09:15 bar volume {bars[bars.index.time == datetime.strptime('09:15', '%H:%M').time()].Volume.head(1).tolist()}")
    else:
        print(f"{CHECK[0]}: no 5-min bars returned for the last 5 days")

    url, key = env("SUPABASE_URL"), env("SUPABASE_KEY")
    if url and key:
        ok = Store(url, key).kv_set(ind.KV_KEY, dict(token=tok, exp=exp.isoformat() if exp else None,
                                                     ts=datetime.now(timezone.utc).isoformat(), how=how))
        print("Saved for Stock Lab (kv indstocks_token)." if ok else "Could not save the token to the database.")
        return 0 if ok else 1
    print("SUPABASE_URL / SUPABASE_KEY not set — token checked but not saved.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ind.IndError as e:
        print(f"INDstocks: {e}")
        sys.exit(1)
