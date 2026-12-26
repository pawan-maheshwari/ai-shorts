"""
Stock Lab validation kit — the checks every strategy card, option structure and basket goes through (Dec 2026).

Built from three agent skills Pawan chose (26 Dec 2026), on top of Stock Lab's own proof gate (research.proof):
  * marketcalls/vectorbt-backtesting-skills — Indian market cost model (STT, exchange, GST, SEBI, stamp duty,
    brokerage per order) and the robustness scorecard: Monte Carlo trade shuffle, parameter neighbours, entry delay,
    period stability, costs doubled.
  * tradermonty/claude-trading-skills — trading-strategy-auditor dispositions (INVALID / INSUFFICIENT_EVIDENCE /
    ARCHIVE / HOLD / SHADOW_REVIEW_CANDIDATE, never an authorisation to trade) and signal-postmortem outcome classes.
  * HKUDS/Vibe-Trading — multi-leg option payoff at expiry (used by options_lab).

Pure functions on numbers: no Streamlit, no network, so tests/test_regressions.py can check them offline.
"""
import math

import numpy as np
import pandas as pd

# ------------------------------------------------------------------------------------------- Indian market costs
# Rates from the VectorBT India skill (indian-market-costs rule). Option STT is set to the higher of the 2024 and
# 2026 rates on purpose (conservative); every proof also runs at 2× costs, so a small rate change cannot flip a pass.
BROKERAGE = 20.0               # ₹ per executed order
STT_OPT_SELL = 0.0015          # on the premium of options sold
STT_OPT_EXERCISE = 0.00125     # on the intrinsic value of a long option that expires in the money (cash-settled)
EXCH_OPT = 0.0003553           # exchange transaction charge on option premium turnover
STAMP_OPT_BUY = 0.00003        # stamp duty on option premium bought
SEBI_FEE = 0.000001            # SEBI turnover fee
GST = 0.18                     # on brokerage + exchange charges
DELIVERY_SIDE = 0.00111        # delivery equity, statutory charges per side (STT 0.1% each side + the rest)
SLIP_EQ = 0.0005               # 0.05% slippage per equity fill
SLIP_OPT_PTS = 0.5             # index points of slippage per option leg fill


def option_costs(buy_value, sell_value, n_orders, exercised_intrinsic=0.0):
    """₹ charges for one option trade: premium bought / sold (₹), orders placed, intrinsic value (₹) of long legs
    that expired in the money. Brokerage is per order; cash-settled expiry places no order."""
    buy_value, sell_value = float(buy_value), float(sell_value)
    turnover = buy_value + sell_value
    brokerage = BROKERAGE * int(n_orders)
    exch = EXCH_OPT * turnover
    return (brokerage + STT_OPT_SELL * sell_value + STT_OPT_EXERCISE * float(exercised_intrinsic) + exch
            + GST * (brokerage + exch) + SEBI_FEE * turnover + STAMP_OPT_BUY * buy_value)


def delivery_costs(turnover, n_orders):
    """₹ charges plus slippage for delivery equity: turnover (₹, buys + sells) and orders placed."""
    return float(turnover) * (DELIVERY_SIDE + SLIP_EQ) + BROKERAGE * int(n_orders)


# ------------------------------------------------------------------------------------------- record statistics
def max_drawdown(r):
    """Largest fall from a running high of the cumulative sum of `r` (same units as r, ≥ 0)."""
    r = np.asarray(r, float)
    if not len(r):
        return 0.0
    cum = np.concatenate([[0.0], np.cumsum(r)])
    return float(np.max(np.maximum.accumulate(cum) - cum))


def record(r, cost=None):
    """Summary of a record of per-trade results r (after costs) and, if given, the cost paid on each trade."""
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    n = len(r)
    if not n:
        return dict(n=0)
    out = dict(n=n, mean=float(r.mean()), total=float(r.sum()), win=float((r > 0).mean()), worst=float(r.min()),
               best=float(r.max()), maxdd=max_drawdown(r), sd=float(r.std(ddof=1)) if n > 1 else 0.0)
    if cost is not None:
        c = np.asarray(cost, float)[: n]
        out["cost"] = float(np.nanmean(c)) if len(c) else 0.0
        out["gross"] = out["mean"] + out["cost"]
    return out


# ------------------------------------------------------------------------------------------- robustness tests
def monte_carlo(r, n_sim=1000, seed=42):
    """Trade-order shuffle (VectorBT robustness rule 1) plus a bootstrap of the trades themselves, because a pure
    shuffle never changes the total. Returns the 5th percentile of the total and the worst-5% drawdown."""
    r = np.asarray(r, float)
    if len(r) < 5:
        return dict(p5_total=float("nan"), dd95=float("nan"))
    rng = np.random.default_rng(seed)
    tot, dds = [], []
    for _ in range(n_sim):
        x = rng.choice(r, len(r), replace=True)
        tot.append(x.sum())
        dds.append(max_drawdown(rng.permutation(r)))
    return dict(p5_total=float(np.percentile(tot, 5)), dd95=float(np.percentile(dds, 95)))


