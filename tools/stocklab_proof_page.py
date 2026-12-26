"""
Build stock-lab-proof.html — the interactive "how Stock Lab tests an idea" page — from the study's explainer.json
(tools/stocklab_returns_study.py) and tools/stocklab_proof_template.html. Stock names of the practice basket and
anything else that could read as a pick are left out of the public page.

  python tools/stocklab_proof_page.py [returns-study/explainer.json] [stock-lab-proof.html]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main(src="returns-study/explainer.json", out=os.path.join(HERE, "..", "stock-lab-proof.html")):
    d = json.load(open(src))
    cur = d["basket"].get("current") or {}
    d["basket"]["current"] = dict(held=["·"] * len(cur.get("held") or []), as_of=cur.get("as_of"))
    d["cards"] = [c for c in d.get("cards", []) if c.get("key") == "o_condor"]
    for c in d["cards"]:
        c.pop("extra", None)
        c.pop("losers", None)
    data = json.dumps(d, separators=(",", ":")).replace("</", "<\\/")
    tpl = open(os.path.join(HERE, "stocklab_proof_template.html"), encoding="utf-8").read()
    assert tpl.count("__DATA__") == 1
    open(out, "w", encoding="utf-8").write(tpl.replace("__DATA__", data))
    print(f"wrote {out} ({os.path.getsize(out) // 1024} KB)")


if __name__ == "__main__":
    main(*sys.argv[1:])
