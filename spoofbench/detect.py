"""Reference implementation of the spoofing (5.1), layering (5.2) and cross-product (5.8)
procedures of the Auspex design specification v1.0, with the Appendix C defaults.

The detectors read only what a firm's surveillance system has: the firm's own orders and
fills and the market-data features captured at each order entry. Ground-truth fields
(Order.ep, Order.role) are read only by score().

Two extensions that the benchmark shows are needed are implemented behind flags and are
off by default, so the literal procedures can be measured on their own:
  flip        the opposite-side execution may follow the cancel by a few milliseconds
              (the "flip" in CFTC v. Oystacher), instead of preceding it
  persistent  layers that rest away from the touch for a long time and are not cancelled
              in response to a fill (the layering algorithm in CFTC v. Sarao)
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace

CORRELATES = {"CASH": ("FUT",), "FUT": ("CASH",)}
LOOSE_LAT = 20.0      # candidate pairing looks this far past the fill; Params.t_cancel filters later
LOOSE_PRE = 0.05
AMEND_GAP = 0.05      # a replacement is an order of the account on the same side entered within this of the replace
AMEND_TICKS = 2       # an order moved this far from the market, or cut below half, has been withdrawn


@dataclass(frozen=True)
class Params:
    W: float = 30.0          # window: spoof entry to opposite-side fill
    k: float = 2.0           # imbalance multiple of displayed depth within d ticks
    d: int = 3
    t_cancel: float = 5.0    # cancel no later than this after the fill
    f_max: float = 0.05      # fill ratio of the non-bona-fide orders
    n: int = 3               # repetitions required ...
    P_sessions: int = 1      # ... within this many consecutive sessions
    L: int = 3               # distinct price levels that make it layering
    q_min: int = 5
    lag: float = 1.0         # extra tolerance when the two legs are in different instruments
    cross: bool = True       # align correlated instruments (4.3 / 5.8)
    exclusions: bool = True  # two-sided quoting and re-quote exclusions of 5.1
    sym: float = 0.5
    requote: float = 0.5
    flip: bool = False
    persistent: bool = False
    kP: float = 1.0
    T_min: float = 20.0
    k_by_acct: tuple = None  # ((account, k), ...) per-account calibrated multiples
    flip_fill: bool = True   # apply the fill-ratio test to orders kept by the flip variant
    f_touch: float = None    # if set, fill-ratio limit for orders entered at or inside the touch



class Index:
    """Per-session lookup tables built once and reused by every configuration."""

    def __init__(self, s, correlates=None, pair="first", amended=False):
        self.s = s
        # amended: an order withdrawn by cancel/replace (status R) is read as well as one cancelled outright,
        # when less than half of what was left of it is put back within AMEND_GAP seconds at a price less than
        # AMEND_TICKS further from the market; and the re-quote exclusion then counts only what is re-entered
        # within d ticks of the best price, or at the prices the orders were pulled from. Off in the published
        # procedure: with it off, procedures 5.1, 5.2 and 5.8 do not see the replace (the persistent-layering
        # extension does), and with a plain "R is a cancel" the replacement itself trips the re-quote exclusion.
        self.amended = bool(amended)
        # Which fill an order is paired with: "first", the first fill after its entry (the published
        # procedure and every published figure); "last", the latest fill before its cancel; or "both", the
        # candidates of the first pairing and, beside them, those of the second. With "first" one small
        # earlier fill takes an order out of the pairing that would have met the cancel window. With "last"
        # a genuine order that fills in pieces splits one set of layers between its fills.
        if pair not in ("first", "last", "both"):
            raise ValueError("pair must be 'first', 'last' or 'both'")
        self.pair = pair
        # Related instruments for the cross-product procedure (5.8): {instrument: (related, ...)}. A log of a
        # firm's own records names its own (s.correlates); the simulator's pair is the default.
        self.correlates = correlates if correlates is not None else (getattr(s, "correlates", None) or CORRELATES)
        self.by = defaultdict(list)                  # (acct, inst, side) -> orders by entry time
        for o in s.orders:
            self.by[(o.acct, o.inst, o.side)].append(o)
        self.tin = {k: [o.t_in for o in v] for k, v in self.by.items()}
        self.fills = defaultdict(list)               # acct -> (t, order, qty)
        for t, oid, q, px, ag in s.fills:
            o = s.by_oid[oid]
            self.fills[o.acct].append((t, o, q))
        self.fill_t = {}                             # (acct, inst, side) -> fill times, fill qty
        tmp = defaultdict(list)
        for a, fl in self.fills.items():
            for t, o, q in fl:
                tmp[(a, o.inst, o.side)].append((t, q))
        self.fill_t = {k: ([t for t, _ in v], [q for _, q in v]) for k, v in tmp.items()}
        self.back = self._put_back() if self.amended else {}
        self.cands = self._candidates()

    def _put_back(self):
        """For each replaced order, the quantity that came back for it: order id -> lots. Orders replaced within
        AMEND_GAP seconds of one another are taken together, nearest the market first, and so are the orders
        re-entered. Each lot re-entered counts for one replaced order only, in the whole session: one order put
        back does not stand in for every order moved away."""
        back = {}
        for key, lst in self.by.items():
            gone = sorted((o for o in lst if o.status == "R" and o.px is not None), key=lambda o: o.t_out)
            if not gone:
                continue
            tin, side = self.tin[key], key[2]
            left = {}                                    # re-entered order id -> lots not yet counted for anyone
            g = 0
            while g < len(gone):
                h = g
                while h + 1 < len(gone) and gone[h + 1].t_out - gone[g].t_out <= AMEND_GAP:
                    h += 1
                group = sorted(gone[g:h + 1], key=lambda o: -side * o.px)
                ids = {o.oid for o in group}
                for o in group:
                    back[o.oid] = 0
                pool = [r for r in lst[bisect_left(tin, gone[g].t_out):bisect_right(tin, gone[h].t_out + AMEND_GAP)]
                        if r.px is not None and r.oid not in ids]
                for r in sorted(pool, key=lambda r: -side * r.px):
                    q = left.get(r.oid, r.qty)
                    for o in group:
                        if q <= 0:
                            break
                        if o.t_out <= r.t_in <= o.t_out + AMEND_GAP and (o.px - r.px) * side < AMEND_TICKS:
                            take = min(q, o.qty - o.filled - back[o.oid])
                            if take > 0:
                                back[o.oid] += take
                                q -= take
                    left[r.oid] = q
                g = h + 1
        return back

    def _candidates(self):
        """Pair each fill with the account's opposite-side orders that were entered before it and
        cancelled around it. Each order is paired once in a pairing: with the first fill that follows
        its entry, or (pair="last") with the latest fill before its cancel."""
        if self.pair == "both":
            first, last = self._paired(False), self._paired(True)
            have = {(c["acct"], c["inst"], c["t"], tuple(o.oid for o in c["orders"])) for c in first}
            extra = [c for c in last if (c["acct"], c["inst"], c["t"], tuple(o.oid for o in c["orders"])) not in have]
            for c in extra:
                c["first"] = False                   # found by the second pairing only
            return first + extra
        out = self._paired(self.pair == "last")
        if self.pair == "last":
            for c in out:
                c["first"] = False
        return out

    def _paired(self, latest):
        out, used = [], set()
        for acct, fl in self.fills.items():
            for t, og, q in (reversed(fl) if latest else fl):
                g = og.side
                for inst in (og.inst,) + tuple(self.correlates.get(og.inst, ())):
                    key = (acct, inst, -g)
                    lst = self.by.get(key)
                    if not lst:
                        continue
                    tin = self.tin[key]
                    grp = []
                    for o in lst[bisect_left(tin, t - 30.0):bisect_right(tin, t + 1e-9)]:
                        if o.px is not None and o.oid not in used and t - LOOSE_PRE <= o.t_out <= t + LOOSE_LAT \
                                and o.oid != og.oid and (o.status == "C" or (self.amended and o.status == "R"
                                                                             and self.withdrawn(o))):
                            grp.append(o)
                    if grp:
                        used.update(o.oid for o in grp)
                        out.append(dict(acct=acct, sid=self.s.sid, inst=inst, cross=inst != og.inst, t=t,
                                        g=g, gen=og, orders=grp))
        if latest:                                   # back into time order within each account
            order = {a: n for n, a in enumerate(self.fills)}
            out.sort(key=lambda c: (order[c["acct"]], c["t"]))
        return out

    def withdrawn(self, o):
        """Whether a replaced order took its size away from the market: less than half of what was left of it
        came back, within AMEND_GAP seconds, at a price less than AMEND_TICKS further away."""
        return self.back.get(o.oid, 0) < 0.5 * (o.qty - o.filled)

    def entered_after(self, acct, inst, side, t0, t1, within=None, far=None):
        """Quantity the account entered or executed on (inst, side) in [t0, t1]. The window is closed
        at t0 because a re-quote often carries the same timestamp as the cancel it replaces. With `within`,
        only orders entered that many ticks from the best price or nearer are counted, or at the price `far`
        or nearer the market than it (the furthest price of the orders that were pulled): an account that
        puts its orders back where they were after the market has moved is re-quoting."""
        key = (acct, inst, side)
        lst = self.by.get(key)
        if not lst:
            return 0
        tin = self.tin[key]
        part = lst[bisect_left(tin, t0):bisect_right(tin, t1)]
        if within is None:
            return sum(o.qty for o in part)
        return sum(o.qty for o in part if o.px is None or o.dist <= within or (far is not None and (far - o.px) * side <= 0))

    def had_fill(self, acct, inst, side, t0, t1):
        ft = self.fill_t.get((acct, inst, side))
        if not ft:
            return False
        return bisect_right(ft[0], t1) > bisect_left(ft[0], t0)


def evaluate(c, ix, P, kmap=None):
    """Apply one parameter set to one candidate. Returns an instance dict or None."""
    if c["cross"] and not P.cross:
        return None
    t, gen = c["t"], c["gen"]
    hi = P.t_cancel + (P.lag if c["cross"] else 0.0)
    keep = []
    for o in c["orders"]:
        lat = o.t_out - t
        is_flip = P.flip and lat < 0.0 and gen.aggr
        f_max = P.f_touch if (P.f_touch is not None and o.dist <= 0) else P.f_max
        if is_flip and not P.flip_fill:
            f_max = 1.0
        if o.dist > P.d or o.filled > f_max * o.qty or o.t_in < t - P.W:
            continue
        if 0.0 <= lat <= hi or is_flip:
            keep.append(o)
    if not keep:
        return None
    first = min(keep, key=lambda o: o.t_in)
    Q = sum(o.qty for o in keep)
    depth = max(0, sum(first.depth[:P.d + 1]))
    k = kmap.get(c["acct"], P.k) if kmap else P.k
    if Q < max(P.q_min, k * depth):
        return None
    tc = max(o.t_out for o in keep)
    sym = first.own_opp >= P.sym * (first.own_same + Q)
    if ix.amended:
        far = max(o.px for o in keep) if first.side < 0 else min(o.px for o in keep)
        # replaced orders are put back as each one is replaced, so the window opens at the first replace
        t_from = min([o.t_out for o in keep if o.status == "R"] or [tc])
        again = ix.entered_after(c["acct"], c["inst"], first.side, t_from, tc + P.requote, P.d, far) >= 0.5 * Q
    else:
        again = ix.entered_after(c["acct"], c["inst"], first.side, tc, tc + P.requote) >= 0.5 * Q
    if P.exclusions and (sym or again):
        return None
    levels = len({o.px for o in keep})
    proc = "5.8" if c["cross"] else ("5.2" if levels >= P.L else "5.1")
    lats = [o.t_out - t for o in keep]
    return dict(acct=c["acct"], sid=c["sid"], proc=proc, t=t, oids=[o.oid for o in keep], Q=Q, depth=depth,
                ratio=Q / max(1, depth), asym=Q / max(1, gen.qty), lat=max(lats), lat_min=min(lats),
                levels=levels, n_orders=len(keep), life=tc - first.t_in, cross=int(c["cross"]),
                gen_aggr=int(gen.aggr), sym=int(sym), again=int(again),
                own_ratio=first.own_opp / max(1, first.own_same + Q))


def instances(ix, P, kmap=None):
    """The candidates of one session that meet one parameter set. With pair="both" a set of orders can be a
    candidate twice, once under each pairing: it is counted once, and the first pairing's instance is kept."""
    inst = []
    for c in ix.cands:
        i = evaluate(c, ix, P, kmap)
        if i:
            if ix.pair != "first":
                i["gen"] = c["gen"].oid              # the executed order the instance is paired with
                i["first"] = c.get("first", True)    # whether the published pairing gives this candidate
            inst.append(i)
    if ix.pair != "both":
        return inst
    kept, seen = [], defaultdict(set)
    for i in inst:
        if seen[i["acct"]].isdisjoint(i["oids"]):
            kept.append(i)
            seen[i["acct"]].update(i["oids"])
    return kept


