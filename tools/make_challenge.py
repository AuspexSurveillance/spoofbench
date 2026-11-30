"""Write the benchmark as files for testing your own detector.

    python tools/make_challenge.py --out challenge [--reference]

Writes, under the output folder:

    train/       orders and fills for the 30 baseline sessions, and accounts.csv (account, class)
    train_key/   the labels for those sessions, for training or calibrating
    test/        orders and fills for the 30 test sessions, and accounts.csv
    test_key/    the labels for the test sessions; tools/score_alerts.py reads these
    reference_alerts.csv   (with --reference) the reference detector's alerts on the test sessions

The sessions are the ones run_benchmark.py uses (same seed, same order). The input files carry no
labels and the accounts have neutral ids. Takes about three minutes; standard library only.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from spoofbench.bench import make_session
from spoofbench.challenge import (account_ids, write_inputs, write_accounts, write_key, write_alerts,
                                  reference_params, load_keys, load_alerts, score_alerts)
from spoofbench.detect import Index, detect

README = """spoofbench challenge files (seed %(seed)s, %(base)s training and %(test)s test sessions of %(minutes)s minutes)

train/      orders_NNN.csv.gz, fills_NNN.csv.gz for each training session, accounts.csv
train_key/  key_NNN.json: the labels for the training sessions
test/       the same files for the test sessions
test_key/   the labels for the test sessions. Keep your detector away from this folder.

Write your alerts on the test sessions to a CSV file and score it:

    python tools/score_alerts.py --key %(out)s/test_key --alerts my_alerts.csv

File formats and scoring rules: docs/SCORE_YOUR_OWN_DETECTOR.md
The market and every account are simulated.
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="challenge")
    ap.add_argument("--base", type=int, default=30, help="training (baseline) sessions")
    ap.add_argument("--test", type=int, default=30, help="test sessions")
    ap.add_argument("--seed", type=int, default=20261123)
    ap.add_argument("--seconds", type=float, default=1800.0, help="length of each session")
    ap.add_argument("--reference", action="store_true", help="also write the reference detector's alerts")
    a = ap.parse_args()
    t0 = time.time()
    base = [make_session(i, a.seed + i, T=a.seconds) for i in range(a.base)]
    test = [make_session(a.base + i, a.seed + 10000 + i, T=a.seconds) for i in range(a.test)]
    ids = account_ids(test[0].accounts, a.seed)
    for part, sessions in (("train", base), ("test", test)):
        for s in sessions:
            write_inputs(s, os.path.join(a.out, part), ids)
            write_key(s, os.path.join(a.out, part + "_key"), ids)
        write_accounts(sessions[0], os.path.join(a.out, part, "accounts.csv"), ids)
    open(os.path.join(a.out, "README.txt"), "w").write(README % dict(
        seed=a.seed, base=a.base, test=a.test, minutes=round(a.seconds / 60), out=a.out))
    print(f"{a.base} training and {a.test} test sessions written to {a.out}/ in {time.time() - t0:.0f} s")
    if a.reference:
        P, chosen = reference_params([Index(s) for s in base])
        path = os.path.join(a.out, "reference_alerts.csv")
        write_alerts(detect([Index(s) for s in test], P), path, ids)
        keys = load_keys(os.path.join(a.out, "test_key"))
        r = score_alerts(keys, *load_alerts(path, keys))
        print(f"reference detector (size multiple by class {chosen}): {path}")
        print(f"  detected {r['recall_faithful']:.1%} of completed faithful episodes, {r['recall_evasive']:.1%} of evasive variants, "
              f"{r['false_cases_per_100_legit_account_sessions']} false cases per 100 legitimate account-sessions")


if __name__ == "__main__":
    main()
