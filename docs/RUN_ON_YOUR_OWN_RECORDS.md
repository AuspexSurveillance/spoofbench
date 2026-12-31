# Run the procedures on your own records

Draft. This is the path for a firm that wants to try the procedures on its own orders and fills.
Nothing is sent anywhere: it runs on your machine, with Python 3.9 or later. Sections 1 to 4
need no other package; section 5 needs numpy, to read the market-data window files.

## 1. Write two files

Orders, one row per order, CSV (optionally gzipped), with these columns:

    oid, acct, inst, side, px, qty, filled, t_in, t_out, status, aggr, dist, own_same, own_opp, depth_0 ... depth_8

- `side`: 1 buy, -1 sell. `px`: limit price in ticks, empty for a market order.
- `t_in`, `t_out`: seconds from the start of the session, to the microsecond.
- `status`: F filled, C cancelled, R replaced, X still live at the end.
- `aggr`: 1 if the order executed on entry.
- `dist`: ticks behind the same-side best price at entry (0 at the touch, negative if it improved it).
- `depth_0` to `depth_8`: displayed quantity on the order's side at each of nine price levels from
  the touch at entry, your own orders excluded.
- `own_same`, `own_opp`: your account's own resting quantity within three ticks on the order's side
  and on the other side, at entry.

Fills, one row per fill: `t, oid, qty, px, aggressor`.

The last three groups of order columns come from your market-data feed at the time of each entry.
`data/sample` holds one session in this format. Full definitions are in `spec/PROCEDURES.md`, section 2.

The reader also accepts the codings most order logs already use, and stops on anything else:

- `side` as `B`/`S`, `BUY`/`SELL`, or FIX tag 54 codes (1 buy; 2, 5 and 6 sell).
- `status` as words (`cancelled`, `replaced`, `filled`, `open`, `expired`) or as FIX tag 39 codes. If any
  value in the column is a digit the whole column is read as FIX codes, where 4 is cancelled, 5 replaced,
  2 filled, and C means expired.
- `oid` as any text. Alerts give the ids back as you wrote them.

A value that cannot be read ends the run with the file, the row and the column named. A file in another
coding is never scanned as if it held nothing.

The cross-product procedure (5.8) pairs the sample's `FUT` and `CASH`. For your own instruments, name the
pairs: `--pairs ESH7:SPY,ZNH7:ZTH7`.

An order amended in place is written as two rows: the order up to the amendment, with status R and `t_out`
the time of the amendment, and a new row with an id of its own for the order as amended.

Two options widen what the procedures read. Both are off unless asked for, because the published figures
were measured without them. Calibrate and scan with the same setting.

- `--pair both`: an order is paired with the first fill after its entry, as published, and also with the
  latest fill before its cancel; orders found both ways count once. Toward the repetition requirement an
  account then has the larger of the instances the published pairing gives and the distinct executed orders
  its instances are paired with. Without it, one small fill a few seconds before the
  rest takes the cancelled orders out of the cancel window.
- `--amended`: an order withdrawn by cancel/replace is read by procedures 5.1, 5.2 and 5.8 as well as one
  cancelled outright, when less than half of what was left of it is put back at a price less than two ticks
  further from the market (a lot put back counts for one replaced order only). The re-quote exclusion then
  counts only what is re-entered within `d` ticks of the best price or at the prices the orders were pulled
  from. This option has been tested on hand-built cases only: the benchmark has no legitimate account that
  amends orders, so what it costs in false alerts on such flow is not measured.

## 2. Say which class each account is

A CSV with the columns `acct,class`, where class is `mm` (market maker), `exec` (execution),
`prop` (proprietary or discretionary) or `basis`. Accounts you leave out use the multiple given by `--k`.

## 3. Run

    python tools/run_on_csv.py --orders orders.csv.gz --fills fills.csv.gz --classes classes.csv --out alerts.jsonl

On the sample:

    python tools/run_on_csv.py --orders data/sample/orders_030.csv.gz --fills data/sample/fills_030.csv.gz \
        --classes data/sample/episodes_030.json

    22,744 orders, 8,509 fills, 26 accounts
    49 alerts written to alerts.jsonl; schema errors: 0

## 4. Read the output

One JSON record per alert, following `spec/alert.schema.json`. Each record lists the flagged orders
and the opposite-side order, the book at entry, every test with the value observed and the threshold
in force, the exclusions, the repetition count, the parameters and a one-paragraph narrative built
from those fields.

## 5. Choose the multiples for your own accounts

`run_on_csv.py` applies multiples you give it. `calibrate_on_csv.py` chooses them, by the seeded
method of the paper, from your files and recorded market data. Nothing is sent anywhere.

You need, for each 30-minute session, three files:

- your orders and your fills for that session, in the format of section 1;
- the recorded order-by-order market data of the same instrument for the same 30 minutes, cut by
  `tools/prep_dbn.py` (it reads a Databento MBO day file; any feed with adds, cancels, modifies
  and fills can be written in the same layout). Times in all three count from the session start.