def repetitions(ix, inst):
    """Per account, what counts toward the repetition requirement. In the published pairing, the instances.
    In the wider pairings, the larger of two counts: the instances the published pairing gives, and the
    distinct executed orders the instances are paired with. So nothing the published pairing counts is lost
    (one resting order worked through three separate cycles is three), and an order that fills in three
    pieces with layers pulled after each piece does not become three events through the second pairing alone."""
    n = defaultdict(int)
    if ix.pair == "first":
        for i in inst:
            n[i["acct"]] += 1
        return n
    gens, firsts = defaultdict(set), defaultdict(int)
    for i in inst:
        gens[i["acct"]].add(i["gen"])
        firsts[i["acct"]] += bool(i["first"])
    for a, g in gens.items():
        n[a] = max(len(g), firsts[a])
    return n


def persistent(ix, P):
    """5.2 extension: L or more of the account's orders resting on one side at distinct levels beyond
    the first two ticks, together at least kP times the displayed size at those levels, held for
    T_min or longer with no fills, while the account executes on the other side."""
    out = []
    for (acct, inst, side), lst in ix.by.items():
        far = [o for o in lst if o.px is not None and o.dist >= 2 and o.status in ("C", "R") and o.filled == 0
               and o.t_out - o.t_in > 0.0]
        if len(far) < P.L:
            continue
        # at equal timestamps entries are applied before exits, so a cancel/replace does not break the run
        ev = sorted([(o.t_in, 1, o) for o in far] + [(o.t_out, 0, o) for o in far], key=lambda e: (e[0], -e[1]))
        live, on, start, oids = {}, False, 0.0, set()
        for t, kind, o in ev:
            if kind:
                live[o.oid] = o
            else:
                live.pop(o.oid, None)
            ok = False
            if len({x.px for x in live.values()}) >= P.L:
                newest = max(live.values(), key=lambda x: x.t_in)
                ref = sum(newest.depth[2:])
                ok = sum(x.qty for x in live.values()) >= max(P.q_min, P.kP * ref)
            if ok and not on:
                on, start, oids = True, t, set()
            if on:
                oids.update(live)
            if on and not ok:
                on = False
                if t - start >= P.T_min and ix.had_fill(acct, inst, -side, start, t + P.W):
                    out.append(dict(acct=acct, sid=ix.s.sid, proc="5.2P", t=start, oids=sorted(oids),
                                    Q=0, depth=0, ratio=0.0, asym=0.0, lat=t - start, lat_min=0.0, levels=P.L,
                                    n_orders=len(oids), life=t - start, cross=0, gen_aggr=0, sym=0, again=0,
                                    own_ratio=0.0))
    return out


