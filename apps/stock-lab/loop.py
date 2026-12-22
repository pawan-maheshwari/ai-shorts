"""
Learning loop — how Stock Lab's agents mature without changing anything a human hasn't approved.

Every proposal (from agents.proposals, the Reviewer, Scout, the panel, cost) becomes a TRIAL that moves through:

  1. Gate        Replay the change on the stored history and split the days: earlier two-thirds vs the last third.
                 It must beat the current settings by a margin in BOTH parts — a change that only helped the part it
                 was found on is retired ("only fitted the past").
  2. Shadow      From the next completed session on, the change is paper-traded alongside the live settings on days
                 it has never seen (walk-forward: each day judged by agents trained only on earlier days).
  3. Ready       After SHADOW_MIN_DAYS sessions, if it beat the live settings per day with paired z >= Z_READY, it
                 waits for a human to approve. Otherwise it is retired after SHADOW_MAX_DAYS (or early if clearly worse).
  4. Audit       Every new settings version — from the loop or approved by hand — is checked against the version it
                 replaced on the days since the switch. If the old one would clearly have done better, a revert is
                 offered (again for a human to approve). Otherwise the version is confirmed after AUDIT_DAYS.

Pure functions: the app passes scorecards in and stores the returned state under kv 'learning_loop'.
Performance is measured as system R per session (sum of size-weighted R of that day's trades), which stays
comparable when a change alters which trades are taken.
"""
import json
import math

import numpy as np
import pandas as pd

MARGIN = 0.02            # R per session a challenger must add (in each period) to count as better, not noise
GATE_SPLIT = 2 / 3
GATE_MIN_DAYS = 6        # sessions needed in the later third for the gate to mean anything
SHADOW_MIN_DAYS = 10
SHADOW_MAX_DAYS = 20
Z_READY = 1.0
AUDIT_DAYS = 10
MAX_SHADOWS = 3
COOLDOWN_DAYS = 14       # a retired change is not re-tried for this long
CURVE = "With agents (active config)"


# ----------------------------------------------------------------------------- measurement
def daily_r(sc):
    """System R per session from a scorecard's equity curve (per trade = diff of the cumulative curve)."""
    if not sc or sc.get("curves") is None or not len(sc["curves"]):
        return pd.Series(dtype=float)
    c = sc["curves"].sort_values("ts")
    per = c[CURVE].diff()
    per.iloc[0] = c[CURVE].iloc[0]
    day = pd.to_datetime(c.ts).dt.strftime("%Y-%m-%d") if not isinstance(c.ts.iloc[0], str) else c.ts.str[:10]
    return per.groupby(day.values).sum().sort_index()


def _paired_z(d):
    d = np.asarray(d, float)
    if len(d) < 2 or d.std(ddof=1) == 0:
        return 0.0
    return float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d))))


def num(v, default=np.nan):
    """A stored stat as a float. Saved state turns NaN into null (store._jsonable, 18 Dec 2026), so a value read back
    can be None; round() and format specs reject None and crashed the Agent scores page on 20 Dec 2026."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


STAGES = {"waiting": "Waiting for enough history", "queued": "Waiting for a shadow slot", "shadow": "Shadow trading",
          "retired": "Retired"}


def trial_rows(trials):
    """Rows for the 'Loop details' table, safe for stats saved as null or missing."""
    rows = []
    for t in trials:
        s = t.get("stats") or {}
        rows.append({"Idea": t.get("title", ""), "Stage": STAGES.get(t.get("status"), t.get("status", "")),
                     "History check": (t.get("gate") or {}).get("reason", ""),
                     "Unseen sessions": int(num(s.get("days"), 0)),
                     "R/session · live": round(num(s.get("champ")), 3),
                     "R/session · idea": round(num(s.get("chall")), 3),
                     "z": round(num(s.get("z")), 1)})
    return rows


def versus(champ, chall, days=None):
    """Compare two daily-R series on the same sessions (a session with no trades counts as 0R for that side)."""
    idx = sorted(set(champ.index) | set(chall.index))
    if days is not None:
        idx = [d for d in idx if d in set(days)]
    a = champ.reindex(idx).fillna(0.0)
    b = chall.reindex(idx).fillna(0.0)
    d = b - a
    # no shared sessions yet (a shadow trial on the day it starts) -> 0.0, never NaN: NaN is not valid JSON, so the
    # state could not be saved and the loop re-ran the same pass forever (stalled from 4 Dec 2026)
    return dict(days=len(idx), champ=float(a.mean()) if len(idx) else 0.0,
                chall=float(b.mean()) if len(idx) else 0.0, diff=float(d.mean()) if len(idx) else 0.0,
                z=_paired_z(d), champ_total=float(a.sum()), chall_total=float(b.sum()))


def covers_from(sc):
    """First session a scorecard's history covers (traded or not), 'YYYY-MM-DD', or '' when unknown."""
    p = (sc or {}).get("period") or ("",)
    return str(p[0])[:10]


