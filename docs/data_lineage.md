# Data lineage

Where every figure comes from, and how to trace it back.

## From source to report

| Step | Table or file | Built from | What happens |
|---|---|---|---|
| Drop folder | `drop_folder/1_drop_your_file_here/` | The four teams | One file per team and month, Excel or CSV, put there by hand. |
| Intake | `drop_folder/2_accepted/<source>/<month>/`, `3_refused/`, `file_register.csv` | Drop folder | Each file is recognised from its content, checked, then filed. A refused file is set aside with its reason and never loaded. One line per file in the register, with its SHA-256. |
| Landing | `data/raw/*.csv` | Accepted files of the published months | One file per team and month, the latest accepted version, put together. A customer export is a snapshot of every customer: only the latest month is used. Every row gets a `source_file` column: the accepted file it came from. With the drop folder, the only place with personal data. |
| Pseudonymise | `data/staging/customers.csv`, `ledger.csv` | Landing | Customer number replaced by a keyed hash; name, e-mail, birth date, commune dropped. |
| Staging | `stg_ledger_raw` | `ledger.csv` | Typed. Channel codes standardised. The value received is kept in `channel_as_received`. |
| Staging | `stg_ledger` | `stg_ledger_raw` | Duplicate loads removed, most recent load kept. |
| Quarantine | `quarantine_ledger` | `stg_ledger` | Rows that break a rule, each with its reason. Never deleted. |
| Model | `fact_card_transactions` | `stg_ledger` minus quarantine | One row per transaction, joined to the three dimensions. |
| Model | `dim_customer`, `dim_branch`, `dim_date` | `customers.csv`, `ref_branches.csv`, calendar | |
| Reporting | `kpi_monthly`, `kpi_branch_monthly`, `cohort_retention` | Fact and dimensions | KPI definitions: `docs/kpi_dictionary.md`. |
| Control | `recon_breaks`, `recon_monthly` | `stg_ledger`, `stg_processor` | Ledger against card processor, payment by payment. |
| Control | `dq_results` | All of the above | Result of the 27 checks, with the time of the run. |
| Files | `file_register`, `delivery_status`, `files_loaded` | Register and delivery calendar | The drop folder as tables: every file dropped, who is on time or late, and which files this report was built from. |
| Answers | `answer_missing_files`, `answer_system_gap`, `answer_kpi_movers`, `kpi_sources` | Files, reconciliation, KPIs | Three questions anyone can ask, and the file behind each indicator. |
| Analysis | `fee_variance`, `dispute_monitoring`, `customer_spend` | Fact, dimensions, budget | |
| Publication | `pub_activity_by_profile` | Fact and dimensions | Cells under 5 customers suppressed. |

## Column lineage of the fact table

| Column | Source | Rule |
|---|---|---|
| `txn_ref` | ledger `txn_ref` | Unchanged. Unique after deduplication (control M01). |
| `date_key` | ledger `booking_date` | `YYYYMMDD` of the booking date. |
| `customer_key` | CRM / ledger `customer_id` | HMAC-SHA256 of the customer number with a secret key, first 16 hex characters. |
| `branch_code` | CRM `branch_code` | Branch of the customer at the time of the load. |
| `channel` | ledger `channel` | Upper-cased and trimmed; `E-COM` mapped to `ONLINE`; anything else quarantined. |
| `merchant_category` | ledger `merchant_category` | Empty becomes `Unknown` (reported by check L07). |
| `amount_eur`, `fee_eur` | ledger | Cast to `DECIMAL(12,2)`: sums are exact to the cent. |
| `is_disputed` | ledger `dispute_flag` | Cast to boolean. |
| `is_reversed` | ledger `status` | `status = 'REVERSED'`. |
| `source_file`, `source_row_id`, `loaded_at` | load metadata | The accepted file the row came from (its path in the drop folder, as written in the register), `ledger_id` in that file, time of the load. |

## Tracing a figure back to its source

A manager questions the fee income of November 2026. Three queries answer:

```sql
-- 1. The figure in the report
SELECT month_start, fee_income_eur FROM kpi_monthly WHERE month_start = DATE '2026-11-01';

-- 2. The transactions behind it
SELECT f.txn_ref, f.fee_eur, f.channel, f.source_file, f.source_row_id, f.loaded_at
FROM fact_card_transactions f
JOIN dim_date d USING (date_key)
WHERE d.month_start = DATE '2026-11-01' AND NOT f.is_reversed AND f.fee_eur > 0;

-- 3. What was left out, and why
SELECT reason, COUNT(*), SUM(fee_eur) FROM quarantine_ledger GROUP BY reason;
```

`source_file` is the accepted file the row came from and `source_row_id` its `ledger_id` in that file. One more
query gives the file itself: who dropped it, when, and its fingerprint.

```sql
-- 4. The file behind the figure
SELECT r.file_name, r.team, r.received_on, r.rows, r.version, r.sha256
FROM file_register r
WHERE r.stored_as IN (SELECT DISTINCT f.source_file
                      FROM fact_card_transactions f JOIN dim_date d USING (date_key)
                      WHERE d.month_start = DATE '2026-11-01');
```

The same accepted files always give the same report: `python tests/rerun_changes_nothing.py` runs the last day
again and compares every output file.

## Which months are in the report

A month is published when the three files it needs are accepted: the ledger extract, the processor settlement file
and the customer export. Until then the report stops at the month before, and says which team it is waiting for.
The fee budget is not needed to publish: without it, only the comparison with budget stops a month earlier.
Controls M12 and M13 check on every run that each accepted file is loaded once, with the number of rows counted
when it was accepted.
