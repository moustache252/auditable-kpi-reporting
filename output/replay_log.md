# Replay: one week of drops, and the report after each day

Written by `python replay.py`. Synthetic files, simulated dates: the daily command is run as if it were each of these evenings at 19:00.

Before the week starts: 68 files already delivered and accepted, four a month from June 2025 to October 2026.

| Day | Dropped | Accepted | Refused | The report shows | Card spend of that month | November 2026 files in | Late |
|---|---:|---:|---:|---|---:|---:|---|
| Tuesday 1 December 2026 | 2 | 2 | 0 | October 2026 | 947,388 EUR | 2 of 4 | nobody |
| Wednesday 2 December 2026 | 2 | 0 | 2 | October 2026 | 947,388 EUR | 2 of 4 | nobody |
| Thursday 3 December 2026 | 2 | 1 | 1 | November 2026 | 937,499 EUR | 3 of 4 | nobody |
| Friday 4 December 2026 | 2 | 0 | 2 | November 2026 | 937,499 EUR | 3 of 4 | nobody |
| Monday 7 December 2026 | 1 | 0 | 1 | November 2026 | 937,499 EUR | 3 of 4 | Finance Controlling (2 d) |
| Tuesday 8 December 2026 | 0 | 0 | 0 | November 2026 | 937,499 EUR | 3 of 4 | Finance Controlling (3 d) |

## Tuesday 1 December 2026

Core Banking Operations and Customer Data deliver November.

| File dropped | Verdict | Recognised as | What the automation says |
|---|---|---|---|
| `Customers nov.xlsx` | ACCEPTED | Customer export, November 2026 | 8,000 rows, filed in 2_accepted/crm/2026-11/ |
| `export (3).csv` | ACCEPTED | Ledger extract, November 2026 | 19,459 rows, filed in 2_accepted/core_ledger/2026-11/. 2 rows dated outside November 2026: left to the row controls. |

After the run: the report is published up to **October 2026**, built from 52 accepted files (275,708 rows in the fact table, 556 reconciliation breaks listed). November 2026: 2 of 4 files accepted.
- Waiting for Card Operations (Processor settlement file), due on 5 December 2026.
- Waiting for Finance Controlling (Fee budget), due on 5 December 2026.

## Wednesday 2 December 2026

Card Operations exports the wrong month. Finance sends a PDF.

| File dropped | Verdict | Recognised as | What the automation says |
|---|---|---|---|
| `Budget Nov 2026.pdf` | REFUSED | Fee budget (file name only) | This file cannot be read as a table: it is a PDF. |
| `settlement_2026-11.csv` | REFUSED | Processor settlement file, October 2026 | The name of the file says November 2026, but its rows are dated October 2026. |

After the run: the report is published up to **October 2026**, built from 52 accepted files (275,708 rows in the fact table, 556 reconciliation breaks listed). November 2026: 2 of 4 files accepted.
- Waiting for Card Operations (Processor settlement file), due on 5 December 2026. Last file refused, 2026-12-02: The name of the file says November 2026, but its rows are dated October 2026.
- Waiting for Finance Controlling (Fee budget), due on 5 December 2026. Last file refused, 2026-12-02: This file cannot be read as a table: it is a PDF.

## Thursday 3 December 2026

Card Operations drops the right file. Someone drops the ledger extract a second time.

| File dropped | Verdict | Recognised as | What the automation says |
|---|---|---|---|
| `Copy of export (3).csv` | REFUSED | Ledger extract, November 2026 | This file is already in the report: the same rows were accepted on 2026-12-01 as export (3).csv. Nothing was loaded twice. |
| `settlement_2026-11_corrected.csv` | ACCEPTED | Processor settlement file, November 2026 | 17,283 rows, filed in 2_accepted/processor/2026-11/ |

After the run: the report is published up to **November 2026**, built from 54 accepted files (295,142 rows in the fact table, 570 reconciliation breaks listed). November 2026: 3 of 4 files accepted.
- Waiting for Finance Controlling (Fee budget), due on 5 December 2026. Last file refused, 2026-12-02: This file cannot be read as a table: it is a PDF.
- Fee income against budget stops at October 2026: the budget of the following month has not been accepted.

## Friday 4 December 2026

Finance sends an Excel file with the headers translated. A file lands in the wrong folder.

| File dropped | Verdict | Recognised as | What the automation says |
|---|---|---|---|
| `Budget Nov 2026.xlsx` | REFUSED | Fee budget, November 2026 (values) | The headers were changed. Expected and not found: month_start, budget_transactions, budget_fee_per_transaction_eur. Found instead: Mois, Nb transactions budget, Frais par transaction (EUR). |
| `Team lunch rota.xlsx` | REFUSED | not recognised | This file does not look like any of the four files the report expects (ledger extract, processor settlement file, customer export, fee budget). |

After the run: the report is published up to **November 2026**, built from 54 accepted files (295,142 rows in the fact table, 570 reconciliation breaks listed). November 2026: 3 of 4 files accepted.
- Waiting for Finance Controlling (Fee budget), due on 5 December 2026. Last file refused, 2026-12-04: The headers were changed. Expected and not found: month_start, budget_transactions, budget_fee_per_transaction_eur. Found instead: Mois, Nb transactions budget, Frais par transaction (EUR).
- Fee income against budget stops at October 2026: the budget of the following month has not been accepted.

## Monday 7 December 2026

The due date (5 December) has passed. Customer Data re-exports with a column missing.

| File dropped | Verdict | Recognised as | What the automation says |
|---|---|---|---|
| `customers_export_2026-11_v2.csv` | REFUSED | Customer export, November 2026 | A column is missing: branch_code. |

After the run: the report is published up to **November 2026**, built from 54 accepted files (295,142 rows in the fact table, 570 reconciliation breaks listed). November 2026: 3 of 4 files accepted.
- **Late: Finance Controlling** (Fee budget of November 2026), 2 days after the due date of 5 December 2026. Last file refused, 2026-12-04: The headers were changed. Expected and not found: month_start, budget_transactions, budget_fee_per_transaction_eur. Found instead: Mois, Nb transactions budget, Frais par transaction (EUR).
- Fee income against budget stops at October 2026: the budget of the following month has not been accepted.

## Tuesday 8 December 2026

Nothing is dropped.

No file in the drop folder.

After the run: the report is published up to **November 2026**, built from 54 accepted files (295,142 rows in the fact table, 570 reconciliation breaks listed). November 2026: 3 of 4 files accepted.
- **Late: Finance Controlling** (Fee budget of November 2026), 3 days after the due date of 5 December 2026. Last file refused, 2026-12-04: The headers were changed. Expected and not found: month_start, budget_transactions, budget_fee_per_transaction_eur. Found instead: Mois, Nb transactions budget, Frais par transaction (EUR).
- Fee income against budget stops at October 2026: the budget of the following month has not been accepted.
