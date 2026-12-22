"""
Download a year of NSE's public end-of-day archive files for Stock Lab research (desk redesign, phase 2).

Research only: nothing in the app or its database is read or changed. Writes ./nse/ (the workflow publishes it to
the `stocklab-nse` branch) with one row per stock or participant per trading day:

  fo_oi.csv        F&O bhavcopy (UDiFF): stock futures open interest and its change, summed over expiries; option
                   call and put open interest — positioning
  delivery.csv     security-wise delivery: % of traded shares taken for delivery — conviction behind the volume
  participant.csv  participant-wise open interest: FII / DII / Client / Pro long and short in index and stock
                   futures and options — who is positioned which way
  indices.csv      closing value and % change of every NSE index, sector indices included
  results.csv      board-meeting dates with financial results per watchlist stock (nseindia.com API; may be refused
                   from cloud servers — the file then says so)
  REPORT.txt       which days and files came through

Every file is published by NSE after the close, so a study may use a day's row only from the next session on.
  • STOCKLAB_NSE_DAYS   calendar days back from today (default 370)
"""
import io
import os
import sys
import time
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import cheetah_engine as ce  # noqa: E402

OUT = "nse"
ARCH = "https://nsearchives.nseindia.com"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept": "*/*"}


def url_fo(d):
    return f"{ARCH}/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"


def url_delivery(d):
    return f"{ARCH}/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"


def url_participant(d):
    return f"{ARCH}/content/nsccl/fao_participant_oi_{d:%d%m%Y}.csv"


def url_indices(d):
    return f"{ARCH}/content/indices/ind_close_all_{d:%d%m%Y}.csv"


def fetch(s, url, tries=3):
    """Bytes of an archive file, or None (404 = no file that day, e.g. a holiday)."""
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


def parse_fo(raw, d, syms):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        df = pd.read_csv(z.open(z.namelist()[0]))
    df.columns = [c.strip() for c in df.columns]
    df = df[df.TckrSymb.isin(syms)]
    out = []
    for s, g in df.groupby("TckrSymb"):
        fut = g[g.FinInstrmTp == "STF"]
        opt = g[g.FinInstrmTp == "STO"]
        near = fut.sort_values("XpryDt").head(1)
        out.append(dict(date=d.isoformat(), symbol=s, fut_oi=float(fut.OpnIntrst.sum()),
                        fut_oi_chg=float(fut.ChngInOpnIntrst.sum()),
                        fut_close=float(near.ClsPric.iloc[0]) if len(near) else None,
                        fut_prev=float(near.PrvsClsgPric.iloc[0]) if len(near) and "PrvsClsgPric" in near else None,
                        ce_oi=float(opt[opt.OptnTp == "CE"].OpnIntrst.sum()),
                        pe_oi=float(opt[opt.OptnTp == "PE"].OpnIntrst.sum()),
                        ce_oi_chg=float(opt[opt.OptnTp == "CE"].ChngInOpnIntrst.sum()),
                        pe_oi_chg=float(opt[opt.OptnTp == "PE"].ChngInOpnIntrst.sum())))
    return out


def parse_delivery(raw, d, syms):
    df = pd.read_csv(io.BytesIO(raw))
    df.columns = [c.strip() for c in df.columns]
    for c in ("SYMBOL", "SERIES"):
        df[c] = df[c].astype(str).str.strip()
    df = df[(df.SERIES == "EQ") & df.SYMBOL.isin(syms)]
    num = lambda x: pd.to_numeric(str(x).strip(), errors="coerce")   # noqa: E731
    return [dict(date=d.isoformat(), symbol=r.SYMBOL, close=num(r.CLOSE_PRICE), prev_close=num(r.PREV_CLOSE),
                 traded=num(r.TTL_TRD_QNTY), deliv_qty=num(r.DELIV_QTY), deliv_per=num(r.DELIV_PER))
            for r in df.itertuples()]


def parse_participant(raw, d):
    txt = raw.decode("utf-8", "ignore").splitlines()
    head = next(i for i, ln in enumerate(txt) if ln.lower().startswith("client type"))
    df = pd.read_csv(io.StringIO("\n".join(txt[head:])))
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    df = df.rename(columns={"client_type": "participant"})
    df["participant"] = df.participant.astype(str).str.strip()
    df.insert(0, "date", d.isoformat())
    return df.to_dict("records")


def parse_indices(raw, d):
    df = pd.read_csv(io.BytesIO(raw))
    df.columns = [c.strip() for c in df.columns]
    return [dict(date=d.isoformat(), index=str(r["Index Name"]).strip(), close=r["Closing Index Value"],
                 chg_pct=r["Change(%)"]) for _, r in df.iterrows()]


def results_dates(syms, days):
    """Board meetings with financial results, from nseindia.com (needs its cookie; often refused from cloud IPs)."""
    s = requests.Session()
    s.headers.update(dict(UA, Accept="application/json, text/plain, */*", Referer="https://www.nseindia.com/"))
    try:
        s.get("https://www.nseindia.com/", timeout=15)
    except requests.RequestException:
        return [], "nseindia.com home page unreachable"
    to, frm = date.today() + timedelta(days=30), date.today() - timedelta(days=days)
    rows, fails = [], 0
    for sym in syms:
        try:
            r = s.get("https://www.nseindia.com/api/corporate-board-meetings",
                      params={"index": "equities", "symbol": sym, "from_date": f"{frm:%d-%m-%Y}", "to_date": f"{to:%d-%m-%Y}"},
                      timeout=20)
            j = r.json() if r.status_code == 200 else None
        except Exception:
            j = None
        if j is None:
            fails += 1
            if fails >= 4 and not rows:
                return [], "nseindia.com board-meetings API refused this server"
            continue
        for x in (j if isinstance(j, list) else j.get("data", [])):
            purpose = " ".join(str(x.get(k) or "") for k in ("bm_purpose", "bm_desc", "purpose"))
            try:
                d = pd.to_datetime(x.get("bm_date") or x.get("meetingdate"), dayfirst=True).date()
            except Exception:
                continue
            rows.append(dict(symbol=sym, date=d.isoformat(), results="result" in purpose.lower(), purpose=purpose[:160]))
        time.sleep(0.6)
    return rows, f"ok ({len(rows)} meetings, {fails} stocks refused)"


