"""Write FINDINGS_ROBUSTNESS.md from the three robustness result files.

    python tools/report_robustness.py

Reads results_seeds/summary.json (tools/seed_study.py), results_ext/contaminated_baseline.json
(tools/contaminated_baseline.py) and results_v05/learned_sensitivity.json (tools/learned_sensitivity.py).
"""
import json, os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
S = json.load(open(os.path.join(ROOT, "results_seeds", "summary.json")))
C = json.load(open(os.path.join(ROOT, "results_ext", "contaminated_baseline.json")))
X = json.load(open(os.path.join(ROOT, "results_v05", "learned_sensitivity.json")))
L = ["# Robustness checks (December 2026)", "",
     "Three checks added in December 2026. All use the simulated market.",
     "They are reported in the December 2026 revision of the paper.", "",
     "## 1. Variation across seeds", "",
     f"`python tools/seed_study.py` repeats `run_benchmark.py` on {len(S['meta']['seeds'])} seeds "
     f"({S['meta']['seeds'][0]} plus multiples of 100000). Mean and range over seeds:", ""]
for k, v in S["rows"].items():
    L.append(f"- {k}: mean {v['mean']}, range {v['min']} to {v['max']}")
L += ["", "Class multiple chosen, by number of seeds: " + "; ".join(f"{c}: " + ", ".join(f"{k} on {n}" for k, n in sorted(d.items())) for c, d in S["class_multiple"].items()) + ".", "",
      "The published tables use the first seed. The uncalibrated value and the own-percentile thresholds find little on every seed.",
      "The class-threshold recall and the held-out ranking results move with the seed; quote them with their range.", "",
      "## 2. A baseline that is not clean", "",
      "`python tools/contaminated_baseline.py` treats one manipulating account at a time as a legitimate member of its class",
      "during calibration, so that every case on it counts against the false-case budget.", "",
      f"Clean baseline: class multiples {C['clean']['k_by_class']}, {100 * C['clean']['recall_faithful']:.1f}% of completed faithful episodes, "
      f"{C['clean']['false_per_100']} false cases per 100 legitimate account-sessions.", ""]
rob = {r["account"]: r for r in C["robust_contaminated"]}
for r in C["contaminated"]:
    q = rob[r["account"]]
    L.append(f"- {r['account']} ({r['cls']}): multiple {r['clean_k']} -> {r['k']}, recall {100 * r['recall_faithful']:.1f}%. "
             f"With the worst account set aside: {q['set_aside']} set aside ({q['set_aside_cases']} of {C['meta']['base_sessions']} sessions), "
             f"multiple {q['k']}, recall {100 * q['recall_faithful']:.1f}%, {q['false_per_100']} false cases per 100.")
rc = C["robust_clean"]
L += ["", f"The set-aside rule on a clean baseline: multiples {rc['k_by_class']}, set aside {rc['set_aside']}, "
      f"recall {100 * rc['recall_faithful']:.1f}%, {rc['false_per_100']} false cases per 100 ({rc['false_cases']}).", "",
      "One hidden manipulating account in a class raises that class's multiple until the account is no longer flagged.",
      "Setting aside the account with the most unexplained cases, and referring it for review, restored the multiple in every run here.",
      "It was tried on one seed with one contaminating account at a time.", "",
      "## 3. What the learned detector's recall rests on", "",
      f"`python tools/learned_sensitivity.py` ({X['meta']['base_sessions']} baseline and {X['meta']['test_sessions']} test sessions, "
      f"{X['meta']['legit_account_sessions']} legitimate account-sessions).", "", "Episode rate:", ""]
for r in X["rate"]:
    L.append(f"- {r['name']}: {r['all_attempts'][0]} of {r['all_attempts'][1]} attempts ({r['all_attempts'][2]}%), "
             f"{r['false_cases_legit']} false cases")
L += ["", "Features:", ""]
SEEDED = []
for j in range(10):
    q = os.path.join(ROOT, "results_seeds", f"learned_seed_{j}", "results_learned_std.json")
    if os.path.exists(q):
        SEEDED.append(json.load(open(q)))
for r in X["features"]:
    L.append(f"- {r['name']}: {r['all_attempts'][2]}% of attempts, {r['completed_faithful'][2]}% of completed faithful episodes, "
             f"{r['false_cases_legit']} false cases, {r['false_groups']} flagged groups with no seeded order")
if SEEDED:
    L += ["", f"`run_learned.py --tier std` on {len(SEEDED)} seeds (results_seeds/learned_seed_*), learned detector / procedures, share of all attempts found and false cases in 540 legitimate account-sessions:", ""]
    for R in SEEDED:
        a_, r_ = R["learned"], R["rule"]
        L.append(f"- {100.0 * a_['all_attempts'][0] / a_['all_attempts'][1]:.1f}% with {a_['false_cases_legit']} false cases / "
                 f"{100.0 * r_['all_attempts'][0] / r_['all_attempts'][1]:.1f}% with {r_['false_cases_legit']}")
L += ["", "The headline recall assumes episodes that repeat within a 30-minute session, and most of it can be had from the size and",
      "timing of the cancelled orders alone. In every published run the detector's operating threshold is the 0.2 floor.", ""]
open(os.path.join(ROOT, "FINDINGS_ROBUSTNESS.md"), "w", encoding="utf8").write("\n".join(L))
print("wrote FINDINGS_ROBUSTNESS.md")
