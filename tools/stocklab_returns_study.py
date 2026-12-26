"""
Full study of the Returns Wealth ideas for Stock Lab (26 Dec 2026): options lab and monthly basket on real NSE
data, with every setting, the robustness scorecard and the walk-forward desk. Research only.

Inputs (local files, or fetched from the data branches when not given):
  options.csv.gz   stocklab-research branch (tools/stocklab_options_archive.py)
  daily.csv.gz, nifty.csv   stocklab-swing branch (tools/stocklab_swing_archive.py)
Writes ./returns-study/: study.md (readable summary), study.json (numbers for the explainer page),
options_trades.csv, basket_months.csv.

  python tools/stocklab_returns_study.py [DATA_DIR]
"""
import io
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import basket as bk  # noqa: E402
import cards as cd  # noqa: E402
import options_lab as ol  # noqa: E402
import swing as sw  # noqa: E402
import swing_proof as sp  # noqa: E402

OUT = "returns-study"
SWING = "https://raw.githubusercontent.com/pawan-maheshwari/ai-shorts/stocklab-swing"


def _read(dirn, name, url):
    p = os.path.join(dirn, name) if dirn else None
    if p and os.path.exists(p):
        return open(p, "rb").read()
    import requests
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    return r.content


def _clean(x):
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else round(float(x), 5)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (pd.Timestamp, np.datetime64)):
        return str(pd.Timestamp(x).date())
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


