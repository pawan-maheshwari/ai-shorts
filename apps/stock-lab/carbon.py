"""
Stock Lab carbon meter — CodeCarbon per agent run, plus a live Carbon Index
==========================================================================
Every agent run (the 9-specialist panel, Scout, Sentinel, Narrator, Coach, Analyst desk, NSE research agent,
pre-market brief, post-market debrief) is wrapped in run("Agent"). Each run's carbon has two parts:

  1. LOCAL — MEASURED with CodeCarbon (OfflineEmissionsTracker, tracking_mode="process"): energy used by this
     Python process on the machine it runs on (Streamlit Cloud or the GitHub Actions runner), times the grid
     intensity of CARBON_COUNTRY (default USA, where both usually run).
  2. REMOTE LLM — ESTIMATED from the tokens each LLM reply reports. The model runs on Groq's / Google's /
     Anthropic's servers, which CodeCarbon cannot see. Coefficients come from Pawan's GREEN-LLM Index
     (world-of-ai.co.in/green-llm.html, section 15): frontier decode 8.5e-4 Wh per output token (Oviedo et al.,
     Joule 2026, 0.31 Wh median query, PUE 1.25 included), prefill = decode / 30, mid-tier class ≈ 0.10 Wh vs
     frontier ≈ 0.31 Wh per query, grid = global average 445 gCO2e/kWh unless CARBON_LLM_GRID says otherwise.

Carbon Index = grams CO2e per agent run (the Software Carbon Intensity idea, R = one agent run), turned into a
0–100 score on the GREEN-LLM Index "G — Generation footprint" bands (g CO2e per task):
  < 0.05 g → A Regenerative · 0.05–0.5 → B Efficient · 0.5–2 → C Acceptable · 2–8 → D Wasteful · > 8 → E Critical
The score interpolates on a log scale inside each band (0.005 g = 100, 0.05 = 80, 0.5 = 60, 2 = 40, 8 = 20, 32 = 0).

No Streamlit import here: the GitHub Actions scripts use the same meter. Never raises into the caller — if
CodeCarbon is missing or fails, the run is still recorded with the local part marked "not measured".
"""
import functools
import logging
import math
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------------------- coefficients (GREEN-LLM Index)
DECODE_WH_PER_TOKEN = 8.5e-4          # frontier class, Wh per output token, PUE 1.25 included
PREFILL_RATIO = 1 / 30                # prefill per input token = decode / 30
CLASS_FACTOR = {"frontier": 1.0, "mid": 0.10 / 0.31}   # mid-tier ≈ 0.10 Wh vs frontier ≈ 0.31 Wh per query
FRONTIER_HINTS = ("opus", "sonnet", "gpt-4", "gpt-5", "o1", "o3", "-pro", "ultra", "fable")
DEFAULT_LLM_GRID = 445.0              # gCO2e/kWh, global average (GREEN-LLM default) — provider region unknown
DEFAULT_COUNTRY = "USA"               # Streamlit Community Cloud and GitHub-hosted runners

# Carbon Index anchors: (grams per run, score). Log-linear between anchors.
ANCHORS = [(0.005, 100.0), (0.05, 80.0), (0.5, 60.0), (2.0, 40.0), (8.0, 20.0), (32.0, 0.0)]
GRADES = [(80, "A", "Regenerative"), (60, "B", "Efficient"), (40, "C", "Acceptable"), (20, "D", "Wasteful"),
          (0, "E", "Critical")]

CFG = dict(country=DEFAULT_COUNTRY, llm_grid=DEFAULT_LLM_GRID, source="app", enabled=True)
_LOCK = threading.RLock()
_LOCAL = threading.local()
_OPEN = []                            # open runs, newest last (LLM calls from worker threads attach to the newest)
RUNS = deque(maxlen=300)              # finished runs on this process
_UNFLUSHED = []                       # finished runs not yet saved to the store
_CC = dict(checked=False, cls=None, err=None)


