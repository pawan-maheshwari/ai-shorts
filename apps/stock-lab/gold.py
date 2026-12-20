"""
Stock Lab gold desk — live city gold rate, a next-day predicted rate with its track record, and jeweller deals
=============================================================================================================
No Streamlit import here, so the tests can run every part offline. app.py draws the 🪙 Gold tab from these pieces.

WHERE EACH NUMBER COMES FROM (every figure in the tab carries its source and the time it was read)
  City rate      GoodReturns city page (goodreturns.in/gold-rates/<city>.html): 24K / 22K / 18K ₹ per gram and the
                 last 10 days. Indicative retail rate before GST, TCS and making charges. Free, no key.
  Benchmark      IBJA (India Bullion and Jewellers Association) rate via the free India API (api.dharun.dev,
                 /v1/bullion): national, before GST (3%) and making charges. Free, no key.
  History        Yahoo Finance gold futures (GC=F, US$ per troy ounce) × US$/₹ (INR=X) → ₹ per gram, scaled so its
                 latest days line up with the city's 22K rate (the factor covers import duty and the local premium).
                 Used to train the model and for the backtest.
  Deals          Google News RSS (free, no key) for each jeweller's current gold offers, last 30 days. When the app
                 has a FIRECRAWL_API_KEY secret, Firecrawl web search is used as well, which also finds offers on the
                 jewellers' own sites. Each deal shows who reported it, the link and when it was read.

LOCATION
  The browser asks the visitor for permission; the coordinates are matched to the nearest city in CITIES right here
  in Python (nearest_city). They are never stored or sent to any service. The visitor can always pick a city by hand.
  An IP-based guess is not used: on Streamlit Cloud it would return the server's location, not the visitor's.

PREDICTION (skforecast)
  ForecasterRecursive with a Ridge regression on the last 10 daily changes plus 5- and 20-day rolling mean / std
  (differentiation=1, so the model learns day-to-day moves, not price levels). Benchmarked against the naive rule
  "tomorrow = today" (ForecasterEquivalentDate, offset 1), on the same folds.
  Backtest: one step ahead over the last BACKTEST_DAYS sessions, refit every session on a rolling 500-session window
  (TimeSeriesFold(steps=1, refit=True, fixed_train_size=True)) — every prediction uses only data before its day.
  Hit (green) = predicted within BAND_PCT (default 0.5%) of the actual rate; miss (red) otherwise.
  Live track record: each visit stores the prediction for the city's next rate day (kv gold_pred_log); it is scored
  against the city page once that day's rate is published.

Educational tool. Not investment advice.
"""
import html as _html
import math
import re
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests

IST = timezone(timedelta(hours=5, minutes=30))
UA = {"User-Agent": "Mozilla/5.0 (compatible; StockLab/1.0)"}
TROY_OZ_G = 31.1034768
BAND_PCT = 0.5            # a prediction within this % of the actual rate counts as a hit (green)
BACKTEST_DAYS = 60
TRAIN_WINDOW = 500
LOG_KEY = "gold_pred_log"
LOG_KEEP_DAYS = 120

