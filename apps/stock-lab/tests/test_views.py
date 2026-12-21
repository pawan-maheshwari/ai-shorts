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

import access as ax  # noqa: E402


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
    n_cards = txt.count('class="tile"')
    if n_cards != 5 or "data-goto=" not in txt:
        fails.append(f"dashboard has {n_cards} cards, expected 5")
    if "Review & approve" in txt or "Model lab" in txt:
        fails.append("general user sees the reviewer's sections")
    print(f"general user: {len(tabs)} tabs · {txt.count('data-tip=')} hover notes", flush=True)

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
    print(f"admin: {len(tabs)} tabs", flush=True)

    for f in fails:
        print("FAIL ", f)
    print(f"{len(fails)} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