def configure(country=None, llm_grid=None, source=None, enabled=None):
    if country:
        CFG["country"] = str(country).strip().upper()
    if llm_grid:
        try:
            CFG["llm_grid"] = float(llm_grid)
        except (TypeError, ValueError):
            pass
    if source:
        CFG["source"] = source
    if enabled is not None:
        CFG["enabled"] = bool(enabled)


def _codecarbon():
    """The OfflineEmissionsTracker class, or None (with the reason in _CC['err'])."""
    if not _CC["checked"]:
        _CC["checked"] = True
        try:
            logging.getLogger("codecarbon").setLevel(logging.ERROR)
            from codecarbon import OfflineEmissionsTracker
            try:                                    # quiet the per-run INFO/WARNING lines in the app's logs
                from codecarbon.external.logger import set_logger_level
                set_logger_level("error")
            except Exception:
                pass
            _CC["cls"] = OfflineEmissionsTracker
        except Exception as e:                      # not installed, or a broken install
            _CC["err"] = f"{type(e).__name__}: {e}"[:160]
    return _CC["cls"]


def codecarbon_status():
    cls = _codecarbon()
    if cls is None:
        return f"CodeCarbon not available ({_CC['err']})"
    try:
        import codecarbon
        return f"CodeCarbon {codecarbon.__version__} · grid {CFG['country']}"
    except Exception:
        return f"CodeCarbon · grid {CFG['country']}"


def _start_tracker(agent):
    cls = _codecarbon()
    if cls is None or not CFG["enabled"]:
        return None
    try:
        kw = dict(project_name=f"stock-lab:{agent}", country_iso_code=CFG["country"], measure_power_secs=5,
                  tracking_mode="process", log_level="error", allow_multiple_runs=True)
        try:
            tr = cls(output_methods=[], **kw)       # CodeCarbon 3.x: write no CSV
        except TypeError:
            tr = cls(save_to_file=False, **kw)      # CodeCarbon 2.x
        tr.start()
        return tr
    except Exception as e:
        _CC["err"] = f"tracker: {type(e).__name__}: {e}"[:160]
        return None


def _stop_tracker(tr):
    """(kWh, grams) measured, or (None, None)."""
    if tr is None:
        return None, None
    try:
        kg = tr.stop()
        d = getattr(tr, "final_emissions_data", None)
        kwh = float(getattr(d, "energy_consumed", 0.0) or 0.0) if d is not None else None
        g = float(kg or 0.0) * 1000.0
        return kwh, g
    except Exception as e:
        _CC["err"] = f"stop: {type(e).__name__}: {e}"[:160]
        return None, None


# ---------------------------------------------------------------------------- remote LLM estimate
def model_class(model):
    m = str(model or "").lower()
    return "frontier" if any(h in m for h in FRONTIER_HINTS) else "mid"


def llm_wh(model, tok_in, tok_out):
    """Estimated Wh for one LLM reply on the provider's servers (GREEN-LLM Index coefficients)."""
    f = CLASS_FACTOR[model_class(model)]
    return f * DECODE_WH_PER_TOKEN * (float(tok_out or 0) + float(tok_in or 0) * PREFILL_RATIO)


def usage_tokens(usage, prompt_chars=0, out_chars=0):
    """(input tokens, output tokens, exact?) from an Anthropic or OpenAI-compatible usage block.
    Falls back to ~4 characters per token when the reply carries no usage."""
    u = usage or {}
    tin = u.get("input_tokens", u.get("prompt_tokens"))
    tout = u.get("output_tokens", u.get("completion_tokens"))
    if tin is None and tout is None:
        return int(prompt_chars / 4), int(out_chars / 4), False
    tin = int(tin or 0) + int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
    return tin, int(tout or 0), True


