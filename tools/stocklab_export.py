"""
Export Stock Lab's raw market data for offline study.

Downloads 5-minute bars for the watchlist (plus Nifty and VIX) and the full table of candidate signals every
specialist family can generate (research.raw_signals), and writes them to ./study/. The workflow publishes that
folder to the `stocklab-study` branch. Nothing in the app or database is changed.

Source: INDstocks (INDmoney) when a token can be had, else Yahoo (which keeps only ~59 sessions).
  • STOCKLAB_EXPORT_DAYS  calendar days of history (default 59; INDstocks serves years, Yahoo at most 59)
  • Token: INDSTOCKS_CLIENT_ID + INDSTOCKS_MPIN + INDSTOCKS_TOTP_SECRET → a fresh one, else INDSTOCKS_TOKEN, else
    the one the morning job saved in Supabase (SUPABASE_URL + SUPABASE_KEY, read only). It is masked, never printed.
  • Nifty 5-minute bars: Yahoo where it has them (last ~59 sessions); before that, NIFTYBEES 5-minute bars from
    INDstocks scaled to each day's Nifty close (an ETF that tracks the index; good for intraday % moves).
"""
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import agents as ag  # noqa: E402
import cheetah_engine as ce  # noqa: E402
import research as rs  # noqa: E402

OUT = "study"


PROXY = "NIFTYBEES"


def _env(k):
    v = os.environ.get(k)
    return v.strip() if v and v.strip() else None


def ind_token():
    """An INDstocks token, or None. Never printed (masked in the Actions log)."""
    import indstocks as ind
    tok = None
    try:
        if _env("INDSTOCKS_CLIENT_ID") and _env("INDSTOCKS_MPIN") and _env("INDSTOCKS_TOTP_SECRET"):
            tok = ind.generate_token(_env("INDSTOCKS_CLIENT_ID"), _env("INDSTOCKS_MPIN"),
                                     ind.totp(_env("INDSTOCKS_TOTP_SECRET")))
    except Exception as e:
        print(f"INDstocks token could not be made: {type(e).__name__}")
    if not tok:
        store = None
        if _env("SUPABASE_URL") and _env("SUPABASE_KEY"):
            from store import Store
            store = Store(_env("SUPABASE_URL"), _env("SUPABASE_KEY"))
        tok = ind.token_from(store, {"INDSTOCKS_TOKEN": _env("INDSTOCKS_TOKEN")})
    if tok:
        print(f"::add-mask::{tok}")
        if not ind.token_valid(tok):
            return None
    return tok


def nifty_intraday(yahoo_bars, proxy, daily):
    """Real Nifty 5-min bars where Yahoo has them; before that the proxy ETF scaled to each day's Nifty close."""
    parts = []
    have = set(yahoo_bars.index.date) if yahoo_bars is not None and len(yahoo_bars) else set()
    if proxy is not None and len(proxy) and daily is not None and len(daily):
        close = pd.Series(daily.values, index=pd.to_datetime(daily.index).date)
        for d, g in proxy.groupby(proxy.index.date):
            if d in have or d not in close.index or not g.Close.iloc[-1]:
                continue
            k = float(close[d]) / float(g.Close.iloc[-1])
            parts.append(g[["Open", "High", "Low", "Close"]] * k)
    if have:
        parts.append(yahoo_bars[["Open", "High", "Low", "Close"]])
    if not parts:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    out = pd.concat(parts).sort_index()
    out["Volume"] = 0.0
    return out[~out.index.duplicated(keep="last")]


def main():
    os.makedirs(OUT, exist_ok=True)
    syms = sorted({s.strip().upper() for s in ag.DEFAULT_CONFIG["watchlist"] if s.strip()})
    extra = [s for s in rs.FOCUS_TOP if s not in syms]
    syms += extra
    days = int(_env("STOCKLAB_EXPORT_DAYS") or 59)
    tok, source, proxy = ind_token(), "yahoo", None
    data = {}
    if tok:
        import indstocks as ind
        try:
            got = ind.intraday(tok, syms + [PROXY], days=days)
            proxy = got.pop(PROXY, None)
            data, source = got, "indstocks"
        except Exception as e:
            print(f"INDstocks bars failed ({type(e).__name__}: {str(e)[:120]}) — using Yahoo")
    missing = [s for s in syms if s not in data]
    if missing:
        data.update(ce.yahoo_intraday(missing, min(days, 59)))
    print(f"bars for {len(data)} of {len(syms)} symbols from {source} ({len(missing)} filled from Yahoo), "
          f"{days} calendar days")
    frames = []
    for s, df in data.items():
        d = df.copy()
        d["symbol"] = s
        frames.append(d)
    bars = pd.concat(frames).reset_index().rename(columns={"index": "ts"})
    bars.to_csv(f"{OUT}/bars.csv.gz", index=False)
    idx = ag.fetch_index(False, data)
    if days > 59:                       # the index history must cover the same sessions as the bars
        import yfinance as yf
        d = yf.download(["^NSEI", "^INDIAVIX"], period=f"{days // 365 + 1}y", interval="1d", progress=False,
                        auto_adjust=True)["Close"]
        d.index = pd.to_datetime(d.index).tz_localize(None)
        idx["daily"], idx["vix"] = d["^NSEI"].dropna(), d["^INDIAVIX"].dropna()
        idx["intraday"] = nifty_intraday(idx.get("intraday"), proxy, idx["daily"])
    for k in ("intraday", "daily", "vix"):
        v = idx.get(k)
        if v is not None and len(v):
            (v.to_frame(k) if isinstance(v, pd.Series) else v).to_csv(f"{OUT}/index_{k}.csv")
    raw = rs.raw_signals(data, idx, float(ag.DEFAULT_CONFIG["cost_pct"]))
    raw.to_csv(f"{OUT}/raw_signals.csv.gz", index=False)
    print(f"raw signals: {len(raw):,} rows, {raw.day.nunique()} sessions")
    with open(f"{OUT}/README.txt", "w") as f:
        f.write(f"symbols={len(data)} sessions={raw.day.nunique()} raw_rows={len(raw)} cost_pct={ag.DEFAULT_CONFIG['cost_pct']} "
                f"source={source} days={days} nifty_proxy_before_yahoo={proxy is not None}\n")


if __name__ == "__main__":
    main()
