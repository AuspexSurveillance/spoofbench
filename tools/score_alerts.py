"""Score a detector's alerts against the benchmark's labels.

    python tools/score_alerts.py --key challenge/test_key --alerts my_alerts.csv [--inputs challenge/test] [--json out.json]

The alert file is a CSV with the columns sid and acct and then one of: oids (order ids separated by
spaces), or t_start and t_end (seconds; needs --inputs), or nothing more (the account is flagged for
the whole session). The rules are in docs/SCORE_YOUR_OWN_DETECTOR.md.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from spoofbench.challenge import load_keys, load_alerts, score_alerts


def report(r):
    L = []
    L.append(f"{r['sessions']} sessions, {r['accounts']} accounts ({r['legit_accounts']} legitimate), {r['alerts']} alerts in {r['cases']} account-session cases")
    if "recall" in r:
        L.append(f"completed faithful episodes detected:  {r['recall_faithful']:.1%}" if r["recall_faithful"] is not None else "no completed faithful episodes")
        if r["recall_evasive"] is not None:
            L.append(f"completed evasive variants detected:   {r['recall_evasive']:.1%}")
        L.append("by pattern (detected/completed): " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in r["recall"].items()))
    else:
        L.append("whole-session alerts: episode recall is not computed")
    L.append(f"manipulating account-sessions flagged: {r['manipulating_account_sessions_flagged']} of {r['manipulating_account_sessions']}")
    L.append(f"false cases per 100 legitimate account-sessions: {r['false_cases_per_100_legit_account_sessions']}"
             + (f"  by class {r['false_cases']}" if r["false_cases"] else ""))
    if r.get("median_window_seconds") is not None:
        L.append(f"median alert window: {r['median_window_seconds']} s (long windows make episode recall easy; report this with it)")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--key", required=True, help="folder of key_NNN.json files, e.g. challenge/test_key")
    ap.add_argument("--alerts", required=True, help="your alert file (CSV)")
    ap.add_argument("--inputs", default=None, help="folder of order files; needed for time-window alerts")
    ap.add_argument("--json", default=None, help="also write the full result here")
    a = ap.parse_args()
    keys = load_keys(a.key)
    try:
        alerts, level = load_alerts(a.alerts, keys, a.inputs)
    except ValueError as e:
        sys.exit(str(e))
    r = score_alerts(keys, alerts, level)
    print(report(r))
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