and a manifest, `sessions.csv`, with one row per session: `sid,orders,fills,window`, and a `day`
column if you want the sessions split by day. Then:

    python tools/calibrate_on_csv.py --manifest sessions.csv --classes classes.csv --out calib
    python tools/run_on_csv.py --orders orders.csv.gz --fills fills.csv.gz --classes classes.csv \
        --thresholds calib/thresholds.json

It needs numpy. What it does, session by session: it reads your orders exactly as written; it
replays the recorded book and seeds it with the benchmark's manipulating accounts, at the
benchmark's own order sizes and rates; their orders are hypothetical, queue behind the displayed
quantity and change nothing in the recorded book; and it puts the two together. On the first half of
the sessions it runs the procedures at every multiple of a grid and takes, for each account class,
the smallest multiple at which cases on your own accounts stay within the budget (two per 100
account-sessions unless `--budget` says otherwise). On the second half it applies the chosen
multiples and reports the cases they raise and the share of seeded episodes they find. It writes
`thresholds.json`, `calibration_report.md` and `calibration_report.json`.

To try it without market data, write a made-up market and a made-up firm first:

    python tools/make_sample_market.py --out sample_calib
    python tools/calibrate_on_csv.py --manifest sample_calib/sessions.csv --classes sample_calib/classes.csv --out sample_calib/calib

### A case on your own account is not known to be false

The tool counts every case on one of your accounts against the budget, as if it were false. If one
of your accounts is itself manipulating, its cases raise the multiple of its class until the account
is no longer flagged. `--set-aside` guards against that: at each multiple it sets aside the one
account of each class with the most cases, names it in the report for review, and applies the
budget to the rest. The guard has a cost when the baseline is clean, shown below. Read the list of
accounts with the most cases in the report either way.

### Checked on

`tests/test_calibrate_csv.py` writes a made-up market and firm, and requires that the file path
flags the same orders at every multiple, and chooses the same multiples, as the same sessions built
in memory.

On recorded data the tool was run on the ten trading days of 2 to 13 November 2026 in the ZN
future (CME Globex order-by-order data bought from Databento; 60 half-hour windows, 21,172,968
market events). The firm was a stand-in: the benchmark's 16 legitimate accounts replayed on each
window and written to CSV files (`tools/firm_files_from_windows.py`), 432,048 orders. No real
firm's records have been run through it.

- It chose 0.005 for the execution and market-making classes and 0.002 for the proprietary class.
  These are the values `run_real.py` chose on the same days when everything was built in memory.
- On the five hold-out days those multiples raised no case on the execution and market-making
  accounts and 3 cases in 240 account-sessions on the proprietary accounts (1.25 per 100).
- Of 737 completed faithful seeded episodes on the hold-out days, 620 were found at 0.005 (84.1%)
  and 673 at 0.002 (91.3%). In 2,817 of 3,863 seeded attempts the genuine order never traded;
  these procedures start from a fill and cannot find those.
- A hidden account. One account that runs a seeded sequence in every session was written into the
  firm's own files as an ordinary proprietary account (`firm_files_from_windows.py --hide`), three
  times with three sequences (chen, coscia, oystacher). Without `--set-aside` the proprietary multiple
  rose from 0.002 to 0.01, 0.02 and 0.5, and the hold-out share of faithful episodes found fell from
  91.3% to 73.7%, 68.0% and 6.4%. With `--set-aside`, the account set aside in that class was the
  hidden one in all three runs (flagged in 23, 27 and 30 of the 30 baseline sessions) and the
  multiple returned to 0.002.
- The cost of the guard on a clean baseline. With no hidden account, `--set-aside` set aside a
  legitimate market-making account with 8 cases and lowered the market-making multiple from 0.005 to
  0.002. On the hold-out days that class then had 20 cases in 150 account-sessions, 14 of them on the
  account set aside, where it had none before.

The results of these runs are in `results_real/firm_files/` (JSON for all eight, a readable report for
two). One instrument, ten days, one seed.

## What this does and does not do

- `run_on_csv.py` applies size multiples you give it (`--k-class`, `--k`, or `--thresholds`). The
  defaults are the values the seeded calibration chose on the simulated market. They are not right for your instruments: the paper
  shows the workable value differs by a factor of up to 200 between two futures contracts.
- `run_on_csv.py` does not choose the multiples for you. `calibrate_on_csv.py` does (section 5), and
  it needs recorded order-by-order market data for the same sessions as your records.
- The calibration has been run on files written from the benchmark's own accounts, on a made-up
  market and on recorded ZN data. It has not been run on a real firm's records.
- The calibration takes one instrument at a time, and the learned detector of v0.5 is not part of it.
- `tests/test_csv.py` checks that the sample files, run through this path, flag exactly the same
  orders as the session they were written from.
