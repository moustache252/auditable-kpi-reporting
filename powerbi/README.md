# Power BI layer

The pipeline exports the star schema to `data/model/` as Parquet files at the end of every run
(`python replay.py` for the demonstration, `python run.py` for the pass of the day).
This folder holds the measures to put on top of it. The report file itself is not part of the repository.

## Model

| Table | Role | Key | Rows |
|---|---|---|---:|
| `fact_card_transactions` | Fact, one row per card transaction | `txn_ref` | 295,142 |
| `dim_date` | Date dimension, mark as date table on `date` | `date_key` | 548 |
| `dim_customer` | Customer profile, pseudonymised | `customer_key` | 8,000 |
| `dim_branch` | Branch and region | `branch_code` | 8 |
| `fact_budget` | Fee income budget, by month and segment | `month_start`, `segment` | 51 |

Row counts at the end of the replayed week: 18 months published, and 17 months of budget, because the fee
budget of November 2026 was never accepted. The counts follow the files that were accepted.

## Relationships

| From (many) | To (one) | Direction |
|---|---|---|
| `fact_card_transactions[date_key]` | `dim_date[date_key]` | Single |
| `fact_card_transactions[customer_key]` | `dim_customer[customer_key]` | Single |
| `fact_card_transactions[branch_code]` | `dim_branch[branch_code]` | Single |
| `fact_budget[month_start]` | `dim_date[date]` | Single |

Filters flow from the dimensions to the facts only. No bidirectional relationship, no many-to-many.

## Measures

[`measures.dax`](measures.dax) follows the KPI dictionary: each measure applies the same rule as the SQL
(reversed transactions never count, the dispute rate is over card payments only). The SQL results are
the reference: `output/tables/kpi_monthly.csv` gives the value each measure must show by month.

KPIs that are computed once in SQL and read as they are: 3-month average, cohort retention,
variance effects, dispute monitoring.

## Report pages

1. **Overview**: five KPI cards for the selected month, spend by month, branch ranking.
2. **Trust**: reconciliation breaks by type and by month, data quality checks of the latest load.
3. **Risk**: dispute rate by merchant category, flagged months.
4. **Customers**: activation by onboarding flow, cohort retention.

One slicer row at the top (month, branch, segment) filters every visual of the page.
