"""Two checks on what the learned detector's recall rests on (simulated market, standard roster).

1. Episode rate. The benchmark's manipulating accounts run 3 to 40 episodes per 30-minute session,
   and an account-session becomes a case only when two of its pull groups score above the threshold.
   Here the detector is trained on the normal roster and tested on sessions in which every
   manipulating account runs a fixed, low number of episodes per session.
2. Features. The detector is refitted on parts of its feature set: without the summaries of the
   account's whole session, on those summaries alone, on the cancelled orders alone (size against
   the book, time at rest, their own fills), and on the other-side and after-cancel features alone.

    python tools/learned_sensitivity.py [--base 16] [--test 10] [--seed 20261123] [--out results_v05] [--jobs 2]

Writes <out>/learned_sensitivity.json and prints a summary. Needs numpy and scikit-learn.
"""
import argparse, json, os, sys, time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from spoofbench.sim import Sim
from spoofbench.bench import roster, Session
from spoofbench.learned import Detector, featurize, evaluate, USE, CORE, WAVE, CTX, GROUPS


def _one(a):
    sid, seed, rate = a
    sim = Sim(seed, T=1800.0)
    agents = roster()
    if rate:
        for ag in agents:
            if hasattr(ag, "per_session"):
                ag.per_session = rate
    sim.agents = agents
    sim.run()
    return featurize(Session(sid, sim, agents))


def build(n, sid0, seed0, rate, jobs):
    args = [(sid0 + i, seed0 + i, rate) for i in range(n)]
    if jobs > 1:
        with Pool(jobs) as p:
            return p.map(_one, args)
    return [_one(a) for a in args]


def frac(v):
    return [v[0], v[1], round(100.0 * v[0] / v[1], 1) if v[1] else None]


def summary(det, recs, name):
    p, rows = det.score(recs)
    r, _ = evaluate(recs, det.flag(rows, p), name)
    return dict(name=name, all_attempts=frac(r["all_attempts"]), completed_faithful=frac(r["completed_faithful"]),
                completed_evasive=frac(r["completed_evasive"]), false_cases_legit=r["false_cases_legit"],
                false_per_100=r["false_cases_per_100_legit_account_sessions"], false_groups=r["false_instances"],
                thresholds=det.thr, budget_thresholds={k: round(v, 3) for k, v in det.thr_budget.items()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=int, default=16)
    ap.add_argument("--test", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20261123)
    ap.add_argument("--out", default="results_v05")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    t0 = time.time()
    base = build(a.base, 0, a.seed, None, a.jobs)
    test = build(a.test, a.base, a.seed + 10000, None, a.jobs)
    low = {r: build(a.test, a.base + 100 * r, a.seed + 20000 + 1000 * r, r, a.jobs) for r in (1, 3)}
    R = dict(meta=dict(seed=a.seed, base_sessions=a.base, test_sessions=a.test, floor=Detector().floor,
                       legit_account_sessions=sum(v["truth"] == "legit" for v in test[0]["accounts"].values()) * a.test))
    show = lambda r: print(f"{r['name']:58s} all {r['all_attempts']}  completed faithful {r['completed_faithful']}  false/100 {r['false_per_100']}  groups without a seed {r['false_groups']}")

    full = Detector().fit(base)
    R["rate"] = [summary(full, test, "normal rates (3 to 40 per session), two groups")]
    for r, recs in low.items():
        R["rate"].append(summary(full, recs, f"{r} episode(s) per account-session, two groups"))
    one = Detector(n=1).fit(base)
    R["rate"].append(summary(one, test, "normal rates, one group"))
    for r, recs in low.items():
        R["rate"].append(summary(one, recs, f"{r} episode(s) per account-session, one group"))
    for r in R["rate"]:
        show(r)

    own = [f for f in USE if f in GROUPS["size against the displayed book"] + GROUPS["time at rest"] + GROUPS["executions on these orders"]]
    other = [f for f in USE if f in GROUPS["the account's interest and executions on the other side"] + GROUPS["what the account did on this side afterwards"]]
    sets = [("all features", USE), ("without the session summaries", CORE + WAVE), ("session summaries only", CTX),
            ("the cancelled orders only: size, time at rest, own fills", own),
            ("other side and after the cancel only", other)]
    R["features"] = []
    for name, fs in sets:
        d = full if fs is USE else Detector(feats=fs).fit(base)
        r = summary(d, test, f"{name} ({len(fs)})")
        r["features"] = list(fs)
        R["features"].append(r)
        show(r)
    R["meta"]["runtime_seconds"] = round(time.time() - t0, 1)
    os.makedirs(a.out, exist_ok=True)
    json.dump(R, open(os.path.join(a.out, "learned_sensitivity.json"), "w"), indent=1, default=str)
    print("done; see", os.path.join(a.out, "learned_sensitivity.json"))


if __name__ == "__main__":
    main()
