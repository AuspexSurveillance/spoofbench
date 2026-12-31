"""Choose the size multiples for a firm's own accounts by the seeded method, from files.

    python tools/calibrate_on_csv.py --manifest sessions.csv --classes classes.csv --out calib

run_on_csv.py applies multiples you give it. This tool chooses them. For every session it

  1. reads the firm's own orders and fills (the CSV format of docs/RUN_ON_YOUR_OWN_RECORDS.md);
  2. replays the recorded order-by-order market data of the same instrument and the same
     30 minutes, and seeds it with the benchmark's manipulating accounts. Their orders are
     hypothetical: they queue behind the displayed quantity, are filled when the recorded flow
     would have reached them, and change nothing in the recorded book (spoofbench/replay.py);
  3. puts the two together: the firm's orders exactly as written, plus the seeded orders, which
     carry labels the detector never reads.

On the first half of the sessions it runs the reference procedures at every multiple of a grid,
and for each account class takes the smallest multiple at which cases on the firm's own accounts
stay within a budget (two per 100 account-sessions unless --budget says otherwise). On the second
half it applies the chosen multiples and reports the cases they raise and the share of seeded
episodes they find.

--manifest  CSV with one row per session: sid,orders,fills,window and optionally day.
            orders, fills   the firm's files for that session
            window          the market data for the same 30 minutes, as written by tools/prep_dbn.py
            Paths are relative to the manifest. Sessions are split by day if there is a day column,
            otherwise by row: first half baseline, second half hold-out.
--classes   account classes: CSV with the columns acct,class (or the JSON run_on_csv.py accepts).
--inst      instrument to calibrate, if the order files hold more than one. Multiples do not
            carry from one instrument to another, so run the tool once per instrument.
--set-aside for each class, set aside the one account with the most cases and apply the budget to
            the rest. Use it when the baseline may hold an account that is itself manipulating:
            without it, that account's cases raise the class multiple until it is no longer flagged.
--alerts    also write alert records for the firm's own accounts at the chosen multiples.

Writes OUT/thresholds.json (read by run_on_csv.py --thresholds), OUT/calibration_report.json and
OUT/calibration_report.md.

What it does not know: a case on one of the firm's own accounts is counted against the budget as
if it were false. It may not be. The report lists the accounts with the most cases for review.
Requires numpy (to read the window files).
"""
import argparse, csv, json, os, sys
from collections import defaultdict
from dataclasses import replace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from spoofbench.bench import roster
from spoofbench.detect import Index, Params, detect, score
from tools.run_on_csv import Log, read_orders, read_fills, read_classes

GRID = (0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0)
BUDGET = 2.0
SEED = 20261123
REFERENCE = replace(Params(), flip=True, persistent=True)


def read_manifest(path):
    base = os.path.dirname(os.path.abspath(path))
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            for k in ("orders", "fills", "window"):
                r[k] = r[k] if os.path.isabs(r[k]) else os.path.join(base, r[k])
            rows.append(r)
    if not rows:
        raise SystemExit("the manifest lists no session")
    return rows


