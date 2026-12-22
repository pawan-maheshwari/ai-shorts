"""
Stock Lab in a real browser — runs the app on demo data in headless Chrome and checks:
  * layout: on a laptop (1536×864) the page uses the width and the 🏠 Dashboard cards leave no empty slot in a row;
    on a phone (390×844) nothing runs off the side and the cards stack in one column
  * hover notes: the ⓘ note on each 🎯 Agents score card opens next to the ⓘ, inside the screen, on mouse hover
    (laptop 1366×768) and on tap (phone), and closes on a tap elsewhere
Run:  python apps/stock-lab/tests/test_browser.py     (needs the app's requirements + playwright and a Chrome)
Screenshots go to apps/stock-lab/tests/out/ (uploaded by CI).

Why: until Dec 2026 the note hung off the bottom edge of the whole card, so on a laptop it opened off screen and the ⓘ
looked dead. AppTest (test_views.py) can't see that, only a browser can.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(APP_DIR))
OUT = os.path.join(HERE, "out")
AGENTS = ("Coach", "Exit", "Trader")
WAIT = 420_000          # first load runs the demo agents; later loads hit Streamlit's cache

# Where the note opens, read from the browser. The note is a ::after box; for an absolutely placed box Chrome reports
# its used top/left/width/height, measured from its containing block (the nearest positioned ancestor).
MEASURE = """el => {
  const a = getComputedStyle(el, '::after');
  let cb = el.parentElement;
  if (getComputedStyle(el).position !== 'static') cb = el;
  else while (cb && getComputedStyle(cb).position === 'static') cb = cb.parentElement;
  const ref = el.matches('.scard') ? (el.querySelector('.sh2') || el) : el;   // old markup: the card's header
  const r = cb.getBoundingClientRect(), ic = ref.getBoundingClientRect();
  const top = r.top + parseFloat(a.top), left = r.left + parseFloat(a.left);
  return {content: a.content, top, left, width: parseFloat(a.width), height: parseFloat(a.height),
          iconTop: ic.top, iconBottom: ic.bottom, vw: innerWidth, vh: innerHeight};
}"""


def shot(page, name):
    page.screenshot(path=os.path.join(OUT, f"{name}.png"))
    if os.environ.get("SHOTS_IN_LOG"):
        page.screenshot(path=os.path.join(OUT, f"{name}.jpg"), type="jpeg", quality=55)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_app(port):
    """Run the app as Streamlit Cloud does (repo .streamlit/config.toml) with a reviewer PIN set, so visitors get the
    simple view (🏠 Dashboard, 🎯 Agents) like on aishorts.biz."""
    run = tempfile.mkdtemp(prefix="stocklab-run-")
    os.makedirs(os.path.join(run, ".streamlit"))
    cfg = os.path.join(REPO, ".streamlit", "config.toml")
    if os.path.exists(cfg):
        shutil.copy(cfg, os.path.join(run, ".streamlit", "config.toml"))
    with open(os.path.join(run, ".streamlit", "secrets.toml"), "w") as f:
        f.write('ADMIN_PIN = "browser-test-pin"\n')
    env = dict(os.environ, STOCKLAB_DEMO="1")
    cmd = [sys.executable, "-m", "streamlit", "run", os.path.join(APP_DIR, "app.py"), "--server.headless", "true",
           "--server.port", str(port), "--browser.gatherUsageStats", "false"]
    log = open(os.path.join(OUT, "streamlit.log"), "w")
    proc = subprocess.Popen(cmd, cwd=run, env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return proc
        except OSError:
            time.sleep(1)
    proc.kill()
    raise SystemExit("Streamlit did not start")


def launch(pw):
    try:
        return pw.chromium.launch(channel="chrome")       # the runner's Chrome
    except Exception:
        return pw.chromium.launch()                        # playwright's own Chromium


def open_agents(page, url=None):
    if url:
        page.goto(url, wait_until="domcontentloaded")
    tab = page.locator('[role="tab"]', has_text="Agents").first
    tab.wait_for(timeout=WAIT)
    tab.click()
    page.locator(".scard").first.wait_for(timeout=WAIT)


# Rows of dashboard cards: each row should reach the grid's right edge (no empty slot).
DASH = """() => {
  const g = document.querySelector('.dash'); if (!g) return null;
  const gr = g.getBoundingClientRect();
  const rows = {};
  for (const t of g.querySelectorAll(':scope > .tile')) {
    const r = t.getBoundingClientRect(); const k = Math.round(r.top);
    rows[k] = Math.max(rows[k] || 0, r.right);
  }
  const main = document.querySelector('[data-testid=stMainBlockContainer]').getBoundingClientRect();
  return {gridRight: gr.right, rows: Object.values(rows), n: g.querySelectorAll(':scope > .tile').length,
          mainWidth: main.width, vw: innerWidth, scrollW: document.documentElement.scrollWidth};
}"""


def check_layout(page, who, fails, laptop):
    page.locator(".dash .tile").first.wait_for(timeout=WAIT)
    page.wait_for_timeout(500)
    d = page.evaluate(DASH)
    shot(page, f"{who}-dashboard")
    if not d:
        fails.append(f"{who}: no dashboard")
        return
    gaps = [round(d["gridRight"] - r) for r in d["rows"] if d["gridRight"] - r > 3]
    if gaps:
        fails.append(f"{who}: a dashboard row leaves {gaps[0]}px empty on the right")
    if laptop and d["mainWidth"] < 0.85 * d["vw"]:
        fails.append(f"{who}: the page uses {d['mainWidth']:.0f}px of a {d['vw']}px screen")
    if not laptop and len(d["rows"]) != d["n"]:
        fails.append(f"{who}: dashboard cards are not one per row")
    if d["scrollW"] > d["vw"] + 1:
        fails.append(f"{who}: the page is {d['scrollW']}px wide on a {d['vw']}px screen")
    print(f"{who}: page {d['mainWidth']:.0f}px of {d['vw']}px · {d['n']} cards in {len(d['rows'])} rows", flush=True)


def icon_for(page, name):
    """The element that carries the card's note: the ⓘ button, or (old markup) the card itself."""
    card = page.locator(".scard", has=page.locator(f"b:text-is('{name}')")).first
    icon = card.locator(".tipi")
    return (icon.first if icon.count() else card), card


