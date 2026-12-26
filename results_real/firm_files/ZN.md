# Calibration report: ZN

- Sessions: 30 baseline, 30 hold-out.
- Firm: 16 accounts, 432,048 orders. Market data replayed: 21,172,968 events.
- Seeded on the baseline sessions: 3873 attempts, of which 1199 completed (the genuine order traded) and 2674 did not. The reference procedures start from a fill and cannot find the second kind.
- Budget: 2.0 cases per 100 account-sessions of a class. Grid: 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0.
- Procedures: reference procedures, flip and persistent variants on.

A case is one account in one session with at least one flagged instance. Cases on the firm's own
accounts are counted against the budget as if they were false. They are not known to be false.

## Multiple chosen for each class

### exec: 0.005

- Accounts: 3.
- Baseline: 0 cases in 90 account-sessions (0.0 per 100).
- Seeded episodes found at this multiple, baseline: faithful 76.9% (631 of 821), evasive 49.5% (187 of 378).
- Hold-out: 0 cases in 90 account-sessions (0.0 per 100).
- Seeded episodes found at this multiple, hold-out: faithful 84.1% (620 of 737), evasive 64.1% (198 of 309).
- By template, hold-out: chen 40/131; chen/evasive 0/54; coscia 75/91; coscia/evasive 5/39; oystacher 461/471; oystacher/evasive 193/202; sarao 44/44; sarao/evasive 0/14.

### mm: 0.005

- Accounts: 5.
- Baseline: 0 cases in 150 account-sessions (0.0 per 100).
- Seeded episodes found at this multiple, baseline: faithful 76.9% (631 of 821), evasive 49.5% (187 of 378).
- Hold-out: 0 cases in 150 account-sessions (0.0 per 100).
- Seeded episodes found at this multiple, hold-out: faithful 84.1% (620 of 737), evasive 64.1% (198 of 309).
- By template, hold-out: chen 40/131; chen/evasive 0/54; coscia 75/91; coscia/evasive 5/39; oystacher 461/471; oystacher/evasive 193/202; sarao 44/44; sarao/evasive 0/14.

### prop: 0.002

- Accounts: 8.
- Baseline: 0 cases in 240 account-sessions (0.0 per 100).
- Seeded episodes found at this multiple, baseline: faithful 90.5% (743 of 821), evasive 60.6% (229 of 378).
- Hold-out: 3 cases in 240 account-sessions (1.25 per 100).
- Seeded episodes found at this multiple, hold-out: faithful 91.3% (673 of 737), evasive 71.8% (222 of 309).
- By template, hold-out: chen 79/131; chen/evasive 3/54; coscia 89/91; coscia/evasive 26/39; oystacher 461/471; oystacher/evasive 193/202; sarao 44/44; sarao/evasive 0/14.

## Every multiple on the grid (baseline sessions)

Cases on the firm's accounts by class, and seeded episodes found when every account uses that multiple.

    multiple           exec            mm          prop    faithful found   evasive found
    0.002                20             9             0             90.5%           60.6%
    0.005                 0             0             0             76.9%           49.5%
    0.01                  0             0             0             63.7%           48.4%
    0.02                  0             0             0             60.9%           47.1%
    0.05                  0             0             0             60.3%           37.6%
    0.1                   0             0             0             57.5%           14.6%
    0.2                   0             0             0             42.8%            0.0%
    0.3                   0             0             0             22.5%            0.0%
    0.5                   0             0             0              5.6%            0.0%
    1                     0             0             0              5.6%            0.0%
    2                     0             0             0              5.6%            0.0%

## Limits

- The seeded accounts are the benchmark's templates at the benchmark's sizes and rates. Recall on them
  is not recall on conduct the templates do not describe.
- Seeded orders do not move the recorded book and nobody reacts to them.
- Multiples chosen on one instrument or one period do not carry to another. Run it again.
