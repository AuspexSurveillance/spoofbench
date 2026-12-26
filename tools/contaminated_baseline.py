"""What happens to the per-class multiple when the baseline is not clean.

The class calibration of run_benchmark.py (experiment 4) counts false cases over the accounts of a
class that are known to be legitimate. A firm does not know that in advance. Here one manipulating
account at a time is treated as legitimate during calibration: every case on it counts as a false
case of its class. The multiple is chosen again and scored on the test sessions.

    python tools/contaminated_baseline.py [--base 30] [--test 30] [--seed 20261123] [--out results_ext]

Writes <out>/contaminated_baseline.json and prints a summary. Standard library only.
"""
import argparse, json, os, sys, time
from collections import defaultdict
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from spoofbench.bench import make_session
from spoofbench.detect import Index, Params, detect, score

GRID = (0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0)
BUDGET = 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=int, default=30)
    ap.add_argument("--test", type=int, default=30)
    ap.add_argument("--seed", type=int, default=20261123)
    ap.add_argument("--out", default="results_ext")
    a = ap.parse_args()
    t0 = time.time()
    base = [Index(make_session(i, a.seed + i)) for i in range(a.base)]
    test = [Index(make_session(a.base + i, a.seed + 10000 + i)) for i in range(a.test)]
    accts = base[0].s.accounts
    kinds = {k: v["kind"] for k, v in accts.items()}
    legit = {k for k, v in accts.items() if v["truth"] == "legit"}
    manip = sorted(k for k in accts if k not in legit)
    X = replace(Params(), flip=True, persistent=True)

    cases = {}                                    # k -> (acct, sid) -> [instances without a seed, with a seed]
    for k in GRID:
        fl = detect(base, replace(X, k=k))
        score(base, fl)
        c = defaultdict(lambda: [0, 0])
        for i in fl:
            c[(i["acct"], i["sid"])][i["true"]] += 1
        cases[k] = c

    def choose(kd, extra=None):
        members = [x for x in accts if kinds[x] == kd and x in legit]
        n = (len(members) + (1 if extra else 0)) * len(base)
        for k in GRID:
            fc = sum(1 for (ac, sid), v in cases[k].items() if ac in members and v[1] == 0)
            if extra:
                fc += sum(1 for (ac, sid) in cases[k] if ac == extra)     # every case on it looks false
            if 100.0 * fc / max(1, n) <= BUDGET:
                return k
        return GRID[-1]

    def choose_robust(kd, extra=None):
        """The same budget after setting aside, at each grid value, the one account of the class with
        the most cases that look false. That account is referred for review instead of being calibrated
        away. Returns (k, account set aside at k, its cases)."""
        members = [x for x in accts if kinds[x] == kd and x in legit] + ([extra] if extra else [])
        if len(members) < 2:
            return choose(kd, extra), None, 0
        n = (len(members) - 1) * len(base)
        for k in GRID:
            per = defaultdict(int)
            for (ac, sid), v in cases[k].items():
                if ac in members and (v[1] == 0 or ac == extra):
                    per[ac] += 1
            worst = max(per, key=per.get) if per else None
            fc = sum(per.values()) - (per[worst] if worst else 0)
            if 100.0 * fc / max(1, n) <= BUDGET:
                return k, worst, (per[worst] if worst else 0)
        return GRID[-1], None, 0

    def run(chosen):
        P = replace(X, k_by_acct=tuple(sorted((x, chosen[kinds[x]]) for x in accts)))
        r = score(test, detect(test, P))

        def pooled(evasive):
            d = sum(v[0] for t, v in r["recall"].items() if t.endswith("/evasive") == evasive)
            n = sum(v[1] for t, v in r["recall"].items() if t.endswith("/evasive") == evasive)
            return round(d / n, 3) if n else None

        fl = sum(v for kd, v in r["false_cases"].items() if kd != "manip-acct")
        return dict(k_by_class=dict(chosen), recall_faithful=pooled(False), recall_evasive=pooled(True),
                    recall=r["recall"], false_cases=r["false_cases"],
                    false_per_100=round(100.0 * fl / (len(legit) * len(test)), 2))

    clean = {kd: choose(kd) for kd in sorted(set(kinds.values()))}
    R = dict(meta=dict(seed=a.seed, base_sessions=a.base, test_sessions=a.test, grid=GRID, budget=BUDGET),
             clean=run(clean), contaminated=[])
    print("clean baseline", clean, "faithful", R["clean"]["recall_faithful"], "false/100", R["clean"]["false_per_100"])
    for m in manip:
        ch = dict(clean)
        ch[kinds[m]] = choose(kinds[m], extra=m)
        r = run(ch)
        r.update(account=m, template=accts[m].get("template"), cls=kinds[m], clean_k=clean[kinds[m]], k=ch[kinds[m]])
        own = {t: v for t, v in r["recall"].items() if t.split("/")[0] == accts[m].get("template")}
        r["own_template_recall"] = own
        R["contaminated"].append(r)
        print(f"{m:11s} class {kinds[m]:5s} k {clean[kinds[m]]} -> {ch[kinds[m]]}  faithful {r['recall_faithful']}  evasive {r['recall_evasive']}  false/100 {r['false_per_100']}  own pattern {own}")
    # the same test with the one-account set-aside
    rc = {kd: choose_robust(kd) for kd in sorted(set(kinds.values()))}
    R["robust_clean"] = run({kd: v[0] for kd, v in rc.items()})
    R["robust_clean"]["set_aside"] = {kd: [v[1], v[2]] for kd, v in rc.items()}
    print("set-aside rule, clean baseline", {kd: v[0] for kd, v in rc.items()}, "set aside", R["robust_clean"]["set_aside"],
          "faithful", R["robust_clean"]["recall_faithful"], "evasive", R["robust_clean"]["recall_evasive"],
          "false/100", R["robust_clean"]["false_per_100"], R["robust_clean"]["false_cases"])
    R["robust_contaminated"] = []
    for m in manip:
        ch = {kd: v[0] for kd, v in rc.items()}
        k, worst, nw = choose_robust(kinds[m], extra=m)
        ch[kinds[m]] = k
        r = run(ch)
        r.update(account=m, cls=kinds[m], k=k, set_aside=worst, set_aside_cases=nw, set_aside_is_the_manipulator=(worst == m))
        R["robust_contaminated"].append(r)
        print(f"{m:11s} class {kinds[m]:5s} k {k}  set aside {worst} ({nw} of {len(base)} sessions)  faithful {r['recall_faithful']}  evasive {r['recall_evasive']}  false/100 {r['false_per_100']}")
    R["meta"]["runtime_seconds"] = round(time.time() - t0, 1)
    os.makedirs(a.out, exist_ok=True)
    json.dump(R, open(os.path.join(a.out, "contaminated_baseline.json"), "w"), indent=1, default=str)
    print("done; see", os.path.join(a.out, "contaminated_baseline.json"))


if __name__ == "__main__":
    main()