def add_llm(provider, model, usage=None, prompt_chars=0, out_chars=0):
    """Record one LLM reply against the agent run that made it. Never raises."""
    try:
        tin, tout, exact = usage_tokens(usage, prompt_chars, out_chars)
        wh = llm_wh(model, tin, tout)
        rec = dict(provider=provider, model=model, tok_in=tin, tok_out=tout, wh=wh, exact=exact)
        run_ = getattr(_LOCAL, "run", None)
        with _LOCK:
            if run_ is None and _OPEN:
                run_ = _OPEN[-1]
            if run_ is not None:
                run_["llm"].append(rec)
                return
        with run("Other LLM call", measure=False) as r_:   # an LLM call outside any tracked agent run
            r_["llm"].append(rec)
    except Exception:
        pass


# ---------------------------------------------------------------------------- runs
@contextmanager
def run(agent, measure=True):
    """Measure one agent run. Nested runs in the same thread fold into the outer one (no double counting)."""
    outer = getattr(_LOCAL, "run", None)
    if outer is not None:
        outer["parts"].add(agent)
        yield outer
        return
    r_ = dict(agent=agent, parts=set(), llm=[], t0=time.time(), error=None)
    _LOCAL.run = r_
    with _LOCK:
        _OPEN.append(r_)
    tr = _start_tracker(agent) if measure else None
    try:
        yield r_
    except BaseException as e:
        r_["error"] = type(e).__name__
        raise
    finally:
        kwh, g = _stop_tracker(tr)
        _LOCAL.run = None
        with _LOCK:
            if r_ in _OPEN:
                _OPEN.remove(r_)
        _finish(r_, kwh, g)


def track(agent):
    """Decorator form of run(). Put it UNDER @st.cache_data so cache hits (no compute) are not counted."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            with run(agent):
                return fn(*a, **kw)
        return wrapper
    return deco


def _finish(r_, kwh, g):
    grid = CFG["llm_grid"]
    wh = sum(x["wh"] for x in r_["llm"])
    g_llm = wh / 1000.0 * grid
    rec = dict(
        agent=r_["agent"], source=CFG["source"],
        at=datetime.fromtimestamp(r_["t0"], IST).strftime("%Y-%m-%d %H:%M:%S"),
        secs=round(time.time() - r_["t0"], 3),
        measured=kwh is not None,
        kwh_local=kwh or 0.0, g_local=g or 0.0,
        llm_calls=len(r_["llm"]), tok_in=sum(x["tok_in"] for x in r_["llm"]),
        tok_out=sum(x["tok_out"] for x in r_["llm"]),
        tok_exact=all(x["exact"] for x in r_["llm"]),
        wh_llm=wh, g_llm=g_llm, llm_grid=grid,
        models=sorted({str(x["model"]) for x in r_["llm"]}),
        error=r_["error"],
    )
    rec["g_total"] = rec["g_local"] + rec["g_llm"]
    rec["index"] = carbon_index(rec["g_total"])
    with _LOCK:
        RUNS.append(rec)
        _UNFLUSHED.append(rec)


# ---------------------------------------------------------------------------- index
def carbon_index(g):
    """0–100 from grams CO2e per agent run (higher = greener)."""
    if g is None or not math.isfinite(g):
        return None
    if g <= ANCHORS[0][0]:
        return 100.0
    for (g0, s0), (g1, s1) in zip(ANCHORS, ANCHORS[1:]):
        if g <= g1:
            t = (math.log10(g) - math.log10(g0)) / (math.log10(g1) - math.log10(g0))
            return round(s0 + t * (s1 - s0), 1)
    return 0.0


def grade(score):
    if score is None:
        return "–", "No runs yet"
    for cut, letter, label in GRADES:
        if score >= cut:
            return letter, label
    return "E", "Critical"


def summarize(runs):
    """Totals and the Carbon Index for a list of run records (or daily rows with a runs count)."""
    n = sum(int(r.get("runs", 1)) for r in runs)
    keys = ("kwh_local", "g_local", "wh_llm", "g_llm", "tok_in", "tok_out", "llm_calls", "secs")
    tot = {k: sum(float(r.get(k) or 0) for r in runs) for k in keys}
    tot["g_total"] = tot["g_local"] + tot["g_llm"]
    tot["runs"] = n
    tot["measured_runs"] = sum(int(r.get("measured_runs", 1 if r.get("measured") else 0)) for r in runs)
    per_run = tot["g_total"] / n if n else None
    tot["g_per_run"] = per_run
    tot["index"] = carbon_index(per_run) if n else None
    tot["grade"], tot["label"] = grade(tot["index"])
    return tot


def snapshot(day=None):
    """Live view for the app: today's runs on this process, their summary, and a per-agent breakdown."""
    day = day or datetime.now(IST).strftime("%Y-%m-%d")
    with _LOCK:
        today = [r for r in RUNS if r["at"].startswith(day)]
        open_ = [dict(agent=r["agent"], secs=round(time.time() - r["t0"], 1)) for r in _OPEN]
    by = {}
    for r in today:
        by.setdefault(r["agent"], []).append(r)
    agents = sorted(((a, summarize(rs)) for a, rs in by.items()), key=lambda x: -x[1]["g_total"])
    return dict(day=day, runs=today, summary=summarize(today), agents=agents, open=open_,
                status=codecarbon_status())


