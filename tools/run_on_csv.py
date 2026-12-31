"""Run the procedures on order and fill files in the published CSV format, without the simulator.

    python tools/run_on_csv.py --orders data/sample/orders_030.csv.gz --fills data/sample/fills_030.csv.gz \
        --classes data/sample/episodes_030.json --out alerts.jsonl

A firm that writes its own orders and fills in this format (spec/PROCEDURES.md, section 2) can run
the reference procedures on them and get alert records that follow spec/alert.schema.json.

--classes   account classes: a JSON file {"accounts": {"ACCT": {"kind": "mm"}, ...}} or a CSV with
            the columns acct,class. Only the class is read.
--k-class   size multiple per class, for example mm=0.3,exec=0.2,prop=0.1,basis=0.02 (the default,
            which is what the seeded calibration chose on the simulated market)
--k         size multiple for accounts with no class (default 0.1)
--thresholds  the thresholds.json written by tools/calibrate_on_csv.py; its multiples replace --k-class
--pairs     related instruments for the cross-product procedure (5.8), for example ESH7:SPY,ZNH7:ZTH7.
            Without it only the sample's FUT and CASH are paired.

Sides may be 1/-1, B/S, BUY/SELL or FIX tag 54 codes; statuses the format's letters (C, R, F, X), their
words, or FIX tag 39 codes; order ids any text. A value that cannot be read stops the run with the file,
row and column named: a file in another coding must not be scanned as if nothing were in it.

This tool applies multiples you give it. It does not choose them. tools/calibrate_on_csv.py chooses
them for your own accounts by the seeded method, from your files and recorded market data.
"""
import argparse, csv, gzip, json, os, sys
from collections import defaultdict
from dataclasses import replace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from spoofbench.detect import Index, Params
from tools.emit_alerts import emit, validate, CLASS_K, SCHEMA


class InputError(ValueError):
    """A file cannot be read as written. The message names the file, the row and the column."""


class Rec:
    """One order as the detectors read it."""
    __slots__ = ("oid", "acct", "inst", "side", "px", "qty", "filled", "t_in", "t_out", "status", "aggr",
                 "dist", "depth", "own_same", "own_opp", "ep", "role")


class Log:
    """One session of a firm's orders and fills."""

    def __init__(self, sid, orders, fills, accounts, correlates=None, ext=None):
        self.sid, self.orders, self.fills, self.accounts = sid, orders, fills, accounts
        self.by_oid = {o.oid: o for o in orders}
        self.T = max([o.t_out for o in orders] + [0.0])
        self.episodes = []
        if correlates:
            self.correlates = correlates             # related instruments for the cross-product procedure
        self.ext = ext or {}                         # internal order number -> the id as written in the file

    def order_id(self, oid):
        return self.ext.get(int(oid), str(oid))


# Side: +1 buy and -1 sell is the format's own coding. FIX tag 54 (1 buy; 2, 5 and 6 sell) and words are read too.
SIDES = {"1": 1, "+1": 1, "-1": -1, "2": -1, "5": -1, "6": -1, "b": 1, "s": -1, "buy": 1, "sell": -1}
# Status letters of the format: C cancelled, R replaced, F filled, X ended otherwise (still live at the end of
# the session, expired, rejected).
STATUS_WORDS = {"c": "C", "cancelled": "C", "canceled": "C", "r": "R", "replaced": "R", "f": "F", "filled": "F",
                "x": "X", "l": "X", "live": "X", "open": "X", "working": "X", "new": "X", "partially filled": "X",
                "expired": "X", "rejected": "X"}
# FIX tag 39, used for the whole column when any value is a digit: there the letter C means expired.
STATUS_FIX = {"0": "X", "1": "X", "A": "X", "E": "X", "6": "X", "2": "F", "4": "C", "5": "R",
              "3": "X", "C": "X", "8": "X", "9": "X"}
ORDER_COLUMNS = ("oid", "acct", "inst", "side", "px", "qty", "filled", "t_in", "t_out", "status", "aggr", "dist",
                 "own_same", "own_opp") + tuple(f"depth_{i}" for i in range(9))
_NUM = {}                                            # order id as written -> internal number, per orders file


