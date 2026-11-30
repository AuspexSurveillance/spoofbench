# Score your own detector

This is the path for someone who has a spoofing or layering detector and wants to know how it does on
this benchmark. You write the benchmark out as files, run your detector on them however you like, write
its alerts to a CSV file, and score that file. Python 3.9 or later, no other package. Nothing is sent
anywhere.

## 1. Write the files (about two minutes)

    python tools/make_challenge.py --out challenge --reference

    challenge/train/       30 training sessions: orders_NNN.csv.gz, fills_NNN.csv.gz, accounts.csv
    challenge/train_key/   key_NNN.json: the labels for the training sessions
    challenge/test/        30 test sessions, same files
    challenge/test_key/    the labels for the test sessions
    challenge/reference_alerts.csv   the reference detector's alerts on the test sessions

These are the 60 sessions `run_benchmark.py` uses: one simulated firm with 26 accounts, 30 minutes
per session. The whole set is about 30 MB.

## 2. What your detector may read

Everything in `train/`, `train_key/` and `test/`. Not `test_key/`.

- `orders_NNN.csv.gz`: one row per order the firm entered. The columns are defined in
  `docs/RUN_ON_YOUR_OWN_RECORDS.md` and in `spec/PROCEDURES.md`, section 2. In short: `oid`, `acct`,
  `inst`, `side` (1 buy, -1 sell), `px` in ticks, `qty`, `filled`, `t_in` and `t_out` in seconds,
  `status` (F filled, C cancelled, R replaced, X live at the end), `aggr`, and the state of the book
  when the order was entered (`dist`, `own_same`, `own_opp`, `depth_0` to `depth_8`).
- `fills_NNN.csv.gz`: one row per fill: `t, oid, qty, px, aggressor`.
- `accounts.csv`: `acct, class`. The class is `mm`, `exec`, `prop` or `basis`, as a firm's account
  master would give it. It does not say which accounts manipulate: the manipulating accounts are
  among the `mm` and `prop` accounts, and both of those classes hold more legitimate accounts than
  manipulating ones.

Account ids (`A01` to `A26`) are the same in every session. They are assigned in a random order, so
the id says nothing about the account.

The training key gives, for each training session, every planted episode (account, pattern, start
and end, the spoof-side and genuine-side order ids, whether it completed, whether it is an evasive
variant) and which accounts are legitimate. Use it to train or to choose thresholds.

## 3. Write your alerts

A CSV file with one row per alert, in one of three forms.

Orders (the benchmark's own form, and the one to use if you can):

    sid,acct,oids
    30,A07,761 762 763

A time window, if your detector flags a stretch of an account's activity:

    sid,acct,t_start,t_end
    30,A07,18.9,23.7

The account for the whole session, if that is all your detector says:

    sid,acct
    30,A07

`examples/naive_detector.py` is a short detector that reads `test/` and writes the first form. It is there
to show the formats; it scores badly.

## 4. Score

    python tools/score_alerts.py --key challenge/test_key --alerts my_alerts.csv

Add `--inputs challenge/test` for time-window alerts and `--json out.json` to keep the full result.
On the reference alerts:

    python tools/score_alerts.py --key challenge/test_key --alerts challenge/reference_alerts.csv

    30 sessions, 26 accounts (18 legitimate), 1687 alerts in 160 account-session cases
    completed faithful episodes detected:  76.3%
    completed evasive variants detected:   40.3%
    by pattern (detected/completed): chen 340/618, chen/evasive 17/242, coscia 325/333, ...
    manipulating account-sessions flagged: 155 of 232
    false cases per 100 legitimate account-sessions: 0.93  by class {'prop': 5}

These are the figures in the paper and in `results/results.json` for the per-class configuration.
`tests/test_score.py` checks that scoring from files gives the same numbers as the scoring inside
`run_benchmark.py`.

## 5. The scoring rules

- An alert is true if at least one order it names is a spoof-side order of a planted episode entered
  by the account the alert names. That episode then counts as detected.
- Recall is taken over completed episodes, meaning the genuine order traded. Planted attempts that
  never traded are left out of the denominator. Faithful copies of a pattern and evasive variants
  are reported separately; the headline figure in the paper is the faithful one.
- All alerts on one account in one session are one case, because that is what a reviewer opens. A case
  with no true alert is a false case. The false-case rate is false cases on legitimate accounts per
  100 legitimate account-sessions (18 accounts by 30 sessions here). False cases on a manipulating
  account in a session are listed separately as `manip-acct`.
- A time-window alert is scored as if it named every order that account entered in the window. A long
  window therefore earns episode credit cheaply, so the scorer prints the median window length and you
  should report it with the recall.
- A whole-session alert names no orders. For those the scorer gives only the account-session figures:
  how many account-sessions with a completed episode were flagged, and the false-case rate.

## What this does and does not show

- The market and every account are simulated. A score here says how a detector does on these planted
  patterns among these simulated legitimate accounts. It is not a measure of performance at a firm.
- The labels are public and the seed is fixed, so nothing stops a detector from being fitted to the
  test sessions. Choose your settings on the training sessions and say so when you report a result.
  `--seed` writes a fresh set of sessions if you want one nobody has tuned on.
- The reference figures above come from thresholds chosen per account class on the training sessions
  under a budget of 2 false cases per 100 account-sessions of each class.

If you run it, a usage report is welcome: what you ran, the numbers, and what broke
(https://github.com/AuspexSurveillance/spoofbench/issues).
