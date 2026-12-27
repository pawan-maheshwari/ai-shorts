"""
Stock Lab views — runs the whole app on demo data (offline, no network secrets) as a general user and as the admin.
Run:  python apps/stock-lab/tests/test_views.py      (needs the packages in apps/stock-lab/requirements.txt)

Checks that a general user gets only the simple tabs, that admin-only parts are not sent at all, that the hover notes
are on the page, and that the reviewer PIN opens the full view.
"""
import os
import sys

from streamlit.testing.v1 import AppTest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
APP = os.path.join(HERE, "..", "app.py")
PIN = "test-pin-2468"
FRIEND = "test-friend-1357"

import access as ax  # noqa: E402
import cards as cd  # noqa: E402


def _texts(at):
    out = []
    for kind in ("markdown", "caption", "info", "warning"):
        out += [str(getattr(e, "value", "") or "") for e in getattr(at, kind, [])]
    return "\n".join(out)


def main():
    fails = []
    at = AppTest.from_file(APP, default_timeout=900)
    at.query_params["demo"] = "1"
    at.secrets["ADMIN_PIN"] = PIN
    at.secrets["FRIEND_PIN"] = FRIEND
    at.run()
    if at.exception:
        fails.append("general user: " + " | ".join(str(e.message)[:300] for e in at.exception))
    tabs = [t.label for t in at.tabs]
    want = [lab for _, lab in ax.visible_tabs(False)]
    if tabs != want:
        fails.append(f"general user tabs {tabs} != {want}")
    exp = [e.label for e in at.expander]
    for hidden in ("Fine-tune", "Settings history", "Sentinel", "Shadow book", "Full table"):
        if any(hidden in x for x in exp):
            fails.append(f"general user sees the admin-only '{hidden}' expander")
    if not any(x.startswith("🔐 Admin") for x in exp):
        fails.append("no Admin section in the sidebar")
    txt = _texts(at)
    if "data-tip=" not in txt:
        fails.append("no hover notes on the page")
    if txt.count('class="tipi"') < 3 or 'class="scard" data-tip' in txt:
        fails.append("agent score cards have no ⓘ note buttons")
    n_cards = txt.count('class="tile"')
    if n_cards != 6 or "data-goto=" not in txt:
        fails.append(f"dashboard has {n_cards} cards, expected 6")
    if "Review & approve" in txt or "Model lab" in txt:
        fails.append("general user sees the reviewer's sections")
    print(f"general user: {len(tabs)} tabs · {txt.count('data-tip=')} hover notes", flush=True)
    if cd.PERSONAL in txt or "Personal-use picks" in txt:
        fails.append("general user sees personal-use picks")
    if 'data-book="Order flow"' not in txt or not any("Order-flow engine" in x for x in exp):
        fails.append("the order-flow engine's cards or side-by-side table are missing from Proof cards")
    if '<span class="pc-book">Order flow</span><b>' in txt:
        fails.append("general user sees order-flow picks")

    # friend preview PIN: picks on, still the general tabs
    at.text_input(key="friend_pin").input("wrong")
    at.button(key="friend_unlock").click()
    at.run()
    if cd.PERSONAL in _texts(at):
        fails.append("a wrong preview PIN showed the picks")
    at.text_input(key="friend_pin").input(FRIEND)
    at.button(key="friend_unlock").click()
    at.run()
    if at.exception:
        fails.append("friend: " + " | ".join(str(e.message)[:300] for e in at.exception))
    if "Personal-use picks" not in _texts(at):
        fails.append("the preview PIN did not show the personal-use picks")
    if [t.label for t in at.tabs] != want:
        fails.append("the preview PIN changed the tabs")
    at.button(key="friend_lock").click()
    at.run()
    if "Personal-use picks" in _texts(at):
        fails.append("locking the preview left the picks on")
    print("friend preview: ok", flush=True)

    # wrong PIN keeps the simple view
    at.text_input(key="pin_sidebar").input("wrong")
    at.button(key="unlock_sidebar").click()
    at.run()
    if len(at.tabs) != len(want):
        fails.append("a wrong PIN opened the full view")
    # right PIN opens every tab
    at.text_input(key="pin_sidebar").input(PIN)
    at.button(key="unlock_sidebar").click()
    at.run()
    if at.exception:
        fails.append("admin: " + " | ".join(str(e.message)[:300] for e in at.exception))
    tabs = [t.label for t in at.tabs]
    want_a = [lab for _, lab in ax.visible_tabs(True)]
    if tabs != want_a:
        fails.append(f"admin tabs {tabs} != {want_a}")
    if "Personal-use picks" not in _texts(at):
        fails.append("admin does not see the personal-use picks")
    if '<span class="pc-book">Order flow</span><b>' not in _texts(at):
        fails.append("admin does not see the order-flow practice picks")
    print(f"admin: {len(tabs)} tabs", flush=True)

    # Swing mode (the switch at the top, kept in the address as ?mode=swing): its own tabs, intraday tabs hidden
    sw_at = AppTest.from_file(APP, default_timeout=900)
    sw_at.query_params["demo"] = "1"
    sw_at.query_params["mode"] = "swing"
    sw_at.secrets["ADMIN_PIN"] = PIN
    sw_at.run()
    if sw_at.exception:
        fails.append("swing, general user: " + " | ".join(str(e.message)[:300] for e in sw_at.exception))
    tabs = [t.label for t in sw_at.tabs]
    want_s = [lab for _, lab in ax.visible_tabs(False, "swing")]
    if tabs != want_s:
        fails.append(f"swing general user tabs {tabs} != {want_s}")
    txt = _texts(sw_at)
    n_sw = txt.count('class="tile"')
    if n_sw != 5:
        fails.append(f"swing dashboard has {n_sw} cards, expected 5")
    if "Swing desk" not in txt or "Scanner" not in txt:
        fails.append("swing tabs did not render their content")
    sw_at.text_input(key="pin_sidebar").input(PIN)
    sw_at.button(key="unlock_sidebar").click()
    sw_at.run()
    if sw_at.exception:
        fails.append("swing, admin: " + " | ".join(str(e.message)[:300] for e in sw_at.exception))
    tabs = [t.label for t in sw_at.tabs]
    want_sa = [lab for _, lab in ax.visible_tabs(True, "swing")]
    if tabs != want_sa:
        fails.append(f"swing admin tabs {tabs} != {want_sa}")
    print(f"swing: {len(want_s)} tabs (general) · {len(tabs)} tabs (admin)", flush=True)

    for f in fails:
        print("FAIL ", f)
    print(f"{len(fails)} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
