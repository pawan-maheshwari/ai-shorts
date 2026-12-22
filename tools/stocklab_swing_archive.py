"""
Download NSE's public end-of-day stock files for the Stock Lab swing study (Intraday / Swing switch).

Research only: nothing in the app or its database is read or changed. Writes ./swing/ (the workflow publishes it to
the `stocklab-swing` branch):

  daily.csv     one row per stock per trading day from NSE's full bhavcopy (sec_bhavdata_full): open, high, low,
                close, previous close (NSE adjusts it on ex-dates, so splits and bonuses can be undone), traded
                quantity, delivery %. EQ series, Nifty 200 members (today's list; the study says so).
  nifty.csv     Nifty 50 close per day (ind_close_all) for the market filter.
  results.csv   board meetings with financial results per stock (nseindia.com API; may be refused from cloud servers).
  universe.txt  the symbols used and where the list came from.
  REPORT.txt    which days and files came through.

  • STOCKLAB_SWING_DAYS   calendar days back from today (default 1160 ≈ 3.2 years: 210 sessions to warm up the 200-day
                          average plus about two years of tested trades)
"""
import io
import os
import sys
import time
from datetime import date, timedelta

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from stocklab_nse_archive import ARCH, UA, fetch, results_dates, url_delivery, url_indices  # noqa: E402

OUT = "swing"
LIST_URLS = (f"{ARCH}/content/indices/ind_nifty200list.csv",
             "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv")


def nifty200(s):
    for u in LIST_URLS:
        b = fetch(s, u)
        if not b:
            continue
        try:
            df = pd.read_csv(io.BytesIO(b))
            df.columns = [c.strip() for c in df.columns]
            syms = sorted(df["Symbol"].astype(str).str.strip().unique())
            if len(syms) >= 150:
                return syms, u
        except Exception:
            continue
    return None, None


def parse_bhav(raw, d):
    df = pd.read_csv(io.BytesIO(raw))
    df.columns = [c.strip() for c in df.columns]
    for c in ("SYMBOL", "SERIES"):
        df[c] = df[c].astype(str).str.strip()
    df = df[df.SERIES == "EQ"]
    num = lambda c: pd.to_numeric(df[c].astype(str).str.strip(), errors="coerce")   # noqa: E731
    if "DATE1" in df and len(df):                  # NSE republishes the last session's file on holidays: skip those
        fd = pd.to_datetime(df.DATE1.astype(str).str.strip().iloc[0], errors="coerce", dayfirst=True)
        if pd.notna(fd) and fd.date() != d:
            return None
    out = pd.DataFrame(dict(date=d.isoformat(), symbol=df.SYMBOL, open=num("OPEN_PRICE"), high=num("HIGH_PRICE"),
                            low=num("LOW_PRICE"), close=num("CLOSE_PRICE"), prev_close=num("PREV_CLOSE"),
                            volume=num("TTL_TRD_QNTY"), turnover_lacs=num("TURNOVER_LACS"),
                            deliv_per=num("DELIV_PER")))
    return out


def main():
    days = int(os.environ.get("STOCKLAB_SWING_DAYS") or 1160)
    os.makedirs(OUT, exist_ok=True)
    s = requests.Session()
    s.headers.update(UA)
    syms, src = nifty200(s)
    frames, nifty = [], []
    d, end = date.today() - timedelta(days=days), date.today()
    tried = got = 0
    while d <= end:
        if d.weekday() < 5:
            tried += 1
            b = fetch(s, url_delivery(d))
            if b:
                try:
                    fr = parse_bhav(b, d)
                    if fr is not None:
                        frames.append(fr)
                        got += 1
                except Exception as e:
                    print(f"bhav {d}: could not parse ({type(e).__name__}: {e})")
            bi = fetch(s, url_indices(d))
            if bi:
                try:
                    di = pd.read_csv(io.BytesIO(bi))
                    di.columns = [c.strip() for c in di.columns]
                    row = di[di["Index Name"].astype(str).str.strip().str.upper() == "NIFTY 50"]
                    if len(row):
                        r = row.iloc[0]
                        nifty.append(dict(date=d.isoformat(), open=r.get("Open Index Value"),
                                          high=r.get("High Index Value"), low=r.get("Low Index Value"),
                                          close=r["Closing Index Value"]))
                except Exception as e:
                    print(f"index {d}: could not parse ({type(e).__name__}: {e})")
            time.sleep(0.2)
        d += timedelta(days=1)
    if not frames:
        print("No bhavcopy came through — nsearchives.nseindia.com may refuse this server.")
        return 1
    allx = pd.concat(frames, ignore_index=True)
    if not syms:                       # fallback: the 200 most traded EQ stocks over the last 60 sessions
        last = sorted(allx.date.unique())[-60:]
        tv = allx[allx.date.isin(last)].groupby("symbol").turnover_lacs.median().sort_values(ascending=False)
        syms, src = sorted(tv.head(200).index), "top 200 by median traded value, last 60 sessions (list unavailable)"
    daily = allx[allx.symbol.isin(syms)].sort_values(["symbol", "date"])
    daily.to_csv(f"{OUT}/daily.csv", index=False)
    pd.DataFrame(nifty).to_csv(f"{OUT}/nifty.csv", index=False)
    res, note = results_dates(syms, days)
    pd.DataFrame(res, columns=["symbol", "date", "results", "purpose"]).to_csv(f"{OUT}/results.csv", index=False)
    open(f"{OUT}/universe.txt", "w").write(f"source: {src}\n" + "\n".join(syms) + "\n")
    rep = [f"weekdays tried={tried} bhavcopy days={got} symbols={len(syms)} ({src})",
           f"daily rows={len(daily)} nifty days={len(nifty)}", f"results: {note}"]
    open(f"{OUT}/REPORT.txt", "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
