# Data quality report

Reporting period: 2025-06-01 to 2026-11-30. Synthetic data.

Built from 54 accepted files: one per team and month, the latest version, and only the latest customer export (it is a snapshot).

## Row count control

| Step | Rows |
|---|---:|
| Ledger rows received | 295,412 |
| Duplicate loads removed | 180 |
| Rows quarantined | 90 |
| Rows in the fact table | 295,142 |

Rows received = fact + duplicates + quarantine. No row disappears without a reason (check M05).

## What the teams dropped

| Check | What is checked | Findings | Status | Action |
|---|---|---:|---|---|
| F01 | Files refused at the door since the first month (never loaded) | 6 | FOUND | Moved to 3_refused with the reason in plain words |
| F02 | Files expected and not delivered after their due date | 1 | FOUND | Listed on the dashboard with the team and the number of days |
| F03 | Accepted files later replaced by a correction | 0 | OK | Latest version loaded, earlier version kept in the archive |

## What the source systems sent

| Check | What is checked | Findings | Status | Action |
|---|---|---:|---|---|
| L01 | Ledger rows loaded more than once | 180 | FOUND | Deduplicated, most recent load kept |
| L02 | Amount missing, zero or negative | 25 | FOUND | Quarantined |
| L03 | Booking date outside the reporting period | 15 | FOUND | Quarantined |
| L04 | Customer not found in the CRM extract | 40 | FOUND | Quarantined |
| L05 | Channel code not in the reference list | 10 | FOUND | Quarantined |
| L06 | Channel typed in a non-standard way (pos, E-COM, trailing spaces) | 4,430 | FOUND | Standardised to POS / ONLINE / ATM |
| L07 | Card payment without a merchant category | 250 | FOUND | Reported as 'Unknown', raised with the data owner |

## Ledger against card processor

| Check | What is checked | Findings | Status | Action |
|---|---|---:|---|---|
| R01 | Settled by the processor, missing in the ledger | 120 | FOUND | Listed for investigation |
| R02 | Booked in the ledger, missing at the processor | 60 | FOUND | Listed for investigation |
| R03 | Same payment, different amount in the two systems | 90 | FOUND | Listed for investigation |
| R04 | Settled in one month, booked in the next | 300 | FOUND | Listed, no amount at stake |

## What the report is built on

| Check | What is checked | Findings | Status | Action |
|---|---|---:|---|---|
| M01 | Fact table: a transaction reference appears twice | 0 | PASS | None needed |
| M02 | Fact table: a key or an amount is empty | 0 | PASS | None needed |
| M03 | Fact table: a row points to a customer, date or branch that does not exist | 0 | PASS | None needed |
| M04 | Fact table: amount not positive or fee negative | 0 | PASS | None needed |
| M05 | Row count control: rows received = fact + duplicates + quarantine | 0 | PASS | None needed |
| M06 | Reconciliation control: a month has a difference not explained by a listed break | 0 | PASS | None needed |
| M07 | KPI control: monthly spend does not add up to the fact table | 0 | PASS | None needed |
| M08 | Variance control: volume effect + rate effect differs from the total variance | 0 | PASS | None needed |
| M09 | Completeness: a calendar day of the period has no transaction | 0 | PASS | None needed |
| M10 | Privacy: a published cell describes fewer customers than the minimum cell size | 0 | PASS | None needed |
| M11 | Privacy: a direct identifier column is present in the warehouse | 0 | PASS | None needed |
| M12 | Load control: a file has more or fewer rows in the warehouse than when it was accepted | 0 | PASS | None needed |
| M13 | Load control: two files loaded for one team and month, or a file loaded that is not accepted | 0 | PASS | None needed |

Status: FOUND = an issue in the files or in the source data, handled and reported. PASS / FAIL = a control on the model; one FAIL stops the run before any report is produced.
