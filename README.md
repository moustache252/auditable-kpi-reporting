# Auditable KPI reporting

**Each team drops its monthly file in one folder. Every evening an automation reads what is inside, refuses what is
wrong with a reason anyone can read, and rebuilds the report from the files it accepted.**

A data analyst project in SQL, Python and Power BI, set in a fictional Luxembourg retail bank.
All data is synthetic: no real customer, card or bank appears anywhere in this repository.

![Card spend by month](output/charts/spend_trend.png)

## The business problem

Four teams prepare a file by hand every month: the ledger extract, the card processor settlement file, the
customer export and the fee budget. Someone collects them by e-mail and pastes them into an Excel report.
Nobody can say which file a figure comes from, whether a file was pasted twice, which team has not delivered,
or whether the two systems agree. Customer names sit in the workbook.

## It starts with a folder

```
drop_folder/
  READ_ME_FIRST.md          one page for the person who drops a file
  templates/                an empty example of each of the four files
  1_drop_your_file_here/    the only place a person touches
  2_accepted/               filled by the automation: one folder per team and month
  3_refused/                filled by the automation: the file, and a note that says why
  file_register.csv         one line per file ever dropped
  run_log.csv               one line per daily run
```

The person who drops a file has one thing to do, and the page that says so is
[`drop_folder/READ_ME_FIRST.md`](drop_folder/READ_ME_FIRST.md).

| Team | File, one per month | Needed to publish the month |
|---|---|---|
| Core Banking Operations | Ledger extract | Yes |
| Card Operations | Processor settlement file | Yes |
| Customer Data | Customer export | Yes |
| Finance Controlling | Fee budget (Excel) | No: the month is published, fee income against budget waits |

What the automation does with each file ([`src/intake.py`](src/intake.py)):

1. **Recognises it by its content, not by its name.** `export (3).csv` is a ledger extract because of its columns.
   When the headers were changed, the values still say what the file is (transaction references, card schemes,
   customer numbers), so the refusal can name the right team.
2. **Checks it** before anything is loaded: readable, the expected columns, one finished month, values of the
   right type, no repeated reference, not already received.
3. **Files it.** Accepted: moved to `2_accepted/<file>/<month>/`. Refused: moved to `3_refused/` with a
   `.WHY.txt` note next to it. The note names columns and row numbers, never the content of a cell.
4. **Writes the register**: which team, which month, how many rows, accepted or refused, why, when, and the
   fingerprint of the content.

| A file is refused when | What the note says |
|---|---|
| It is a PDF, a picture, a Word document | This file cannot be read as a table |
| It has no row | The file is empty |
| It is none of the four files | This file does not look like any of the four files the report expects |
| A column is gone | A column is missing: its name |
| The headers were renamed or translated | The headers were changed: expected, and found instead |
| The dates cannot be read | Which column, which rows |
| It holds more than one month | The file mixes several months |
| Its name says one month and its rows another, or the month is not over | The month the rows hold, in words |
| A number or a date column holds something else | Which column, which rows |
| The same reference appears twice in the file | Which rows |
| The same rows were already accepted | This file is already in the report. Nothing was loaded twice |

**Nothing is loaded twice.** The fingerprint is computed on the rows, sorted, so the same data saved under another
name, in another format or in another row order is still a duplicate. A corrected file is accepted as version 2,
and the report reads only the latest accepted version of each team and month. Of the customer exports, which are
snapshots, it reads the last one: 71 files accepted, 54 used. A control on the model (M13) stops the run if two
files ever cover the same team and month.

## One week, replayed

`python replay.py` empties the demonstration folder, delivers seventeen months of history, then drops files day by
day and runs the daily command as if it were each of those evenings. Six of the nine files of the week are wrong
on purpose. Full log: [`output/replay_log.md`](output/replay_log.md). State of the page after each day:
[`output/replay/`](output/replay/).

