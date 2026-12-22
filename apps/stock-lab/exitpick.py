"""Per-trade exit choice for the Exit agent.

Until Dec 2026 the Exit agent used one exit policy (fixed, breakeven, trail, partial, time-stop) for every trade.
This module learns which policy suits each trade from what was known when the signal fired (the same 23 inputs
the Coach's models use, see models.FEATURES).

How it works (a meta-labelling set-up: the signal engine proposes the trade, a second model decides how to manage it):
  * For every policy other than the current single exit, a small gradient-boosted tree model predicts how many R
    that policy adds or loses against the single exit on this trade.
  * A trade gets another policy only when the predicted gain is at least MARGIN R; otherwise it keeps the single exit.
  * Walk-forward only: a model that chooses exits on day d was trained on trades from earlier days. Every exit is
    closed by 15:15 the same day, so a trade's result is always known before the next day starts (no overlap to
    purge beyond the day boundary).

The choice is only used live when, on days the model had not seen, it beat the single exit (see agents.exit_model).
"""
import warnings

import numpy as np

import models as ml

MIN_TRAIN = 60      # trades needed before a model is trained
MARGIN = 0.02       # R per trade a switch must be predicted to gain (same bar as agents.CHOICE_MIN_R)


def _regressor():
    from sklearn.ensemble import HistGradientBoostingRegressor
    # same shape as the Coach's boosted trees: shallow, slow learning, big leaves — small samples overfit easily
    return HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=80, min_samples_leaf=20,
                                         l2_regularization=1.0, random_state=0)


class ExitPicker:
    """policies: list of policy names; default: the single exit it falls back to (must be in policies)."""

    def __init__(self, policies, default, margin=MARGIN):
        self.policies = list(policies)
        self.default = default
        self.d0 = self.policies.index(default)
        self.margin = float(margin)
        self.ok, self.n = False, 0
        self.models, self.avg_gain = {}, {}

    def fit(self, X, R):
        """X: feature matrix (models.matrix); R: result of every policy on each trade, columns in `policies` order."""
        X, R = np.asarray(X, float), np.asarray(R, float)
        keep = np.isfinite(R).all(axis=1)
        X, R = X[keep], R[keep]
        self.n = len(R)
        if self.n < MIN_TRAIN or np.isnan(X).all():
            return self
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.med = np.where(np.isnan(X).all(axis=0), 0.0, np.nanmedian(X, axis=0))
            Xi = np.where(np.isnan(X), self.med, X)
            for j, p in enumerate(self.policies):
                if j == self.d0:
                    continue
                d = R[:, j] - R[:, self.d0]
                self.avg_gain[p] = float(d.mean())
                if np.ptp(d) < 1e-9:          # the policy never differs from the single exit: nothing to learn
                    continue
                self.models[p] = _regressor().fit(Xi, d)
        self.ok = True
        return self

    def gains(self, X):
        """Predicted R gained over the single exit, one column per policy (the single exit's column is 0)."""
        X = np.asarray(X, float)
        G = np.zeros((len(X), len(self.policies)))
        if not self.ok:
            return G
        Xi = np.where(np.isnan(X), self.med, X)
        for j, p in enumerate(self.policies):
            if p in self.models:
                G[:, j] = self.models[p].predict(Xi)
            elif j != self.d0:
                G[:, j] = self.avg_gain.get(p, 0.0)
        return G

    def choose(self, X):
        """Policy for each row: the best predicted gain if it clears the margin, else the single exit."""
        G = self.gains(X)
        best = G.argmax(axis=1)
        take = G[np.arange(len(G)), best] >= self.margin
        return [self.policies[b] if t else self.default for b, t in zip(best, take)], G.max(axis=1)

    def pick(self, x):
        """One live signal (a model_features dict) → (policy, predicted gain in R over the single exit)."""
        if not self.ok or not isinstance(x, dict):
            return self.default, 0.0
        ch, g = self.choose(ml.matrix([x]))
        return ch[0], float(g[0]) if ch[0] != self.default else 0.0


def walk_forward(X, R, days, policies, default, warmup=10, step=None, margin=MARGIN):
    """Out-of-sample choices. Days after the first `warmup` are scored in blocks of `step` days by a picker
    trained only on trades from earlier days. Returns (choice per row, None where no model was trained yet)."""
    X, R, days = np.asarray(X, float), np.asarray(R, float), np.asarray(days)
    uniq = sorted(set(days.tolist()))
    out = np.full(len(days), None, dtype=object)
    if len(uniq) <= warmup:
        return out
    step = step or max(1, -(-(len(uniq) - warmup) // 20))      # ~20 refits whatever the history length
    for s in range(warmup, len(uniq), step):
        block = uniq[s:s + step]
        tr = days < block[0]
        pk = ExitPicker(policies, default, margin).fit(X[tr], R[tr])
        if not pk.ok:
            continue
        te = np.isin(days, block)
        out[te] = pk.choose(X[te])[0]
    return out
