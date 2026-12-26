"""
Collect NSE's public Nifty option closes for the Stock Lab options lab (research only; Dec 2026).

Reads the F&O bhavcopy (UDiFF format, published by NSE from 8 Jul 2024) for every weekday since STOCKLAB_OPT_FROM
and keeps NIFTY index options (FinInstrmTp IDO) of the two nearest expiries with strikes within ±7% of the
underlying. Also saves the Nifty 200 list with each stock's industry (for the conflicts check's sector view).
Nothing in the app or its database is read or changed. Writes ./research/ (the workflow publishes it to the
stocklab-research branch):

  options.csv.gz   date, expiry, strike, type (CE/PE), close, settle, oi, under (Nifty)
  sectors.csv      symbol, industry (NSE ind_nifty200list.csv)
  REPORT.txt       which days came through

  • STOCKLAB_OPT_FROM   first day, YYYY-MM-DD (default 2024-07-08, the first UDiFF file)
"""
import io
import os
import sys
import time
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests

OUT = "research"
ARCH = "https://nsearchives.nseindia.com"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept": "*/*"}
BAND = 0.07


def url_fo(d):
    return f"{ARCH}/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"


def fetch(s, url, tries=3):
    for k in range(tries):
        try:
            r = s.get(url, timeout=30)
            if r.status_code == 200 and r.content:
                return r.content
            if r.status_code == 404:
                return None
        except requests.RequestException:
            pass
        time.sleep(1.5 * (k + 1))
    return None


def parse(raw, d):
    """Nifty option rows of one bhavcopy file (two nearest expiries, strikes within ±BAND of the underlying)."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        df = pd.read_csv(z.open(z.namelist()[0]))
    df.columns = [c.strip() for c in df.columns]
    df = df[(df.TckrSymb.astype(str).str.strip() == "NIFTY") & (df.FinInstrmTp.astype(str).str.strip() == "IDO")]
    if df.empty:
        return []
    df = df.assign(expiry=pd.to_datetime(df.XpryDt), under=pd.to_numeric(df.UndrlygPric, errors="coerce"))
    exps = sorted(df.expiry.unique())[:2]
    u = float(df.under.median())
    df = df[df.expiry.isin(exps) & (df.StrkPric.astype(float).sub(u).abs() <= BAND * u)]
    return [dict(date=d.isoformat(), expiry=pd.Timestamp(r.expiry).date().isoformat(), strike=float(r.StrkPric),
                 type=str(r.OptnTp).strip(), close=float(r.ClsPric), settle=float(r.SttlmPric),
                 oi=float(r.OpnIntrst), under=float(r.under)) for r in df.itertuples()]


def sectors(s):
    b = fetch(s, f"{ARCH}/content/indices/ind_nifty200list.csv")
    if not b:
        return pd.DataFrame(columns=["symbol", "industry"])
    df = pd.read_csv(io.BytesIO(b))
    df.columns = [c.strip() for c in df.columns]
    return pd.DataFrame(dict(symbol=df.Symbol.astype(str).str.strip(), industry=df.Industry.astype(str).str.strip()))


def main():
    start = date.fromisoformat(os.environ.get("STOCKLAB_OPT_FROM") or "2024-07-08")
    os.makedirs(OUT, exist_ok=True)
    s = requests.Session()
    s.headers.update(UA)
    rows, days, tried, bad = [], 0, 0, 0
    d = start
    while d <= date.today():
        if d.weekday() < 5:
            tried += 1
            b = fetch(s, url_fo(d))
            if b is not None:
                try:
                    got = parse(b, d)
                    rows += got
                    days += bool(got)
                except Exception as e:
                    bad += 1
                    print(f"{d}: could not parse ({type(e).__name__}: {e})")
            time.sleep(0.2)
        d += timedelta(days=1)
    df = pd.DataFrame(rows)
    df.to_csv(f"{OUT}/options.csv.gz", index=False, compression="gzip")
    sec = sectors(s)
    sec.to_csv(f"{OUT}/sectors.csv", index=False)
    rep = [f"weekdays tried={tried} option days={days} rows={len(df)} unparsed={bad}",
           f"first={df.date.min() if len(df) else '-'} last={df.date.max() if len(df) else '-'}",
           f"expiries={df.expiry.nunique() if len(df) else 0} sectors={len(sec)}"]
    open(f"{OUT}/REPORT.txt", "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))
    if not days:
        print("No bhavcopy came through — nsearchives.nseindia.com may refuse this server.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