def period_stability(r, when, freq="Q"):
    """Share of calendar periods (quarters by default) whose results add up to more than zero, and how many."""
    if not len(r):
        return dict(share=float("nan"), periods=0)
    s = pd.Series(np.asarray(r, float), index=pd.to_datetime(pd.Series(when)).values)
    g = s.groupby(s.index.to_period(freq)).sum()
    return dict(share=float((g > 0).mean()), periods=int(len(g)))


def scorecard(r, when, neighbours=None, delayed=None, cost=None, min_n=20):
    """VectorBT robustness scorecard, adapted. Each line: (test, passed True/False/None for "not run", detail).
    r       per-trade results after costs, in time order; when = their dates
    neighbours  mean results of the neighbouring parameter settings (wider/narrower, earlier/later)
    delayed per-trade results when every entry is taken one session later
    cost    per-trade cost, for the costs-doubled test"""
    r = np.asarray(r, float)
    lines = []
    if len(r) < min_n:
        return [("Enough results to test", False, f"{len(r)} results, needs {min_n}")]
    mc = monte_carlo(r)
    lines.append(("Monte Carlo: worst 5% of reshuffled records still positive", mc["p5_total"] > 0,
                  f"5th percentile total {mc['p5_total']:+.1f}, worst-5% drawdown {mc['dd95']:.1f}"))
    if cost is not None:
        c = np.asarray(cost, float)[: len(r)]
        twice = r - c
        lines.append(("Still positive with costs doubled", twice.mean() > 0, f"{twice.mean():+.3f} a trade"))
    if neighbours is not None and len(neighbours):
        nb = np.asarray(neighbours, float)
        share = float((nb > 0).mean())
        lines.append(("Neighbouring settings also positive (≥ 80%)", share >= 0.8,
                      f"{(nb > 0).sum()} of {len(nb)} positive"))
    if delayed is not None:
        d = np.asarray(delayed, float)
        d = d[np.isfinite(d)]
        lines.append(("Entering one session late still positive", bool(len(d)) and d.mean() > 0,
                      f"{d.mean():+.3f} a trade over {len(d)}" if len(d) else "no delayed trades"))
    ps = period_stability(r, when)
    lines.append(("Most quarters positive (≥ 70%)", ps["share"] >= 0.7,
                  f"{ps['share'] * 100:.0f}% of {ps['periods']} quarters"))
    return [(t, None if ok is None else bool(ok), d) for t, ok, d in lines]


# ------------------------------------------------------------------------------------------- auditor disposition
DISPOSITIONS = {
    "INVALID_BACKTEST": "Invalid test",
    "INSUFFICIENT_EVIDENCE": "Not enough evidence",
    "ARCHIVE": "Archived — loses after costs",
    "HOLD": "On hold — not proven",
    "SHADOW_REVIEW_CANDIDATE": "Ready for your review (paper only)",
}


def disposition(n, min_n, mean, proof_status, robust_lines, leak_free=True):
    """trading-strategy-auditor's one research disposition, first match wins. Never an authorisation to trade."""
    if not leak_free:
        return "INVALID_BACKTEST", "the test could see prices it would not have had at the time"
    if n < min_n:
        return "INSUFFICIENT_EVIDENCE", f"{n} unseen results, needs {min_n} before it can be judged"
    if mean <= 0:
        return "ARCHIVE", "it loses money after costs over enough results; kept for the record"
    fails = [t for t, ok, _ in robust_lines if ok is False]
    if proof_status != "live" or fails:
        why = []
        if proof_status != "live":
            why.append("fails the proof gate")
        if fails:
            why.append(f"fails {len(fails)} robustness test{'s' if len(fails) > 1 else ''}")
        return "HOLD", " and ".join(why)
    return "SHADOW_REVIEW_CANDIDATE", "passes the proof and every robustness test; paper observation only"


# ------------------------------------------------------------------------------------------- signal postmortem
def postmortem(r, flat=0.05, gap=1.2):
    """signal-postmortem outcome classes on closed practice trades (R units): right call, wrong call, no move, and
    losses bigger than the planned 1R (a gap through the stop or slippage)."""
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    return dict(right=int((r > flat).sum()), wrong=int((r < -flat).sum()), flat=int((np.abs(r) <= flat).sum()),
                gap=int((r < -gap).sum()))


def sharpe(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return float("nan")
    sd = x.std(ddof=1)
    return float(x.mean() / sd) if sd > 0 else 0.0


def fmt_signed(v, unit="", dp=2):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "—"
    return f"{v:+.{dp}f}{unit}"
