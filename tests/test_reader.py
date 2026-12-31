"""The CSV reader on files coded as a firm might code them.

    python3 tests/test_reader.py

The published sample is rewritten with FIX side and status codes, text order ids and the firm's own
instrument names. A recoding must give the same alerts; a value that cannot be read must stop the run.
"""
import csv, gzip, json, os, subprocess, sys, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from tools.run_on_csv import InputError, load, params_for, read_orders   # noqa: E402
from tools.emit_alerts import emit, CLASS_K                               # noqa: E402
from spoofbench.detect import Index                                       # noqa: E402

S = os.path.join(ROOT, "data", "sample")
ORDERS, FILLS, CLASSES = (os.path.join(S, n) for n in ("orders_030.csv.gz", "fills_030.csv.gz", "episodes_030.json"))
TMP = tempfile.mkdtemp(prefix="spoofbench_reader_")


def rows(path):
    with gzip.open(path, "rt", newline="") as f:
        rd = csv.DictReader(f)
        return rd.fieldnames, list(rd)


def write(name, cols, data):
    p = os.path.join(TMP, name)
    with gzip.open(p, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(data)
    return p


def alerts(orders, fills, pairs=None, ren=lambda x: x):
    log = load(orders, fills, CLASSES, pairs=pairs)
    out = emit([Index(log)], params_for(log, CLASS_K, 0.1), budget=None)
    return sorted((a["procedure"]["id"], a["account"], ren(a["instrument"]), a["window"]["start"], len(a["events"])) for a in out)


BASE = alerts(ORDERS, FILLS)
assert BASE and any(a[0] == "5.8" for a in BASE), "the sample should raise cross-product alerts"
ocols, orows = rows(ORDERS)
fcols, frows = rows(FILLS)

o = [dict(r, side={"1": "1", "-1": "2"}[r["side"]], status={"C": "4", "R": "5", "F": "2", "X": "0"}[r["status"]]) for r in orows]
assert alerts(write("o_fix.csv.gz", ocols, o), FILLS) == BASE
print("ok FIX side and status codes give the same alerts")

o = [dict(r, side={"1": "Buy", "-1": "SELL"}[r["side"]], oid="ORD-" + r["oid"]) for r in orows]
f = [dict(r, oid="ORD-" + r["oid"]) for r in frows]
po, pf = write("o_text.csv.gz", ocols, o), write("f_text.csv.gz", fcols, f)
assert alerts(po, pf) == BASE
out = os.path.join(TMP, "alerts.jsonl")
subprocess.run([sys.executable, os.path.join(ROOT, "tools", "run_on_csv.py"), "--orders", po, "--fills", pf, "--classes", CLASSES,
                "--out", out], check=True, capture_output=True)
ids = {e["order_id"] for line in open(out) for e in json.loads(line)["events"]}
assert ids and all(i.startswith("ORD-") for i in ids)
print("ok text order ids and sides as words give the same alerts, with the ids written back as given")

ren = {"FUT": "ESH7", "CASH": "SPY"}
o = [dict(r, inst=ren.get(r["inst"], r["inst"])) for r in orows]
po = write("o_names.csv.gz", ocols, o)
back = {v: k for k, v in ren.items()}
assert not any(a[0] == "5.8" for a in alerts(po, FILLS))
assert alerts(po, FILLS, pairs={"ESH7": ("SPY",), "SPY": ("ESH7",)}, ren=lambda x: back.get(x, x)) == BASE
print("ok the cross-product procedure runs on a firm's own instrument names when the pair is given")

for name, change, words in (("unknown status", dict(status="ZZ"), ("row 12", "ZZ")), ("unknown side", dict(side="7"), ("row 12", "side")),
                            ("bad quantity", dict(qty="ten"), ("row 12", "qty"))):
    o = [dict(r) for r in orows]
    o[10].update(change)
    try:
        read_orders(write("o_bad.csv.gz", ocols, o))
        raise AssertionError(name + ": no error")
    except InputError as e:
        assert all(w in str(e) for w in words), str(e)
print("ok a value that cannot be read stops the run and names the row")
f = [dict(r) for r in frows]
f[3]["oid"] = "987654321"
try:
    load(ORDERS, write("f_orphan.csv.gz", fcols, f), CLASSES)
    raise AssertionError("orphan fill: no error")
except InputError as e:
    assert "987654321" in str(e)
print("ok a fill for an order that is not in the orders file is an error")
o = [dict(r) for r in orows[:50]]
o[1]["oid"], o[2]["oid"] = "900121", "00900121"
from tools.run_on_csv import read_fills                                  # noqa: E402
ids = {}
got = read_orders(write("o_zero.csv.gz", ocols, o), ids)
assert len({x.oid for x in got}) == 50 and ids["900121"] != ids["00900121"]
print("ok order ids that differ only by leading zeros stay two orders")
from tools.run_on_csv import parse_pairs                                  # noqa: E402
try:
    parse_pairs("ESH7-SPY")
    raise AssertionError("bad pairs: no error")
except InputError as e:
    assert "ESH7-SPY" in str(e)
print("ok a malformed --pairs is an error that says what is expected")
from spoofbench.detect import Index, Params, detect                       # noqa: E402
from dataclasses import replace as _replace                               # noqa: E402
log0 = load(ORDERS, FILLS, CLASSES)
P0 = _replace(Params(), flip=True, persistent=True, k=0.1)
key = lambda L: sorted((i["acct"], i["proc"], tuple(i["oids"])) for i in L)
assert key(detect([Index(log0)], P0)) == key(detect([Index(log0, pair="first", amended=False)], P0))
wide = [i for i in detect([Index(log0, pair="both", amended=True)], P0) if i["proc"] != "5.2P"]
ids = [(i["acct"], o) for i in wide for o in i["oids"]]
assert wide and len(ids) == len(set(ids)), "an order was counted in two instances"
print("ok the two options are off by default; with both pairings no order is counted twice")
