-- 05 · Analysis tables
-- Variance against budget, anomaly monitoring, and the customer table used for the regression.

-- Fee income against budget, split into two effects that add up to the total variance:
--   volume effect     = (actual transactions - budget transactions) x budget fee per transaction
--   rate / mix effect = (actual fee per transaction - budget fee per transaction) x actual transactions
CREATE OR REPLACE TABLE fee_variance AS
WITH actual AS (
    SELECT d.month_start,
           c.segment,
           COUNT(*)       AS actual_transactions,
           SUM(f.fee_eur) AS actual_fee_eur
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    JOIN dim_customer c USING (customer_key)
    WHERE NOT f.is_reversed
    GROUP BY d.month_start, c.segment
)
SELECT b.month_start,
       b.segment,
       b.budget_transactions,
       a.actual_transactions,
       b.budget_fee_per_transaction_eur,
       CAST(a.actual_fee_eur AS DOUBLE) / a.actual_transactions                             AS actual_fee_per_transaction_eur,
       b.budget_transactions * b.budget_fee_per_transaction_eur                             AS budget_fee_eur,
       a.actual_fee_eur,
       a.actual_fee_eur - b.budget_transactions * b.budget_fee_per_transaction_eur          AS total_variance_eur,
       (a.actual_transactions - b.budget_transactions) * b.budget_fee_per_transaction_eur   AS volume_effect_eur,
       a.actual_fee_eur - a.actual_transactions * b.budget_fee_per_transaction_eur          AS rate_mix_effect_eur
FROM stg_budget b
JOIN actual a USING (month_start, segment)
ORDER BY b.month_start, b.segment;

-- Dispute monitoring by merchant category. The baseline is the median rate of the six
-- previous months (a median is not moved by one earlier bad month). A month is flagged when
-- the disputes observed are far above what that baseline predicts.
CREATE OR REPLACE TABLE dispute_monitoring AS
WITH monthly AS (
    SELECT d.month_start,
           f.merchant_category,
           COUNT(*)                              AS card_payments,
           COUNT(*) FILTER (WHERE f.is_disputed) AS disputes
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    WHERE NOT f.is_reversed
      AND f.channel IN ('POS', 'ONLINE')
    GROUP BY d.month_start, f.merchant_category
),
with_baseline AS (
    SELECT *,
           CAST(disputes AS DOUBLE) / card_payments                       AS dispute_rate,
           MEDIAN(CAST(disputes AS DOUBLE) / card_payments) OVER previous AS baseline_rate,
           COUNT(*) OVER previous                                         AS baseline_months
    FROM monthly
    WINDOW previous AS (PARTITION BY merchant_category ORDER BY month_start
                        ROWS BETWEEN 6 PRECEDING AND 1 PRECEDING)
)
SELECT month_start,
       merchant_category,
       card_payments,
       disputes,
       dispute_rate,
       baseline_rate,
       card_payments * baseline_rate                                                        AS expected_disputes,
       (disputes - card_payments * baseline_rate) / SQRT(NULLIF(card_payments * baseline_rate, 0)) AS z_score,
       COALESCE(baseline_months = 6
                AND (disputes - card_payments * baseline_rate) / SQRT(NULLIF(card_payments * baseline_rate, 0)) > 4,
                FALSE)                                                                      AS is_anomaly
FROM with_baseline
ORDER BY month_start, merchant_category;

-- One row per customer with at least three active months: input of the spend regression.
CREATE OR REPLACE TABLE customer_spend AS
SELECT f.customer_key,
       c.segment,
       c.age_band,
       c.onboarding_flow,
       date_diff('month', c.onboarding_month, p.period_end) / 12.0          AS tenure_years,
       COUNT(DISTINCT d.month_start)                                        AS active_months,
       COUNT(*)                                                             AS transactions,
       CAST(SUM(f.amount_eur) AS DOUBLE)                                    AS spend_eur,
       CAST(SUM(f.amount_eur) AS DOUBLE) / COUNT(DISTINCT d.month_start)    AS spend_per_active_month_eur,
       AVG(CASE WHEN f.channel = 'ONLINE' THEN 1.0 ELSE 0.0 END)            AS online_share
FROM fact_card_transactions f
JOIN dim_date d USING (date_key)
JOIN dim_customer c USING (customer_key)
CROSS JOIN run_params p
WHERE NOT f.is_reversed
GROUP BY f.customer_key, c.segment, c.age_band, c.onboarding_flow, c.onboarding_month, p.period_end
HAVING COUNT(DISTINCT d.month_start) >= 3;
