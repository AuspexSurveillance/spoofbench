# Robustness checks (December 2026)

Three checks added in December 2026. All use the simulated market.
They are reported in the December 2026 revision of the paper.

## 1. Variation across seeds

`python tools/seed_study.py` repeats `run_benchmark.py` on 10 seeds (20261123 plus multiples of 100000). Mean and range over seeds:

- uncalibrated fixed value, completed faithful %: mean 0.0, range 0.0 to 0.0
- own 99.5th percentile, completed faithful %: mean 3.99, range 3.21 to 4.88
- class thresholds, completed faithful %: mean 77.52, range 68.89 to 82.63
- class thresholds, completed evasive %: mean 38.12, range 24.89 to 46.67
- class thresholds, all completed %: mean 66.29, range 56.91 to 72.6
- class thresholds, false cases on legitimate accounts: mean 3.5, range 0 to 8
- class thresholds, chen %: mean 56.22, range 38.91 to 66.61
- class thresholds, coscia %: mean 97.25, range 92.59 to 100.0
- class thresholds, oystacher %: mean 97.33, range 94.92 to 99.19
- class thresholds, sarao %: mean 94.27, range 88.64 to 100.0
- class thresholds, lebental %: mean 41.9, range 35.38 to 55.56
- held-out ranking model, chen %: mean 44.25, range 18.5 to 64.0
- rule on the same pattern, chen %: mean 56.21, range 38.9 to 66.6
- held-out ranking model, coscia %: mean 82.35, range 49.8 to 96.8
- rule on the same pattern, coscia %: mean 97.26, range 92.6 to 100.0
- held-out ranking model, oystacher %: mean 48.51, range 17.3 to 76.7
- rule on the same pattern, oystacher %: mean 97.33, range 94.9 to 99.2
- held-out ranking model, lebental %: mean 8.8, range 0.0 to 21.5
- rule on the same pattern, lebental %: mean 41.9, range 35.4 to 55.6

Class multiple chosen, by number of seeds: basis: 0.02 on 10; exec: 0.2 on 8, 0.3 on 2; mm: 0.2 on 1, 0.3 on 9; prop: 0.05 on 2, 0.1 on 6, 0.2 on 2.

The published tables use the first seed. The uncalibrated value and the own-percentile thresholds find little on every seed.
The class-threshold recall and the held-out ranking results move with the seed; quote them with their range.

## 2. A baseline that is not clean

`python tools/contaminated_baseline.py` treats one manipulating account at a time as a legitimate member of its class
during calibration, so that every case on it counts against the false-case budget.

Clean baseline: class multiples {'basis': 0.02, 'exec': 0.2, 'mm': 0.3, 'prop': 0.1}, 76.3% of completed faithful episodes, 0.93 false cases per 100 legitimate account-sessions.

- M_CHEN_HI (prop): multiple 0.1 -> 0.5, recall 37.8%. With the worst account set aside: M_CHEN_HI set aside (30 of 30 sessions), multiple 0.1, recall 80.0%, 2.04 false cases per 100.
- M_CHEN_LO (prop): multiple 0.1 -> 0.3, recall 57.4%. With the worst account set aside: M_CHEN_LO set aside (10 of 30 sessions), multiple 0.1, recall 80.0%, 2.04 false cases per 100.
- M_COSCIA (prop): multiple 0.1 -> 1.0, recall 12.7%. With the worst account set aside: M_COSCIA set aside (30 of 30 sessions), multiple 0.1, recall 80.0%, 2.04 false cases per 100.
- M_LEB (prop): multiple 0.1 -> 0.5, recall 37.8%. With the worst account set aside: M_LEB set aside (19 of 30 sessions), multiple 0.1, recall 80.0%, 2.04 false cases per 100.
- M_MM_CHEN (mm): multiple 0.3 -> 0.5, recall 73.1%. With the worst account set aside: M_MM_CHEN set aside (12 of 30 sessions), multiple 0.3, recall 76.3%, 0.93 false cases per 100.
- M_MM_LEB (mm): multiple 0.3 -> 0.3, recall 76.3%. With the worst account set aside: M_MM_LEB set aside (3 of 30 sessions), multiple 0.3, recall 76.3%, 0.93 false cases per 100.
- M_OYST (prop): multiple 0.1 -> 2.0, recall 6.7%. With the worst account set aside: M_OYST set aside (30 of 30 sessions), multiple 0.1, recall 80.0%, 2.04 false cases per 100.
- M_SARAO (prop): multiple 0.1 -> 2.0, recall 6.7%. With the worst account set aside: M_SARAO set aside (27 of 30 sessions), multiple 0.1, recall 80.0%, 2.04 false cases per 100.

The set-aside rule on a clean baseline: multiples {'basis': 0.02, 'exec': 0.2, 'mm': 0.2, 'prop': 0.1}, set aside {'basis': [None, 0], 'exec': [None, 0], 'mm': ['MM_SKEW_SLOW_1', 5], 'prop': ['DISC_2', 1]}, recall 80.0%, 2.04 false cases per 100 ({'mm': 6, 'prop': 5}).

One hidden manipulating account in a class raises that class's multiple until the account is no longer flagged.
Setting aside the account with the most unexplained cases, and referring it for review, restored the multiple in every run here.
It was tried on one seed with one contaminating account at a time.

## 3. What the learned detector's recall rests on

`python tools/learned_sensitivity.py` (16 baseline and 10 test sessions, 180 legitimate account-sessions).

Episode rate:

- normal rates (3 to 40 per session), two groups: 1366 of 1409 attempts (96.9%), 0 false cases
- 1 episode(s) per account-session, two groups: 74 of 96 attempts (77.1%), 0 false cases
- 3 episode(s) per account-session, two groups: 219 of 249 attempts (88.0%), 1 false cases
- normal rates, one group: 1367 of 1409 attempts (97.0%), 5 false cases
- 1 episode(s) per account-session, one group: 91 of 96 attempts (94.8%), 2 false cases
- 3 episode(s) per account-session, one group: 234 of 249 attempts (94.0%), 4 false cases

Features:

- all features (43): 96.9% of attempts, 97.6% of completed faithful episodes, 0 false cases, 9 flagged groups with no seeded order
- without the session summaries (35): 96.7% of attempts, 97.6% of completed faithful episodes, 0 false cases, 6 flagged groups with no seeded order
- session summaries only (8): 86.9% of attempts, 93.0% of completed faithful episodes, 2 false cases, 375 flagged groups with no seeded order
- the cancelled orders only: size, time at rest, own fills (22): 94.0% of attempts, 95.6% of completed faithful episodes, 2 false cases, 9 flagged groups with no seeded order
- other side and after the cancel only (13): 90.5% of attempts, 93.5% of completed faithful episodes, 4 false cases, 40 flagged groups with no seeded order

`run_learned.py --tier std` on 3 seeds (results_seeds/learned_seed_*), learned detector / procedures, share of all attempts found and false cases in 540 legitimate account-sessions:

- 97.2% with 2 false cases / 38.8% with 5
- 97.7% with 1 false cases / 40.6% with 3
- 97.2% with 0 false cases / 40.0% with 5

The headline recall assumes episodes that repeat within a 30-minute session, and most of it can be had from the size and
timing of the cancelled orders alone. In every published run the detector's operating threshold is the 0.2 floor.
