"""The file path of the seeded calibration (tools/calibrate_on_csv.py) against the same sessions
built in memory.

A made-up market and a made-up firm are written to files (tools/make_sample_market.py). The tool
reads the firm's CSV files, seeds each window and chooses class multiples. The check builds the same
sessions without the CSV round trip, from the simulation objects, and requires
  - the same flagged orders at every multiple of the grid,
  - the same chosen multiples, each the smallest within the budget,
  - no label on any order of the firm, and a label on every seeded spoof order,
  - the same result on a second run.

    python tests/test_calibrate_csv.py
"""
import os, sys, tempfile
from dataclasses import replace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import numpy as np
from spoofbench.detect import Index, detect
from tools import calibrate_on_csv as C
from tools.make_sample_market import make, firm_session
from tools.run_on_csv import read_classes

SESS, SECONDS, SEED = 4, 600.0, 7


def flagged(logs, k):
    out = set()
    for i in detect([Index(s) for s in logs], replace(C.REFERENCE, k=k)):
        s = next(x for x in logs if x.sid == i["sid"])
        for o in i["oids"]:
            x = s.by_oid[o]
            out.add((i["sid"], x.acct, x.side, x.px, x.qty, round(x.t_in, 6)))
    return out


def main():
    d = tempfile.mkdtemp()
    make(d, SESS, SECONDS, SEED)
    rows = C.read_manifest(os.path.join(d, "sessions.csv"))
    kinds = read_classes(os.path.join(d, "classes.csv"))
    R, base, hold = C.calibrate(rows, kinds, seconds=SECONDS)
    R2, _, _ = C.calibrate(rows, kinds, seconds=SECONDS)
    assert R == R2, "two runs differ"
    assert len(base) == 2 and len(hold) == 2

    # the same sessions without the CSV round trip
    mem = []
    for n, r in enumerate(rows):
        win = np.load(r["window"])
        firm = firm_session(win, SEED * 100000 + n, SECONDS)
        seeded = C.seed_window(win, C.SEED + n, SECONDS)
        mem.append(C.combine(r["sid"], firm.orders, firm.fills, kinds, seeded))
    files = base + hold
    for a, b in zip(files, mem):
        assert len(a.orders) == len(b.orders) and len(a.fills) == len(b.fills), "order or fill counts differ"
    for k in C.GRID:
        assert flagged(files, k) == flagged(mem, k), f"flagged orders differ at multiple {k}"

    # labels: none on the firm's orders, one on every seeded spoof order
    for s in files:
        for o in s.orders:
            if s.accounts[o.acct]["source"] == "firm":
                assert o.ep is None and o.role is None
        ids = {x for e in s.episodes for x in e["spoof"]}
        assert ids and all(s.by_oid[x].role == "spoof" for x in ids)
        assert all(v["truth"] == "legit" for v in s.accounts.values() if v["source"] == "firm")

    # each chosen multiple is the smallest on the grid within the budget
    sw = C.sweep([Index(s) for s in mem[:2]], C.GRID)
    firm_accts = sorted(a for a, v in mem[0].accounts.items() if v["source"] == "firm")
    for kd, c in R["classes"].items():
        members = [a for a in firm_accts if kinds.get(a, "unclassified") == kd]
        ok = [k for k in C.GRID if 100.0 * sum(C.firm_cases(sw[k]["cases"], members).values()) / (len(members) * 2) <= C.BUDGET]
        assert c["multiple"] == (ok[0] if ok else C.GRID[-1]), (kd, c["multiple"], ok[:1])
    n_eps = sum(1 for s in files for e in s.episodes if e["spoof"])
    print(f"ok: {SESS} sessions, {sum(len(s.orders) for s in files):,} orders, {n_eps} seeded attempts, "
          f"multiples {R['k_by_class']}")


if __name__ == "__main__":
    main()