def split(rows):
    """Baseline rows, hold-out rows: by day if the manifest has one, otherwise by position."""
    if all(r.get("day") for r in rows):
        days = sorted({r["day"] for r in rows})
        half = set(days[:max(1, len(days) // 2)]) if len(days) > 1 else set(days)
        return [r for r in rows if r["day"] in half], [r for r in rows if r["day"] not in half]
    n = max(1, len(rows) // 2) if len(rows) > 1 else 1
    return rows[:n], rows[n:]


def seed_window(win, seed, seconds=None):
    """Replay one recorded window with the manipulating accounts only. Returns the simulation:
    .orders, .fills and .episodes are the seeded activity and its labels."""
    from spoofbench.replay import ReplaySim
    T = float(seconds) if seconds else 1800.0
    s = ReplaySim(seed, win, T=T)
    s.agents = [a for a in roster(real=True) if a.truth != "legit"]
    s.run()
    for o in s.orders:
        o.cb = None
    return s


def combine(sid, firm_orders, firm_fills, kinds, seeded, inst=None):
    """One session as the detectors read it: the firm's orders as written, plus the seeded orders.
    Seeded order ids are moved above the firm's so that the two cannot collide."""
    if inst is not None:
        keep = {o.oid for o in firm_orders if o.inst == inst}
        firm_orders = [o for o in firm_orders if o.oid in keep]
        firm_fills = [f for f in firm_fills if f[1] in keep]
    insts = sorted({o.inst for o in firm_orders})
    if len(insts) > 1:
        raise SystemExit(f"session {sid}: the order file holds {insts}; pass --inst and run once per instrument")
    label = insts[0] if insts else (inst or "FUT")
    off = max([o.oid for o in firm_orders] + [0]) + 1
    names = {o.acct for o in firm_orders}
    for o in seeded.orders:
        if o.acct in names:
            raise SystemExit(f"session {sid}: account name {o.acct} is used by the seeded accounts; rename it")
        o.oid += off
        o.inst = label
    fills = list(firm_fills) + [(t, oid + off, q, px, ag) for t, oid, q, px, ag in seeded.fills]
    episodes = [dict(e, spoof=[x + off for x in e["spoof"]], genuine=[x + off for x in e["genuine"]])
                for e in seeded.episodes]
    orders = sorted(list(firm_orders) + list(seeded.orders), key=lambda o: (o.t_in, o.oid))
    accounts = {a: dict(kind=kinds.get(a, "unclassified"), truth="legit", template=None, source="firm")
                for a in sorted(names)}
    for a in seeded.agents:
        accounts[a.name] = dict(kind=a.kind, truth=a.truth, template=getattr(a, "template", None), source="seeded")
    log = Log(sid, orders, fills, accounts)
    log.T = max(log.T, seeded.T)
    log.episodes = episodes
    log.inst = label
    return log


def load_session(row, kinds, seed=SEED, seconds=None, inst=None, number=0):
    import numpy as np
    win = np.load(row["window"])
    seeded = seed_window(win, seed + number, seconds)
    ids = {}                                         # order ids may be text: read_fills needs the map read_orders builds
    firm_orders = read_orders(row["orders"], ids)
    log = combine(row["sid"], firm_orders, read_fills(row["fills"], ids), kinds, seeded, inst)
    log.day = row.get("day") or ""
    log.market_events = int(len(win["t"]))
    return log


def _pooled(rec, evasive):
    d = sum(v[0] for t, v in rec.items() if t.endswith("/evasive") == evasive)
    n = sum(v[1] for t, v in rec.items() if t.endswith("/evasive") == evasive)
    return [d, n]


def sweep(indexes, grid, P=REFERENCE):
    """For each multiple: cases per (account, session) as [without a seeded order, with one], and the
    recall on seeded episodes when every account uses that multiple."""
    out = {}
    for k in grid:
        fl = detect(indexes, replace(P, k=k))
        r = score(indexes, fl)
        c = defaultdict(lambda: [0, 0])
        for i in fl:
            c[(i["acct"], i["sid"])][i["true"]] += 1
        out[k] = dict(cases=c, recall=r["recall"])
    return out


def firm_cases(cases, members):
    """Cases on the given accounts, by account."""
    per = defaultdict(int)
    for (ac, sid), v in cases.items():
        if ac in members:
            per[ac] += 1
    return per


def choose(sw, members, n_sessions, grid, budget=BUDGET, set_aside=False):
    """Smallest multiple at which cases on the class's accounts stay within the budget.
    Returns (multiple, account set aside or None, its cases)."""
    if set_aside and len(members) >= 2:
        n = (len(members) - 1) * n_sessions
        for k in grid:
            per = firm_cases(sw[k]["cases"], members)
            worst = max(sorted(per), key=per.get) if per else None
            fc = sum(per.values()) - (per[worst] if worst else 0)
            if 100.0 * fc / max(1, n) <= budget:
                return k, worst, (per[worst] if worst else 0)
        return grid[-1], None, 0
    n = len(members) * n_sessions
    for k in grid:
        if 100.0 * sum(firm_cases(sw[k]["cases"], members).values()) / max(1, n) <= budget:
            return k, None, 0
    return grid[-1], None, 0


def calibrate(rows, kinds, grid=GRID, budget=BUDGET, seed=SEED, seconds=None, inst=None, set_aside=False,
              pair="first", amended=False):
    """rows: manifest rows. kinds: account -> class. Returns (report dict, baseline logs, hold-out logs)."""
    grid = tuple(sorted(grid))
    b_rows, h_rows = split(rows)
    number = {id(r): i for i, r in enumerate(rows)}
    base = [load_session(r, kinds, seed, seconds, inst, number[id(r)]) for r in b_rows]
    hold = [load_session(r, kinds, seed, seconds, inst, number[id(r)]) for r in h_rows]
    insts = sorted({s.inst for s in base + hold})
    if len(insts) > 1:
        raise SystemExit(f"the sessions hold different instruments {insts}; run once per instrument")
    firm = sorted({a for s in base + hold for a, v in s.accounts.items() if v["source"] == "firm"})
    if not firm:
        raise SystemExit("no orders of the firm were read")
    kind = {a: kinds.get(a, "unclassified") for a in firm}
    for s in base + hold:                                   # every session carries the whole roster
        for a in firm:
            s.accounts.setdefault(a, dict(kind=kind[a], truth="legit", template=None, source="firm"))
    bi, hi = [Index(s, pair=pair, amended=amended) for s in base], [Index(s, pair=pair, amended=amended) for s in hold]
    sw = sweep(bi, grid)
    sh = sweep(hi, grid) if hi else {}

    def eps(logs):
        e = [x for s in logs for x in s.episodes if x["spoof"]]
        return dict(seeded_attempts=len(e), completed=sum(1 for x in e if x["filled"]),
                    genuine_order_never_filled=sum(1 for x in e if not x["filled"]))

    R = dict(meta=dict(instrument=insts[0], grid=list(grid), budget_per_100_account_sessions=budget, seed=seed,
                       set_aside=bool(set_aside), procedures="reference procedures, flip and persistent variants on",
                       baseline_sessions=[s.sid for s in base], holdout_sessions=[s.sid for s in hold],
                       firm_accounts=len(firm), firm_orders=sum(1 for s in base + hold for o in s.orders if o.ep is None and s.accounts[o.acct]["source"] == "firm"),
                       market_events=sum(s.market_events for s in base + hold),
                       baseline=eps(base), holdout=eps(hold)),
             classes={}, sweep=[], k_by_class={})
    for kd in sorted(set(kind.values())):
        members = [a for a in firm if kind[a] == kd]
        k, aside, aside_cases = choose(sw, members, len(base), grid, budget, set_aside)
        per = firm_cases(sw[k]["cases"], members)
        counted = sum(v for a, v in per.items() if a != aside)
        n_as = (len(members) - (1 if aside else 0)) * len(base)
        c = dict(accounts=len(members), multiple=k, at_grid_maximum=bool(k == grid[-1] and 100.0 * counted / max(1, n_as) > budget),
                 baseline=dict(cases_on_firm_accounts=counted, account_sessions=n_as,
                               per_100=round(100.0 * counted / max(1, n_as), 2),
                               recall_faithful=_pooled(sw[k]["recall"], False), recall_evasive=_pooled(sw[k]["recall"], True),
                               recall_by_template=sw[k]["recall"]),
                 set_aside=(dict(account=aside, cases=aside_cases) if aside else None),
                 most_cases=sorted(([a, v] for a, v in per.items()), key=lambda x: (-x[1], x[0]))[:5])
        if hi:
            ph = firm_cases(sh[k]["cases"], members)
            n_h = len(members) * len(hold)
            c["holdout"] = dict(cases_on_firm_accounts=sum(ph.values()), account_sessions=n_h,
                                of_which_on_account_set_aside=(ph.get(aside, 0) if aside else 0),
                                per_100=round(100.0 * sum(ph.values()) / max(1, n_h), 2),
                                recall_faithful=_pooled(sh[k]["recall"], False), recall_evasive=_pooled(sh[k]["recall"], True),
                                recall_by_template=sh[k]["recall"],
                                most_cases=sorted(([a, v] for a, v in ph.items()), key=lambda x: (-x[1], x[0]))[:5])
        R["classes"][kd] = c
        R["k_by_class"][kd] = k
    for k in grid:
        row = dict(multiple=k, recall_faithful=_pooled(sw[k]["recall"], False), recall_evasive=_pooled(sw[k]["recall"], True), cases={})
        for kd in sorted(set(kind.values())):
            members = [a for a in firm if kind[a] == kd]
            row["cases"][kd] = sum(firm_cases(sw[k]["cases"], members).values())
        R["sweep"].append(row)
    return R, base, hold


def _pct(v):
    return f"{100.0 * v[0] / v[1]:.1f}% ({v[0]} of {v[1]})" if v[1] else "no completed episode"


def _cases(n):
    return f"{n} case" + ("" if n == 1 else "s")


def markdown(R):
    m = R["meta"]
    L = [f"# Calibration report: {m['instrument']}", "",
         f"- Sessions: {len(m['baseline_sessions'])} baseline, {len(m['holdout_sessions'])} hold-out.",
         f"- Firm: {m['firm_accounts']} accounts, {m['firm_orders']:,} orders. Market data replayed: {m['market_events']:,} events.",
         f"- Seeded on the baseline sessions: {m['baseline']['seeded_attempts']} attempts, of which {m['baseline']['completed']} "
         f"completed (the genuine order traded) and {m['baseline']['genuine_order_never_filled']} did not. "
         "The reference procedures start from a fill and cannot find the second kind.",
         f"- Budget: {m['budget_per_100_account_sessions']} cases per 100 account-sessions of a class. Grid: {', '.join(str(k) for k in m['grid'])}.",
         f"- Procedures: {m['procedures']}." + (" One account per class was set aside." if m["set_aside"] else ""), "",
         "A case is one account in one session with at least one flagged instance. Cases on the firm's own",
         "accounts are counted against the budget as if they were false. They are not known to be false.", "",
         "## Multiple chosen for each class", ""]
    for kd, c in R["classes"].items():
        b = c["baseline"]
        L += [f"### {kd}: {c['multiple']}", "",
              f"- Accounts: {c['accounts']}.",
              f"- Baseline: {_cases(b['cases_on_firm_accounts'])} in {b['account_sessions']} account-sessions ({b['per_100']} per 100)."
              + (" No multiple on the grid met the budget; this is the largest." if c["at_grid_maximum"] else ""),
              f"- Seeded episodes found at this multiple, baseline: faithful {_pct(b['recall_faithful'])}, evasive {_pct(b['recall_evasive'])}."]
        if c["set_aside"]:
            L.append(f"- Set aside for review and left out of the count: {c['set_aside']['account']} ({_cases(c['set_aside']['cases'])}).")
        if "holdout" in c:
            h = c["holdout"]
            L += [f"- Hold-out: {_cases(h['cases_on_firm_accounts'])} in {h['account_sessions']} account-sessions ({h['per_100']} per 100)"
                  + (f", {h['of_which_on_account_set_aside']} of them on the account set aside." if c["set_aside"] else "."),
                  f"- Seeded episodes found at this multiple, hold-out: faithful {_pct(h['recall_faithful'])}, evasive {_pct(h['recall_evasive'])}.",
                  "- By template, hold-out: " + "; ".join(f"{t} {v[0]}/{v[1]}" for t, v in h["recall_by_template"].items()) + "."]
        if c["most_cases"]:
            L.append("- Accounts with the most cases on the baseline, for review: " + ", ".join(f"{a} ({v})" for a, v in c["most_cases"]) + ".")
        L.append("")
    L += ["## Every multiple on the grid (baseline sessions)", "",
          "Cases on the firm's accounts by class, and seeded episodes found when every account uses that multiple.", ""]
    kds = list(R["classes"])
    L.append("    multiple   " + "  ".join(f"{kd:>12s}" for kd in kds) + "    faithful found   evasive found")
    for row in R["sweep"]:
        f, e = row["recall_faithful"], row["recall_evasive"]
        L.append(f"    {row['multiple']:<8g}   " + "  ".join(f"{row['cases'][kd]:>12d}" for kd in kds)
                 + f"    {(100.0 * f[0] / f[1] if f[1] else 0):>13.1f}%   {(100.0 * e[0] / e[1] if e[1] else 0):>12.1f}%")
    L += ["", "## Limits", "",
          "- The seeded accounts are the benchmark's templates at the benchmark's sizes and rates. Recall on them",
          "  is not recall on conduct the templates do not describe.",
          "- Seeded orders do not move the recorded book and nobody reacts to them.",
          "- Multiples chosen on one instrument or one period do not carry to another. Run it again.", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--classes", default=None)
    ap.add_argument("--out", default="calib")
    ap.add_argument("--inst", default=None)
    ap.add_argument("--grid", default=",".join(str(k) for k in GRID))
    ap.add_argument("--budget", type=float, default=BUDGET)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--seconds", type=float, default=None, help="session length if not 1800")
    ap.add_argument("--set-aside", action="store_true")
    ap.add_argument("--alerts", default=None)
    ap.add_argument("--pair", default="first", choices=("first", "last", "both"),
                    help="which fill an order is paired with (default: first, as published)")
    ap.add_argument("--amended", action="store_true", help="read orders withdrawn by cancel/replace as well as cancels")
    a = ap.parse_args()
    kinds = read_classes(a.classes)
    grid = tuple(float(x) for x in a.grid.split(",") if x)
    R, base, hold = calibrate(read_manifest(a.manifest), kinds, grid, a.budget, a.seed, a.seconds, a.inst, a.set_aside,
                              a.pair, a.amended)
    os.makedirs(a.out, exist_ok=True)
    json.dump(dict(instrument=R["meta"]["instrument"], k_by_class=R["k_by_class"], budget_per_100_account_sessions=a.budget,
                   baseline_sessions=R["meta"]["baseline_sessions"], procedures=R["meta"]["procedures"]),
              open(os.path.join(a.out, "thresholds.json"), "w"), indent=1)
    json.dump(R, open(os.path.join(a.out, "calibration_report.json"), "w"), indent=1)
    open(os.path.join(a.out, "calibration_report.md"), "w").write(markdown(R))
    print(f"{R['meta']['instrument']}: {len(base)} baseline and {len(hold)} hold-out sessions, {R['meta']['firm_accounts']} firm accounts, "
          f"{R['meta']['firm_orders']:,} firm orders, {R['meta']['baseline']['seeded_attempts']} seeded attempts on the baseline")
    for kd, c in R["classes"].items():
        line = f"  {kd:14s} multiple {c['multiple']:<6g} baseline {c['baseline']['per_100']} cases per 100, faithful found {_pct(c['baseline']['recall_faithful'])}"
        if "holdout" in c:
            line += f" | hold-out {c['holdout']['per_100']} per 100, faithful found {_pct(c['holdout']['recall_faithful'])}"
        print(line)
    if a.alerts:
        from tools.emit_alerts import emit
        firm_logs = []
        for s in base + hold:
            keep = [o for o in s.orders if s.accounts[o.acct]["source"] == "firm"]
            ids = {o.oid for o in keep}
            firm_logs.append(Log(s.sid, keep, [f for f in s.fills if f[1] in ids],
                                 {x: v for x, v in s.accounts.items() if v["source"] == "firm"}))
        kc = tuple(sorted((x, R["k_by_class"][v["kind"]]) for x, v in firm_logs[0].accounts.items()))
        alerts = emit([Index(s, pair=a.pair, amended=a.amended) for s in firm_logs], replace(REFERENCE, k_by_acct=kc), budget=None)
        with open(a.alerts, "w") as f:
            for x in alerts:
                f.write(json.dumps(x) + "\n")
        print(f"{len(alerts)} alerts on the firm's own accounts written to {a.alerts}")
    print(f"written: {a.out}/thresholds.json, calibration_report.json, calibration_report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