| Evening of | Dropped | Accepted | Refused, and why | The report shows | Late |
|---|---:|---:|---|---|---|
| Tue 1 Dec 2026 | 2 | 2 | | October 2026 | nobody |
| Wed 2 Dec | 2 | 0 | A PDF. A settlement file named November that holds October rows | October 2026 | nobody |
| Thu 3 Dec | 2 | 1 | The ledger extract dropped a second time | **November 2026** | nobody |
| Fri 4 Dec | 2 | 0 | A budget with translated headers. A lunch rota | November 2026 | nobody |
| Mon 7 Dec | 1 | 0 | A customer export with a column missing | November 2026 | Finance Controlling, 2 days |
| Tue 8 Dec | 0 | 0 | | November 2026 | Finance Controlling, 3 days |

November is published on Thursday evening, as soon as the third file needed is accepted, and the figures move
from 947,388 EUR of card spend (October) to 937,499 EUR (November). The fee budget of November never arrives in
a readable form: the report says so, counts the days, and stops fee income against budget one month earlier
instead of showing a wrong comparison.

## What the page shows

[`output/dashboard.html`](output/dashboard.html) is rebuilt at the end of every run. At the top: the date of the
last update, the number of files accepted for the month, the files late, the files refused. Under each figure:
the file it comes from, the team, and the day it was received.

Three questions are answered on the page, in the Excel report and as tables:

| Question | Answer at the end of the replayed week | Table |
|---|---|---|
| Which team has not delivered its file this month? | Finance Controlling: the fee budget of November 2026, 3 days late, 2 files refused | [`answer_missing_files`](output/tables/answer_missing_files.csv) |
| Where does the gap between the two systems come from? | In November the ledger holds 900.81 EUR more than the processor. 42 payments explain it to the cent: 28 settled in one month and booked in the next (+1,054.43), 8 not booked in the ledger (-242.06), 3 unknown to the processor (+76.44), 3 with a different amount (+12.00) | [`answer_system_gap`](output/tables/answer_system_gap.csv) |
| Which indicator moved the most since last month? | The dispute rate: from 1.15 % to 0.69 % (-39.7 %) | [`answer_kpi_movers`](output/tables/answer_kpi_movers.csv) |

## What the report says about the business

The full text, with every figure, is in [`output/executive_summary.md`](output/executive_summary.md).

| Question | Answer from the data | Evidence |
|---|---|---|
| Can we trust the figures? | The ledger and the processor disagree on 570 of 261,102 card payments. Every euro of difference is explained by a listed break; 120 settled payments are missing in the ledger. | [reconciliation](output/tables/recon_monthly.csv), [break list](output/tables/recon_breaks.csv) |
| Is the data clean? | 27 checks run on every load. At the door: 6 files refused, 1 file late. In the source rows: 4,950 findings, each one repaired, quarantined or reported. The 13 controls on the model pass. | [data quality report](output/data_quality_report.md), [file register](output/tables/file_register.csv) |
| How is the business doing? | Card spend is up 34 % on the same month a year earlier; 81 % of new customers still use their card three months later. | [monthly KPIs](output/tables/kpi_monthly.csv) |
| Where should we look? | Disputes on online marketplaces went from 1.3 % to 4.4 % of payments for two months. Fee income is close to budget, but two opposite effects hide behind the total: more fee per transaction, fewer transactions. | [dispute monitoring](output/tables/dispute_monitoring.csv), [fee variance](output/tables/fee_variance.csv) |
| Did the new onboarding flow work? | Yes: +11.7 points of card activation (95 % CI +6.4 to +17.0, p < 0.001). It does not show that those customers spend more, nor that one segment reacts more than another. | [statistics report](output/statistics_report.md) |

![Reconciliation breaks](output/charts/reconciliation_breaks.png)
![A/B test](output/charts/ab_test.png)
![Dispute monitoring](output/charts/dispute_monitoring.png)
![Fee variance](output/charts/fee_variance.png)

## How it works

