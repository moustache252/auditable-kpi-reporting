# Data lineage

Where every figure comes from, and how to trace it back.

## From source to report

| Step | Table or file | Built from | What happens |
|---|---|---|---|
| Landing | `data/raw/*.csv` | Source systems | Files as received. The only place with personal data. Fingerprinted (SHA-256) in `output/run_manifest.json`. |
| Pseudonymise | `data/staging/customers.csv`, `ledger.csv` | Landing | Customer number replaced by a keyed hash; name, e-mail, birth date, commune dropped. |
| Staging | `stg_ledger_raw` | `ledger.csv` | Typed. Channel codes standardised. The value received is kept in `channel_as_received`. |
| Staging | `stg_ledger` | `stg_ledger_raw` | Duplicate loads removed, most recent load kept. |
| Quarantine | `quarantine_ledger` | `stg_ledger` | Rows that break a rule, each with its reason. Never deleted. |
| Model | `fact_card_transactions` | `stg_ledger` minus quarantine | One row per transaction, joined to the three dimensions. |
| Model | `dim_customer`, `dim_branch`, `dim_date` | `customers.csv`, `ref_branches.csv`, calendar | |
| Reporting | `kpi_monthly`, `kpi_branch_monthly`, `cohort_retention` | Fact and dimensions | KPI definitions: `docs/kpi_dictionary.md`. |
| Control | `recon_breaks`, `recon_monthly` | `stg_ledger`, `stg_processor` | Ledger against card processor, payment by payment. |
| Control | `dq_results` | All of the above | Result of the 22 checks, with the time of the run. |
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
| `source_file`, `source_row_id`, `loaded_at` | load metadata | File name, `ledger_id` in that file, time of the load. |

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

`source_row_id` is the row's `ledger_id` in `core_ledger_transactions.csv`, whose fingerprint is in the run manifest.
The same extract always gives the same report.