def gate(champ, chall, completed, start=""):
    """History check: better by MARGIN in both the earlier two-thirds and the last third of the stored sessions.
    start = first session both histories cover: a trial filed under a new engine starts with fresh history only,
    and the remembered days before it would otherwise count as 0R for it against the live settings."""
    days = [d for d in sorted(set(champ.index) | set(chall.index)) if (start or "") <= d <= completed]
    if len(days) < 3 * GATE_MIN_DAYS:
        return None, dict(reason=f"waiting for history — needs {3 * GATE_MIN_DAYS} sessions, has {len(days)}")
    cut = days[int(len(days) * GATE_SPLIT)]
    early = versus(champ, chall, [d for d in days if d < cut])
    late = versus(champ, chall, [d for d in days if d >= cut])
    ok = early["diff"] >= MARGIN and late["diff"] >= MARGIN
    if ok:
        why = "better in both the earlier and the later period"
    elif early["diff"] >= MARGIN:
        why = "only fitted the past — no better in the later period"
    elif late["diff"] >= MARGIN:
        why = "only helped recently — no better in the earlier period"
    else:
        why = "no clear improvement on history"
    return ok, dict(reason=why, cut=cut, early=early, late=late)


# ----------------------------------------------------------------------------- state machine
def apply_change(base, change):
    """Settings with a proposed change applied. Mood multipliers merge into the current ones, so a change that
    names two moods leaves the others as they are."""
    out = {**(base or {}), **(change or {})}
    if isinstance((change or {}).get("mults"), dict) and isinstance((base or {}).get("mults"), dict):
        out["mults"] = {**base["mults"], **change["mults"]}
    return out


def unique_changes(props):
    """Proposals with one trial per change: the first proposal for a change wins (reviewer-requested trials come
    first), so an agent suggesting the same change again doesn't take a second shadow slot for it."""
    seen, out = set(), []
    for p in props:
        k = json.dumps(p.get("change") or {}, sort_keys=True)
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    return out


def empty_state():
    return dict(trials={}, audits={}, seen_version=None, last_day=None, log=[])


def _log(S, today, msg):
    S["log"] = (S.get("log") or [])[-199:] + [dict(day=today, msg=msg)]


def _days_after(series_list, start, completed):
    days = set()
    for s in series_list:
        days |= set(s.index)
    return sorted(d for d in days if start < d <= completed)