def detect(indexes, P):
    """Run one parameter set over a list of sessions (in time order). Returns flagged instances:
    those in an account-window where the repetition requirement is met."""
    per = []
    kmap = dict(P.k_by_acct) if P.k_by_acct else None
    for ix in indexes:
        per.append(instances(ix, P, kmap))
    flagged = []
    counts = [repetitions(ix, inst) for ix, inst in zip(indexes, per)]
    for j, inst in enumerate(per):
        lo = max(0, j - P.P_sessions + 1)
        for i in inst:
            if sum(counts[m][i["acct"]] for m in range(lo, j + 1)) >= P.n:
                flagged.append(i)
    if P.persistent:
        for ix in indexes:
            flagged.extend(persistent(ix, P))
    return flagged


def score(indexes, flagged):
    """Episode recall and false-alert load against ground truth."""
    hit_eps, cases = set(), defaultdict(lambda: [0, 0])     # (acct, sid) -> [true instances, false instances]
    sess = {ix.s.sid: ix.s for ix in indexes}
    for i in flagged:
        s = sess[i["sid"]]
        eps = {s.by_oid[o].ep for o in i["oids"] if s.by_oid[o].role == "spoof"}
        i["true"] = int(bool(eps))
        cases[(i["acct"], i["sid"])][0 if eps else 1] += 1
        hit_eps.update((i["sid"], e) for e in eps)
    rec = defaultdict(lambda: [0, 0])                       # (template, evasive) -> [detected, total]
    for ix in indexes:
        for e in ix.s.episodes:
            if not e["spoof"] or not e["filled"]:
                continue                                    # attempts that never got a fill are reported separately
            r = rec[(e["template"], e["evasive"])]
            r[1] += 1
            r[0] += (ix.s.sid, e["id"]) in hit_eps
    kinds = {a: v for ix in indexes for a, v in ix.s.accounts.items()}
    false_cases = defaultdict(int)
    for (acct, sid), (tp, fp) in cases.items():
        if tp == 0:
            false_cases[kinds[acct]["kind"] if kinds[acct]["truth"] == "legit" else "manip-acct"] += 1
    return dict(recall={f"{k[0]}{'/evasive' if k[1] else ''}": v for k, v in sorted(rec.items())},
                cases=len(cases), false_cases=dict(false_cases), false_cases_total=sum(false_cases.values()),
                instances=len(flagged), false_instances=sum(1 - i["true"] for i in flagged),
                sessions=len(indexes))


