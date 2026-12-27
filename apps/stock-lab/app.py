"""
Stock Lab (beta) — web app for the CHEETAH engine (NSE)
Run:   pip install -r requirements.txt
       streamlit run app.py
Educational tool. Not investment advice.
"""
import argparse
import html
import io
import json
import time
from datetime import time as dtime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

import importlib
import os
import sys


def _fresh_local_modules():
    """Streamlit Cloud keeps imported helper modules in memory across redeploys, so an update can run new
    app.py against old store/agents code. Reload any local module whose file changed since it was loaded."""
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("access", "carbon", "cheetah_engine", "store", "models", "exitpick", "research", "learning", "loop", "nse_mcp", "agents", "desk", "premarket", "postmarket", "morning", "swing", "swing_proof", "swing_mode", "indstocks", "gold", "validation", "options_lab", "basket", "conflicts", "orderflow", "cards"):  # dependency order; every local module app.py imports must be listed (tests check)
        mod = sys.modules.get(name)
        path = os.path.join(here, name + ".py")
        if mod is None or not os.path.exists(path):
            continue
        mtime = os.path.getmtime(path)
        if getattr(mod, "__stocklab_mtime__", None) != mtime:
            mod = importlib.reload(mod)
            mod.__stocklab_mtime__ = mtime


_fresh_local_modules()
import carbon as cb  # noqa: E402
import agents as ag
import research as rs  # noqa: E402
import desk as dk  # noqa: E402
import premarket as pm  # noqa: E402
import postmarket as po  # noqa: E402
import nse_mcp as nsemcp  # noqa: E402  (not "nm": app.py loops use nm as a variable)
import morning
import cheetah_engine as ce  # noqa: E402
import learning as ln  # noqa: E402
import loop as lp  # noqa: E402
import swing as sw  # noqa: E402
import swing_proof as sp  # noqa: E402
import swing_mode as smode  # noqa: E402
import indstocks as ind  # noqa: E402
import gold as gd  # noqa: E402
import access as ax  # noqa: E402
import validation as vd  # noqa: E402
import options_lab as ol  # noqa: E402
import basket as bk  # noqa: E402
import conflicts as cf  # noqa: E402
import cards as cd  # noqa: E402
import orderflow as of  # noqa: E402
from store import SUPABASE_SQL, MIGRATION_SQL, Store, StoreError, TABLE_ROLE, TRADE_DAYS, MEMORY_DAYS, EVENT_DAYS  # noqa: E402

st.set_page_config(page_title="AIShorts Stock Lab (Beta)", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")

UP, DOWN = "#0f7b3f", "#c2181f"

# ============================================================================ style
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;500;600;700;800&family=Newsreader:opsz,wght@6..72,400;6..72,600&family=JetBrains+Mono:wght@500;700&display=swap');
:root{--ink:#121212;--paper:#fff;--paper2:#f7f7f5;--rule:#dcdcd6;--meta:#666;--up:#0f7b3f;--down:#c2181f;
--upbg:#e7f4ec;--downbg:#fcebeb;--amber:#9a6700;--amberbg:#fff6dc;--blue:#1f5f99}
.block-container{padding-top:.6rem!important;padding-bottom:4rem!important;max-width:1480px;
 padding-left:clamp(.75rem,2.2vw,2rem)!important;padding-right:clamp(.75rem,2.2vw,2rem)!important}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.6rem}
header[data-testid="stHeader"]{background:transparent}
[data-testid="stSidebarCollapsedControl"],[data-testid="stExpandSidebarButton"]{background:#fff;border:1px solid var(--rule);border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,.08)}
.sl *{box-sizing:border-box}
.sl{font-family:"Libre Franklin",system-ui,sans-serif;color:var(--ink)}
.num{font-family:"JetBrains Mono",ui-monospace,monospace;font-variant-numeric:tabular-nums}
.up{color:var(--up)} .down{color:var(--down)} .flat{color:var(--meta)}
/* masthead */
.mast{display:flex;align-items:flex-end;justify-content:space-between;gap:10px;flex-wrap:wrap;
 border-bottom:3px double var(--ink);padding:4px 0 8px;margin-bottom:6px}
.brand{font-family:"Newsreader",Georgia,serif;font-weight:600;font-size:34px;line-height:1;letter-spacing:-.5px}
.beta{display:inline-block;margin-left:10px;vertical-align:middle;background:var(--down);color:#fff;font-size:10px;
 font-weight:800;letter-spacing:1.4px;padding:4px 7px;border-radius:2px;transform:translateY(-4px)}
.mast-r{font-size:11px;font-weight:700;letter-spacing:1.3px;text-transform:uppercase;color:var(--meta)}
.dek{font-family:"Newsreader",Georgia,serif;font-style:italic;color:var(--meta);font-size:15px;margin:2px 0 4px}
/* status strip */
.status{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;background:var(--paper2);border:1px solid var(--rule);
 border-left:4px solid var(--ink);padding:9px 12px;font-size:13px;margin:4px 0 12px}
.status b{font-weight:700}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:middle}
.dot.live{background:#16a34a;box-shadow:0 0 0 0 rgba(22,163,74,.6);animation:pulse 1.8s infinite}
.dot.closed{background:#9a9a94}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(22,163,74,.55)}70%{box-shadow:0 0 0 8px rgba(22,163,74,0)}100%{box-shadow:0 0 0 0 rgba(22,163,74,0)}}
@media (prefers-reduced-motion:reduce){.dot.live{animation:none}}
/* KPI tiles */
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:0 0 14px}
.kpi{border:1px solid var(--rule);background:#fff;padding:10px 12px}
.kpi label{display:block;font-size:10.5px;font-weight:700;letter-spacing:1.1px;text-transform:uppercase;color:var(--meta)}
.kpi b{display:block;font-size:24px;font-weight:800;line-height:1.15;margin-top:3px}
.kpi small{font-size:12px;color:var(--meta)}
/* carbon index */
.co2{display:flex;align-items:center;gap:12px;flex-wrap:wrap;border:1px solid var(--rule);background:var(--paper2);
 padding:7px 12px;margin:4px 0 10px;font-size:13px}
.co2 .ci{font-family:"JetBrains Mono",ui-monospace,monospace;font-weight:700;font-size:20px;line-height:1}
.co2 .gr{display:inline-block;min-width:22px;text-align:center;font-weight:800;color:#fff;padding:2px 6px;font-size:12px}
.co2 .gA{background:#0f7b3f}.co2 .gB{background:#4f8f2f}.co2 .gC{background:#9a6700}.co2 .gD{background:#c2501f}
.co2 .gE{background:#c2181f}.co2 .gx{background:#999}
.co2 small{color:var(--meta)}
@media (max-width:760px){.kpis{grid-template-columns:repeat(2,1fr)}.kpi:first-child{grid-column:1/-1}.brand{font-size:28px}}
/* section heads */
.sh{font-size:12px;font-weight:800;letter-spacing:1.6px;text-transform:uppercase;border-top:2px solid var(--ink);
 padding-top:7px;margin:18px 0 10px;display:flex;justify-content:space-between;align-items:baseline}
.sh span{font-weight:500;letter-spacing:.3px;text-transform:none;color:var(--meta);font-size:12px}
/* signal card */
.card{border:1px solid var(--rule);border-left:5px solid var(--ink);background:#fff;padding:12px 14px 10px;margin-bottom:4px}
.card.long{border-left-color:var(--up)} .card.short{border-left-color:var(--down)}
.card-h{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.sym{font-size:20px;font-weight:800;letter-spacing:.2px;margin-right:6px}
.chip{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.8px;padding:3px 8px;border-radius:999px;
 text-transform:uppercase;margin-right:4px;vertical-align:middle}
.chip.long{background:var(--upbg);color:var(--up)} .chip.short{background:var(--downbg);color:var(--down)}
.chip.setup{background:var(--paper2);color:var(--ink);border:1px solid var(--rule)}
.chip.practice{background:#fff4d6;color:#7a5200;border:1px solid #e8c56a;font-weight:700}
.chip.open{background:var(--amberbg);color:var(--amber)} .chip.win{background:var(--upbg);color:var(--up)}
.chip.loss{background:var(--downbg);color:var(--down)} .chip.time{background:var(--paper2);color:var(--meta)}
.px{font-size:13px;color:var(--meta);margin:6px 0 10px}
.px .num{color:var(--ink);font-weight:700;font-size:15px}
.lv{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}
.lv div{background:var(--paper2);padding:7px 9px}
.lv label{display:block;font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:var(--meta)}
.lv b{display:block;font-size:16px;font-weight:700;margin-top:2px}
.lv small{font-size:11.5px;font-weight:600}
@media (max-width:640px){.lv{grid-template-columns:repeat(3,1fr)}}
.track{position:relative;height:34px;margin:14px 4px 2px}
.track .bar{position:absolute;left:0;right:0;top:13px;height:8px;border-radius:4px;
 background:linear-gradient(90deg,#f3c3c3 0%,#ececea var(--e),#bfe3cc 100%)}
.track .tick{position:absolute;top:8px;width:2px;height:18px;background:var(--ink)}
.track .now{position:absolute;top:7px;width:20px;height:20px;margin-left:-10px;border-radius:50%;border:3px solid #fff;
 box-shadow:0 1px 4px rgba(0,0,0,.35)}
.track .lab{position:absolute;top:-6px;font-size:10px;font-weight:700;color:var(--meta);transform:translateX(-50%);white-space:nowrap}
.tl{display:flex;justify-content:space-between;font-size:10.5px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;margin:0 0 4px}
.foot{font-size:12.5px;color:var(--meta);border-top:1px dashed var(--rule);padding-top:7px;margin-top:6px}
.empty{border:1px dashed var(--rule);padding:16px;text-align:center;color:var(--meta);font-size:14px;background:var(--paper2)}
.note{font-size:12px;color:var(--meta)}
/* tabs */
.stTabs [data-baseweb="tab-list"]{gap:4px;border-bottom:1px solid var(--rule)}
.stTabs [data-baseweb="tab"] p{font-family:"Libre Franklin",sans-serif;font-weight:700;font-size:14px;letter-spacing:.3px}
/* agents */
.pulse{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:baseline;border:1px solid var(--rule);padding:8px 12px;
 margin:-4px 0 12px;font-size:12.5px;color:var(--meta);background:#fff}
.pulse b.rg{font-size:13px;letter-spacing:.4px;text-transform:uppercase;color:var(--ink)}
.pulse.on{border-left:4px solid var(--up)} .pulse.off{border-left:4px solid var(--down)}
.pulse.vol{border-left:4px solid #b45309} .pulse.mid{border-left:4px solid #9a9a94}
.agents{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0}
.ag{font-size:11.5px;font-weight:700;padding:4px 9px;border-radius:4px;background:var(--paper2);border:1px solid var(--rule);color:var(--ink)}
.ag i{font-style:normal;font-weight:500;color:var(--meta);margin-right:4px}
.ag.good{background:var(--upbg);border-color:#bfe3cc;color:var(--up)} .ag.bad{background:var(--downbg);border-color:#f3c3c3;color:var(--down)}
.ag.warn{background:var(--amberbg);border-color:#f0d78c;color:var(--amber)}
.pm{margin-top:8px;font-size:12.5px;background:var(--downbg);color:#7a1015;padding:7px 10px;border-radius:4px}
.alert{display:flex;gap:10px;align-items:baseline;padding:7px 0;border-bottom:1px solid var(--rule);font-size:13px}
.alert .t{font-family:"JetBrains Mono",monospace;font-size:11.5px;color:var(--meta);min-width:44px}
.lesson{border:1px solid var(--rule);border-left:4px solid var(--down);padding:8px 11px;margin-bottom:6px;font-size:13.5px;background:#fff}
.lesson.favour{border-left-color:var(--up)} .lesson.weaker{border-left-color:#b45309}
.lesson small{color:var(--meta)}
div[data-testid="stExpander"] details summary p{font-family:"Libre Franklin",sans-serif;font-weight:600;font-size:13px}
</style>""", unsafe_allow_html=True)

# floating back-to-top arrow (injected once into the app page)
_TOP_JS = """<script>
(function(){
 const d = window.parent.document;
 if (d.getElementById('sl-top')) return;
 const b = d.createElement('button');
 b.id = 'sl-top'; b.type = 'button'; b.title = 'Back to top'; b.setAttribute('aria-label','Back to top');
 b.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
 Object.assign(b.style, {position:'fixed', right:'16px', bottom:'84px', width:'46px', height:'46px', borderRadius:'50%',
   border:'none', background:'#121212', color:'#fff', zIndex:'99999', cursor:'pointer', display:'flex',
   alignItems:'center', justifyContent:'center', boxShadow:'0 6px 18px rgba(0,0,0,.25)', opacity:'0',
   pointerEvents:'none', transition:'opacity .25s, transform .25s', transform:'translateY(8px)'});
 const scrollers = () => [d.querySelector('[data-testid="stMain"]'), d.querySelector('[data-testid="stAppViewContainer"]'),
   d.scrollingElement].filter(Boolean);
 b.onclick = () => scrollers().forEach(s => s.scrollTo({top:0, behavior:'smooth'}));
 d.body.appendChild(b);
 const show = () => { const y = Math.max(...scrollers().map(s => s.scrollTop || 0));
   const on = y > 350; b.style.opacity = on ? '1' : '0'; b.style.pointerEvents = on ? 'auto' : 'none';
   b.style.transform = on ? 'translateY(0)' : 'translateY(8px)'; };
 d.addEventListener('scroll', show, true); setInterval(show, 1500);
})();
// dashboard cards: a click (or Enter) on an element with data-goto opens the tab with that label
(function(){
 const d = window.parent.document;
 if (d.__slGoto) return;
 d.__slGoto = true;
 const go = (el) => {
   const want = (el.getAttribute('data-goto') || '').trim();
   const tab = [...d.querySelectorAll('button[role="tab"]')].find(t => t.innerText.trim() === want);
   if (!tab) return;
   tab.click();
   [d.querySelector('[data-testid="stMain"]'), d.querySelector('[data-testid="stAppViewContainer"]'), d.scrollingElement]
     .filter(Boolean).forEach(s => s.scrollTo({top: 0, behavior: 'smooth'}));
 };
 d.addEventListener('click', (e) => { const el = e.target.closest && e.target.closest('[data-goto]'); if (el) go(el); }, true);
 d.addEventListener('keydown', (e) => {
   if (e.key !== 'Enter' && e.key !== ' ') return;
   const el = e.target.closest && e.target.closest('[data-goto]'); if (el) { e.preventDefault(); go(el); }
 }, true);
})();
</script>"""
if hasattr(st, "iframe"):
    st.iframe(_TOP_JS, height=1)
else:  # older Streamlit
    import streamlit.components.v1 as components
    components.html(_TOP_JS, height=0)


# ============================================================================ helpers
def intraday_args(**kw):
    base = dict(setup="both", shorts=False, or_bars=3, min_relvol=1.5, max_gap=4.0, min_or_pct=0.3,
                max_or_pct=2.0, rr=2.0, last_entry="14:30", exit_time="15:15", capital=200000.0,
                risk_pct=0.5, leverage=5.0, cost_pct=0.10, max_trades=3, max_losses=2)
    base.update(kw)
    return argparse.Namespace(**base)


def ind_token():
    """Today's INDstocks token (Secrets INDSTOCKS_TOKEN, else the one the 07:10 job stored), or None → Yahoo.
    INDSTOCKS = "off" in Secrets switches the source off."""
    if str(_secret("INDSTOCKS") or "").strip().lower() == "off":
        return None
    try:
        return ind.token_from(get_store(False), {"INDSTOCKS_TOKEN": _secret("INDSTOCKS_TOKEN")})
    except Exception:
        return None


@st.cache_data(ttl=86400, show_spinner=False, max_entries=4)
def ind_instruments(day):
    return ind.Client(ind_token()).instruments("equity")


@st.cache_data(ttl=86400, show_spinner="Loading earlier sessions from INDstocks…", max_entries=6)
def ind_past(symbols, days, day):
    """Earlier sessions (up to today's 00:00 IST) — fetched once a day; only today's bars are re-read on refresh."""
    end = pd.Timestamp(day).tz_localize(ce.IST).to_pydatetime()
    return ind.intraday(ind_token(), list(symbols), days=days, instr=ind_instruments(day), end=end)


def ind_gaps(data, symbols, day):
    """Stocks to fill from Yahoo: missing from INDstocks, or with no bars before today (the history call missed
    them while today's call did not), so a stock is never left with one session of history."""
    d0 = pd.Timestamp(day).date()
    return [s_ for s_ in symbols if s_ not in data or not len(data[s_]) or data[s_].index.min().date() >= d0]


@st.cache_data(ttl=3600, show_spinner=False, max_entries=12)
def fetch_intraday(symbols, demo, days, token):
    """token changes whenever a refresh is due, so a new token = a fresh download.
    Source: INDstocks when a valid token is available (real-time, true 09:15 volume), else Yahoo; any symbol
    INDstocks misses is filled from Yahoo."""
    if demo:
        return ce.demo_intraday(days=max(days, 15)), pd.Timestamp.now(tz=ce.IST)
    data = {}
    if ind_token():
        try:
            day = f"{now_ist():%Y-%m-%d}"
            data = ind.merge(ind_past(tuple(symbols), min(days, 59), day),
                             ind.intraday(ind_token(), list(symbols), days=1, instr=ind_instruments(day)))
        except Exception as e:
            data = {}
            get_store(False).log("Data", "error", f"INDstocks bars failed, using Yahoo: {str(e)[:160]}",
                                 dkey=f"ind-err|{now_ist():%Y%m%d%H}")
    missing = ind_gaps(data, symbols, f"{now_ist():%Y-%m-%d}") if days > 1 else [s_ for s_ in symbols if s_ not in data]
    if missing:
        data.update(ce.yahoo_intraday(missing, days))
    return data, pd.Timestamp.now(tz=ce.IST)


@st.cache_data(ttl=3600, show_spinner="Fetching daily prices…")
def load_daily(symbols, demo):
    if demo:
        _, px, _ = ce.demo_swing(panel=False)
        return px
    start = (pd.Timestamp.today() - pd.Timedelta(days=500)).strftime("%Y-%m-%d")
    return ce.yahoo_daily(list(symbols), start)


@st.cache_data(ttl=6 * 3600, show_spinner="Swing agent: replaying daily setups…", max_entries=4)
def swing_cached(symbols, demo, day, capital, risk_pct, cost_pct, params_json="{}"):
    """Swing agent (1–2 week positional trades). `day` keys the cache so it refreshes once a session."""
    if demo:
        _, px, _ = ce.demo_swing(panel=False)
        data = sw.demo_ohlcv(px)
    else:
        data = sw.yahoo_ohlcv(list(symbols))
    return sw.run(data, capital=capital, risk_pct=risk_pct, cost_pct=cost_pct,
                  params=json.loads(params_json)) if data else None


@st.cache_data(ttl=12 * 3600, show_spinner="Swing agent: replaying 8 settings on the same prices…", max_entries=2)
def swing_compare_cached(symbols, demo, day, cost_pct, params_json="{}"):
    """Every alternative swing setting replayed on the same daily prices (see sw.compare)."""
    if demo:
        _, px, _ = ce.demo_swing(panel=False)
        data = sw.demo_ohlcv(px)
    else:
        data = sw.yahoo_ohlcv(list(symbols))
    return sw.compare(data, cost_pct=cost_pct, base=json.loads(params_json)) if data else None


def swing_for(cfg, demo):
    try:
        return swing_cached(tuple(sorted({str(x).strip().upper() for x in cfg["watchlist"] if str(x).strip()})), demo,
                            f"{now_ist():%Y-%m-%d}", float(cfg["capital"]), float(cfg["risk_pct"]),
                            float(cfg.get("swing_cost_pct", 0.25)), json.dumps(cfg.get("swing") or {}, sort_keys=True))
    except Exception as e:                                   # never let the swing scan break the rest of the app
        st.session_state["swing_err"] = f"{type(e).__name__}: {e}"
        return None


@st.cache_data(ttl=6 * 3600, show_spinner="Swing mode: reading daily prices for the Nifty 200…", max_entries=2)
def swing_data_cached(demo, day):
    """Daily OHLCV for Swing mode: Yahoo (adjusted, fresh each day) for the Nifty 200 and Nifty; if that fails, the
    NSE bhavcopy copy on the stocklab-swing branch. `day` keys the cache so it refreshes once a session."""
    if demo:
        _, px, _ = ce.demo_swing(panel=False)
        return sw.demo_ohlcv(px), "demo prices"
    data, src = {}, "Yahoo Finance daily (adjusted for splits)"
    try:
        data = sw.yahoo_ohlcv(list(smode.NIFTY200), days=1150)
    except Exception:
        data = {}
    if len(data) < 100 or sw.BENCH not in data:
        nd = smode.nse_daily()
        if nd:
            data, src = nd, "NSE bhavcopy (stocklab-swing branch)"
    return data, src


@st.cache_data(ttl=6 * 3600, show_spinner="Swing proof: walk-forward on unseen quarters…", max_entries=2)
def swing_study_cached(demo, day):
    """The swing proof ladder (swing_proof.study) on Swing mode's prices, with NSE results dates when reachable."""
    data, src = swing_data_cached(demo, day)
    results = None if demo else smode.nse_results()
    return sp.study(data, data.get(sw.BENCH), results), results, src


def _secret(name):
    try:
        return st.secrets.get(name)
    except Exception:
        return None


ADMIN_PIN = _secret("ADMIN_PIN")
FRIEND_PIN = _secret("FRIEND_PIN")    # preview PIN: Proof cards + personal-use picks only, no admin controls


def _auth_set():
    """True when Streamlit sign-in (st.login, an [auth] section in Secrets) is configured."""
    try:
        return "auth" in st.secrets
    except Exception:
        return False


def _signed_in_email():
    try:
        return st.user.get("email") if st.user.is_logged_in else None
    except Exception:
        return None


AUTH_SET = _auth_set()
USER_EMAIL = _signed_in_email() if AUTH_SET else None
# Admin = signed in with an admin email, or unlocked with the reviewer PIN (or no lock configured at all: local / CI).
# Decided on the server for every rerun; admin-only tabs are never built for anyone else.
IS_ADMIN = ax.is_admin(USER_EMAIL, st.session_state.get("admin_ok", False), bool(ADMIN_PIN), AUTH_SET,
                       ax.admin_hashes(_secret("ADMIN_EMAILS")))


_KEYS = {"anthropic": _secret("ANTHROPIC_API_KEY"), "groq": _secret("GROQ_API_KEY"), "gemini": _secret("GEMINI_API_KEY")}
# LLM_PROVIDER in Secrets picks one explicitly; otherwise the first key present wins (Claude, then the free tiers)
LLM_PROVIDER = str(_secret("LLM_PROVIDER") or "").strip().lower()
if LLM_PROVIDER not in _KEYS:
    LLM_PROVIDER = next((p_ for p_ in ("anthropic", "groq", "gemini") if _KEYS[p_]), "anthropic")
ag.configure_llm(LLM_PROVIDER, _secret("LLM_MODEL_FAST"), _secret("LLM_MODEL_SMART"))
API_KEY = _KEYS[LLM_PROVIDER]
LLM_NAME = ag.llm_name()
# NSE's MCP servers (NSE Bhavcopy + NSE Live): public, no key. NSE_MCP = "off" in Secrets turns them off.
nsemcp.configure(enabled=str(_secret("NSE_MCP") or "on").strip().lower() not in ("off", "0", "false", "no"),
             bhavcopy_url=_secret("NSE_BHAVCOPY_MCP_URL"), live_url=_secret("NSE_LIVE_MCP_URL"))
# Carbon meter: CodeCarbon per agent run + estimated remote-LLM carbon (see carbon.py). CARBON_COUNTRY (ISO-3, where
# this app runs, default USA), CARBON_LLM_GRID (gCO2e/kWh for the LLM provider, default 445) and CARBON_TRACKING=off.
cb.setup_from_env(_secret, source="app")
LLM_SETUP = ("add a free GROQ_API_KEY (console.groq.com) or GEMINI_API_KEY (aistudio.google.com), "
             "or ANTHROPIC_API_KEY for Claude, in Settings → Secrets")


@st.cache_resource
def _make_store(demo, schema):
    """Live data → Supabase if configured, else local file. Demo data never touches the live store.
    `schema` changes whenever store.py changes, so an app update never reuses a stale connection object."""
    if demo:
        import os
        return Store(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "demo.db"))
    st_ = Store(_secret("SUPABASE_URL"), _secret("SUPABASE_KEY"))
    if st_.remote:
        st_.health(force=True)          # finds a wrong key type or missing tables before the agents rely on them
    st_.purge()
    return st_


def _store_schema():
    """Changes when store.py or the Supabase secrets change, so a new key is picked up without a reboot."""
    import hashlib, inspect, store as _sm
    creds = f"{_secret('SUPABASE_URL') or ''}|{_secret('SUPABASE_KEY') or ''}"
    return hashlib.md5((inspect.getsource(_sm) + creds).encode()).hexdigest()[:10]


def get_store(demo):
    s_ = _make_store(demo, _store_schema())
    if not all(hasattr(s_, m) for m in ("kv_get", "kv_set", "trades", "events", "log", "flush",
                                       "memory_list", "health")):
        _make_store.clear()
        s_ = _make_store(demo, _store_schema())
    return s_


@st.cache_data(ttl=3600, show_spinner=False, max_entries=6)
def fetch_index_cached(demo, token):
    return ag.fetch_index(demo, ce.demo_intraday(days=15) if demo else None)


@st.cache_data(ttl=120, show_spinner=False, max_entries=4)
def nse_market_cached(token):
    """NSE market mood + live Nifty / India VIX from the MCP servers (refreshed every 2 minutes at most)."""
    return nsemcp.market_facts()


@st.cache_data(ttl=3600, show_spinner=False, max_entries=6)
def nse_desk_cached(syms, day):
    """Previous-session exchange context for the 09:30 desk (NSE Bhavcopy, point in time)."""
    return nsemcp.desk_context(list(syms), day)


@st.cache_data(ttl=1800, show_spinner=False, max_entries=40)
@cb.track("Sentinel")
def sentinel_batch(syms, demo, day, use_llm):
    """Sentinel verdicts for the stocks that matter right now (signals + in play), refreshed every 30 minutes."""
    return ag.sentinel_many(list(syms), demo, API_KEY if use_llm else None, pd.Timestamp(day).date())


def sentinel_rows(verdicts, day, scanned=True):
    """Archive rows: today's verdict per stock, plus past results days learnt from the exchange calendar."""
    rows, back = [], []
    for sym, v in verdicts.items():
        if v["level"] != "UNCHECKED":
            rows.append(dict(day=str(day), symbol=sym, level=v["level"],
                             data=dict(types=v["types"], tone=v["tone"], reasons=v["reasons"][:3], sources=v["sources"],
                                       scanned=scanned, by_claude=bool(v.get("llm")))))
        for d in v.get("past_results", []):
            back.append(dict(day=d, symbol=sym, level="HIGH", data=dict(types=["results_day"], scanned=False,
                                                                        reasons=["Results day (back-filled from the exchange calendar)"])))
    return rows, back


@st.cache_resource
def _memo():
    """What the learning memory added to today's history (filled when the daily replays run)."""
    return {}


MEMO = _memo()


@st.cache_resource
def scan_jobs():
    return {}


def ensure_daily_scan(demo, symbols, store):
    """Once per trading day: scan the whole watchlist in the background (so nobody waits for it) and archive
    what the Sentinel knew before or early in the session. The archive is what lets the Sentinel be scored."""
    now = pd.Timestamp.now(tz=ce.IST)
    day_s = f"{now:%Y-%m-%d}"
    jobs = scan_jobs()
    k = (demo, day_s, symbols)
    if k in jobs:
        return jobs[k]
    job = dict(status="running", results={}, started=time.time(), day=day_s)
    jobs[k] = job
    for old in [x for x in jobs if x[1] != day_s]:
        jobs.pop(old, None)
    if demo:                                             # demo: quick and local, build two weeks of history
        dd = ce.demo_intraday(days=45)                    # demo prices use their own symbols
        dsyms = list(dd)
        days = sorted({str(d) for df in dd.values() for d in set(df.index.date)})[-15:]
        rows = []
        for d in days:
            rws, _ = sentinel_rows(ag.sentinel_many(dsyms, True, None, d), d)
            rows += rws
        store.sentinel_upsert(rows)
        job.update(status="done", results=ag.sentinel_many(dsyms, True, None, days[-1]))
        return job
    if now.weekday() >= 5:
        job.update(status="skipped", note="Weekend — no pre-open scan")
        return job
    key = API_KEY

    def run():
        try:
            res = ag.sentinel_many(list(symbols), False, key, now.date())
            rows, back = sentinel_rows(res, day_s)
            store.sentinel_upsert(rows)
            store.sentinel_upsert(back)
            lv = [v["level"] for v in res.values()]
            src = {}
            for v in res.values():
                for name, stt in v["sources"].items():
                    src.setdefault(name, [0, 0])[0 if stt == "ok" else 1] += 1
            store.log("Sentinel", "daily-scan", f"Watchlist scan of {len(res)} stocks: {lv.count('HIGH')} high-risk, "
                      f"{lv.count('WATCH')} to watch, {lv.count('CLEAR')} clear, {lv.count('UNCHECKED')} not checked. Sources — "
                      + "; ".join(f"{n} {ok_}/{ok_ + bad_}" for n, (ok_, bad_) in src.items()),
                      detail=dict(sources=src), dkey=f"sentinel-daily|{day_s}")
            store.flush()
            job.update(status="done", results=res, sources=src, finished=time.time())
        except Exception as e:                           # never let the scan take the app down
            job.update(status="failed", note=str(e)[:200])
    import threading
    threading.Thread(target=run, daemon=True).start()
    return job


@st.cache_data(ttl=3600, show_spinner=False, max_entries=300)
@cb.track("Narrator")
def narrate_cached(key, status, row_json, mood_json, sent_json, score_json, use_llm):
    return ag.narrate(pd.Series(json.loads(row_json)), json.loads(mood_json), json.loads(sent_json),
                      json.loads(score_json), API_KEY if use_llm else None)


@st.cache_data(ttl=86400, show_spinner=False, max_entries=3)
def intraday_history(demo, symbols, day):
    """~59 sessions of 5-minute bars plus the index, downloaded once a day and shared by every study. Bars come
    from INDstocks (INDmoney) when today's token is valid — the same feed the live tab trades on — else Yahoo;
    any stock INDstocks misses is filled from Yahoo. Older sessions come from the learning memory."""
    if demo:
        data = ce.demo_intraday(days=45)
    else:
        data = {}
        if ind_token():
            try:
                data = ind.merge(ind_past(tuple(symbols), 59, day),
                                 ind.intraday(ind_token(), list(symbols), days=1, instr=ind_instruments(day)))
            except Exception as e:
                data = {}
                get_store(False).log("Data", "error", f"INDstocks history failed, using Yahoo: {str(e)[:160]}",
                                     dkey=f"ind-hist-err|{day}")
        missing = ind_gaps(data, symbols, day)
        if missing:
            data.update(ce.yahoo_intraday(missing, 59))
    if not data:
        return {}, {}
    return data, (ag.fetch_index(demo, data) if demo else fetch_index_cached(False, f"train-{day}"))


@st.cache_data(ttl=86400, show_spinner=False, max_entries=6)
def history_cached(demo, symbols, day, args_key, _a):
    """Point-in-time replay of recent sessions: every signal, its features at signal time, every exit policy."""
    data, idx = intraday_history(demo, symbols, day)
    if not data:
        return [], {}, []
    rows, corr = ag.replay(data, idx, _a)
    _srcs = {s_: getattr(df_, "attrs", {}).get("source", "demo" if demo else "yahoo") for s_, df_ in data.items()}
    for r_ in rows:            # which feed each remembered signal was replayed from (INDstocks or Yahoo)
        r_["features"] = dict(r_["features"], _src=_srcs.get(r_["symbol"]))
    store = get_store(demo)
    eng = ENG_ID if args_key == ARGS_KEY else ln.eng_id(args_key)
    ln.tag_engine(rows, eng)
    rows, info = ln.remember_replay(store, "sig", eng, rows, today=day)
    keep = set(data)                                  # only stocks still on the watchlist
    rows = [r for r in rows if r["symbol"] in keep]
    corr = ln.remember_corr(store, corr, today=day)
    stats = ln.remember_day_stats(store, ag.day_stats(data).to_dict("records"), today=day)
    stats = [s_ for s_ in stats if s_["symbol"] in keep]
    nb = ln.backfill_news(rows, store.sentinel_list(days=MEMORY_DAYS))
    MEMO.update(sig=dict(info, news_backfilled=nb, eng=eng, day=day))
    if info["memory_days"] or nb:
        _n_ind = sum(v_ == "indstocks" for v_ in _srcs.values())
        _src = f"INDstocks ({_n_ind} stocks) / Yahoo ({len(_srcs) - _n_ind})" if _n_ind else "Yahoo"
        store.log("Coach", "memory", f"History: {info['fresh_days']} sessions from {_src} + {info['memory_days']} "
                  f"remembered from the database ({info['n']} signals since {info['first_day']}); "
                  f"news filled in from the Sentinel archive on {nb}", detail=info, dkey=f"memory|{day}|{eng}")
    return rows, corr, stats


@st.cache_data(ttl=86400, show_spinner=False, max_entries=6)
@cb.track("Coach")
def train_coach(demo, symbols, day, args_key, _a):
    """Once a day: replay recent sessions so the Coach learns from every signal, not just the ones you saw."""
    rows, _, _ = history_cached(demo, symbols, day, args_key, _a)
    if not rows:
        return 0
    store = get_store(demo)
    try:
        old = store.trades(strict=True)
    except StoreError:            # never overwrite live journal rows we could not read; not cached, so it retries
        store.log("Coach", "training", "Skipped training: the trade journal could not be read "
                  f"({store.last_error})", dkey=f"coach-train-skip|{day}|{args_key}")
        raise
    cut = str((pd.Timestamp(day) - pd.Timedelta(days=TRADE_DAYS - 1)).date())
    rows = [r for r in rows if str(r["day"]) >= cut]
    live = {k: (f if isinstance(f, dict) else json.loads(f or "{}"), rs)
            for k, f, rs, src in zip(old.key, old.features, old.reason, old.source) if src == "live"} if not old.empty else {}
    out = []
    for r in rows:
        if r["key"] in live:          # keep what was only known live (news flag, post-mortem) and stay 'live'
            lf, lreason = live[r["key"]]
            feats = dict(r["features"])
            if lf.get("news") not in (None, "unknown"):
                feats["news"] = lf["news"]
            r = dict(r, source="live", features=feats, reason=lreason or r.get("reason"))
        out.append(r)
    store.upsert_trades(out)
    store.log("Coach", "training", f"Studied {len(rows)} signals from the last {len({r['day'] for r in rows})} sessions",
              detail={"trades": len(rows)}, dkey=f"coach-train|{day}|{args_key}")
    return len(rows)


@st.cache_data(ttl=300, show_spinner=False, max_entries=4)
def coach_trades(demo, token):
    return get_store(demo).trades()


@st.cache_data(ttl=86400, show_spinner=False, max_entries=3)
def study_cached(demo, symbols, day, study_key, _a):
    """A wider set of signals from the same sessions (both directions, lower volume bar) for the models to learn from."""
    data, idx = intraday_history(demo, symbols, day)
    if not data:
        return []
    rows = ag.replay(data, idx, _a)[0]
    store = get_store(demo)
    eng = ln.eng_id("study|" + study_key)
    ln.tag_engine(rows, eng)
    rows, info = ln.remember_replay(store, "study", eng, rows, today=day)
    keep = set(data)
    rows = [r for r in rows if r["symbol"] in keep]
    nb = ln.backfill_news(rows, store.sentinel_list(days=MEMORY_DAYS))
    MEMO.update(study=dict(info, news_backfilled=nb, eng=eng, day=day))
    return rows


def _study_key(sa):
    return ag.study_key(sa)


def _study(demo, symbols, day, cfg):
    sa = ag.study_args(cfg)
    return study_cached(demo, symbols, day, _study_key(sa), sa)


@st.cache_data(ttl=86400, show_spinner=False, max_entries=4)
def raw_cached(demo, symbols, day, cost_pct, data_v=ag.CACHE_VERSION):
    """Every candidate strategy's signals on every recent session — shared by Scout and the recommendation panel."""
    data, idx = intraday_history(demo, symbols, day)
    return rs.raw_signals(data, idx, cost_pct) if data else None


@st.cache_data(ttl=86400, show_spinner=False, max_entries=4)
@cb.track("Panel · specialists")
def panel_cached(demo, symbols, day, cost_pct, focus_n=None, cap=None, fams=(), sides=(), arm_z=None, resets=(),
                 data_v=ag.CACHE_VERSION):
    """Recommendation panel: the specialist sub-agents nominate, the Selector picks one (or none) for today.
    Also scores the first-to-fire mode (top-N Nifty stocks, earliest signal per stock, daily cap)."""
    raw = raw_cached(demo, symbols, day, cost_pct)
    res = (rs.panel(raw, today=day, focus_n=focus_n, cap=cap, fams=list(fams) or None, sides=list(sides) or None,
                    arm_z=arm_z, cost_pct=cost_pct, resets=dict(resets))
           if raw is not None else None)
    if fams or sides:              # a learning-loop trial's panel: scored, never logged as today's decision
        return res
    if res and res.get("armed") is not None:
        rc, am = res["race"], res["armed"]
        get_store(demo).log("Selector", "armed" if am else "none-armed",
                            (f"First-to-fire: {len(am)} specialists armed today — " + ", ".join(a["name"] for a in am)
                             if am else "First-to-fire: no specialist has a positive record after the haircut — none armed")
                            + (f". Capped walk-forward on {len(res['focus'] or [])} focus stocks: {rc['n']} trades, "
                               f"{rc['exp']:+.2f}R per trade over {rc['days']} sessions." if rc["n"] else "."),
                            detail=dict(armed=[a["label"] for a in am], race={k: v for k, v in rc.items() if k != "daily"}), dkey=f"race|{day}|{cost_pct}|{focus_n}|{cap}")
    if res:
        r, p_ = res["record"], res["pick"]
        get_store(demo).log("Selector", "pick" if p_ else "stand-aside",
                            (f"Today: {p_['name']} specialist — {p_['label']} (last {p_['trail_n']} trades "
                             f"{p_['trail_exp']:+.2f}R each)" if p_ else "Today: standing aside — no specialist has a "
                             "reliably positive recent record")
                            + f". Panel walk-forward: {r['n']} trades, {r['exp']:+.2f}R per trade over {r['days']} sessions.",
                            detail=dict(pick=p_ and p_["label"], record=r), dkey=f"panel|{day}|{cost_pct}")
    return res


def panel_resets(demo):
    """Kill-switch resets the admin made: {family: day switched back on} (Supabase kv 'panel_resets')."""
    try:
        return dict(get_store(demo).kv_get("panel_resets", {}) or {})
    except Exception:
        return {}


def panel_for(cfg, demo):
    sy = tuple(sorted({str(x).strip().upper() for x in cfg["watchlist"] if str(x).strip()}))
    cap = int(cfg["max_trades"]) if cfg.get("risk_enabled", True) else None
    return panel_cached(demo, sy, f"{now_ist():%Y-%m-%d}", float(cfg["cost_pct"]), int(cfg.get("focus_n") or 0), cap,
                        tuple(cfg.get("panel_fams") or ()), tuple(cfg.get("panel_sides") or ()),
                        float(ag.merged(cfg).get("arm_z", 0.0)), tuple(sorted(panel_resets(demo).items())))


@st.cache_data(ttl=3600, show_spinner=False, max_entries=4)
def veto_cached(demo, symbols, day, args_key, cfg_json, _a):
    """Do the Sentinel and Risk vetoes still earn their place? (history by market mood + skipped paper trades)"""
    rows, _, _ = history_cached(demo, symbols, day, args_key, _a)
    try:
        paper = get_store(demo).paper_list()
    except Exception:
        paper = None
    out = ag.veto_audit(rows, json.loads(cfg_json), paper)
    if out["released"]:
        get_store(demo).log("Risk", "veto-released", "Veto released, the trades it blocked did not lose money: "
                            + ", ".join(out["released"]), detail=out, dkey=f"veto|{day}|{','.join(out['released'])}")
    return out


def with_panel(cfg, demo):
    """Settings as they trade today: the saved settings plus what the panel arms (race) or picks (selector)
    for them. The learning loop scores trials through this too — race is never saved, so scoring the saved
    settings alone ran a race-mode trial on the classic engine."""
    c = ag.merged(cfg)
    if not c.get("panel"):
        return c
    try:
        return ag.merged({**c, **rs.live_overlay(c, panel_for(c, demo))})
    except Exception:
        return c


@st.cache_data(ttl=86400, show_spinner=False, max_entries=6)
@cb.track("Scout")
def scout_cached(demo, symbols, day, cost_pct, objective, current_json, data_v=ag.CACHE_VERSION):
    """Scout: test thousands of strategies on older sessions, confirm on the newest ones."""
    data, idx = intraday_history(demo, symbols, day)
    if not data:
        return None
    res = rs.run(data, idx, cost_pct, objective, current=json.loads(current_json),
                 raw=raw_cached(demo, symbols, day, cost_pct))
    if res:
        b = res["confirmed"].iloc[0] if len(res["confirmed"]) else None
        get_store(demo).log("Scout", "research",
                            f"Tested {res['tested']:,} strategies on {res['days']} sessions; "
                            f"{int(res['shortlist'].held.sum())} of {len(res['shortlist'])} shortlisted held up on the newest "
                            f"{res['n_conf_days']} sessions." + (f" Best: {b.label} — won {b.c_win * 100:.0f}%, "
                                                                f"{b.c_exp:+.2f}R per trade on unseen days." if b is not None else
                                                                " None held up."),
                            dkey=f"scout|{day}|{objective}|{cost_pct}|{current_json}")
    return res


def scout_for(cfg, demo, objective=None):
    sy = tuple(sorted({str(x).strip().upper() for x in cfg["watchlist"] if str(x).strip()}))
    return scout_cached(demo, sy, f"{now_ist():%Y-%m-%d}", float(cfg["cost_pct"]), objective or cfg["scout_objective"],
                        json.dumps(cfg.get("strategy"), sort_keys=True))


@st.cache_data(ttl=86400, show_spinner=False, max_entries=12)
def model_preds_cached(demo, symbols, day, args_key, plan, cfg_json, _a):
    """Walk-forward win odds from logistic regression, boosted trees, the neural network and their ensemble."""
    rows, _, _ = history_cached(demo, symbols, day, args_key, _a)
    cfg = json.loads(cfg_json)
    return ag.model_predictions(rows, cfg, _study(demo, symbols, day, cfg))


@st.cache_resource(ttl=86400, show_spinner=False, max_entries=6)
def brain_cached(demo, symbols, day, study_key, plan, kind, _cfg):
    """The approved model, refitted once a day on every finished practice signal so far."""
    rows = _study(demo, symbols, day, _cfg)
    b = ag.fit_brain(pd.DataFrame(rows), plan, kind) if rows else None
    if b is not None and b.ok:
        get_store(demo).log("Coach", "training", f"{ag.BRAINS[kind]} refitted on {b.n} practice signals "
                            f"(base win rate {b.p0 * 100:.0f}%)", dkey=f"brain|{day}|{kind}|{plan}|{study_key}")
    return b


@st.cache_resource(ttl=86400, show_spinner=False, max_entries=4)
def exit_picker_cached(demo, symbols, day, args_key, plan, _cfg, _a):
    """The Exit agent's per-trade model: tested walk-forward on earlier days, then refitted once a day on every
    finished trade. Used live only while the test shows it beats the single exit policy."""
    rows, _, _ = history_cached(demo, symbols, day, args_key, _a)
    xp_ = ag.fit_exit_picker(rows, _cfg)
    get_store(demo).log("Exit", "training", ("Per-trade exit model is live: " if xp_["live"] else
                                             "Per-trade exit model not used yet: ") + xp_["why"],
                        dkey=f"exitmodel|{day}|{plan}|{args_key}|{xp_['live']}")
    return xp_


@st.cache_data(ttl=3600, show_spinner=False, max_entries=24)
@cb.track("Scorecard")
def scorecard_cached(demo, symbols, day, args_key, cfg_json, risk_rs, live_token, _a, lab=False):
    rows, corr, stats = history_cached(demo, symbols, day, args_key, _a)
    cfg = json.loads(cfg_json)
    mcfg = json.dumps({k: cfg[k] for k in ag.ENGINE_KEYS + ["exit_policy", "paper_window_min"] if k in cfg}, sort_keys=True)
    mp = (model_preds_cached(demo, symbols, day, args_key, ag.plan_key(cfg), mcfg, _a)
          if rows and (lab or cfg.get("coach_model", "bucket") != "bucket") else None)
    store = get_store(demo)
    tr = store.trades()
    live = tr[tr.source == "live"] if not tr.empty else tr
    ev = ag.sentinel_evidence(store.sentinel_list(), pd.DataFrame(stats))
    return ag.scorecard(rows, cfg, live, corr, risk_rs, sentinel_ev=ev, mp=mp)


def now_ist():
    return pd.Timestamp.now(tz=ce.IST)


@st.cache_data(ttl=3600, show_spinner=False, max_entries=4)
def distill_audit(demo, hour):
    """Hourly: turn the 7-day audit log into daily digests kept 180 days, then read the trends back.
    The oldest day in the log is skipped — retention has already trimmed it, and a partial digest would
    overwrite the complete one written earlier."""
    store = get_store(demo)
    first_full = str((now_ist() - pd.Timedelta(days=EVENT_DAYS - 1)).date())
    rows = [r for r in ln.distill_events(store.events()) if r["day"] >= first_full]
    if rows:
        store.memory_upsert("audit", "all", rows)
    return ln.audit_trends(store.memory_list("audit", "all"), today=now_ist().tz_localize(None))


@st.cache_data(ttl=1800, show_spinner=False, max_entries=2)
def health_last(demo):
    """Latest result of tools/stocklab_health.py (kv 'health_log'), or None."""
    try:
        log = get_store(demo).kv_get("health_log", []) or []
        return log[-1] if log else None
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False, max_entries=4)
def store_memory_stats(demo, token):
    return get_store(demo).memory_stats()


def score_for(cfg, demo, token, lab=False):
    """Scorecard for any settings — the engine, paper account and watchlist come from the settings themselves."""
    a_ = ag.engine_args(cfg)
    sy = tuple(sorted({str(x).strip().upper() for x in cfg["watchlist"] if str(x).strip()}))
    return scorecard_cached(demo, sy, f"{now_ist():%Y-%m-%d}", ag.engine_key(cfg), json.dumps(cfg, sort_keys=True),
                            a_.capital * a_.risk_pct / 100, token, a_, lab=lab)


def load_cfg(store):
    """Shared settings. If the database cannot be read, run on defaults for this visit WITHOUT writing them —
    writing defaults during an outage would overwrite the real, reviewer-approved settings and their history."""
    try:
        state = store.kv_get("agent_config", strict=True)
    except StoreError:
        p = ag.merged({})
        return dict(version=0, active=p, history=[], offline=True)
    if not state or "active" not in state:
        p = ag.merged({})
        state = dict(version=1, active=p, history=[dict(version=1, ts=now_ist().isoformat(), by="system",
                                                        note="Initial default settings", change={}, params=p)])
        store.kv_set("agent_config", state)
    state["active"] = ag.merged(state["active"])
    return state


def save_cfg(store, state, params, note, by, change):
    if state.get("offline"):
        st.error("Settings were not saved: the database could not be read when this page loaded, so saving now "
                 "could overwrite the approved settings. Reload the page once storage is back.")
        st.stop()
    v = int(state["version"]) + 1
    params = ag.merged(params)
    change = change or {}
    if "strategy" in change:                  # choosing a strategy by hand takes the decision back from the panel
        if "panel" not in change:
            params["panel"] = False
    else:                                     # the panel's daily pick is never saved as the approved strategy
        params["strategy"] = state["active"].get("strategy")
    params["race"] = None                     # the armed specialists are rebuilt every morning, never saved
    hist = (state.get("history") or []) + [dict(version=v, ts=now_ist().isoformat(), by=by, note=note,
                                                change=change, params=params)]
    if not store.kv_set("agent_config", dict(version=v, active=params, history=hist[-60:])):
        st.error(f"Settings were not saved: {store.last_error}")
        st.stop()
    store.log("Reviewer", "config", f"Settings v{v} by {by}: {note}", detail=dict(change=change, version=v),
              dkey=f"cfg|{v}|{now_ist():%Y%m%d%H%M%S}")
    scorecard_cached.clear()
    return v


def cfg_diff(a, b):
    out = {}
    for k in b:
        if a.get(k) != b.get(k):
            out[k] = b[k] if k != "mults" else {m: v for m, v in b[k].items() if a.get(k, {}).get(m) != v}
    return out


def inr(x, dp=2):
    return "—" if x is None or pd.isna(x) else f"₹{x:,.{dp}f}"


def arrow(v, dp=2, suffix="%", plus=True):
    """▲ / ▼ with colour class."""
    if v is None or pd.isna(v):
        return '<span class="flat">—</span>'
    if abs(v) < 10 ** -dp:
        return f'<span class="flat">• {0:.{dp}f}{suffix}</span>'
    cls, a = ("up", "▲") if v > 0 else ("down", "▼")
    return f'<span class="{cls}">{a} {abs(v):.{dp}f}{suffix}</span>'


def arrow_txt(v, dp=2, suffix="%"):
    if v is None or pd.isna(v):
        return "—"
    if abs(v) < 10 ** -dp:
        return f"• {0:.{dp}f}{suffix}"
    return f'{"▲" if v > 0 else "▼"} {abs(v):.{dp}f}{suffix}'


def market_state(now):
    if now.weekday() >= 5:
        return False, "Market closed · weekend"
    if now.time() < dtime(9, 15):
        return False, "Pre-open · opening range completes 9:30"
    if now.time() <= dtime(15, 30):
        return True, "Market open"
    return False, "Market closed"


def fmt_interval(s):
    if s <= 0:
        return "off"
    return f"{s} sec" if s < 60 else (f"{s // 60} min" if s % 60 == 0 else f"{s / 60:.1f} min")


def kpis(items):
    """items: (label, value, small[, hover note])."""
    cells = "".join(f'<div class="kpi"{ax.tip(t[0]) if t else ""}><label>{html.escape(l)}</label><b>{v}</b>'
                    f'{f"<small>{s}</small>" if s else ""}</div>' for l, v, s, *t in items)
    st.markdown(f'<div class="sl kpis">{cells}</div>', unsafe_allow_html=True)


def shadow_view(today_rows):
    """Shadow book: today's practice trades from every family + the running record by family."""
    hist = STORE.memory_list("shadow", "v1", days=60)
    H = pd.DataFrame([r["data"] for r in hist if r.get("data")]) if hist else pd.DataFrame()
    if not H.empty and "pnl" not in H:
        H["pnl"] = np.nan                       # rows saved before 07 Dec 2026 carry R only
    closed = H[H.status != "OPEN"] if not H.empty else H
    head = f"🧪 Shadow book · {len(today_rows)} today"
    if today_rows:
        _tr = sum(float(x.get("r") or 0) for x in today_rows)
        _tp = sum(float(x.get("pnl") or 0) for x in today_rows)
        head += f" ({_tr:+.1f}R · {'₹' if _tp >= 0 else '−₹'}{abs(_tp):,.0f})"
    if not closed.empty:
        head += f" · {len(closed)} closed, {closed.r.mean():+.2f}R avg"
    with st.expander(head, expanded=False):
        st.caption(f"Practice only — not recommendations. Each family's plain signal (both sides, no market or volume "
                   f"filter, stop ≥ {rs.SHADOW_MINSTOP:g}%, target {rs.SHADOW_RR:g}R, after costs) on the scanned "
                   f"stocks, kept apart from the live book and the agents' records.")
        if today_rows:
            T = pd.DataFrame(today_rows).sort_values("time")
            T["side"] = T.side.map({1: "LONG", -1: "SHORT"})
            for c_ in ("exit", "qty", "pnl"):
                if c_ not in T:
                    T[c_] = np.nan
            st.dataframe(T[["time", "symbol", "code", "side", "entry", "stop", "target", "status", "exit_t", "exit",
                            "qty", "r", "pnl"]]
                         .rename(columns={"code": "family", "exit_t": "exit time", "exit": "exit / last ₹",
                                          "r": "R", "pnl": "P&L ₹"}),
                         hide_index=True, width='stretch')
            st.caption(f"P&L ₹ is after {A.cost_pct:g}% costs, sized like the live book (₹{RISK_RS:,.0f} risk a trade); "
                       f"open trades show their P&L at the last price.")
        else:
            st.markdown('<div class="sl note">No family has signalled on the scanned stocks yet today.</div>',
                        unsafe_allow_html=True)
        if not closed.empty:
            g = closed.assign(win=closed.r > 0).groupby("code").agg(trades=("r", "size"), days=("day", "nunique"),
                                                                     win_pct=("win", "mean"), avg_R=("r", "mean"),
                                                                     total_R=("r", "sum"),
                                                                     pnl_rs=("pnl", "sum"))
            g["win_pct"] = (g.win_pct * 100).round(0)
            st.markdown("**Record by family (closed shadow trades, last 60 days)**")
            st.dataframe(g.sort_values("avg_R", ascending=False).round(2).rename(columns={"pnl_rs": "P&L ₹ (from 07 Dec)"}), width='stretch')


def section(title, aside=""):
    st.markdown(f'<div class="sl sh">{html.escape(title)}<span>{aside}</span></div>', unsafe_allow_html=True)


def intraday_chart(g, row):
    tp = (g.High + g.Low + g.Close) / 3
    vwap = (tp * g.Volume).cumsum() / g.Volume.cumsum().replace(0, np.nan)
    fig = go.Figure()
    fig.add_trace(go.Candlestick(x=g.index, open=g.Open, high=g.High, low=g.Low, close=g.Close, name="Price",
                                 increasing=dict(line=dict(color=UP), fillcolor=UP),
                                 decreasing=dict(line=dict(color=DOWN), fillcolor=DOWN)))
    fig.add_trace(go.Scatter(x=g.index, y=vwap, name="VWAP", line=dict(color="#6d28d9", width=1.8)))
    lines = [("OR high", row.or_high, "#8a8a8a", "dot"), ("OR low", row.or_low, "#8a8a8a", "dot")]
    if not pd.isna(row.entry):
        lines += [("Entry", row.entry, "#1f5f99", "solid"), ("Stop", row.stop, DOWN, "dash"),
                  ("Target", row.target, UP, "dash")]
    keys = [y for n, y, *_ in lines if not n.startswith("OR")]
    gap = (g.High.max() - g.Low.min()) * 0.035
    for name, y, col, dash in lines:
        clash = name.startswith("OR") and any(abs(y - k) < gap for k in keys)
        fig.add_hline(y=y, line=dict(color=col, dash=dash, width=1.2),
                      annotation_text=None if clash else f"{name} {y:,.2f}",
                      annotation_position="right", annotation_font=dict(size=10, color=col))
    if row.signal_time is not None and not pd.isna(row.entry):
        fig.add_trace(go.Scatter(x=[row.signal_time], y=[row.entry], mode="markers", name="Signal",
                                 marker=dict(symbol="triangle-up" if row.side == 1 else "triangle-down",
                                             size=14, color=UP if row.side == 1 else DOWN,
                                             line=dict(color="#fff", width=1.5))))
    fig.update_layout(height=360, margin=dict(l=8, r=78, t=8, b=8), xaxis_rangeslider_visible=False,
                      legend=dict(orientation="h", y=1.1, font=dict(size=11)), template="plotly_white",
                      font=dict(family="Libre Franklin, sans-serif"), hovermode="x unified")
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#eeeeea")
    return fig


def signal_card(r, exit_time, agt=None):
    side_cls = "long" if r.side == 1 else "short"
    side_txt = "▲ Long" if r.side == 1 else "▼ Short"
    st_txt = str(r.status)
    risk_ps = abs(r.entry - r.stop)
    if st_txt == "OPEN":
        st_cls = "open"
    else:
        _rr = (r.exit_price - r.entry) * r.side / risk_ps if risk_ps and not pd.isna(r.exit_price) else 0
        st_cls = "win" if _rr > 0.05 else "loss" if _rr < -0.05 else "time"
    st_icon = {"open": "●", "win": "✓", "loss": "✕", "time": "■"}[st_cls]
    qty = 0 if pd.isna(r.qty) else int(r.qty)
    # where price is now (or where it exited) on the stop → target track
    ref = r.last if st_cls == "open" or pd.isna(r.exit_price) else r.exit_price
    span = (r.target - r.stop)
    pos = float(np.clip((ref - r.stop) / span, 0, 1)) if span else 0.5
    epos = float(np.clip((r.entry - r.stop) / span, 0, 1)) if span else 0.5
    rmult = (ref - r.entry) * r.side / risk_ps if risk_ps else 0
    now_col = UP if rmult > 0 else DOWN if rmult < 0 else "#555"
    ref_lab = "Now" if st_cls == "open" else "Exit"
    stop_pct = (r.stop / r.entry - 1) * 100
    tgt_pct = (r.target / r.entry - 1) * 100
    if agt and agt.get("exit_r") is not None and st_cls != "open":
        rmult = agt["exit_r"]
    if st_cls == "open":
        foot = (f"Exit at the stop, the target, or {exit_time} — whichever comes first. "
                f"Running <b class='{'up' if rmult >= 0 else 'down'}'>{rmult:+.2f}R</b> "
                f"(₹{(ref - r.entry) * r.side * qty:+,.0f} on {qty:,} shares, before costs).")
    else:
        foot = (f"Closed at <b class='num'>{inr(r.exit_price)}</b> → "
                f"<b class='{'up' if rmult >= 0 else 'down'}'>{rmult:+.2f}R · ₹{(ref - r.entry) * r.side * qty:+,.0f}</b> before costs.")
    h = (f'<div class="sl card {side_cls}">'
         f'<div class="card-h"><div><span class="sym">{html.escape(r.symbol)}</span>'
         f'<span class="chip {side_cls}">{side_txt}</span><span class="chip setup" title="{html.escape(str(getattr(r, "strategy", "") or ""))}">{html.escape(r.setup)}</span>'
         + ('<span class="chip practice">PRACTICE ONLY</span>' if PRACTICE else '') + '</div>'
         f'<span class="chip {st_cls}">{st_icon} {html.escape(st_txt)}</span></div>'
         f'<div class="px">Last <span class="num">{inr(r.last)}</span> {arrow(r.chg_pct)} on the day · '
         + (f'<b>{"Practice " if PRACTICE else ""}{"BUY" if r.side == 1 else "SELL"}</b> at {r.signal_time:%H:%M} · '
            + (f'close by <b>{agt["deadline"]:%H:%M}</b> unless stop/target hits first' if agt and agt.get("deadline") is not None
               else 'hold to stop, target or 15:15') if agt else f'signal {r.signal_time:%H:%M}')
         + '</div>'
         f'<div class="lv">'
         f'<div><label>Entry</label><b class="num">{inr(r.entry)}</b></div>'
         f'<div><label>Stop-loss</label><b class="num down">{inr(r.stop)}</b><small>{arrow(stop_pct)}</small></div>'
         f'<div><label>Target</label><b class="num up">{inr(r.target)}</b><small>{arrow(tgt_pct)}</small></div>'
         f'<div><label>Quantity</label><b class="num">{qty:,}</b></div>'
         f'<div><label>Risk</label><b class="num">{inr(risk_ps * qty, 0)}</b></div></div>'
         f'<div class="track" style="--e:{epos * 100:.0f}%"><div class="bar"></div>'
         f'<div class="tick" style="left:{epos * 100:.1f}%"></div>'
         f'<div class="lab" style="left:{epos * 100:.1f}%">Entry</div>'
         f'<div class="now" style="left:{pos * 100:.1f}%;background:{now_col}"></div></div>'
         f'<div class="tl"><span class="down">Stop {inr(r.stop)}</span>'
         f'<span style="color:{now_col}">{ref_lab} {inr(ref)}</span><span class="up">Target {inr(r.target)}</span></div>'
         f'<div class="foot">{foot}</div>{agent_strip(agt)}</div>')
    st.markdown(h, unsafe_allow_html=True)


BRAIN_SHORT = {"logit": "logistic", "gbm": "boosted trees", "dnn": "neural net", "ensemble": "ensemble"}


def agent_strip(a):
    if not a:
        return ""
    chips = []
    al = a["align"]
    chips.append(f'<span class="ag {"good" if al == "with" else "bad" if al == "against" else ""}">'
                 f'<i>Pulse · {html.escape(a["m_at"]["regime"])} ×{a.get("size_mult", 1):g}</i>'
                 f'{"▲ with market" if al == "with" else "▼ against market" if al == "against" else "• market neutral"}</span>')
    lv = a["sentinel"]
    chips.append(f'<span class="ag {"bad" if lv == "HIGH" else "warn" if lv == "WATCH" else "good" if lv == "CLEAR" else ""}">'
                 f'<i>Sentinel</i>{"⚠ " if lv == "HIGH" else ""}'
                 f'{lv.title() if lv in ("HIGH", "WATCH", "CLEAR") else "not checked"}</span>')
    sc = a["coach"]
    if sc.get("conf") is not None:
        v = sc["verdict"]
        chips.append(f'<span class="ag {"good" if v == "Favourable" else "bad" if v == "Caution" else ""}"><i>Coach'
                     f'{" · " + BRAIN_SHORT.get(sc.get("model"), "") if sc.get("model") not in (None, "bucket") else ""}</i>'
                     f'{sc["conf"] * 100:.0f}% win odds · {v}</span>')
    else:
        chips.append('<span class="ag"><i>Coach</i>learning</span>')
    if a.get("exp_r") is not None:
        er = a["exp_r"]
        chips.append(f'<span class="ag {"good" if er > 0.05 else "bad" if er < 0 else ""}"><i>Expected</i>'
                     f'{er:+.2f}R ≈ {"₹" if er >= 0 else "−₹"}{abs(er) * a["risk_rs"]:,.0f}</span>')
    ex = a["exit"]
    chips.append(f'<span class="ag"><i>Exit · {html.escape(a["policy"])}</i>'
                 + (f'stop now {inr(ex["stop_now"])}' if a["is_open"] else html.escape(a["status"])) + '</span>')
    p_ = a.get("paper")
    if p_:
        if p_["status"] == "SKIPPED":
            chips.append(f'<span class="ag"><i>📝 Paper</i>skipped · would be {p_["r"]:+.2f}R</span>')
        else:
            chips.append(f'<span class="ag {"good" if p_["r"] > 0.05 else "bad" if p_["r"] < -0.05 else ""}"><i>📝 Paper</i>'
                         f'{p_["status"].lower()} {p_["r"]:+.2f}R · {"₹" if p_["pnl"] >= 0 else "−₹"}{abs(p_["pnl"]):,.0f}</span>')
    v = a["risk_verdict"]
    chips.append(f'<span class="ag {"bad" if v == "BLOCK" else "warn" if v == "REDUCE" else "good"}"><i>Risk</i>'
                 f'{v} · qty {a["qty_final"]:,}</span>')
    pm = f'<div class="pm"><b>Coach post-mortem:</b> {html.escape(a["pm"]["primary"])}</div>' if a.get("pm") else ""
    return f'<div class="agents">{"".join(chips)}</div>{pm}'


# ============================================================================ carbon index (CodeCarbon, live)
@st.cache_resource
def _carbon_flush_state():
    return dict(t=time.time(), lock=__import__("threading").Lock())


def carbon_flush(store, every_s=300):
    """Save this server's finished agent runs to the store's daily carbon log at most every `every_s` seconds."""
    fs = _carbon_flush_state()
    if time.time() - fs["t"] < every_s or not fs["lock"].acquire(blocking=False):
        return
    try:
        fs["t"] = time.time()
        cb.flush(store)
    finally:
        fs["lock"].release()


@st.cache_data(ttl=60, show_spinner=False)
def carbon_log_cached(demo, tick):
    return get_store(demo).kv_get("carbon_log", []) or []


def carbon_strip_html(sm, running=None):
    if not sm["runs"]:
        head = '<span class="gr gx">–</span><span>Carbon Index · waiting for the first agent run on this server</span>'
    else:
        head = (f'<span class="ci">{sm["index"]:.0f}</span><span class="gr g{sm["grade"]}">{sm["grade"]}</span>'
                f'<span><b>Carbon Index</b> · {sm["label"]} · <b>{cb.fmt_g(sm["g_per_run"])}</b> CO₂e per agent run '
                f'<small>({sm["runs"]} run{"s" if sm["runs"] != 1 else ""} today: {cb.fmt_g(sm["g_local"])} measured by '
                f'CodeCarbon + {cb.fmt_g(sm["g_llm"])} estimated for LLM calls)</small></span>')
    now_ = ", ".join("%s %.0fs" % (r_["agent"], r_["secs"]) for r_ in (running or []))
    run_ = f'<small>⏳ running now: {html.escape(now_)}</small>' if now_ else ""
    return f'<div class="sl co2">🌱 {head}{run_}</div>'


@st.fragment(run_every="5s")
def carbon_live_strip():
    """Live line under the masthead: refreshes every 5 seconds without rerunning the page."""
    snap = cb.snapshot()
    st.markdown(carbon_strip_html(snap["summary"], snap["open"]), unsafe_allow_html=True)
    carbon_flush(STORE)


@st.fragment(run_every="10s")
def carbon_live_detail():
    snap = cb.snapshot()
    sm = snap["summary"]
    st.markdown(carbon_strip_html(sm, snap["open"]), unsafe_allow_html=True)
    kpis([("Carbon Index", f'{sm["index"]:.0f} · {sm["grade"]}' if sm["index"] is not None else "–", sm["label"]),
          ("Per agent run", cb.fmt_g(sm["g_per_run"]), "CO₂e, today on this server"),
          ("Measured locally", cb.fmt_g(sm["g_local"]), f'{sm["kwh_local"] * 1000:,.3f} Wh · CodeCarbon'),
          ("LLM (estimated)", cb.fmt_g(sm["g_llm"]), f'{int(sm["tok_in"]):,} in / {int(sm["tok_out"]):,} out tokens'),
          ("Agent runs", f'{sm["runs"]}', f'{sm["measured_runs"]} measured · {sm["secs"]:,.0f}s compute')])
    if snap["agents"]:
        st.dataframe(pd.DataFrame([{"Agent": a_, "Runs": t_["runs"], "Index": t_["index"], "Grade": t_["grade"],
                                    "g CO₂e / run": t_["g_per_run"], "Local g (measured)": t_["g_local"],
                                    "LLM g (estimated)": t_["g_llm"], "LLM calls": int(t_["llm_calls"]),
                                    "Tokens out": int(t_["tok_out"]), "Seconds": t_["secs"]}
                                   for a_, t_ in snap["agents"]]).round(4), hide_index=True, width="stretch")
        with st.expander("Latest agent runs"):
            st.dataframe(pd.DataFrame([{"Time (IST)": r_["at"][11:], "Agent": r_["agent"], "Index": r_["index"],
                                        "g CO₂e": round(r_["g_total"], 5), "Local g": round(r_["g_local"], 5),
                                        "LLM g": round(r_["g_llm"], 5), "Measured": "yes" if r_["measured"] else "no",
                                        "Models": ", ".join(r_["models"]), "Seconds": r_["secs"]}
                                       for r_ in reversed(snap["runs"][-40:])]), hide_index=True, width="stretch")
    st.caption(snap["status"] + " · refreshes every 10 s")


def carbon_section(demo):
    section("🌱 Carbon Index", "CodeCarbon per agent run · live")
    carbon_live_detail()
    log_ = carbon_log_cached(demo, int(time.time() // 60))
    if log_:
        d_ = pd.DataFrame(log_)
        d_ = d_.groupby("day")[["g_local", "g_llm", "runs"]].sum().reset_index().tail(30)
        d_["index"] = [cb.carbon_index((a + b) / n) if n else None for a, b, n in zip(d_.g_local, d_.g_llm, d_.runs)]
        fig_ = go.Figure()
        fig_.add_bar(x=d_.day, y=d_.g_local, name="Measured locally (CodeCarbon)", marker_color="#1f5f99")
        fig_.add_bar(x=d_.day, y=d_.g_llm, name="LLM calls (estimated)", marker_color="#9a6700")
        fig_.add_scatter(x=d_.day, y=d_["index"], name="Carbon Index (right)", yaxis="y2", mode="lines+markers",
                         line=dict(color="#0f7b3f"))
        fig_.update_layout(barmode="stack", height=280, margin=dict(l=10, r=10, t=10, b=10),
                           yaxis=dict(title="g CO₂e per day"), yaxis2=dict(overlaying="y", side="right", range=[0, 100],
                                                                           title="Index"),
                           legend=dict(orientation="h", y=-0.25), plot_bgcolor="#fff")
        st.plotly_chart(fig_, width="stretch", config={"displayModeBar": False})
        st.caption("Saved daily totals across Stock Lab: this app plus the scheduled pre-market and post-market jobs.")
    with st.expander("What the Carbon Index measures"):
        st.markdown(
            "- **Measured locally (CodeCarbon):** the energy this Python process uses on the server it runs on, during "
            f"each agent run, times the grid carbon intensity of **{cb.CFG['country']}** "
            "(set `CARBON_COUNTRY` in Secrets if the app runs elsewhere).\n"
            "- **LLM calls (estimated):** the models run on the provider's servers, which CodeCarbon cannot see. Each "
            "reply's token count is turned into energy with the GREEN-LLM Index coefficients (8.5×10⁻⁴ Wh per output "
            "token for frontier models, input tokens at one thirtieth of that, mid-tier models such as gpt-oss-120b, "
            "Haiku and Gemini Flash at about a third), at "
            f"**{cb.CFG['llm_grid']:g} gCO₂e/kWh** (global average; `CARBON_LLM_GRID` changes it).\n"
            "- **Carbon Index (0–100):** grams CO₂e per agent run on the GREEN-LLM Index generation-footprint bands: "
            "under 0.05 g = A Regenerative (80+), 0.05–0.5 g = B Efficient, 0.5–2 g = C Acceptable, "
            "2–8 g = D Wasteful, over 8 g = E Critical. Cached results cost nothing and are not counted.\n"
            "- Not included: the hardware's embodied carbon, network transfer, and the market-data servers.")


# ============================================================================ sidebar
with st.sidebar:
    st.markdown('<div class="sl" style="font-weight:800;font-size:18px">Settings</div>', unsafe_allow_html=True)
    demo = st.toggle("Demo data (no market feed)", value=st.query_params.get("demo") == "1",
                     help="Synthetic prices — use to try the app outside market hours.")
    eng_slot = st.container()
    st.caption("AGENTS")
    cfg_slot = st.empty()
    if IS_ADMIN:
        st.caption(f"LLM ({LLM_NAME}, {ag.llm_model('fast')}): connected — richer news reading, explanations and the "
                   "Analyst desk" if API_KEY else "LLM: not set — agents run rule-based. Free: GROQ_API_KEY or GEMINI_API_KEY "
                   "in Secrets.")

STORE = get_store(demo)
CFG_STATE = load_cfg(STORE)
if CFG_STATE.get("offline"):
    st.warning("⚠️ The database did not answer, so this visit runs on default settings and nothing will be saved. "
               + (f"Details in 🗂 Audit log → Storage. ({STORE.last_error})" if IS_ADMIN else ""))
CFG_BASE = CFG_STATE["active"]          # the approved settings, exactly as saved
CFG = CFG_BASE


@st.cache_resource
def _warm_days():
    """Days whose heavy daily caches (history, panel, Scout) have already been built on this server."""
    return set()


_BOOT_DAY = f"{now_ist():%Y-%m-%d}|{int(bool(demo))}"
_BOOT = st.empty()
if _BOOT_DAY not in _warm_days():
    _BOOT.info("⏳ **Preparing today's analysis…** Once a day Stock Lab rebuilds its history, the 9 specialists, "
               "the recommendation panel and Scout's strategy search. This takes 1–3 minutes on the first visit "
               "after midnight IST; later visits open in seconds.")
PANEL = None
try:
    PANEL = panel_for(CFG_BASE, demo)
except Exception as e:                  # the panel must never take the app down
    STORE.log("Selector", "error", f"Panel could not run: {e}", dkey=f"panel-err|{now_ist():%Y%m%d%H}")
RACE = bool(CFG_BASE.get("panel") and CFG_BASE.get("panel_mode", "race") == "race")
# Panel on but nothing to trade (not built yet, failed, or nothing reliably positive): stand aside. The engine below
# still runs the classic scan for the screen, but none of it is journaled, paper-traded or counted.
STAND_ASIDE = rs.panel_stands_aside(CFG_BASE, PANEL)
if CFG_BASE.get("panel") and PANEL:
    # first-to-fire: every armed specialist watches the focus stocks; the earliest signal on a stock is traded.
    # Selector: today's pick drives the engine. Neither is saved (see rs.live_overlay).
    CFG = ag.merged({**CFG_BASE, **rs.live_overlay(CFG_BASE, PANEL)})
# The signal engine, paper account and watchlist are shared settings (versioned, reviewer-approved), so the
# trade log, the Coach's training and every visitor's screen describe the same system.
A = ag.engine_args(CFG)
symbols = tuple(sorted({str(x).strip().upper() for x in CFG["watchlist"] if str(x).strip()}))
RISK_RS = A.capital * A.risk_pct / 100
ARGS_KEY = ag.engine_key(CFG)               # exact engine settings — keys today's caches
ENG_ID = ln.eng_id(ag.learning_key(CFG, CFG_BASE))   # stable across the panel's daily re-tuning — keys memory
PLAN = ag.plan_key(CFG)
VETO = None
if CFG.get("vetoes", True):
    try:
        VETO = veto_cached(demo, symbols, f"{now_ist():%Y-%m-%d}", ARGS_KEY, json.dumps(CFG, sort_keys=True, default=str), A)
    except Exception as e:             # the audit must never take the app down; the vetoes then simply stay on
        STORE.log("Risk", "error", f"Veto audit could not run: {e}", dkey=f"veto-err|{now_ist():%Y%m%d%H}")
VETO_RELEASED = list((VETO or {}).get("released", []))


@st.cache_data(ttl=86400, show_spinner=False, max_entries=4)
def record_engines(sig, study, cfg_json, day):
    """Once a day (or when they change): tell the history backfill (tools/stocklab_backfill.py) exactly which
    settings and engine ids the agents read their memory under."""
    try:
        return bool(STORE.kv_set("learning_engines", dict(sig=sig, study=study, cfg=json.loads(cfg_json), day=day)))
    except Exception:
        return False


if not demo and not CFG_STATE.get("offline"):
    record_engines(ENG_ID, ln.eng_id("study|" + ag.study_key(ag.study_args(CFG))), json.dumps(CFG, sort_keys=True),
                   f"{now_ist():%Y-%m-%d}")
ENGINE_SETUPS = ([a_["name"] for a_ in CFG["race"]] if CFG.get("race") else
                 [rs.FAMILIES[CFG["strategy"]["fam"]][0]] if CFG.get("strategy") else ["ORB", "VWAP"])
FOCUS_N = int(CFG.get("focus_n") or 0) if CFG.get("race") else 0
with eng_slot:
    st.caption("SHARED SETTINGS · v%s" % CFG_STATE["version"])
    _hl = health_last(demo) if IS_ADMIN else None
    if _hl:
        _bad = [r["check"] for r in _hl.get("rows", []) if r.get("status") == "fail"]
        st.caption(f"🩺 Health {_hl.get('day', '')}: " + ("all checks passed" if not _bad else
                   f"{len(_bad)} issue(s) — {', '.join(_bad)}"))
    st.markdown(
        f'<div class="sl" style="font-size:12.5px;line-height:1.6;color:#333">'
        f'Paper capital <b>₹{A.capital:,.0f}</b> · risk <b>{A.risk_pct:g}%</b> per trade<br>'
        + (f'Signal engine <b>🏛️ First to fire</b> → <b>{len(CFG["race"])}</b> specialists armed '
           f'({html.escape(", ".join(a_["name"] for a_ in CFG["race"]))}) on the top <b>{FOCUS_N or "all"}</b> Nifty stocks<br>'
           f'Costs <b>{A.cost_pct:g}%</b><br>' if CFG.get("race") else
           f'Signal engine <b>🏛️ First to fire</b> → no specialist armed today — <b>standing aside</b> (no trades logged)<br>'
           f'Costs <b>{A.cost_pct:g}%</b><br>' if RACE else
           f'Signal engine <b>🏛️ Recommendation panel</b> → today <b>{html.escape(PANEL["pick"]["label"]) if PANEL and PANEL["pick"] else "standing aside (no trades logged)"}</b><br>'
           f'Costs <b>{A.cost_pct:g}%</b><br>' if CFG_BASE.get("panel") else
           f'Signal engine <b>🔭 {html.escape(rs.label(CFG["strategy"]))}</b> (Scout strategy)<br>'
           f'Costs <b>{A.cost_pct:g}%</b>' + (f' · min stop <b>{A.min_stop_pct:g}%</b>' if A.min_stop_pct else '') + '<br>' if CFG.get("strategy") else
           f'Setups <b>{ {"both": "ORB + VWAP", "orb": "ORB", "vwap": "VWAP"}[A.setup] }</b> · shorts <b>{"on" if A.shorts else "off"}</b><br>'
           f'Target <b>{A.rr:g}× risk</b> · min rel. volume <b>{A.min_relvol:g}×</b> · costs <b>{A.cost_pct:g}%</b>'
           + (f' · min stop <b>{A.min_stop_pct:g}%</b>' if A.min_stop_pct else '') + '<br>') +
        f'Watchlist <b>{len(symbols)}</b> stocks · exposure cap <b>{CFG["max_exposure_x"]:g}×</b></div>',
        unsafe_allow_html=True)
    st.caption("These are the same for everyone. " + ("A reviewer changes them in 🎯 Agent scores → Fine-tune."
                                                         if IS_ADMIN else "Only a reviewer can change them."))
def admin_gate(where):
    """Reviewer PIN gate shared by tabs. Returns True when changes are allowed."""
    if not ADMIN_PIN or IS_ADMIN:
        return True
    c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
    pin = c1.text_input("Reviewer PIN", type="password", key=f"pin_{where}")
    if c2.button("Unlock", key=f"unlock_{where}", width="stretch"):
        st.session_state.admin_ok = pin == str(ADMIN_PIN)
        st.rerun()
    return False
cfg_slot.caption(f"Agent settings v{CFG_STATE['version']} · exit: {CFG['exit_policy']} · Coach filter "
                 f"{'on' if CFG['coach_filter'] else 'off'} · " + ("review in 🎯 Agent scores" if IS_ADMIN else "see 🎯 Agents"))

# ============================================================================ text size
FONT_ZOOM = {"s": 0.9, "m": 1.0, "l": 1.18}
EMBEDDED = st.query_params.get("src") == "aishorts"
_fq = st.query_params.get("font", "m")
st.session_state.setdefault("font", _fq if _fq in FONT_ZOOM else "m")
with st.sidebar:
    _f = st.radio("Text size", ["s", "m", "l"], horizontal=True, key="font",
                  format_func={"s": "Small", "m": "Medium", "l": "Large"}.get,
                  help="Saved in the page address, so bookmarks and the aishorts.biz page keep your choice.")
    # ---------------- admin: full view (every tab) after sign-in with an admin email or the reviewer PIN
    with st.expander("🔐 Admin" + (" · full view on" if IS_ADMIN and (ADMIN_PIN or AUTH_SET) else ""), expanded=False):
        if USER_EMAIL:
            st.caption(f"Signed in as {USER_EMAIL}" + (" · admin" if IS_ADMIN else " · not an admin account"))
            if st.button("Sign out", key="adm_logout", width="stretch"):
                st.logout()
        elif AUTH_SET:
            if st.button("Sign in with Google", key="adm_login", width="stretch"):
                st.login()
        if ADMIN_PIN and not st.session_state.get("admin_ok"):
            _pin = st.text_input("Reviewer PIN", type="password", key="pin_sidebar")
            if st.button("Unlock full view", key="unlock_sidebar", width="stretch"):
                st.session_state.admin_ok = _pin == str(ADMIN_PIN)
                if not st.session_state.admin_ok:
                    st.session_state.pin_bad = True
                st.rerun()
            if st.session_state.pop("pin_bad", False):
                st.caption("That PIN did not match.")
        elif ADMIN_PIN and st.session_state.get("admin_ok"):
            if st.button("Lock (back to the simple view)", key="lock_sidebar", width="stretch"):
                st.session_state.admin_ok = False
                st.rerun()
        if not ADMIN_PIN and not AUTH_SET:
            st.caption("No reviewer PIN or sign-in is set, so everyone sees every tab. Add ADMIN_PIN, or an [auth] "
                       "section for Google sign-in, in Secrets to give general users the simple view.")
        elif not IS_ADMIN:
            st.caption("The simple view shows what most people need. Admins see every tab.")
if st.query_params.get("font") != _f:
    st.query_params["font"] = _f
if FONT_ZOOM[_f] != 1.0:
    st.markdown(f"""<style>
    [data-testid="stMainBlockContainer"], [data-testid="stSidebarContent"] {{ zoom: {FONT_ZOOM[_f]}; }}
    </style>""", unsafe_allow_html=True)

# ============================================================================ masthead
st.markdown(
    ('' if EMBEDDED else
     '<div class="sl mast"><div><span class="brand">Stock Lab</span><span class="beta">Beta · Under trials</span></div>'
     '<div class="mast-r">CHEETAH engine · NSE · AIShorts</div></div>')
    + ('<div class="dek">Rule-based setups with entry, stop and target. Settings: tap <b>›</b> top-left.</div>'
       if EMBEDDED else
       '<div class="dek">Rule-based setups with entry, stop and target. Educational tool — not investment advice. '
       'Prices can lag a few minutes; confirm on your broker\'s chart. Settings: tap <b>›</b> top-left.</div>'),
    unsafe_allow_html=True)
if demo:
    st.info("Demo mode: synthetic prices. Switch it off in Settings for the live market feed.")
st.markdown(ax.TIP_CSS, unsafe_allow_html=True)       # hover notes (data-tip) and the compact hover tables
carbon_live_strip()

# ============================================================================ Intraday / Swing switch
# Each visitor picks a trading style; it is kept in the page address (?mode=swing), so a bookmark keeps it. Intraday is
# today's app, unchanged. Swing shows daily-chart screens and runs the swing agents (swing_mode.py, swing_proof.py).
_mq = st.query_params.get("mode", "intraday")
if st.session_state.get("mode") not in smode.MODES:
    st.session_state["mode"] = _mq if _mq in smode.MODES else "intraday"
st.segmented_control("Trading style", list(smode.MODES), format_func=smode.MODES.get, key="mode",
                     label_visibility="collapsed",
                     help="Intraday: 5-minute setups opened and closed the same day. Swing: daily-chart setups held "
                          "for days to weeks, entered at the next open.")
MODE = st.session_state.get("mode") if st.session_state.get("mode") in smode.MODES else "intraday"
if st.query_params.get("mode", "intraday") != MODE:
    st.query_params["mode"] = MODE
st.markdown('<style>.st-key-sl_hidden_intraday{display:none !important}</style>', unsafe_allow_html=True)



def practice_status():
    """(practice_only, reason). Signals are labelled practice-only unless what is live has a positive tested record."""
    try:
        if RACE:
            if not PANEL:
                return True, "the recommendation panel needs more sessions before specialists can be armed"
            if not PANEL.get("armed"):
                if PANEL.get("proof_on") and not PANEL.get("n_live"):
                    return True, ("no specialist has passed the proof yet (an edge on unseen days that is likely real "
                                  "and at least twice its costs), so none is armed today")
                return True, "no specialist has a reliably positive recent record, so none is armed today"
            r_ = PANEL["race"]
            if not rs.race_trusted(PANEL):
                return True, (f"first-to-fire has {r_['n']} capped trades on days it was not tuned on "
                              f"({r_['exp']:+.2f}R each) — it needs 20 and a positive average before its signals "
                              "count as recommendations" if r_["n"] else "first-to-fire has no walk-forward trades yet")
            return False, ""
        if CFG_BASE.get("panel"):
            if not PANEL:
                return True, "the recommendation panel needs more sessions before it can pick"
            if not PANEL["pick"]:
                return True, "the Selector is standing aside today — no specialist has a reliably positive recent record"
            r_ = PANEL["record"]
            if not rs.panel_trusted(PANEL):
                if not r_["n"]:
                    return True, "the panel has no walk-forward trades yet"
                if r_["n"] < 20:
                    return True, (f"the panel has only {r_['n']} trades on days it was not tuned on "
                                  f"({r_['exp']:+.2f}R each) — it needs 20 before its picks count as recommendations")
                return True, f"the panel's walk-forward record is negative ({r_['n']} trades, {r_['exp']:+.2f}R each)"
            return False, ""
        b_ = (PANEL or {}).get("base") or {}
        if b_.get("ladder") and b_["ladder"] != "live":
            return True, ("the classic engine has not passed the proof on unseen days: "
                          + "; ".join(b_.get("ladder_why") or []))
        sc_ = score_for(CFG, demo, st.session_state.get("tok", 0) // 10, lab=True)
        if not sc_:
            return True, "there is not enough history to test the signal engine yet"
        m_ = sc_["system"]
        if m_["trades"] < 30 or not (m_["exp"] > 0):
            return True, (f"on recent sessions the signals, with every agent applied, averaged {m_['exp']:+.2f}R per trade "
                          f"over {m_['trades']} trades" if m_["trades"] else "no trades passed the agents on recent sessions")
        return False, ""
    except Exception as e:
        return True, f"the engine could not be tested ({type(e).__name__})"


PRACTICE, PRACTICE_WHY = practice_status()

_TABS = ax.visible_tabs(IS_ADMIN, MODE)
_TAB = dict(zip([k for k, _ in _TABS], st.tabs([lab for _, lab in _TABS])))
TAB_LABEL = dict(_TABS)
if MODE == "swing":
    # The intraday tabs still run, unseen, so the intraday engine, paper trades and learning behave exactly as before;
    # the admin-only intraday tabs are skipped (they are already guarded).
    _HIDDEN = st.container(key="sl_hidden_intraday")
    for _k in ("i", "t", "g", "s"):
        _TAB[_k] = _HIDDEN.container()
tab_home = _TAB.get("home")      # simple view's landing dashboard; filled at the end, once every tab has run
DASH = {}                        # each tab leaves a short summary here for the dashboard
# Tabs this session may not see are None: their code below is skipped, so nothing of them reaches the browser.
tab_i, tab_t, tab_r, tab_p, tab_q, tab_d, tab_g, tab_b, tab_s, tab_gold, tab_a = (
    _TAB.get(k) for k in ("i", "t", "r", "p", "q", "d", "g", "b", "s", "gold", "a"))

# ============================================================================ intraday
REFRESH = {"Off": 0, "30 seconds": 30, "1 minute": 60, "2 minutes": 120, "5 minutes": 300,
           "10 minutes": 600, "15 minutes": 900, "Custom…": -1}

with tab_i:
    ss = st.session_state
    ss.setdefault("tok", 0)
    ss.setdefault("tok_t", time.time())
    custom = st.session_state.get("refresh_choice") == "Custom…"
    cols = st.columns([2, 1.3, 1] if custom else [2, 1], vertical_alignment="bottom")
    choice = cols[0].selectbox("Auto-refresh", list(REFRESH), index=3, key="refresh_choice",
                               help="How often to pull fresh prices. New 5-minute bars arrive every 5 minutes; "
                                    "faster refresh updates the latest price inside the current bar.")
    interval = REFRESH[choice]
    if interval == -1:
        mins = cols[1].number_input("Every (minutes)", 0.5, 120.0, 3.0, 0.5, key="refresh_custom")
        interval = int(mins * 60)
    c3 = cols[-1]
    if c3.button("↻ Refresh now", width="stretch"):
        ss.tok += 1
        ss.tok_t = time.time()

    def intraday_view():
        now_t = time.time()
        if interval > 0 and now_t - ss.tok_t >= interval * 0.9:
            ss.tok += 1
            ss.tok_t = now_t
        with st.spinner("Pulling the latest 5-minute bars…"):
            data, fetched = fetch_intraday(symbols, demo, 15, f"{ss.tok}-{int(ss.tok_t // 60)}")
        now = pd.Timestamp.now(tz=ce.IST)
        is_open, mkt_txt = market_state(now)
        if demo:
            is_open, mkt_txt = True, "Demo session"
        if not data:
            st.error("No data returned. Check the symbols or tap Refresh in a minute.")
            return
        ss.of_data, ss.of_open = data, is_open          # read by the order-flow picks in 🧾 Proof cards
        if CFG.get("nse_live_bars") and not demo and is_open and nsemcp.CFG["enabled"]:
            # NSE Live snapshots each cycle → approximate bars for the minutes Yahoo has not delivered yet
            try:
                snaps = ss.get("nse_snaps") or {}
                today_ = now.tz_localize(None).normalize()
                for s_, q_ in nsemcp.live_quotes(list(data)).items():
                    lst_ = [x for x in snaps.get(s_, []) if x["t"] >= today_]
                    if not lst_ or q_["t"] > lst_[-1]["t"]:
                        lst_.append(q_)
                    snaps[s_] = lst_[-200:]
                ss.nse_snaps = snaps
                data, n_live = ce.patch_live_bars(data, snaps, now.tz_localize(None))
                if n_live:
                    st.caption(f"📡 NSE Live filled {n_live} five-minute bar(s) Yahoo had not delivered yet (approximate; "
                               "replaced by Yahoo's bars when they arrive).")
            except Exception as e_:
                st.caption(f"📡 NSE Live bars skipped this refresh ({type(e_).__name__}).")
        if A.strategy or A.race:    # strategies with a Nifty filter need today's index bars
            A.idx_bars = fetch_index_cached(demo, 0 if demo else f"{ss.tok}-{int(ss.tok_t // 60)}").get("intraday")
        A.breadth = rs.breadth_by_day(data)    # whole watchlist, before the focus cut: market breadth
        scan_data = data
        if FOCUS_N:                     # phase 1: first-to-fire trades only the top Nifty heavyweights
            fs_ = set(rs.focus_symbols(list(data), FOCUS_N))
            scan_data = {k: v for k, v in data.items() if k in fs_}
        S, bars = ce.run_scan(scan_data, A)
        if S.empty:
            # Early in a session the scan has nothing to read yet: the engine wants the opening
            # range plus a few bars (longer when a Scout strategy is approved). Say so, with the
            # time it will start, instead of reporting missing history.
            day, got, need = ce.session_progress(data, A)
            if day is not None and got < need:
                ready = (pd.Timestamp.combine(day, dtime(9, 15)) + pd.Timedelta(minutes=5 * need))
                kind = ("the armed strategies" if getattr(A, "race", None) else
                        "the approved Scout strategy" if getattr(A, "strategy", None) else "the scan")
                st.info(f"Session of {day:%d %b} has just opened: {got} of {need} five-minute bars so far. "
                        f"{kind[0].upper() + kind[1:]} starts reading at about {ready:%H:%M} IST "
                        f"(Yahoo bars can lag a few minutes). "
                        + ("This panel refreshes on its own." if interval > 0 else "Tap Refresh now to check again."))
                morning.render(st, data, now.date())
            else:
                st.error("Not enough history to scan.")
            ss.dash_today = dict(market=mkt_txt, at=fetched, n=0, open=0, note="The session has just opened; signals "
                                 "start once enough five-minute bars are in.")
            return
        if not demo and now.weekday() < 5 and now.time() < dtime(10, 30):
            with st.expander("🌅 Morning setup · watchlist and 9:15 candle levels", expanded=now.time() < dtime(9, 30)):
                morning.render(st, data, now.date())
        last_bar = pd.to_datetime(S.last_bar).max()
        nxt = (f"Next <b>{(fetched + pd.Timedelta(seconds=interval)):%H:%M:%S}</b> (every {fmt_interval(interval)})"
               if interval > 0 else "Auto-refresh <b>off</b>")
        st.markdown(
            f'<div class="sl status"><span><span class="dot {"live" if is_open else "closed"}"></span>'
            f'<b>{mkt_txt}</b></span>'
            f'<span>Last refreshed <b class="num">{fetched:%H:%M:%S} IST</b> · {fetched:%d %b}</span>'
            f'<span>Latest bar <b class="num">{last_bar:%H:%M}</b></span><span>{nxt}</span></div>',
            unsafe_allow_html=True)

        sig = S[S.setup.notna()].copy()
        if STAND_ASIDE and len(sig):
            st.markdown(f'<div class="sl note">🏛️ The panel has nothing armed for this visit, so Stock Lab is standing aside: '
                        f'{len(sig)} classic-engine signal(s) are not traded, journaled or paper-logged.</div>',
                        unsafe_allow_html=True)
            sig = sig.iloc[0:0]

        # ------------------------------------------------ Shadow book (practice only — never a recommendation)
        # Every family's plain signal on the scanned stocks, paper-traded and kept apart from the live book, the
        # Coach and the panel's records: the armed strategies sit idle on most days, so this is where the day's
        # trade options show and where a record builds quickly.
        shadow = []
        try:
            _exit_t = dtime(*map(int, A.exit_time.split(":")))
            _today = S.date.iloc[0]
            for _sym, _rows in ce.prep_days(scan_data).items():
                _d, _g, _pc, _avg = _rows[-1]
                if _d != _today:
                    continue
                for x in rs.shadow_signals(_g, _pc, _avg, A):
                    px, t_out, why = ce.exit_trade(_g, x, A)
                    res = rs.shadow_result(x["entry"], x["stop"], x["side"], px, A)
                    if res is None:
                        continue
                    live_ = why == "close" and pd.Timestamp(t_out).time() < _exit_t
                    shadow.append(dict(key=f"{_d}|{_sym}|{x['fam']}|{x['side']}", day=str(_d), symbol=_sym,
                                       code=x["code"], fam=x["fam"], side=int(x["side"]),
                                       time=pd.Timestamp(x["time"]).strftime("%H:%M"), entry=float(x["entry"]),
                                       stop=float(x["stop"]), target=float(x["target"]),
                                       status="OPEN" if live_ else {"close": "TIME"}.get(why, why.upper()),
                                       exit_t=None if live_ else pd.Timestamp(t_out).strftime("%H:%M"),
                                       **res))      # exit price (last price while open), qty, r, ₹ pnl
            if shadow:
                STORE.memory_upsert("shadow", "v1", [dict(key=r_["key"], day=r_["day"], symbol=r_["symbol"],
                                                          data=r_) for r_ in shadow])
        except Exception as e:          # the shadow book must never break the live panel
            shadow = []
            STORE.log("Shadow", "error", f"Shadow book skipped: {e}", dkey=f"shadow-err|{now:%Y-%m-%d %H}")
        sig["is_open"] = sig.status == "OPEN"
        sig = sig.sort_values(["is_open", "signal_time"], ascending=[False, False])

        # ------------------------------------------------ agents
        store = STORE
        day = S.date.iloc[0]
        day_s = str(day)
        with st.spinner("Coach is studying recent sessions (once a day)…"):
            try:
                train_coach(demo, symbols, day_s, ARGS_KEY, A)
            except StoreError:
                st.caption(f"⚠️ Coach training skipped — the database did not answer ({STORE.last_error}). "
                           "It retries on the next refresh.")
        idx = fetch_index_cached(demo, 0 if demo else f"{ss.tok}-{int(ss.tok_t // 60)}")
        mood = ag.pulse(idx, day, mults=CFG["mults"])
        if not demo and str(day) == str(now_ist().date()):  # NSE's own read of the market, live sessions only
            ag.pulse_exchange(mood, nse_market_cached(int(time.time() // 120)), CFG["mults"])
        _br = (A.breadth or {}).get(day)
        if _br is not None and len(_br[1]):
            mood["breadth"] = float(_br[1][-1])
            mood["reasons"].append(f"Breadth {mood['breadth'] * 100:+.0f}% (watchlist stocks above their open minus below)")
        size_mult = mood["mult"] if CFG["pulse_sizing"] else 1.0
        try:
            PM_TODAY = ag.desk_today(store.kv_get("desk_llm_log", []) or [], day)
        except Exception:
            PM_TODAY = None
        ARMED_NAMES = [x.get("name") for x in ((PANEL or {}).get("armed") or [])]
        ARB_PLAN = ag.arbiter_plan(ARMED_NAMES, mood["regime"], PM_TODAY, CFG.get("arbiter", "on"))
        if PM_TODAY and CFG.get("arbiter", "on") != "off":
            store.log("Arbiter", "plan", ARB_PLAN, detail=dict(pulse=mood["regime"], desk=PM_TODAY.get("regime"),
                      armed=ARMED_NAMES, avoid=PM_TODAY.get("avoid")), dkey=f"arb-plan|{day_s}|{mood['regime']}")
        store.log("Pulse", "regime", f"{mood['regime']} — position size ×{size_mult:g}. " + "; ".join(mood["reasons"]),
                  detail=mood, dkey=f"pulse|{day_s}|{mood['regime']}")
        ct_ = coach_trades(demo, ss.tok)
        if not ct_.empty:            # learn only from the signal engine that is live now
            ct_ = ct_[ct_.setup.isin(ENGINE_SETUPS)]
            _e = ct_.features.map(lambda f: ag._feats(f).get("_eng"))
            ct_ = ct_[_e.isna() | (_e == ENG_ID)]       # rows from older engine settings are left out
        coach = ag.Coach(ct_, CFG["half_life"], day, plan=PLAN)
        brain = None
        if CFG["coach_model"] in ag.ml.KINDS:
            with st.spinner(f"Coach is training its {ag.BRAINS[CFG['coach_model']].lower()} (once a day)…"):
                sa_ = ag.study_args(CFG)
                brain = brain_cached(demo, symbols, day_s, _study_key(sa_), PLAN,
                                     CFG["coach_model"], CFG)
        targets = list(dict.fromkeys(sig.symbol.tolist() + S[S.in_play].symbol.tolist()))[:12]
        ensure_daily_scan(demo, symbols, store)             # whole watchlist, in the background, once a day
        sents = sentinel_batch(tuple(targets), demo, day_s, bool(API_KEY)) if targets else {}
        for sym, v in sents.items():
            if v["level"] != "CLEAR":
                store.log("Sentinel", v["level"].lower(), f"{v['level']}: " + "; ".join(v["reasons"][:2]) +
                          (f" — {v['llm']}" if v.get("llm") else ""), symbol=sym, detail=v,
                          dkey=f"sentinel|{day_s}|{sym}|{v['level']}")
        if targets:
            store.log("Sentinel", "scan", f"Checked {len(targets)} stocks in play: "
                      f"{sum(v['level'] == 'HIGH' for v in sents.values())} high-risk, "
                      f"{sum(v['level'] == 'WATCH' for v in sents.values())} to watch, "
                      f"{sum(v['level'] == 'UNCHECKED' for v in sents.values())} could not be checked",
                      dkey=f"sentinel-scan|{day_s}|{','.join(sorted(targets))}")
        for l in coach.lessons():
            store.log("Coach", "lesson", f"{l['direction'].title()}: {l['text']} — averages {l['avg_r']:+.2f}R, won "
                      f"{l['win_rate'] * 100:.0f}% of {l['n']} trades", detail=l,
                      dkey=f"lesson|{day_s}|{l['feature']}={l['bucket']}|{l['direction']}")

        agt, journal = {}, []
        WIN = int(CFG.get("paper_window_min", 0) or 0)
        idd = ag.index_day(idx, day)
        policy = CFG["exit_policy"]
        XP = None                                           # Exit agent's per-trade model (only if it has proven itself)
        if CFG.get("exit_per_trade") and len(sig):
            with st.spinner("Exit agent is checking its per-trade model (once a day)…"):
                XP = exit_picker_cached(demo, symbols, day_s, ARGS_KEY, PLAN, CFG, A)
        sig["key"] = [ag.trade_key(day, a_, b_, c_) for a_, b_, c_ in zip(sig.symbol, sig.setup, sig.side)]
        sig["qty_base"] = sig.qty
        for ix, r in sig.iterrows():
            key = r.key
            g = bars[r.symbol]
            sd = dict(i=g.index.get_loc(r.signal_time), side=int(r.side), entry=r.entry, stop=r.stop, target=r.target,
                      setup=r.setup)
            dl = r.signal_time + pd.Timedelta(minutes=WIN) if WIN else None
            sims = {p: ag.simulate_exit(g, sd, p, A, dl) for p in ag.EXIT_POLICIES}
            plain = ag.simulate_exit(g, sd, "fixed", A)      # Coach learns from the plain plan, as in the replay
            info = dict(relvol=r.relvol, gap_pct=r.gap_pct, or_pct=(r.or_high - r.or_low) / g.Open.iloc[0] * 100)
            m_at = ag.pulse(idx, day, asof=r.signal_time, mults=CFG["mults"])
            x_now = ag.model_features(g, sd, info, idd, m_at)
            pol, pol_gain = (XP["picker"].pick(x_now) if XP and XP["live"] and XP["picker"] is not None
                             else (policy, 0.0))
            if pol != policy:
                store.log("Exit", "choose", f"{r.symbol} {r.setup}: {pol} exit for this trade instead of {policy} "
                          f"(model expects {pol_gain:+.2f}R better)", symbol=r.symbol, dkey=f"exitpick|{key}|{pol}")
            act = sims[pol]
            status = ag.exit_status(act)
            closed = status != "OPEN"
            sig.at[ix, "status"] = status
            sig.at[ix, "exit_price"] = act["exit"] if closed else np.nan
            sv = sents.get(r.symbol)
            news = ("unknown" if sv is None or sv["level"] == "UNCHECKED" else
                    "event" if sv["level"] in ("WATCH", "HIGH") else "clear")
            feats = ag.signal_features(g, sd, info, idd, news, mood=m_at["regime"])
            feats["_x"] = x_now
            sc = ag.score_signal(coach, brain, feats, CFG)
            pm = coach.postmortem(feats, act["r"]) if closed else None
            if plain["reason"] != "close":
                pw = {}
                for p_ in ag.EXIT_POLICIES:
                    for w_ in ag.WINDOWS:
                        v_ = ag.simulate_exit(g, sd, p_, A, r.signal_time + pd.Timedelta(minutes=w_) if w_ else None)
                        pw[f"{p_}|{w_}"] = [round(v_["r"], 4), v_["t"].isoformat()]
                feats_j = dict(feats, _bias=m_at["bias"], _pw=pw, _eng=ENG_ID, _strategy=r.strategy,
                               _exits={p_: pw[f"{p_}|0"] for p_ in ag.EXIT_POLICIES})
                journal.append(dict(key=key, ts=r.signal_time, day=day, source="live", symbol=r.symbol, setup=r.setup,
                                    side=int(r.side), entry=r.entry, stop=r.stop, target=r.target,
                                    exit=plain["exit"], r=plain["r"], status=plain["reason"],
                                    features=feats_j, reason=pm["primary"] if pm else None))
            if pm:
                store.log("Coach", "post-mortem", f"{r.symbol} {r.setup} lost {act['r']:+.2f}R. Main reason: {pm['primary']}",
                          symbol=r.symbol, detail=dict(pm, features=feats), dkey=f"pm|{key}")
            if act["note"]:
                store.log("Exit", "manage", f"{r.symbol} ({pol}): {act['note']}", symbol=r.symbol,
                          dkey=f"exit|{key}|{act['note']}")
            align = "with" if m_at["bias"] == r.side else "against" if m_at["bias"] == -r.side else "neutral"
            row_min = dict(symbol=r.symbol, side=int(r.side), setup=r.setup, entry=float(r.entry),
                           stop=float(r.stop), target=float(r.target))
            narr = narrate_cached(key, status, json.dumps(row_min), json.dumps(mood, default=float),
                                  json.dumps(sv or {}, default=str), json.dumps(sc, default=float), bool(API_KEY))
            store.log("Narrator", "explain", narr, symbol=r.symbol, dkey=f"narr|{key}")
            agt[key] = dict(align=align, sentinel=sv["level"] if sv else None, sent=sv, coach=sc, pm=pm, narr=narr,
                            feats=feats, exp_r=sc.get("exp_r"), risk_rs=RISK_RS, exit=act, sims=sims, policy=pol,
                            status=status, is_open=not closed, exit_r=act["r"] if closed else None,
                            m_at=m_at, deadline=dl, sd=sd)
        store.upsert_trades(journal)

        # Risk agent — chronological, so each decision only knows what had happened by then
        corr = ag.corr_pairs(data, sorted(set(sig.symbol)), day) if len(sig) > 1 else {}
        paper_prev = STORE.paper_list(days=3)
        # every paper trade already logged today counts toward the caps — including ones from another engine/visit
        book = ag.book_from_paper(paper_prev, day, set(sig.key), A.capital, RISK_RS)
        for ix, r in sig.sort_values("signal_time").iterrows():
            a = agt[r.key]
            sm = a["m_at"]["mult"] if CFG["pulse_sizing"] else 1.0      # mood at the moment the signal fired
            # 09:30 arbiter — one decision when Pulse and the Analyst desk both oppose the trade
            av, am, awhy = ag.arbiter(int(r.side), r.symbol, r.setup, a["m_at"]["regime"], PM_TODAY, CFG.get("arbiter", "on"))
            a.update(arb_verdict=av, arb_why=awhy)
            if av != "ALLOW":
                store.log("Arbiter", av.lower(), f"{av} {r.symbol} {r.setup}: {awhy}", symbol=r.symbol, dkey=f"arb|{r.key}|{av}")
            sm *= am
            base_q = 0 if pd.isna(r.qty_base) else int(r.qty_base)
            value_x = base_q * sm * float(r.entry) / A.capital          # position value in multiples of capital
            caution = CFG["coach_filter"] and a["coach"].get("verdict") == "Caution"
            if av == "BLOCK":
                verdict, rmul, why = "BLOCK", 0.0, ["Arbiter: " + awhy]
            elif sm <= 0:              # Pulse sizes this mood at ×0: skip it rather than log a trade of 0 shares
                verdict, rmul, why = "BLOCK", 0.0, [f"Pulse: no trades in a {a['m_at']['regime'].lower()} market"]
            elif caution:
                verdict, rmul, why = "BLOCK", 0.0, ["Coach filter: " + (a["coach"].get("caution_why") or "weak signal")]
            else:
                verdict, rmul, why = ag.risk_check(dict(symbol=r.symbol, side=int(r.side), setup=r.setup,
                                                        t=r.signal_time, exp_r=a["exp_r"], sentinel=a["sentinel"],
                                                        value_x=value_x, mood=a["m_at"]["regime"]), book,
                                                   dict(CFG, veto_released=VETO_RELEASED), corr)
            qty_final = int(base_q * sm * rmul)
            a.update(risk_verdict=verdict, risk_why=why, risk_mult=rmul, qty_final=qty_final, caution=caution,
                     size_mult=sm)
            sig.at[ix, "qty"] = qty_final
            if verdict != "BLOCK":
                book.append(dict(symbol=r.symbol, side=int(r.side), t=r.signal_time, value_x=value_x * rmul,
                                 t_exit=None if a["is_open"] else a["exit"]["t"],
                                 r=(a["exit"]["r"] if not a["is_open"] else 0) * sm * rmul))
            if verdict != "ALLOW":
                store.log("Risk", verdict.lower(), f"{verdict} {r.symbol} {r.setup}: {why[0]}", symbol=r.symbol,
                          dkey=f"risk|{r.key}|{verdict}")
        sig["blocked"] = [agt[k]["risk_verdict"] == "BLOCK" for k in sig.key]
        sig["is_open"] = sig.status == "OPEN"

        # ------------------------------------------------ Paper Trader + Analyst
        prev = paper_prev
        prev = {k: row for k, row in zip(prev.key, prev.itertuples())} if not prev.empty else {}
        now_seen = pd.Timestamp.now(tz=ce.IST)
        prow = []
        for _, r in sig.iterrows():
            a = agt[r.key]
            skipped = a["risk_verdict"] == "BLOCK"
            base_q = 0 if pd.isna(r.qty_base) else int(r.qty_base)
            qty = int(base_q * a["size_mult"]) if skipped else a["qty_final"]
            pt = ag.paper_trade(bars[r.symbol], a["sd"], A, a["policy"], WIN, qty, idd)
            status = "SKIPPED" if skipped else pt["status"]
            if skipped and pt["status"] == "OPEN":
                status = "SKIPPED"
            sc = a["coach"]
            snap = dict(mood=a["m_at"]["regime"], mood_now=mood["regime"], sentinel=a["sentinel"],
                        sentinel_why=(a["sent"] or {}).get("reasons", [])[:2], exp_r=sc.get("exp_r"), conf=sc.get("conf"),
                        coach_verdict=sc.get("verdict"), coach_model=sc.get("model"),
                        drivers=[dict(edge=d[0], text=d[1], n=d[2]) for d in (sc.get("drivers") or [])][:6],
                        risk_verdict=a["risk_verdict"], risk_why=a["risk_why"], features=a["feats"], narr=a["narr"],
                        size_mult=a["size_mult"], risk_mult=a["risk_mult"],
                        arbiter=a.get("arb_verdict"), arbiter_why=a.get("arb_why"))
            rec = dict(pt, symbol=r.symbol, setup=r.setup, strategy=r.strategy, side=int(r.side), entry=float(r.entry), stop=float(r.stop),
                       target=float(r.target), qty=qty, window_min=WIN, policy=a["policy"], snapshot=snap, status=status,
                       skip_reason=a["risk_why"][0] if skipped else None, cfg_version=CFG_STATE["version"])
            done = status == "CLOSED" or (status == "SKIPPED" and pt["status"] == "CLOSED")
            rec["factors"] = ag.review_factors(rec) if done else []
            old = prev.get(r.key)
            logged_at = old.logged_at if old is not None and pd.notna(old.logged_at) else now_seen
            rec["live"] = bool(logged_at <= pt["entry_time"].tz_localize(ce.IST) + pd.Timedelta(minutes=10))
            a["paper"] = rec
            od = (old.data or {}) if old is not None else {}
            changed = (old is None or old.status != status or od.get("reason") != rec.get("reason")
                       or abs((od.get("r") or 0) - rec["r"]) >= 0.05)
            if changed:
                prow.append(dict(key=r.key, day=day, symbol=r.symbol, status=status, rec_time=pt["entry_time"],
                                 logged_at=logged_at, data=rec))
            side_w = "BUY" if r.side == 1 else "SELL"
            if old is None and not skipped:
                store.log("Trader", "open", f"Paper {side_w} {qty:,} {r.symbol} @ {inr(r.entry)} at {pt['entry_time']:%H:%M} — "
                          f"stop {inr(r.stop)}, target {inr(r.target)}, "
                          + (f"close by {pt['deadline']:%H:%M}" if pt["deadline"] is not None else "hold to plan"),
                          symbol=r.symbol, dkey=f"paper-open|{r.key}")
            if done and (old is None or old.status in ("OPEN",) or (od.get("reason") is None)):
                verb = "Shadow-tested skipped" if skipped else "Paper closed"
                store.log("Trader", "close", f"{verb} {side_w} {r.symbol}: {pt['reason']} at {pt['exit_time']:%H:%M} "
                          f"@ {inr(pt['exit_price'])} → {rec['r']:+.2f}R ({'₹' if rec['pnl'] >= 0 else '−₹'}{abs(rec['pnl']):,.0f})",
                          symbol=r.symbol, dkey=f"paper-close|{r.key}")
                pos = [f["text"] for f in rec["factors"] if f["kind"] == "pos"][:2]
                neg = [f["text"] for f in rec["factors"] if f["kind"] == "neg"][:2]
                store.log("Analyst", "review", f"{r.symbol} {rec['r']:+.2f}R — helped: " + ("; ".join(pos) or "nothing notable")
                          + " | hurt: " + ("; ".join(neg) or "nothing notable"), symbol=r.symbol,
                          detail=dict(factors=rec["factors"]), dkey=f"analyst|{r.key}")
        STORE.paper_upsert(prow)
        STORE.flush()                    # one write for every audit event this refresh produced
        sig = sig.sort_values(["blocked", "is_open", "signal_time"], ascending=[True, False, False])

        # ------------------------------------------------ alerts
        ss.setdefault("seen", {})
        ss.setdefault("alerts", [])
        fresh = []
        def _alert(k, val, msg, sym=None, icon="🔔"):
            if ss.seen.get(k) == val:
                return
            ss.seen[k] = val
            fresh.append(dict(t=pd.Timestamp.now(tz=ce.IST), msg=msg, icon=icon))
            store.log("Alerts", "alert", msg, symbol=sym, dkey=f"alert|{day_s}|{k}|{val}")
        _alert("pulse", mood["regime"], f"Market mood: {mood['regime']} — position size ×{size_mult:g}", icon="🧭")
        for _, r in sig.iterrows():
            if r.blocked:
                continue
            a = agt[r.key]
            side_t = "LONG" if r.side == 1 else "SHORT"
            if r.status == "OPEN":
                _alert(r.key, "OPEN", f"New {side_t} · {r.symbol} {r.setup} — entry {inr(r.entry)}, stop {inr(r.stop)}, "
                       f"target {inr(r.target)}, qty {a['qty_final']:,} · expected {a['exp_r'] or 0:+.2f}R",
                       r.symbol, "🟢" if r.side == 1 else "🔴")
                if a["exit"]["note"]:
                    _alert(f"exit|{r.key}", a["exit"]["note"], f"Exit agent · {r.symbol}: {a['exit']['note']} — "
                           f"stop now {inr(a['exit']['stop_now'])}", r.symbol, "🚪")
            else:
                p_ = a.get("paper") or {}
                _alert(r.key, r.status, f"{r.symbol} {side_t} {r.setup}: {r.status} ({a['exit_r']:+.2f}R"
                       + (f", paper {'₹' if p_.get('pnl', 0) >= 0 else '−₹'}{abs(p_.get('pnl', 0)):,.0f}" if p_ else "") + ")",
                       r.symbol, "✅" if a["exit_r"] > 0 else "⛔" if a["exit_r"] < 0 else "⏹️")
            if a["sentinel"] == "HIGH":
                _alert(f"sent|{r.symbol}", "HIGH", f"Sentinel: {r.symbol} is high-risk today — {a['sent']['reasons'][0]}",
                       r.symbol, "⚠️")
        for x in shadow:
            side_t = "LONG" if x["side"] == 1 else "SHORT"
            if not ss.get("alerts_init") and x["status"] != "OPEN":
                ss.seen[f"shadow|{x['key']}"] = x["status"]     # first load: no backlog of finished practice trades
                continue
            if x["status"] == "OPEN":
                _alert(f"shadow|{x['key']}", "OPEN", f"Shadow · {x['code']} {side_t} {x['symbol']} at {x['time']} — entry "
                       f"{inr(x['entry'])}, stop {inr(x['stop'])}, target {inr(x['target'])} (practice, not a "
                       f"recommendation)", x["symbol"], "🧪")
            else:
                _alert(f"shadow|{x['key']}", x["status"], f"Shadow · {x['symbol']} {x['code']} {side_t}: {x['status']} "
                       f"({x['r']:+.2f}R, practice)", x["symbol"], "🧪")
        ss.alerts = (fresh[::-1] + ss.alerts)[:60]
        if not ss.get("alerts_init"):
            ss.alerts_init = True
            st.toast(f"{len(sig)} signal(s) today · market {mood['regime'].lower()}", icon="🔔")
        else:
            for a in fresh[:4]:
                st.toast(a["msg"], icon=a["icon"])

        cls = {"Risk-on": "on", "Mildly positive": "on", "Risk-off": "off", "Mildly negative": "off",
               "Volatile": "vol"}.get(mood["regime"], "mid")
        st.markdown(f'<div class="sl pulse {cls}"><b class="rg">🧭 Pulse · {mood["regime"]}</b>'
                    + (f'<span>New signals skipped in a {mood["regime"].lower()} market</span>' if size_mult <= 0 else
                       f'<span>New signals sized ×{size_mult:g}{"" if CFG["pulse_sizing"] else " (sizing off)"}</span>')
                    + f'<span>Nifty {arrow(mood["nifty_chg"])}</span>'
                    f'<span>{" · ".join(html.escape(x) for x in mood["reasons"][:4])}</span></div>',
                    unsafe_allow_html=True)
        if CFG.get("arbiter", "on") != "off":
            st.markdown(f'<div class="sl note">⚖️ <b>09:30 arbiter</b> · {html.escape(ARB_PLAN)}</div>', unsafe_allow_html=True)
        with st.expander(f"🔔 Alerts · {len(ss.alerts)}" + (f" · {len(fresh)} new" if fresh else ""),
                         expanded=bool(fresh) and ss.get("alerts_shown", False)):
            if not ss.alerts:
                st.markdown('<div class="sl note">No alerts yet. New signals, exits, news risks and market-mood '
                            'changes appear here while the app is open.</div>', unsafe_allow_html=True)
            st.markdown("".join(f'<div class="sl alert"><span class="t">{a["t"]:%H:%M}</span><span>{a["icon"]}</span>'
                                f'<span>{html.escape(a["msg"])}</span></div>' for a in ss.alerts[:25]),
                        unsafe_allow_html=True)
            st.caption("Alerts show while this page is open." + (" Everything is also kept in the Audit log tab for 7 days."
                                                                  if IS_ADMIN else ""))
        ss.alerts_shown = True
        if IS_ADMIN:                    # practice-only book: useful to the reviewer, confusing to everyone else
            shadow_view(shadow)
        adv, dec = int((S.chg_pct > 0).sum()), int((S.chg_pct < 0).sum())
        try:
            _sg = sig[~sig.blocked] if "blocked" in sig else sig
            ss.dash_today = dict(market=mkt_txt, at=fetched, session=pd.Timestamp(S.date.iloc[0]), n=len(sig),
                                 open=int(sig.is_open.sum()), blocked=int(sig.blocked.sum()) if "blocked" in sig else 0,
                                 practice=bool(PRACTICE), adv=int((S.chg_pct > 0).sum()), dec=int((S.chg_pct < 0).sum()),
                                 top=[dict(symbol=r_.symbol, side=int(r_.side), entry=float(r_.entry), stop=float(r_.stop),
                                           target=float(r_.target), time=r_.signal_time, open=bool(r_.is_open))
                                      for r_ in _sg.head(3).itertuples()])
        except Exception:
            pass
        kpis([("Session", f'{pd.Timestamp(S.date.iloc[0]):%d %b %Y}', f"{len(S)} stocks scanned"),
              ("Breadth", f'<span class="up">▲{adv}</span> <span class="down">▼{dec}</span>', "up vs down on the day"),
              ("In play", int(S.in_play.sum()), f"rel. vol ≥ {A.min_relvol}×"),
              ("Signals", len(sig), "triggered today"),
              ("Open", int(sig.is_open.sum()), f"exit by {A.exit_time}")])

        section("Signals", f"Risk agent: max {CFG['max_trades']} trades, {CFG['max_open']} open, "
                           f"stop at −{CFG['daily_loss_R']:g}R a day")
        if CFG.get("race"):
            st.markdown('<div class="sl note">🏛️ <b>First to fire</b>: ' + html.escape(", ".join(a_["name"] for a_ in CFG["race"]))
                        + f' are armed on the top {FOCUS_N or len(symbols)} Nifty stocks. The first armed strategy to '
                        'trigger on a stock is traded at once; the Risk agent still applies its caps. '
                        + ('Details in 🔭 Strategy lab.' if IS_ADMIN else '') + '</div>', unsafe_allow_html=True)
        elif CFG_BASE.get("panel") and PANEL and not RACE:
            st.markdown('<div class="sl note">🏛️ <b>Recommendation panel</b>: ' + (
                f'today\'s signals come from the <b>{html.escape(PANEL["pick"]["name"])}</b> specialist, picked by the Selector '
                f'from 8 — {html.escape(PANEL["pick"]["label"])}.' if PANEL["pick"] else
                'the Selector is standing aside today; the classic engine still runs for practice.')
                + (' Details in 🔭 Strategy lab.' if IS_ADMIN else '') + '</div>', unsafe_allow_html=True)
        if PRACTICE:
            st.markdown('<div class="sl warnbox"><b>Practice only — not trade recommendations.</b> These signals are shown '
                        f'for paper trading because {html.escape(PRACTICE_WHY)}. They switch back to normal recommendations '
                        'once what is live has a positive record on sessions it was not tuned on.</div>', unsafe_allow_html=True)
        if sig.empty:
            st.markdown('<div class="sl empty">No setups have triggered yet. Watch the trigger levels below — '
                        'a 5-minute close beyond the opening range with rising volume starts a breakout.</div>',
                        unsafe_allow_html=True)
        def render(r):
            a = agt[r.key]
            signal_card(r, A.exit_time, a)
            with st.expander(f"Why this signal · agents · {r.symbol}"):
                st.markdown(f'<div class="sl" style="font-size:14px;line-height:1.55"><b>Narrator</b><br>'
                            f'{html.escape(a["narr"])}</div>', unsafe_allow_html=True)
                sc = a["coach"]
                if sc.get("drivers"):
                    st.markdown('<div class="sl" style="font-size:13.5px;margin-top:10px"><b>Coach — what past trades say</b><br>' +
                                f'Expected <b>{sc["exp_r"]:+.2f}R</b> after costs · win odds {sc["conf"] * 100:.0f}%'
                                + (f' <span class="note">from the {html.escape(ag.BRAINS[sc["model"]].lower())}; the rule table '
                                   f'says {sc["conf_rules"] * 100:.0f}%</span>' if sc.get("model") not in (None, "bucket")
                                   and sc.get("conf_rules") is not None else "") + '<br>' +
                                "<br>".join(f'{"▼" if d[0] < 0 else "▲"} {html.escape(d[1])} — averages {d[4]:+.2f}R, '
                                            f'won {d[3] * 100:.0f}% of {d[2]}' for d in sc["drivers"]) +
                                f'<br><span class="note">All signals: {sc["r0"]:+.2f}R per trade, '
                                f'{sc["base"] * 100:.0f}% win rate</span></div>',
                                unsafe_allow_html=True)
                ex = a["exit"]
                alt = " · ".join(f'{p} {v["r"]:+.2f}R' for p, v in a["sims"].items())
                st.markdown(f'<div class="sl" style="font-size:13.5px;margin-top:10px"><b>Exit — {html.escape(a["policy"])}</b><br>'
                            f'{html.escape(ag.EXIT_POLICIES[a["policy"]])}<br>'
                            + (f'{html.escape(ex["note"])}<br>' if ex["note"] else "")
                            + (f'Stop now <b class="num">{inr(ex["stop_now"])}</b>' if a["is_open"] else
                               f'Result {a["exit_r"]:+.2f}R after costs')
                            + (f'<br><span class="note">Same trade under each policy so far: {html.escape(alt)}</span>'
                               if not a["is_open"] else "") + '</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="sl" style="font-size:13.5px;margin-top:10px"><b>Risk — {a["risk_verdict"]}</b><br>'
                            + "<br>".join(html.escape(x) for x in a["risk_why"]) +
                            f'<br>Quantity {int(r.qty_base) if not pd.isna(r.qty_base) else 0:,} × Pulse {a["size_mult"]:g} '
                            f'({html.escape(a["m_at"]["regime"])} at {r.signal_time:%H:%M}) × '
                            f'Risk {a["risk_mult"]:.2f} = <b>{a["qty_final"]:,}</b></div>', unsafe_allow_html=True)
                sv = a.get("sent")
                if sv:
                    hl = "".join(f'<br>· <a href="{html.escape(h["link"])}" target="_blank">{html.escape(h["title"])}</a>'
                                 f' <span class="note">{html.escape(h["publisher"] or "")}</span>' if h["link"] else
                                 f'<br>· {html.escape(h["title"])}' for h in sv["headlines"][:4])
                    st.markdown(f'<div class="sl" style="font-size:13.5px;margin-top:10px"><b>Sentinel — '
                                f'{sv["level"].title() if sv["level"] != "UNCHECKED" else "Not checked"}</b><br>'
                                + "<br>".join(html.escape(x) for x in sv["reasons"])
                                + ("".join(f'<br><span class="note">NSE · {html.escape(x)}</span>' for x in sv.get("exchange") or []))
                                + f'<br><span class="note">{html.escape(sv.get("coverage", ""))}'
                                + (f' · {html.escape(sv["llm"])}' if sv.get("llm") else " · read by rules") + '</span>' +
                                (f'<br><span class="note">Recent headlines about the company</span>{hl}' if hl else "") + '</div>',
                                unsafe_allow_html=True)
            with st.expander(f"Chart · {r.symbol}"):
                st.plotly_chart(intraday_chart(bars[r.symbol], r), width="stretch",
                                key=f"c_{r.symbol}_{r.setup}_{ss.tok}", config={"displayModeBar": False})

        for _, r in sig[~sig.blocked].iterrows():
            render(r)
        if sig.blocked.any():
            with st.expander(f"Blocked by agents · {int(sig.blocked.sum())} signal(s) — not to be taken"):
                for _, r in sig[sig.blocked].iterrows():
                    st.caption(f"{r.symbol} {r.setup}: {agt[r.key]['risk_why'][0]}")
                    render(r)

        section("Watchlist", "sorted by in play, then relative volume")
        w = pd.DataFrame({
            "Symbol": S.symbol,
            "Last ₹": S["last"].round(2),
            "Day": S.chg_pct.map(arrow_txt),
            "Gap": S.gap_pct.map(arrow_txt),
            "Rel vol": S.relvol.map(lambda v: "—" if pd.isna(v) else f"{v:.2f}×"),
            "VWAP": S.vs_vwap.map({"above": "▲ above", "below": "▼ below"}),
            "OR high": S.or_high.round(2), "OR low": S.or_low.round(2),
            "In play": S.in_play.map({True: "●", False: ""}),
            "Signal / trigger": S.signal,
        })

        def colour(v):
            if isinstance(v, str) and v.startswith("▲"):
                return f"color:{UP};font-weight:600"
            if isinstance(v, str) and v.startswith("▼"):
                return f"color:{DOWN};font-weight:600"
            return ""
        sty = w.style.map(colour, subset=["Day", "Gap", "VWAP"]).format({"Last ₹": "{:,.2f}", "OR high": "{:,.2f}",
                                                                          "OR low": "{:,.2f}"})
        st.dataframe(sty, hide_index=True, width="stretch", height=min(35 * (len(w) + 1) + 3, 560))
        pick = st.selectbox("Chart a stock", S.symbol.tolist(), key="wl_pick")
        st.plotly_chart(intraday_chart(bars[pick], S[S.symbol == pick].iloc[0]), width="stretch",
                        key=f"wl_fig_{ss.tok}", config={"displayModeBar": False})

    if interval > 0 and hasattr(st, "fragment"):
        st.fragment(run_every=interval)(intraday_view)()
    else:
        intraday_view()

# ============================================================================ trade log (paper trades)
st.markdown("""<style>
.tl-card{border:1px solid var(--rule);background:#fff;padding:12px 14px;font-family:"Libre Franklin",sans-serif;font-size:13.5px;line-height:1.5}
.tl-card h4{margin:0 0 6px;font-size:16px}
.tl-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px}
@media (max-width:700px){.tl-grid{grid-template-columns:1fr}}
.tl-box{background:var(--paper2);padding:9px 11px}
.tl-box b.h{display:block;font-size:10.5px;letter-spacing:1.1px;text-transform:uppercase;color:var(--meta);margin-bottom:3px}
.fx{padding:3px 0;font-size:13px}.fx.pos::before{content:"▲ ";color:var(--up)}.fx.neg::before{content:"▼ ";color:var(--down)}
.drv{display:grid;grid-template-columns:1fr 70px;gap:2px 10px;align-items:center;font-size:12.5px;margin:4px 0}
.drv .bw{height:8px;background:var(--paper2);border-radius:4px;position:relative;overflow:hidden}
.drv .bw i{position:absolute;top:0;height:8px;border-radius:4px}
.analyst{border-left:4px solid var(--blue);background:#fff;border-top:1px solid var(--rule);border-right:1px solid var(--rule);
 border-bottom:1px solid var(--rule);padding:10px 13px;font-size:14px;line-height:1.55;margin-bottom:10px}
</style>""", unsafe_allow_html=True)


def paper_frame(raw):
    if raw.empty:
        return raw
    rows = []
    for x in raw.itertuples():
        d = dict(x.data or {})
        h = x.human or {}
        rows.append(dict(key=x.key, day=x.day, symbol=x.symbol, status=x.status, rec_time=x.rec_time, logged_at=x.logged_at,
                         side=d.get("side"), setup=d.get("setup"), strategy=d.get("strategy") or d.get("setup"),
                         entry=d.get("entry"), stop=d.get("stop"),
                         target=d.get("target"), qty=d.get("qty"), window_min=d.get("window_min"), policy=d.get("policy"),
                         deadline=d.get("deadline"), exit_time=d.get("exit_time"), exit_price=d.get("exit_price"),
                         reason=d.get("reason"), r=d.get("r"), pnl=d.get("pnl"), mfe=d.get("mfe"), mae=d.get("mae"),
                         mkt_move=d.get("mkt_move"), vol_ratio=d.get("vol_ratio"), hold_r=d.get("hold_r"),
                         later_target=d.get("later_target"), minutes=d.get("minutes"), live=d.get("live"),
                         skip_reason=d.get("skip_reason"), snapshot=d.get("snapshot") or {}, factors=d.get("factors") or [],
                         cfg_version=d.get("cfg_version"),
                         last_price=d.get("last_price"), human=h, verdict=h.get("verdict", "")))
    L = pd.DataFrame(rows)
    for c in ("r", "pnl", "mfe", "mae", "hold_r", "mkt_move", "vol_ratio"):
        L[c] = pd.to_numeric(L[c], errors="coerce")
    return L


def _hm(x):
    try:
        return pd.Timestamp(x).strftime("%H:%M")
    except Exception:
        return "—"


with tab_t:
    ss = st.session_state
    st.markdown('<div class="sl note">The 📝 <b>Trader</b> agent paper-trades every recommendation at its stated time and price, '
                'closes it at the stop, the target or the end of its <b>execution window</b>, and records the result here. '
                'The 🔎 <b>Analyst</b> agent reviews each closed trade and lists what helped and what hurt. '
                'Signals the agents blocked are shadow-tested as <i>skipped</i> so you can check whether blocking them was right.</div>',
                unsafe_allow_html=True)
    L = paper_frame(STORE.paper_list())
    try:
        DASH["trades"] = ax.trades_summary(L)
    except Exception:
        pass
    if L.empty:
        st.markdown('<div class="sl empty">No paper trades yet. They appear as soon as the Intraday tab produces a '
                    'recommendation — the Trader records it and closes it at the end of the execution window.</div>',
                    unsafe_allow_html=True)
    else:
        f1, f2, f3 = st.columns([1.3, 1.3, 1.4])
        period = f1.selectbox("Period", ["Today", "Last 7 days", "Last 30 days", "All (90 days)"], index=1, key="tl_period")
        show = f2.selectbox("Show", ["Executed", "Executed + skipped", "Open only", "Skipped only"], key="tl_show")
        q = f3.text_input("Symbol", placeholder="e.g. RELIANCE", key="tl_q")
        last_day = pd.to_datetime(L.day).max()
        cut = {"Today": last_day, "Last 7 days": last_day - pd.Timedelta(days=6),
               "Last 30 days": last_day - pd.Timedelta(days=29), "All (90 days)": pd.Timestamp("2000-01-01")}[period]
        V = L[pd.to_datetime(L.day) >= cut]
        V = {"Executed": V[V.status.isin(["OPEN", "CLOSED"])], "Executed + skipped": V,
             "Open only": V[V.status == "OPEN"], "Skipped only": V[V.status == "SKIPPED"]}[show]
        if q:
            V = V[V.symbol.str.contains(q.strip().upper(), regex=False)]
        ex = V[V.status == "CLOSED"]
        net = ex.pnl.sum() if len(ex) else 0.0
        kpis([("Paper trades", len(V[V.status != "SKIPPED"]), f"{int((V.status == 'OPEN').sum())} open now",
               "Recommendations the Trader agent paper-traded in this period. Skipped signals are not counted."),
              ("Win rate", f"{(ex.r > 0).mean() * 100:.0f}%" if len(ex) else "—", f"{len(ex)} closed",
               "Share of closed trades that made money after costs."),
              ("Net P&L", f'<span class="{"up" if net >= 0 else "down"}">{"▲" if net >= 0 else "▼"} {inr(abs(net), 0)}</span>',
               "after costs", f"Profit or loss of all closed paper trades, after {A.cost_pct:g}% costs. "
                              f"Each trade risks ₹{RISK_RS:,.0f}."),
              ("Per trade", f"{ex.r.mean():+.2f}R" if len(ex) else "—", "average result",
               f"Average result per closed trade in R. 1R = the amount risked on a trade (₹{RISK_RS:,.0f}), "
               "so +0.5R means each trade made half of what it risked."),
              ("Logged live", f"{V.live.mean() * 100:.0f}%" if len(V) else "—", "recorded at recommendation time",
               "Share of trades written to the log at the moment they were recommended, rather than filled in "
               "later from the day's prices. Higher means the record is more trustworthy.")])
        st.markdown(f'<div class="sl analyst"><b>🔎 Analyst</b><br>{html.escape(ag.analyst_summary(V, CFG, API_KEY if API_KEY else None))}</div>',
                    unsafe_allow_html=True)
        if len(ex) >= 2:
            eq = ex.assign(t=pd.to_datetime(ex.exit_time)).sort_values("t")
            fig = go.Figure(go.Scatter(x=eq.t, y=eq.pnl.cumsum(), mode="lines+markers", line=dict(color="#121212", width=2),
                                       marker=dict(size=6, color=[UP if v > 0 else DOWN for v in eq.pnl])))
            fig.update_layout(height=230, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                              yaxis_title="Paper P&L (₹)", font=dict(family="Libre Franklin, sans-serif", size=11))
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

        if V.empty:
            st.markdown('<div class="sl empty">No trades match this view. Try “Executed + skipped” or a longer period.</div>',
                        unsafe_allow_html=True)
        else:
            section("Trade log book", f"{len(V)} records · newest first")
            R = V.sort_values("rec_time", ascending=False)
            reason_txt = {"target": "Target", "stop": "Stop", "window": "Window end", "time": "15:15 close", "time-stop": "Time-stop"}
            tab = pd.DataFrame({
                "Rec. time": R.rec_time.dt.strftime("%d %b %H:%M"), "Symbol": R.symbol,
                "Side": R.side.map({1: "▲ BUY", -1: "▼ SELL"}), "Strategy": R.strategy,
                "Entry ₹": R.entry, "Stop ₹": R.stop, "Target ₹": R.target, "Qty": R.qty,
                "Close by": R.deadline.map(lambda x: _hm(x) if x else "plan"),
                "Exit": R.exit_time.map(lambda x: _hm(x) if x else "—"), "Exit ₹": R.exit_price,
                "How": R.reason.map(lambda x: reason_txt.get(x, "—") if x else "—"),
                "R": R.r.map(lambda v: f"{'▲' if v > 0 else '▼' if v < 0 else '•'} {v:+.2f}" if pd.notna(v) else "—"),
                "P&L ₹": R.pnl, "Status": R.status, "Your review": R.verdict.map(
                    {"agree": "👍 agree", "disagree": "👎 disagree", "unsure": "🤔 unsure"}).fillna("")})
            _n_opts = [30] + ([100] if len(R) > 100 else []) + [len(R)]
            _n_show = st.radio("Rows", _n_opts, horizontal=True, key="tl_rows",
                               format_func=lambda n_: f"All {n_}" if n_ == len(R) else f"Latest {n_}",
                               label_visibility="collapsed") if len(R) > 30 else len(R)
            st.caption("Hover over a row (or tap it on a phone) for the full trade: stop, target, quantity, how it "
                       "closed and what helped or hurt.")
            st.markdown(ax.trade_table_html(R.head(int(_n_show)).to_dict("records"), _hm, UP, DOWN),
                        unsafe_allow_html=True)
            if IS_ADMIN:
                with st.expander("Full table · every column, sortable"):
                    sty = tab.style.map(lambda v: f"color:{UP};font-weight:600" if str(v).startswith("▲") else
                                        f"color:{DOWN};font-weight:600" if str(v).startswith("▼") else "", subset=["Side", "R"]) \
                                   .map(lambda v: f"color:{UP}" if isinstance(v, (int, float)) and v > 0 else
                                        f"color:{DOWN}" if isinstance(v, (int, float)) and v < 0 else "", subset=["P&L ₹"]) \
                                   .format({"Entry ₹": "{:,.2f}", "Stop ₹": "{:,.2f}", "Target ₹": "{:,.2f}", "Exit ₹": "{:,.2f}",
                                            "P&L ₹": "{:+,.0f}", "Qty": "{:,.0f}"}, na_rep="—")
                    st.dataframe(sty, hide_index=True, width="stretch", height=min(35 * (len(tab) + 1) + 3, 460))
            if R.strategy.nunique() > 1:          # compare strategies side by side
                cl_ = R[R.status == "CLOSED"]
                if len(cl_):
                    by_ = cl_.groupby("strategy").agg(trades=("r", "size"), won=("r", lambda x: (x > 0).mean()),
                                                      avg_r=("r", "mean"), total_r=("r", "sum"), pnl=("pnl", "sum"))
                    st.dataframe(by_.sort_values("total_r", ascending=False).style.format(
                        {"won": "{:.0%}", "avg_r": "{:+.2f}", "total_r": "{:+.1f}", "pnl": "₹{:+,.0f}"}), width="stretch")
            st.download_button("Download trade log (CSV)", R.drop(columns=["snapshot", "factors", "human"]).to_csv(index=False),
                               "stocklab_paper_trades.csv", "text/csv")

            # ---------------- review one trade
            section("Review a trade", "recommendation → result → why")
            labels = [f'{t:%d %b %H:%M} · {s_} {"▲BUY" if sd_ == 1 else "▼SELL"} {st_} · '
                      + (f"{r_:+.2f}R" if pd.notna(r_) else "open")
                      for t, s_, sd_, st_, r_ in zip(R.rec_time, R.symbol, R.side, R.strategy, R.r)]
            pick = st.selectbox("Trade", range(len(R)), format_func=lambda i: labels[i], key="tl_pick")
            if not isinstance(pick, (int, np.integer)) or pick >= len(R):
                pick = 0
            T_ = R.iloc[pick]
            sn = T_.snapshot or {}
            side_w = "BUY" if T_.side == 1 else "SELL"
            rec_html = (f'<b class="h">Recommendation · {T_.rec_time:%d %b %H:%M}</b>'
                        f'{side_w} {int(T_.qty or 0):,} at <b class="num">{inr(T_.entry)}</b> · stop {inr(T_.stop)} · target {inr(T_.target)}<br>'
                        f'Execution window: {ag.WINDOW_TEXT.get(int(T_.window_min or 0), str(T_.window_min) + " min")}'
                        + (f' (close by {_hm(T_.deadline)})' if T_.deadline else "") + f' · exit policy {T_.policy}'
                        + (f' · settings v{int(T_.cfg_version)}' if pd.notna(T_.cfg_version) else "") + '<br>'
                        f'<span class="note">Agents at the time — Pulse: {html.escape(str(sn.get("mood", "—")))} · '
                        f'Sentinel: {html.escape(str(sn.get("sentinel") or "not checked"))} · Coach: '
                        + (f'{sn["exp_r"]:+.2f}R expected ({html.escape(str(sn.get("coach_verdict")))})' if sn.get("exp_r") is not None else "learning")
                        + f' · Risk: {html.escape(str(sn.get("risk_verdict", "—")))}</span>'
                        + (f'<br><span class="note">Skipped: {html.escape(str(T_.skip_reason))}</span>' if T_.status == "SKIPPED" else ""))
            if T_.status == "OPEN":
                out_html = (f'<b class="h">Result so far</b>Open · last {inr(T_.last_price)} → <b>{T_.r:+.2f}R</b> '
                            f'({inr(T_.pnl, 0)}) · best +{(T_.mfe or 0):.1f}R, worst −{(T_.mae or 0):.1f}R')
            else:
                out_html = (f'<b class="h">Result{" (shadow — not executed)" if T_.status == "SKIPPED" else ""}</b>'
                            f'Closed {_hm(T_.exit_time)} by {reason_txt.get(T_.reason, T_.reason)} at <b class="num">{inr(T_.exit_price)}</b> → '
                            f'<b class="{"up" if (T_.r or 0) > 0 else "down"}">{T_.r:+.2f}R · {"₹" if (T_.pnl or 0) >= 0 else "−₹"}{abs(T_.pnl or 0):,.0f}</b><br>'
                            f'Held {int(T_.minutes or 0)} min · best +{(T_.mfe or 0):.1f}R · worst −{(T_.mae or 0):.1f}R'
                            + (f' · Nifty {T_.mkt_move:+.2f}% in its direction' if pd.notna(T_.mkt_move) else "")
                            + (f'<br>Holding to the plan instead: {T_.hold_r:+.2f}R' if pd.notna(T_.hold_r) else ""))
            pos = [f for f in T_.factors if f["kind"] == "pos"]
            neg = [f for f in T_.factors if f["kind"] == "neg"]
            fx = ('<div class="tl-grid"><div class="tl-box"><b class="h">What helped</b>'
                  + ("".join(f'<div class="fx pos">{html.escape(f["text"])}</div>' for f in pos) or '<div class="note">—</div>')
                  + '</div><div class="tl-box"><b class="h">What hurt</b>'
                  + ("".join(f'<div class="fx neg">{html.escape(f["text"])}</div>' for f in neg) or '<div class="note">—</div>')
                  + '</div></div>') if T_.factors else '<div class="note" style="margin-top:8px">The Analyst reviews the trade once it closes.</div>'
            drv = sn.get("drivers") or []
            coach_html = ('<div class="note" style="margin-top:8px"><b>Coach evidence at recommendation time:</b> '
                          + "; ".join(f'{"▲" if d["edge"] > 0 else "▼"} {html.escape(d["text"])} (n={d["n"]})' for d in drv)
                          + '</div>') if drv else ""
            st.markdown(f'<div class="sl tl-card"><h4>{html.escape(T_.symbol)} · {side_w} · {html.escape(str(T_.setup))}'
                        f'{" · <span class=note>recorded later, not live</span>" if pd.notna(T_.live) and not bool(T_.live) else ""}</h4>'
                        f'<div class="tl-grid"><div class="tl-box">{rec_html}</div><div class="tl-box">{out_html}</div></div>'
                        f'{fx}{coach_html}'
                        + (f'<div class="note" style="margin-top:8px"><b>Narrator:</b> {html.escape(sn.get("narr", ""))}</div>' if sn.get("narr") else "")
                        + '</div>', unsafe_allow_html=True)
            try:
                dd, _f = fetch_intraday(symbols, demo, 15, f"{ss.get('tok', 0)}-{int(ss.get('tok_t', time.time()) // 60)}")
                gsym = dd.get(T_.symbol)
                if gsym is not None:
                    gday = gsym[gsym.index.date == pd.Timestamp(T_.day).date()]
                    gday = gday[(gday.index.time >= dtime(9, 15)) & (gday.index.time < dtime(15, 30))]
                    if len(gday):
                        figt = go.Figure(go.Candlestick(x=gday.index, open=gday.Open, high=gday.High, low=gday.Low, close=gday.Close,
                                                        increasing=dict(line=dict(color=UP), fillcolor=UP),
                                                        decreasing=dict(line=dict(color=DOWN), fillcolor=DOWN), name="Price"))
                        for nm, y, col in [("Entry", T_.entry, "#1f5f99"), ("Stop", T_.stop, DOWN), ("Target", T_.target, UP)]:
                            figt.add_hline(y=y, line=dict(color=col, dash="dash", width=1), annotation_text=f"{nm} {y:,.2f}",
                                           annotation_position="right", annotation_font=dict(size=10, color=col))
                        t_in = pd.Timestamp(T_.rec_time).tz_localize(None)
                        figt.add_trace(go.Scatter(x=[t_in], y=[T_.entry], mode="markers", name="Paper entry",
                                                  marker=dict(symbol="triangle-up" if T_.side == 1 else "triangle-down", size=14,
                                                              color="#1f5f99", line=dict(color="#fff", width=1.5))))
                        if T_.exit_time:
                            figt.add_trace(go.Scatter(x=[pd.Timestamp(T_.exit_time)], y=[T_.exit_price], mode="markers",
                                                      name="Paper exit", marker=dict(symbol="x", size=12, color="#121212")))
                        if T_.deadline:
                            figt.add_vrect(x0=t_in, x1=pd.Timestamp(T_.deadline), fillcolor="#1f5f99", opacity=0.07, line_width=0,
                                           annotation_text="execution window", annotation_position="top left",
                                           annotation_font=dict(size=10))
                        figt.update_layout(height=330, margin=dict(l=8, r=78, t=8, b=8), xaxis_rangeslider_visible=False,
                                           template="plotly_white", legend=dict(orientation="h", y=1.1, font=dict(size=11)),
                                           font=dict(family="Libre Franklin, sans-serif"))
                        st.plotly_chart(figt, width="stretch", config={"displayModeBar": False}, key=f"tl_chart_{T_.key}")
            except Exception:
                pass

            st.markdown('<div class="sl" style="font-weight:700;margin:10px 0 2px">Your review of this recommendation</div>',
                        unsafe_allow_html=True)
            if IS_ADMIN:
                ok_edit = admin_gate("tradelog")
                hv = T_.human or {}
                c1, c2 = st.columns([1.4, 2.6])
                verdict = c1.radio("Was the recommendation sound?", ["agree", "disagree", "unsure"], horizontal=True,
                                   index=["agree", "disagree", "unsure"].index(hv.get("verdict", "unsure")),
                                   format_func={"agree": "👍 Agree", "disagree": "👎 Disagree", "unsure": "🤔 Unsure"}.get,
                                   key=f"hv_{T_.key}", disabled=not ok_edit)
                tags = c2.multiselect("What drove it, in your view?", ["Market direction", "Entry timing", "Stop placement",
                                      "Target too far", "Window too short", "Window too long", "News / event", "Volume",
                                      "Position size", "Good setup", "Bad setup", "Luck / noise"],
                                      default=hv.get("tags", []), key=f"ht_{T_.key}", disabled=not ok_edit)
                note = st.text_input("Note", value=hv.get("note", ""), key=f"hn_{T_.key}", disabled=not ok_edit,
                                     placeholder="What should the agents learn from this one?")
                if st.button("Save review", disabled=not ok_edit, key=f"hs_{T_.key}"):
                    who = ss.get("reviewer", "Reviewer")
                    STORE.paper_review(T_.key, dict(verdict=verdict, tags=tags, note=note, by=who, ts=now_ist().isoformat()))
                    STORE.log("Reviewer", "trade-review", f"{who} reviewed {T_.symbol} {side_w} {T_.rec_time:%d %b %H:%M}: "
                              f"{verdict}" + (f" · {', '.join(tags)}" if tags else "") + (f" — {note}" if note else ""),
                              symbol=T_.symbol, dkey=f"hrev|{T_.key}|{now_ist():%Y%m%d%H%M%S}")
                    st.toast("Review saved", icon="✅")
                    st.rerun()

            # ---------------- drivers across the log
            section("What drives the results", "every closed trade's factors, averaged")
            DT = ag.driver_table(V)
            if DT.empty:
                st.markdown('<div class="sl empty">Factors appear once trades have closed.</div>', unsafe_allow_html=True)
            else:
                mx = max(DT.avg_r.abs().max(), 0.01)
                rows_h = "".join(
                    f'<div class="drv"><div><span class="{"up" if r_.kind == "pos" else "down"}">'
                    f'{"▲ helped" if r_.kind == "pos" else "▼ hurt"}</span> · {html.escape(r_.factor)} '
                    f'<span class="note">· {int(r_.n)} trade{"s" if r_.n != 1 else ""}, {int(r_.wins)}W/{int(r_.losses)}L</span>'
                    f'<div class="bw"><i style="left:{50 if r_.avg_r >= 0 else 50 - abs(r_.avg_r) / mx * 50}%;'
                    f'width:{abs(r_.avg_r) / mx * 50}%;background:{UP if r_.avg_r >= 0 else DOWN}"></i></div></div>'
                    f'<b class="num {"up" if r_.avg_r >= 0 else "down"}">{r_.avg_r:+.2f}R</b></div>'
                    for r_ in DT.sort_values("avg_r", ascending=False).itertuples())
                st.markdown(f'<div class="sl">{rows_h}</div>', unsafe_allow_html=True)
                st.caption("▲ helped / ▼ hurt is the Analyst's reading of each factor; the bar is the average result of "
                           "closed trades where it appeared. If a 'hurt' factor keeps showing good averages, the Analyst's rule "
                           "is wrong for this market. Small counts are noisy — treat under ~10 trades as anecdotes.")
            hr_ = V[V.verdict.isin(["agree", "disagree"]) & (V.status == "CLOSED")]
            if len(hr_):
                g_ = hr_.groupby("verdict").r.agg(["size", "mean"])
                st.caption("Your reviews vs results: " + " · ".join(f"{k} — {int(v['size'])} trades, {v['mean']:+.2f}R avg"
                                                                      for k, v in g_.iterrows()))
            if not ss.get("tok"):
                pass
            st.caption("Paper trades are filled at the recommendation bar's open price and closed at the first stop, target, "
                       "window end or 15:15 — with costs. Prices come from Yahoo 5-minute bars, so real fills will differ. "
                       "'Recorded later' means the app wasn't open when the recommendation happened; the rules are the same, "
                       "but the result wasn't watched live.")

# ============================================================================ swing
with tab_s:
    # ---------------- Swing agent: technical 1–2 week positional picks, no upload needed
    section("🤖 Swing agent", f"positional trades held up to {sw.HOLD} sessions (≈ 2 weeks) · daily bars · long only")
    SW = swing_for(CFG, demo)
    if not SW:
        st.markdown('<div class="sl empty">Daily prices could not be loaded for the swing scan'
                    + (f' ({html.escape(st.session_state.get("swing_err", ""))})' if st.session_state.get("swing_err") else "")
                    + '. Try again later, or switch on demo data in Settings.</div>', unsafe_allow_html=True)
    else:
        st_all = SW["stats"].set_index("setup").loc["All setups"]
        pk_ = SW["picks"]
        n_fav = int((pk_.verdict == "Favourable").sum()) if len(pk_) else 0
        try:
            _pk = pk_.assign(_o=pk_.verdict.map({"Favourable": 0, "Unproven": 1}).fillna(2)).sort_values("_o") if len(pk_) else pk_
            DASH["swing"] = dict(n=len(pk_), fav=n_fav, active=len(SW["active"]), as_of=SW["as_of"],
                                 exp=float(st_all.exp) if st_all.n else None, trades=int(st_all.n),
                                 picks=[dict(symbol=r_.symbol, setup=r_.setup, verdict=r_.verdict) for r_ in _pk.head(3).itertuples()])
        except Exception:
            pass
        kpis([("Today's signals", str(len(pk_)), f"{n_fav} favourable · as of {SW['as_of']:%d %b} close"),
              ("Still open", str(len(SW["active"])), "earlier signals inside their 2-week window"),
              ("Past record", f"{st_all.exp:+.2f}R" if st_all.n else "—",
               f"per trade · {int(st_all.n)} trades · won {st_all.win * 100:.0f}%" if st_all.n else "no completed trades"),
              ("Nifty vs 50-day", "above ▲" if SW["market_up"] else "below ▼" if SW["market_up"] is not None else "—",
               "with the market" if SW["market_up"] else "against the market — be selective"),
              ("Risk per trade", f"₹{SW['risk_rs']:,.0f}", f"{float(CFG['risk_pct']):g}% of ₹{float(CFG['capital']):,.0f}")])
        st.markdown('<div class="sl note">Scans your watchlist every day for three setups — <b>pullback</b> to the 20-day '
                    'EMA in an uptrend, <b>breakout</b> above the 20-day high on heavy volume, and a sharp <b>RSI-2 dip</b> '
                    'above the 200-day average. Every past signal is replayed with the same plan (buy next open, stop 2 ATR '
                    f'below, target {sw.RR:g}R, exit after {sw.HOLD} sessions, costs {SW["cost_pct"]:g}% round trip), and '
                    "each pick is graded by its setup's own record: <b>Favourable</b> (proven edge), <b>Unproven</b> or "
                    '<b>Avoid</b>.</div>', unsafe_allow_html=True)
        section("Today's swing picks", "enter at the next open · quantity sized to your risk per trade")
        if pk_.empty:
            st.markdown('<div class="sl empty">No swing setup triggered on the last close. Check back after today\'s '
                        'close.</div>', unsafe_allow_html=True)
        else:
            t_ = pd.DataFrame({"Symbol": pk_.symbol, "Setup": pk_.setup, "Verdict": pk_.verdict,
                               "Close ₹": pk_.close, "Stop ₹": pk_.stop, "Stop": (pk_.stop_pct * 100).map(arrow_txt),
                               "Target ₹": pk_.target,
                               "Upside": ((pk_.target / pk_.close - 1) * 100).map(arrow_txt),
                               "Qty": pk_.qty, "Value ₹": (pk_.qty * pk_.close).round(0), "Why": pk_.why})
            sty_ = t_.style.map(lambda v: (f"color:{UP};font-weight:600" if str(v).startswith("▲") or v == "Favourable" else
                                           f"color:{DOWN};font-weight:600" if str(v).startswith("▼") or v == "Avoid" else ""),
                                subset=["Stop", "Upside", "Verdict"]).format(
                {"Close ₹": "{:,.1f}", "Stop ₹": "{:,.1f}", "Target ₹": "{:,.1f}", "Value ₹": "{:,.0f}"})
            st.dataframe(sty_, hide_index=True, width="stretch")
            st.caption("Prices are the signal-day close; the real entry is tomorrow's open, so recheck the stop distance "
                       "if it gaps. Quantity is capped at a quarter of capital per position.")
        if len(SW["active"]):
            section("Open from earlier signals", "managed by the same stop / target / 10-session rule")
            a_ = SW["active"].sort_values("day", ascending=False)
            st.dataframe(pd.DataFrame({"Symbol": a_.symbol, "Setup": a_.setup, "Signal": a_.day.dt.strftime("%d %b"),
                                       "Entry ₹": a_.entry.round(1), "Stop ₹": a_.stop.round(1),
                                       "Target ₹": a_.target.round(1), "Last ₹": a_.last.round(1),
                                       "R now": a_.r_now.round(2), "Sessions held": a_.days,
                                       "Exit by": (sw.HOLD - a_.days).astype(int).astype(str) + " more"}),
                         hide_index=True, width="stretch")
        section("Setup record", f"completed replay trades {SW['period'][0]} → {SW['period'][1]} · score 50 = no edge")
        S_ = SW["stats"]
        st.dataframe(pd.DataFrame({"Setup": S_.setup.map(lambda x: sw.SETUPS.get(x, x)), "Trades": S_.n,
                                   "Win %": (S_.win * 100).round(0), "R per trade": S_.exp.round(3),
                                   "Evidence z": S_.z.round(1), "Score": S_.score,
                                   "Hit target %": (S_.hit_target * 100).round(0), "Avg sessions": S_.days.round(1),
                                   "R · Nifty above 50-day": S_.exp_with.round(3),
                                   "R · Nifty below": S_.exp_against.round(3)}), hide_index=True, width="stretch")
        eq_ = SW["equity"]
        if len(eq_) > 5:
            fig_ = go.Figure(go.Scatter(x=eq_.exit_day, y=eq_.cum, mode="lines", line=dict(color="#121212", width=2),
                                        name="All swing trades"))
            fig_.update_layout(height=220, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                               yaxis_title="Cumulative R", font=dict(family="Libre Franklin, sans-serif", size=11))
            st.plotly_chart(fig_, width="stretch", config={"displayModeBar": False})
        st.caption("Replay on daily Yahoo prices for your watchlist (edit it in Settings). Positions are not stacked: "
                   "a stock is not re-entered while a replayed trade in it is open. Educational — not investment advice.")

        section("Which settings would have helped?", "same stocks, same prices, one change at a time")
        _swp = CFG.get("swing") or {}
        if _swp:
            _fw = SW.get("forward") or {}
            st.markdown(f'<div class="sl note"><b>Live swing settings</b> (since {html.escape(str(_swp.get("since", "?")))}): '
                        f'{html.escape(sw.describe(_swp))}.<br>Since the switch: '
                        + (f'{_fw["n"]} closed trades, {_fw["exp"]:+.3f}R per trade, won {_fw["win"] * 100:.0f}%.'
                           if _fw.get("n") else "no trades have closed yet — give it 2–3 weeks.")
                        + '</div>', unsafe_allow_html=True)
            if st.button("↩️ Back to the default swing settings", key="sw_reset",
                         disabled=bool(ADMIN_PIN) and not IS_ADMIN):
                v = save_cfg(STORE, CFG_STATE, ag.merged({**CFG, "swing": {}}), "Swing agent: back to default settings",
                             ss.get("reviewer", "Reviewer"), {"swing": {}})
                swing_cached.clear(), swing_compare_cached.clear()
                st.toast(f"Swing settings back to default (v{v})", icon="↩️")
                st.rerun()
        st.markdown('<div class="sl note">Each row replays the swing agent with one change. To avoid picking a setting '
                    'that only looks good because it fitted the past, every row is judged twice: on the <b>earlier '
                    'two-thirds</b> of the history (where you would have chosen it) and on the <b>last third</b> (a check '
                    'it never saw). Only <b>Holds up</b> — better than today\'s setting in both periods, profitable in the '
                    'later one, with z ≥ 1 — is worth switching to.</div>', unsafe_allow_html=True)
        if st.toggle("Run the comparison (takes ~30 s the first time each day)", key="sw_cmp"):
            try:
                CMP = swing_compare_cached(
                    tuple(sorted({str(x).strip().upper() for x in CFG["watchlist"] if str(x).strip()})), demo,
                    f"{now_ist():%Y-%m-%d}", float(CFG.get("swing_cost_pct", 0.25)),
                    json.dumps(CFG.get("swing") or {}, sort_keys=True))
            except Exception as e:
                CMP = None
                st.caption(f"Comparison failed: {type(e).__name__}: {e}")
            if CMP is not None and len(CMP):
                cut_ = CMP.attrs.get("cut")
                c_ = pd.DataFrame({"Setting": CMP.name, "Change": CMP.what, "Trades": CMP.n,
                                   "Win %": (CMP.win * 100).round(0), "R per trade": CMP.exp.round(3),
                                   "Total R": CMP.total.round(1), "Score": CMP.score,
                                   "R · earlier ⅔": CMP.exp_early.round(3), "R · last ⅓": CMP.exp_late.round(3),
                                   "Verdict": CMP.verdict})
                st.dataframe(c_.style.map(lambda v: (f"color:{UP};font-weight:600" if v == "Holds up" else
                                                     f"color:{DOWN};font-weight:600" if v in ("Worse", "Only fitted the past")
                                                     else ""), subset=["Verdict"]),
                             hide_index=True, width="stretch")
                good_ = CMP[CMP.verdict == "Holds up"].sort_values("exp_late", ascending=False)
                _sw_edit = ((not ADMIN_PIN) or IS_ADMIN) and not CFG_STATE.get("offline")
                for _i, g2_ in good_.iterrows():
                    if st.button(f"✓ Switch the swing agent to: {g2_['name']} ({g2_.what})", key=f"swa_{_i}",
                                 disabled=not _sw_edit, type="primary", width="stretch"):
                        _new = {**g2_.params, "since": f"{now_ist():%Y-%m-%d}"}
                        v = save_cfg(STORE, CFG_STATE, ag.merged({**CFG, "swing": _new}),
                                     f"Swing agent: {g2_['name']} — holds up on unseen history "
                                     f"({g2_.exp_early:+.3f}R earlier, {g2_.exp_late:+.3f}R later)",
                                     ss.get("reviewer", "Reviewer"), {"swing": _new})
                        swing_cached.clear(), swing_compare_cached.clear()
                        st.toast(f"Swing settings v{v} are live — tracked from today", icon="✅")
                        st.rerun()
                if not _sw_edit:
                    st.caption("Switching settings needs the admin PIN (Settings).")
                if len(good_):
                    g_ = good_.iloc[0]
                    st.markdown(f'<div class="sl note"><b>Best tested change: {html.escape(g_["name"])}</b> '
                                f'({html.escape(g_.what)}) — {g_.exp_early:+.3f}R per trade in the earlier period and '
                                f'{g_.exp_late:+.3f}R in the last third. Paper-trade it for a few weeks before using real '
                                'money.</div>', unsafe_allow_html=True)
                else:
                    st.markdown('<div class="sl note"><b>No single change holds up.</b> None of these tweaks makes the '
                                'swing agent reliably profitable on your watchlist — treat its picks as ideas to research, '
                                'not trades.</div>', unsafe_allow_html=True)
                st.caption((f"Split date {cut_:%d %b %Y}. " if cut_ is not None else "")
                           + "Eight settings were tried, so one can look good by chance — that is why the later-period "
                             "check matters. Past replays do not guarantee future returns. Educational — not investment advice.")

    section("📊 Fundamentals screen (CHEETAH)", "weeks to months · needs a fundamentals CSV")
    st.markdown('<div class="sl note">Upload a fundamentals export (e.g. Screener.in) with at least: symbol, pe, roe, '
                'eps, profit_growth_3y, sales_growth_3y, debt_to_equity, promoter_holding, mcap_cr. Optional columns '
                '(roce, pledge_pct, piotroski, peg, cfo, net_profit…) switch on the enhanced rules.</div>',
                unsafe_allow_html=True)
    up = st.file_uploader("Fundamentals CSV", type="csv")
    fund = None
    if up is not None:
        fund = ce.read_fundamentals(up)
    elif demo:
        fund, _, _ = ce.demo_swing(panel=False)
    if fund is None:
        st.markdown('<div class="sl empty">Upload a CSV, or switch on demo data in Settings to see how this works.</div>',
                    unsafe_allow_html=True)
    else:
        px = load_daily(tuple(sorted(fund.symbol.unique())), demo and up is None)
        d, skipped = ce.run_screen(fund, px)
        kpis([("Universe", len(d), "companies"), ("Original", int(d.pass_original.sum()), "pass CHEETAH"),
              ("Enhanced", int(d.pass_enhanced.sum()), "pass all rules"),
              ("Safety", int(d.pass_safety.sum()), "pass safety gates"),
              ("Prices as of", f'{px.index[-1]:%d %b}', "daily close")])
        if skipped:
            st.caption("Rules skipped (columns missing): " + ", ".join(skipped))
        mode = st.radio("Show", ["Score ranking", "Enhanced screen", "Original CHEETAH"], horizontal=True)
        view = {"Score ranking": d[d.pass_safety], "Enhanced screen": d[d.pass_enhanced],
                "Original CHEETAH": d[d.pass_original]}[mode]
        view = view[view.stop.notna()]
        n = st.slider("How many", 5, 50, 20)
        out = view.head(n)
        section("Picks", "entry, stop and review level for each")
        if out.empty:
            st.markdown('<div class="sl empty">Nothing passes this screen today.</div>', unsafe_allow_html=True)
        else:
            t = pd.DataFrame({
                "Symbol": out.symbol, "Price ₹": out.price, "Score": out.score.round(0),
                "Quality": (out.s_quality * 100).round(0) if "s_quality" in out else np.nan,
                "Growth": (out.s_growth * 100).round(0) if "s_growth" in out else np.nan,
                "Value": (out.s_value * 100).round(0) if "s_value" in out else np.nan,
                "Momentum": (out.s_momentum * 100).round(0) if "s_momentum" in out else np.nan,
                "6m": (out.mom_6 * 100).map(arrow_txt),
                "Entry": out.entry_zone,
                "Stop ₹": out.stop, "Stop": ((out.stop / out.price - 1) * 100).map(arrow_txt),
                "Review at ₹": out.review_at, "Upside": ((out.review_at / out.price - 1) * 100).map(arrow_txt),
                "Fails": out.fails,
            })
            sty = t.style.map(lambda v: (f"color:{UP};font-weight:600" if str(v).startswith("▲") else
                                         f"color:{DOWN};font-weight:600" if str(v).startswith("▼") else ""),
                              subset=["6m", "Stop", "Upside"]).format(
                {"Price ₹": "{:,.1f}", "Stop ₹": "{:,.1f}", "Review at ₹": "{:,.1f}", "Score": "{:.0f}",
                 "Quality": "{:.0f}", "Growth": "{:.0f}", "Value": "{:.0f}", "Momentum": "{:.0f}"})
            st.dataframe(sty, hide_index=True, width="stretch",
                         column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100,
                                                                                 format="%d")})
        st.markdown(
            '<div class="sl" style="font-size:14px;line-height:1.55;margin-top:10px">'
            '<b>Exit rules for swing picks</b><br>'
            '<span class="down">▼</span> <b>Stop-loss:</b> exit on a daily close below the stop (the 200-day EMA, '
            'never more than 15% below the price).<br>'
            '<span class="up">▲</span> <b>Review at 2× risk:</b> consider booking part of the gain and trailing the '
            'stop up to the 50-day average.<br>'
            '↻ <b>Re-check monthly:</b> exit if it drops out of the top 50 by score or fails two or more safety rules.<br>'
            '<span class="note">This is a shortlist, not a verdict — read results, the annual report and governance '
            'news before buying.</span></div>', unsafe_allow_html=True)
        st.download_button("Download full ranked list", d.to_csv(index=False), "cheetah_ranked.csv", "text/csv")


# ============================================================================ analyst desk (shadow mode)
@st.cache_data(ttl=86400, show_spinner=False, max_entries=4)
def desk_history(demo, symbols, day, cost, data_v=ag.CACHE_VERSION):
    """The rule desk's views on every past session (point in time) and every stock's 09:30→15:15 move."""
    data, idx = intraday_history(demo, symbols, day)
    if not data:
        return None
    P = {s_: dk.prep(df) for s_, df in data.items()}
    ib = idx.get("intraday") if isinstance(idx, dict) else None
    NP = dk.prep(ib) if isinstance(ib, pd.DataFrame) and len(ib) else None
    sent = {}
    try:
        sl = get_store(demo).sentinel_list(days=90)
        for r_ in sl.itertuples():
            sent.setdefault(pd.Timestamp(r_.day).date(), {})[r_.symbol] = dict(level=r_.level, reasons=(r_.data or {}).get("reasons"))
    except Exception:
        pass
    days_ = sorted(set().union(*[set(p_["days"]) for p_ in P.values() if p_]))
    days_ = [d_ for d_ in days_ if d_ < pd.Timestamp(day).date()]
    calls, pm_calls, outs = dk.rule_history(P, NP, idx.get("vix") if isinstance(idx, dict) else None, sent, days_)
    return dict(calls=calls, pm=pm_calls, outs=outs)


PROVIDER_NAMES = {k_: v_["name"] for k_, v_ in ag.PROVIDERS.items()}


@st.cache_resource
def _desk_attempts():
    return {}


def _desk_log(store):
    try:
        return store.kv_get("desk_llm_log", []) or []
    except Exception:
        return []


def _desk_calls(log, kind="views"):
    out = []
    for e in log:
        d_ = pd.Timestamp(e["day"]).date()
        if kind == "views":
            out += [dict(v, day=d_) for v in e.get("views") or []]
        else:
            out += [dict(day=d_, symbol=f["symbol"], view=f["side"], confidence=f.get("size", 1), thesis=f.get("why", ""))
                    for f in ((e.get("pm") or {}).get("focus") or [])]
    return out


def _nanfree(d):
    return {k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in d.items()}


# ---- pre-market desk (08:30 IST brief from global cues) — written by the scheduled job, or here as a fallback
@st.cache_data(ttl=900, show_spinner=False, max_entries=4)
def premarket_cues_cached(token):
    """Hourly global cues for ~60 days (Yahoo). Point in time is enforced by premarket.moves(), not here."""
    try:
        return pm.fetch_cues()
    except Exception:
        return {}


@st.cache_data(ttl=86400, show_spinner=False, max_entries=4)
def premarket_history(demo, symbols, day, data_v=ag.CACHE_VERSION):
    """The rule brief on every past session, and each stock's gap / open→15:15 / 09:30→15:15 moves."""
    data, idx = intraday_history(demo, symbols, day)
    if not data or demo:
        return None
    oo = {(d_, s_): v_ for s_, df_ in data.items() for d_, v_ in pm.open_outcomes(df_).items()}
    days_ = sorted({d_ for d_, _ in oo if d_ < pd.Timestamp(day).date()})
    series = premarket_cues_cached(f"hist-{day}")
    ents = pm.rule_history(series, data, ag.SECTOR, days_) if series else []
    mbd = {d_: m_ for i_, d_ in enumerate(days_[1:], 1) if series and (m_ := pm.moves(series, d_, days_[i_ - 1]))}
    ib = idx.get("intraday") if isinstance(idx, dict) else None
    n_oo = pm.open_outcomes(ib) if isinstance(ib, pd.DataFrame) and len(ib) else {}
    return dict(entries=ents, oo=oo, days=days_, moves=list(mbd.values()), moves_by_day=mbd, nifty_oo=n_oo)


def _premarket_log(store):
    try:
        return store.kv_get("premarket_log", []) or []
    except Exception:
        return []


def _postmarket_log(store):
    try:
        return store.kv_get("postmarket_log", []) or []
    except Exception:
        return []


def _premarket_today(store, day):
    return next((e for e in _premarket_log(store) if str(e.get("day")) == str(day)), None)


if tab_d is not None:
    with tab_d:
        cost_ = float(CFG["cost_pct"])
        ss_ = st.session_state
        section("Analyst desk", "research analysts · macro strategist · portfolio manager — shadow mode")
        st.markdown('<div class="sl note">At 09:30 IST the desk meets with only what is known by then — the first 15 '
                    'minutes, earlier sessions and the Sentinel\'s pre-open notes. Each <b>research analyst</b> gives a '
                    'view on one stock for the rest of the day (long, short or no view) with a thesis and what would '
                    'prove it wrong; the <b>portfolio manager</b> turns the views, the market regime and the armed '
                    'strategy specialists into a plan. Every view is <b>scored like a real desk scores its analysts</b>: '
                    f'the stock\'s move from 09:30 to 15:15 in the called direction, minus {cost_:g}% costs. An LLM '
                    f'({html.escape(LLM_NAME)}) writes the views when its API key is set; a rule-based analyst runs alongside as the benchmark it '
                    'has to beat. <b>Shadow mode</b>: the desk never changes a live trade — its record decides whether '
                    'it should.</div>', unsafe_allow_html=True)
        try:
            H = desk_history(demo, symbols, f"{now_ist():%Y-%m-%d}", cost_)
        except Exception as e:
            H = None
            STORE.log("Desk", "error", f"Desk history could not be built: {e}", dkey=f"desk-err|{now_ist():%Y%m%d%H}")
        tok_ = f"{ss_.get('tok', 0)}-{int(ss_.get('tok_t', time.time()) // 60)}"
        live_, _ = fetch_intraday(symbols, demo, 15, tok_)
        lidx_ = fetch_index_cached(demo, 0 if demo else tok_)
        focus_ = rs.focus_symbols(list(live_), int(CFG.get("focus_n") or 20) or 20)
        LP = {s_: dk.prep(live_[s_]) for s_ in focus_ if s_ in live_}
        ib_ = lidx_.get("intraday")
        NP_ = dk.prep(ib_) if isinstance(ib_, pd.DataFrame) and len(ib_) else None
        d_live = max((max(p_["days"]) for p_ in LP.values() if p_), default=now_ist().date())
        if not demo:
            d_live = min(d_live, now_ist().date())
        briefs = {s_: dk.brief(p_, d_live) for s_, p_ in LP.items()}
        sent_today = {}
        try:
            sl_ = STORE.sentinel_list(days=3)
            for r_ in sl_[sl_.day == str(d_live)].itertuples():
                sent_today[r_.symbol] = dict(level=r_.level, reasons=(r_.data or {}).get("reasons"))
        except Exception:
            pass
        mac = dk.macro(NP_, briefs, lidx_.get("vix"), d_live)
        met = sum(1 for b_ in briefs.values() if b_ and np.isfinite(b_["m15"])) >= max(3, len(briefs) // 2)

        # ---- records: rules over history; Claude from its stored notes
        outs = dict(H["outs"]) if H else {}
        for s_, p_ in LP.items():                                   # today's move, once 15:15 has passed
            for d_, o_ in p_["out"].items():
                outs.setdefault((d_, s_), o_)
        R_ = dk.score(H["calls"], outs, cost_) if H else pd.DataFrame()
        RP_ = dk.score(H["pm"], outs, cost_) if H else pd.DataFrame()
        LOG = _desk_log(STORE)
        C_ = dk.score(_desk_calls(LOG), outs, cost_)
        CP_ = dk.score(_desk_calls(LOG, "pm"), outs, cost_)
        sR, sRP, sC, sCP = dk.summary(R_), dk.summary(RP_), dk.summary(C_), dk.summary(CP_)

        # ---- today's Claude desk: once a day after 09:30 on market days, never in demo
        entry = next((e for e in LOG if str(e.get("day")) == str(d_live)), None)
        att = _desk_attempts()
        can_llm = bool(API_KEY) and not demo and met and d_live == now_ist().date() and now_ist().weekday() < 5
        if can_llm and entry is None and time.time() - att.get(str(d_live), 0) > 1800:
            att[str(d_live)] = time.time()
            armed_ = PANEL.get("armed") if PANEL else None
            with st.spinner(f"The analyst desk is writing today's notes ({LLM_NAME})…"), cb.run("Analyst desk"):
                xc_ = nse_desk_cached(tuple(focus_), str(d_live)) if nsemcp.CFG["enabled"] else {}
                if xc_.get("macro"):
                    mac = dict(mac, exchange=xc_["macro"])
                prior_ = pm.prior_text(_premarket_today(STORE, d_live))
                vws, err1 = dk.llm_views(focus_, briefs, mac, sent_today, dk.record_text(sC), dk.lessons(C_), API_KEY, cost_,
                                         exch=xc_.get("stocks"), prior=prior_)
                pm_, err2 = dk.llm_pm(vws, mac, armed_, dk.record_text(sC), API_KEY, cost_, prior=prior_) if vws else (None, err1)
            if vws:
                entry = dict(day=str(d_live), ts=now_ist().isoformat(), provider=LLM_PROVIDER,
                             analyst_model=ag.llm_model("fast"), pm_model=ag.llm_model("smart") if pm_ else None, macro=_nanfree(mac), views=vws,
                             prior=bool(prior_),
                             pm=pm_ or dk.rule_pm(vws, mac, armed_))
                LOG = sorted([e for e in LOG if str(e.get("day")) != str(d_live)] + [entry], key=lambda e: e["day"])[-90:]
                try:
                    STORE.kv_set("desk_llm_log", LOG)
                except Exception:
                    pass
                STORE.log("Desk", "notes", f"{LLM_NAME} desk ({ag.llm_model('fast')}): {sum(v['view'] != 'none' for v in vws)} views on {len(vws)} "
                          f"stocks; PM stance {entry['pm'].get('stance')}" + ("" if pm_ else f" (PM fell back to rules: {err2})"),
                          dkey=f"desk|{d_live}")
            else:
                STORE.log("Desk", "error", f"{LLM_NAME} desk did not answer ({err1}); rule desk used", dkey=f"desk-llm-err|{d_live}")

        if entry:
            views_today, pm_today = entry["views"], entry["pm"]
            by_ = PROVIDER_NAMES.get(entry.get("provider", "anthropic"), "LLM")
        else:
            views_today = [dk.rule_view(s_, briefs.get(s_), mac, sent_today.get(s_)) for s_ in focus_ if s_ in briefs]
            pm_today, by_ = dk.rule_pm(views_today, mac, PANEL.get("armed") if PANEL else None), "Rules"

        # ---- today
        kpis([("Desk", by_, ("writes today's views" if entry else "no LLM key" if not API_KEY else
                             "LLM writes at 09:30 IST" if not met else "LLM unavailable today")),
              ("Regime", dk.REGIME_TXT.get(pm_today.get("regime", mac["regime"]), "—"), f"rule read: {dk.REGIME_TXT[mac['regime']]}"),
              ("Nifty first 15 min", f"{mac['n_m15']:+.2f}%" if np.isfinite(mac["n_m15"]) else "—",
               f"gap {mac['n_gap']:+.2f}%" if np.isfinite(mac["n_gap"]) else ""),
              ("Breadth", f"{mac['breadth'] * 100:.0f}%" if np.isfinite(mac["breadth"]) else "—", "focus stocks up"),
              ("Stance", {"normal": "Normal", "cautious": "Cautious", "stand_aside": "Stand aside"}.get(pm_today.get("stance"), "—"),
               f"session {d_live:%d %b}")])
        if not met:
            st.info("The desk meets at 09:30 IST, once the first 15 minutes are in. Its track record is below.")
        else:
            fc = pm_today.get("focus") or []
            # the plan only counts as recommendations once the desk that wrote it has a proven record
            DESK_OK, DESK_WHY = dk.trusted(CP_ if entry else RP_)
            verdict_, why_ = dk.day_verdict(pm_today, DESK_OK, DESK_WHY)
            if verdict_ == "skip":
                st.markdown('<div class="sl warnbox"><b>No-trade day.</b> ' + html.escape(why_.capitalize())
                            + ' — nothing here is worth real money today.</div>', unsafe_allow_html=True)
            elif verdict_ == "practice":
                st.markdown('<div class="sl warnbox"><b>Practice only — not trade recommendations.</b> These calls are '
                            f'for paper trading because {html.escape(why_)}. They count as recommendations once the record '
                            'is long enough and still positive after costs.</div>', unsafe_allow_html=True)
            st.markdown('<div class="sl prop"><div class="t">Portfolio manager — today\'s plan</div><div>'
                        + html.escape(pm_today.get("note", "")) + "</div>"
                        + ("".join(f'<div>• <b>{html.escape(f_["symbol"])}</b> {"▲ long" if f_["side"] == "long" else "▼ short"} · '
                                   f'size {f_["size"]:.2f}× · {html.escape(f_.get("why", ""))}</div>' for f_ in fc)
                           or "<div>• No focus trades.</div>")
                        + f'<div class="note">Favour: {html.escape(", ".join(pm_today.get("favour") or []) or "—")} · '
                          f'Avoid: {html.escape(", ".join(pm_today.get("avoid") or []) or "—")}</div></div>',
                        unsafe_allow_html=True)
            rows_ = []
            for v in views_today:
                b_ = briefs.get(v["symbol"]) or {}
                last_ = float(live_[v["symbol"]].Close.iloc[-1]) if v["symbol"] in live_ else np.nan
                side_ = {"long": 1, "short": -1}.get(v["view"], 0)
                px_ = b_.get("price", np.nan)
                mv = (last_ / px_ - 1) * 100 * side_ if side_ and px_ and np.isfinite(px_) else np.nan
                rows_.append({"Stock": v["symbol"], "View": {"long": "▲ Long", "short": "▼ Short"}.get(v["view"], "— none"),
                              "Conf.": v["confidence"], "Thesis": v["thesis"], "Wrong if": v.get("invalidation", ""),
                              "Setup": v.get("setup", ""), "Since 09:30": mv})
            st.dataframe(pd.DataFrame(rows_).style.format({"Conf.": "{:.2f}",
                                                           "Since 09:30": lambda x: "" if pd.isna(x) else f"{x:+.2f}%"}),
                         hide_index=True, width="stretch")

        # ---- track record
        section("Track record", f"after {cost_:g}% costs · views held 09:30 → 15:15 · 'no view' scores zero")

        def _k(name, s_):
            if not s_.get("calls"):
                return (name, "—", "no scored calls yet")
            return (name, f"{s_['avg']:+.2f}%", f"per call · {s_['calls']} calls · right {s_['hit'] * 100:.0f}% · {s_['days']} sessions")
        kpis([_k("LLM analysts", sC), _k("LLM PM focus", sCP), _k("Rule analysts", sR), _k("Rule PM focus", sRP)])
        if not API_KEY:
            st.info("No LLM is connected, so the desk runs on its rule-based analysts. Free options: a Groq key "
                    "(console.groq.com) as `GROQ_API_KEY`, or a Gemini key (aistudio.google.com) as `GEMINI_API_KEY`, "
                    "in the Streamlit app's Settings → Secrets; `ANTHROPIC_API_KEY` uses Claude (paid). From the next "
                    "market day the LLM writes the views at 09:30 IST and builds its own record next to the rules — "
                    "two calls a day, well inside the free limits.")
        elif LOG:
            used_ = sorted({f"{PROVIDER_NAMES.get(e.get('provider', 'anthropic'), '?')} · {e.get('analyst_model', '?')}" for e in LOG})
            st.caption("LLM desk notes written by: " + ", ".join(used_) + ". Compare records only across enough sessions.")
        if not R_.empty and (R_.view != "none").any():
            cur = R_[R_.view != "none"].groupby("day").net.sum().cumsum().rename("Rule analysts").to_frame()
            if not C_.empty and (C_.view != "none").any():
                cur = cur.join(C_[C_.view != "none"].groupby("day").net.sum().cumsum().rename("LLM analysts"),
                               how="outer").ffill()
            st.line_chart(cur, height=200)
            st.caption("Cumulative % after costs, summed over each session's calls. Every point is a view written "
                       "before the outcome — a desk earns its place only if this keeps rising.")
        try:
            hrows = history_cached(demo, symbols, f"{now_ist():%Y-%m-%d}", ARGS_KEY, A)[0]
            vb = {(c["day"], c["symbol"]): c["view"] for c in (H["calls"] if H else [])}
            vb.update({(c["day"], c["symbol"]): c["view"] for c in _desk_calls(LOG)})
            F_ = dk.as_filter(hrows, vb)
            if sum(v["n"] for v in F_.values()):
                section("Desk as a filter", "the live engine's own signals after 09:30, grouped by the desk's view")
                kpis([(k.capitalize() if k != "no view" else "No view", f"{v['avg']:+.2f}R" if v["n"] else "—",
                       f"{v['n']} signals · won {v['win'] * 100:.0f}%" if v["n"] else "no signals") for k, v in F_.items()])
                st.caption("If signals the desk agrees with clearly beat those it opposes, over enough signals, the desk is "
                           "adding judgement the rules lack and can be promoted from shadow mode to a filter.")
        except Exception:
            pass
        src_ = C_ if not C_.empty else R_
        if not src_.empty:
            with st.expander("Lessons the desk keeps (costliest recent calls)"):
                st.text(dk.lessons(src_, 8) or "No losing calls yet.")

        # ---- NSE research sub-agent: the LLM calls NSE's MCP tools (Bhavcopy + Live) itself to answer one question
        section("NSE research agent", "ask about any NSE stock or index — answered from NSE's own MCP data")
        if not nsemcp.CFG["enabled"]:
            st.caption("NSE MCP is switched off (NSE_MCP = \"off\" in Secrets).")
        elif demo:
            st.caption("Switch Demo mode off to use the NSE research agent — it reads the real exchange data.")
        else:
            with st.form("nse_research"):
                q_ = st.text_input("Question", placeholder="e.g. How has TCS done against Nifty IT over 6 months, and any ex-dates coming up?")
                sym_ = st.text_input("Stock symbol (optional — used for the snapshot when no LLM key is set)", max_chars=20)
                go_ = st.form_submit_button("Ask the NSE agent")
            if go_ and (q_.strip() or sym_.strip()):
                if API_KEY and q_.strip():
                    with st.spinner(f"{LLM_NAME} is calling NSE's tools…"), cb.run("NSE research agent"):
                        res_ = nsemcp.research(q_.strip() + (f" (symbol: {sym_.strip().upper()})" if sym_.strip() else ""), API_KEY)
                    if res_["answer"]:
                        st.markdown(res_["answer"])
                    else:
                        st.warning(f"The NSE agent could not answer ({res_['error']}).")
                    if res_["steps"]:
                        st.caption("Tools called: " + " → ".join(
                            f"{s_['tool']}({', '.join(f'{k}={v}' for k, v in (s_['args'] or {}).items())})"
                            + ("" if s_["ok"] else " ✗") for s_ in res_["steps"]))
                    STORE.log("Research", "question", f"{LLM_NAME} NSE agent: {q_.strip()[:120]} — "
                              f"{len(res_['steps'])} tool call(s)" + (f", error {res_['error']}" if res_["error"] else ""),
                              dkey=f"nse-research|{time.time():.0f}")
                else:
                    lines_ = nsemcp.research_fallback(sym_.strip().upper())
                    if not API_KEY and q_.strip():
                        st.caption(f"No LLM key, so here is the rule-based NSE snapshot instead — {LLM_SETUP}."
                                   + ("" if sym_.strip() else " Add a stock symbol to include that stock; "
                                      "without one the snapshot covers the market only."))
                    st.markdown("\n".join(f"- {x}" for x in lines_) or "NSE's MCP servers did not answer.")
            st.caption(nsemcp.DISCLAIMER)

# ============================================================================ pre-market desk (shadow mode)
def _pm_score(calls, oo, cost, syms):
    """Score 08:30 biases from the 09:15 open to 15:15 on the focus stocks."""
    mo = {k: v[1] for k, v in oo.items() if np.isfinite(v[1])}
    return dk.score([c for c in calls if c["symbol"] in syms], mo, cost)


if tab_p is not None:
    with tab_p:
        cost_p = float(CFG["cost_pct"])
        section("Pre-market desk", "08:30 IST brief from global cues · open check · 09:30 revision — shadow mode")
        st.markdown('<div class="sl note">By 09:30 most of the overnight global move is already in the opening gap. So at '
                    '<b>08:30 IST</b> the desk forms its own view from what moved while India was shut — the US close '
                    '(including US semiconductors for IT), Asia\'s morning, USD/INR, the dollar, the US 10-year yield, '
                    'crude, copper and the US-listed shares of Infosys, Wipro, HDFC Bank and ICICI Bank — plus the '
                    'Sentinel\'s overnight news. It writes a <b>regime prior</b>, <b>sector tilts</b> and a '
                    '<b>conditional plan</b> per focus stock. At the <b>09:15 open</b> it checks whether the gap has '
                    'already used the idea up. At <b>09:30</b> the Analyst desk starts from this view and revises it. '
                    f'All three are scored: the 08:30 bias from the 09:15 open to 15:15, minus {cost_p:g}% costs, and the '
                    '09:30 revision on whether changing the view helped. <b>Shadow mode</b>: nothing here changes a live '
                    'trade.</div>', unsafe_allow_html=True)
        if demo:
            st.info("The pre-market desk reads real global markets — switch Demo mode off to see it.")
        else:
            try:
                PH = premarket_history(demo, symbols, f"{now_ist():%Y-%m-%d}")
            except Exception as e:
                PH = None
                STORE.log("PreMarket", "error", f"Pre-market history could not be built: {e}", dkey=f"pm-err|{now_ist():%Y%m%d%H}")
            PLOG = _premarket_log(STORE)
            now_p = now_ist()
            today_p = now_p.date()
            pe = next((e for e in PLOG if str(e.get("day")) == str(today_p)), None)

            # fallback: the scheduled job did not write today's brief — build it here (cues still cut at 08:30)
            att_p = _desk_attempts()
            if (pe is None and now_p.weekday() < 5 and dtime(8, 30) <= now_p.time() < dtime(15, 30)
                    and time.time() - att_p.get(f"pm|{today_p}", 0) > 1800):
                att_p[f"pm|{today_p}"] = time.time()
                ser_ = premarket_cues_cached(f"{now_p:%Y%m%d%H}-{now_p.minute // 15}")
                dl_ = lidx_.get("daily") if isinstance(lidx_, dict) else None
                prev_ = sorted({d_.date() for d_ in pd.to_datetime(dl_.index)} if dl_ is not None and len(dl_) else set())
                prev_ = [d_ for d_ in prev_ if d_ < today_p]
                if ser_ and prev_:
                    vx_ = lidx_.get("vix")
                    vx_ = float(vx_.iloc[-1]) if vx_ is not None and len(vx_) else None
                    use_llm_ = bool(API_KEY) and now_p.time() < dtime(9, 15)      # after the open an LLM would see too much
                    with st.spinner("Writing the 08:30 pre-market brief…"):
                        pe, perr_ = pm.build(ser_, today_p, prev_[-1], focus_, ag.SECTOR, PH["moves"] if PH else [], vx_,
                                             sent_today, (mac.get("exchange") if isinstance(mac, dict) else None),
                                             "no scored briefs yet", API_KEY if use_llm_ else None, cost_p, LLM_PROVIDER,
                                             ag.llm_model("smart"),
                                             po.lessons_text(next((e for e in reversed(_postmarket_log(STORE))
                                                                   if str(e.get("day")) < str(today_p)), None)))
                    if pe:
                        pe["source"] = "app (scheduled job had not run)"
                        PLOG = sorted([e for e in PLOG if str(e.get("day")) != str(today_p)] + [pe], key=lambda e: e["day"])[-90:]
                        try:
                            STORE.kv_set("premarket_log", PLOG)
                        except Exception:
                            pass
                        STORE.log("PreMarket", "brief", f"08:30 brief built in the app ({'LLM' if pe.get('llm') else 'rules'})"
                                  + (f"; LLM: {perr_}" if perr_ else ""), dkey=f"premarket|{today_p}")

            # ---- today
            oo_live = {}
            for s_, df_ in live_.items():
                for d_, v_ in pm.open_outcomes(df_).items():
                    oo_live[(d_, s_)] = v_
            ni_ = lidx_.get("intraday") if isinstance(lidx_, dict) else None
            n_oo = pm.open_outcomes(ni_) if isinstance(ni_, pd.DataFrame) and len(ni_) else {}
            n_gap = n_oo.get(today_p, (np.nan,))[0]
            if pe:
                b_ = pe.get("llm") or pe["rules"]
                by_p = PROVIDER_NAMES.get(pe.get("provider") or "", "LLM") if pe.get("llm") else "Rules"
                nb_ = sum(p_["bias"] != "none" for p_ in b_["plans"])
                kpis([("Brief", by_p, f"{pd.Timestamp(pe['ts']).tz_convert(ce.IST):%H:%M} IST · {pe.get('source', '')}"
                       if str(pe.get("ts", "")).endswith("Z") else pe.get("source", "")),
                      ("Regime prior", pm.REGIME_TXT.get(b_["regime"], "—"), f"rule read: {pm.REGIME_TXT[pe['rules']['regime']]}"),
                      ("Implied Nifty open", f"{b_['implied_gap']:+.2f}%", "a rough guide from the cues"),
                      ("Nifty opened", f"{n_gap:+.2f}%" if np.isfinite(n_gap) else "—", "at 09:15" if np.isfinite(n_gap) else "after 09:15"),
                      ("Biases", nb_, f"of {len(b_['plans'])} focus stocks")])
                st.markdown('<div class="sl prop"><div class="t">08:30 brief</div><div>' + html.escape(b_.get("note", ""))
                            + f'</div><div class="note">Open check: {html.escape(pm.market_check(n_gap, b_["implied_gap"]))}</div></div>',
                            unsafe_allow_html=True)
                c1_, c2_ = st.columns([1, 1])
                with c1_:
                    st.markdown("**What moved while India was shut**")
                    cr_ = [{"": pm.CUE[k]["group"], "Cue": pm.CUE[k]["label"],
                            "Change": (f"{v['chg']:+.0f} bp" if k == "us10y" else f"{v['chg']:+.2f}%"), "As of (IST)": v["asof"]}
                           for k, v in (pe.get("cues") or {}).items() if k in pm.CUE]
                    st.dataframe(pd.DataFrame(cr_), hide_index=True, width="stretch", height=min(35 * (len(cr_) + 1) + 3, 420))
                with c2_:
                    st.markdown("**Sector tilts at the open**")
                    tl_ = {k: v for k, v in (b_.get("tilts") or {}).items() if k != "Insurance"}
                    if tl_:
                        tk_ = sorted(tl_, key=lambda k: tl_[k])
                        fig_ = go.Figure(go.Bar(x=[tl_[k] for k in tk_], y=tk_, orientation="h",
                                                marker_color=[UP if tl_[k] > 0 else DOWN for k in tk_],
                                                hovertemplate="%{y}: %{x:+.2f}σ<extra></extra>"))
                        fig_.update_layout(height=360, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                                           xaxis_title="tailwind (+) / headwind (−), in typical overnight moves",
                                           font=dict(family="Libre Franklin, sans-serif"))
                        st.plotly_chart(fig_, width="stretch", config={"displayModeBar": False})
                dv_ = {v_["symbol"]: v_["view"] for v_ in (views_today or [])} if met else {}
                prow = []
                for p_ in b_["plans"]:
                    s_ = p_["symbol"]
                    g_, _, _ = oo_live.get((today_p, s_), (np.nan, np.nan, np.nan))
                    m15_ = (briefs.get(s_) or {}).get("m15", np.nan)
                    side_ = {"long": 1, "short": -1}.get(p_["bias"], 0)
                    so_ = np.nan
                    if side_ and s_ in live_:
                        lt_ = live_[s_][live_[s_].index.date == today_p]
                        lt_ = lt_[lt_.index.time >= dtime(9, 15)]
                        if len(lt_):
                            so_ = (float(lt_.Close.iloc[-1]) / float(lt_.Open.iloc[0]) - 1) * 100 * side_
                    dvw = dv_.get(s_)
                    rev_ = ("" if dvw is None else "kept" if dvw == p_["bias"] else "dropped" if dvw == "none"
                            else "added" if p_["bias"] == "none" else "flipped")
                    prow.append({"Stock": s_, "08:30 bias": {"long": "▲ Long", "short": "▼ Short"}.get(p_["bias"], "— none"),
                                 "Conf.": p_["confidence"], "Condition at the open": p_.get("condition", ""),
                                 "Thesis": p_.get("thesis", ""), "Wrong if": p_.get("invalidation", ""),
                                 "Open check": pm.check(p_, g_, m15_), "Since open": so_,
                                 "09:30 desk": {"long": "▲ Long", "short": "▼ Short", "none": "— none"}.get(dvw, ""),
                                 "Revision": rev_})
                PR_ = pd.DataFrame(prow)
                PR_["_o"] = PR_["08:30 bias"].eq("— none")
                st.dataframe(PR_.sort_values(["_o", "Conf."], ascending=[True, False]).drop(columns="_o")
                             .style.format({"Conf.": "{:.2f}", "Since open": lambda x: "" if pd.isna(x) else f"{x:+.2f}%"}),
                             hide_index=True, width="stretch")
                st.caption("Open check: 'room left' = the gap has not used the idea up; 'stretched' = it has used much of "
                           "it; 'priced in' = the gap is beyond twice the plan's limit, so the plan says stand aside; "
                           "'opened against' = the open went the other way. The data feed has no NSE pre-open auction "
                           "prices, so the check uses the 09:15 open. Since open = move in the bias direction.")
                if pe.get("llm"):
                    with st.expander("Rule brief (the benchmark the LLM has to beat)"):
                        rb_ = pe["rules"]
                        st.markdown(html.escape(rb_["note"]))
                        st.dataframe(pd.DataFrame([{"Stock": p_["symbol"], "Bias": p_["bias"], "Conf.": p_["confidence"],
                                                    "Thesis": p_["thesis"]} for p_ in rb_["plans"] if p_["bias"] != "none"]),
                                     hide_index=True, width="stretch")
            elif now_p.weekday() < 5 and now_p.time() < dtime(8, 30):
                st.info("Today's brief is written at 08:30 IST. Its track record is below.")
            else:
                st.info("No pre-market brief for today (market closed, or the global cues could not be read). "
                        "The track record is below.")

            # ---- track record
            section("Track record", f"after {cost_p:g}% costs · 08:30 biases held from the 09:15 open to 15:15 · focus stocks")
            oo_all = dict(PH["oo"]) if PH else {}
            oo_all.update(oo_live)
            fs_ = set(focus_)
            rule_days = {e["day"]: e for e in (PH["entries"] if PH else [])}
            rule_days.update({e["day"]: e for e in PLOG if e.get("rules")})
            rule_ents = [rule_days[k] for k in sorted(rule_days)]
            gaps_ = {k: v[0] for k, v in oo_all.items()}
            RP = _pm_score(pm.calls_from(rule_ents, "rules"), oo_all, cost_p, fs_)
            RPg = _pm_score(pm.calls_from(rule_ents, "rules", gate=True, gaps=gaps_), oo_all, cost_p, fs_)
            LP_ = _pm_score(pm.calls_from(PLOG, "llm"), oo_all, cost_p, fs_)
            LPg = _pm_score(pm.calls_from(PLOG, "llm", gate=True, gaps=gaps_), oo_all, cost_p, fs_)
            sRp, sRpg, sLp, sLpg = dk.summary(RP), dk.summary(RPg), dk.summary(LP_), dk.summary(LPg)

            def _kp(name, s_):
                if not s_.get("calls"):
                    return (name, "—", "no scored biases yet")
                return (name, f"{s_['avg']:+.2f}%", f"per bias · {s_['calls']} · right {s_['hit'] * 100:.0f}% · {s_['days']} sessions")
            kpis([_kp("LLM 08:30", sLp), _kp("LLM + open check", sLpg), _kp("Rule 08:30", sRp), _kp("Rule + open check", sRpg)])
            _pok, _pwhy = dk.trusted(LPg if not LPg.empty else RPg)
            if not _pok:
                st.markdown('<div class="sl warnbox"><b>Practice only — the 08:30 biases are not trade recommendations.</b> '
                            f'For the 08:30 brief: {html.escape(_pwhy)}.</div>', unsafe_allow_html=True)

            # ---- revision value: did the 09:30 desk improve on the 08:30 view? (both scored 09:30 → 15:15)
            o930 = dict(outs) if isinstance(outs, dict) else {}
            rv_r, RVr = pm.revision([c for c in pm.calls_from(rule_ents, "rules") if c["symbol"] in fs_],
                                    (H["calls"] if H else []), o930, cost_p)
            rv_l, RVl = pm.revision([c for c in pm.calls_from(PLOG, "llm") if c["symbol"] in fs_], _desk_calls(LOG), o930, cost_p)

            def _kr(name, r_):
                if not r_.get("n"):
                    return (name, "—", "nothing to compare yet")
                return (name, f"{r_['avg']:+.2f}%", f"per stock · {r_['n']} views · {r_['changed']} changed at 09:30 · {r_['days']} sessions")
            section("Revision value", "09:30 desk minus 08:30 view, both held 09:30 → 15:15 on the same stocks")
            kpis([_kr("Rules: 09:30 vs 08:30", rv_r), _kr("LLM: 09:30 vs 08:30", rv_l)])
            bk_ = rv_l if rv_l.get("n") else rv_r
            if bk_.get("n"):
                st.caption("By kind of revision (count, avg % per stock): "
                           + " · ".join(f"{k} {n_} ({a_:+.2f}%)" for k, (n_, a_) in sorted(bk_["by_kind"].items()))
                           + ". Positive means the 09:30 desk's change helped; if 'kept' views do best and 'flipped' worst, "
                             "the desk should trust its 08:30 read more.")
            if not RP.empty and (RP.view != "none").any():
                cur_ = RP[RP.view != "none"].groupby("day").net.sum().cumsum().rename("Rule 08:30").to_frame()
                for df_, nm_ in ((RPg, "Rule + open check"), (LP_, "LLM 08:30"), (LPg, "LLM + open check")):
                    if not df_.empty and (df_.view != "none").any():
                        cur_ = cur_.join(df_[df_.view != "none"].groupby("day").net.sum().cumsum().rename(nm_), how="outer")
                st.line_chart(cur_.ffill(), height=220)
                st.caption("Cumulative % after costs, summed over each session's biases. Rule history is replayed point in "
                           "time from hourly global data (about 60 sessions); the LLM's record starts from its first stored "
                           "brief. If '+ open check' beats the plain line, the condition at the open is doing real work.")
            st.caption("Practice and research only — not a prediction or a recommendation.")

# ============================================================================ post-market debrief (shadow mode)
def _pct(x, nd=2):
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{nd}f}%"


if tab_q is not None:
    with tab_q:
        cost_q = float(CFG["cost_pct"])
        section("Post-market debrief", "15:45 IST · the day vs the plan · why calls missed · lessons for tomorrow")
        st.markdown('<div class="sl note">After the close the desk reviews the session against its own plan. It compares '
                    'the 08:30 regime prior and implied open with what Nifty did, and each 08:30 bias and 09:30 view with '
                    'the stock\'s move. Every losing call gets <b>one cause</b> — priced in by the gap, too small for costs, '
                    'regime miss, news, faded after the first hour, or wrong read — because each needs a different fix. '
                    'It shows which step added value (08:30 brief, open check, 09:30 revision, paper trades, Risk blocks), '
                    'then writes <b>lessons and a watchlist</b> that go into tomorrow\'s 08:30 brief. Shadow mode: nothing '
                    'here changes a live trade or a setting.</div>', unsafe_allow_html=True)
        if demo:
            st.info("The debrief reviews real sessions — switch Demo mode off to see it.")
        else:
            POLOG = _postmarket_log(STORE)
            now_q = now_ist()
            today_q = now_q.date()
            E = next((e for e in POLOG if str(e.get("day")) == str(today_q)), None)
            has_today = any(today_q in set(df_.index.date) for df_ in live_.values())

            # fallback: the scheduled job has not written today's debrief yet
            att_q = _desk_attempts()
            if (E is None and has_today and now_q.weekday() < 5 and now_q.time() >= dtime(15, 40)
                    and time.time() - att_q.get(f"po|{today_q}", 0) > 1800):
                att_q[f"po|{today_q}"] = time.time()
                with st.spinner("Writing today's debrief…"):
                    pre_q = next((e for e in _premarket_log(STORE) if str(e.get("day")) == str(today_q)), None)
                    dv_q, by_q = (entry["views"], "llm") if entry else (views_today, "rules")
                    pp_ = STORE.paper_list(days=2)
                    pp_ = pp_[pp_.day.astype(str) == str(today_q)] if len(pp_) else pp_
                    E = po.build(today_q, {s_: live_[s_] for s_ in focus_ if s_ in live_}, lidx_.get("intraday"), pre_q,
                                 dv_q, by_q, pp_, {s_: v_["level"] for s_, v_ in sent_today.items()}, cost_q)
                    E, qerr_ = po.finish(E, live_, API_KEY)
                E["source"] = "app (scheduled job had not run)"
                if E.get("llm"):
                    E.update(provider=LLM_PROVIDER, model=ag.llm_model("smart"))
                POLOG = sorted([e for e in POLOG if str(e.get("day")) != str(today_q)] + [E], key=lambda e: e["day"])[-120:]
                try:
                    STORE.kv_set("postmarket_log", POLOG)
                except Exception:
                    pass
                STORE.log("PostMarket", "debrief", "Debrief built in the app" + (f"; LLM: {qerr_}" if qerr_ else ""),
                          dkey=f"postmarket|{today_q}")
            if E is None and POLOG:
                E = POLOG[-1]
                st.info(f"Today's debrief is written after 15:45 IST. Showing the latest one, for "
                        f"{pd.Timestamp(E['day']):%a %d %b}.")

            if E:
                t_, nf_, pt_ = E["totals"], E["nifty"], E["paper"]
                kpis([("Session", f"{pd.Timestamp(E['day']):%d %b}", "LLM debrief" if E.get("llm") else "rule debrief"),
                      ("Nifty open → 15:15", _pct(nf_.get("mo")), f"gap {_pct(nf_.get('gap'))}"),
                      ("Regime", f"{pm.REGIME_TXT.get(E.get('regime_prior'), '—')} → {pm.REGIME_TXT.get(E.get('regime_real'), '—')}",
                       "08:30 prior → what it was"),
                      ("08:30 biases", _pct(t_["pre"]), f"{t_['pre_n']} biases · open check {_pct(t_['gated'])}"),
                      ("09:30 views", _pct(t_["desk"]), f"{t_['desk_n']} views · revision {_pct(t_['rev'])}"),
                      ("Paper trades", f"{pt_['r']:+.1f}R", f"{pt_['n']} closed · Risk blocks {pt_['blocked']} ({pt_['saved']} saves)")])
                lb_ = E.get("llm") or {}
                st.markdown('<div class="sl prop"><div class="t">Debrief</div>'
                            + (f"<div>{html.escape(lb_['summary'])}</div>" if lb_.get("summary") else "")
                            + "".join(f"<div>• {html.escape(x)}</div>" for x in (lb_.get("lessons") or []) + E["lessons"])
                            + "</div>", unsafe_allow_html=True)
                c1_, c2_ = st.columns([1, 1])
                with c1_:
                    st.markdown("**Which step added value today** (% after costs)")
                    sv_ = {"08:30 biases": t_["pre"], "+ open check": t_["gated"], "09:30 views": t_["desk"],
                           "09:30 revision": t_["rev"]}
                    fig_ = go.Figure(go.Bar(x=list(sv_), y=list(sv_.values()),
                                            marker_color=[UP if v_ >= 0 else DOWN for v_ in sv_.values()],
                                            hovertemplate="%{x}: %{y:+.2f}%<extra></extra>"))
                    fig_.update_layout(height=280, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                                       font=dict(family="Libre Franklin, sans-serif"))
                    st.plotly_chart(fig_, width="stretch", config={"displayModeBar": False})
                with c2_:
                    st.markdown("**Why calls missed**")
                    cc_ = E.get("cause_counts") or {}
                    if cc_:
                        ck_ = sorted(cc_, key=lambda k: cc_[k])
                        fig2_ = go.Figure(go.Bar(x=[cc_[k] for k in ck_], y=[po.CAUSES[k] for k in ck_], orientation="h",
                                                 marker_color="#121212", hovertemplate="%{y}: %{x}<extra></extra>"))
                        fig2_.update_layout(height=280, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                                            font=dict(family="Libre Franklin, sans-serif"))
                        st.plotly_chart(fig2_, width="stretch", config={"displayModeBar": False})
                        st.caption("Fix for the top cause: " + po.FIXES[max(cc_, key=cc_.get)] + ".")
                    else:
                        st.markdown('<div class="sl note">No losing calls to explain.</div>', unsafe_allow_html=True)
                arrow_ = {"long": "▲ Long", "short": "▼ Short", "none": "— none", "": ""}
                R_q = pd.DataFrame([{"Stock": r_["symbol"], "08:30": arrow_.get(r_["bias"], r_["bias"]), "Open check": r_["check"],
                                     "09:30": arrow_.get(r_["view"], r_["view"]), "Gap": r_["gap"], "Open → 15:15": r_["mo"],
                                     "09:30 → 15:15": r_["m30"], "08:30 net": r_["net_pre"], "09:30 net": r_["net_desk"],
                                     "Why it missed": " / ".join(f"{k}: {po.CAUSES[c]}" for k, c in
                                                                (("08:30", r_["cause_pre"]), ("09:30", r_["cause_desk"])) if c)}
                                    for r_ in E["rows"] if r_["bias"] != "none" or r_["view"] in ("long", "short")])
                if not R_q.empty:
                    f_ = lambda x: "" if x is None or pd.isna(x) else f"{x:+.2f}%"   # noqa: E731
                    st.dataframe(R_q.style.format({c: f_ for c in ("Gap", "Open → 15:15", "09:30 → 15:15", "08:30 net", "09:30 net")}),
                                 hide_index=True, width="stretch")
                if E.get("watch") or lb_.get("watch"):
                    section("Tomorrow's watchlist", "from today's completed session · goes into the 08:30 brief")
                    if lb_.get("watch"):
                        st.markdown(html.escape(lb_["watch"]))
                    if E.get("watch"):
                        st.dataframe(pd.DataFrame([{"Stock": w_["symbol"], "Why": w_["why"], "Close": f"{w_['close']:,.2f}",
                                                    "Day": f"{w_['chg']:+.2f}%"} for w_ in E["watch"]]),
                                     hide_index=True, width="stretch")
            else:
                st.info("The first debrief is written after today's close (15:45 IST).")

            # ---- roll-up: the last five sessions
            RU = po.rollup(POLOG, 5)
            if RU:
                section("Last five sessions", f"{pd.Timestamp(RU['days'][0]):%d %b} → {pd.Timestamp(RU['days'][-1]):%d %b}")
                tt_ = RU["totals"]
                kpis([("08:30 biases", _pct(tt_["pre"]), f"{tt_['pre_n']} biases · with open check {_pct(tt_['gated'])}"),
                      ("09:30 views", _pct(tt_["desk"]), f"{tt_['desk_n']} views"),
                      ("09:30 revision", _pct(tt_["rev"]), "vs the 08:30 view"),
                      ("Regime prior right", f"{RU['regime_hits']} of {RU['regime_n']}" if RU["regime_n"] else "—", "sessions"),
                      ("Paper trades", f"{RU['paper_r']:+.1f}R", f"Risk blocks {RU['blocks']} · {RU['block_r']:+.1f}R saved")])
                if RU["causes"]:
                    st.caption("Misses by cause: " + " · ".join(f"{po.CAUSES[k]} {v}" for k, v in
                                                              sorted(RU["causes"].items(), key=lambda kv: -kv[1])))
                if RU["setups"]:
                    st.dataframe(pd.DataFrame([{"Setup": k, "Trades": n_, "Total R": round(r_, 2), "Avg R": round(r_ / n_, 2)}
                                               for k, (n_, r_) in RU["setups"].items()]).sort_values("Total R", ascending=False),
                                 hide_index=True, width="stretch")

            # ---- cue scoreboard: which global cues have called the Indian session
            PHq = PH if isinstance(globals().get("PH"), dict) else None
            if PHq and PHq.get("moves_by_day") and PHq.get("nifty_oo"):
                CS = po.cue_scoreboard(PHq["moves_by_day"], PHq["nifty_oo"])
                if not CS.empty:
                    section("Cue scoreboard", f"how often each overnight cue called the Nifty open and day · {int(CS.sessions.max())} sessions")
                    st.dataframe(CS.rename(columns={"cue": "Cue", "read": "Read", "sessions": "Sessions",
                                                    "gap_hit": "Called the gap", "day_hit": "Called open → 15:15"})
                                 .style.format({"Called the gap": "{:.0%}", "Called open → 15:15": "{:.0%}"}),
                                 hide_index=True, width="stretch")
                    st.caption("'Inverted' cues are read the other way round (a stronger dollar, rupee or oil is a headwind). "
                               "50% is a coin toss; a cue that calls the gap but not the day is already priced in at the open.")
            st.caption("Practice and research only — not a prediction or a recommendation.")

# ============================================================================ backtest
if tab_b is not None:
    with tab_b:
        st.markdown('<div class="sl note">Tests the intraday setups on recent 5-minute data with your Settings, costs and '
                    'daily limits. Yahoo provides about 60 days of 5-minute history.</div>', unsafe_allow_html=True)
        days = st.slider("Days of history", 10, 59, 59)
        if st.button("Run intraday backtest", type="primary"):
            with st.spinner("Simulating trades…"):
                data, fetched = fetch_intraday(symbols, demo, days, f"bt-{pd.Timestamp.now(tz=ce.IST):%Y%m%d%H}")
                if A.strategy or A.race:
                    A.idx_bars = fetch_index_cached(demo, f"bt-{pd.Timestamp.now(tz=ce.IST):%Y%m%d%H}").get("intraday")
                T, tab = ce.run_intraday_backtest(data, A)
            if A.race or (A.strategy and CFG_BASE.get("panel")):
                st.warning("⚠️ **Tested on the days it was chosen on.** This replays *today's* "
                           + ("armed strategies" if A.race else "panel pick")
                           + " over every past day, including the days they were picked on, so it flatters them. "
                           "The honest test is the walk-forward record below, where each day only uses what was known "
                           "before it.")
            elif A.strategy:
                st.info("This replays the approved Scout strategy. Scout chose it on the older sessions, so the older "
                        "part of this test is not independent; its unseen-day record is in 🔭 Strategy lab.")
            if T.empty:
                st.warning("No trades triggered. Lower the relative-volume filter or add symbols.")
            else:
                net = T.pnl.sum()
                gross, costs = T.gross.sum(), T.costs.sum()
                wins = T.pnl[T.pnl > 0].sum()
                loss = -T.pnl[T.pnl < 0].sum()

                def _signed(v):
                    return f'<span class="{"up" if v > 0 else "down"}">{"▲" if v > 0 else "▼"} {inr(abs(v), 0)}</span>'
                kpis([("Trades", len(T), f"{T.date.nunique()} days"),
                      ("Win rate", f"{(T.pnl > 0).mean() * 100:.0f}%", f"avg {T.R.mean():+.2f}R"),
                      ("Before costs", _signed(gross), "what the setups earned"),
                      ("Costs paid", inr(costs, 0), f"≈ {inr(costs / len(T), 0)} per trade"),
                      ("Net P&L", _signed(net), "after costs"),
                      ("Profit factor", f"{wins / loss:.2f}" if loss else "—", f"data to {fetched:%d %b %H:%M}")])
                eq = T.sort_values("exit_t").set_index("exit_t").pnl.cumsum()
                fig = go.Figure(go.Scatter(x=eq.index, y=eq.values, mode="lines", line=dict(color="#121212", width=2),
                                           fill="tozeroy", fillcolor="rgba(15,123,63,.08)" if net > 0 else "rgba(194,24,31,.08)"))
                fig.update_layout(height=280, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                                  yaxis_title="Cumulative P&L (₹)", font=dict(family="Libre Franklin, sans-serif"))
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                t2 = tab.reset_index()
                t2["side"] = t2.side.map({1: "▲ Long", -1: "▼ Short", "": ""}).fillna(t2.side)
                st.dataframe(t2.round(2), hide_index=True, width="stretch")
                if len(T) < 200:
                    st.warning(f"Only {len(T)} trades — too few to trust. Paper trade before using real money.")
                elif net <= 0 and gross > 0:
                    st.error(f"Profitable before costs ({inr(gross, 0)}) but costs ({inr(costs, 0)}) wipe it out — the "
                             "edge per trade is too thin. Wider stops (≥0.8%) and fewer trades with bigger targets "
                             "reduce the cost share. Don't trade it as-is.")
                elif net <= 0:
                    st.error("Loses money after costs on this data. Don't trade it as-is.")
                else:
                    st.success("Positive after costs on this sample. Paper trade for a few weeks to confirm.")
                st.download_button("Download trade log", T.to_csv(index=False), "intraday_trades.csv", "text/csv")
        if PANEL and PANEL.get("record"):
            section("Walk-forward record", "each day decided only from earlier days · after costs")
            _rows = [("Classic engine", PANEL.get("base")), ("Panel — Selector", PANEL.get("record")),
                     ("Selector, live limits", PANEL.get("sel_capped")), ("First to fire, live limits", PANEL.get("race"))]
            kpis([(n_, f'{r_["exp"]:+.2f}R' if r_ and r_.get("n") else "—",
                   (f'per trade · {r_["n"]} trades · won {r_["win"] * 100:.0f}%' if r_ and r_.get("n") else "no trades"))
                  for n_, r_ in _rows if r_ is not None])
            _live = ("First to fire" if CFG.get("race") else "the panel's pick" if CFG_BASE.get("panel")
                     else "the approved Scout strategy" if CFG.get("strategy") else "the classic engine")
            st.caption(f"Live now: {_live}. Walk-forward over {PANEL['record'].get('days', '?')} sessions the panel never "
                       "tuned on; 'live limits' means top Nifty focus stocks, one trade per stock and the daily trade cap. "
                       "R = profit in units of the risk per trade. Switch engines in 🎯 Agent scores → Fine-tune.")
        st.caption("Swing backtest (original vs enhanced vs score vs neural net) needs a dated fundamentals history file; "
                   "run it from the command line: python cheetah_engine.py backtest-swing --fundamentals history.csv --ml")

# ============================================================================ agent scores + human-in-the-loop
AG_ICON = {"Desk": "🧠", "Selector": "🏛️", "Reviewer": "👤", "Scout": "🔭", "Coach": "🎓", "Pulse": "🧭", "Exit": "🚪", "Risk": "⚖️", "Arbiter": "🤝", "Sentinel": "🛡️", "Narrator": "🗣️",
           "Trader": "📝", "Analyst": "🔎", "Swing": "📈"}
AG_ROLE = {"Coach": "Predicts each signal's expected profit and can filter weak ones",
           "Pulse": "Reads market mood and shrinks positions on weak days",
           "Exit": "Chooses and runs the exit policy",
           "Risk": "Daily loss cap, trade and position caps, correlation check",
           "Trader": "Paper-trades each recommendation inside its execution window",
           "Sentinel": "Reads exchange filings and news; flags results days, bans and material events",
           "Narrator": "Explains each signal in plain English",
           "Swing": "Daily-chart positional picks held 1–2 weeks (pullback, breakout, RSI-2 dip)"}


def score_card_html(name, a):
    sc_ = a.get("score")
    tone = a.get("tone", "mid")
    col = {"good": UP, "bad": DOWN}.get(tone, "#9a9a94")
    eff = a.get("effect")
    eff_txt = ("" if eff is None or pd.isna(eff) else
               f'<div class="se"><b class="{"up" if eff > 0 else "down" if eff < 0 else ""}">{eff:+.3f}{a.get("effect_unit", "R")}</b> '
               f'{html.escape(a.get("effect_label", ""))}'
               + (f' · ≈ {"₹" if a["rs_month"] >= 0 else "−₹"}{abs(a["rs_month"]):,.0f}/month'
                  if pd.notna(a.get("rs_month")) else "") + '</div>')
    bar = (f'<div class="sbar"><div style="width:{sc_}%;background:{col}"></div><span style="left:50%"></span></div>'
           if sc_ is not None else '<div class="sbar dim"></div>')
    return (f'<div class="scard"><div class="sh2"><span>{AG_ICON.get(name, "")} <b>{name}</b>'
            f'{ax.tip_icon(ax.agent_tip(name, a), f"What the {name} score means")}</span>'
            f'<span class="sscore" style="color:{col}">{sc_ if sc_ is not None else "—"}<small>/100</small></span></div>'
            f'<div class="role">{html.escape(AG_ROLE.get(name, ""))}</div>{bar}'
            f'<div class="grade" style="color:{col}">{html.escape(a["grade"])}'
            + (f' <small>· {a["n"]} {a.get("n_label", "trades")}, z={a["z"]:+.1f}</small>' if a.get("n") and a.get("z") is not None else "")
            + f'</div>{eff_txt}<div class="det">{html.escape(a.get("detail", ""))}</div>'
            + (f'<div class="set">Compared with: {html.escape(a["vs"])}</div>' if a.get("vs") else "")
            + f'<div class="set">Setting: {html.escape(a.get("setting", ""))}</div></div>')


st.markdown("""<style>
.sgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:8px}
@media (max-width:900px){.sgrid{grid-template-columns:1fr}}
.scard{border:1px solid var(--rule);background:#fff;padding:12px 13px;font-family:"Libre Franklin",sans-serif}
.scard .sh2{display:flex;justify-content:space-between;align-items:baseline;font-size:16px}
.sscore{font-size:26px;font-weight:800;font-family:"JetBrains Mono",monospace}.sscore small{font-size:12px;color:var(--meta)}
.scard .role{font-size:12px;color:var(--meta);margin:2px 0 8px}
.sbar{position:relative;height:8px;background:var(--paper2);border-radius:4px;overflow:hidden}
.sbar div{height:8px;border-radius:4px}.sbar span{position:absolute;top:0;width:2px;height:8px;background:#121212;opacity:.35}
.sbar.dim{background:repeating-linear-gradient(45deg,#eee,#eee 4px,#f7f7f5 4px,#f7f7f5 8px)}
.scard .grade{font-weight:700;font-size:13.5px;margin-top:7px}.scard .grade small{font-weight:500;color:var(--meta)}
.scard .se{font-size:12.5px;margin-top:3px}.scard .det{font-size:12.5px;color:#333;margin-top:6px;line-height:1.45}
.scard .set{font-size:11.5px;color:var(--meta);margin-top:6px;border-top:1px dashed var(--rule);padding-top:5px}
.prop{border:1px solid var(--rule);border-left:5px solid var(--blue);background:#fff;padding:11px 13px;margin:6px 0 4px;
 font-family:"Libre Franklin",sans-serif}
.prop .t{font-weight:800;font-size:15px}.prop .w{font-size:13px;color:#333;margin-top:4px;line-height:1.45}
.prop .wi{font-size:12.5px;margin-top:6px;color:var(--meta)}
.warnbox{border:1px solid #e3b4b4;border-left:5px solid var(--red, #c2181f);background:#fff7f6;padding:11px 13px;margin:4px 0 12px;
 font-family:"Libre Franklin",sans-serif;font-size:13.5px;line-height:1.5}
.rules{border:1px solid var(--rule);background:#fff;padding:11px 13px;font-family:"Libre Franklin",sans-serif;font-size:13.5px;
 line-height:1.55;margin:6px 0}
</style>""", unsafe_allow_html=True)


def sys_line(m):
    return (f'{m["trades"]} trades · <b>{m["exp"]:+.3f}R</b> per trade · total {m["total"]:+.1f}R · '
            f'max drawdown {m["maxdd"]:+.1f}R · win {m["win"] * 100:.0f}%' if m["trades"] else "no trades")


# ============================================================================ strategy lab (Scout)
if tab_r is not None:
    with tab_r:
        ss = st.session_state
        can_edit_r = (not ADMIN_PIN) or IS_ADMIN
        # ---------------- recommendation panel: specialist sub-agents + Selector
        section("🏛️ Recommendation panel", f"{len(rs.FAMILIES)} specialist sub-agents · the Selector picks one each day")
        st.markdown('<div class="sl note">Each <b>specialist</b> owns one setup family and every morning tunes itself on the '
                    f'last {rs.SPEC_WIN} sessions (side, market filter, volume bar, target), always with stops at least '
                    f'{rs.PANEL_MINSTOP:g}% away so costs stay small. The <b>Selector</b> compares the specialists on what their '
                    'picks actually earned on the following days and chooses the one with the best record after a confidence '
                    'haircut — or <b>stands aside</b> when none is reliably positive. Every decision only uses days before the '
                    'one it is made for, so the record below is out-of-sample end to end.</div>', unsafe_allow_html=True)
        if not PANEL:
            st.markdown('<div class="sl empty">Not enough sessions yet for the panel to tune and be tested.</div>',
                        unsafe_allow_html=True)
        else:
            pr, pb, pk = PANEL["record"], PANEL["base"], PANEL["pick"]
            kpis([("Today's pick", html.escape(pk["name"]) if pk else "Stand aside",
                   (f"{pk['trail_n']} recent trades · {pk['trail_exp']:+.2f}R each" if pk else "no reliable edge right now")),
                  ("Panel, unseen days", f"{pr['exp']:+.2f}R" if pr["n"] else "—",
                   f"per trade · {pr['n']} trades · won {pr['win'] * 100:.0f}%" if pr["n"] else "no trades yet"),
                  ("Classic, same days", f"{pb['exp']:+.2f}R" if pb["n"] else "—", f"per trade · {pb['n']} trades"),
                  ("Stood aside", f"{pr['aside_days']} of {pr['days']}", "sessions"),
                  ("Status", "ON" if CFG_BASE.get("panel") else "OFF",
                   "picks today's strategy" if CFG_BASE.get("panel") else "approve in 🎯 Agent scores")])
            rc_, sc_ = PANEL.get("race"), PANEL.get("sel_capped")
            if rc_:
                kpis([("Armed today", str(len(PANEL["armed"])), ", ".join(a_["name"] for a_ in PANEL["armed"]) or "none"),
                      ("First to fire", f"{rc_['exp']:+.2f}R" if rc_["n"] else "—",
                       f"per trade · {rc_['n']} trades · won {rc_['win'] * 100:.0f}%" if rc_["n"] else "no trades"),
                      ("Selector, same limits", f"{sc_['exp']:+.2f}R" if sc_["n"] else "—",
                       f"per trade · {sc_['n']} trades" if sc_["n"] else "no trades"),
                      ("Limits", f"top {len(PANEL['focus']) if PANEL['focus'] else 'all'}",
                       f"stocks · {PANEL['cap'] or 'no'} trade cap · 1 per stock"),
                      ("Mode", "First to fire" if RACE else "Selector", "set in 🎯 Agent scores → Fine-tune")])
                if rc_["by_fam"]:
                    st.caption("Who fired first on unseen days: " + " · ".join(f"{k} {v}" for k, v in rc_["by_fam"].items()))
            if pk:
                st.markdown(f'<div class="sl prop"><div class="t">Today: {html.escape(pk["label"])}</div>'
                            f'<div class="w">{html.escape(pk["rules"])}</div></div>', unsafe_allow_html=True)
            stab = PANEL["specialists"]
            kcol = "killed_race" if RACE else "killed_sel"
            has_ladder = "ladder" in stab
            if has_ladder:
                lad = [("Off" if k_ else rs.LADDER.get(l_, l_)) for l_, k_ in zip(stab.ladder, stab[kcol])]
                n_lad = {x_: lad.count(x_) for x_ in ("Live", "Paper", "Research", "Off")}
                st.markdown('<div class="sl note">🪜 <b>Proof ladder</b> — how a desk decides what may trade. '
                            f'<b>Research</b>: under {rs.PROOF_MIN_N} trades on unseen days. <b>Paper</b>: enough trades, but '
                            f'the record is under {rs.PROOF_DSR * 100:.0f}% likely to be real once {len(stab)} specialists are '
                            f'compared, or it earns less than {rs.PROOF_COST_X:g}× its costs before costs — shadow trades only. '
                            '<b>Live</b>: passed, may be armed. <b>Off</b>: the kill switch tripped on the trades it actually '
                            f'took (last {rs.KILL_WIN} trades lost money, or {rs.KILL_DD_R:g}R below its best point); only the '
                            'admin can switch it back on. Today: ' + " · ".join(f"{k_} {v_}" for k_, v_ in n_lad.items())
                            + '.</div>', unsafe_allow_html=True)
            st.dataframe(pd.DataFrame({
                "": stab.selected.map(lambda x: "✓" if x else ""), "Specialist": stab["name"],
                **({"Ladder": lad, "Why": [k_ or w_ or "Passed the proof" for w_, k_ in zip(stab.ladder_why, stab[kcol])]}
                   if has_ladder else {}),
                "Nominates today": stab.label,
                f"Last {rs.CHIEF_WIN} sessions": [f"{e:+.2f}R × {n}" if n else "—" for e, n in zip(stab.trail_exp, stab.trail_n)],
                "After haircut": stab.trail_lcb.round(2),
                "Record on unseen days": [f"{e:+.2f}R × {n}" if n else "—" for e, n in zip(stab.rec_exp, stab.rec_n)],
                "Days picked": stab.chosen_days}), hide_index=True, width="stretch")
            killed_ = (PANEL.get("killed") or {}).get("race" if RACE else "selector") or {}
            if killed_ and IS_ADMIN:
                st.caption("🔴 Kill switch — switching a specialist back on restarts its kill-switch record from today. "
                           "It still has to pass the proof before it can be armed.")
                kc_ = st.columns(min(len(killed_), 4))
                for i_, (fam_, (day_, why_)) in enumerate(sorted(killed_.items())):
                    if kc_[i_ % len(kc_)].button(f"Switch {rs.FAMILIES[fam_][0]} back on", key=f"kreset_{fam_}"):
                        rz_ = panel_resets(demo)
                        rz_[fam_] = f"{now_ist():%Y-%m-%d}"
                        STORE.kv_set("panel_resets", rz_)
                        STORE.log("Selector", "kill-reset", f"Admin switched {rs.FAMILIES[fam_][0]} back on (was off since "
                                  f"{day_}: {why_})", dkey=f"kreset|{fam_}|{now_ist():%Y%m%d}")
                        panel_cached.clear()
                        st.rerun()
            elif killed_:
                st.caption("🔴 Kill switch is off for: " + ", ".join(rs.FAMILIES[f_][0] for f_ in killed_)
                           + " — only the admin can switch it back on.")
            if VETO:
                st.markdown('<div class="sl note">⛔ <b>Vetoes</b> — Sentinel and Risk block a trade outright, and keep '
                            'that power only while the trades they block keep losing.<br>'
                            + "<br>".join(html.escape(v_["text"]) for v_ in VETO["checks"].values()) + '</div>',
                            unsafe_allow_html=True)
            if len(PANEL["curve"]):
                st.line_chart(PANEL["curve"].set_index("day")[[c_ for c_ in ["First to fire", "Selector (capped)", "Panel",
                                                                              "Classic engine"] if c_ in PANEL["curve"]]], height=220)
            st.caption(f"Cumulative R per session, after {CFG['cost_pct']:g}% costs, every signal taken (before the Risk agent's "
                       f"caps). {PANEL['n_candidates']:,} variants across the specialists, {PANEL['sessions']} sessions. "
                       "A short record is weak evidence — the Selector can only pick the best of what is available, and "
                       "if none of it has an edge the honest answer is to stand aside.")
        st.markdown('<div class="sl note">🔭 <b>Scout</b> is the strategy-research agent. The other agents can only filter, '
                    'size or exit the signals they are given; Scout looks for <b>better signals</b>. Every day it tests '
                    f'thousands of intraday strategies — {len(rs.FAMILIES)} setup families with different timings, sides, market and volume '
                    'filters, stop sizes and targets — using the same fills and costs as the live engine. It picks candidates on '
                    'the <b>older</b> sessions and keeps only those that stayed profitable on the <b>newest sessions, which '
                    'played no part in choosing them</b>. A strategy only goes live after a reviewer approves it.</div>',
                    unsafe_allow_html=True)
        obj = st.radio("Scout is looking for", list(rs.OBJECTIVES), list(rs.OBJECTIVES).index(CFG["scout_objective"]),
                       format_func=rs.OBJECTIVES.get, horizontal=True, key="scout_obj")
        with st.spinner("Scout is testing strategies on recent sessions (once a day)…"):
            RES = scout_for(CFG, demo, obj)
        if RES is None:
            st.markdown('<div class="sl empty">Not enough history yet (needs about 15 sessions of 5-minute data).</div>',
                        unsafe_allow_html=True)
        else:
            sl, conf = RES["shortlist"], RES["confirmed"]
            cur = RES["current"] if CFG.get("strategy") and RES["current"] else None
            base = (cur or RES["classic"])
            base_lbl = ("Approved strategy: " + cur["label"]) if cur else RES["classic"]["label"]
            best = conf.iloc[0] if len(conf) else None
            bc = base["c"]
            kpis([("Strategies tested", f'{RES["tested"]:,}', f'{RES["days"]} sessions · {RES["n_raw"]:,} signals'),
                  ("Current engine", f'{bc["win"] * 100:.0f}% won' if bc["n"] else "—",
                   f'{bc["exp"]:+.2f}R per trade on unseen days' if bc["n"] else "no trades"),
                  ("Best that held up", f'<span class="up">{best.c_win * 100:.0f}% won</span>' if best is not None else "none",
                   f'{best.c_exp:+.2f}R per trade · ~{best.c_pm:.0f} signals/month' if best is not None else "nothing passed"),
                  ("Held up", f'{int(sl.held.sum())} of {len(sl)}', "shortlisted strategies, on unseen days")])
            st.caption(f'Chosen on {RES["n_disc_days"]} older sessions ({RES["period"][0]} → before {RES["cut"]}); checked on '
                       f'the newest {RES["n_conf_days"]} sessions ({RES["cut"]} → {RES["period"][1]}). Results are after '
                       f'{CFG["cost_pct"]:g}% round-trip costs, one trade per stock per strategy per day.'
                       + ("" if RES["has_idx"] else " Nifty bars were unavailable, so Nifty-based filters were skipped."))
            if best is None:
                st.markdown('<div class="sl warnbox"><b>No strategy held up on the unseen sessions.</b> Everything that looked '
                            'good on the older days stopped working on the newest ones — which is what happens when there is no '
                            'real edge. Scout will keep testing every day as new sessions arrive. Until something holds up, the '
                            'safest choice is to paper trade only.</div>', unsafe_allow_html=True)

            section("Shortlist", "picked on older days → tested on unseen days")
            tab_rows = [dict(Strategy="● " + base_lbl,
                             **{"Won · older": base["d"]["win"] * 100 if base["d"]["n"] else np.nan,
                                "Won · unseen": bc["win"] * 100 if bc["n"] else np.nan,
                                "R/trade · older": base["d"]["exp"], "R/trade · unseen": bc["exp"],
                                "Trades · unseen": bc["n"], "Signals / month": np.nan, "Held up": "current"})]
            for r in sl.itertuples():
                tab_rows.append({"Strategy": r.label, "Won · older": r.d_win * 100, "Won · unseen": r.c_win * 100,
                                 "R/trade · older": r.d_exp, "R/trade · unseen": r.c_exp, "Trades · unseen": r.c_n,
                                 "Signals / month": r.c_pm, "Held up": "✓ yes" if r.held else "✕ no"})
            st.dataframe(pd.DataFrame(tab_rows).round({"Won · older": 0, "Won · unseen": 0, "R/trade · older": 2,
                                                        "R/trade · unseen": 2, "Signals / month": 0}),
                         hide_index=True, width="stretch")
            st.caption("Win rate alone can mislead: a strategy with a small target wins often but may still lose money. "
                       "Scout only shortlists strategies whose profit per trade was positive, and 'Held up' means it stayed "
                       "profitable on the unseen days. Signals per month are before the Risk agent's daily caps.")

            section("Inspect a strategy", "rules, results by day, what-if with all agents")
            ids = list(sl.id)
            if ids:
                labels_ = dict(zip(sl.id, sl.label))
                default = ids.index(best.id) if best is not None and best.id in ids else 0
                pick = st.selectbox("Strategy", ids, default, format_func=lambda i: labels_[i], key="scout_pick")
                row = sl[sl.id == pick].iloc[0]
                spec = row.spec
                st.markdown(f'<div class="rules"><b>{html.escape(row.label)}</b><br>{html.escape(rs.describe(spec))}<br>'
                            f'<span class="note">Older sessions: {int(row.d_n)} trades, won {row.d_win * 100:.0f}%, '
                            f'{row.d_exp:+.2f}R each · Unseen sessions: {int(row.c_n)} trades, won {row.c_win * 100:.0f}%, '
                            f'{row.c_exp:+.2f}R each</span></div>', unsafe_allow_html=True)
                fig = go.Figure()
                for key_, name_, col_ in [("classic", "Classic engine", "#9a9a94"), (pick, "This strategy", "#121212")]:
                    cvr = RES["curves"].get(key_)
                    if cvr is not None and len(cvr):
                        fig.add_trace(go.Scatter(x=pd.to_datetime(cvr.index), y=cvr.cumsum().values, name=name_,
                                                 mode="lines", line=dict(color=col_, width=2)))
                fig.add_vline(x=pd.Timestamp(RES["cut"]).timestamp() * 1000, line_dash="dash", line_color="#2b5797")
                fig.add_annotation(x=pd.Timestamp(RES["cut"]), y=1, yref="paper", text="unseen →", showarrow=False,
                                   xanchor="left", font=dict(size=11, color="#2b5797"))
                fig.update_layout(height=250, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                                  yaxis_title="Cumulative R (every signal)", legend=dict(orientation="h", y=1.14),
                                  font=dict(family="Libre Franklin, sans-serif", size=11))
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                cand = ag.merged({**CFG, **rs.adopt_change(spec)})
                if CFG.get("strategy") and rs.spec_id(CFG["strategy"]) == pick:
                    st.success("This is the signal engine in use now.")
                elif st.toggle("What-if: run this strategy through all the agents (Coach, Risk, Exit, Trader)",
                               key="scout_whatif"):
                    with st.spinner("Replaying recent sessions with this strategy and every agent…"):
                        wi = score_for(cand, demo, ss.get("tok", 0) // 10)
                    now_sc = score_for(CFG, demo, ss.get("tok", 0) // 10)
                    st.markdown(f'<div class="sl prop"><div class="t">What-if on the same sessions</div>'
                                f'<div class="wi">Now: {sys_line(now_sc["system"]) if now_sc else "—"}<br>'
                                f'With this strategy: {sys_line(wi["system"]) if wi else "not enough trades to score"}</div></div>',
                                unsafe_allow_html=True)
                    st.caption("The what-if holds each trade to its stop, target or 15:15 (as Scout tested it) and applies "
                               "the Risk agent's caps, so it covers fewer trades than the raw numbers above.")
                    if ADMIN_PIN and not can_edit_r:
                        st.caption("Unlock with the reviewer PIN in 🎯 Agent scores to adopt a strategy.")
                    note_r = st.text_input("Reason for adopting it (required)", key="scout_note", disabled=not can_edit_r)
                    if st.button("Adopt as the signal engine (new settings version)", type="primary",
                                 disabled=not (can_edit_r and note_r.strip()), key="scout_apply"):
                        v = save_cfg(STORE, CFG_STATE, cand, f"Scout strategy adopted: {row.label} — {note_r}",
                                     ss.get("reviewer", "Reviewer"), rs.adopt_change(spec))
                        st.toast(f"Settings v{v} are live — new signals use this strategy", icon="✅")
                        st.rerun()
            if CFG.get("strategy"):
                if st.button("Return to the classic ORB + VWAP engine", disabled=not can_edit_r, key="scout_classic"):
                    v = save_cfg(STORE, CFG_STATE, ag.merged({**CFG, "strategy": None}), "Returned to the classic engine",
                                 ss.get("reviewer", "Reviewer"), {"strategy": None})
                    st.toast(f"Settings v{v} — classic engine restored", icon="↩️")
                    st.rerun()
            if obj != CFG["scout_objective"] and st.button(f"Make “{rs.OBJECTIVES[obj]}” Scout's goal for proposals",
                                                           disabled=not can_edit_r, key="scout_goal"):
                v = save_cfg(STORE, CFG_STATE, ag.merged({**CFG, "scout_objective": obj}), f"Scout goal: {rs.OBJECTIVES[obj]}",
                             ss.get("reviewer", "Reviewer"), {"scout_objective": obj})
                st.toast(f"Settings v{v}", icon="✅")
                st.rerun()
            with st.expander("What Scout explores"):
                st.markdown("".join(f'<div class="sl" style="font-size:13px;margin:4px 0"><b>{code}</b> — '
                                    f'{html.escape(desc.split(":")[0])}</div>'
                                    for code, desc, _ in rs.FAMILIES.values()), unsafe_allow_html=True)
                st.caption("Each family is crossed with: longs / shorts / both · market filter: none, with Nifty, or strong Nifty trend (opening move ≥ 0.4% the same way) · opening volume ≥ 0, 1.2 "
                           "or 1.5× · minimum stop 0, 0.4 or 0.8% (a wider stop keeps costs small relative to risk) · target "
                           "1, 1.5, 2 or 3× risk.")
            st.caption("Why the unseen-days check matters: with thousands of strategies, some always look great on past data "
                       "by luck. The share that held up tells you how much luck was involved — if few hold up, treat the "
                       "winners with suspicion. 59 sessions is still a short history; paper trade an adopted strategy for a "
                       "few weeks before trusting it."
                       + (" Demo data is synthetic, so these numbers only prove the machinery works." if demo else ""))


with tab_g:
    ss = st.session_state
    can_edit = (not ADMIN_PIN) or IS_ADMIN
    st.markdown('<div class="sl note">Every agent is tested <b>walk-forward</b>: each day\'s signals are judged by agents '
                'that only learned from earlier days, so the scores show how they would really have done. '
                + ('Agents can only <b>propose</b> changes — you approve, reject or fine-tune them here, and every '
                   'decision is versioned and logged.' if IS_ADMIN else
                   'Agents can only <b>propose</b> changes; each one is tested on new days before a reviewer can '
                   'switch it on. Hover or tap any card or number for what it means.') + '</div>', unsafe_allow_html=True)
    if IS_ADMIN:
        carbon_section(demo)
    with st.spinner("Scoring the agents on recent sessions…"):
        SC = score_for(CFG, demo, ss.get("tok", 0) // 10, lab=True)
    if SC is None:
        st.markdown('<div class="sl empty">Not enough history yet to score the agents (needs about 12 sessions with '
                    'signals). Try more symbols or a lower relative-volume filter in Settings.</div>',
                    unsafe_allow_html=True)
    else:
        b_, s_ = SC["base"], SC["system"]
        if SC.get("losing"):
            st.markdown('<div class="sl warnbox"><b>The signal engine itself is losing money on recent sessions</b> '
                        f'({b_["exp"]:+.2f}R per trade, {b_["win"] * 100:.0f}% won). The agents below can only cut losses — '
                        'they cannot create an edge that the signals don\'t have.'
                        + (' See <b>🔭 Strategy lab</b> for strategies that held up on unseen days.' if IS_ADMIN else '')
                        + '</div>', unsafe_allow_html=True)
        per_day = lambda m: m["total"] / SC["days"]
        kpis([("Test period", f'{SC["days"]} days', f'{SC["period"][0]} → {SC["period"][1]}'),
              ("Baseline", f'{b_["exp"]:+.2f}R', f'per trade · {b_["trades"]} trades, no agents'),
              ("With agents", f'<span class="{"up" if s_["exp"] >= b_["exp"] else "down"}">{s_["exp"]:+.2f}R</span>',
               f'per trade · {s_["trades"]} trades'),
              ("Drawdown", f'{b_["maxdd"]:+.1f} → {s_["maxdd"]:+.1f}R', "worst peak-to-trough"),
              ("Profit / month", f'{"₹" if per_day(s_) >= 0 else "−₹"}{abs(per_day(s_)) * 21 * RISK_RS:,.0f}',
               f'vs ₹{per_day(b_) * 21 * RISK_RS:,.0f} baseline · ₹{RISK_RS:,.0f} risk/trade')])
        try:
            _swr = swing_for(CFG, demo)
            if _swr:
                _sa = _swr["stats"].set_index("setup").loc["All setups"]
                _vs = sw.vs_intraday(s_, SC["days"], dict(exp=float(_sa.exp), n=int(_sa.n),
                                     sessions=len(pd.bdate_range(*_swr["period"])) if all(_swr["period"]) else 0))
                if _vs:
                    st.markdown(f'<div class="sl note"><b>Intraday vs swing.</b> {html.escape(_vs["text"])}</div>',
                                unsafe_allow_html=True)
        except Exception:
            pass
        cv = SC["curves"]
        fig = go.Figure()
        for c_, colr in [("Baseline (no agents)", "#9a9a94"), ("With agents (active config)", "#121212")]:
            fig.add_trace(go.Scatter(x=cv.ts, y=cv[c_], name=c_, mode="lines", line=dict(color=colr, width=2)))
        fig.update_layout(height=260, margin=dict(l=8, r=8, t=8, b=8), template="plotly_white",
                          yaxis_title="Cumulative R", legend=dict(orientation="h", y=1.12),
                          font=dict(family="Libre Franklin, sans-serif", size=11))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        st.caption("Totals are in R (1R = the amount risked per trade). Drawdown shrinking matters as much as total profit.")

        section("Agent scores", "0–100 · 50 = no measurable effect · based on strength of evidence")
        st.markdown('<div class="sgrid">' + "".join(score_card_html(n_, SC["agents"][n_]) for n_ in
                    [n_ for n_ in ["Coach", "Exit", "Trader", "Risk", "Pulse", "Sentinel", "Narrator"]
                     if n_ in SC["agents"]]) + score_card_html("Swing", sw.agent_card(swing_for(CFG, demo)))
                    + '</div>', unsafe_allow_html=True)
        st.caption("Exit, Trader and Risk are scored against an alternative on the same trades (shown under each card) — "
                   "below 50 means the alternative did better, so the card tells you which setting to switch to. "
                   "Swing is scored on its own replayed 1–2 week trades (details in 📈 Swing picks).")
        if IS_ADMIN:
            if SC.get("windows") is not None:
                with st.expander("Execution windows compared on the same recommendations"):
                    wt = SC["windows"]
                    st.dataframe(pd.DataFrame({"Close after": wt.label, "R per trade": wt.exp.round(3),
                                               "vs current": wt.vs_current.round(3), "Evidence z": wt.z.round(1),
                                               "Win %": (wt.win * 100).round(0)}), hide_index=True, width="stretch")
            with st.expander("Exit policies compared on the same trades"):
                et = SC["exits"].copy()
                st.dataframe(pd.DataFrame({"Policy": et.policy, "How it exits": et.desc, "R per trade": et.exp.round(3),
                                           "vs fixed": et.vs_fixed.round(3), "Evidence z": et.z.round(1),
                                           "Win %": (et.win * 100).round(0)}), hide_index=True, width="stretch")
                em_ = SC.get("exit_model")
                if em_ is not None:
                    st.markdown(f'<div class="sl note"><b>Per-trade model</b> — '
                                f'{"live" if SC["agents"]["Exit"].get("per_trade_live") else "not used yet"}: '
                                f'{html.escape(em_["why"])}. It is tested the way it would trade: each day\'s exits are '
                                f'chosen by a model trained on earlier days only.</div>', unsafe_allow_html=True)
                    if em_["n"]:
                        sh_ = em_["share"]
                        st.dataframe(pd.DataFrame({"Policy": sh_.index, "How often the model picked it (%)":
                                                   (sh_.values * 100).round(0)}), hide_index=True, width="stretch")

            # ---------------- model lab: which brain predicts winners best
            LAB = SC.get("lab")
            section("🧠 Model lab", "which brain gives the Coach the best win odds")
            if not LAB or not len(LAB["table"]):
                st.markdown('<div class="sl empty">Not enough finished signals yet to train the models '
                            '(needs about 60 practice signals over 12+ sessions).</div>', unsafe_allow_html=True)
            else:
                lt = LAB["table"]
                act = LAB["active"]
                best = lt.sort_values("win_top30", ascending=False).iloc[0]
                cur = lt[lt.kind == act].iloc[0]
                st.markdown(
                    f'<div class="sl note">Every brain scores each signal with a win probability before the result is known; '
                    f'models are retrained as sessions are added and only ever tested on days they had not seen. '
                    f'All signals won <b>{cur.win_all * 100:.0f}%</b>. Taking only the top 30% by '
                    f'{html.escape(best.label.lower())} would have won <b>{best.win_top30 * 100:.0f}%</b> '
                    f'({best.r_top30:+.2f}R per trade vs {best.r_all:+.2f}R for all). '
                    f'Models learn from {LAB.get("n_study") or 0:,} practice signals (both directions, lower volume bar) '
                    f'so they have enough examples; they are judged on the signals the engine really gives.</div>',
                    unsafe_allow_html=True)
                st.dataframe(pd.DataFrame({
                    "Brain": [("● " if k == act else "") + l for k, l in zip(lt.kind, lt.label)],
                    "Win % top 30%": (lt.win_top30 * 100).round(0),
                    "Win % top half": (lt.win_top50 * 100).round(0),
                    "Win % all": (lt.win_all * 100).round(0),
                    "R/trade top 30%": lt.r_top30.round(2),
                    "Skill (AUC)": lt.auc.round(2),
                    "Evidence z": lt.z.round(1),
                    "Skill on practice set": [("—" if pd.isna(v) else f"{v:.2f} (n={int(n_)})") for v, n_ in zip(lt.auc_wide, lt.n_wide)],
                    "Recent-half skill": lt.auc_recent.round(2)}), hide_index=True, width="stretch")
                st.caption(f"● = brain in use · {int(cur.n)} real signals tested. Skill (AUC) is the chance a winner was scored "
                           "above a loser: 0.50 is guessing, 0.55–0.60 is useful, above 0.65 is rare on real markets. "
                           "A higher win rate only matters if R per trade rises with it.")
                c1, c2 = st.columns([1, 2], vertical_alignment="bottom")
                pick = c1.selectbox("How selective?", list(lt.kind), list(lt.kind).index(act),
                                    format_func=ag.BRAINS.get, key="lab_pick")
                sel = LAB["selectivity"][pick]
                st.dataframe(pd.DataFrame({
                    "Take": [f"Top {q * 100:.0f}%" if q < 1 else "All signals" for q in sel.share],
                    "Win-odds bar": [("—" if q == 1 else f"≥ {v * 100:.0f}%") for q, v in zip(sel.share, sel.min_p)],
                    "Model said": (sel.said * 100).round(0).map("{:.0f}%".format),
                    "Actually won": (sel.win * 100).round(0).map("{:.0f}%".format),
                    "R per trade": sel.exp.round(2), "Total R": sel.total.round(1),
                    "Trades / month": sel.per_month.round(0)}), hide_index=True, width="stretch")
                c2.caption("Each row keeps only the signals this brain liked most. “Win-odds bar” is the value to put in "
                           "“Skip if win odds below” (Fine-tune → Coach) to get that row. If “Model said” and “Actually won” "
                           "are far apart, trust the ranking but not the percentage.")
                if demo:
                    st.caption("Demo data is synthetic with trends planted in it, so models look better here than they will "
                               "on the real market.")

            with st.expander("🛡️ Sentinel — sources, today's flags and evidence"):
                job = ensure_daily_scan(demo, symbols, STORE)
                stat = {"running": "⏳ Today's watchlist scan is running in the background — refresh in a minute.",
                        "done": "✓ Today's watchlist scan is complete.", "skipped": "Weekend — no scan today.",
                        "failed": "✕ Today's scan failed: " + str(job.get("note", ""))}[job["status"]]
                st.markdown(f'<div class="sl note">{html.escape(stat)}</div>', unsafe_allow_html=True)
                res = job.get("results") or {}
                if res:
                    src = {}
                    for v in res.values():
                        for nm, stt in v["sources"].items():
                            src.setdefault(nm, [0, 0])[0 if stt == "ok" else 1] += 1
                    st.markdown('<div class="sl" style="font-weight:700;margin-top:6px">Sources checked today</div>',
                                unsafe_allow_html=True)
                    st.dataframe(pd.DataFrame([{"Source": n, "Reached": f"{ok_} of {ok_ + bad_} stocks",
                                                "Status": "✓ working" if bad_ == 0 else "✕ unavailable" if ok_ == 0 else "⚠ partial"}
                                               for n, (ok_, bad_) in src.items()]), hide_index=True, width="stretch")
                    fl = [v for v in res.values() if v["level"] in ("HIGH", "WATCH", "UNCHECKED")]
                    st.markdown(f'<div class="sl" style="font-weight:700;margin-top:6px">Flagged today · {len(fl)} of {len(res)}</div>',
                                unsafe_allow_html=True)
                    if fl:
                        order = {"HIGH": 0, "WATCH": 1, "UNCHECKED": 2}
                        st.dataframe(pd.DataFrame([{"Symbol": v["symbol"], "Level": v["level"].title().replace("Unchecked", "Not checked"),
                                                    "Why": v["reasons"][0], "Read by": LLM_NAME if v.get("llm") else "rules"}
                                                   for v in sorted(fl, key=lambda v: order[v["level"]])]),
                                     hide_index=True, width="stretch")
                    else:
                        st.caption("Nothing flagged across the watchlist.")
                _, _, stats_ = history_cached(demo, symbols, f"{now_ist():%Y-%m-%d}", ARGS_KEY, A)
                ev = ag.sentinel_evidence(STORE.sentinel_list(), pd.DataFrame(stats_))
                st.markdown('<div class="sl" style="font-weight:700;margin-top:6px">Do flagged days really move more?</div>',
                            unsafe_allow_html=True)
                if ev["n_flag"]:
                    st.markdown(f'<div class="sl note">{ev["n_flag"]} flagged stock-days moved <b>{ev["ratio_flag"]:.2f}×</b> their normal '
                                f'daily range; {ev["n_base"]} other stock-days moved <b>{ev["ratio_base"]:.2f}×</b>. '
                                f'1.00× is a normal day for that stock.</div>', unsafe_allow_html=True)
                    if len(ev["by_type"]):
                        bt = ev["by_type"]
                        st.dataframe(pd.DataFrame({"Event type": bt.label, "Stock-days": bt.n, "Range vs normal": bt.ratio.round(2),
                                                   "Evidence z": bt.z.round(1)}), hide_index=True, width="stretch")
                else:
                    st.caption("No flagged stock-days in the price window yet. Each trading day adds the whole watchlist to the "
                               "archive; past results days are added when the exchange calendar is reachable.")
                st.caption(f"Archive: {ev['scanned']} stock-days scanned over {ev['days']} day(s). Sentinel is scored on market "
                           "behaviour — whether stocks really move more on the days it flags — so it can be judged in weeks, "
                           "without waiting for enough trades. Headlines are read by "
                           + (f"{LLM_NAME}, with rules as a fallback." if API_KEY else f"rules; {LLM_SETUP} for an LLM to read them."))

        # ---------------- human reviews: how each agent lines up with the reviewer
        PL = paper_frame(STORE.paper_list())      # also feeds the Reviewer's proposals below, for every visitor
        if IS_ADMIN:
            HS = ln.hitl_scores(PL)
            nrev = len(ln.reviewed(PL))
            section("👤 Your reviews", f"{nrev} reviewed trades · how each agent agrees with you")
            if not nrev:
                st.markdown('<div class="sl empty">No reviews yet. In 📒 Trade log → Review a trade, mark recommendations '
                            '👍 / 👎 and tag what drove them. Each agent is then scored on whether it had warned about the '
                            'trades you disagreed with, and your tags can turn into proposals below.</div>', unsafe_allow_html=True)
            else:
                def _hitl_card(name, h):
                    a_ = dict(score=h["score"], tone=h.get("tone", "mid"), grade=h["grade"],
                              detail=(f'Warned on {h["catch"] * 100:.0f}% of the {h["n_disagree"]} trades you disagreed with, '
                                      f'and on {h["false_alarm"] * 100:.0f}% of the {h["n_agree"]} you agreed with '
                                      f'({ln.AGENT_WARN_TEXT[name]}).') if pd.notna(h["catch"]) and pd.notna(h["false_alarm"])
                              else f'{h["n_disagree"]} disagree · {h["n_agree"]} agree reviews so far.',
                              setting="Score = 50 + 50 × (catch rate − false-alarm rate)")
                    return score_card_html(name, a_)
                st.markdown('<div class="sgrid">' + "".join(_hitl_card(n_, HS[n_]) for n_ in HS) + '</div>',
                            unsafe_allow_html=True)
                TT = ln.tag_table(PL)
                if len(TT):
                    with st.expander(f"What you said drove the trades · {int(TT.n.sum())} tags"):
                        st.dataframe(pd.DataFrame({"Tag": TT.tag, "Times": TT.n, "On 👎 trades": TT.disagree,
                                                   "Avg result (R)": TT.avg_r.round(2)}), hide_index=True, width="stretch")
                        st.caption(f"A tag used on {ln.MIN_TAG_REVIEWS}+ trades becomes a Reviewer proposal when the trade "
                                   "data backs it up (window, target, news blocking, mood sizing, pausing a setup).")
                for n_ in ln.reviewer_notes(PL, 5):
                    st.markdown(f'<div class="sl note">“{html.escape(n_["note"])}” — {html.escape(n_["by"] or "Reviewer")}, '
                                f'{html.escape(n_["symbol"])} {n_["when"]:%d %b} ({n_["verdict"]})</div>', unsafe_allow_html=True)

        if IS_ADMIN:
            # ---------------- admin gate
            section("Review & approve", "human-in-the-loop")
            if ADMIN_PIN and not can_edit:
                c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
                pin = c1.text_input("Reviewer PIN", type="password")
                if c2.button("Unlock", width="stretch"):
                    ss.admin_ok = pin == str(ADMIN_PIN)
                    st.rerun()
                st.caption("Scores are visible to everyone; approving or changing settings needs the reviewer PIN.")
            elif not ADMIN_PIN:
                st.caption("⚠️ No reviewer PIN set — anyone with the link can approve changes. Add ADMIN_PIN in Streamlit "
                           "Secrets to lock this section.")
            reviewer = st.text_input("Reviewer name", value=ss.get("reviewer", "Reviewer"), key="reviewer",
                                     disabled=not can_edit)
        else:
            reviewer = ss.get("reviewer", "Reviewer")
        # ---------------- proposals
        try:
            decisions = STORE.kv_get("proposal_decisions", {}, strict=True) or {}
            dec_ok = True
        except StoreError:               # don't let an outage wipe the decision history on the next click
            decisions, dec_ok = {}, False
            st.warning("Past approve / reject decisions could not be read, so deciding is paused for now.")
        can_decide = can_edit and dec_ok and not CFG_STATE.get("offline")

        def _hidden(p):
            d_ = decisions.get(p["id"], {})
            return d_.get("status") == "rejected" and d_.get("ts", "") >= (
                now_ist() - pd.Timedelta(days=ln.rejection_window_days(d_))).isoformat()
        _sp = rs.proposal(scout_for(CFG, demo), CFG) if not CFG_BASE.get("panel") else None
        _pp = rs.panel_proposal(PANEL, CFG_BASE)
        _hist_rows = history_cached(demo, symbols, f"{now_ist():%Y-%m-%d}", ARGS_KEY, A)[0]
        _cp = ag.cost_proposal(_hist_rows, CFG_BASE)
        try:
            _vp = rs.variant_proposals(None, PANEL, CFG_BASE, runner=lambda ch: panel_for({**CFG_BASE, **ch}, demo))
        except Exception:
            _vp = []
        props = lp.unique_changes([p for p in ag.requested_trials(CFG_BASE) + [x for x in (_pp, _cp, _sp) if x] + _vp
                                   + ag.proposals(SC, CFG) + ln.reviewer_proposals(PL, CFG, SC, ag.WINDOWS)
                                   if not _hidden(p)])

        # ---------------- learning loop: gate → shadow → ready → audit (a human still approves every change)
        _today = f"{now_ist():%Y-%m-%d}"
        _done = _today if now_ist().time() >= dtime(15, 30) else str((now_ist() - pd.Timedelta(days=1)).date())
        try:
            LOOP = STORE.kv_get("learning_loop", None, strict=True) or lp.empty_state()
            loop_ok = True
        except StoreError:
            LOOP, loop_ok = lp.empty_state(), False
        if loop_ok and not CFG_STATE.get("offline") and LOOP.get("last_day") != _done:
            try:
                with st.spinner("Learning loop: testing proposals on unseen sessions…"):
                    LOOP, _chg = lp.step(LOOP, props, SC, lambda prm: score_for(with_panel(prm, demo), demo, ss.get("tok", 0) // 10),
                                         CFG_STATE, _today, _done)
                if _chg:
                    if not STORE.kv_set("learning_loop", LOOP):     # don't fail silently: the pass would just repeat
                        raise RuntimeError(f"could not save the loop state — {STORE.last_error or 'storage error'}")
                    STORE.log("Reviewer", "loop", f"Learning loop pass for {_done}: "
                              + ("; ".join(m["msg"] for m in LOOP["log"] if m["day"] == _today)[:400] or "no change"),
                              dkey=f"loop|{_done}")
            except Exception as e:           # the loop must never break the page or the headless cycle
                st.caption(f"Learning loop skipped this pass: {type(e).__name__}: {e}")
        _M = lp.maturity(LOOP)
        try:
            _cards = {n_: SC["agents"][n_] for n_ in SC["agents"] if SC["agents"][n_].get("score") is not None}
            _best = max(_cards, key=lambda n_: _cards[n_]["score"]) if _cards else None
            DASH["agents"] = dict(days=SC["days"], base=float(b_["exp"]), sys=float(s_["exp"]), trades=int(s_["trades"]),
                                  best=_best, best_score=_cards[_best]["score"] if _best else None,
                                  tested=_M["tested"], shadow=_M["shadow"], ready=_M["ready"], confirmed=_M["confirmed"])
        except Exception:
            pass
        st.markdown('<div class="sl" style="font-weight:700;margin:4px 0">🔁 Learning loop</div>', unsafe_allow_html=True)
        st.markdown('<div class="sl note">Each proposal is <b>checked on history</b> (better in both the earlier and '
                    'the later part), then <b>shadow-traded</b> on new sessions it has never seen, and only then offered '
                    'for approval. Every settings change is then <b>audited</b> against the version it replaced, with a '
                    'revert offered if it does worse. Nothing changes without a reviewer.</div>', unsafe_allow_html=True)
        kpis([("Ideas tested", str(_M["tested"]), f"{_M['passed_gate']} passed the history check",
               ax.LOOP_KPI_HELP["Ideas tested"]),
              ("Shadow trading", str(_M["shadow"]), f"needs {lp.SHADOW_MIN_DAYS}+ unseen sessions",
               ax.LOOP_KPI_HELP["Shadow trading"]),
              ("Ready for you" if IS_ADMIN else "Ready for review", str(_M["ready"]), "proven on unseen sessions",
               ax.LOOP_KPI_HELP["Ready for you"]),
              ("Changes confirmed", str(_M["confirmed"]), f"{_M['reverted']} reverted · {_M['watching']} under audit",
               ax.LOOP_KPI_HELP["Changes confirmed"])])
        for pid_, t_ in [(k, t) for k, t in LOOP.get("trials", {}).items() if t["status"] == "ready"]:
            s_t = t_.get("stats") or {}
            st.markdown(f'<div class="sl prop"><div class="t">✅ Proven: {html.escape(t_["title"])}'
                        + (' <small>· history check failed — paper-traded on request</small>' if t_.get("gate_ok") is False else "")
                        + '</div>'
                        f'<div class="w">Shadow-traded on {s_t.get("days", 0)} sessions it had never seen: '
                        f'{lp.num(s_t.get("chall"), 0):+.3f}R per session vs {lp.num(s_t.get("champ"), 0):+.3f}R for the live settings '
                        f'(z={lp.num(s_t.get("z"), 0):.1f}). History check: {html.escape(t_["gate"].get("reason", ""))}.</div></div>',
                        unsafe_allow_html=True)
            if IS_ADMIN:
                l1, l2 = st.columns(2)
                if l1.button("✓ Approve", key=f"lpa_{pid_}", disabled=not can_decide, type="primary", width="stretch"):
                    v = save_cfg(STORE, CFG_STATE, ag.merged(lp.apply_change(CFG, t_["change"])),
                                 f"Learning loop: {t_['title']} (proven over {s_t.get('days', 0)} shadow sessions)",
                                 reviewer, t_["change"])
                    STORE.kv_set("learning_loop", lp.mark(LOOP, pid_, "promoted", _today, v))
                    st.toast(f"Approved — settings v{v} are live and now under audit", icon="✅")
                    st.rerun()
                if l2.button("✕ Reject", key=f"lpr_{pid_}", disabled=not can_decide, width="stretch"):
                    STORE.kv_set("learning_loop", lp.mark(LOOP, pid_, "rejected", _today))
                    st.rerun()
        if IS_ADMIN:
            for k_a, a_ in [(k, a) for k, a in LOOP.get("audits", {}).items() if a["status"] == "revert_ready"]:
                s_a = a_.get("stats") or {}
                st.markdown(f'<div class="sl prop"><div class="t">↩️ Revert settings v{k_a} → v{a_["prev"]}?</div>'
                            f'<div class="w">Since “{html.escape(a_.get("note", ""))}”, the live settings made '
                            f'{lp.num(s_a.get("chall"), 0):+.3f}R per session; v{a_["prev"]} would have made {lp.num(s_a.get("champ"), 0):+.3f}R '
                            f'on the same {s_a.get("days", 0)} sessions (z={-lp.num(s_a.get("z"), 0):.1f}).</div></div>',
                            unsafe_allow_html=True)
                l1, l2 = st.columns(2)
                if l1.button(f"↩️ Revert to v{a_['prev']}", key=f"lra_{k_a}", disabled=not can_decide, type="primary",
                             width="stretch"):
                    v = save_cfg(STORE, CFG_STATE, ag.merged(a_["prev_params"]),
                                 f"Learning loop audit: reverted v{k_a} to v{a_['prev']}", reviewer, {"revert_to": a_["prev"]})
                    a_["status"] = "reverted"
                    lp._log(LOOP, _today, f"Reviewer reverted v{k_a} → v{a_['prev']} (now v{v})")
                    STORE.kv_set("learning_loop", LOOP)
                    st.rerun()
                if l2.button("Keep it", key=f"lrk_{k_a}", disabled=not can_decide, width="stretch"):
                    a_["status"] = "confirmed"
                    lp._log(LOOP, _today, f"Reviewer kept v{k_a} despite the audit")
                    STORE.kv_set("learning_loop", LOOP)
                    st.rerun()
        _trials = [t for t in LOOP.get("trials", {}).values() if t["status"] in ("waiting", "queued", "shadow", "retired")]
        if _trials:
            st.markdown(f'<div class="sl" style="font-weight:700;margin:8px 0 2px">Ideas in the loop · {len(_trials)}'
                        '<span style="font-weight:500;color:#666"> · hover or tap a row for details</span></div>',
                        unsafe_allow_html=True)
            _order = {"shadow": 0, "queued": 1, "waiting": 2, "retired": 3}
            st.markdown(ax.trials_table_html(sorted(_trials, key=lambda t: _order.get(t.get("status"), 9))[:25],
                                             lp.STAGES, lp.SHADOW_MIN_DAYS), unsafe_allow_html=True)
        with st.expander("Loop journal · what the loop did each day", expanded=False):
            if IS_ADMIN and _trials:
                st.dataframe(pd.DataFrame(lp.trial_rows(_trials)) if hasattr(lp, "trial_rows") else
                             pd.DataFrame({"Idea": [t.get("title", "") for t in _trials]}), hide_index=True, width="stretch")
            for m_ in reversed((LOOP.get("log") or [])[-15:]):
                st.caption(f"{m_['day']} · {m_['msg']}")
        if IS_ADMIN:
            _stage = {t["id"]: t for t in LOOP.get("trials", {}).values()}
            st.markdown(f'<div class="sl" style="font-weight:700;margin:4px 0">Proposals from agents · {len(props)}</div>',
                        unsafe_allow_html=True)
            if not props:
                st.markdown('<div class="sl empty">No changes proposed — the evidence doesn\'t clearly favour any other '
                            'setting right now. Rejected proposals stay hidden for 7 days (30 if rejected twice).</div>', unsafe_allow_html=True)
            for k_, p in enumerate(props):
                cand = ag.merged({**CFG, **p["change"]})
                if p.get("whatif") is False:      # the panel's own walk-forward record is its what-if (see why)
                    wis = None
                else:
                    wi = score_for(cand, demo, ss.get("tok", 0) // 10)
                    wis = wi["system"] if wi else None
                _t = _stage.get(p["id"]) or {}
                _lp = {"waiting": "waiting for enough history to test", "queued": "waiting to start shadow trading", "ready": "proven — approve it in the loop above",
                       "retired": "retired by the loop — " + ((_t.get("gate") or {}).get("reason", "") if not _t.get("start")
                                                             else "no better on unseen sessions"),
                       "shadow": f"shadow trading, {(_t.get('stats') or {}).get('days', 0)}/{lp.SHADOW_MIN_DAYS} sessions"
                       }.get(_t.get("status"))
                st.markdown(f'<div class="sl prop"><div class="t">{AG_ICON.get(p["agent"], "")} {html.escape(p["title"])}</div>'
                            f'<div class="w">{html.escape(p["why"])}</div>'
                            + (f'<div class="wi">🔁 Learning loop: {html.escape(_lp)}</div>' if _lp else "")
                            + (f'<div class="wi">What-if on the same days — now: {sys_line(s_)}<br>'
                               f'after: {sys_line(wis)}</div>' if wis else "") + '</div>', unsafe_allow_html=True)
                c1, c2, c3 = st.columns([3, 1, 1], vertical_alignment="bottom")
                note = c1.text_input("Note (optional)", key=f"pn_{k_}", disabled=not can_decide,
                                     placeholder="why you approve or reject")
                if c2.button("✓ Approve", key=f"pa_{k_}", disabled=not can_decide, type="primary", width="stretch"):
                    v = save_cfg(STORE, CFG_STATE, cand, f"Approved: {p['title']}" + (f" — {note}" if note else ""),
                                 reviewer, p["change"])
                    decisions[p["id"]] = dict(status="approved", ts=now_ist().isoformat(), by=reviewer, note=note, version=v)
                    STORE.kv_set("proposal_decisions", decisions)
                    st.toast(f"Approved — settings v{v} are live", icon="✅")
                    st.rerun()
                if c3.button("✕ Reject", key=f"pr_{k_}", disabled=not can_decide, width="stretch"):
                    decisions[p["id"]] = ln.record_rejection(decisions.get(p["id"]), reviewer, note, now_ist().isoformat())
                    STORE.kv_set("proposal_decisions", decisions)
                    STORE.log("Reviewer", "reject", f"{reviewer} rejected: {p['title']}" + (f" — {note}" if note else ""),
                              dkey=f"rej|{p['id']}|{now_ist():%Y%m%d%H%M%S}")
                    st.toast(f"Rejected — hidden for {ln.rejection_window_days(decisions[p['id']])} days", icon="✕")
                    st.rerun()

            # ---------------- manual fine-tuning with what-if
            with st.expander("🛠 Fine-tune settings yourself (simulate before applying)", expanded=False):
                with st.form("tune"):
                    st.markdown("**🎓 Coach**")
                    t1, t2, t3 = st.columns(3)
                    f_cf = t1.toggle("Filter weak signals", CFG["coach_filter"])
                    f_th = t2.slider("Skip if expected R below", -0.5, 0.5, float(CFG["coach_threshold"]), 0.05)
                    f_hl = t3.slider("Memory half-life (days)", 3, 40, int(CFG["half_life"]),
                                     help="Lower = adapts faster to recent sessions, but noisier.")
                    t4, t5 = st.columns(2)
                    f_cm = t4.selectbox("Coach's brain (win-odds model)", list(ag.BRAINS),
                                        list(ag.BRAINS).index(CFG["coach_model"] if CFG["coach_model"] in ag.BRAINS else "bucket"),
                                        format_func=ag.BRAINS.get, help="Compare them in the Model lab above before switching.")
                    f_mw = t5.slider("Skip if win odds below (%)", 0, 90, int(round(float(CFG["coach_min_win"]) * 100)), 1,
                                     help="0 = off. Only applies when 'Filter weak signals' is on.")
                    st.markdown("**🧭 Pulse**")
                    f_ps = st.toggle("Mood-based sizing", CFG["pulse_sizing"])
                    mc = st.columns(3)
                    f_m = {m: mc[i % 3].number_input(f"{m} ×", 0.0, 1.5, float(CFG["mults"][m]), 0.05, key=f"m_{m}")
                           for i, m in enumerate(ag.DEFAULT_MULTS)}
                    st.markdown("**🚪 Exit**")
                    f_win = st.select_slider("Execution window (paper trader closes the trade at the end)", ag.WINDOWS,
                                             int(CFG.get("paper_window_min", 0) or 0), format_func=ag.WINDOW_TEXT.get)
                    f_ex = st.selectbox("Exit policy", list(ag.EXIT_POLICIES), list(ag.EXIT_POLICIES).index(CFG["exit_policy"]),
                                        format_func=lambda p: ag.EXIT_POLICIES[p])
                    f_ept = st.toggle("Per-trade exits", bool(CFG.get("exit_per_trade", True)),
                                      help="A model picks the exit for each trade from what was known when the signal "
                                           "fired. It is used only while it beats the policy above on days it had not "
                                           "seen; otherwise every trade uses the policy above.")
                    st.markdown("**⚖️ Risk**")
                    r1, r2, r3 = st.columns(3)
                    f_re = r1.toggle("Risk rules on", CFG["risk_enabled"])
                    f_dl = r2.slider("Daily loss cap (R)", 0.5, 6.0, float(CFG["daily_loss_R"]), 0.5)
                    f_mt = r3.slider("Max trades / day", 1, 10, int(CFG["max_trades"]))
                    r4, r5, r6 = st.columns(3)
                    f_mo = r4.slider("Max open at once", 1, 8, int(CFG["max_open"]))
                    f_cl = r5.slider("Correlation limit", 0.4, 0.95, float(CFG["corr_limit"]), 0.05)
                    f_ps2 = r6.multiselect("Paused setups", sorted(set(ENGINE_SETUPS + ["ORB", "VWAP"] + list(CFG["paused_setups"]))),
                                           CFG["paused_setups"])
                    r7, r8, r9 = st.columns(3)
                    f_es = r7.toggle("Edge-based sizing", CFG["edge_sizing"], help="Size up/down (0.5–1.5×) by Coach's expected R")
                    f_ek = r8.slider("Edge sizing strength", 0.5, 3.0, float(CFG["edge_k"]), 0.25)
                    f_sb = r9.toggle("Sentinel and Risk vetoes", bool(CFG.get("vetoes", True)),
                                     help="Block trades on news rated HIGH and in a Risk-off or Volatile market. Each veto "
                                          "is released by itself if the trades it blocks stop losing money.")
                    r10, r11, r12 = st.columns(3)
                    f_sec = r9.slider("Max open per sector", 0, 3, int(CFG.get("max_per_sector", 1) or 0),
                                      help="Open positions allowed in one sector on the same side (0 = no limit). "
                                           "Stops one sector move — say a bank pullback — from stopping out the whole day.")
                    f_nl = r11.toggle("📡 Fill late bars from NSE Live (approximate)", bool(CFG.get("nse_live_bars")),
                                      help="Builds the 5-minute bars Yahoo has not delivered yet from NSE Live quotes taken each "
                                           "refresh. Faster signals, but those bars are approximate until Yahoo's arrive.")
                    f_ar = r12.selectbox("09:30 arbiter", ["on", "strict", "off"], ["on", "strict", "off"].index(CFG.get("arbiter", "on")),
                                         format_func={"on": "On — half size when Pulse and desk both oppose",
                                                      "strict": "Strict — skip those trades", "off": "Off"}.get)
                    f_mx = r10.slider("Total exposure cap (× capital)", 1.0, 15.0, float(CFG["max_exposure_x"]), 0.5,
                                      help="All open positions together may not exceed this multiple of capital.")
                    f_lev = r11.slider("Max single position (× capital)", 1.0, 5.0, float(CFG["leverage"]), 0.5)
                    st.markdown("**⚙️ Signal engine and paper account** — shared by everyone")
                    e1, e2, e3 = st.columns(3)
                    f_cap = e1.number_input("Paper capital (₹)", 10000, 100_000_000, int(CFG["capital"]), step=10000)
                    f_rp = e2.slider("Risk per trade (%)", 0.1, 2.0, float(CFG["risk_pct"]), 0.1)
                    f_cost = e3.number_input("Round-trip costs (%)", 0.0, 1.0, float(CFG["cost_pct"]), 0.01)
                    e4, e5, e6 = st.columns(3)
                    f_setup = e4.selectbox("Setups", ["both", "orb", "vwap"], ["both", "orb", "vwap"].index(CFG["setup"]),
                                           format_func={"both": "ORB + VWAP pullback", "orb": "Opening range breakout",
                                                        "vwap": "VWAP pullback"}.get)
                    f_rr = e5.slider("Target (× risk)", 1.0, 4.0, float(CFG["rr"]), 0.5)
                    f_rv = e6.slider("Min relative volume", 1.0, 3.0, float(CFG["min_relvol"]), 0.1)
                    f_sh = st.toggle("Include short trades", bool(CFG["shorts"]))
                    e7, e8 = st.columns(2)
                    f_ms = e7.slider("Minimum stop distance (%)", 0.0, 1.5, float(CFG.get("min_stop_pct", 0) or 0), 0.1,
                                     help="Skip signals whose stop is closer than this. Costs ÷ stop distance = the share of "
                                          "each trade's risk that goes to costs (0.1% costs on a 0.4% stop = 0.25R).")
                    f_pn = e8.toggle("🏛️ Recommendation panel picks the strategy each day", bool(CFG_BASE.get("panel")))
                    e9, e10 = st.columns(2)
                    f_pm = e9.selectbox("Panel mode", ["race", "selector"], ["race", "selector"].index(CFG.get("panel_mode", "race")),
                                        format_func={"race": "First to fire — every armed specialist trades as it triggers",
                                                     "selector": "Selector — one specialist a day"}.get)
                    f_fn = e10.slider("First to fire: top Nifty stocks (0 = whole watchlist)", 0, 20, int(CFG.get("focus_n", 20)))
                    e11, e12 = st.columns(2)
                    _az = {0.0: "Positive average after costs", 0.5: "Average − ½ standard error > 0",
                           1.0: "Strict — average − 1 standard error > 0"}
                    _az_now = min(_az, key=lambda z: abs(z - float(CFG.get("arm_z", 0.0))))
                    f_az = e11.selectbox("First to fire: arming bar", list(_az), list(_az).index(_az_now), format_func=_az.get,
                                         help="How good a specialist's recent unseen-day record must be before it may trade. "
                                              "Looser = more strategies armed, more trades, more of them marginal.")
                    _fam_opts = [f for f in rs.FAMILIES if f not in rs.PANEL_EXCLUDE]
                    f_pf = e12.multiselect("Specialists allowed to arm (empty = all)", _fam_opts,
                                           [f for f in (CFG.get("panel_fams") or []) if f in _fam_opts],
                                           format_func=lambda f: rs.FAMILIES[f][0])
                    f_wl = st.text_area("Watchlist (NSE symbols, comma-separated)", ", ".join(CFG["watchlist"]), height=110)
                    sim = st.form_submit_button("Simulate on recent sessions")
                if sim:
                    ss.tune_cand = ag.merged(dict(CFG, min_stop_pct=f_ms, panel=f_pn, panel_mode=f_pm, focus_n=f_fn, arm_z=f_az, panel_fams=f_pf, coach_filter=f_cf, coach_threshold=f_th, half_life=f_hl, coach_model=f_cm,
                                                  coach_min_win=f_mw / 100, pulse_sizing=f_ps,
                                                  mults=f_m, exit_policy=f_ex, exit_per_trade=f_ept, risk_enabled=f_re, daily_loss_R=f_dl,
                                                  max_trades=f_mt, max_open=f_mo, corr_limit=f_cl, max_per_sector=f_sec, paused_setups=f_ps2,
                                                  edge_sizing=f_es, edge_k=f_ek, vetoes=f_sb, sentinel_block=False, arbiter=f_ar, nse_live_bars=f_nl,
                                                  paper_window_min=int(f_win), max_exposure_x=f_mx, leverage=f_lev,
                                                  capital=float(f_cap), risk_pct=f_rp, cost_pct=f_cost, setup=f_setup,
                                                  rr=f_rr, min_relvol=f_rv, shorts=f_sh,
                                                  watchlist=sorted({x.strip().upper() for x in
                                                                    f_wl.replace("\n", ",").split(",") if x.strip()})))
                    if set(ss.tune_cand["watchlist"]) == set(CFG["watchlist"]):
                        ss.tune_cand["watchlist"] = list(CFG["watchlist"])      # same stocks → not a change
                cand = ss.get("tune_cand")
                if cand:
                    diff = cfg_diff(CFG, cand)
                    if not diff:
                        st.info("These are the current settings.")
                    else:
                        wi = score_for(cand, demo, ss.get("tok", 0) // 10)
                        st.markdown(f'<div class="sl prop"><div class="t">What-if: {html.escape(", ".join(diff))}</div>'
                                    f'<div class="wi">Current v{CFG_STATE["version"]}: {sys_line(s_)}<br>'
                                    f'Your settings: {sys_line(wi["system"]) if wi else "—"}</div></div>',
                                    unsafe_allow_html=True)
                        if wi:
                            st.caption("Agent scores with your settings: " + " · ".join(
                                f'{n_} {wi["agents"][n_]["score"] if wi["agents"][n_]["score"] is not None else "—"}'
                                for n_ in ["Coach", "Exit", "Risk", "Pulse"]))
                        note = st.text_input("Reason for this change (required)", key="tune_note", disabled=not can_edit)
                        if st.button("Apply as new version", type="primary", disabled=not (can_edit and note.strip())):
                            v = save_cfg(STORE, CFG_STATE, cand, f"Manual tune — {note}", reviewer, diff)
                            ss.tune_cand = None
                            st.toast(f"Settings v{v} are live", icon="✅")
                            st.rerun()

            # ---------------- history & rollback
            with st.expander(f"🕘 Settings history · v{CFG_STATE['version']} active"):
                hist = list(reversed(CFG_STATE.get("history") or []))
                st.dataframe(pd.DataFrame({
                    "Version": [f"v{h['version']}" + (" (active)" if h["version"] == CFG_STATE["version"] else "") for h in hist],
                    "When": [pd.Timestamp(h["ts"]).tz_convert(ce.IST).strftime("%d %b %H:%M") for h in hist],
                    "By": [h.get("by", "") for h in hist], "What changed": [h.get("note", "") for h in hist]}),
                    hide_index=True, width="stretch")
                older = [h for h in hist if h["version"] != CFG_STATE["version"] and h.get("params")]
                if older:
                    c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
                    pick = c1.selectbox("Roll back to", [f"v{h['version']} — {h.get('note', '')[:60]}" for h in older])
                    if c2.button("Roll back", disabled=not can_edit, width="stretch"):
                        h = older[[f"v{x['version']} — {x.get('note', '')[:60]}" for x in older].index(pick)]
                        v = save_cfg(STORE, CFG_STATE, h["params"], f"Rolled back to v{h['version']}", reviewer,
                                     cfg_diff(CFG, ag.merged(h["params"])))
                        st.toast(f"Rolled back — settings v{v} are live", icon="↩️")
                        st.rerun()
        _mi = MEMO.get("sig") or {}
        st.caption(f"Scores update daily from the last ~60 sessions Yahoo serves"
                   + (f" plus {_mi['memory_days']} older sessions remembered in the database" if _mi.get("memory_days") else
                      " — older sessions are archived each day, so the history grows past that limit")
                   + ". Treat anything under a few hundred trades as early evidence. Sentinel can only be scored on "
                   "live signals as they build up.")

# ============================================================================ audit log
if tab_a is not None:
    with tab_a:
        store = STORE
        HL = store.health()
        if demo:
            st.info("Demo mode: this log holds demo activity only and is kept separate from the live log.")
        elif store.remote and HL["ok"]:
            st.success("Storage: Supabase (persistent) — the log, trade journal, settings, Sentinel archive and the agents' "
                       "learning memory survive restarts.")
        elif store.remote:
            st.error("Storage: Supabase is connected but not fully working — " + " ".join(HL["notes"] or
                     ["see the table check below."]))
            if HL.get("sql"):
                st.code(HL["sql"], language="sql")
        elif not store.remote:
            st.warning("The log is currently temporary: it is wiped whenever the hosted app restarts or redeploys. "
                       "Connect Supabase to keep a full week.")
            with st.expander("How to connect Supabase (5 minutes)"):
                st.markdown("1. In your Supabase project, open **SQL editor**, paste the SQL below and run it.\n"
                            "2. In Streamlit (Manage app → Settings → Secrets) add:\n"
                            "```\nSUPABASE_URL = \"https://<your-project>.supabase.co\"\nSUPABASE_KEY = \"<secret key (sb_secret_…) or legacy service_role key>\"\n"
                            "# optional — an LLM for richer agents and the Analyst desk (any one):\n"
                            "GROQ_API_KEY = \"<free, console.groq.com>\"\n"
                            "# GEMINI_API_KEY = \"<free, aistudio.google.com>\"\n"
                            "# ANTHROPIC_API_KEY = \"<Claude, paid>\"\n"
                            "# LLM_PROVIDER = \"groq\"   # only needed when more than one key is set\n"
                            "# NSE_MCP = \"off\"   # NSE Bhavcopy + NSE Live MCP servers are on by default (public, no key)\n```\n"
                            "3. Save. The app restarts and the Audit log becomes permanent (events kept 7 days, "
                            "trade journal 90 days).")
                st.code(SUPABASE_SQL, language="sql")
        with st.expander("📡 NSE data check (MCP: NSE Bhavcopy + NSE Live)"):
            if not nsemcp.CFG["enabled"]:
                st.caption("Switched off — remove NSE_MCP = \"off\" from Secrets to turn it on.")
            elif st.button("Check NSE's MCP servers", key="nse_mcp_check"):
                for k_, c_ in nsemcp.check().items():
                    (st.success if c_["ok"] else st.error)(
                        f"{c_['name']} — {'OK, ' + str(len(c_['tools'])) + ' tools' if c_['ok'] else 'not reachable: ' + str(c_['error'])}"
                        f" · {c_['url']}")
            st.caption("Used by Sentinel (quote, volume, 52-week range, ex-dates), Pulse (NSE breadth, India VIX, live Nifty), "
                       "the Analyst desk (previous-session context) and the NSE research agent. " + nsemcp.DISCLAIMER)
        with st.expander("🔌 Storage check" + ("" if HL["ok"] else " · needs attention"), expanded=not HL["ok"] and not demo):
            if store.remote:
                st.markdown(f"Key: **{HL['key_kind']}** · URL: `{store.url}`")
            st.dataframe(pd.DataFrame({"Table": list(HL["tables"]), "Holds": [TABLE_ROLE.get(t, "") for t in HL["tables"]],
                                       "Status": [v["status"] for v in HL["tables"].values()],
                                       "Rows": [v.get("rows") for v in HL["tables"].values()]}), hide_index=True, width="stretch")
            st.caption(f"Writes this session: " + (", ".join(f"{t.replace('stocklab_', '')} {n:,}" for t, n in store.writes.items())
                                                   or "none yet") + f" · audit events waiting to be written: {store.pending}")
            if store.errors:
                st.caption("Recent storage errors (newest last):")
                st.code("\n".join(f"{t[11:19]}Z  {m}" for t, m in list(store.errors)[-6:]), language=None)
            if st.button("Re-check storage", key="hc_btn"):
                store.health(force=True)
                store_memory_stats.clear()
                st.rerun()

        ev = store.events()
        tr = store.trades()
        coach_all = ag.Coach(tr)
        live = tr[tr.source == "live"] if not tr.empty else tr
        kpis([("Events · 7 days", len(ev), f"{ev.agent.nunique() if len(ev) else 0} agents active"),
              ("Alerts", int((ev.agent == "Alerts").sum()) if len(ev) else 0, "raised in 7 days"),
              ("Live signals", len(live), "journaled"),
              ("Post-mortems", int((ev.kind == "post-mortem").sum()) if len(ev) else 0, "losses diagnosed"),
              ("Coach studied", coach_all.n, f"trades · {coach_all.p0 * 100:.0f}% win rate")])

        section("Agent activity", "last 7 days · newest first")
        if ev.empty:
            st.markdown('<div class="sl empty">No activity yet. Open the Intraday tab — agents log what they check, '
                        'flag and learn here.</div>', unsafe_allow_html=True)
        else:
            f1, f2, f3 = st.columns([2, 1.2, 1.6])
            agents_sel = f1.multiselect("Agents", sorted(ev.agent.unique()), default=sorted(ev.agent.unique()))
            days_avail = sorted({t.date() for t in ev.ts}, reverse=True)
            day_sel = f2.selectbox("Day", ["All 7 days"] + [f"{d:%a %d %b}" for d in days_avail])
            q = f3.text_input("Search", placeholder="symbol or word")
            view = ev[ev.agent.isin(agents_sel)]
            if day_sel != "All 7 days":
                view = view[view.ts.map(lambda t: f"{t:%a %d %b}") == day_sel]
            if q:
                ql = q.lower()
                view = view[view.message.str.lower().str.contains(ql, regex=False) |
                            view.symbol.fillna("").str.lower().str.contains(ql, regex=False)]
            icons = {"Pulse": "🧭", "Sentinel": "🛡️", "Narrator": "🗣️", "Coach": "🎓", "Alerts": "🔔", "Exit": "🚪", "Risk": "⚖️", "Reviewer": "👤",
                     "Trader": "📝", "Analyst": "🔎"}
            out = pd.DataFrame({"Time": view.ts.map(lambda t: f"{t:%d %b %H:%M}"), "Agent": view.agent,
                                "Type": view.kind, "Symbol": view.symbol.fillna(""), "What happened": view.message})
            show_n = st.select_slider("Show", [25, 50, 100, 250, 500], 50, key="audit_n") if len(out) > 25 else 25
            rows_html = "".join(
                f'<div class="alert"><span class="t">{html.escape(r.Time)}</span><span>{icons.get(r.Agent, "•")}</span>'
                f'<span><b>{html.escape(r.Agent)}</b> <span class="note">{html.escape(r.Type)}</span>'
                f'{f" · <b>{html.escape(r.Symbol)}</b>" if r.Symbol else ""}<br>{html.escape(r._5)}</span></div>'
                for r in out.head(show_n).itertuples())
            st.markdown(f'<div class="sl">{rows_html}</div>', unsafe_allow_html=True)
            st.caption(f"Showing {min(show_n, len(out))} of {len(out)} events.")
            st.download_button("Download log (CSV)", out.to_csv(index=False), "stocklab_audit_log.csv", "text/csv")

        # ---------------- learning memory: what the database adds to the agents' training
        section("🧠 Learning memory", f"what the database feeds back into training · kept {MEMORY_DAYS} days")
        AT, AT_tot = distill_audit(demo, f"{now_ist():%Y%m%d%H}")
        mi = MEMO.get("sig") or {}
        mstat = store_memory_stats(demo, f"{now_ist():%Y%m%d%H}")
        PL_a = paper_frame(store.paper_list())
        kpis([("Sessions in history", (mi.get("fresh_days", 0) + mi.get("memory_days", 0)) if mi else "—",
               f"{mi.get('memory_days', 0)} beyond Yahoo's ~60" if mi else "builds once a day"),
              ("Signals studied", f"{mi.get('n', 0):,}" if mi else "—", f"since {mi.get('first_day') or '—'}"),
              ("News filled in", mi.get("news_backfilled", "—") if mi else "—", "history rows tagged from the Sentinel archive"),
              ("Audit days digested", AT_tot.get("days", 0) if AT_tot else 0, f"{AT_tot.get('post_mortems', 0) if AT_tot else 0} losses diagnosed"),
              ("Your reviews", len(ln.reviewed(PL_a)), "scoring agents in 🎯 Agent scores")])
        if not store.memory_ok:
            st.warning("The learning-memory table is missing, so history still stops at ~60 sessions and audit digests are "
                       "not kept. Run this once in Supabase → SQL editor:")
            st.code(MIGRATION_SQL, language="sql")
        st.markdown('<div class="sl note">How the stored logs train the agents: <b>(1)</b> every finished session\'s signals are '
                    'archived per signal engine, so the 🎓 Coach, the model lab and the agent scores keep learning from sessions '
                    'Yahoo no longer serves; <b>(2)</b> the 🛡️ Sentinel\'s pre-open archive fills in the news condition on those '
                    'signals — only where it was recorded before the signal fired; <b>(3)</b> the audit log is digested daily so '
                    'recurring loss causes outlive its 7-day window; <b>(4)</b> your reviews in the 📒 Trade log score each agent '
                    'and can become proposals. Nothing changes the live settings without a reviewer\'s approval.</div>',
                    unsafe_allow_html=True)
        KIND_TXT = {"sig": "Live-engine signals", "study": "Practice signals (models)", "corr": "Daily correlations",
                    "dstat": "Daily movement per stock", "audit": "Audit-log digests"}
        if mstat:
            mrows = [dict(What=KIND_TXT.get(k, k), Engine=("current" if e in (ENG_ID, (MEMO.get("study") or {}).get("eng"))
                                                             else "all" if e == "all" else f"older settings ({e[:6]})"),
                          Rows=n, From=a, To=b) for k, by in mstat.items() for e, (n, a, b) in by.items()]
            with st.expander(f"What is stored · {sum(r['Rows'] for r in mrows):,} rows"):
                st.dataframe(pd.DataFrame(mrows), hide_index=True, width="stretch")
                st.caption("Signals from older engine settings are kept but not mixed into training — they come back "
                           "into use if those settings are restored.")
        if AT is not None and len(AT):
            st.markdown('<div class="sl" style="font-weight:700;margin:8px 0 2px">Recurring loss causes · last 30 days vs the 30 before</div>',
                        unsafe_allow_html=True)
            st.dataframe(pd.DataFrame({"Main reason (Coach post-mortems)": AT.text, "Last 30 days": AT.recent,
                                       "30 days before": AT.before,
                                       "Trend": AT.change.map(lambda c: f"▲ +{c}" if c > 0 else f"▼ {c}" if c < 0 else "•")}).head(10),
                         hide_index=True, width="stretch")

        section("Coach · what it has learned", f"from {coach_all.n} trades (recent history + live signals)")
        lessons = coach_all.lessons()
        if not lessons:
            st.markdown('<div class="sl empty">Not enough trades yet for clear lessons. The Coach needs about 15 trades '
                        'in a condition before it trusts a pattern.</div>', unsafe_allow_html=True)
        else:
            st.markdown("".join(
                f'<div class="sl lesson {l["direction"]}"><b>{ {"avoid": "▼ Avoid", "weaker": "▼ Weaker", "favour": "▲ Favour"}[l["direction"]] }:</b> '
                f'{html.escape(l["text"])} <small>— won {l["win_rate"] * 100:.0f}% of {l["n"]} trades, '
                f'avg {l["avg_r"]:+.2f}R (all signals: {coach_all.r0:+.2f}R, {coach_all.p0 * 100:.0f}% won)</small></div>'
                for l in lessons),
                unsafe_allow_html=True)
            st.caption("How it uses this: each new signal gets a win-odds score from these patterns (shown on the card), "
                       "so conditions that keep failing lower the score of future signals.")
        tbl = coach_all.table
        if not tbl.empty:
            t2 = tbl[tbl.n >= 8].copy()
            t2["label"] = [ag.FEATURE_TEXT.get(f, {}).get(b, b) for f, b in zip(t2.feature, t2.bucket)]
            t2 = t2.sort_values("win_rate")
            fig = go.Figure(go.Bar(x=t2.win_rate * 100, y=t2.label, orientation="h",
                                   marker_color=[UP if e > 0 else DOWN for e in t2.edge],
                                   text=[f"{w * 100:.0f}% · n={n}" for w, n in zip(t2.win_rate, t2.n)],
                                   textposition="outside", cliponaxis=False))
            fig.add_vline(x=coach_all.p0 * 100, line=dict(color="#121212", dash="dash"),
                          annotation_text=f"all signals {coach_all.p0 * 100:.0f}%", annotation_position="top")
            fig.update_layout(height=max(260, 26 * len(t2) + 60), margin=dict(l=8, r=60, t=28, b=8),
                              template="plotly_white", xaxis_title="Win rate %", xaxis_range=[0, 100],
                              font=dict(family="Libre Franklin, sans-serif", size=11))
            with st.expander("Win rate by condition"):
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

        section("Why trades went wrong", "losing trades in the last 7 days, diagnosed by the Coach")
        if tr.empty:
            st.markdown('<div class="sl empty">No trades recorded yet.</div>', unsafe_allow_html=True)
        else:
            recent = tr.copy()
            recent["day"] = pd.to_datetime(recent.day)
            recent = recent[(recent.day >= pd.Timestamp.now() - pd.Timedelta(days=7)) & (recent.r < 0)]
            if recent.empty:
                st.markdown('<div class="sl empty">No losing trades in the last 7 days.</div>', unsafe_allow_html=True)
            else:
                def _reason(row):
                    if isinstance(row.reason, str) and row.reason:
                        return row.reason
                    pm = coach_all.postmortem(row.features if isinstance(row.features, dict) else json.loads(row.features or "{}"), row.r)
                    return pm["primary"] if pm else "—"
                recent["why"] = recent.apply(_reason, axis=1)
                counts = recent.why.map(lambda x: x.split(" — ")[0]).value_counts()
                mx = counts.max()
                st.markdown('<div class="sl">' + "".join(
                    f'<div style="margin:6px 0"><div style="font-size:13px">{html.escape(k)} '
                    f'<b class="num">{v}</b></div><div style="height:8px;background:var(--paper2);border-radius:4px">'
                    f'<div style="height:8px;width:{v / mx * 100:.0f}%;background:var(--down);border-radius:4px"></div></div></div>'
                    for k, v in counts.items()) + '</div>', unsafe_allow_html=True)
                lt = pd.DataFrame({"Day": recent.day.dt.strftime("%d %b"), "Symbol": recent.symbol, "Setup": recent.setup,
                                   "Side": recent.side.map({1: "▲ Long", -1: "▼ Short"}), "Result": recent.r.map(lambda v: f"{v:+.2f}R"),
                                   "Source": recent.source, "Main reason": recent.why})
                st.dataframe(lt, hide_index=True, width="stretch")
        if st.button("Re-train Coach now"):
            train_coach.clear()
            coach_trades.clear()
            scorecard_cached.clear()
            with st.spinner("Coach is studying recent sessions…"):
                history_cached.clear()
                try:
                    n = train_coach(demo, symbols, f"{pd.Timestamp.now(tz=ce.IST):%Y-%m-%d}", ARGS_KEY, A)
                    st.success(f"Coach studied {n} signals.")
                except StoreError:
                    st.error(f"The trade journal could not be read, so training was skipped: {store.last_error}")
        st.caption("Agents: 🧭 Pulse market mood · 🛡️ Sentinel news & events · 🗣️ Narrator explanations · "
                   "🎓 Coach learning & post-mortems · 🚪 Exit · ⚖️ Risk · 🔔 Alerts · 👤 Reviewer decisions. "
                   "Events are kept 7 days (digested into learning memory for 180); the trade journal 90 days.")
# ============================================================================ gold (city rate, prediction, deals)
_GEO_JS = """
export default function(component) {
    const { setStateValue, parentElement } = component;
    const wrap = document.createElement('div');
    wrap.className = 'geo';
    const btn = document.createElement('button');
    btn.textContent = '📍 Use my location';
    const note = document.createElement('span');
    wrap.appendChild(btn); wrap.appendChild(note); parentElement.appendChild(wrap);
    function ask() {
        if (!navigator.geolocation) { note.textContent = 'This browser cannot share its location.';
            setStateValue('pos', {error: 'unsupported', t: Date.now()}); return; }
        note.textContent = 'Asking your browser…';
        navigator.geolocation.getCurrentPosition(
            p => { note.textContent = '';
                   setStateValue('pos', {lat: p.coords.latitude, lon: p.coords.longitude, t: Date.now()}); },
            e => { note.textContent = e.code === 1 ? 'Location permission was declined.' : 'Your location could not be found.';
                   setStateValue('pos', {error: e.code, t: Date.now()}); },
            {enableHighAccuracy: false, timeout: 10000, maximumAge: 600000});
    }
    btn.onclick = ask;
    // already allowed on an earlier visit → detect without a prompt
    try { navigator.permissions.query({name: 'geolocation'}).then(r => { if (r.state === 'granted') ask(); }); } catch (e) {}
}
"""
_GEO_CSS = """
.geo{display:flex;gap:10px;align-items:center;font-family:Georgia,serif;font-size:14px}
.geo button{border:1px solid #121212;background:#fff;color:#121212;border-radius:6px;padding:6px 12px;cursor:pointer;
font-family:inherit;font-size:14px}
.geo span{color:#666;font-size:13px}
"""
try:
    import streamlit.components.v2 as _stc2
    _geo_component = _stc2.component("stocklab_geo", js=_GEO_JS, css=_GEO_CSS)
except Exception:                       # older Streamlit without components v2: the city picker still works
    _geo_component = None


def _gold_tick(minutes):
    return int(time.time() // (minutes * 60))


@st.cache_data(ttl=1800, show_spinner=False, max_entries=60)
def gold_city_cached(city, demo, tick):
    if demo:
        return gd.demo_city_rate(city, gd.demo_history())
    return gd.fetch_city_rate(city)


@st.cache_data(ttl=1800, show_spinner=False, max_entries=4)
def gold_ibja_cached(demo, tick):
    return None if demo else gd.fetch_ibja()


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=4)
def gold_history_cached(demo, tick):
    return gd.demo_history() if demo else gd.yahoo_history()


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=60)
def gold_model_cached(city, demo, band, hist_key, rate_key, _hist, _rate):
    """Backtest + next-day prediction on the history scaled to the city's 22K rate. Keyed by the history's last day
    and the city's rate, so it reruns when either changes."""
    s22, factor, basis = gd.calibrate(_hist, _rate)
    frame, summary = gd.backtest(s22, band=band)
    nxt = gd.predict_next(s22)
    last = float(s22.iloc[-1])
    return dict(frame=frame, summary=summary, next_pct=(nxt / last - 1) * 100, factor=factor, basis=basis,
                hist_last=str(s22.index[-1].date()))


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=60)
def gold_deals_cached(city, demo, has_key, tick):
    if demo:
        return gd.demo_deals(city)
    return gd.gather_deals(city, firecrawl_key=_secret("FIRECRAWL_API_KEY") if has_key else None)


def _ago(iso):
    try:
        mins = int((pd.Timestamp.now(tz=ce.IST) - pd.Timestamp(iso)).total_seconds() // 60)
    except Exception:
        return ""
    return "just now" if mins < 1 else f"{mins} min ago" if mins < 90 else f"{mins // 60} h ago"


def gold_chart(frame, live_rows, next_day, next_val, band):
    fig_ = go.Figure()
    fig_.add_scatter(x=frame.date, y=frame.actual, mode="lines", name="Actual 22K ₹/g", line=dict(color="#121212", width=2))
    fig_.add_scatter(x=frame.date, y=frame.predicted, mode="lines", name="Predicted (day before)",
                     line=dict(color="#1f5f99", width=1.5, dash="dash"))
    fig_.add_scatter(x=frame.date, y=frame.predicted, mode="markers", showlegend=False,
                     marker=dict(size=8, color=[UP if h else DOWN for h in frame.hit], line=dict(width=0)),
                     customdata=np.stack([frame.actual, frame.err_pct], axis=-1),
                     hovertemplate="%{x|%d %b}<br>Predicted ₹%{y:,.0f}<br>Actual ₹%{customdata[0]:,.0f}"
                                   "<br>Off by %{customdata[1]:+.2f}%<extra></extra>")
    if live_rows:
        done = [r for r in live_rows if r["status"] != "waiting"]
        if done:
            fig_.add_scatter(x=[pd.Timestamp(r["day"]) for r in done], y=[r["predicted"] for r in done], mode="markers",
                             name="Live predictions", marker=dict(size=12, symbol="diamond",
                                                                  color=[UP if r["hit"] else DOWN for r in done]))
    if next_val:
        fig_.add_scatter(x=[pd.Timestamp(next_day)], y=[next_val], mode="markers+text", name="Next prediction",
                         text=[f"₹{next_val:,.0f}"], textposition="top center",
                         marker=dict(size=12, symbol="star", color="#1f5f99"))
    fig_.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="#fff", paper_bgcolor="#fff",
                       legend=dict(orientation="h", y=-0.15), hovermode="closest",
                       yaxis=dict(tickprefix="₹", gridcolor="#eee"), xaxis=dict(gridcolor="#eee"))
    return fig_


with tab_gold:
    ss = st.session_state
    st.caption("Live gold rate for your city, a next-day predicted rate with its track record, and current offers from "
               "the city's jewellers. Rates are indicative, before GST and making charges. Not investment advice.")
    cities = list(gd.CITIES)
    ss.setdefault("gold_city", gd.DEFAULT_CITY)
    gc1, gc2 = st.columns([1.2, 2], vertical_alignment="bottom")
    with gc2:
        pos = None
        if _geo_component is not None:
            res = _geo_component(key="gold_geo", on_pos_change=lambda: None)
            pos = getattr(res, "pos", None)
        if isinstance(pos, dict) and pos.get("lat") is not None and ss.get("gold_geo_t") != pos.get("t"):
            ss.gold_geo_t = pos.get("t")
            near, km = gd.nearest_city(pos["lat"], pos["lon"])
            ss.gold_geo_note = (near, km)
            if near and km <= gd.FAR_KM:
                ss.gold_city = near
    city = gc1.selectbox("City", cities, key="gold_city",
                         help="Picked from your location when you allow it; you can always choose another city.")
    near_note = ss.get("gold_geo_note")
    if near_note and near_note[0]:
        if near_note[1] <= gd.FAR_KM:
            st.caption(f"📍 Nearest covered city to you: **{near_note[0]}** (about {near_note[1]} km). Your location is "
                       "matched to a city inside this app and is not saved or sent anywhere.")
        else:
            st.caption(f"📍 You seem to be about {near_note[1]:,} km from the nearest covered city ({near_note[0]}), "
                       "so pick a city by hand.")
    elif _geo_component is None:
        st.caption("Location detection needs a newer Streamlit; pick your city above.")

    rate = gold_city_cached(city, demo, _gold_tick(30))
    ibja = gold_ibja_cached(demo, _gold_tick(30))
    section(f"🪙 Gold rate · {city}", "₹ per gram")
    if rate:
        ch22 = None
        if len(rate.get("history") or []) >= 2:
            h_ = rate["history"]
            ch22 = h_[-1][2] - h_[-2][2]
        items = [("24K", f"₹{rate['24K']:,.0f}" if rate.get("24K") else "—", "99.9% purity"),
                 ("22K", f"₹{rate['22K']:,.0f}", (arrow_txt(ch22, 0, "") + " vs day before") if ch22 is not None else "91.6% purity"),
                 ("18K", f"₹{rate['18K']:,.0f}" if rate.get("18K") else "—", "75% purity")]
        if ibja and ibja.get("22K"):
            items.append(("IBJA 22K (India)", f"₹{ibja['22K']:,.0f}", f"benchmark {ibja.get('date') or ''}"))
        kpis(items)
        rd = rate.get("date")
        st.caption(f"Source: [{rate['source']}]({rate['url']}) for {rd:%d %b %Y}" if rate.get("url") and rd else
                   f"Source: {rate['source']}", help="Indicative retail rate before GST (3%), TCS and making charges. "
                                                     "Ask the jeweller for the exact price.")
        st.caption(f"Read {_ago(rate['read_at'])}" + (f" · IBJA via India API, read {_ago(ibja['read_at'])}" if ibja else ""))
    else:
        st.warning(f"The city rate page for {city} did not answer just now, so the rate can't be shown. "
                   "It is checked again every 30 minutes.")
        if ibja and ibja.get("22K"):
            kpis([("IBJA 24K (India)", f"₹{ibja.get('24K', 0):,.0f}", ibja.get("date") or ""),
                  ("IBJA 22K (India)", f"₹{ibja['22K']:,.0f}", "national benchmark, before GST")])

    # ------------------------------------------------------------------ prediction
    section("🔮 Predicted rate", f"hit = within ±{gd.BAND_PCT}% of the actual rate")
    band = st.select_slider("Count a prediction as right when it is within", [0.25, 0.5, 0.75, 1.0], gd.BAND_PCT,
                            format_func=lambda v: f"±{v}%", key="gold_band",
                            help="Gold usually moves less than 1% a day, so ±0.5% is a fair test. "
                                 "Green = within this band of the actual rate, red = outside it.")
    hist = gold_history_cached(demo, _gold_tick(360))
    model = None
    if hist is None:
        st.warning("The price history (Yahoo Finance) did not answer, so no prediction can be made just now.")
    else:
        try:
            with st.spinner("Training the forecaster on the price history…"):
                model = gold_model_cached(city, demo, band, str(hist.index[-1].date()),
                                          json.dumps({k: rate.get(k) for k in ("22K", "date")}, default=str) if rate else "",
                                          hist, rate)
        except Exception as e:
            st.warning(f"The forecaster could not run ({type(e).__name__}), so no prediction is shown.")
    if model:
        sm = model["summary"]
        base22 = float(rate["22K"]) if rate else float(model["frame"].actual.iloc[-1])
        base_day = rate["date"] if rate and rate.get("date") else pd.Timestamp(model["hist_last"]).date()
        next_day = gd.next_rate_day(base_day)
        next_val = base22 * (1 + model["next_pct"] / 100)
        # live track record: first prediction per city and day is kept, then scored against the city page
        live_rows = []
        if rate and not demo:
            log = STORE.kv_get(gd.LOG_KEY, {}) or {}
            new = gd.record_prediction(log, city, next_day, next_val, base22)
            if new != log:
                STORE.kv_set(gd.LOG_KEY, new)
            actuals = {d: k22 for d, _k24, k22 in rate.get("history") or []}
            if rate.get("date"):
                actuals[rate["date"]] = rate["22K"]
            live_rows = gd.score_log(new, city, actuals, band)
        beat = sm["hit_rate"] - sm["naive_hit_rate"]
        kpis([(f"Predicted 22K · {next_day:%d %b}", f"₹{next_val:,.0f}", arrow_txt(model["next_pct"]) + " vs today"),
              (f"Backtest hit rate ({sm['n']} days)",
               f'<span class="{"up" if sm["hit_rate"] >= 50 else "down"}">{sm["hit_rate"]:.0f}%</span>',
               f"within ±{band}%"),
              ("Naive rule (tomorrow = today)", f"{sm['naive_hit_rate']:.0f}%",
               "model ahead by " + f"{beat:.0f} pts" if beat > 0 else "model not ahead of it" if beat < 0 else "same as model"),
              ("Average miss", f"{sm['mape']:.2f}%", f"naive {sm['naive_mape']:.2f}%")])
        st.plotly_chart(gold_chart(model["frame"], live_rows, next_day, next_val, band), width="stretch",
                        config={"displayModeBar": False})
        st.caption(f"🟢 within ±{band}% of the actual rate · 🔴 missed by more. Each backtest dot was predicted from "
                   "data up to the day before only (one-step-ahead, model refit every day on the last 500 sessions). "
                   f"Model: skforecast ForecasterRecursive with Ridge regression on the last 10 daily moves and 5/20-day "
                   f"averages. History: Yahoo gold futures × US$/₹, scaled to {city}'s 22K rate "
                   f"({model['basis']}, factor {model['factor']:.3f}).")
        if live_rows:
            done = [r for r in live_rows if r["status"] != "waiting"]
            hits = sum(1 for r in done if r["hit"])
            st.markdown(f"**Live track record for {city}:** " + (f"{hits} of {len(done)} right" if done else
                        "no day scored yet") + f" · {sum(1 for r in live_rows if r['status'] == 'waiting')} waiting "
                        "for the rate to be published")
            lt = pd.DataFrame([{"Day": f"{r['day']:%d %b}", "Predicted": f"₹{r['predicted']:,.0f}",
                                "Actual": f"₹{r['actual']:,.0f}" if r["actual"] else "—",
                                "Off by": f"{r['err_pct']:+.2f}%" if r["err_pct"] is not None else "—",
                                "Result": {"hit": "🟢 right", "miss": "🔴 missed", "waiting": "⏳ waiting"}[r["status"]],
                                "Made": str(r.get("made_at") or "")[:16].replace("T", " ")} for r in live_rows[::-1]])
            st.dataframe(lt, hide_index=True, width="stretch")
        elif demo:
            st.caption("Demo mode: live predictions are not saved.")

    try:
        DASH["gold"] = dict(city=city, rate22=float(rate["22K"]) if rate and rate.get("22K") else None,
                            date=rate.get("date") if rate else None,
                            next_val=float(next_val) if model else None, next_day=next_day if model else None,
                            next_pct=float(model["next_pct"]) if model else None,
                            hit=float(model["summary"]["hit_rate"]) if model else None)
    except Exception:
        pass
    # ------------------------------------------------------------------ deals
    has_fc = bool(_secret("FIRECRAWL_API_KEY"))
    section(f"🏷️ Gold offers from {city} jewellers", "last 30 days, strongest first")
    deals, deals_at, deal_src = gold_deals_cached(city, demo, has_fc, _gold_tick(360))
    if deals:
        for d_ in deals[:12]:
            meta = [f"reported by {html.escape(d_['reported_by'])}"]
            if d_.get("published"):
                meta.append(f"published {pd.Timestamp(d_['published']):%d %b}")
            if d_.get("valid_until"):
                meta.append(f"valid till {pd.Timestamp(d_['valid_until']):%d %b %Y}")
            link = (f' · <a href="{html.escape(d_["link"])}" target="_blank" rel="noopener">source</a>'
                    if d_.get("link", "").startswith("http") else "")
            st.markdown(f'<div class="sl" style="border-left:3px solid var(--up);padding:6px 10px;margin:6px 0">'
                        f'<b>{html.escape(d_["jeweller"])}</b> · {html.escape(d_["offer"])}'
                        f'<div style="font-size:13px;color:var(--meta)">{html.escape(d_["title"])}</div>'
                        f'<div style="font-size:12px;color:var(--meta)">{" · ".join(meta)}{link}</div></div>',
                        unsafe_allow_html=True)
    else:
        st.info(f"No current gold offers were found for {city}'s jewellers in the last 30 days.")
    st.caption(f"Checked {_ago(deals_at)} via {', '.join(deal_src)}; refreshed every 6 hours. Offers are as reported "
               "by the source shown and can change or end without notice, so confirm with the store before buying."
               + ("" if has_fc or demo else " Adding a FIRECRAWL_API_KEY secret also searches the jewellers' own sites."))
    st.caption("Jewellers checked: " + ", ".join(gd.jewellers_for(city)[:8]))


# ============================================================================ Swing mode tabs
SWS = SWD = SWJ = None
if MODE == "swing":
    _sw_day = f"{now_ist():%Y-%m-%d}"
    SW_LIVE = dict(CFG_BASE.get("swing_live") or {})
    try:
        SWS, SW_RES, SW_SRC = swing_study_cached(demo, _sw_day)
        SW_DATA, _ = swing_data_cached(demo, _sw_day)
        _jlog = (STORE.kv_get(smode.JOURNAL_KEY, []) or []) if not demo else []
        SWJ = smode.journal_score(_jlog, SW_DATA)
        # kill switch: an approved setup's own recommendations since approval (rs.kill_check, same as intraday)
        SW_KILLED = {}
        for _s, _since in SW_LIVE.items():
            _jr = SWJ[(SWJ.setup == _s) & (SWJ.status == "closed") & (SWJ.action == "Recommendation")
                      & (SWJ.day >= pd.Timestamp(_since))] if len(SWJ) else SWJ
            _why = rs.kill_check(_jr.r.values) if len(_jr) else None
            if _why:
                SW_KILLED[_s] = _why
        SWD = smode.desk(SWS, SW_DATA, SW_RES, A.capital, A.risk_pct, list(SW_LIVE), list(SW_KILLED))
        _mday = SWD["market"].get("day")
        if not demo and not CFG_STATE.get("offline") and _mday is not None:
            _jnew, _added = smode.journal_add(_jlog, SWD, f"{pd.Timestamp(_mday):%Y-%m-%d}")
            if _added:
                STORE.kv_set(smode.JOURNAL_KEY, _jnew)
                SWJ = smode.journal_score(_jnew, SW_DATA)
    except Exception as e:                    # Swing mode must never take the app down
        st.session_state["swing_err"] = f"{type(e).__name__}: {e}"
        SWS = SWD = None
        SW_KILLED, SW_SRC = {}, ""
    _rsf = lambda v: inr(v, 2)  # noqa: E731
    _lad = SWS["ladder"] if SWS else None
    _why = smode.practice_reason(_lad, list(SW_LIVE))

    with _TAB["sw_desk"]:
        section("📈 Swing desk", "daily-chart setups across the Nifty 200 · entered at the next open · held days to weeks")
        if not SWD:
            st.markdown('<div class="sl empty">Daily prices could not be loaded for Swing mode'
                        + (f' ({html.escape(st.session_state.get("swing_err", ""))})' if st.session_state.get("swing_err") else "")
                        + '. Try again in a few minutes.</div>', unsafe_allow_html=True)
        else:
            _m = SWD["market"]
            _P = SWD["picks"]
            kpis([("Picks on the last close", f"{len(_P)}", f"{_m['day']:%d %b}" if _m.get("day") is not None else "",
                   "Setups that triggered on the latest daily close, across the Nifty 200."),
                  ("Recommendations", f"{SWD['n_live']}", "passed the proof and approved",
                   "Only setups that passed the swing proof and that the admin approved give recommendations."),
                  ("Nifty", "—" if _m.get("close") is None else f"{_m['close']:,.0f}",
                   ("above" if _m.get("above200") else "below") + " its 200-day average",
                   "The Market agent's trend filter reads the Nifty against its 50- and 200-day averages."),
                  ("Open risk if all taken", _rsf(SWD["heat"]), f"cap {smode.HEAT_PCT:g}% of capital",
                   "Total loss if every pick without a veto hit its stop, after costs.")])
            if _why:
                st.markdown(f'<div class="sl note"><b>Practice only.</b> These picks are not recommendations: {html.escape(_why)} '
                            'Use them to learn and to follow the setups on paper.</div>', unsafe_allow_html=True)
            st.markdown(smode.picks_html(_P, _rsf), unsafe_allow_html=True)
            st.markdown('<div class="sl note"><b>How swing trades work here.</b> Signals are read after the close and entered '
                        'at the next open. Stops are kept overnight as GTT orders (exchange stop orders last one day), and a '
                        'stock can open below its stop, so each card shows that loss too. Delivery costs are about 0.35% a '
                        'round trip. Long only: a cash-market short has to be closed the same day.</div>',
                        unsafe_allow_html=True)
            st.caption(f"Prices: {SW_SRC}. Results dates: NSE board meetings. Educational tool, not investment advice.")

    with _TAB["sw_log"]:
        section("📒 Swing trades", "every swing pick logged on its day and replayed on the prices since, after costs")
        if SWJ is None or not len(SWJ):
            st.markdown('<div class="sl empty">No swing picks logged yet. Picks are logged once a day when Swing mode is '
                        'opened, then replayed here with the setup\'s own exit.</div>', unsafe_allow_html=True)
        else:
            _cl = SWJ[SWJ.status == "closed"]
            kpis([("Logged", f"{len(SWJ)}", "picks", "Every pick the desk showed, practice or recommendation."),
                  ("Closed", f"{len(_cl)}", "", "Trades that reached their stop, target, trailing exit or time stop."),
                  ("Average", f"{_cl.r.mean():+.2f}R" if len(_cl) else "—", "per closed trade after costs",
                   "1R = the amount risked on one trade."),
                  ("Won", f"{(_cl.r > 0).mean() * 100:.0f}%" if len(_cl) else "—", "", "")])
            _show = SWJ.sort_values("day", ascending=False).head(60).copy()
            _show["day"] = _show.day.dt.strftime("%d %b %Y")
            _show["R"] = _show.r.map(lambda v: "—" if pd.isna(v) else f"{v:+.2f}")
            _show["setup"] = _show.setup.map(lambda k: sp.SETUPS.get(k, (k,))[0])
            st.dataframe(_show[["day", "symbol", "setup", "action", "status", "entry", "exit", "R", "why"]],
                         hide_index=True, width="stretch")
        if SWS and len(SWS["oos"]):
            section("What the proof saw", "the swing desk's trades on unseen quarters, after costs")
            _o = SWS["oos"].sort_values("exit_day")
            _fig = go.Figure(go.Scatter(x=_o.exit_day, y=_o.r.cumsum(), mode="lines", name="All setups"))
            _fig.update_layout(height=260, margin=dict(l=10, r=10, t=10, b=10), template="plotly_white",
                               yaxis_title="Cumulative R")
            st.plotly_chart(_fig, width="stretch", config={"displayModeBar": False}, key="sw_eq")
            st.caption(f"{len(_o)} trades from {_o.day.min():%d %b %Y}. Each setup's trades come from the variant it chose "
                       "on earlier, already-closed trades.")

    with _TAB["sw_agents"]:
        section("🎯 Swing agents", "the same agents' jobs, done to swing-trading rules")
        if SWD and SWS:
            st.markdown(smode.agents_html(smode.agent_cards(SWS, SWD, list(SW_LIVE), list(SW_KILLED))),
                        unsafe_allow_html=True)
            section("Proof ladder", f"walk-forward on unseen quarters · {SWS['n_trials']} variants compared")
            st.markdown(smode.ladder_html(_lad, list(SW_LIVE), list(SW_KILLED)), unsafe_allow_html=True)
            st.caption("Research: fewer than 60 unseen trades. Paper: judged, but the edge is not likely real or does not "
                       "earn twice its costs. Passed: waiting for the admin's approval. Live: gives recommendations.")
        else:
            st.markdown('<div class="sl empty">The swing agents need daily prices first.</div>', unsafe_allow_html=True)

    if _TAB.get("sw_lab") is not None:
        with _TAB["sw_lab"]:
            section("🔭 Swing lab", "the proof in detail · approvals")
            if not SWS:
                st.markdown('<div class="sl empty">The swing proof has not run.</div>', unsafe_allow_html=True)
            else:
                st.markdown(smode.ladder_html(_lad, list(SW_LIVE), list(SW_KILLED)), unsafe_allow_html=True)
                section("Today's swing agent on its own settings", "every tested session, no choosing (3 setups)")
                st.markdown(smode.ladder_html(SWS["default"]), unsafe_allow_html=True)
                _ov = sp.overlays(SWS["oos"])
                if len(_ov):
                    section("Vetoes on the unseen trades")
                    st.dataframe(_ov, hide_index=True, width="stretch")
                _yr = sp.by_year(SWS["oos"])
                if len(_yr):
                    section("By year", "unseen trades, R after costs")
                    st.dataframe(_yr, hide_index=True, width="stretch")
                _ch = smode.chosen_variants(SWS)
                if _ch:
                    section("Each setup's choice for this quarter")
                    st.dataframe(pd.DataFrame([dict(setup=sp.SETUPS[k][0], variant=sp.vlabel(smode.parse_vkey(v)) if v
                                                    else "standing aside") for k, v in _ch.items() if k in sp.SETUPS]),
                                 hide_index=True, width="stretch")
                for _s, _w in SW_KILLED.items():
                    st.warning(f"{sp.SETUPS[_s][0]} is off: {_w}. Approving it again resets the kill switch.")
                _passed = [r.setup for r in _lad.itertuples() if r.setup != "all" and r.status == "live"]
                if _passed:
                    section("Review & approve", "only setups that passed the proof can be approved")
                    for _s in _passed:
                        _on = _s in SW_LIVE and _s not in SW_KILLED
                        if st.button(("✓ Approved — withdraw " if _on else "✓ Approve as live: ") + sp.SETUPS[_s][0],
                                     key=f"swl_{_s}", disabled=not admin_gate("swing")):
                            _new = {k: v for k, v in SW_LIVE.items() if k != _s}
                            if not _on:
                                _new[_s] = _sw_day
                            v = save_cfg(STORE, CFG_STATE, ag.merged({**CFG_BASE, "swing_live": _new}),
                                         f"Swing mode: {'withdrew' if _on else 'approved'} {sp.SETUPS[_s][0]}",
                                         st.session_state.get("reviewer", "Reviewer"), {"swing_live": _new})
                            st.toast(f"Saved as v{v}", icon="✅")
                            st.rerun()
                else:
                    st.markdown('<div class="sl note">No swing setup has passed the proof, so there is nothing to approve. '
                                'The full NSE study (195 stocks, 3 years) is reproduced by '
                                '<code>tools/stocklab_swing_study.py</code> on the stocklab-swing branch.</div>',
                                unsafe_allow_html=True)
                st.caption(f"Prices: {SW_SRC}. Costs {sp.COST_PCT}% a round trip. Survivorship: today's Nifty 200 list, "
                           "which flatters long setups a little.")


# ============================================================================ Proof cards (both modes)
# Added 26 Dec 2026: honest strategy cards, hedged Nifty weekly option structures,
# a monthly basket and a conflicts check. Research and practice only; see cards.py, options_lab.py, basket.py,
# conflicts.py and validation.py (built with the VectorBT India, Vibe-Trading options and claude-trading-skills skills).
@st.cache_data(ttl=6 * 3600, show_spinner="Options lab: replaying Nifty weekly structures…", max_entries=2)
def options_study_cached(demo, day):
    if demo:
        d_, _ = swing_data_cached(demo, day)
        b_ = d_[sw.BENCH]["Close"].iloc[-420:]
        ch = ol.demo_chain(b_ * (24000.0 / float(b_.iloc[0])))
        src = "demo prices (Black-Scholes chain)"
    else:
        ch = ol.load_chain()
        src = "NSE F&O bhavcopy (Nifty option closes)"
    if ch is None or not len(ch):
        return None, None, "the Nifty option archive could not be read"
    return ol.study(ch), {k: ol.latest(ch, k) for k in ol.KINDS}, src


OF_URL = "https://raw.githubusercontent.com/pawan-maheshwari/ai-shorts/stocklab-orderbook/study/orderflow.json"


@st.cache_data(ttl=3 * 3600, show_spinner=False, max_entries=2)
def orderflow_study_cached(demo, day):
    """The order-flow engine's side-by-side proof (study/orderflow.json on the stocklab-orderbook branch, written by
    stocklab-orderflow-study.yml). Demo: the same study run on the demo bars."""
    if demo:
        data_, idx_ = intraday_history(True, tuple(symbols), day)
        if not data_:
            return None
        bars_ = pd.concat([d_.assign(symbol=s_).rename_axis("ts").reset_index() for s_, d_ in data_.items()])
        res_ = of.compare(bars_, rs.raw_signals(data_, idx_, 0.1), warm=1)
        return dict(rows=json.loads(res_["table"].replace({np.nan: None}).to_json(orient="records")),
                    n_tests=res_["n_tests"], notes={k: v for k, v in res_["notes"].items() if k != "months"})
    try:
        r_ = requests.get(OF_URL, timeout=20)
        return r_.json() if r_.status_code == 200 else None
    except Exception:
        return None


@st.cache_data(ttl=60, show_spinner=False, max_entries=4)
def orderflow_depth_now(minute_key, syms):
    """Live 5-level book for the order-flow picks (one INDstocks quotes call, cached a minute); {} without a token."""
    tok_ = ind_token()
    if not tok_:
        return {}
    try:
        cl_ = ind.Client(tok_)
        codes_ = ind.nse_codes(ind_instruments(f"{now_ist():%Y-%m-%d}"), list(syms))
        q_ = cl_.depth(list(codes_.values()))
        return {s_: of.parse_quote(c_, q_.get(c_)) for s_, c_ in codes_.items()}
    except Exception:
        return {}


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=2)
def basket_data_cached(demo, day):
    """Nifty 200 daily prices for the basket: the NSE bhavcopy copy on the stocklab-swing branch (one file, so the
    intraday view does not wait for 200 Yahoo downloads); demo prices in demo mode."""
    if demo:
        return swing_data_cached(demo, day)
    d_ = smode.nse_daily()
    return (d_, "NSE bhavcopy (split-adjusted)") if d_ else swing_data_cached(demo, day)


@st.cache_data(ttl=6 * 3600, show_spinner="Monthly basket: replaying month-end rebalances…", max_entries=2)
def basket_study_cached(demo, day):
    d_, src = basket_data_cached(demo, day)
    return bk.study(d_), bk.current(d_), src


@st.cache_data(ttl=24 * 3600, show_spinner=False, max_entries=2)
def sectors_cached(demo, day):
    sec = dict(ag.SECTOR)
    if demo:
        return sec
    try:
        r_ = requests.get(f"{ol.DATA_URL}/sectors.csv", timeout=20)
        if r_.status_code == 200:
            s_ = pd.read_csv(io.StringIO(r_.text))
            sec.update(dict(zip(s_.symbol, s_.industry)))
    except Exception:
        pass
    return sec


if _TAB.get("pc") is not None:
    with _TAB["pc"]:
        _pc_day = f"{now_ist():%Y-%m-%d}"
        section("🧾 Proof cards", "every strategy's record after all costs · backtest beside live practice · every loss shown")
        st.markdown('<div class="sl note"><b>How to read a card.</b> The left side is what the strategy did on data it '
                    'was not tuned on; the right side is what it has done since, in practice. Both are after brokerage, '
                    'taxes and slippage. The coloured line is the verdict on the evidence, and no verdict is a go-ahead '
                    'to trade: Stock Lab gives practice signals only.</div>', unsafe_allow_html=True)
        _cards, _pos, _errs = [], [], []
        # this mode's own book
        try:
            if MODE == "swing":
                _cards += cd.swing(SWS, SWJ)
                if SWD is not None and len(SWD.get("picks", [])):
                    _pos += [dict(book="Swing", symbol=s_, side=1) for s_ in SWD["picks"].symbol]
            else:
                _sh = STORE.memory_list("shadow", "v1", days=60)
                _SH = pd.DataFrame([r_["data"] for r_ in _sh if r_.get("data")]) if _sh else pd.DataFrame()
                _cards += cd.intraday(PANEL, _SH)
                for x_ in (st.session_state.get("dash_today") or {}).get("top") or []:
                    _pos.append(dict(book="Intraday", symbol=x_["symbol"], side=x_["side"]))
                if len(_SH) and "status" in _SH:
                    _op = _SH[(_SH.status == "OPEN") & (_SH.day.astype(str) == _pc_day)]
                    _pos += [dict(book="Intraday practice", symbol=s_, side=int(d_)) for s_, d_ in zip(_op.symbol, _op.side)]
        except Exception as e:
            _errs.append(f"{'swing' if MODE == 'swing' else 'intraday'} cards ({type(e).__name__})")
        # options lab
        _ost = _olat = None
        try:
            _ost, _olat, _osrc = options_study_cached(demo, _pc_day)
            if _ost:
                _cards += cd.options(_ost)
            else:
                _errs.append(_osrc)
            if _olat and _olat.get("trend_spread"):
                _pos.append(dict(book="Options lab", symbol="NIFTY", side=_olat["trend_spread"]["side"]))
        except Exception as e:
            _errs.append(f"options lab ({type(e).__name__})")
        # monthly basket
        _bcur = None
        try:
            _bst, _bcur, _bsrc = basket_study_cached(demo, _pc_day)
            _cards += cd.basket(_bst, _bcur)
            if _bcur:
                _pos += [dict(book="Basket", symbol=s_, side=1) for s_ in _bcur["held"]]
        except Exception as e:
            _errs.append(f"basket ({type(e).__name__})")
        # order-flow engine (trade flow + recorded order book), research only
        _ofjs = None
        try:
            _ofjs = orderflow_study_cached(demo, _pc_day)
            if _ofjs:
                _cards += cd.orderflow(_ofjs)
            else:
                _errs.append("order-flow study (not published yet)")
        except Exception as e:
            _errs.append(f"order-flow study ({type(e).__name__})")
        if MODE != "swing":
            try:
                _jl = (STORE.kv_get(smode.JOURNAL_KEY, []) or []) if not demo else []
                if _jl:
                    _sd, _ = basket_data_cached(demo, _pc_day)
                    _J = smode.journal_score(_jl[-80:], _sd)
                    if len(_J):
                        _pos += [dict(book="Swing", symbol=s_, side=1) for s_ in _J[_J.status == "open"].symbol]
            except Exception:
                pass
        _books = ["All"] + sorted({c_["book"] for c_ in _cards})
        _pick = st.segmented_control("Book", _books, default="All", key="pc_book", label_visibility="collapsed")
        _show = [c_ for c_ in _cards if _pick in (None, "All") or c_["book"] == _pick]
        _cnt = {k_: sum(c_["disposition"] == k_ for c_ in _cards) for k_ in vd.DISPOSITIONS}
        kpis([("Strategies", f"{len(_cards)}", f"{len(_books) - 1} books", "Every strategy Stock Lab tests, one card each."),
              ("Ready for review", f"{_cnt['SHADOW_REVIEW_CANDIDATE']}", "paper observation only",
               "Passed the proof gate and every robustness test. Still research only."),
              ("On hold", f"{_cnt['HOLD']}", "not proven", "Positive after costs, but not proven yet."),
              ("Archived", f"{_cnt['ARCHIVE']}", "lose after costs", "Lost money after costs over enough results."),
              ("Not enough data", f"{_cnt['INSUFFICIENT_EVIDENCE']}", "", "Too few unseen results to judge.")])
        DASH["proof"] = dict(n=len(_cards), ready=_cnt["SHADOW_REVIEW_CANDIDATE"], hold=_cnt["HOLD"],
                             archive=_cnt["ARCHIVE"], few=_cnt["INSUFFICIENT_EVIDENCE"])
        if _errs:
            st.caption("Not shown just now: " + "; ".join(_errs) + ".")
        section("⚖️ Conflicts check", "do the books bet against each other or pile onto one bet?")
        _fnd, _sum = cf.check(_pos, sectors_cached(demo, _pc_day))
        DASH["proof"]["conflict"], DASH["proof"]["warn"] = _sum["conflict"], _sum["warn"]
        st.markdown(cf.html_report(_fnd, _sum, names=ax.personal_ok(IS_ADMIN, bool(ADMIN_PIN), AUTH_SET,
                                                                  bool(FRIEND_PIN) and bool(st.session_state.get("friend_ok")))),
                    unsafe_allow_html=True)
        _friend = bool(FRIEND_PIN) and bool(st.session_state.get("friend_ok"))
        _personal = ax.personal_ok(IS_ADMIN, bool(ADMIN_PIN), AUTH_SET, _friend)
        section("Cards", f"{len(_show)} shown")
        st.markdown(cd.html_cards(_show if _personal else [cd.public(c_) for c_ in _show]), unsafe_allow_html=True)
        if _personal:
            # the owner's own internal test: today's picks from each book, each labelled and shown with its test
            # status. Reviewer only (PIN or admin sign-in), never the general view or the public page; no orders.
            section("🧪 Personal-use picks", cd.PERSONAL)
            st.markdown('<div class="sl note"><b>For your own testing only.</b> These are what each book would pick '
                        'at the last close, beside the verdict on its evidence. Nothing here has passed the proof '
                        'gate, nothing is sent to a broker, and only a signed-in reviewer sees this section.</div>',
                        unsafe_allow_html=True)
            _swp = None
            if MODE == "swing" and SWD is not None and len(SWD.get("picks", [])):
                _swp = SWD["picks"]
            _ofp = []
            if MODE != "swing" and st.session_state.get("of_data"):
                try:
                    _ofp = of.today_picks(st.session_state.of_data)
                    _ofd = pd.Timestamp(now_ist()).tz_localize(None).date()
                    _ofp = [x_ for x_ in _ofp if pd.Timestamp(x_["time"]).date() == _ofd or demo]
                    if _ofp and st.session_state.get("of_open") and not demo:
                        _dn = orderflow_depth_now(f"{now_ist():%Y%m%d%H%M}", tuple(sorted({x_["symbol"] for x_ in _ofp})))
                        _ofp = of.today_picks(st.session_state.of_data, _dn)
                        _ofp = [x_ for x_ in _ofp if pd.Timestamp(x_["time"]).date() == _ofd]
                except Exception:
                    _ofp = []
            _pp = cd.personal_picks(_cards, _olat, _bcur,
                                    (st.session_state.get("dash_today") or {}).get("top") if MODE != "swing" else None,
                                    _swp, flow=_ofp)
            st.markdown(cd.html_personal(_pp), unsafe_allow_html=True)
        elif IS_ADMIN:
            st.caption("Personal-use picks show only after a reviewer PIN or admin sign-in is set up, so that no "
                       "general visitor can see them.")
        if FRIEND_PIN and not IS_ADMIN:
            # preview PIN for a friend: unlocks the picks above and nothing else (no admin tabs or settings)
            with st.expander("🔑 Preview PIN" + (" · picks on" if _friend else ""), expanded=False):
                if _friend:
                    if st.button("Lock the preview", key="friend_lock"):
                        st.session_state.friend_ok = False
                        st.rerun()
                else:
                    _fp = st.text_input("Preview PIN", type="password", key="friend_pin")
                    if st.button("Show personal-use picks", key="friend_unlock"):
                        st.session_state.friend_ok = ax.pin_matches(_fp, FRIEND_PIN)
                        st.session_state.friend_bad = not st.session_state.friend_ok
                        st.rerun()
                    if st.session_state.pop("friend_bad", False):
                        st.caption("That PIN did not match.")
        if _olat and _personal and _pick in (None, "All", "Options"):
            section("🧩 Options lab at the last close", "what each structure would be, per lot · " + cd.PERSONAL)
            _oc = st.columns(2)
            for k_i, (k_, L_) in enumerate((k_, v_) for k_, v_ in _olat.items() if v_):
                xs_, ys_ = ol.payoff_curve(L_["legs"], L_["prices"])
                _f = go.Figure(go.Scatter(x=xs_, y=ys_ * ol.LOT, mode="lines", line=dict(color=UP), name="At expiry"))
                _f.add_hline(y=0, line_dash="dot", line_color="#999")
                _f.add_vline(x=L_["S"], line_dash="dash", line_color="#1f5f99")
                _f.update_layout(height=220, margin=dict(l=10, r=10, t=34, b=10), template="plotly_white",
                                 title=dict(text=f'{L_["name"]} · expiry {L_["expiry"]:%d %b}', font=dict(size=13)),
                                 xaxis_title="Nifty at expiry", yaxis_title="₹ per lot", showlegend=False)
                with _oc[k_i % 2]:
                    st.plotly_chart(_f, width="stretch", config={"displayModeBar": False}, key=f"pc_pay_{k_}")
                    st.caption(" · ".join(f'{"Buy" if q_ > 0 else "Sell"} {abs(q_)} {int(K_)} {t_} @ {p_:.1f}'
                                          for (t_, K_, q_), p_ in zip(L_["legs"], L_["prices"]))
                               + f' — most it can lose ₹{L_["worst_rs"]:,.0f}, most it can make ₹{L_["best_rs"]:,.0f}, '
                               f'breakeven {", ".join(f"{b_:,}" for b_ in L_["breakevens"])}.')
        if _ofjs and _pick in (None, "All", "Order flow"):
            _ofn = _ofjs.get("notes") or {}
            with st.expander("🔬 Order-flow engine beside the existing setups", expanded=False):
                st.markdown(
                    '<div class="sl note"><b>What this is.</b> The order-flow engine reads who is pushing: signed '
                    'volume, flow toxicity (VPIN), price impact (Kyle\'s lambda), order-book imbalance across 5 levels, '
                    'order-flow imbalance, the microprice, hidden buyers or sellers and orders pulled before price '
                    'reaches them. Every row below is judged by the same proof gate, on the same unseen months, after '
                    'the same costs, with every row counted when the result is deflated. NSE\'s full order-by-order '
                    'feed is a licensed product (about ₹53 lakh a year), so the book side uses INDstocks\' free '
                    '5-level depth, recorded every 5 seconds from now on.</div>', unsafe_allow_html=True)
                st.caption(f"{_ofn.get('sessions', 0)} sessions · {_ofn.get('flow_signals', 0):,} trade-flow signals · "
                           f"{_ofn.get('depth_days', 0)} recorded order-book days · {_ofjs.get('n_tests', 0)} tests "
                           f"deflated together" + (f" · study run {str(_ofjs['made'])[:16].replace('T', ' ')} UTC"
                                                   if _ofjs.get("made") else ""))
                st.dataframe(cd.orderflow_table(_ofjs), hide_index=True, width="stretch")
        if IS_ADMIN and (_ost or _bcur):
            with st.expander("Every setting tested (admin)", expanded=False):
                if _ost:
                    st.markdown(f"**Options lab** · {_ost['n_trials']} settings · walk-forward desk "
                                f"{len(_ost['desk'])} weeks, {(_ost['desk'].r.mean() if len(_ost['desk']) else float('nan')):+.3f}R a week")
                    st.dataframe(_ost["ladder"].drop(columns=["scorecard"]).round(3), hide_index=True, width="stretch")
                try:
                    st.markdown(f"**Monthly basket** · {_bst['n_trials']} settings")
                    st.dataframe(_bst["ladder"].drop(columns=["scorecard"]).round(4), hide_index=True, width="stretch")
                except Exception:
                    pass
        st.markdown('<div class="sl note">How each idea is built and tested, step by step, with the two-year NSE study: '
                    '<a href="https://aishorts.biz/stock-lab-proof.html" target="_blank" rel="noopener">How Stock Lab tests '
                    'a trading idea</a>.</div>', unsafe_allow_html=True)
        st.caption("Built from agent skills: VectorBT India (costs, robustness), Vibe-Trading (option payoffs, market "
                   "microstructure for the order-flow engine) and claude-trading-skills (verdicts, postmortem), inside "
                   "Stock Lab's own proof gate. Educational tool, "
                   "not investment advice; publishing calls or portfolios to the public needs SEBI registration.")


# ============================================================================ dashboard (simple view's landing tab)
if tab_home is not None and MODE == "swing":
    with tab_home:
        st.markdown(ax.DASH_CSS, unsafe_allow_html=True)

        def _col(v, txt):
            return f'<span style="color:{UP if v > 0 else DOWN if v < 0 else "inherit"}">{txt}</span>' if v is not None else txt
        _tiles = smode.dashboard_tiles(SWD, SWS, SWJ, TAB_LABEL, ax._tile, _col, lambda v: inr(v, 2))
        _tiles.append(ax.gold_tile(DASH.get("gold"), TAB_LABEL, _col))
        _tiles.append(ax.proof_tile(DASH.get("proof"), TAB_LABEL, _col))
        st.markdown(ax.dash_wrap(_tiles, "Your swing desk at a glance"), unsafe_allow_html=True)
        st.caption("Educational tool, not investment advice. Paper trades only. Tap a card, or a tab above, for the "
                   "full detail.")
elif tab_home is not None:
    with tab_home:
        st.markdown(ax.DASH_CSS, unsafe_allow_html=True)
        st.markdown(ax.dashboard_html(st.session_state.get("dash_today"), DASH.get("trades"), DASH.get("agents"),
                                      DASH.get("swing"), DASH.get("gold"), TAB_LABEL, UP, DOWN, DASH.get("proof")),
                    unsafe_allow_html=True)
        st.caption("Educational tool, not investment advice. Paper trades only. Tap a card, or a tab above, for the "
                   "full detail.")

STORE.flush()
_warm_days().add(_BOOT_DAY)
_BOOT.empty()