def _open(path):
    # utf-8-sig: a byte-order mark written by a spreadsheet must not become part of the first column name
    return (gzip.open(path, "rt", newline="", encoding="utf-8-sig") if path.endswith(".gz")
            else open(path, newline="", encoding="utf-8-sig"))


def _rows(path, columns):
    name = os.path.basename(path)
    with _open(path) as f:
        rd = csv.DictReader(f)
        have = [c.strip() for c in (rd.fieldnames or [])]
        missing = [c for c in columns if c not in have]
        if missing:
            raise InputError(f"{name}: column(s) missing: {', '.join(missing)}")
        rd.fieldnames = have
        for n, r in enumerate(rd, start=2):
            yield f"{name} row {n}", r


def _num(v, where, kind=int):
    try:
        return kind(v)
    except (TypeError, ValueError):
        raise InputError(f"{where}: '{v}' is not a number") from None


def read_orders(path, ids=None):
    """Orders in the published format. Sides and statuses may also be FIX codes or words, and order ids
    may be any text; anything else that cannot be read stops with the file, row and column named.
    ids, if a dict is passed, receives the map from written order id to internal number, for read_fills."""
    rows = list(_rows(path, ORDER_COLUMNS))
    fix = any(r["status"].strip().isdigit() for _, r in rows)
    num = ids if ids is not None else {}
    taken = set(num.values())
    out = []
    for where, r in rows:
        o = Rec()
        key = r["oid"].strip()
        if key in num:
            raise InputError(f"{where}: order id '{key}' appears more than once")
        if key == "":
            raise InputError(f"{where}: the order id is blank")
        # A whole number written plainly keeps its value. Anything else, including "00121" beside "121", is
        # numbered inside and written back as given.
        o.oid = int(key) if (key.isdigit() and str(int(key)) == key and int(key) not in taken) else -(len(num) + 1)
        taken.add(o.oid)
        num[key] = o.oid
        o.acct, o.inst = r["acct"].strip(), r["inst"].strip()
        o.side = SIDES.get(r["side"].strip().lower())
        if o.side is None:
            raise InputError(f"{where}: side '{r['side']}' is not one of 1, -1, B, S, BUY, SELL (or FIX 1, 2, 5, 6)")
        st = r["status"].strip()
        o.status = STATUS_FIX.get(st.upper()) if fix else STATUS_WORDS.get(st.lower())
        if o.status is None:
            raise InputError(f"{where}: status '{st}' is not known; use C, R, F, X, their words, or FIX OrdStatus codes")
        o.px = _num(r["px"], f"{where} px") if r["px"].strip() != "" else None
        o.qty, o.filled = _num(r["qty"], f"{where} qty"), _num(r["filled"], f"{where} filled")
        o.t_in, o.t_out = _num(r["t_in"], f"{where} t_in", float), _num(r["t_out"], f"{where} t_out", float)
        if o.qty <= 0 or not 0 <= o.filled <= o.qty or o.t_out < o.t_in:
            raise InputError(f"{where}: quantity, filled quantity or times are inconsistent "
                             f"(qty {o.qty}, filled {o.filled}, t_in {o.t_in}, t_out {o.t_out})")
        o.aggr, o.dist = bool(_num(r["aggr"], f"{where} aggr")), _num(r["dist"], f"{where} dist")
        o.own_same, o.own_opp = _num(r["own_same"], f"{where} own_same"), _num(r["own_opp"], f"{where} own_opp")
        o.depth = [_num(r[f"depth_{i}"], f"{where} depth_{i}") for i in range(9)]
        o.ep = o.role = None                     # labels, if the file has them, are not read
        out.append(o)
    out.sort(key=lambda o: (o.t_in, o.oid))
    return out


def read_fills(path, ids=None):
    """Fills, in time order. With ids (from read_orders) a fill for an order that is not in the orders file
    is an error; without it, order ids must be whole numbers as in the published sample."""
    out = []
    for where, r in _rows(path, ("t", "oid", "qty", "px", "aggressor")):
        key = r["oid"].strip()
        if ids is not None:
            if key not in ids:
                raise InputError(f"{where}: fill for order id '{key}', which is not in the orders file")
            oid = ids[key]
        else:
            oid = _num(key, f"{where} oid")
        out.append((_num(r["t"], f"{where} t", float), oid, _num(r["qty"], f"{where} qty"), _num(r["px"], f"{where} px"),
                    bool(_num(r["aggressor"], f"{where} aggressor"))))
    out.sort(key=lambda f: f[0])                     # stable: fills at one instant keep the file's order
    return out


