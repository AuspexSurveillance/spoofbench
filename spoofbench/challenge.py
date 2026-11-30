"""The benchmark as files a third party can test its own detector on, and the scoring of the alerts
that detector writes.

The input files hold no labels: the order files have no episode or role column, and account names
are replaced by neutral ids in a seeded random order, so neither a name nor a position says which
accounts manipulate. The labels are written to a separate key folder that only the scorer reads.

The scoring is the one the paper reports (spoofbench.detect.score), restated here so that it runs
from files alone. tests/test_score.py checks that the two give the same numbers.
"""
import csv
import gzip
import json
import os
import random
from collections import defaultdict
from dataclasses import replace

from .detect import Params, detect, score

ORDER_COLS = (["oid", "acct", "inst", "side", "px", "qty", "filled", "t_in", "t_out", "status", "aggr",
               "dist", "own_same", "own_opp"] + [f"depth_{i}" for i in range(9)])
FILL_COLS = ["t", "oid", "qty", "px", "aggressor"]
GRID = (0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0)
BUDGET = 2.0            # false cases per 100 account-sessions of a class, on the training sessions


# ---- writing ---------------------------------------------------------------------------------

def account_ids(names, seed):
    """Neutral ids for the accounts, the same in every session, in a seeded random order."""
    names = sorted(names)
    random.Random(f"spoofbench-accounts-{seed}").shuffle(names)
    return {n: f"A{i + 1:02d}" for i, n in enumerate(names)}


def write_inputs(session, outdir, ids):
    """Orders and fills of one session: what a detector may read."""
    os.makedirs(outdir, exist_ok=True)
    with gzip.open(os.path.join(outdir, f"orders_{session.sid:03d}.csv.gz"), "wt", newline="", compresslevel=4) as f:
        w = csv.writer(f)
        w.writerow(ORDER_COLS)
        for o in session.orders:
            w.writerow([o.oid, ids[o.acct], o.inst, o.side, o.px if o.px is not None else "", o.qty, o.filled,
                        f"{o.t_in:.6f}", f"{o.t_out:.6f}", o.status, int(o.aggr), o.dist, o.own_same, o.own_opp]
                       + list(o.depth))
    with gzip.open(os.path.join(outdir, f"fills_{session.sid:03d}.csv.gz"), "wt", newline="", compresslevel=4) as f:
        w = csv.writer(f)
        w.writerow(FILL_COLS)
        for t, oid, q, px, ag in session.fills:
            w.writerow([f"{t:.6f}", oid, q, px, int(ag)])


def write_accounts(session, path, ids):
    """The account master: the class of each account, which a firm knows. No labels."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["acct", "class"])
        for name, a in sorted(session.accounts.items(), key=lambda kv: ids[kv[0]]):
            w.writerow([ids[name], a["kind"]])


def write_key(session, outdir, ids):
    """The labels of one session, for the scorer."""
    os.makedirs(outdir, exist_ok=True)
    eps = []
    for e in session.episodes:
        e = dict(e)
        e["acct"] = ids[e["acct"]]
        eps.append(e)
    labels = {str(o.oid): [o.ep, o.role, ids[o.acct]] for o in session.orders if o.ep is not None}
    key = dict(sid=session.sid, seconds=session.T,
               accounts={ids[n]: a for n, a in session.accounts.items()}, episodes=eps, order_labels=labels)
    with open(os.path.join(outdir, f"key_{session.sid:03d}.json"), "w") as f:
        json.dump(key, f)


def write_alerts(flagged, path, ids):
    """Instances from spoofbench.detect.detect, in the alert file format the scorer reads."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sid", "acct", "oids"])
        for i in flagged:
            w.writerow([i["sid"], ids[i["acct"]], " ".join(str(o) for o in i["oids"])])


def reference_params(base):
    """The reference configuration of the paper: both extensions on, and for each account class the
    smallest size multiple whose false cases on the training sessions stay within the budget.
    Same steps as experiment 4 in run_benchmark.py."""
    accts = base[0].s.accounts
    kinds = {k: v["kind"] for k, v in accts.items()}
    X = replace(Params(), flip=True, persistent=True)
    cache = {}
    for k in GRID:
        fl = detect(base, replace(X, k=k))
        score(base, fl)
        bad = defaultdict(lambda: [0, 0])
        for i in fl:
            bad[(i["acct"], i["sid"])][i["true"]] += 1
        cache[k] = bad
    chosen = {}
    for kd in sorted(set(kinds.values())):
        members = [x for x in accts if kinds[x] == kd and accts[x]["truth"] == "legit"]
        for k in GRID:
            fc = sum(1 for (ac, sid), v in cache[k].items() if ac in members and v[1] == 0)
            if 100.0 * fc / max(1, len(members) * len(base)) <= BUDGET:
                chosen[kd] = k
                break
        else:
            chosen[kd] = GRID[-1]
    return replace(X, k_by_acct=tuple(sorted((x, chosen[kinds[x]]) for x in accts))), chosen


# ---- reading and scoring -----------------------------------------------------------------------

def load_keys(key_dir):
    keys = {}
    for name in sorted(os.listdir(key_dir)):
        if name.startswith("key_") and name.endswith(".json"):
            k = json.load(open(os.path.join(key_dir, name)))
            keys[int(k["sid"])] = k
    if not keys:
        raise ValueError(f"no key_*.json files in {key_dir}")
    return keys


def _orders_of(inputs_dir, sid):
    """acct -> [(t_in, oid)] for one session, read from the input files (used for time-window alerts)."""
    out = defaultdict(list)
    path = os.path.join(inputs_dir, f"orders_{sid:03d}.csv.gz")
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            out[r["acct"]].append((float(r["t_in"]), int(r["oid"])))
    return out