# ---------------------------------------------------------------------------- persistence
def _rollup(runs):
    out = {}
    for r in runs:
        d = out.setdefault((r["at"][:10], r["source"], r["agent"]), dict(runs=0, measured_runs=0))
        d["runs"] += 1
        d["measured_runs"] += 1 if r["measured"] else 0
        for k in ("kwh_local", "g_local", "wh_llm", "g_llm", "tok_in", "tok_out", "llm_calls", "secs"):
            d[k] = d.get(k, 0) + (r.get(k) or 0)
    return out


def flush(store, key="carbon_log", keep_days=60):
    """Add the runs finished since the last flush to the store's daily log (kv `key`):
    [{day, source, agent, runs, measured_runs, kwh_local, g_local, wh_llm, g_llm, tok_in, tok_out, llm_calls, secs}]."""
    with _LOCK:
        pending = list(_UNFLUSHED)
        _UNFLUSHED.clear()
    if not pending:
        return True
    try:
        log = store.kv_get(key, [], strict=True) or []
    except Exception:
        with _LOCK:
            _UNFLUSHED[:0] = pending                # keep them for the next try
        return False
    rows = {(str(e.get("day")), e.get("source"), e.get("agent")): dict(e) for e in log if isinstance(e, dict)}
    for (day, src, agent), d in _rollup(pending).items():
        row = rows.setdefault((day, src, agent), dict(day=day, source=src, agent=agent))
        for k, v in d.items():
            row[k] = round(float(row.get(k) or 0) + v, 9)
    cut = (datetime.now(IST) - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    out = sorted((r for r in rows.values() if r["day"] >= cut), key=lambda r: (r["day"], r["source"], r["agent"]))
    ok = bool(store.kv_set(key, out))
    if not ok:
        with _LOCK:
            _UNFLUSHED[:0] = pending
    return ok


def daily(log, day=None):
    """Summary of one day from the saved log (all sources: app + scheduled jobs)."""
    day = day or datetime.now(IST).strftime("%Y-%m-%d")
    return summarize([r for r in (log or []) if str(r.get("day")) == day])


def fmt_g(g):
    if g is None:
        return "–"
    if g >= 1000:
        return f"{g / 1000:,.2f} kg"
    if g >= 1:
        return f"{g:,.2f} g"
    if g >= 0.001:
        return f"{g * 1000:,.1f} mg"
    return f"{g * 1e6:,.0f} µg"


def setup_from_env(getter=os.environ.get, source=None):
    """Read CARBON_COUNTRY, CARBON_LLM_GRID and CARBON_TRACKING (on/off) from secrets or env."""
    configure(country=getter("CARBON_COUNTRY"), llm_grid=getter("CARBON_LLM_GRID"), source=source,
              enabled=str(getter("CARBON_TRACKING") or "on").lower() not in ("off", "0", "false", "no"))
