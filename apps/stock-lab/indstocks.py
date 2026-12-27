"""
INDstocks (INDmoney) market data — real-time quotes and 1/5-minute candles for NSE stocks, read only.

Why: Yahoo's 5-minute bars arrive minutes late, report no volume for the 09:15 bar and keep only ~60 sessions.
INDstocks serves live quotes and 10+ years of minute candles. This module only READS market data; it never places
orders (order calls also need a whitelisted static IP, which Streamlit and GitHub runners do not have).

Access token
  • Tokens expire at 07:00 IST every day. tools/stocklab_indstocks_token.py (workflow stocklab-indstocks-token.yml,
    started each morning) makes a fresh one from GitHub secrets INDSTOCKS_CLIENT_ID + INDSTOCKS_MPIN +
    INDSTOCKS_TOTP_SECRET — or takes a pasted INDSTOCKS_TOKEN — checks it with a live quote and stores it in the
    Supabase kv 'indstocks_token'. The app and the jobs read it from there (or from INDSTOCKS_TOKEN directly).
  • The token is a credential: never log it, print it or write it to the repo.

Docs: https://api-docs.indstocks.com (MarketQuote, historicalData, instruments, Users).
Limits: data and quote APIs 5 requests/second and 100,000/day; historical 1-30 minute candles max 7 days a call,
at most 5 scrip codes a call.
"""
import base64
import hashlib
import hmac
import io
import json
import struct
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests

BASE = "https://api.indstocks.com"
TOKEN_URL = "https://api.indmoney.com/generate/token"
KV_KEY = "indstocks_token"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_DAYS = {"1minute": 7, "2minute": 7, "3minute": 7, "4minute": 7, "5minute": 7, "10minute": 7, "15minute": 7,
            "30minute": 7, "60minute": 15, "120minute": 15, "180minute": 15, "240minute": 15, "1day": 365}
GAP = 0.22            # seconds between calls: stays under 5 requests a second
TIMEOUT = 20


class IndError(RuntimeError):
    pass


