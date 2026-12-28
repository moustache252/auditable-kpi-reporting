-- 01 · Staging
-- Type the extracts, standardise the codes and keep where each row came from.
-- Nothing is deleted: a row that cannot be used goes to a quarantine table, with a reason.
--
-- The files in data/raw/ are put together by src/intake.py from the files accepted in the drop
-- folder: one file per team and month. Column source_file is the accepted file each row came from.

CREATE OR REPLACE TABLE stg_customers AS
SELECT customer_key,
       segment,
       branch_code,
       age_band,
       CAST(onboarding_month AS DATE)           AS onboarding_month,
       onboarding_flow,
       CAST(activated_within_30d AS BOOLEAN)    AS activated_within_30d,
       TRY_CAST(days_to_activation AS INTEGER)  AS days_to_activation
FROM read_csv('data/staging/customers.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stg_branches AS
SELECT branch_code, branch_name, region
FROM read_csv('data/raw/ref_branches.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stg_budget AS
SELECT CAST(month_start AS DATE)                              AS month_start,
       segment,
       CAST(budget_transactions AS INTEGER)                   AS budget_transactions,
       CAST(budget_fee_per_transaction_eur AS DECIMAL(12, 4)) AS budget_fee_per_transaction_eur,
       source_file
FROM read_csv('data/raw/finance_budget.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stg_processor AS
SELECT txn_ref,
       CAST(settlement_date AS DATE)      AS settlement_date,
       CAST(amount_eur AS DECIMAL(12, 2)) AS amount_eur,
       card_scheme,
       source_file
FROM read_csv('data/raw/processor_settlement.csv', header = true, all_varchar = true);

-- The ledger extract exactly as received, typed. Bad values become NULL instead of failing the load.
CREATE OR REPLACE TABLE stg_ledger_raw AS
SELECT CAST(ledger_id AS BIGINT)              AS ledger_id,
       txn_ref,
       customer_key,
       TRY_CAST(booking_date AS DATE)         AS booking_date,
       TRY_CAST(amount_eur AS DECIMAL(12, 2)) AS amount_eur,
       TRY_CAST(fee_eur AS DECIMAL(12, 2))    AS fee_eur,
       CASE UPPER(TRIM(channel))
           WHEN 'POS'    THEN 'POS'
           WHEN 'ONLINE' THEN 'ONLINE'
           WHEN 'E-COM'  THEN 'ONLINE'
           WHEN 'ATM'    THEN 'ATM'
       END                                    AS channel,
       channel                                AS channel_as_received,
       NULLIF(TRIM(merchant_category), '')    AS merchant_category,
       UPPER(TRIM(status))                    AS status,
       CAST(dispute_flag AS BOOLEAN)          AS is_disputed,
       CAST(loaded_at AS TIMESTAMP)           AS loaded_at,
       source_file
FROM read_csv('data/staging/ledger.csv', header = true, all_varchar = true);

-- A transaction loaded twice counts once: keep the most recent load.
CREATE OR REPLACE TABLE stg_ledger AS
SELECT * EXCLUDE (load_rank)
FROM (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY txn_ref ORDER BY loaded_at DESC, ledger_id DESC) AS load_rank
    FROM stg_ledger_raw
)
WHERE load_rank = 1;

-- Rows that must not reach the report, each with the first rule it breaks.
CREATE OR REPLACE TABLE quarantine_ledger AS
WITH checked AS (
    SELECT l.*,
           CASE
               WHEN l.amount_eur IS NULL OR l.amount_eur <= 0 THEN 'NON_POSITIVE_AMOUNT'
               WHEN l.booking_date IS NULL
                 OR l.booking_date < p.period_start
                 OR l.booking_date > p.period_end             THEN 'DATE_OUT_OF_PERIOD'
               WHEN c.customer_key IS NULL                    THEN 'UNKNOWN_CUSTOMER'
               WHEN l.channel IS NULL                         THEN 'UNKNOWN_CHANNEL'
           END AS reason
    FROM stg_ledger l
    CROSS JOIN run_params p
    LEFT JOIN stg_customers c ON c.customer_key = l.customer_key
)
SELECT * FROM checked WHERE reason IS NOT NULL;