def load_alerts(path, keys, inputs_dir=None):
    """Read an alert file. Columns: sid, acct, and then one of
         oids              order ids, separated by spaces or semicolons (the benchmark's own form)
         t_start, t_end    a time window in seconds from the start of the session
         (neither)         the account is flagged for the whole session
    Returns (alerts, level): alerts are dicts with sid, acct and a set of order ids (None for a
    whole-session alert); level is 'orders', 'windows' or 'account-sessions'."""
    with (gzip.open(path, "rt", newline="") if path.endswith(".gz") else open(path, newline="")) as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return [], "orders"
    cols = set(rows[0].keys())
    if not {"sid", "acct"} <= cols:
        raise ValueError("the alert file needs the columns sid and acct")
    level = "orders" if "oids" in cols else "windows" if {"t_start", "t_end"} <= cols else "account-sessions"
    if level == "windows" and not inputs_dir:
        raise ValueError("time-window alerts need --inputs, the folder with the order files, to find the orders in each window")
    cache, alerts, problems = {}, [], []
    for n, r in enumerate(rows, start=2):
        try:
            sid = int(r["sid"])
        except ValueError:
            problems.append(f"line {n}: sid {r['sid']!r} is not a number")
            continue
        acct = r["acct"].strip()
        if sid not in keys:
            problems.append(f"line {n}: session {sid} is not in the key")
            continue
        if acct not in keys[sid]["accounts"]:
            problems.append(f"line {n}: account {acct!r} is not in session {sid}")
            continue
        if level == "orders":
            try:
                oids = {int(x) for x in r["oids"].replace(";", " ").split()}
            except ValueError:
                problems.append(f"line {n}: oids must be whole numbers")
                continue
            if not oids:
                problems.append(f"line {n}: no order ids")
                continue
        elif level == "windows":
            a, b = float(r["t_start"]), float(r["t_end"])
            if b < a:
                problems.append(f"line {n}: t_end is before t_start")
                continue
            if sid not in cache:
                cache[sid] = _orders_of(inputs_dir, sid)
            oids = {oid for t, oid in cache[sid].get(acct, ()) if a <= t <= b}
        else:
            oids = None
        alerts.append(dict(sid=sid, acct=acct, oids=oids,
                           seconds=(float(r["t_end"]) - float(r["t_start"])) if level == "windows" else None))
    if problems:
        raise ValueError("%d problem(s) in the alert file, the first few:\n  " % len(problems) + "\n  ".join(problems[:8]))
    return alerts, level


def score_alerts(keys, alerts, level="orders"):
    """Episode recall and false-case load, by the rules of spoofbench.detect.score.

    An alert is true if any order it names is a spoof-role order of a planted episode, and it then
    counts that episode as detected. All alerts on one account in one session form one case; a case
    with no true alert is a false case. Recall is taken over completed episodes (the genuine order
    traded); attempts that never traded are left out, as in the paper. An order named under the
    wrong account is not credited.

    Whole-session alerts carry no orders, so for them only the account-session figures are given."""
    sids = sorted(keys)
    hit, cases, n_true = set(), defaultdict(lambda: [0, 0]), 0
    for a in alerts:
        k = keys[a["sid"]]
        if a["oids"] is None:
            eps = {e["id"] for e in k["episodes"] if e["acct"] == a["acct"] and e["spoof"]}
        else:
            eps = set()
            for o in a["oids"]:
                lab = k["order_labels"].get(str(o))
                if lab and lab[1] == "spoof" and lab[2] == a["acct"]:
                    eps.add(lab[0])
        n_true += bool(eps)
        cases[(a["acct"], a["sid"])][0 if eps else 1] += 1
        hit.update((a["sid"], e) for e in eps)
    rec = defaultdict(lambda: [0, 0])
    done = defaultdict(int)                                   # (acct, sid) -> completed episodes
    for sid in sids:
        for e in keys[sid]["episodes"]:
            if not e["spoof"] or not e["filled"]:
                continue
            r = rec[(e["template"], e["evasive"])]
            r[1] += 1
            r[0] += (sid, e["id"]) in hit
            done[(e["acct"], sid)] += 1
    accts = keys[sids[0]]["accounts"]
    n_legit = sum(v["truth"] == "legit" for v in accts.values())
    false_cases = defaultdict(int)
    for (acct, sid), (tp, fp) in cases.items():
        if tp == 0:
            false_cases[accts[acct]["kind"] if accts[acct]["truth"] == "legit" else "manip-acct"] += 1

    def pooled(evasive):
        d = sum(v[0] for k, v in rec.items() if k[1] == evasive)
        n = sum(v[1] for k, v in rec.items() if k[1] == evasive)
        return round(d / n, 3) if n else None

    legit_false = sum(v for k, v in false_cases.items() if k != "manip-acct")
    flagged = set(cases)
    out = dict(level=level, sessions=len(sids), accounts=len(accts), legit_accounts=n_legit,
               alerts=len(alerts), false_alerts=len(alerts) - n_true, cases=len(cases),
               cases_per_session=round(len(cases) / len(sids), 2),
               false_cases=dict(false_cases), false_cases_total=sum(false_cases.values()),
               false_cases_per_100_legit_account_sessions=round(100.0 * legit_false / (n_legit * len(sids)), 2),
               manipulating_account_sessions=len(done),
               manipulating_account_sessions_flagged=sum(1 for x in done if x in flagged))
    if level != "account-sessions":
        out.update(recall={f"{k[0]}{'/evasive' if k[1] else ''}": v for k, v in sorted(rec.items())},
                   recall_faithful=pooled(False), recall_evasive=pooled(True))
    if level == "windows":
        secs = sorted(a["seconds"] for a in alerts)
        out["median_window_seconds"] = round(secs[len(secs) // 2], 3) if secs else None
    return out