# ---------------------------------------------------------------------------- cities
# name: (lat, lon, GoodReturns slug, local jewellers known in that city)
# National chains (NATIONAL below) are added to every city.
CITIES = {
    "Bengaluru": (12.97, 77.59, "bangalore", ["C. Krishniah Chetty", "Bhima Jewellers", "Lalithaa Jewellery"]),
    "Mumbai": (19.08, 72.88, "mumbai", ["Tribhovandas Bhimji Zaveri", "Waman Hari Pethe", "PN Gadgil"]),
    "Delhi": (28.61, 77.21, "delhi", ["PC Jeweller", "Shri Ram Hari Ram Jewellers"]),
    "Chennai": (13.08, 80.27, "chennai", ["GRT Jewellers", "Lalithaa Jewellery", "Saravana Stores", "Vummidi Bangaru"]),
    "Kolkata": (22.57, 88.36, "kolkata", ["Senco Gold", "P.C. Chandra Jewellers", "Anjali Jewellers"]),
    "Hyderabad": (17.39, 78.49, "hyderabad", ["Lalithaa Jewellery", "Sri Krishna Jewellers", "Kirtilals"]),
    "Pune": (18.52, 73.86, "pune", ["PN Gadgil", "Chandukaka Saraf", "Waman Hari Pethe"]),
    "Ahmedabad": (23.02, 72.57, "ahmedabad", ["Tribhovandas Bhimji Zaveri", "Kanaiyalal Jewellers"]),
    "Jaipur": (26.91, 75.79, "jaipur", ["Amrapali Jewels", "Gem Palace"]),
    "Lucknow": (26.85, 80.95, "lucknow", ["Chandrika Jewellers"]),
    "Kochi": (9.93, 76.27, "kerala", ["Bhima Jewellers", "Chemmanur Jewellers", "Josco Jewellers"]),
    "Thiruvananthapuram": (8.52, 76.94, "kerala", ["Bhima Jewellers", "Chemmanur Jewellers"]),
    "Coimbatore": (11.02, 76.96, "coimbatore", ["Kirtilals", "Sree Kumaran Thangamaligai"]),
    "Madurai": (9.93, 78.12, "madurai", ["Thangamayil Jewellery", "Lalithaa Jewellery"]),
    "Mangaluru": (12.91, 74.86, "mangalore", ["Sulthan Diamonds and Gold", "Bhima Jewellers"]),
    "Mysuru": (12.30, 76.64, "mysore", ["C. Krishniah Chetty", "Bhima Jewellers"]),
    "Visakhapatnam": (17.69, 83.22, "visakhapatnam", ["Lalithaa Jewellery", "Vaibhav Jewellers"]),
    "Vijayawada": (16.51, 80.65, "vijayawada", ["Lalithaa Jewellery", "Vaibhav Jewellers"]),
    "Nagpur": (21.15, 79.09, "nagpur", ["PN Gadgil"]),
    "Nashik": (20.00, 73.79, "nashik", ["PN Gadgil"]),
    "Surat": (21.17, 72.83, "surat", ["Tribhovandas Bhimji Zaveri"]),
    "Chandigarh": (30.73, 76.78, "chandigarh", ["PC Jeweller"]),
    "Patna": (25.59, 85.14, "patna", ["Senco Gold"]),
    "Bhubaneswar": (20.30, 85.82, "bhubaneswar", ["Senco Gold"]),
}
NATIONAL = ["Tanishq", "Kalyan Jewellers", "Malabar Gold and Diamonds", "Joyalukkas", "CaratLane", "Senco Gold",
            "Reliance Jewels"]