# ---------------------------------------------------------------------------- token
def totp(secret_b32, t=None, digits=6, step=30):
    """RFC 6238 time-based code from the authenticator secret shown when TOTP is set up."""
    key = base64.b32decode(secret_b32.replace(" ", "").upper() + "=" * (-len(secret_b32.replace(" ", "")) % 8))
    ctr = int((time.time() if t is None else t) // step)
    h = hmac.new(key, struct.pack(">Q", ctr), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def token_exp(token):
    """Expiry (aware UTC datetime) read from the token's own payload, or None if it cannot be read."""
    try:
        p = token.split(".")[1]
        exp = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["exp"]
        return datetime.fromtimestamp(int(exp), timezone.utc)
    except Exception:
        return None


def token_valid(token, now=None, margin_min=5):
    exp = token_exp(token) if token else None
    now = now or datetime.now(timezone.utc)
    return bool(exp and exp - timedelta(minutes=margin_min) > now)


def generate_token(client_id, mpin, totp_code, session=None):
    """POST /generate/token → the access token (field 'token'). One token per 60 s; 5 wrong codes lock out 15 min."""
    s = session or requests
    r = s.post(TOKEN_URL, headers={"x-api-key": client_id, "Content-Type": "application/json"},
               json={"mpin": str(mpin), "totp": str(totp_code)}, timeout=TIMEOUT)
    try:
        js = r.json()
    except Exception:
        js = {}
    tok = js.get("token") or (js.get("data") or {}).get("token") if isinstance(js, dict) else None
    if r.status_code != 200 or not tok:
        msg = (js.get("message") or js.get("error") or "") if isinstance(js, dict) else ""
        raise IndError(f"token generation failed (HTTP {r.status_code}){': ' + str(msg)[:160] if msg else ''}")
    return tok


def token_from(store=None, env=None):
    """A usable token: INDSTOCKS_TOKEN from the environment / secrets dict first, else the one the morning job
    saved in the store. None when neither is valid (callers fall back to Yahoo)."""
    t = (env or {}).get("INDSTOCKS_TOKEN")
    if t and token_valid(t):
        return t
    if store is not None:
        try:
            v = store.kv_get(KV_KEY, None) or {}
            if v.get("token") and token_valid(v["token"]):
                return v["token"]
        except Exception:
            pass
    return None


# ---------------------------------------------------------------------------- HTTP
class Client:
    def __init__(self, token, session=None):
        if not token:
            raise IndError("no INDstocks token")
        self.token = token
        self.s = session or requests.Session()
        self._last = 0.0

    def get(self, path, params=None, raw=False):
        wait = GAP - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(4):
            r = self.s.get(BASE + path, params=params, headers={"Authorization": self.token}, timeout=TIMEOUT)
            self._last = time.time()
            if r.status_code == 429:                   # rate limited: back off and retry
                time.sleep(1.0 * 2 ** attempt)
                continue
            break
        if r.status_code in (401, 403):
            raise IndError(f"INDstocks refused the token (HTTP {r.status_code}) — it may have expired at 07:00 IST")
        if r.status_code != 200:
            raise IndError(f"INDstocks {path} HTTP {r.status_code}: {r.text[:160]}")
        return r.content if raw else r.json()

    # ------------------------------------------------------------ instruments
    def instruments(self, source="equity"):
        return parse_instruments(self.get("/market/instruments", {"source": source}, raw=True))

    def ltp(self, codes):
        """{code: live price} for codes like 'NSE_2885' (at most ~50 a call is safe)."""
        out = {}
        for i in range(0, len(codes), 50):
            js = self.get("/market/quotes/ltp", {"scrip-codes": ",".join(codes[i:i + 50])})
            for k, v in (js.get("data") or {}).items():
                if isinstance(v, dict) and v.get("live_price") is not None:
                    out[k] = float(v["live_price"])
        return out

    def quotes(self, codes):
        """{code: full quote dict} — live price, day change, volume, circuits, depth."""
        out = {}
        for i in range(0, len(codes), 50):
            js = self.get("/market/quotes/full", {"scrip-codes": ",".join(codes[i:i + 50])})
            out.update({k: v for k, v in (js.get("data") or {}).items() if isinstance(v, dict)})
        return out

    def depth(self, codes):
        """{code: quote with 'market_depth'}: the full quote (last price, day volume) and, where it carries no depth
        levels, the depth from /market/quotes/mkt merged in. Read only."""
        out = self.quotes(codes)

        def has_levels(q):
            md = (q or {}).get("market_depth") or {}
            if isinstance(md, dict) and len(md) == 1 and isinstance(next(iter(md.values())), dict):
                md = next(iter(md.values()))
            lv = md.get("depth") if isinstance(md, dict) else md
            return isinstance(lv, list) and len(lv) > 0
        need = [c for c in codes if not has_levels(out.get(c))]
        for i in range(0, len(need), 50):
            js = self.get("/market/quotes/mkt", {"scrip-codes": ",".join(need[i:i + 50])})
            for k, v in (js.get("data") or {}).items():
                if isinstance(v, dict) and v.get("market_depth"):
                    out[k] = dict(out.get(k) or {}, market_depth=v["market_depth"])
        return out

    def candles(self, codes, interval, start, end):
        """{code: DataFrame} for one window (start/end aware datetimes; end exclusive), at most 5 codes."""
        js = self.get(f"/market/historical/{interval}",
                      {"scrip-codes": ",".join(codes), "start_time": int(start.timestamp() * 1000),
                       "end_time": int(end.timestamp() * 1000)})
        return {k: candles_frame((v or {}).get("candles") or []) for k, v in (js.get("data") or {}).items()}

    def history(self, codes, interval="5minute", days=59, end=None):
        """{code: DataFrame} over the last `days` calendar days, walking back one maximum window at a time."""
        end = end or datetime.now(IST)
        start_all = end - timedelta(days=days)
        win = timedelta(days=MAX_DAYS[interval])
        parts = {c: [] for c in codes}
        for i in range(0, len(codes), 5):
            grp = codes[i:i + 5]
            e = end
            while e > start_all:
                s = max(start_all, e - win)
                for k, df in self.candles(grp, interval, s, e).items():
                    if k in parts and len(df):
                        parts[k].append(df)
                e = s
        out = {}
        for c, ps in parts.items():
            if ps:
                df = pd.concat(ps).sort_index()
                out[c] = df[~df.index.duplicated(keep="last")]
        return out


# ---------------------------------------------------------------------------- parsing (pure, tested offline)
def parse_instruments(csv_bytes):
    df = pd.read_csv(io.BytesIO(csv_bytes) if isinstance(csv_bytes, (bytes, bytearray)) else io.StringIO(csv_bytes),
                     dtype=str, low_memory=False)
    df.columns = [c.strip().upper() for c in df.columns]
    return df


def nse_codes(instr, symbols):
    """{symbol: 'NSE_<security id>'} for NSE cash-market symbols (EQ series preferred)."""
    if instr is None or instr.empty or "SECURITY_ID" not in instr:
        return {}
    d = instr
    if "EXCH" in d:
        d = d[d.EXCH.str.upper().str.strip() == "NSE"]
    sym_col = next((c for c in ("TRADING_SYMBOL", "SYMBOL_NAME", "CUSTOM_SYMBOL") if c in d), None)
    if sym_col is None:
        return {}
    d = d.assign(sym_key=d[sym_col].str.upper().str.strip().str.replace(r"-EQ$", "", regex=True))
    if "SERIES" in d:
        d = d.assign(eq_rank=(d.SERIES.str.upper().str.strip() == "EQ").astype(int)).sort_values("eq_rank", ascending=False)
    out = {}
    want = {s.upper(): s for s in symbols}
    for r in d[d.sym_key.isin(list(want))].drop_duplicates("sym_key").itertuples():
        out[want[r.sym_key]] = f"NSE_{str(r.SECURITY_ID).strip()}"
    return out


def candles_frame(candles):
    """Candles [{ts, o, h, l, c, v}] → OHLCV DataFrame on a naive IST index (the shape the engine uses).
    'ts' is the candle open time in epoch seconds; if reading it as UTC puts the bars outside market hours but
    reading it as IST wall-clock does not, the second reading is used."""
    if not candles:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    c = pd.DataFrame(candles)
    ts = pd.to_numeric(c["ts"])
    if ts.max() > 1e11:                    # milliseconds
        ts = ts // 1000
    utc_ist = pd.to_datetime(ts, unit="s", utc=True).dt.tz_convert(IST).dt.tz_localize(None)
    wall = pd.to_datetime(ts, unit="s")

    def in_hours(ix):
        t = ix.dt.hour * 60 + ix.dt.minute
        return float(((t >= 9 * 60) & (t <= 15 * 60 + 30)).mean())
    idx = utc_ist if in_hours(utc_ist) >= in_hours(wall) else wall
    df = pd.DataFrame({"Open": pd.to_numeric(c["o"]), "High": pd.to_numeric(c["h"]), "Low": pd.to_numeric(c["l"]),
                       "Close": pd.to_numeric(c["c"]), "Volume": pd.to_numeric(c.get("v", np.nan))})
    df.index = pd.DatetimeIndex(idx.values)
    return df.sort_index().dropna(subset=["Open", "High", "Low", "Close"])


# ---------------------------------------------------------------------------- engine-facing helpers
def intraday(token, symbols, days=59, interval="5minute", instr=None, client=None, end=None):
    """{symbol: OHLCV DataFrame} like cheetah_engine.yahoo_intraday — empty dict entries are left out.
    `end` (aware datetime, exclusive) defaults to now."""
    cl = client or Client(token)
    codes = nse_codes(instr if instr is not None else cl.instruments("equity"), symbols)
    if not codes:
        return {}
    by_code = cl.history(list(codes.values()), interval=interval, days=days, end=end)
    out = {}
    for sym, code in codes.items():
        df = by_code.get(code)
        if df is not None and len(df):
            df = df[(df.index.time >= datetime.strptime("09:15", "%H:%M").time())
                    & (df.index.time < datetime.strptime("15:30", "%H:%M").time())]
            if len(df):
                df.attrs["source"] = "indstocks"
                out[sym] = df
    return out


def merge(past, today):
    """Join cached earlier sessions with today's bars (today's rows win on overlap)."""
    out = dict(past or {})
    for s, df in (today or {}).items():
        out[s] = pd.concat([out[s], df]).sort_index() if s in out else df
        out[s] = out[s][~out[s].index.duplicated(keep="last")]
        out[s].attrs["source"] = "indstocks"
    return out


NIFTY_PROXY = "NIFTYBEES"     # ETF that tracks the Nifty 50; its 5-min bars stand in where Yahoo has no Nifty bars


def nifty_intraday(yahoo_bars, proxy, daily):
    """Nifty 5-min bars: Yahoo's real bars where it has them (last ~59 sessions); before that the proxy ETF's bars
    scaled to each day's Nifty close (intraday % moves are what Pulse and the features use)."""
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
