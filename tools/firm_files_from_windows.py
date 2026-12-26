"""Write a stand-in firm on recorded market windows, to try tools/calibrate_on_csv.py on recorded data.

    python tools/firm_files_from_windows.py WINDIR OUTDIR SYM [--hide TEMPLATE:PER_SESSION]

WINDIR holds the windows written by tools/prep_dbn.py (SYM_YYYYMMDD_k.npz). For each window the
benchmark's legitimate accounts are replayed against the recorded book and their orders and fills
are written in the published CSV format, with no label column, as a firm would write its own.
OUTDIR also gets sessions.csv (with a day column) and classes.csv.

--hide chen:30 adds one account, DISC_9, that runs that template at that rate per session and is
written into the firm's files like any other account, classed as prop. It is the test of
calibrate_on_csv.py --set-aside: a firm does not know in advance that one of its accounts manipulates.

The firm is made up; the market is recorded. A real firm needs none of this: it writes its own files.
"""
import csv, glob, os, sys, time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from spoofbench.bench import roster
from spoofbench.templates import Manipulator
from tools.make_sample_market import write_firm


def main(windir, out, sym, hide=None, seed=5150000):
    import numpy as np
    from spoofbench.replay import ReplaySim
    os.makedirs(out, exist_ok=True)
    files = sorted(glob.glob(os.path.join(windir, f"{sym}_*_*.npz")))
    if not files:
        raise SystemExit(f"no {sym}_*.npz window in {windir}")
    days = sorted({os.path.basename(f).split("_")[1] for f in files})
    rows, classes = [], {}
    for f in files:
        b = os.path.basename(f)[:-4]
        day, k = b.split("_")[1], int(b.split("_")[2])
        sid = days.index(day) * 100 + k
        t0 = time.time()
        s = ReplaySim(seed + sid, np.load(f))
        s.agents = [a for a in roster(real=True) if a.truth == "legit"]
        if hide:
            s.agents.append(Manipulator("DISC_9", hide.split(":")[0], int(hide.split(":")[1])))
        s.run()
        op, fp = os.path.join(out, f"orders_{sid:04d}.csv.gz"), os.path.join(out, f"fills_{sid:04d}.csv.gz")
        write_firm(s, op, fp, inst=sym)
        classes.update({a.name: a.kind for a in s.agents})
        rows.append(dict(sid=f"{sid:04d}", day=day, orders=os.path.basename(op), fills=os.path.basename(fp), window=os.path.abspath(f)))
        print(f"{b}: {len(s.ev[0]):,} market events, {len(s.orders):,} firm orders, {time.time() - t0:.0f}s", flush=True)
    with open(os.path.join(out, "sessions.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, ["sid", "day", "orders", "fills", "window"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out, "classes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["acct", "class"])
        w.writerows(sorted(classes.items()))


if __name__ == "__main__":
    hide = sys.argv[sys.argv.index("--hide") + 1] if "--hide" in sys.argv else None
    main(sys.argv[1], sys.argv[2], sys.argv[3], hide)