# Jewellers' own sites (used to mark a deal as "on the jeweller's site" in Firecrawl results)
DOMAINS = {
    "Tanishq": "tanishq.co.in", "Kalyan Jewellers": "kalyanjewellers.net",
    "Malabar Gold and Diamonds": "malabargoldanddiamonds.com", "Joyalukkas": "joyalukkas.in",
    "CaratLane": "caratlane.com", "Senco Gold": "sencogoldanddiamonds.com", "Reliance Jewels": "reliancejewels.com",
    "PC Jeweller": "pcjeweller.com", "PN Gadgil": "pngjewellers.com", "GRT Jewellers": "grtjewels.com",
    "Bhima Jewellers": "bhimajewellery.com", "Lalithaa Jewellery": "lalithaajewellery.com",
    "Tribhovandas Bhimji Zaveri": "tbztheoriginal.com", "Thangamayil Jewellery": "thangamayil.com",
}
DEFAULT_CITY = "Bengaluru"


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def nearest_city(lat, lon):
    """(city, km) for the closest city in CITIES. Runs locally — coordinates go nowhere else."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None
    best = min(CITIES, key=lambda c: haversine_km(lat, lon, CITIES[c][0], CITIES[c][1]))
    return best, round(haversine_km(lat, lon, CITIES[best][0], CITIES[best][1]))


FAR_KM = 300                # beyond this the visitor is probably outside the covered cities


def jewellers_for(city):
    local = CITIES.get(city, (0, 0, "", []))[3]
    return list(dict.fromkeys(local + NATIONAL))


def now_ist():
    return datetime.now(IST)


# ---------------------------------------------------------------------------- city rate (GoodReturns)
def _num(s):
    try:
        return float(str(s).replace(",", "").strip())
    except ValueError:
        return None


def _text(page):
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = _html.unescape(t)
    return re.sub(r"\s+", " ", t)


def parse_city_page(page):
    """GoodReturns city page → {"24K","22K","18K": ₹/g, "date", "history": [(date, 24K, 22K)…]} or None."""
    if not page:
        return None
    t = _text(page)
    out = {}
    for k, pat in (("24K", r"₹\s?([\d,]+(?:\.\d+)?)\s*per gram for 24 karat"),
                   ("22K", r"₹\s?([\d,]+(?:\.\d+)?)\s*per gram for 22 karat"),
                   ("18K", r"₹\s?([\d,]+(?:\.\d+)?)\s*per gram for 18 karat")):
        m = re.search(pat, t, re.I)
        if m:
            out[k] = _num(m.group(1))
    if "22K" not in out:                                    # layout without the lead sentence: use the "22K Gold /g" tile
        for k in ("24K", "22K", "18K"):
            m = re.search(k + r" Gold\s*/g\s*₹\s?([\d,]+)", t)
            if m:
                out[k] = _num(m.group(1))
    if not out.get("22K"):
        return None
    hist = []
    for m in re.finditer(r"([A-Z][a-z]{2} \d{1,2}, \d{4})[\s|]*₹\s?([\d,]+)[\s|]*\(\s*[+-]?[\d,]*\s*\)[\s|]*₹\s?([\d,]+)", t):
        try:
            d = datetime.strptime(m.group(1), "%b %d, %Y").date()
        except ValueError:
            continue
        hist.append((d, _num(m.group(2)), _num(m.group(3))))
    hist = sorted(dict((d, (d, a, b)) for d, a, b in hist).values())
    out["history"] = hist
    m = re.search(r"Gold Rate in [A-Za-z ]+ Today \((\d{1,2} [A-Z][a-z]+ \d{4})\)", t) or \
        re.search(r"Gold Price on (\d{1,2} [A-Z][a-z]+ \d{4})", t)
    page_date = None
    if m:
        try:
            page_date = datetime.strptime(m.group(1), "%d %B %Y").date()
        except ValueError:
            page_date = None
    out["date"] = page_date or (hist[-1][0] if hist else None)
    return out


def fetch_city_rate(city, get=requests.get):
    slug = CITIES.get(city, (0, 0, None, []))[2]
    if not slug:
        return None
    url = f"https://www.goodreturns.in/gold-rates/{slug}.html"
    try:
        r = get(url, timeout=10, headers=UA)
        if r.status_code != 200:
            return None
        out = parse_city_page(r.text)
    except Exception:
        return None
    if out:
        out.update(source="GoodReturns", url=url, read_at=now_ist().isoformat(timespec="minutes"))
    return out


# ---------------------------------------------------------------------------- IBJA benchmark (India API)
IBJA_URL = "https://api.dharun.dev/v1/bullion?utm_source=stocklab"


def parse_ibja(body):
    """India API /v1/bullion answer → {"date", "24K", "22K", "18K" ₹/g, "change22"} or None."""
    try:
        data = body["data"]
        out = {"date": data.get("date")}
        for r in data.get("rates", []):
            if r.get("metal") == "gold" and r.get("karat") in ("24K", "22K", "18K"):
                out[r["karat"]] = float(r["perGram"])
                if r["karat"] == "22K" and r.get("change") is not None:
                    out["change22"] = float(r["change"]) / (1000 if r.get("unit") == "1 kg" else 10)
        return out if out.get("22K") or out.get("24K") else None
    except Exception:
        return None


def fetch_ibja(get=requests.get):
    try:
        r = get(IBJA_URL, timeout=10, headers=UA)
        out = parse_ibja(r.json()) if r.status_code == 200 else None
    except Exception:
        return None
    if out:
        out.update(source="IBJA via India API", url="https://api.dharun.dev",
                   read_at=now_ist().isoformat(timespec="minutes"))
    return out


# ---------------------------------------------------------------------------- history
def yahoo_history(period="3y"):
    """₹ per gram of 24K gold from Yahoo (GC=F × INR=X), one value per trading day; None if Yahoo fails."""
    try:
        import yfinance as yf
        raw = yf.download(["GC=F", "INR=X"], period=period, interval="1d", progress=False, auto_adjust=False,
                          threads=False)
        close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw
        df = close[["GC=F", "INR=X"]].copy()
        df["INR=X"] = df["INR=X"].ffill()
        df = df.dropna()
        s = df["GC=F"] * df["INR=X"] / TROY_OZ_G
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        s = s[~s.index.duplicated(keep="last")].sort_index()
        return s if len(s) > 60 else None
    except Exception:
        return None


def calibrate(hist24, city_rate):
    """Scale the international ₹/g series to the city's 22K rate. Uses the median ratio over the days both have
    (the city page lists 10), else the latest day. Returns (series_22k, factor, basis)."""
    target = city_rate or {}
    pairs = []
    for d, _k24, k22 in target.get("history") or []:
        # the Indian rate for day D is fixed in the morning, after the previous US session
        prior = hist24[hist24.index < pd.Timestamp(d)]
        if len(prior) and k22:
            pairs.append(k22 / prior.iloc[-1])
    if pairs:
        f, basis = float(np.median(pairs)), f"median of {len(pairs)} days"
    elif target.get("22K"):
        f, basis = float(target["22K"] / hist24.iloc[-1]), "latest day"
    else:
        f, basis = 0.916, "22K purity only (no local rate to align with)"
    return hist24 * f, f, basis


# ---------------------------------------------------------------------------- prediction (skforecast)
def _forecaster():
    from sklearn.linear_model import Ridge
    from skforecast.preprocessing import RollingFeatures
    from skforecast.recursive import ForecasterRecursive
    return ForecasterRecursive(estimator=Ridge(alpha=1.0), lags=10, differentiation=1,
                               window_features=RollingFeatures(stats=["mean", "std"], window_sizes=[5, 20]))


def backtest(series, n_test=BACKTEST_DAYS, band=BAND_PCT, window=TRAIN_WINDOW):
    """One-step-ahead backtest of the model and of the naive rule on the last n_test values.
    series: ₹/g indexed by date. Returns (frame, summary). frame columns: date, actual, predicted, naive,
    err_pct, hit, naive_hit."""
    from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster
    from skforecast.recursive import ForecasterEquivalentDate
    import warnings
    warnings.filterwarnings("ignore", module="skforecast")
    s = pd.Series(series).astype(float).dropna()
    s = s.iloc[-(window + n_test):]
    n_test = min(n_test, len(s) - 40)
    if n_test < 5:
        raise ValueError("not enough history for a backtest")
    dates = list(s.index)
    y = pd.Series(s.values, name="y")                                  # RangeIndex: no holiday gaps to fill
    cv = TimeSeriesFold(steps=1, initial_train_size=len(y) - n_test, refit=True, fixed_train_size=True,
                        verbose=False)
    _, pred = backtesting_forecaster(forecaster=_forecaster(), y=y, cv=cv, metric="mean_absolute_error",
                                     show_progress=False)
    _, naive = backtesting_forecaster(forecaster=ForecasterEquivalentDate(offset=1, n_offsets=1), y=y, cv=cv,
                                      metric="mean_absolute_error", show_progress=False)
    f = pd.DataFrame({"date": [dates[i] for i in pred.index], "actual": y.loc[pred.index].values,
                      "predicted": pred["pred"].values, "naive": naive.loc[pred.index, "pred"].values})
    f["err_pct"] = (f["predicted"] - f["actual"]) / f["actual"] * 100
    f["hit"] = f["err_pct"].abs() <= band
    f["naive_hit"] = ((f["naive"] - f["actual"]) / f["actual"] * 100).abs() <= band
    prev = y.shift(1).loc[pred.index].values
    moved = np.sign(f["actual"].values - prev)
    f["direction_ok"] = np.sign(f["predicted"].values - prev) == moved
    summary = dict(n=len(f), band=band, hit_rate=float(f["hit"].mean() * 100),
                   naive_hit_rate=float(f["naive_hit"].mean() * 100),
                   mape=float(f["err_pct"].abs().mean()),
                   naive_mape=float(((f["naive"] - f["actual"]) / f["actual"]).abs().mean() * 100),
                   direction=float(f.loc[moved != 0, "direction_ok"].mean() * 100) if (moved != 0).any() else None)
    return f, summary


def predict_next(series, window=TRAIN_WINDOW):
    """Next value after the last one, from the model trained on the last `window` values."""
    s = pd.Series(series).astype(float).dropna().iloc[-window:]
    y = pd.Series(s.values, name="y")
    fc = _forecaster()
    fc.fit(y=y)
    return float(fc.predict(steps=1).iloc[0])


def next_rate_day(d):
    """City rate pages publish every calendar day, so the next rate day is tomorrow."""
    return d + timedelta(days=1)


# ---------------------------------------------------------------------------- live track record
def record_prediction(log, city, target_day, predicted, basis_rate, made_at=None):
    """Keep one prediction per city and target day (the first one made counts, so it cannot be edited after
    the rate is known). Returns the updated log."""
    log = dict(log or {})
    key = f"{city}|{target_day.isoformat() if hasattr(target_day, 'isoformat') else target_day}"
    if key not in log:
        log[key] = dict(city=city, day=str(target_day), predicted=round(float(predicted), 2),
                        basis=round(float(basis_rate), 2) if basis_rate else None,
                        made_at=made_at or now_ist().isoformat(timespec="minutes"))
    cutoff = (now_ist().date() - timedelta(days=LOG_KEEP_DAYS)).isoformat()
    return {k: v for k, v in log.items() if v.get("day", "") >= cutoff}


def score_log(log, city, actuals, band=BAND_PCT):
    """Rows for the city's live predictions; actuals = {date: 22K ₹/g}. Rows whose day has no published rate yet
    are kept with status 'waiting'."""
    rows = []
    for v in (log or {}).values():
        if v.get("city") != city:
            continue
        d = pd.Timestamp(v["day"]).date()
        a = actuals.get(d)
        row = dict(day=d, predicted=v["predicted"], made_at=v.get("made_at"), actual=a)
        if a:
            err = (v["predicted"] - a) / a * 100
            row.update(err_pct=err, hit=abs(err) <= band, status="hit" if abs(err) <= band else "miss")
        else:
            row.update(err_pct=None, hit=None, status="waiting")
        rows.append(row)
    return sorted(rows, key=lambda r: r["day"])


# ---------------------------------------------------------------------------- deals
FOREIGN = re.compile(r"\b(UAE|Dubai|Abu Dhabi|Sharjah|Qatar|Doha|Kuwait|Oman|Muscat|Bahrain|Saudi|Riyadh|Jeddah|"
                     r"Singapore|Malaysia|USA|U\.S\.|America|Canada|UK|London|Australia)\b", re.I)
OFFER_PATTERNS = [
    (re.compile(r"(?:up to |upto |flat |save )?(\d{1,3})\s?%\s?(?:off|discount|waiver|less)?\s*(?:(?:on|in)\s+)?"
                r"(?:the\s+)?making(?:\s+charges?)?", re.I), "making"),
    (re.compile(r"(\d{1,3})\s?%\s+off\b", re.I), "percent"),
    (re.compile(r"(?:zero|0\s?%|no)\s+making\s+charges?", re.I), "zero_making"),
    (re.compile(r"(?:zero|0\s?%|no)\s+deduction", re.I), "zero_deduction"),
    (re.compile(r"₹\s?([\d,]+)\s*(?:off|less|discount)\s*(?:per|/|a)\s*(?:gram|gm|g)\b", re.I), "rupee_per_g"),
    (re.compile(r"gold rate (?:protection|lock|guarantee)|price protection|lock (?:the|your) (?:gold )?rate", re.I),
     "rate_lock"),
    (re.compile(r"(?:100|full)\s?%\s+(?:value|exchange)", re.I), "exchange"),
]
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|" \
          "Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
VALID = re.compile(r"(?:valid|offer|sale)?\s*(?:till|until|up to|upto|ends?|ending|through)\s+(\d{1,2}(?:st|nd|rd|th)?\s+"
                   r"(?:" + _MONTHS + r")[a-z]*,?\s*(?:\d{4})?|(?:" + _MONTHS + r")[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?,?\s*"
                   r"(?:\d{4})?)", re.I)


def parse_valid_until(text, today=None):
    today = today or now_ist().date()
    m = VALID.search(text or "")
    if not m:
        return None
    raw = re.sub(r"(\d)(st|nd|rd|th)", r"\1", m.group(1)).replace(",", " ").replace("Sept", "Sep")
    raw = re.sub(r"\s+", " ", raw).strip()
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%d %B", "%d %b", "%B %d", "%b %d"):
        try:
            d = datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
        if "%Y" not in fmt:
            d = d.replace(year=today.year)
            if d < today - timedelta(days=60):       # "till 5 January" read in December means next year
                d = d.replace(year=today.year + 1)
        return d
    return None


def extract_offer(text):
    """(strength 0-100, kind, phrase) for the strongest gold offer phrase in the text, or None."""
    best = None
    for rx, kind in OFFER_PATTERNS:
        for m in rx.finditer(text or ""):
            if kind in ("making", "percent"):
                pct = int(m.group(1))
                if not 1 <= pct <= 100:
                    continue
                strength = pct if kind == "making" else pct * 0.6
            elif kind == "zero_making":
                strength = 100
            elif kind == "zero_deduction":
                strength = 30
            elif kind == "rupee_per_g":
                strength = min(60, (_num(m.group(1)) or 0) / 10)
            elif kind == "rate_lock":
                strength = 25
            else:
                strength = 20
            cand = (round(strength, 1), kind, m.group(0).strip())
            if best is None or cand[0] > best[0]:
                best = cand
    return best


GENERIC = {"gold", "jeweller", "jewellers", "jewellery", "jewels", "diamonds", "diamond", "and", "the", "stores",
           "thangamaligai"}


def _mentions(text, jeweller):
    """True when every distinctive word of the jeweller's name appears in the text as a whole word."""
    words = [w for w in re.split(r"[^a-z]+", jeweller.lower()) if len(w) >= 2 and w not in GENERIC]
    t = (text or "").lower()
    if not words:
        return jeweller.lower() in t
    return all(re.search(r"\b" + re.escape(w) + r"\b", t) for w in words)