def read_classes(path):
    if not path:
        return {}
    if path.endswith(".json"):
        return {a: v["kind"] for a, v in json.load(open(path))["accounts"].items()}
    with _open(path) as f:
        return {r["acct"]: r["class"] for r in csv.DictReader(f)}


def parse_pairs(text):
    """'ESH7:SPY,ZNH7:ZTH7' as {instrument: (related, ...)}, both ways."""
    out = defaultdict(tuple)
    for pair in (text or "").split(","):
        if pair.strip():
            names = [x.strip() for x in pair.split(":")]
            if len(names) != 2 or not all(names):
                raise InputError(f"--pairs: '{pair.strip()}' is not two instruments joined by a colon (for example ESH7:SPY)")
            a, b = names
            out[a] += (b,)
            out[b] += (a,)
    return dict(out)


def load(orders, fills, classes=None, sid="1", pairs=None):
    ids = {}
    o = read_orders(orders, ids)
    kinds = read_classes(classes)
    accounts = {a: dict(kind=kinds.get(a, "unclassified")) for a in sorted({x.acct for x in o})}
    ext = {n: k for k, n in ids.items() if n < 0}
    return Log(sid, o, read_fills(fills, ids), accounts, correlates=pairs, ext=ext)


def params_for(log, k_class, k_default):
    kc = tuple(sorted((a, k_class.get(v["kind"], k_default)) for a, v in log.accounts.items()))
    return replace(Params(), flip=True, persistent=True, k_by_acct=kc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orders", required=True)
    ap.add_argument("--fills", required=True)
    ap.add_argument("--classes", default=None)
    ap.add_argument("--k-class", default=",".join(f"{k}={v}" for k, v in sorted(CLASS_K.items())))
    ap.add_argument("--k", type=float, default=0.1)
    ap.add_argument("--thresholds", default=None)
    ap.add_argument("--pairs", default=None, help="related instruments for the cross-product procedure, "
                    "for example ESH7:SPY,ZNH7:ZTH7 (default: the sample's FUT and CASH)")
    ap.add_argument("--pair", default="first", choices=("first", "last", "both"),
                    help="which fill an order is paired with (default: first, as published)")
    ap.add_argument("--amended", action="store_true", help="read orders withdrawn by cancel/replace as well as cancels")
    ap.add_argument("--out", default="alerts.jsonl")
    a = ap.parse_args()
    k_class = {kv.split("=")[0]: float(kv.split("=")[1]) for kv in a.k_class.split(",") if kv}
    if a.thresholds:
        k_class = {k: float(v) for k, v in json.load(open(a.thresholds))["k_by_class"].items()}
    try:
        log = load(a.orders, a.fills, a.classes, pairs=parse_pairs(a.pairs))
    except (InputError, OSError, EOFError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    insts = {o.inst for o in log.orders}
    if not a.pairs and not ({"FUT", "CASH"} <= insts) and len(insts) > 1:
        print("note: no --pairs given, so the cross-product procedure (5.8) examines no pair of these instruments",
              file=sys.stderr)
    P = params_for(log, k_class, a.k)
    alerts = emit([Index(log, pair=a.pair, amended=a.amended)], P, budget=None)
    if log.ext:                                      # text order ids: written back as the firm wrote them
        for x in alerts:
            for e in x.get("events", []):
                e["order_id"] = log.order_id(e["order_id"])
    schema = json.load(open(SCHEMA))
    bad = [e for x in alerts for e in validate(x, schema)]
    with open(a.out, "w") as f:
        for x in alerts:
            f.write(json.dumps(x) + "\n")
    by = defaultdict(int)
    for x in alerts:
        by[x["account"]] += 1
    print(f"{len(log.orders):,} orders, {len(log.fills):,} fills, {len(log.accounts)} accounts")
    print(f"{len(alerts)} alerts written to {a.out}; schema errors: {len(bad)}")
    for acct, n in sorted(by.items(), key=lambda kv: -kv[1]):
        print(f"  {acct:16s} {n}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
