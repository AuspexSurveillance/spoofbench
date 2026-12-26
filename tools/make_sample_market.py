"""Write a made-up market and a made-up firm, so that tools/calibrate_on_csv.py can be tried without
buying market data.

    python tools/make_sample_market.py --out sample_calib [--sessions 6] [--seconds 1800] [--seed 7]

For each session it writes
  window_NNN.npz     order-by-order events of an invented market, in the layout tools/prep_dbn.py
                     writes from recorded exchange data (resting orders at the start, then adds,
                     cancels, modifies and fills)
  orders_NNN.csv.gz  the orders of a firm: the benchmark's legitimate accounts, replayed against
  fills_NNN.csv.gz   that market. No manipulating account, no label column.
and once: sessions.csv (the manifest) and classes.csv.

The market is random order flow around a wandering price. It is not recorded data and nothing
measured on it says anything about a real instrument. It exists so that the tool can be run and
tested end to end. Requires numpy.
"""
import argparse, csv, gzip, os, random, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from spoofbench.bench import roster

A, C, M, F = (ord(x) for x in "ACMF")
BUY, SELL = 1, -1


def synth_window(seed, T=1800.0, mid=40000, levels=12, rate=60.0):
    """Resting orders at t=0 and a stream of events, as plain lists.
    A fill (F) names the resting order that traded; the cancel (C) or modify (M) that follows it
    takes the quantity out of the book, as in exchange order-by-order feeds."""
    rng = random.Random(seed)
    book = {BUY: {}, SELL: {}}                  # side -> price -> [[oid, size], ...] in time priority
    where, live = {}, []                        # oid -> (side, price); oids for random choice
    noid = [0]

    def size():
        return max(1, min(80, int(rng.lognormvariate(1.6, 0.9))))

    def best(s):
        b = book[s]
        return (max(b) if s == BUY else min(b)) if b else None

    def rest(s, p, q):
        noid[0] += 1
        o = noid[0]
        book[s].setdefault(p, []).append([o, q])
        where[o] = (s, p)
        live.append(o)
        return o

    def take(o):
        s, p = where.pop(o)
        lv = book[s][p]
        q = next(x[1] for x in lv if x[0] == o)
        lv[:] = [x for x in lv if x[0] != o]
        if not lv:
            del book[s][p]
        return s, p, q

    init = []
    for s in (BUY, SELL):
        for d in range(levels):
            p = mid - 1 - d if s == BUY else mid + d
            for _ in range(rng.randint(3, 6)):
                q = size()
                init.append((rest(s, p, q), s, p, q))
    ev, t = [], 0.0
    while True:
        t += rng.expovariate(rate)
        if t >= T:
            break
        u = rng.random()
        thin = [s for s in (BUY, SELL) if len(book[s]) < 6]
        if u < (0.46 if len(where) < 250 else 0.30) or thin:   # more cancels when the book is deep
            s = rng.choice(thin) if thin else rng.choice((BUY, SELL))
            b, ob = best(s), best(-s)
            if b is None:
                b = (ob - s) if ob is not None else mid
            if ob is not None and (ob - b) * s > 1 and rng.random() < 0.3:
                p = b + s                         # improve the best price inside the spread
            else:
                p = b - s * min(int(rng.expovariate(0.6)), levels - 1)
            q = size()
            ev.append((t, A, s, p, q, rest(s, p, q)))
        elif u < 0.82:
            if not live:
                continue
            i = rng.randrange(len(live))
            o = live[i]
            live[i] = live[-1]
            live.pop()
            if o not in where:
                continue
            s, p, q = take(o)
            ev.append((t, C, s, p, q, o))
        else:
            s = rng.choice((BUY, SELL))           # resting side that is hit
            q = size()
            for _ in range(3):
                p = best(s)
                if p is None or q <= 0:
                    break
                for o, z in list(book[s][p]):
                    if q <= 0:
                        break
                    x = min(q, z)
                    q -= x
                    ev.append((t, F, s, p, x, o))
                    if x == z:
                        take(o)
                        ev.append((t, C, s, p, z, o))
                    else:
                        next(e for e in book[s][p] if e[0] == o)[1] = z - x
                        ev.append((t, M, s, p, z - x, o))
    return init, ev