def make_deal(jeweller, title, summary, link, publisher, published, via, today=None):
    """One deal dict from a search hit, or None when the hit is not a current Indian gold offer by this jeweller."""
    today = today or now_ist().date()
    text = f"{title} {summary or ''}"
    if FOREIGN.search(text) or not _mentions(text, jeweller):
        return None
    off = extract_offer(text)
    if not off:
        return None
    until = parse_valid_until(text, today)
    if until and until < today:
        return None
    pub = None
    if published is not None:
        try:
            pub = pd.Timestamp(published).tz_localize(None) if pd.Timestamp(published).tzinfo is None \
                else pd.Timestamp(published).tz_convert(IST).tz_localize(None)
        except Exception:
            pub = None
    if until is None and pub is not None and (pd.Timestamp(today) - pub.normalize()).days > 30:
        return None
    own = DOMAINS.get(jeweller)
    on_site = bool(own and own in (link or ""))
    return dict(jeweller=jeweller, offer=off[2], kind=off[1], strength=off[0], title=title.strip(), link=link,
                reported_by=jeweller + " (own site)" if on_site else (publisher or via),
                published=pub.date().isoformat() if pub is not None else None,
                valid_until=until.isoformat() if until else None, via=via)


def google_news_hits(query, get=requests.get, days=30, limit=10):
    import urllib.parse
    import xml.etree.ElementTree as ET
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{query} when:{days}d")
           + "&hl=en-IN&gl=IN&ceid=IN:en")
    try:
        r = get(url, timeout=10, headers=UA)
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.content)
    except Exception:
        return []
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        desc = _text(it.findtext("description") or "")
        out.append(dict(title=title, summary=desc, link=it.findtext("link") or "", publisher=src or "Google News",
                        published=it.findtext("pubDate")))
        if len(out) >= limit:
            break
    return out


