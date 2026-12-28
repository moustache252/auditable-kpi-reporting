-- 06 · The drop folder in the warehouse, and three questions anyone can ask
-- The register of files, the delivery calendar and the list of files loaded are written by
-- src/intake.py. Loading them here lets SQL answer questions about the files as well as the figures.

CREATE OR REPLACE TABLE source_catalogue AS
SELECT source, team, file_expected, CAST(needed_to_publish AS BOOLEAN) AS needed_to_publish
FROM read_csv('data/staging/source_catalogue.csv', header = true, all_varchar = true, delim = ',', quote = '"');

-- Every file ever dropped: who, which month, how many rows, accepted or refused, why, when.
CREATE OR REPLACE TABLE file_register AS
SELECT CAST(received_on AS DATE)      AS received_on,
       CAST(received_at AS TIMESTAMP) AS received_at,
       file_name,
       team,
       source,
       period,
       CAST(rows AS BIGINT)           AS rows,
       status,
       reason_code,
       reason,
       CAST(version AS INTEGER)       AS version,
       replaces,
       recognised_by,
       stored_as,
       sha256,
       content_hash
FROM read_csv('data/staging/file_register.csv', header = true, all_varchar = true, delim = ',', quote = '"');

-- One line per team and month since the first month: on time, received late, waiting or late.
CREATE OR REPLACE TABLE delivery_status AS
SELECT period,
       CAST(period || '-01' AS DATE)  AS month_start,
       team,
       source,
       file_expected,
       CAST(due_date AS DATE)         AS due_date,
       status,
       CAST(days_late AS INTEGER)     AS days_late,
       CAST(received_on AS DATE)      AS received_on,
       file_name,
       CAST(rows AS BIGINT)           AS rows,
       CAST(version AS INTEGER)       AS version,
       CAST(refused_files AS INTEGER) AS refused_files,
       last_refusal,
       stored_as
FROM read_csv('data/staging/delivery_status.csv', header = true, all_varchar = true, delim = ',', quote = '"');

-- The files this report was built from: one per team and month, the latest accepted version.
-- A customer export is a snapshot of every customer: only the latest month is used.
CREATE OR REPLACE TABLE files_loaded AS
SELECT source,
       team,
       period,
       source_file,
       file_name,
       CAST(rows AS BIGINT)      AS rows,
       CAST(received_on AS DATE) AS received_on,
       CAST(version AS INTEGER)  AS version,
       sha256
FROM read_csv('data/staging/files_loaded.csv', header = true, all_varchar = true, delim = ',', quote = '"');

-- Question 1 · Which team has not delivered its file this month?
-- "This month" is the month being collected: the last month that is over. Files still missing
-- for an earlier month are listed too, so that nothing stays forgotten.
CREATE OR REPLACE TABLE answer_missing_files AS
SELECT d.period,
       d.period = (SELECT MAX(period) FROM delivery_status) AS is_month_being_collected,
       d.team,
       d.file_expected,
       d.due_date,
       d.status,
       d.days_late,
       d.refused_files,
       d.last_refusal,
       c.needed_to_publish
FROM delivery_status d
JOIN source_catalogue c USING (source)
WHERE d.status IN ('LATE', 'WAITING')
ORDER BY d.period DESC, d.days_late DESC, d.team;


-- Question 2 · Where does the gap between the two systems come from?
-- For the latest published month: the difference between the ledger and the processor, split by
-- kind of break. A payment counts on the ledger side in the month it was booked and on the
-- processor side in the month it was settled, so the lines add up to the difference of the month.
CREATE OR REPLACE TABLE answer_system_gap AS
WITH latest AS (
    SELECT MAX(month_start) AS month_start FROM kpi_monthly
),
effects AS (
    SELECT b.break_type, b.txn_ref, b.ledger_amount_eur AS effect_eur
    FROM recon_breaks b
    JOIN latest l ON CAST(date_trunc('month', b.booking_date) AS DATE) = l.month_start
    WHERE b.ledger_amount_eur IS NOT NULL
    UNION ALL
    SELECT b.break_type, b.txn_ref, -b.processor_amount_eur
    FROM recon_breaks b
    JOIN latest l ON CAST(date_trunc('month', b.settlement_date) AS DATE) = l.month_start
    WHERE b.processor_amount_eur IS NOT NULL
)
SELECT l.month_start,
       e.break_type,
       CASE e.break_type
           WHEN 'MISSING_IN_LEDGER'    THEN 'Settled by the processor, not booked in the ledger'
           WHEN 'MISSING_IN_PROCESSOR' THEN 'Booked in the ledger, unknown to the processor'
           WHEN 'AMOUNT_MISMATCH'      THEN 'Same payment, different amount in the two systems'
           WHEN 'TIMING_DIFFERENCE'    THEN 'Settled in one month, booked in the next'
       END                           AS what_it_is,
       COUNT(DISTINCT e.txn_ref)     AS payments,
       SUM(e.effect_eur)             AS effect_on_difference_eur