def main(dirn=None):
    os.makedirs(OUT, exist_ok=True)
    chain = pd.read_csv(io.BytesIO(_read(dirn, "options.csv.gz", f"{ol.DATA_URL}/options.csv.gz")), compression="gzip",
                        parse_dates=["date", "expiry"])
    daily = pd.read_csv(io.BytesIO(_read(dirn, "daily.csv.gz", f"{SWING}/daily.csv.gz")), compression="gzip")
    nifty = pd.read_csv(io.BytesIO(_read(dirn, "nifty.csv", f"{SWING}/nifty.csv")))
    daily = daily[daily.date.isin(set(nifty.date))]
    data = sp.adjust(daily)
    data[sw.BENCH] = sp.nifty_frame(nifty)

    O = ol.study(chain)
    B = bk.study(data)
    cur = bk.current(data)
    lat = {k: ol.latest(chain, k) for k in ol.KINDS}
    O["trades"].to_csv(f"{OUT}/options_trades.csv", index=False)
    B["months"].to_csv(f"{OUT}/basket_months.csv", index=False)

    def lad_rows(lad):
        return [dict({k: v for k, v in r.items() if k != "scorecard"},
                     scorecard=[dict(test=t, ok=ok, detail=d) for t, ok, d in r["scorecard"]]) for r in lad.to_dict("records")]
    desk_o = O["desk"]
    desk_b = B["desk"]
    res = dict(
        made=str(pd.Timestamp.now().date()),
        options=dict(first=O["first"], last=O["last"], n_trials=O["n_trials"], skipped=O["skipped"], lot=ol.LOT,
                     ladder=lad_rows(O["ladder"]),
                     desk=dict(n=len(desk_o), mean=desk_o.r.mean() if len(desk_o) else None,
                               total=desk_o.r.sum() if len(desk_o) else None,
                               picked=desk_o.variant.value_counts().to_dict() if len(desk_o) else {},
                               curve=list(np.cumsum(desk_o.r.values)) if len(desk_o) else []),
                     latest={k: (dict(v, legs=[list(x) for x in v["legs"]]) if v else None) for k, v in lat.items()},
                     payoff={k: dict(zip(("x", "y"), [list(a) for a in ol.payoff_curve(v["legs"], v["prices"], n=81)]))
                             for k, v in lat.items() if v}),
        basket=dict(first=B["first"], last=B["last"], n_trials=B["n_trials"], ladder=lad_rows(B["ladder"]),
                    desk=dict(n=len(desk_b), mean=desk_b.excess.mean() if len(desk_b) else None,
                              cum=float(np.prod(1 + desk_b.net) - 1) if len(desk_b) else None,
                              cum_bench=float(np.prod(1 + desk_b.bench) - 1) if len(desk_b) else None),
                    current=cur),
        cards=[{k: v for k, v in c.items()} for c in cd.options(O) + cd.basket(B, cur)],
    )
    # compact series for the explainer page (stock-lab-proof.html, built by tools/stocklab_proof_page.py)
    T = O["trades"]
    dec_o = O["ladder"][O["ladder"].default]
    ex = dict(made=res["made"], options=dict(first=O["first"], last=O["last"], n_trades=len(T), n_trials=O["n_trials"],
                                             days=int(chain.date.nunique()), expiries=int(chain.expiry.nunique()), lot=ol.LOT,
                                             grid=[dict(kind=r["kind"], name=r["name"], w=r["w"], entry=r["entry"],
                                                        mean=r["mean"], dsr=r["dsr"], n=r["n"], disp=r["disposition"])
                                                   for r in O["ladder"].to_dict("records")],
                                             declared={}, desk=dict(d=[str(x.date()) for x in desk_o.day] if len(desk_o) else [],
                                                                    r=list(desk_o.r.round(4)) if len(desk_o) else []),
                                             latest=res["options"]["latest"], payoff=res["options"]["payoff"]),
              basket=dict(first=B["first"], last=B["last"], n_trials=B["n_trials"],
                          grid=[dict(kind=r["kind"], name=r["name"], top=r["top"], look=r["look"], mean=r["mean"],
                                     beat=r["beat"], cum=r["cum"], cum_bench=r["cum_bench"], n=r["n"], disp=r["disposition"])
                                for r in B["ladder"].to_dict("records")], current=cur),
              cards=res["cards"])
    for r in dec_o.to_dict("records"):
        g = T[T.variant == r["variant"]].sort_values("day")
        ex["options"]["declared"][r["kind"]] = dict(name=r["name"], variant=r["variant"], d=[str(x.date()) for x in g.day],
                                                     r=list(g.r.round(4)), cost=list(g.cost_r.round(4)), disp=r["disposition"],
                                                     why=r["disp_why"], status=r["status"], dsr=r["dsr"], mean=r["mean"],
                                                     n=r["n"], win=r["win"], maxdd=r["maxdd"], net_rs=r["net_rs"],
                                                     risk_rs=r["risk_rs"], scorecard=[list(x) for x in r["scorecard"]])
    M = B["months"]
    dv = bk.vkey(**bk.DEFAULT)
    g = M[M.variant == dv].sort_values("month")
    rb = B["ladder"][B["ladder"].default].iloc[0]
    ex["basket"]["declared"] = dict(variant=dv, m=[str(x.date()) for x in g.month], net=list(g.net.round(5)),
                                    bench=list(g.bench.round(5)), cost=list(g.cost.round(5)), disp=rb.disposition,
                                    why=rb.disp_why, scorecard=[list(x) for x in rb.scorecard], n=int(rb.n))
    ex["basket"]["desk"] = dict(m=[str(x.date()) for x in desk_b.month], net=list(desk_b.net.round(5)),
                                bench=list(desk_b.bench.round(5)), chosen=list(desk_b.chosen)) if len(desk_b) else {}
    json.dump(_clean(ex), open(f"{OUT}/explainer.json", "w"), default=str)
    json.dump(_clean(res), open(f"{OUT}/study.json", "w"), indent=1, default=str)

    L = O["ladder"]
    md = [f"# Returns Wealth ideas — study of {pd.Timestamp.now():%d %b %Y}", "",
          f"## Options lab: Nifty weekly structures, {O['first']:%d %b %Y} – {O['last']:%d %b %Y}",
          f"{len(O['trades'])} trades over {O['n_trials']} settings; skipped {O['skipped']}. R = net ₹ after all "
          f"charges ÷ most the trade could lose, per lot of {ol.LOT}.", "",
          "| setting | trades | avg R | won | worst fall R | costs R | likely real | ladder | verdict |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in L.itertuples():
        md.append(f"| {r.variant}{' (declared)' if r.default else ''} | {r.n} | {r.mean:+.3f} | {r.win * 100:.0f}% | "
                  f"{r.maxdd:.1f} | {r.cost:.3f} | {r.dsr * 100:.0f}% | {r.status} | {r.disposition} |")
    md += ["", f"Walk-forward desk: {len(desk_o)} weeks, {desk_o.r.mean() if len(desk_o) else float('nan'):+.3f}R a week, "
           f"total {desk_o.r.sum() if len(desk_o) else 0:+.1f}R.", ""]
    for r in L[L.default].itertuples():
        md.append(f"**{r.name}** (declared setting) — {r.disposition}: {r.disp_why}")
        for t, ok, d in r.scorecard:
            md.append(f"- {'PASS' if ok else 'FAIL' if ok is False else '—'} {t}: {d}")
        md.append("")
    LB = B["ladder"]
    md += [f"## Monthly basket, {B['first']:%b %Y} – {B['last']:%b %Y}", "",
           "| setting | months | avg excess / month | beat Nifty | basket | Nifty | turnover | likely real | verdict |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in LB.itertuples():
        md.append(f"| {r.variant}{' (declared)' if r.default else ''} | {r.n} | {r.mean * 100:+.2f}% | {r.beat * 100:.0f}% | "
                  f"{r.cum * 100:+.1f}% | {r.cum_bench * 100:+.1f}% | {r.turnover * 100:.0f}% | "
                  f"{(r.dsr * 100 if r.dsr == r.dsr else float('nan')):.0f}% | {r.disposition} |")
    if len(desk_b):
        md += ["", f"Walk-forward basket: {len(desk_b)} months, {desk_b.excess.mean() * 100:+.2f}% a month vs Nifty, "
               f"basket {(np.prod(1 + desk_b.net) - 1) * 100:+.1f}% vs Nifty {(np.prod(1 + desk_b.bench) - 1) * 100:+.1f}%."]
    r = LB[LB.default].iloc[0]
    md += ["", f"**Declared basket** — {r.disposition}: {r.disp_why}"]
    for t, ok, d in r.scorecard:
        md.append(f"- {'PASS' if ok else 'FAIL' if ok is False else '—'} {t}: {d}")
    if cur:
        md += ["", f"Practice basket since {cur['as_of']:%d %b %Y}: {', '.join(cur['held'])}"]
    open(f"{OUT}/study.md", "w").write("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
