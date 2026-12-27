# spoofbench

[![DOI](https://zenodo.org/badge/github/1469433425.svg)](https://doi.org/10.5281/zenodo.25672603)

A seeded benchmark for spoofing and layering surveillance. It plants order sequences taken from
public enforcement documents into a simulated market and into replayed exchange order-by-order
data, runs rule-based detection procedures against them, and measures recall and false alerts.
It also contains the calibration method that the measurements support: thresholds chosen per
account class and per instrument on seeded sessions, under a budget on false cases.

Paper: Allen Yilun Li, "Calibrating Spoofing and Layering Surveillance Without Labelled Cases:
A Seeded Benchmark on Simulated and Recorded Futures Order Books" (2026).
SSRN: https://papers.ssrn.com/abstract=7747058

Archived releases: https://doi.org/10.5281/zenodo.25672603 (always the latest). Version 0.6.0 is
https://doi.org/10.5281/zenodo.25672604.

Maintained by Auspex Surveillance, Inc.: https://auspexsurveillance.com

## Main results

Measured on held-out sessions of a simulated market and of recorded CME order-by-order data for
10-Year Treasury Note (ZN) and E-mini S&P 500 (ES) futures (simulated / ZN / ES):

- An uncalibrated fixed threshold (the starting value in the author's own design specification, not an
  industry default): 0.0% / 0.0% / 2.6% of completed faithful seeded episodes detected.
- Thresholds from each account's own 99.5th percentile: 4.9% / 7.8% / 3.1%.
- Thresholds chosen per account class on seeded sessions: 76.3% / 88.4% / 74.5%, at
  0.93 / 0.62 / 1.25 false cases per 100 legitimate account-sessions.
- Two documented patterns (cancel-then-flip, persistent layering) are missed until the
  procedures are extended.
- A ranking model trained on seeded labels matches the rules on patterns it has seen and
  does not generalize to a held-out pattern.

Recall figures above count episodes that follow the documented pattern. With evasive variants
included, class thresholds find 66.0% / 83.6% / 61.9% of all completed episodes.

Full tables: `FINDINGS.md` (simulated market), `FINDINGS_REAL.md` (all three side by side),
`results/` and `results_real/`. Figure: `docs/fig_sweep.png`.

## Robustness checks (December 2026)

`FINDINGS_ROBUSTNESS.md` has three checks on the simulated market. They qualify the results above.

- Seeds. The tables use one seed. Over ten seeds the class-threshold figure of 76.3% averages 77.5%
  and ranges from 68.9% to 82.6%; the held-out ranking results move by tens of points
  (`tools/seed_study.py`).
- A baseline that is not clean. The class calibration assumes the accounts it is calibrated on are
  legitimate. One hidden manipulating account in the discretionary class raises that class's
  threshold and cuts recall from 76.3% to between 6.7% and 57.4%. Setting aside the account with the
  most unexplained cases, for review, restored the threshold in every run tried
  (`tools/contaminated_baseline.py`).
- The learned detector. Its recall falls from 96.9% to 77.1% of attempts when each manipulating
  account acts once per session, and the size and timing of the cancelled orders alone give 94.0%
  (`tools/learned_sensitivity.py`). In every published run its operating threshold is the 0.2 floor.

On twenty October 2026 days the class thresholds chosen on November days gave 4.5 false cases per
100 legitimate account-sessions on ES, more than twice their budget. Thresholds drift and have to
be re-calibrated.

## v0.5: a learned detector that starts from the cancel

`spoofbench/learned.py` scores groups of orders that an account cancels together, with or without a
fill, using a model trained on the seeded baseline sessions. `FINDINGS_V05.md` has the method, how
it was developed, every result and the limits. Same sessions, same false-case budget as above
(simulated / ZN / ES, test sessions):

- Share of all seeded attempts found, including those in which the genuine order never traded:
  procedures 38.8% / 24.3% / 47.3%; learned detector 97.2% / 99.4% / 76.7%.
- Share of completed faithful episodes (the measure used above): procedures
  76.3% / 88.4% / 74.5%; learned detector 97.7% / 99.6% / 88.7%.
- False cases among legitimate account-sessions: procedures 5 of 540 / 3 of 480 / 2 of 160; learned detector
  2 of 540 / 0 of 480 / 0 of 160.
- Three equities patterns that were never used in training or development (v0.4 sessions):
  trillium 97.6%, hold 99.9%, milrud 87.3% of all attempts
  (procedures: 68.1%, 0.2%, 0.7%).
- A futures pattern left out of training, share of all its attempts found (simulated / ZN / ES):
  chen 85.0% / 65.6% / 42.6%; coscia 100.0% / 100.0% / 89.1%; oystacher 88.1% / 67.5% / 42.6%;
  sarao 90.4% / 94.2% / 80.8%; lebental 66.0% (simulated only).
- Clean test on 20 trading days bought after the detector was published (October 5 to 30, 2026; ZN / ES).
  First ten October days as baseline, last ten as test: learned detector 99.4% / 87.5% of all attempts
  with 0 of 960 / 1 of 320 false cases; procedures 23.7% / 46.9% with 8 of 960 / 1 of 320.
  November as baseline, all of October as test: learned detector 99.4% / 88.2% with
  0 of 1,920 / 2 of 640 false cases; procedures 23.1% / 46.6% with 6 of 1,920 / 29 of 640.
  Without the 0.2 threshold floor the learned detector's false cases on these days were 2.1 to 6.4 per 100.
- What does not work yet. A legitimate account type that is missing from the baseline is flagged in
  nearly every session (stress tier: Scalper 60 of 60, LeggedHedger 56 of 60, BlockWorker 60 of 60;
  the procedures flag 1, 60 and 15). For a pattern left out of training, the thresholds either keep
  recall and lose control of false cases in one ZN run, or hold false cases and lose recall; both
  settings are reported.

All of this is on simulated accounts. Seeded episodes are more regular than real manipulation, so
results for patterns seen in training flatter any trained model.

```
python run_learned.py --tier std        # also: --tier eq, --tier stress
python run_real_learned.py prep DATADIR WINDIR ZN && python run_real_learned.py sim WINDIR RECDIR ZN && python run_real_learned.py eval RECDIR ZN results_v05
python report_v05.py
```

## Run it

    python tests/test_basic.py          # 5 checks, under a minute
    python run_benchmark.py             # 60 simulated sessions, about 2 minutes; writes results/results.json
    python report.py                    # writes results/results.md
    python run_benchmark.py --dump data # also writes every session as CSV (orders, fills) and JSON (labels)
    python tools/make_figures.py        # docs/fig_sweep.pdf and .png

The simulator, templates and rule-based procedures use only the Python standard library (3.9+). The
ranking experiment and the learned detector also need numpy and scikit-learn; the recorded-data replay
and `tools/calibrate_on_csv.py` need numpy. A fixed seed (20261123) reproduces every number on the
simulated market exactly.

## Score your own detector

    python tools/make_challenge.py --out challenge --reference   # the 60 sessions as files, about 2 minutes
    python examples/naive_detector.py challenge/test my_alerts.csv   # or your own detector
    python tools/score_alerts.py --key challenge/test_key --alerts my_alerts.csv

The files your detector reads carry no labels, and the accounts have neutral ids. The labels are in a
separate folder that only the scorer reads. Alerts are a CSV of order ids, time windows or flagged
accounts. Scoring the reference detector's alerts this way gives the paper's figures. File formats and
scoring rules: `docs/SCORE_YOUR_OWN_DETECTOR.md`.

## Specification and alert record (draft)

`spec/PROCEDURES.md` states the procedures, the calibration method and the alert record without
reference to this code, so they can be implemented independently. `spec/alert.schema.json` is the
JSON Schema of an alert and `spec/example_alert.json` is one alert.

    python tools/emit_alerts.py         # one seeded session -> alerts.jsonl, each record checked against the schema
    python tests/test_alerts.py         # 4 checks

To run the procedures on your own order and fill files, see `docs/RUN_ON_YOUR_OWN_RECORDS.md`:

    python tools/run_on_csv.py --orders data/sample/orders_030.csv.gz --fills data/sample/fills_030.csv.gz \
        --classes data/sample/episodes_030.json
    python tests/test_csv.py            # the files flag the same orders as the session they were written from

To choose the multiples for your own accounts, from your order files and recorded market data
(section 5 of the same guide; needs numpy; `python tests/test_calibrate_csv.py` checks it):

    python tools/make_sample_market.py --out sample_calib        # a made-up market and firm to try it on
    python tools/calibrate_on_csv.py --manifest sample_calib/sessions.csv --classes sample_calib/classes.csv --out sample_calib/calib

## Layout

    spoofbench/sim.py        price-time-priority order book, two correlated instruments, background flow
    spoofbench/accounts.py   legitimate account types (the hard negatives)
    spoofbench/templates.py  five manipulation templates and where each pattern fact comes from
    spoofbench/bench.py      account roster, session builder, CSV export
    spoofbench/detect.py     candidate pairing, detection procedures, two variants, calibration, scoring
    spoofbench/replay.py     replay of recorded order-by-order data with a queue-position model
    spoofbench/equities.py   extension set: three equities layering templates, account linking
    spoofbench/learned.py    v0.5 learned detector: pull groups, features, model, out-of-fold thresholds, scoring
    spoofbench/stress.py     v0.5 stress tier: harder legitimate accounts and adaptive manipulation
    spoofbench/challenge.py  the benchmark as label-free files, and scoring of an outside detector's alerts
    run_benchmark.py         all experiments on the simulated market
    run_real.py              replay and experiments on recorded data
    run_equities.py          the extension set on the simulated market
    run_learned.py           v0.5 learned detector against the procedures (tiers std, eq, stress)
    run_real_learned.py      v0.5 learned detector on recorded data
    report_v05.py            results_v05/*.json -> FINDINGS_V05.md
    report.py                results JSON -> Markdown
    tools/get_cme_mbo.py     prices, buys and downloads CME MBO files from Databento (asks before buying)
    tools/prep_dbn.py        cuts a Databento MBO day file into 30-minute session windows
    tools/selfq_floor.py     own-percentile calibration with and without a floor
    tools/diag_flip.py       why flip episodes are missed on a thin book
    tools/diag_hold.py       why the Hold Brothers template is missed (extension set)
    tools/fill_fix.py        test of two changes to the fill-ratio test on recorded-data logs
    tools/make_figures.py    the figure in the paper
    tools/emit_alerts.py     detector output as alert records that follow spec/alert.schema.json
    tools/run_on_csv.py      the procedures on order and fill files in the published CSV format
    tools/calibrate_on_csv.py  chooses the class multiples for a firm's own order files by the seeded method
    tools/make_sample_market.py  a made-up market and firm, to try calibrate_on_csv.py without market data
    tools/firm_files_from_windows.py  a stand-in firm on recorded windows, for the same purpose
    tools/make_challenge.py  writes training and test sessions as files, labels kept apart
    tools/score_alerts.py    scores an alert file against the labels
    tools/seed_study.py      run_benchmark.py on ten seeds, with a summary of the spread
    tools/contaminated_baseline.py  class calibration with one hidden manipulating account
    tools/learned_sensitivity.py    the learned detector by episode rate and by feature group
    tools/report_robustness.py      the three result files above -> FINDINGS_ROBUSTNESS.md
    examples/naive_detector.py  a short detector that shows the file formats
    data/sample/             one exported simulated session

## The benchmark

Market. Either two simulated instruments, each a limit order book driven by background flow whose
market orders respond to displayed imbalance, or a replay of recorded exchange order-by-order data.

Firm. Legitimate accounts built to look like manipulation (market makers including slow
re-quoters and a ladder, execution algorithms, discretionary accounts, basis traders), and
manipulating accounts that each run one template. Only the firm's own orders and fills, with
book features captured at each order entry, are visible to a detector. Every seeded order carries
a hidden label.

Templates and sources (quoted facts and assumptions are in `SOURCES` in `spoofbench/templates.py`):

- chen: In re Tanius Technology, LLC, CFTC Docket No. 22-34 (2022)
- coscia: In re Panther Energy Trading LLC and Coscia, CFTC Docket No. 13-26 (2013)
- oystacher: CFTC v. Oystacher and 3Red Trading LLC, No. 1:15-cv-09196 (N.D. Ill. 2015)
- sarao: CFTC v. Nav Sarao Futures Limited PLC and Sarao (N.D. Ill. 2015)
- lebental: In re Sidney Lebental, CFTC Docket No. 26-01 (2026)

Thirty percent of episodes are evasive variants (smaller, slower), reported separately.

## Extension set: equities layering (v0.4)

Three more templates, from SEC and FINRA documents, run as a separate set so that the five
templates above and every number in the paper stay exactly reproducible:

- trillium: FINRA action against Trillium Brokerage Services, LLC (Sept. 13, 2010)
- hold: In re Hold Brothers On-Line Investment Services, LLC, SEC Admin. Proc. File No. 3-15046 (2012)
- milrud: SEC v. Milrud, No. 15-cv-00237 (D.N.J. 2015), where one account layers and a second takes the fill

    python run_equities.py              # 60 simulated sessions; writes results_ext/results_equities.json and .md
    python tools/diag_hold.py           # which test removes the Hold Brothers episodes

Findings and limits: `FINDINGS_EQ.md`. Quoted facts and assumptions: `SOURCES_EQ` in
`spoofbench/equities.py`. These templates run on the simulated market only.

## catrecon: seeded CAT reporting errors

A second study that reuses the simulated sessions as a broker's order records. It writes the CAT events
the firm would report, plants 19 kinds of labelled reporting error, and scores three controls: the CAT
feedback checks described in the public Industry Member specification, reconciliation against the firm's
own records, and reconciliation against exchange acknowledgements.

    cd catrecon
    python catrecon.py                  # coverage of each error kind by each control; writes catrecon/results/results.json
    python extras.py                    # error rate shown, sampled review, clock offsets; writes catrecon/results/extras.json
    python make_figs.py                 # figures (needs matplotlib)

Paper: Allen Yilun Li, "What CAT Feedback Cannot See: A Seeded Test of Three Controls for Consolidated
Audit Trail Reporting Errors" (2026). The CAT checks are a simplified reimplementation from the public
specification, not the CAT system.
SSRN: https://papers.ssrn.com/abstract=7747778

## Recorded market data

    python tools/get_cme_mbo.py                           # needs a Databento account and API key
    python tools/prep_dbn.py DAYFILE.dbn.zst WINDIR       # one MBO day file -> six 30-minute windows
    python run_real.py sim  WINDIR LOGDIR ES              # replay every window, write one log per window
    python run_real.py eval LOGDIR ES OUTDIR              # all experiments; writes results_real_ES.json
    python report.py OUTDIR/results_real_ES.json

Firm orders in the replay are hypothetical. They queue behind the recorded displayed size and
are filled when the recorded flow would have reached them; they do not change the recorded book
and nobody reacts to them. The market data is licensed and is not part of this repository. The
results files hold aggregate statistics only.

## Limits

- The firm's accounts are simulated. False-case rates on a real firm's flow will differ.
- One author wrote the templates, the rules and their variants, the legitimate accounts and the
  learned detector. Nothing here is validated against a confirmed case.
- Manipulating accounts act 3 to 40 times per 30-minute session, far above the rates in the source
  documents.
- The recorded market does not react to the firm's orders.
- The legitimate accounts and two of the templates use the same lot sizes on every market, so
  comparisons of depth multiples across contracts reflect that design (see `FINDINGS_REAL.md`).
- Template parameters that the source documents do not state are assumptions, listed in `SOURCES`.
- Two contracts, thirty trading days: ten in November 2026, and twenty in October 2026 for the clean test
  and the threshold-drift check. The cross-instrument pattern is tested on the simulated market only.
- A flagged instance is a pattern that warrants review. It is not a finding of intent.

## If you use it

If you run the benchmark against your own detector or data (`docs/SCORE_YOUR_OWN_DETECTOR.md` is the
quickest way), please open a "Usage report" issue and say what you ran and what you found. Reports of things that break are as useful as results.
You can also write to hello@auspexsurveillance.com.

## Citation

See `CITATION.cff`.

## Licence and patent notice

Apache License 2.0; see `LICENSE` and `NOTICE`. Patent pending (U.S. Provisional Applications
No. 64/205,097, filed November 23, 2026, and No. 64/235,082, filed December 26, 2026). Section 3 of the
licence grants users of this code a patent licence.
