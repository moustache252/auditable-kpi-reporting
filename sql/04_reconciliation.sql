-- 04 · Reconciliation of the ledger with the card processor
-- Scope: card payments (POS and online). ATM withdrawals are not in the processor file.
-- Every difference between the two systems must end up in recon_breaks, with a type.

CREATE OR REPLACE TABLE recon_breaks AS
WITH ledger AS (
    SELECT txn_ref, booking_date, amount_eur
    FROM stg_ledger
    WHERE channel IN ('POS', 'ONLINE')
),
matched AS (
    SELECT COALESCE(l.txn_ref, s.txn_ref) AS txn_ref,
           l.booking_date,
           s.settlement_date,
           l.amount_eur                   AS ledger_amount_eur,
           s.amount_eur                   AS processor_amount_eur,
           CASE
               WHEN l.txn_ref IS NULL THEN 'MISSING_IN_LEDGER'
               WHEN s.txn_ref IS NULL THEN 'MISSING_IN_PROCESSOR'
               WHEN ABS(l.amount_eur - s.amount_eur) > p.recon_tolerance_eur THEN 'AMOUNT_MISMATCH'
               WHEN date_trunc('month', l.booking_date) <> date_trunc('month', s.settlement_date) THEN 'TIMING_DIFFERENCE'
           END                            AS break_type
    FROM ledger l
    FULL OUTER JOIN stg_processor s ON s.txn_ref = l.txn_ref
    CROSS JOIN run_params p
)
SELECT txn_ref,
       break_type,
       booking_date,
       settlement_date,
       ledger_amount_eur,
       processor_amount_eur,
       COALESCE(ledger_amount_eur, 0) - COALESCE(processor_amount_eur, 0) AS difference_eur
FROM matched
WHERE break_type IS NOT NULL;

-- Control totals by month. The difference between the two systems must be fully
-- explained by the listed breaks: unexplained_eur is expected to be 0.00 every month.
CREATE OR REPLACE TABLE recon_monthly AS
WITH ledger AS (
    SELECT CAST(date_trunc('month', booking_date) AS DATE) AS month_start,
           COUNT(*)        AS ledger_payments,
           SUM(amount_eur) AS ledger_amount_eur
    FROM stg_ledger
    WHERE channel IN ('POS', 'ONLINE')
    GROUP BY 1
),
processor AS (
    SELECT CAST(date_trunc('month', settlement_date) AS DATE) AS month_start,
           COUNT(*)        AS processor_payments,
           SUM(amount_eur) AS processor_amount_eur
    FROM stg_processor
    GROUP BY 1
),
break_effects AS (
    SELECT month_start, SUM(effect_eur) AS explained_by_breaks_eur, COUNT(DISTINCT txn_ref) AS breaks
    FROM (
        SELECT txn_ref, CAST(date_trunc('month', booking_date) AS DATE) AS month_start, ledger_amount_eur AS effect_eur
        FROM recon_breaks WHERE ledger_amount_eur IS NOT NULL
        UNION ALL
        SELECT txn_ref, CAST(date_trunc('month', settlement_date) AS DATE), -processor_amount_eur
        FROM recon_breaks WHERE processor_amount_eur IS NOT NULL
    )
    GROUP BY 1
)
SELECT month_start,
       COALESCE(l.ledger_payments, 0)                                         AS ledger_payments,
       COALESCE(s.processor_payments, 0)                                      AS processor_payments,
       COALESCE(l.ledger_amount_eur, 0)                                       AS ledger_amount_eur,
       COALESCE(s.processor_amount_eur, 0)                                    AS processor_amount_eur,
       COALESCE(l.ledger_amount_eur, 0) - COALESCE(s.processor_amount_eur, 0) AS difference_eur,
       COALESCE(b.breaks, 0)                                                  AS breaks,
       COALESCE(b.explained_by_breaks_eur, 0)                                 AS explained_by_breaks_eur,
       COALESCE(l.ledger_amount_eur, 0) - COALESCE(s.processor_amount_eur, 0)
           - COALESCE(b.explained_by_breaks_eur, 0)                           AS unexplained_eur
FROM ledger l
FULL OUTER JOIN processor s USING (month_start)
LEFT JOIN break_effects b USING (month_start)
ORDER BY month_start;