```mermaid
flowchart LR
    P[Four teams drop<br>one file a month] --> I{Recognise<br>and check each file}
    I -- refused --> R[(3_refused<br>with a written reason)]
    I -- accepted --> A[(2_accepted<br>and the register)]
    A --> B[Pseudonymise<br>and minimise]
    B --> C[Staging<br>typed, standardised,<br>deduplicated]
    C --> Q[(Quarantine<br>with a reason)]
    C --> D[Star schema<br>1 fact, 3 dimensions]
    D --> E[KPIs, reconciliation,<br>variance, monitoring,<br>three answers]
    E --> F{27 checks}
    F -- a control fails --> S[Run stops,<br>yesterday's report stays]
    F -- all controls pass --> G[Dashboard, Excel report,<br>summaries, Power BI model]
```

A month is published when its three needed files are accepted, and not before. Every row of the warehouse keeps
the name of the file it came from ([`docs/data_lineage.md`](docs/data_lineage.md)).

```bash
pip install -r requirements.txt
python replay.py                              # the demonstration: history, then one week, day by day
python -m unittest discover -s tests -v       # 64 tests
python tests/rerun_changes_nothing.py         # the last day again: no output changes
```

## Run it every day

```bash
python run.py
```

This is the pass of the day: it takes what is waiting in the folder, files it, and rebuilds every output from the
accepted files. With nothing new in the folder, it rebuilds the same report.

**Nothing in this repository is scheduled.** [`docs/run_every_day.md`](docs/run_every_day.md) gives the Windows
Task Scheduler line and the cron line; the daily trigger of the GitHub workflow is written and commented out.
Arming one of them is a decision, not a default.

## What each part shows

| Skill | Where to look |
|---|---|
| Automating a manual reporting process | [`src/intake.py`](src/intake.py) (the drop folder), [`run.py`](run.py) (the daily pass), [`drop_folder/READ_ME_FIRST.md`](drop_folder/READ_ME_FIRST.md) (the page for the users) |
| Answering business questions from the data | [`sql/06_files_and_questions.sql`](sql/06_files_and_questions.sql): who has not delivered, where the gap comes from, what moved most |
| SQL: joins, CTEs, window functions | [`sql/03_kpis.sql`](sql/03_kpis.sql) (`LAG`, rolling `AVG`, year-to-date `SUM`, `DENSE_RANK`, `FIRST_VALUE`), [`sql/01_staging.sql`](sql/01_staging.sql) (`ROW_NUMBER` to remove duplicate loads), [`sql/05_analysis.sql`](sql/05_analysis.sql) (`MEDIAN` over a moving window) |
| Data modelling: star schema | [`sql/02_star_schema.sql`](sql/02_star_schema.sql), [`powerbi/README.md`](powerbi/README.md) |
| Data quality and reconciliation | [`src/quality.py`](src/quality.py), [`sql/04_reconciliation.sql`](sql/04_reconciliation.sql) |
| Applied statistics | [`src/stats.py`](src/stats.py): two-proportion z-test, confidence intervals, sample ratio check, test sensitivity, Holm correction, interaction test, regression with robust errors and cross-validation |
| KPI design | [`docs/kpi_dictionary.md`](docs/kpi_dictionary.md): one definition, one formula, one owner per KPI |
| Dashboards and Power BI | [`powerbi/measures.dax`](powerbi/measures.dax), [`output/dashboard.html`](output/dashboard.html) |
| Replacing manual Excel reporting | [`output/monthly_report.xlsx`](output/monthly_report.xlsx), written by the pipeline |
| Variance analysis | Fee income against budget, split into a volume effect and a rate / mix effect that add up to the total |
| Data protection (GDPR) | [`src/pseudonymise.py`](src/pseudonymise.py), [`docs/data_protection.md`](docs/data_protection.md) |
| Traceability | [`docs/data_lineage.md`](docs/data_lineage.md), [`output/run_manifest.json`](output/run_manifest.json) |
| Telling the story | [`output/executive_summary.md`](output/executive_summary.md): five findings, each with a recommendation |