def save_window(path, init, ev, sid):
    import numpy as np
    np.savez_compressed(path, sym="SAMPLE", day="synthetic", k=sid, tick=1,
                        init_oid=np.array([x[0] for x in init], np.int64), init_side=np.array([x[1] for x in init], np.int8),
                        init_px=np.array([x[2] for x in init], np.int32), init_size=np.array([x[3] for x in init], np.int32),
                        t=np.array([e[0] for e in ev], np.float64), act=np.array([e[1] for e in ev], np.uint8),
                        side=np.array([e[2] for e in ev], np.int8), px=np.array([e[3] for e in ev], np.int32),
                        size=np.array([e[4] for e in ev], np.int32), oid=np.array([e[5] for e in ev], np.int64))


def firm_session(win, seed, T):
    """The legitimate accounts of the benchmark's single-instrument roster, replayed against the window."""
    from spoofbench.replay import ReplaySim
    s = ReplaySim(seed, win, T=T)
    s.agents = [a for a in roster(real=True) if a.truth == "legit"]
    s.run()
    return s


def write_firm(s, orders_path, fills_path, inst=None):
    """inst: instrument name to write in place of the replay's internal label."""
    with gzip.open(orders_path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["oid", "acct", "inst", "side", "px", "qty", "filled", "t_in", "t_out", "status", "aggr",
                    "dist", "own_same", "own_opp"] + [f"depth_{i}" for i in range(9)])
        for o in s.orders:
            w.writerow([o.oid, o.acct, inst or o.inst, o.side, o.px if o.px is not None else "", o.qty, o.filled,
                        f"{o.t_in:.6f}", f"{o.t_out:.6f}", o.status, int(o.aggr), o.dist, o.own_same, o.own_opp] + list(o.depth))
    with gzip.open(fills_path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "oid", "qty", "px", "aggressor"])
        for t, oid, q, px, ag in s.fills:
            w.writerow([f"{t:.6f}", oid, q, px, int(ag)])


def make(out, sessions=6, seconds=1800.0, seed=7):
    import numpy as np
    os.makedirs(out, exist_ok=True)
    rows, classes = [], {}
    for i in range(sessions):
        init, ev = synth_window(seed * 1000 + i, T=seconds)
        wp = os.path.join(out, f"window_{i:03d}.npz")
        save_window(wp, init, ev, i)
        s = firm_session(np.load(wp), seed * 100000 + i, seconds)
        write_firm(s, os.path.join(out, f"orders_{i:03d}.csv.gz"), os.path.join(out, f"fills_{i:03d}.csv.gz"))
        classes.update({a.name: a.kind for a in s.agents})
        rows.append(dict(sid=f"{i:03d}", orders=f"orders_{i:03d}.csv.gz", fills=f"fills_{i:03d}.csv.gz", window=f"window_{i:03d}.npz"))
        print(f"session {i:03d}: {len(ev):,} market events, {len(s.orders):,} firm orders, {len(s.fills):,} fills", flush=True)
    with open(os.path.join(out, "sessions.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, ["sid", "orders", "fills", "window"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out, "classes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["acct", "class"])
        w.writerows(sorted(classes.items()))
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sample_calib")
    ap.add_argument("--sessions", type=int, default=6)
    ap.add_argument("--seconds", type=float, default=1800.0)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    make(a.out, a.sessions, a.seconds, a.seed)
    print(f"written to {a.out}. Next: python tools/calibrate_on_csv.py --manifest {a.out}/sessions.csv --classes {a.out}/classes.csv --out {a.out}/calib")
