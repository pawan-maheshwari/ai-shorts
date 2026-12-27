# AIShorts — Claude working guide

Static AI-news site on GitHub Pages → **aishorts.biz** (CNAME), refreshed daily by
GitHub Actions bots, plus a Python Streamlit app (Stock Lab). No front-end build step.
Owner: Pawan Maheshwari (planetAI LLP).

## Token rules (read first)
- Huge files: `AI_Odyssey_BookSigning_AnimatedCover.html` 4.4 MB and `ai-odyssey.html`
  4.0 MB (base64 media) — never open unless the task is about them, and then only via
  `tools/claude/peek.sh`. `index.html` is 360 KB / 5.3k lines — use anchors, not full reads.
- Find code via `docs/CODEMAP.md`. Ignore `index_bac*.html`, `index_280626.html`
  (blocked in `.claude/settings.json`) and media (`*.mp4`, `*.mp3`, `assets/`).
- **Data is JSON, rendering is HTML.** To change content, edit the generator in `tools/`,
  not the generated JSON. To change look, edit the page; you rarely need both.

## Architecture
- `index.html` front page fetches data files with cache-busting `?v=`:
  `editions/latest.json`, `daily-wire.json`, `predictions.json`, `events.json`,
  `courses.json`, `briefs/index.json`. Contact form → formsubmit.co.
- Generators (Node ESM, no deps unless noted) in `tools/`, each run by one workflow:

