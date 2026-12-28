-- 02 · Star schema
-- One fact table at transaction grain, three dimensions. This is the model Power BI reads.
--
--   dim_date      (date_key)     ──┐
--   dim_customer  (customer_key) ──┼──  fact_card_transactions
--   dim_branch    (branch_code)  ──┘

CREATE OR REPLACE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER)  AS date_key,
       CAST(d AS DATE)                         AS date,
       CAST(date_trunc('month', d) AS DATE)    AS month_start,
       strftime(d, '%Y-%m')                    AS year_month,
       year(d)                                 AS year,
       quarter(d)                              AS quarter,
       month(d)                                AS month,
       dayname(d)                              AS weekday,
       isodow(d) IN (6, 7)                     AS is_weekend
FROM (
    SELECT unnest(generate_series(CAST(period_start AS TIMESTAMP), CAST(period_end AS TIMESTAMP), INTERVAL 1 DAY)) AS d
    FROM run_params
);

CREATE OR REPLACE TABLE dim_customer AS
SELECT customer_key, segment, age_band, branch_code, onboarding_month, onboarding_flow,
       activated_within_30d, days_to_activation
FROM stg_customers;

CREATE OR REPLACE TABLE dim_branch AS
SELECT branch_code, branch_name, region
FROM stg_branches;

-- Grain: one row per card transaction booked in the ledger during the period.
-- source_file, source_row_id and loaded_at let any figure be traced back to the extract.
CREATE OR REPLACE TABLE fact_card_transactions AS
SELECT l.txn_ref,
       d.date_key,
       l.customer_key,
       c.branch_code,
       l.channel,
       COALESCE(l.merchant_category, 'Unknown') AS merchant_category,
       l.amount_eur,
       l.fee_eur,
       l.is_disputed,
       l.status = 'REVERSED'                    AS is_reversed,
       l.source_file,
       l.ledger_id                              AS source_row_id,
       l.loaded_at
FROM stg_ledger l
JOIN dim_customer c ON c.customer_key = l.customer_key
JOIN dim_date d     ON d.date = l.booking_date
WHERE NOT EXISTS (SELECT 1 FROM quarantine_ledger q WHERE q.txn_ref = l.txn_ref);
