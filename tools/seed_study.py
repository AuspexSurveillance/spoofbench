"""Repeat run_benchmark.py on several seeds and summarise how much the simulated-market results move.

    python tools/seed_study.py [--n 10] [--out results_seeds] [--jobs 2]

Seed j is 20261123 + 100000 * j, so no session seed is shared between runs and j = 0 is the seed of
results/results.json. Each run writes <out>/seed_<j>/results.json; runs already present are kept.
The summary is written to <out>/summary.json and printed. Standard library only (the ranking
experiment inside run_benchmark.py needs numpy and scikit-learn).
"""
import argparse, json, os, subprocess, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BASE_SEED, STEP = 20261123, 100000
TEMPLATES = ("chen", "coscia", "oystacher", "sarao", "lebental")


def pooled(rec, evasive=None):
    d = sum(v[0] for k, v in rec.items() if evasive is None or k.endswith("/evasive") == evasive)
    n = sum(v[1] for k, v in rec.items() if evasive is None or k.endswith("/evasive") == evasive)
    return round(100.0 * d / n, 2)


def one(j, out):
    d = os.path.join(out, f"seed_{j}")
    if not os.path.exists(os.path.join(d, "results.json")):
        subprocess.run([sys.executable, os.path.join(ROOT, "run_benchmark.py"), "--seed", str(BASE_SEED + STEP * j), "--out", d],
                       check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
    return json.load(open(os.path.join(d, "results.json")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--out", default="results_seeds")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(out, exist_ok=True)
    with ThreadPoolExecutor(a.jobs) as ex:
        runs = list(ex.map(lambda j: one(j, out), range(a.n)))
    legit = runs[0]["meta"]["legit_accounts"] * runs[0]["meta"]["test_sessions"]
    rows = {
        "uncalibrated fixed value, completed faithful %": [pooled(R["literal_defaults"]["recall"], False) for R in runs],
        "own 99.5th percentile, completed faithful %": [pooled(R["self_quantile"]["recall"], False) for R in runs],
        "class thresholds, completed faithful %": [pooled(R["class_k"]["recall"], False) for R in runs],
        "class thresholds, completed evasive %": [pooled(R["class_k"]["recall"], True) for R in runs],
        "class thresholds, all completed %": [pooled(R["class_k"]["recall"]) for R in runs],
        "class thresholds, false cases on legitimate accounts": [sum(v for k, v in R["class_k"]["false_cases"].items() if k != "manip-acct") for R in runs],
    }
    for t in TEMPLATES:
        rows[f"class thresholds, {t} %"] = [round(100.0 * R["class_k"]["recall"][t][0] / R["class_k"]["recall"][t][1], 2) for R in runs]
    for t in ("chen", "coscia", "oystacher", "lebental"):
        rows[f"held-out ranking model, {t} %"] = [round(100.0 * R["leave_one_template_out"][t]["model_never_shown_this_template"], 1) for R in runs]
        rows[f"rule on the same pattern, {t} %"] = [round(100.0 * R["leave_one_template_out"][t]["rule"], 1) for R in runs]
    S = dict(meta=dict(seeds=[BASE_SEED + STEP * j for j in range(a.n)], legit_account_sessions=legit),
             rows={k: dict(values=v, mean=round(sum(v) / len(v), 2), min=min(v), max=max(v)) for k, v in rows.items()},
             class_multiple={c: dict(Counter(str(R["class_k"]["k_by_class"][c]) for R in runs)) for c in sorted(runs[0]["class_k"]["k_by_class"])})
    json.dump(S, open(os.path.join(out, "summary.json"), "w"), indent=1)
    for k, v in S["rows"].items():
        print(f"{k:55s} mean {v['mean']:7.2f}   range {v['min']} to {v['max']}")
    print("class multiple chosen, by number of seeds:", S["class_multiple"])
    print("done; see", os.path.join(out, "summary.json"))


if __name__ == "__main__":
    main()
