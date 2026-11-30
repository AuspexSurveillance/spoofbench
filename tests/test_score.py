"""Run with: python -m pytest tests  (or python tests/test_score.py)"""
import csv, gzip, os, re, sys, tempfile
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from spoofbench.bench import make_session
from spoofbench.detect import Index, detect, score
from spoofbench.challenge import (account_ids, write_inputs, write_accounts, write_key, write_alerts,
                                  reference_params, load_keys, load_alerts, score_alerts)

SEED = 20261123
_cache = {}


def _setup():
    """Two training and two test sessions written to a temporary folder, with the reference alerts."""
    if _cache:
        return _cache
    d = tempfile.mkdtemp(prefix="spoofbench_score_")
    base = [make_session(i, SEED + i) for i in range(2)]
    test = [make_session(2 + i, SEED + 10000 + i) for i in range(2)]
    ids = account_ids(test[0].accounts, SEED)
    for part, ss in (("train", base), ("test", test)):
        for s in ss:
            write_inputs(s, os.path.join(d, part), ids)
            write_key(s, os.path.join(d, part + "_key"), ids)
        write_accounts(ss[0], os.path.join(d, part, "accounts.csv"), ids)
    P, _ = reference_params([Index(s) for s in base])
    idx = [Index(s) for s in test]
    flagged = detect(idx, P)
    write_alerts(flagged, os.path.join(d, "reference_alerts.csv"), ids)
    _cache.update(d=d, test=test, idx=idx, flagged=flagged, ids=ids, keys=load_keys(os.path.join(d, "test_key")))
    return _cache


def test_input_files_carry_no_labels_and_no_account_names():
    c = _setup()
    names = set(c["test"][0].accounts)
    for part in ("train", "test"):
        folder = os.path.join(c["d"], part)
        for f in sorted(os.listdir(folder)):
            text = (gzip.open if f.endswith(".gz") else open)(os.path.join(folder, f), "rt").read()
            header = text.split("\n", 1)[0].split(",")
            assert "ep" not in header and "role" not in header and "truth" not in header and "template" not in header
            assert not any(n in text for n in names), f
    accts = [r["acct"] for r in csv.DictReader(open(os.path.join(c["d"], "test", "accounts.csv")))]
    assert len(accts) == len(names) and all(re.fullmatch(r"A\d\d", a) for a in accts)
    # the manipulating accounts are not grouped together at one end of the id range
    manip = sorted(int(c["ids"][n][1:]) for n, a in c["test"][0].accounts.items() if a["truth"] == "manip")
    assert manip != list(range(manip[0], manip[0] + len(manip)))


def test_scoring_from_files_matches_the_scoring_in_the_benchmark():
    c = _setup()
    inside = score(c["idx"], c["flagged"])
    alerts, level = load_alerts(os.path.join(c["d"], "reference_alerts.csv"), c["keys"])
    outside = score_alerts(c["keys"], alerts, level)
    assert level == "orders" and len(c["flagged"]) > 0
    for k in ("recall", "cases", "false_cases", "false_cases_total", "sessions"):
        assert outside[k] == inside[k], k
    assert outside["alerts"] == inside["instances"] and outside["false_alerts"] == inside["false_instances"]


def test_time_windows_and_whole_session_alerts():
    c = _setup()
    d, keys, ids = c["d"], c["keys"], c["ids"]
    by_oid = {s.sid: s.by_oid for s in c["test"]}
    with open(os.path.join(d, "windows.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sid", "acct", "t_start", "t_end"])
        for i in c["flagged"]:
            ts = [by_oid[i["sid"]][o].t_in for o in i["oids"]]
            w.writerow([i["sid"], ids[i["acct"]], f"{min(ts) - 1e-6:.6f}", f"{max(ts) + 1e-6:.6f}"])
    alerts, level = load_alerts(os.path.join(d, "windows.csv"), keys, os.path.join(d, "test"))
    win = score_alerts(keys, alerts, level)
    ref = score_alerts(keys, *load_alerts(os.path.join(d, "reference_alerts.csv"), keys))
    assert level == "windows" and win["median_window_seconds"] is not None
    assert all(win["recall"][k][0] >= ref["recall"][k][0] for k in ref["recall"])      # a window names at least the same orders
    with open(os.path.join(d, "accounts_only.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sid", "acct"])
        for sid, k in keys.items():
            for acct in sorted({e["acct"] for e in k["episodes"] if e["spoof"] and e["filled"]}):
                w.writerow([sid, acct])
    alerts, level = load_alerts(os.path.join(d, "accounts_only.csv"), keys)
    r = score_alerts(keys, alerts, level)
    assert level == "account-sessions" and "recall" not in r
    assert r["manipulating_account_sessions_flagged"] == r["manipulating_account_sessions"] > 0
    assert r["false_cases_total"] == 0


def test_bad_alert_files_are_refused_and_wrong_accounts_earn_nothing():
    c = _setup()
    d, keys = c["d"], c["keys"]
    sid = sorted(keys)[0]
    legit = next(a for a, v in keys[sid]["accounts"].items() if v["truth"] == "legit")
    spoof_oid = next(o for o, lab in keys[sid]["order_labels"].items() if lab[1] == "spoof")
    p = os.path.join(d, "bad.csv")
    open(p, "w").write("sid,acct,oids\n%d,NOPE,1\n" % sid)
    try:
        load_alerts(p, keys)
        assert False, "an unknown account should be refused"
    except ValueError:
        pass
    open(p, "w").write("sid,acct,oids\n%d,%s,%s\n" % (sid, legit, spoof_oid))      # a spoof order named under another account
    r = score_alerts(keys, *load_alerts(p, keys))
    assert r["false_alerts"] == 1 and r["false_cases_total"] == 1 and sum(v[0] for v in r["recall"].values()) == 0


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
            print("ok", k)
