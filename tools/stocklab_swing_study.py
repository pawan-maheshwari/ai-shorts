"""
Swing study: put Stock Lab's swing setups through the same proof ladder as the intraday desk.

Reads the folder the "Stock Lab swing data (research)" workflow publishes to the stocklab-swing branch
(daily.csv.gz, nifty.csv, results.csv) and writes swing-study.md plus swing-oos.csv next to it.

  python tools/stocklab_swing_study.py PATH_TO_SWING_FOLDER

Research only. Educational, not investment advice.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import cheetah_engine as ce  # noqa: E402
import swing_proof as sp  # noqa: E402


def load(folder):
    daily = pd.read_csv(os.path.join(folder, "daily.csv.gz" if os.path.exists(os.path.join(folder, "daily.csv.gz"))
                                     else "daily.csv"))
    nifty = pd.read_csv(os.path.join(folder, "nifty.csv"))
    rp = os.path.join(folder, "results.csv")
    results = pd.read_csv(rp) if os.path.exists(rp) and os.path.getsize(rp) > 40 else None
    daily = daily[daily.date.isin(set(nifty.date))]      # NSE republishes the last file on holidays: sessions only
    return sp.adjust(daily), sp.nifty_frame(nifty), results


def fmt(df, cols):
    return df[cols].to_string(index=False, float_format=lambda x: f"{x:+.3f}")


def main(folder):
    data, mkt, results = load(folder)
    out = [f"# Swing study — {len(data)} stocks, NSE bhavcopy (split/bonus adjusted), costs {sp.COST_PCT}% a round trip",
           ""]
    runs = [("Nifty 200", data, sp.COST_PCT), ("Nifty 200, double costs", data, 2 * sp.COST_PCT),
            ("Stock Lab watchlist (35)", {k: v for k, v in data.items() if k in set(ce.WATCHLIST)}, sp.COST_PCT)]
    keep = None
    for name, d, cost in runs:
        S = sp.study(d, mkt, results, cost_pct=cost)
        if keep is None:
            keep = S
        ses = S["sessions"]
        out += [f"## {name}", f"sessions {ses[0].date()} → {ses[-1].date()} ({len(ses)}), signals from session "
                f"{sp.WARMUP}, unseen quarters from {S['oos_from'].date() if S['oos_from'] is not None else '—'}, "
                f"{S['n_trials']} variants compared", "",
                "### Walk-forward (unseen quarters)", "```",
                fmt(S["ladder"], ["name", "n", "net", "gross", "cost", "win", "dsr", "days", "status"]), "```", ""]
        why = S["ladder"][S["ladder"].why != ""][["name", "why"]]
        out += [f"- {r.name}: {r.why}" for r in why.itertuples()] + [""]
        out += ["### Existing swing agent, its own settings, every tested session", "```",
                fmt(S["default"], ["name", "n", "net", "gross", "cost", "win", "dsr", "days", "status"]), "```", ""]
        ov = sp.overlays(S["oos"])
        if len(ov):
            out += ["### Vetoes on the unseen trades", "```", ov.to_string(index=False, float_format=lambda x: f"{x:+.3f}"),
                    "```", ""]
        yr = sp.by_year(S["oos"])
        if len(yr):
            out += ["### By year (unseen trades, R after costs)", "```",
                    yr.to_string(index=False, float_format=lambda x: f"{x:+.3f}"), "```", ""]
        pk = S["picks"]
        if len(pk):
            last = pk.sort_values("quarter").groupby("setup").tail(1)
            out += ["### Latest walk-forward choice per setup", "```",
                    last[["setup", "quarter", "variant", "train_n", "train_lcb"]].to_string(index=False), "```", ""]
    keep["oos"].to_csv(os.path.join(folder, "swing-oos.csv"), index=False)
    open(os.path.join(folder, "swing-study.md"), "w").write("\n".join(out) + "\n")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "swing"))