def firecrawl_hits(query, key, post=requests.post, limit=5):
    """Firecrawl web search (needs FIRECRAWL_API_KEY; about 2 credits per search). [] on any failure."""
    if not key:
        return []
    try:
        r = post("https://api.firecrawl.dev/v2/search", timeout=20,
                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                 json={"query": query, "limit": limit, "location": "India", "tbs": "qdr:m"})
        body = r.json() if r.status_code == 200 else {}
    except Exception:
        return []
    data = body.get("data") or []
    web = data.get("web", []) if isinstance(data, dict) else data
    out = []
    for w in web or []:
        url = w.get("url") or ""
        host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0]
        out.append(dict(title=w.get("title") or "", summary=w.get("description") or "", link=url,
                        publisher=host or "web", published=None))
    return out


def gather_deals(city, firecrawl_key=None, get=requests.get, post=requests.post, today=None, max_jewellers=8):
    """Current gold offers for the city's jewellers. Returns (deals sorted strongest first, read_at, sources)."""
    today = today or now_ist().date()
    deals, seen, sources = [], set(), ["Google News"]
    names = jewellers_for(city)[:max_jewellers]
    for j in names:
        hits = [(h, "Google News") for h in google_news_hits(f'"{j}" gold offer making charges', get=get)]
        if firecrawl_key:
            hits += [(h, "Firecrawl search") for h in
                     firecrawl_hits(f"{j} gold jewellery offer making charges {city} India", firecrawl_key, post=post)]
        for h, via in hits:
            d = make_deal(j, h["title"], h["summary"], h["link"], h["publisher"], h["published"], via, today)
            if not d:
                continue
            sig = (j, d["kind"], d["strength"])
            if sig in seen:
                continue
            seen.add(sig)
            deals.append(d)
    if firecrawl_key:
        sources.append("Firecrawl search")
    deals.sort(key=lambda d: (-d["strength"], d["jeweller"]))
    return deals, now_ist().isoformat(timespec="minutes"), sources