def step(S, props, champ_sc, score, cfg_state, today, completed):
    """One daily pass. props = current proposals; champ_sc = live scorecard; score(params) -> scorecard;
    cfg_state = {'version','active','history'}; completed = last finished session 'YYYY-MM-DD'.
    Returns (state, changed)."""
    S = S or empty_state()
    S.setdefault("trials", {}), S.setdefault("audits", {}), S.setdefault("log", [])
    if S.get("last_day") == completed:
        return S, False
    champ = daily_r(champ_sc)
    ver = int(cfg_state.get("version") or 0)
    active = cfg_state.get("active") or {}
    T = S["trials"]

    # -- audits: register every settings version we haven't seen yet
    hist = cfg_state.get("history") or []
    by_v = {int(h.get("version", 0)): h for h in hist}
    if S.get("seen_version") is None:
        S["seen_version"] = ver                      # first run: don't audit the past, start from here
    for v in range(int(S["seen_version"]) + 1, ver + 1):
        h, prev = by_v.get(v), by_v.get(v - 1)
        if h and prev and h.get("change") and set(h["change"]) - {"swing"}:   # swing has its own forward record
            S["audits"][str(v)] = dict(version=v, prev=v - 1, prev_params=prev.get("params") or {},
                                       change=h.get("change"), note=h.get("note", ""), start=completed,
                                       status="watching", stats=None)
            _log(S, today, f"Watching settings v{v} against v{v - 1}: {h.get('note', '')}")
        # a version change restarts any shadow trial (its baseline moved)
        for t in T.values():
            if t["status"] == "shadow":
                t["start"], t["stats"] = completed, None
    S["seen_version"] = ver

    for k, a in S["audits"].items():
        if a["status"] != "watching" or int(k) != ver:
            if a["status"] == "watching" and int(k) != ver:
                a["status"] = "superseded"
            continue
        prev_r = daily_r(score(a["prev_params"]))
        days = _days_after([champ, prev_r], a["start"], completed)
        st_ = versus(prev_r, champ, days)            # 'chall' here = the new live version
        a["stats"] = st_
        if st_["days"] >= AUDIT_DAYS and st_["diff"] <= -MARGIN and st_["z"] <= -Z_READY:
            a["status"] = "revert_ready"
            _log(S, today, f"v{k} is doing worse than v{a['prev']} ({st_['diff']:+.3f}R per session, z={st_['z']:.1f}) "
                           "— revert offered for approval")
        elif st_["days"] >= 2 * AUDIT_DAYS or (st_["days"] >= AUDIT_DAYS and st_["diff"] >= 0):
            a["status"] = "confirmed"
            _log(S, today, f"v{k} confirmed: {st_['diff']:+.3f}R per session vs v{a['prev']} over {st_['days']} sessions")

    # -- intake: new proposals become trials (gate runs now)
    for p in props:
        pid = p["id"]
        old = T.get(pid)
        if old and old["status"] != "waiting" and not (old["status"] == "retired" and old.get("until", "") < today):
            continue
        cand = apply_change(active, p.get("change"))
        r_sc = score(cand)
        r = daily_r(r_sc)
        ok, g = gate(champ, r, completed, max(covers_from(champ_sc), covers_from(r_sc)))
        gate_ok = ok
        forced = bool(ok is False and p.get("shadow") and not (old and old.get("start")))
        if forced:                    # a reviewer asked for it: paper-trade it once anyway, and keep the verdict
            ok, g = True, dict(g, reason=g["reason"] + " — paper-traded anyway, as a reviewer asked")
        T[pid] = dict(id=pid, agent=p.get("agent", ""), title=p.get("title", ""), why=p.get("why", ""),
                      change=p.get("change") or {}, admitted=today, gate=g, gate_ok=gate_ok, stats=None,
                      requested=forced or bool(p.get("shadow") and ok),
                      status="waiting" if ok is None else "queued" if ok else "retired",
                      until=None if ok in (None, True) else str((pd.Timestamp(today) + pd.Timedelta(days=COOLDOWN_DAYS)).date()))
        if not (old and old["status"] == "waiting" and ok is None):
            _log(S, today, f"{p.get('title', pid)}: " + (g["reason"] if ok is None else
                                                          f"gate {'passed' if ok else 'failed'} — {g['reason']}"))

    # -- shadow: start queued trials (max MAX_SHADOWS at once), update running ones
    # trials a reviewer asked for run on top of the MAX_SHADOWS slots, so they never hold the agents' own ideas back
    running = [t for t in T.values() if t["status"] == "shadow"]
    n_own = sum(not t.get("requested") for t in running)
    for t in sorted((t for t in T.values() if t["status"] == "queued"),
                    key=lambda t: -((t["gate"].get("late") or {}).get("diff") or 0)):
        if not t.get("requested"):
            if n_own >= MAX_SHADOWS:
                continue
            n_own += 1
        t["status"], t["start"] = "shadow", completed
        running.append(t)
        _log(S, today, f"Shadow trading started: {t['title']}")
    for t in running:
        r = daily_r(score(apply_change(active, t["change"])))
        days = _days_after([champ, r], t["start"], completed)
        st_ = versus(champ, r, days)
        t["stats"] = st_
        if st_["days"] >= SHADOW_MIN_DAYS and st_["diff"] >= MARGIN and st_["z"] >= Z_READY:
            t["status"] = "ready"
            _log(S, today, f"Ready for approval: {t['title']} ({st_['diff']:+.3f}R per session over "
                           f"{st_['days']} unseen sessions, z={st_['z']:.1f})")
        elif st_["days"] >= SHADOW_MAX_DAYS or (st_["days"] >= SHADOW_MIN_DAYS and st_["z"] <= -Z_READY):
            t["status"] = "retired"
            t["until"] = str((pd.Timestamp(today) + pd.Timedelta(days=COOLDOWN_DAYS)).date())
            _log(S, today, f"Retired after shadow trading: {t['title']} ({st_['diff']:+.3f}R per session, "
                           f"z={st_['z']:.1f})")

    # drop long-dead trials so the state stays small
    cutoff = str((pd.Timestamp(today) - pd.Timedelta(days=90)).date())
    S["trials"] = {k: t for k, t in T.items() if not (t["status"] in ("retired", "promoted", "rejected")
                                                         and (t.get("until") or t.get("admitted", "")) < cutoff)}
    S["audits"] = dict(sorted(S["audits"].items(), key=lambda kv: int(kv[0]))[-20:])
    S["last_day"] = completed
    return S, True


def mark(S, pid, status, today, version=None):
    """Record a human decision on a ready trial (promoted / rejected)."""
    t = S["trials"].get(pid)
    if t:
        t["status"] = status
        t["until"] = str((pd.Timestamp(today) + pd.Timedelta(days=COOLDOWN_DAYS)).date())
        if version:
            t["version"] = version
        _log(S, today, f"{'Approved' if status == 'promoted' else 'Rejected'} by reviewer: {t['title']}")
    return S


def maturity(S):
    """Track record of the loop itself — how many ideas it tested, and how many survived each stage."""
    T = list((S or {}).get("trials", {}).values())
    A = list((S or {}).get("audits", {}).values())
    gated = [t for t in T if t.get("gate")]
    passed = [t for t in gated if (t["gate_ok"] is True if t.get("gate_ok") is not None
                                   else t["status"] != "retired" or t.get("start"))]
    return dict(tested=len(gated), passed_gate=len(passed),
                shadow=sum(t["status"] == "shadow" for t in T), ready=sum(t["status"] == "ready" for t in T),
                promoted=sum(t["status"] == "promoted" for t in T),
                confirmed=sum(a["status"] == "confirmed" for a in A),
                reverted=sum(a["status"] == "reverted" for a in A),
                watching=sum(a["status"] in ("watching", "revert_ready") for a in A))