## How I know the controls work

**At the door.** The replay drops wrong files on purpose, and the tests check each verdict: one test per reason
for refusal, the same rows under another name or in another format, a correction that replaces a file, a file
received after its due date, a team that never delivers.

**In the rows.** The data generator breaks the data on purpose and writes down exactly which rows it broke.
The tests then compare that answer key with what the pipeline found, row by row.

| Defect planted in the source data | Planted | Found | What the pipeline does |
|---|---:|---:|---|
| Rows loaded twice | 180 | 180 | Keeps the most recent load |
| Amount zero or negative | 25 | 25 | Quarantine |
| Date outside the reporting period | 15 | 15 | Quarantine |
| Customer unknown to the CRM | 40 | 40 | Quarantine |
| Channel code that does not exist | 10 | 10 | Quarantine |
| Channel typed in a non-standard way | 4,430 | 4,430 | Standardised |
| Merchant category missing | 250 | 250 | Labelled "Unknown", reported |
| Payment missing in the ledger | 120 | 120 | Listed for investigation |
| Payment missing at the processor | 60 | 60 | Listed for investigation |
| Different amount in the two systems | 90 | 90 | Listed for investigation |
| Settled in one month, booked in the next | 300 | 300 | Listed, month totals explained |
| Two months of abnormal disputes | 2 | 2 | Flagged, no false alarm in 18 months |

64 tests: 44 on the drop folder, 20 on the pipeline.

## What is verified, and what is not

- Verified: the replay runs from an empty folder to the end of the week, and the 64 tests pass after it. In the
  temporary folders of the tests, every reason for refusal is produced by a real file.
- Verified: running the last day a second time changes no file in `output/`, no line of the register and nothing
  in the drop folder (`python tests/rerun_changes_nothing.py`).
- Verified: the dashboard was opened in a browser at the end of the replay, on a wide and on a narrow window,
  and the text on screen matches the tables.
- Not verified: the daily schedule. The Task Scheduler line and the cron line were written and **never run**; no
  task was created anywhere. The scheduled trigger of the GitHub workflow is commented out and has never fired.
- Not verified: a real shared folder (network drive, SharePoint, OneDrive). The replay uses a local folder and
  simulated dates. Files locked by another user, slow synchronisation and access rights were not tested.
- Not verified: the DAX measures. They were written against the model and never executed in Power BI.
- Not done: any warning sent to a team. A refusal is written next to the file and shown on the page; nobody
  receives an e-mail.
- The data is synthetic. No figure describes a real bank.

## Limits

- **The data is synthetic.** The wrong files, the defects and the effects were planted, so the pipeline finds
  what it was built to find. Real files are messier and would need more rules.
- **"Received" means picked up by the run**, not saved by the user. With one run in the evening the two fall on
  the same day. Weekends and public holidays are not taken into account in the due date.
- **A correction is accepted without an approval step.** The corrected file replaces the first one, the register
  keeps both, and the data quality report counts it. A real close process would ask someone to approve a change
  to a month already published.
- **On GitHub the workflow replays the demonstration.** The drop folder is not committed, on purpose, so the
  workflow proves that the code works; it does not read anyone's files.
- **No Power BI report file.** The repository contains the star schema, ready to load, and the DAX measures.
  The report itself is not included.
- **One local engine.** The SQL runs on DuckDB. A few functions (`FILTER`, `EXCLUDE`, `MEDIAN` as a window
  function) would need adapting on another platform.
- **The regression is observational.** It shows what goes together, not what causes what. Only the A/B test,
  where customers were assigned at random, supports a causal statement.

Built with an AI coding assistant (Claude Code). The answer key and the tests are what make the output
something to verify rather than something to trust.

## Author

Mustapha Mohamed Yusuf, data analyst · [LinkedIn](https://www.linkedin.com/in/mustapha-yusuf-84243a217)

© 2026 Mustapha Mohamed Yusuf. All rights reserved. The code is published to be read; please ask before reusing it.