# ---------------------------------------------------------------------------- demo data (no network)
def demo_history(days=700, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp(now_ist().date()) - pd.Timedelta(days=1), periods=days)
    steps = rng.normal(0.0004, 0.009, days)
    return pd.Series(9000 * np.exp(np.cumsum(steps)), index=idx)


def demo_city_rate(city, hist24):
    k24 = round(float(hist24.iloc[-1]) * 1.06)
    hist = []
    for i in range(10, 0, -1):
        d = now_ist().date() - timedelta(days=i - 1)
        prior = hist24[hist24.index < pd.Timestamp(d)]
        v = round(float(prior.iloc[-1]) * 1.06)
        hist.append((d, v, round(v * 0.9166)))
    return {"24K": k24, "22K": round(k24 * 0.9166), "18K": round(k24 * 0.75), "date": now_ist().date(),
            "history": hist, "source": "demo data", "url": "", "read_at": now_ist().isoformat(timespec="minutes")}


def demo_deals(city):
    today = now_ist().date()
    rows = [("Tanishq", "Tanishq: up to 20% off on making charges on gold jewellery"),
            ("Kalyan Jewellers", "Kalyan Jewellers: flat 25% off on making charges, gold rate protection"),
            ("Joyalukkas", "Joyalukkas: save 40% on making charges till " + (today + timedelta(days=10)).strftime("%d %B %Y"))]
    out = []
    for j, t in rows:
        d = make_deal(j, t, "", "", "demo data", None, "demo", today)
        if d:
            out.append(d)
    out.sort(key=lambda d: -d["strength"])
    return out, now_ist().isoformat(timespec="minutes"), ["demo data"]