| Workflow (cron UTC) | Script | Writes |
|---|---|---|
| `daily-news.yaml` 02:00 | `tools/build-edition.mjs` | `editions/*.json`, `feed.xml`, `headlines.json`, `bulletin.json/.mp3` |
| `daily-news.yaml` (same job) | `tools/agent-files.mjs` | agent-readable layer: `editions/YYYY-MM-DD.html` + `.txt` (static page / Markdown per edition, answer-first summary, JSON-LD), `editions/index.html`, `llms.txt`, `llms-full.txt`, `sitemap.xml` (page list = `PAGES` in the script; add new public pages there, not in sitemap.xml) |
| `daily-news.yaml` (same job, after the edition) | `tools/cartoon.mjs` | `cartoon/YYYY-MM-DD.svg` + `.jpg` picture version (runner's headless Chrome + ImageMagick; `cartoon-ci.yml` checks both) + `cartoon/latest.json`: one-panel cartoon on the lead story, drawn in code by the kit in `tools/cartoon-art.mjs` (hand-inked lines, hatching, colour wash, lettering font `cartoon/font/` OFL embedded; Ada the analyst, Bolt the robot, the Boss; 5 scenes); bubble line from Claude (`ANTHROPIC_API_KEY`), else `BRIEF_*` model, else theme lines. Front-page pop-over `#toonPop` + `#toonScrim` (opens only once the JPEG, else the SVG, has loaded; top right → middle, 10 s with countdown, click scrim/×/Esc closes, once a day, `#cartoon` re-shows) |
| `daily-news.yaml` (same job) | `tools/static-front.mjs`, `tools/digest.mjs` | static top 5 + lead + answer-first `TODAY` line in `index.html`; Loops campaign "AIShorts Daily · DATE" to userGroup AIShorts (secret `LOOPS_API_KEY`, var `DIGEST_AUTOSEND=1` to send) |
| `daily-wire.yml` 02:30 | `tools/daily-wire.mjs` | `daily-wire.json` (strip art in `daily-wire/`) |
| `local-desk.yml` 00:40 | `tools/local-desk.mjs` | `events.json`, `courses.json`, `tools/geo-cities.json` |
| `ai-prediction.yml` 18:00 | `tools/predict.mjs` | `predictions.json`, `predictions-history.json` |
| `weekly-brief.yml` Sat 06:20 | `tools/weekly-brief.mjs` | `briefs/` |
| Policy Desk — Claude scheduled task (not Actions), every 2 h | `tools/policy-watch.mjs` (fed raw Digital Policy Alert answers) | `policy-watch.json` (incl. `africa` section via `--africa`; editorial layer hand-edited in `tools/africa-radar-notes.json`), `ops/policy-changelog.json` (internal, noindex) |
| `stocklab-*.yml` | `tools/stocklab_*.py` | keep-alive / inspection / market-hours watch (09:05–15:35 IST) / study export → `stocklab-study` branch |
| `stocklab-premarket.yml` 02:50 (08:20 IST, back-ups 08:40/09:00) | `tools/stocklab_premarket.py` | 08:30 IST pre-market brief → Supabase kv `premarket_log` (read by 🌅 Pre-market tab and the 09:30 desk) |
| `stocklab-postmarket.yml` 10:15 (15:45 IST, back-ups 16:15/17:10) | `tools/stocklab_postmarket.py` | post-market debrief → Supabase kv `postmarket_log` (🌇 Post-market tab; lessons feed the next 08:30 brief) |

| `stocklab-market-hours.yml` job `orderbook` (same windows) | `tools/stocklab_orderbook_record.py` | INDstocks 5-level depth every 5 s → raw snapshots (artifact, 90 days) + minute rows → `stocklab-orderbook` branch `minute/` (`tools/stocklab_orderbook_publish.sh`) |
| `stocklab-orderflow-study.yml` 13:30 (19:00 IST) | `tools/stocklab_orderflow_study.py` | order-flow proof beside the existing setups → `stocklab-orderbook` branch `study/orderflow.json` (read by 🧾 Proof cards) |
| `stocklab-health.yml` (started by a Claude scheduled task ~16:40 IST) | `tools/stocklab_health.py` | checks brief / cycle / debrief / loop ran today → kv `health_log` (🩺 line in the app); fails = email |

- **GitHub schedules in this repo start 7–13 h late.** Time-critical Stock Lab jobs (market hours, pre-market,
  post-market, health) are started on time by Claude scheduled tasks via `workflow_dispatch`; the crons are back-ups,
  so every script must exit cleanly when it starts outside its window.
- **Bots commit daily → always `git pull --rebase` before pushing**, and never hand-edit
  the files in the "Writes" column (the next run overwrites them).
- `policy-watch.html` = AI Policy Watch (iOS-style, reads `policy-watch.json`; per-section filters remembered in localStorage `aishorts-policy-filters`; Print sheet = this section or all, `@media print`); front-page bell `#pwBell` + `#pwPop` near `</body>` in `index.html`; internal log at `ops/policy-changelog.html`. `africa-radar.html` = sector-lens Africa Radar (reads `policy-watch.json` → `africa`; keep notes reader-neutral, no employer/client references). `policy-guide.html` = public Read Me with role recipes.
- Other pages: `ai-anchor.html` / `news-anchor.html` (video anchor, `anchor-*.mp4`),
  `stock-lab.html` (front for the Streamlit app), `vitalmetrics.html`, `ai-library.html`
  (a diverged copy also lives in AI-University — ask before syncing), `about/contact/privacy/standards`.
- `apps/stock-lab/` — Streamlit app (`app.py` UI 2.8k lines, `agents.py`, `cheetah_engine.py`,
  `research.py`, `store.py`, `learning.py`, `morning.py`, `desk.py`, `premarket.py`, `postmarket.py`, `models.py`).
  `loop.py` = learning loop (proposal → history gate → shadow trading on unseen sessions → human approval →
  audit/revert offer), state in Supabase kv `learning_loop`, run once a day from the 🎯 Agent scores page.
  `exitpick.py` = Exit agent's per-trade exit model: boosted trees predict each exit policy's R gain over the single
  `exit_policy` from the Coach's 23 inputs, walk-forward (earlier days only); `agents.exit_model` tests it and it is
  used live (setting `exit_per_trade`, default on) only while it beats the single exit on unseen days, in both halves.
  `carbon.py` = carbon meter: CodeCarbon per agent run (`@cb.track` under `@st.cache_data`, `cb.run(...)`) plus a
  token-based estimate for remote LLM calls (GREEN-LLM Index coefficients) → live 🌱 Carbon Index strip + section in
  🎯 Agent scores; daily totals in Supabase kv `carbon_log` (app + pre/post-market jobs).
  `gold.py` = 🪙 Gold tab: city rate (GoodReturns city page), IBJA benchmark (India API), browser location → nearest
  city in `CITIES` (matched locally, never stored), next-day 22K prediction with skforecast (Ridge on daily moves,
  one-step backtest vs naive, hit = within ±0.5%), live predictions in Supabase kv `gold_pred_log`, jeweller offers
  from Google News RSS (+ Firecrawl search when `FIRECRAWL_API_KEY` is set).
  `access.py` = who sees what: general users land on 🏠 Dashboard (one card per tab, `ax.dashboard_html`, filled at the
  end of app.py from `DASH` / `ss.dash_today`; a card's `data-goto` is clicked through to its tab by the page script in
  `_TOP_JS`), then ⚡ Today, 📒 Trade log, 🎯 Agents, 📈 Swing picks, 🪙 Gold;
  the admin all 11 (`TABS`). Admin = Google sign-in with an admin email (`st.login`, `[auth]` in Secrets; emails kept
  only as SHA-256, `ADMIN_EMAILS` secret overrides) or the reviewer PIN (Settings → 🔐 Admin); `IS_ADMIN` in app.py.
  Admin-only tabs are wrapped in `if tab_x is not None:` so they are never built for others; the headless cycle runs as
  admin. Hover notes: `ax.tip()` (`data-tip`), `ax.trade_table_html` / `ax.trials_table_html` (row notes), CSS `TIP_CSS`.
  `tests/test_views.py` (CI) renders the app as a general user and as admin, in both trading modes.
  **Intraday / Swing switch** (`st.segmented_control` key `mode`, kept as `?mode=swing`; `MODE` in app.py):
  Intraday = the app as before. Swing = tabs `ax.TABS_SWING` (📈 Swing desk, 📒 Swing trades, 🎯 Swing agents, 🪙 Gold,
  admin 🔭 Swing lab + 🗂 Audit log); the intraday tabs i/t/g/s still run inside a hidden container
  (`st-key-sl_hidden_intraday`) so intraday behaviour never changes, admin-only intraday tabs are skipped.
  `swing_proof.py` = swing setups (pullback, breakout, RSI-2, 52-week high, 55-day trend, momentum top 10, results
  drift, delivery surge) × exit/filter variants, next-open fills, gap-through stops, delivery costs 0.35%, quarterly
  walk-forward → `research.proof` ladder. `swing_mode.py` = Nifty 200 list, swing agents (Scanner, Proof, Market,
  Risk: size/8 positions/6% heat/3% gap, Sentinel: results due from NSE board meetings, Exit), desk, practice journal
  (Supabase kv `swing_journal`), approvals (`swing_live` setting; kill switch = `rs.kill_check`). Data: Yahoo daily,
  NSE bhavcopy fallback + results dates from the `stocklab-swing` branch (`stocklab-swing-data.yml`,
  `tools/stocklab_swing_archive.py`); full study `tools/stocklab_swing_study.py` (22 Dec 2026: nothing passed).
  **🧾 Proof cards** (tab `pc`, both modes, every visitor; added 26 Dec 2026; built with the
  VectorBT India, Vibe-Trading options and claude-trading-skills skills): `validation.py` (India cost model, robustness
  scorecard, auditor verdicts INVALID/INSUFFICIENT_EVIDENCE/ARCHIVE/HOLD/SHADOW_REVIEW_CANDIDATE — never a go-ahead,
  signal postmortem), `cards.py` (one card per strategy: backtest on unseen data beside live practice, every loser),
  `options_lab.py` (Nifty weekly condor / iron fly / trend spread / trend fly × wing × entry = 24 settings, held to
  expiry, R = net ₹ ÷ worst case per lot of 65; data `options.csv.gz` on the `stocklab-research` branch from
  `stocklab-options-data.yml` + `tools/stocklab_options_archive.py`; demo = Black-Scholes chain), `basket.py`
  (monthly Nifty 200 strength / strength + steady basket, 18 settings, own gate: 36 months), `conflicts.py` (opposite
  / repeated / crowded-industry bets across books; `sectors.csv` on `stocklab-research`). Full study
  `tools/stocklab_proof_study.py` → `proof-study/`; public explainer `stock-lab-proof.html` is generated by
  `tools/stocklab_proof_page.py` from `tools/stocklab_proof_template.html` (re-run both after a data refresh; never
  hand-edit the page). 26 Dec 2026 result: condor closest (+0.05R a week, likely real 12%), nothing passed.
  **Order-flow engine** (27 Dec 2026, Vibe-Trading market-microstructure skill + own methods): `orderflow.py` —
  INDstocks quote parsing (5 levels, string numbers), per-snapshot features (imbalance L1/5-level, multi-level OFI,
  microprice tilt, Lee-Ready signed volume, absorption, pulled depth), minute rows → 5-minute book bars; bar-level
  trade flow on OHLCV (bulk volume classification, VPIN, Kyle's lambda, CLV); signal families `BAR_FAMILIES`
  (absorb / diverge / flowmo) and `DEPTH_FAMILIES` (book / iceberg / vacuum); flow filters on existing setups chosen
  walk-forward; `compare()` = side-by-side `rs.proof` with every row deflated together. NSE's own order-by-order feed
  is licensed (≈ ₹53 lakh/yr live), so depth history starts from the recorder. Cards in 🧾 Proof cards (book
  "Order flow", `cd.orderflow`), table in its expander, practice picks (`of.today_picks`) in Personal-use picks only.
  27 Dec 2026 year study: 0 of 34 rows passed (calm flow momentum +0.04R before costs vs 0.13R costs).
  Theme in `.streamlit/config.toml`. Secrets via `st.secrets`/env (`_secret()` in app.py).
- Brand: white paper `#ffffff`/`#f7f7f5`, ink `#121212`, serif type. Editorial tone,
  corrections logged in `corrections.json`, standards in `standards.html`.

## Recipes
- **New data-driven section** → new `tools/x.mjs` that writes `x.json`, a workflow copying
  the shape of `local-desk.yml`, and a render block in `index.html` that
  `fetch('x.json?v='+…)` like the existing ones (grep `fetch('events.json`).
- **Stock Lab feature** → locate with `peek.sh apps/stock-lab/app.py -f NAME`; verify with
  `python3 -m py_compile apps/stock-lab/*.py` and `python3 apps/stock-lab/tests/test_regressions.py`.
- **Stock Lab bug** → add a failing test to `apps/stock-lab/tests/test_regressions.py` first, then fix;
  `stocklab-ci.yml` runs it plus a demo cycle on every push touching Stock Lab.
- **Verify pages** → `python3 tools/claude/check_html.py index.html`; JS tools →
  `node --check tools/x.mjs`.
- After structural changes → `python3 tools/claude/codemap.py`.

Slash commands: `/feature <ask>`, `/fix <symptom>`.
