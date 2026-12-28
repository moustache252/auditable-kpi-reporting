-- 03 · KPIs
-- Every KPI here is defined in docs/kpi_dictionary.md. Reversed transactions never count.

-- Monthly KPIs, with month-on-month, year-on-year, rolling and year-to-date views.
CREATE OR REPLACE TABLE kpi_monthly AS
WITH monthly AS (
    SELECT d.month_start,
           COUNT(*)                                                AS transactions,
           COUNT(DISTINCT f.customer_key)                          AS active_customers,
           SUM(f.amount_eur)                                       AS spend_eur,
           SUM(f.fee_eur)                                          AS fee_income_eur,
           COUNT(*) FILTER (WHERE f.channel IN ('POS', 'ONLINE'))  AS card_payments,
           COUNT(*) FILTER (WHERE f.is_disputed)                   AS disputed_payments
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    WHERE NOT f.is_reversed
    GROUP BY d.month_start
)
SELECT month_start,
       transactions,
       active_customers,
       spend_eur,
       fee_income_eur,
       ROUND(CAST(spend_eur AS DOUBLE) / transactions, 2)                 AS avg_ticket_eur,
       card_payments,
       disputed_payments,
       CAST(disputed_payments AS DOUBLE) / card_payments                  AS dispute_rate,
       CAST(spend_eur AS DOUBLE) / LAG(spend_eur) OVER by_month - 1       AS spend_mom_change,
       CAST(spend_eur AS DOUBLE) / LAG(spend_eur, 12) OVER by_month - 1   AS spend_yoy_change,
       AVG(spend_eur) OVER (ORDER BY month_start
                            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)     AS spend_rolling_3m_avg_eur,
       SUM(spend_eur) OVER (PARTITION BY year(month_start)
                            ORDER BY month_start)                         AS spend_ytd_eur
FROM monthly
WINDOW by_month AS (ORDER BY month_start)
ORDER BY month_start;

-- Branch league table: rank and share of each month's spend, change on the previous month.
CREATE OR REPLACE TABLE kpi_branch_monthly AS
WITH branch_month AS (
    SELECT d.month_start,
           f.branch_code,
           COUNT(DISTINCT f.customer_key) AS active_customers,
           COUNT(*)                       AS transactions,
           SUM(f.amount_eur)              AS spend_eur
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    WHERE NOT f.is_reversed
    GROUP BY d.month_start, f.branch_code
)
SELECT bm.month_start,
       bm.branch_code,
       b.branch_name,
       b.region,
       bm.active_customers,
       bm.transactions,
       bm.spend_eur,
       DENSE_RANK() OVER (PARTITION BY bm.month_start ORDER BY bm.spend_eur DESC)                 AS spend_rank,
       CAST(bm.spend_eur AS DOUBLE) / SUM(bm.spend_eur) OVER (PARTITION BY bm.month_start)        AS share_of_month_spend,
       bm.spend_eur - LAG(bm.spend_eur) OVER (PARTITION BY bm.branch_code ORDER BY bm.month_start) AS spend_change_eur
FROM branch_month bm
JOIN dim_branch b USING (branch_code)
ORDER BY bm.month_start, spend_rank;

-- Retention by cohort: of the customers who first used their card in month M,
-- how many are still using it 1, 2, 3... months later. Customers onboarded in the period only.
CREATE OR REPLACE TABLE cohort_retention AS
WITH activity AS (
    SELECT DISTINCT f.customer_key, d.month_start
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    JOIN dim_customer c USING (customer_key)
    CROSS JOIN run_params p
    WHERE NOT f.is_reversed
      AND c.onboarding_month >= p.period_start
),
with_cohort AS (
    SELECT customer_key,
           month_start,
           MIN(month_start) OVER (PARTITION BY customer_key) AS cohort_month
    FROM activity
),
counted AS (
    SELECT cohort_month,
           date_diff('month', cohort_month, month_start) AS months_since_first_use,
           COUNT(*)                                      AS active_customers
    FROM with_cohort
    GROUP BY 1, 2
)
SELECT cohort_month,
       months_since_first_use,
       active_customers,
       FIRST_VALUE(active_customers) OVER cohort AS cohort_size,
       CAST(active_customers AS DOUBLE) / FIRST_VALUE(active_customers) OVER cohort AS retention_rate
FROM counted
WINDOW cohort AS (PARTITION BY cohort_month ORDER BY months_since_first_use)
ORDER BY cohort_month, months_since_first_use;

-- Published breakdown by customer profile. A cell that describes fewer customers than
-- the minimum cell size is suppressed, so that no figure can point to one person.
CREATE OR REPLACE TABLE pub_activity_by_profile AS
WITH cells AS (
    SELECT d.month_start,
           f.branch_code,
           c.segment,
           c.age_band,
           COUNT(DISTINCT f.customer_key) AS customers,
           SUM(f.amount_eur)              AS spend_eur
    FROM fact_card_transactions f
    JOIN dim_date d USING (date_key)
    JOIN dim_customer c USING (customer_key)
    WHERE NOT f.is_reversed
    GROUP BY d.month_start, f.branch_code, c.segment, c.age_band
)
SELECT month_start,
       branch_code,
       segment,
       age_band,
       customers < p.min_cell_size                                AS is_suppressed,
       CASE WHEN customers >= p.min_cell_size THEN customers END  AS customers,
       CASE WHEN customers >= p.min_cell_size THEN spend_eur END  AS spend_eur
FROM cells
CROSS JOIN run_params p;