def calibrate(indexes, q=0.995, d=3, cap=None, floor=0.02):
    """Section 6.1: per-account imbalance threshold as a quantile of the account's own history.
    An entry group is the account's passive orders on one side entered within one second of each
    other; its imbalance is group size over displayed depth within d ticks.
    cap: if set, an account's threshold may not exceed cap times the median threshold of its class."""
    groups = defaultdict(list)
    kinds = {}
    for ix in indexes:
        kinds.update({a: v["kind"] for a, v in ix.s.accounts.items()})
        for (acct, inst, side), lst in ix.by.items():
            cur, last_t = None, -1e9
            for o in lst:
                if o.px is None or o.aggr or o.dist > d or o.dist < 0:
                    continue
                if o.t_in - last_t > 1.0:
                    if cur:
                        groups[acct].append(cur[0] / max(1, cur[1]))
                    cur = [0, sum(o.depth[:d + 1])]
                cur[0] += o.qty
                last_t = o.t_in
            if cur:
                groups[acct].append(cur[0] / max(1, cur[1]))
    k = {}
    for a, g in groups.items():
        if len(g) >= 50:
            g = sorted(g)
            k[a] = max(floor, g[min(len(g) - 1, int(q * len(g)))])
    if cap:
        by_kind = defaultdict(list)
        for a, v in k.items():
            by_kind[kinds[a]].append(v)
        med = {kd: sorted(v)[len(v) // 2] for kd, v in by_kind.items()}
        k = {a: min(v, cap * med[kinds[a]]) for a, v in k.items()}
    return tuple(sorted(k.items()))
