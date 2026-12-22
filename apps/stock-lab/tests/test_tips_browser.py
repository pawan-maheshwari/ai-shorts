"""
Stock Lab hover notes in a real browser — runs the app on demo data, opens 🎯 Agents in headless Chrome and checks that
the ⓘ note on each agent score card opens next to the ⓘ, inside the screen:
  * desktop (1366×768): on mouse hover
  * phone (390×844, touch): on tap, and closes on a tap elsewhere
Run:  python apps/stock-lab/tests/test_tips_browser.py     (needs the app's requirements + playwright and a Chrome)
Screenshots go to apps/stock-lab/tests/out/ (uploaded by CI).

Why: until Dec 2026 the note hung off the bottom edge of the whole card, so on a laptop it opened off screen and the ⓘ
looked dead. AppTest (test_views.py) can't see that, only a browser can.
"""
import os
import socket
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
OUT = os.path.join(HERE, "out")
AGENTS = ("Coach", "Exit", "Trader")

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


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_app(port):
    env = dict(os.environ, STOCKLAB_DEMO="1")
    cmd = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", str(port),
           "--browser.gatherUsageStats", "false"]
    proc = subprocess.Popen(cmd, cwd=APP_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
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


def open_agents(page, url):
    page.goto(url, wait_until="domcontentloaded")
    tab = page.get_by_role("tab", name="🎯 Agents")
    tab.wait_for(timeout=900_000)
    tab.click()
    page.locator(".scard").first.wait_for(timeout=900_000)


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


def main():
    os.makedirs(OUT, exist_ok=True)
    port = free_port()
    proc = start_app(port)
    url = f"http://127.0.0.1:{port}/?demo=1"
    fails = []
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            # ---- desktop: hover
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            open_agents(page, url)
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
                page.screenshot(path=os.path.join(OUT, f"desktop-{name.lower()}.png"))
                check_box(m, f"desktop {name}", fails)
                print(f"desktop {name}: note top {m['top']:.0f} (ⓘ bottom {m['iconBottom']:.0f}), "
                      f"height {m['height']:.0f}, screen {m['vh']}", flush=True)
            page.close()

            # ---- phone: tap opens, tap elsewhere closes
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                      device_scale_factor=2)
            page = ctx.new_page()
            open_agents(page, url)
            el, card = icon_for(page, "Exit")
            el.evaluate("e => e.scrollIntoView({block: 'center'})")
            page.wait_for_timeout(200)
            el.tap()
            page.wait_for_timeout(250)
            m = el.evaluate(MEASURE)
            page.screenshot(path=os.path.join(OUT, "phone-exit.png"))
            check_box(m, "phone Exit", fails)
            page.get_by_role("tab", name="🎯 Agents").tap()
            page.wait_for_timeout(250)
            m2 = el.evaluate(MEASURE)
            if m2["content"] not in ("none", "normal", ""):
                fails.append("phone Exit: the note stays open after a tap elsewhere")
            print(f"phone Exit: note top {m['top']:.0f} (ⓘ bottom {m['iconBottom']:.0f}), "
                  f"left {m['left']:.0f}–{m['left'] + m['width']:.0f} of {m['vw']}", flush=True)
            ctx.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    if fails:
        print("FAIL\n  " + "\n  ".join(fails))
        sys.exit(1)
    print("OK: agent score notes open next to the ⓘ, on screen, on hover (desktop) and tap (phone)")


if __name__ == "__main__":
    main()