def main():
    days = int(os.environ.get("STOCKLAB_NSE_DAYS") or 370)
    syms = sorted(set(ce.WATCHLIST))
    os.makedirs(OUT, exist_ok=True)
    s = requests.Session()
    s.headers.update(UA)
    got = {k: [] for k in ("fo", "delivery", "participant", "indices")}
    seen = {k: 0 for k in got}
    d, end = date.today() - timedelta(days=days), date.today()
    n_days = 0
    while d <= end:
        if d.weekday() < 5:
            n_days += 1
            for k, url, parse in (("fo", url_fo(d), lambda b: parse_fo(b, d, syms)),
                                  ("delivery", url_delivery(d), lambda b: parse_delivery(b, d, syms)),
                                  ("participant", url_participant(d), lambda b: parse_participant(b, d)),
                                  ("indices", url_indices(d), lambda b: parse_indices(b, d))):
                b = fetch(s, url)
                if b is None:
                    continue
                try:
                    got[k] += parse(b)
                    seen[k] += 1
                except Exception as e:
                    print(f"{k} {d}: could not parse ({type(e).__name__}: {e})")
            time.sleep(0.25)
        d += timedelta(days=1)
    names = dict(fo="fo_oi", delivery="delivery", participant="participant", indices="indices")
    for k, rows in got.items():
        pd.DataFrame(rows).to_csv(f"{OUT}/{names[k]}.csv", index=False)
    res, res_note = results_dates(syms, days)
    pd.DataFrame(res, columns=["symbol", "date", "results", "purpose"]).to_csv(f"{OUT}/results.csv", index=False)
    rep = [f"weekdays tried={n_days} symbols={len(syms)}"] + [f"{names[k]}: {seen[k]} days, {len(got[k])} rows" for k in got]
    rep.append(f"results: {res_note}")
    open(f"{OUT}/REPORT.txt", "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))
    if not any(seen.values()):
        print("No NSE archive file came through — nsearchives.nseindia.com may refuse this server.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