FROM effects e
CROSS JOIN latest l
GROUP BY l.month_start, e.break_type
ORDER BY ABS(SUM(e.effect_eur)) DESC, e.break_type;


-- Question 3 · Which indicator moved the most since last month?
-- The KPIs of the dictionary for the latest published month against the month before, ranked by
-- the size of the relative change, up or down.
CREATE OR REPLACE TABLE answer_kpi_movers AS
WITH ranked AS (
    SELECT k.*, r.breaks, ROW_NUMBER() OVER (ORDER BY k.month_start DESC) AS position
    FROM kpi_monthly k
    LEFT JOIN recon_monthly r USING (month_start)
),
pair AS (
    SELECT c.month_start, p.month_start AS previous_month,
           UNNEST([
               {'kpi': 'Card spend',            'unit': 'EUR',       'previous_value': CAST(p.spend_eur AS DOUBLE),        'latest_value': CAST(c.spend_eur AS DOUBLE)},
               {'kpi': 'Transactions',          'unit': 'count',     'previous_value': CAST(p.transactions AS DOUBLE),     'latest_value': CAST(c.transactions AS DOUBLE)},
               {'kpi': 'Active customers',      'unit': 'count',     'previous_value': CAST(p.active_customers AS DOUBLE), 'latest_value': CAST(c.active_customers AS DOUBLE)},
               {'kpi': 'Average ticket',        'unit': 'EUR',       'previous_value': CAST(p.avg_ticket_eur AS DOUBLE),   'latest_value': CAST(c.avg_ticket_eur AS DOUBLE)},
               {'kpi': 'Fee income',            'unit': 'EUR',       'previous_value': CAST(p.fee_income_eur AS DOUBLE),   'latest_value': CAST(c.fee_income_eur AS DOUBLE)},
               {'kpi': 'Dispute rate',          'unit': 'rate',      'previous_value': p.dispute_rate,                     'latest_value': c.dispute_rate},
               {'kpi': 'Reconciliation breaks', 'unit': 'count',     'previous_value': CAST(p.breaks AS DOUBLE),           'latest_value': CAST(c.breaks AS DOUBLE)}
           ]) AS k
    FROM ranked c
    JOIN ranked p ON p.position = 2
    WHERE c.position = 1
)
SELECT month_start,
       previous_month,
       k.kpi,
       k.unit,
       k.previous_value,
       k.latest_value,
       k.latest_value / NULLIF(k.previous_value, 0) - 1                                     AS relative_change,
       RANK() OVER (ORDER BY ABS(k.latest_value / NULLIF(k.previous_value, 0) - 1) DESC NULLS LAST) AS rank_by_change
FROM pair
ORDER BY rank_by_change, k.kpi;


-- Where each indicator of the latest month comes from: the accepted files that feed it.
-- The file names are read from the rows themselves (column source_file), not typed here.
CREATE OR REPLACE TABLE kpi_sources AS
WITH latest AS (
    SELECT MAX(month_start) AS month_start FROM kpi_monthly
),
found AS (
    SELECT DISTINCT 'core_ledger' AS source, f.source_file
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    JOIN latest l USING (month_start)
    UNION ALL
    SELECT DISTINCT 'processor', s.source_file
    FROM stg_processor s
    JOIN latest l ON CAST(date_trunc('month', s.settlement_date) AS DATE) = l.month_start
    UNION ALL
    SELECT DISTINCT 'budget', b.source_file
    FROM stg_budget b
    JOIN latest l USING (month_start)
    UNION ALL
    SELECT 'crm', source_file FROM files_loaded WHERE source = 'crm'
),
uses (position, indicator, source) AS (
    VALUES (1, 'Card spend', 'core_ledger'),
           (2, 'Active customers', 'core_ledger'),
           (3, 'Fee income', 'core_ledger'),
           (4, 'Dispute rate', 'core_ledger'),
           (5, 'Reconciliation of the two systems', 'core_ledger'),
           (5, 'Reconciliation of the two systems', 'processor'),
           (6, 'Fee income against budget', 'core_ledger'),
           (6, 'Fee income against budget', 'budget'),
           (7, 'Customer segment, age band and branch', 'crm')
)
SELECT u.position,
       u.indicator,
       l.month_start,
       c.team,
       c.file_expected,
       f.source_file IS NOT NULL AS is_received,
       fl.file_name,
       fl.period                 AS file_month,
       fl.received_on,
       fl.rows,
       fl.version,
       fl.sha256,
       f.source_file
FROM uses u
CROSS JOIN latest l
JOIN source_catalogue c USING (source)
LEFT JOIN found f USING (source)
LEFT JOIN files_loaded fl USING (source_file)
ORDER BY u.position, c.team;