def check_box(m, who, fails, near=True):
    if not m["content"] or m["content"] == "none":
        fails.append(f"{who}: no note opened")
        return
    if f"{who.split()[-1]}:" not in m["content"]:
        fails.append(f"{who}: the note is not this agent's ({m['content'][:60]}…)")
    gap = m["top"] - m["iconBottom"]
    if near and not (-4 <= gap <= 60):
        fails.append(f"{who}: the note opens {gap:.0f}px below the ⓘ (should be right under it)")
    if m["top"] < 0 or m["top"] + m["height"] > m["vh"] + 1:
        fails.append(f"{who}: the note runs off the screen (top {m['top']:.0f}, bottom {m['top'] + m['height']:.0f}, "
                     f"screen {m['vh']})")
    if m["left"] < 0 or m["left"] + m["width"] > m["vw"] + 1:
        fails.append(f"{who}: the note runs off the side (left {m['left']:.0f}, right {m['left'] + m['width']:.0f}, "
                     f"screen {m['vw']})")


def phase(name, page, fails, fn):
    """Run one check; on an error keep a screenshot and the page text so CI shows what the browser saw."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        fails.append(f"{name}: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
        try:
            page.screenshot(path=os.path.join(OUT, f"error-{name}.png"), full_page=True)
            print(f"--- page text ({name}) ---\n" + page.inner_text("body")[:1500], flush=True)
        except Exception:  # noqa: BLE001
            pass


def hover_cards(page, fails):
    for name in AGENTS:
        el, card = icon_for(page, name)
        if el.count() == 0:
            fails.append(f"desktop {name}: no score card")
            continue
        if card.get_attribute("data-tip") is not None:
            fails.append(f"desktop {name}: the note is on the whole card, not on the ⓘ")
        # put the ⓘ near the top of the screen, as when reading the cards
        el.evaluate("e => { e.scrollIntoView({block: 'start'}); window.scrollBy(0, -120);"
                    " document.querySelector('[data-testid=stMain]')?.scrollBy?.(0, -120); }")
        head = card.locator(".sh2").first
        (head if el is card else el).hover()
        page.wait_for_timeout(250)
        m = el.evaluate(MEASURE)
        shot(page, f"desktop-{name.lower()}")
        check_box(m, f"desktop {name}", fails)
        print(f"desktop {name}: note top {m['top']:.0f} (ⓘ bottom {m['iconBottom']:.0f}), "
              f"height {m['height']:.0f}, screen {m['vh']}", flush=True)


def tap_card(page, fails):
    el, card = icon_for(page, "Exit")
    el.evaluate("e => e.scrollIntoView({block: 'center'})")
    page.wait_for_timeout(200)
    el.tap()
    page.wait_for_timeout(250)
    m = el.evaluate(MEASURE)
    shot(page, "phone-exit")
    check_box(m, "phone Exit", fails)
    page.locator(".scard .role").first.tap()          # plain text on the Coach card
    page.wait_for_timeout(250)
    m2 = el.evaluate(MEASURE)
    if m2["content"] not in ("none", "normal", ""):
        fails.append("phone Exit: the note stays open after a tap elsewhere")
    print(f"phone Exit: note top {m['top']:.0f} (ⓘ bottom {m['iconBottom']:.0f}), "
          f"left {m['left']:.0f}–{m['left'] + m['width']:.0f} of {m['vw']}", flush=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    port = free_port()
    proc = start_app(port)
    url = f"http://127.0.0.1:{port}/?demo=1"
    fails = []
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            # ---- laptop layout (1536 = a 1920 screen at 125% scaling)
            page = browser.new_page(viewport={"width": 1536, "height": 864})
            page.goto(url, wait_until="domcontentloaded")
            phase("laptop-layout", page, fails, lambda: check_layout(page, "laptop", fails, True))
            page.close()
            # ---- desktop: hover
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            phase("desktop-hover", page, fails, lambda: (open_agents(page, url), hover_cards(page, fails)))
            page.close()
            # ---- phone: layout, then tap opens the note and a tap elsewhere closes it
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                      device_scale_factor=2)
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded")
            phase("phone-layout", page, fails, lambda: check_layout(page, "phone", fails, False))
            phase("phone-tap", page, fails, lambda: (open_agents(page), tap_card(page, fails)))
            ctx.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    if os.environ.get("SHOTS_IN_LOG"):
        import base64
        for f in sorted(os.listdir(OUT)):
            if f.endswith(".jpg"):
                print(f"SHOT {f} " + base64.b64encode(open(os.path.join(OUT, f), "rb").read()).decode(), flush=True)
    if fails:
        print("FAIL\n  " + "\n  ".join(fails))
        sys.exit(1)
    print("OK: layout fills the laptop width with no empty dashboard slots, fits the phone; agent score notes open "
          "next to the ⓘ, on screen, on hover (desktop) and tap (phone)")


if __name__ == "__main__":
    main()
