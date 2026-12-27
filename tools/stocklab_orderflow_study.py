"""
Order-flow engine study — puts the order-flow signals through Stock Lab's proof gate, side by side with the existing
setups, on the same unseen months and after the same costs. Research only; never trades.

Rows (all deflated together, so trying many ideas is paid for):
  existing        each Stock Lab intraday setup as it is (first variant, stops ≥ 0.8%, 2R target), unseen months
  flow            the bar-level trade-flow signals (absorption reversal, intent divergence, calm flow momentum)
  existing+flow   each existing setup kept only when one flow reading agrees with it, rule chosen walk-forward
  depth           the order-book signals (book pressure, hidden buyer/seller, liquidity vacuum) on the days the depth
                  recorder has captured; thresholds were fixed before any recorded day, so every day is unseen

Inputs: the stocklab-study export (bars.csv.gz = a year of INDstocks 5-minute bars, raw_signals.csv.gz = every
existing setup's signals) and, if given, the recorder's minute files (stocklab-orderbook branch, minute/*.csv.gz).

Usage: python tools/stocklab_orderflow_study.py STUDY_DIR [ORDERBOOK_DIR] [OUT_DIR]
Writes OUT_DIR/orderflow.md, orderflow.csv (the table), orderflow_trades.csv.gz and orderflow.json (for the app).
"""
import glob
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "apps", "stock-lab"))

import orderflow as of  # noqa: E402


def load_depth(ob_dir):
    """{(day, symbol): 5-minute book bars} from the recorder's minute files."""
    out = {}
    if not ob_dir:
        return out
    files = sorted(glob.glob(os.path.join(ob_dir, "minute", "*.csv.gz")))
    if not files:
        return out
    m = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    if not len(m):
        return out
    m["minute"] = pd.to_datetime(m.minute)
    m = m.sort_values(["symbol", "minute"]).drop_duplicates(["symbol", "minute"], keep="last")
    for (sym, d), g in m.groupby(["symbol", m.minute.dt.date]):
        B = of.to_5min(g)
        if len(B) >= 6:
            out[(str(d), sym)] = B
    return out


def main():
    study = sys.argv[1]
    ob_dir = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] not in ("", "-") else None
    out_dir = sys.argv[3] if len(sys.argv) > 3 else "orderflow-study"
    os.makedirs(out_dir, exist_ok=True)
    bars = pd.read_csv(os.path.join(study, "bars.csv.gz"))
    raw = pd.read_csv(os.path.join(study, "raw_signals.csv.gz"))
    depth5 = load_depth(ob_dir)
    res = of.compare(bars, raw, depth5)
    T, N = res["table"], res["notes"]
    passed = T[T.status == "live"]
    T.to_csv(os.path.join(out_dir, "orderflow.csv"), index=False)
    if len(res["trades"]):
        res["trades"].to_csv(os.path.join(out_dir, "orderflow_trades.csv.gz"), index=False)
    fmt = T.assign(net=T.net.astype(float).round(3), gross=T.gross.astype(float).round(3),
                   cost=T.cost.astype(float).round(3), dsr=T.dsr.astype(float).round(2))
    lines = ["# Order-flow engine — side by side with the existing setups", "",
             f"{N['sessions']} sessions, {N['signals']:,} existing signals, {N['flow_signals']:,} flow signals, "
             f"{N['depth_days']} recorded depth days. Unseen months from {N['oos_from']}. Costs {N['cost_pct']:g}% a "
             f"round trip, {N['rr']:g}R target, stops ≥ {of.MIN_STOP_PCT:g}%. {res['n_tests']} tests deflated together. "
             f"Flow readings used as filters: {', '.join(N['features'])}.", "",
             fmt[["kind", "name", "n", "net", "gross", "cost", "dsr", "status"]].to_string(index=False), "",
             f"Passed the proof: {len(passed)} of {len(T)}."
             + ("" if not len(passed) else " " + ", ".join(passed.name)), ""]
    txt = "\n".join(lines)
    print(txt)
    open(os.path.join(out_dir, "orderflow.md"), "w").write(txt + "\n")
    js = dict(made=datetime.now(timezone.utc).isoformat(timespec="seconds"), n_tests=res["n_tests"],
              notes={k: v for k, v in N.items() if k != "months"},
              rows=json.loads(T.replace({np.nan: None}).to_json(orient="records")))
    # each row's trade-by-trade record (for the card curves), last 400 trades
    if len(res["trades"]):
        tr = res["trades"]
        js["curves"] = {f"{k}:{c}": [round(float(x), 4) for x in g.sort_values("day").net.values[-400:]]
                        for (k, c), g in tr.groupby(["kind", "code"])}
        js["first_day"] = {f"{k}:{c}": str(g.day.min()) for (k, c), g in tr.groupby(["kind", "code"])}
    json.dump(js, open(os.path.join(out_dir, "orderflow.json"), "w"), indent=1)
    print(json.dumps(dict(passed=int(len(passed)), tests=res["n_tests"], depth_days=N["depth_days"])))


if __name__ == "__main__":
    main()
