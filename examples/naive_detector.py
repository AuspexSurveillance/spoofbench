"""A deliberately simple detector, to show the file formats. It is not the reference detector.

    python examples/naive_detector.py challenge/test my_alerts.csv

Rule: flag an order that was cancelled within two seconds of entry, was at least 20 lots, and during
whose life the same account traded on the other side. Reads only the order and fill files.
"""
import csv
import glob
import gzip
import os
import sys
from collections import defaultdict


def session(orders_path):
    sid = int(os.path.basename(orders_path).split("_")[1].split(".")[0])
    orders = list(csv.DictReader(gzip.open(orders_path, "rt", newline="")))
    by_oid = {o["oid"]: o for o in orders}
    fills = defaultdict(list)                       # (acct, inst, side) -> fill times
    with gzip.open(orders_path.replace("orders_", "fills_"), "rt", newline="") as f:
        for r in csv.DictReader(f):
            o = by_oid[r["oid"]]
            fills[(o["acct"], o["inst"], o["side"])].append(float(r["t"]))
    for o in orders:
        t_in, t_out = float(o["t_in"]), float(o["t_out"])
        if o["status"] != "C" or int(o["qty"]) < 20 or t_out - t_in > 2.0:
            continue
        other = str(-int(o["side"]))
        if any(t_in <= t <= t_out for t in fills[(o["acct"], o["inst"], other)]):
            yield sid, o["acct"], o["oid"]


def main(inputs, out):
    n = 0
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sid", "acct", "oids"])
        for path in sorted(glob.glob(os.path.join(inputs, "orders_*.csv.gz"))):
            for sid, acct, oid in session(path):
                w.writerow([sid, acct, oid])
                n += 1
    print(f"{n} alerts written to {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
