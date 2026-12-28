# KPI dictionary

One definition per KPI, agreed once, used everywhere: in the SQL, in the Excel report, in Power BI.

## Rules that apply to every KPI

- **Source of truth:** `fact_card_transactions`, built from the core banking ledger.
- **Date:** the booking date in the ledger. A payment counts in the month it was booked.
- **Reversed transactions never count.** A reversal cancels the transaction for every KPI.
- **Scope:** card transactions of the bank's own customers, in EUR, for the reporting period.
- **Quarantined rows are excluded** and reported in the data quality report.
- The business owners below are fictional roles: in a real project each KPI is signed off by a named person.

## Volume and value

| KPI | Definition | Formula | Grain | Owner |
|---|---|---|---|---|
| Transactions | Card transactions booked (POS, online, ATM) | `COUNT(*)` | month, branch, segment | Head of Cards |
| Card payments | Transactions made at a merchant: POS and online, ATM excluded | `COUNT(*) WHERE channel IN ('POS','ONLINE')` | month | Head of Cards |
| Card spend | Total amount of the transactions | `SUM(amount_eur)` | month, branch, segment | Head of Cards |
| Average ticket | Average amount of one transaction | `Card spend / Transactions` | month | Head of Cards |
| Fee income | Fees charged to customers: ATM withdrawals and foreign-currency online payments | `SUM(fee_eur)` | month, segment | Finance |
| Active customers | Customers with at least one transaction in the month | `COUNT(DISTINCT customer_key)` | month, branch | Head of Retail |

## Change over time

| KPI | Definition | Formula |
|---|---|---|
| Spend, month on month | Change in card spend against the previous month | `spend / LAG(spend) - 1` |
| Spend, year on year | Change against the same month one year earlier | `spend / LAG(spend, 12) - 1` |
| Spend, 3-month average | Average of the month and the two before it. Smooths December. | `AVG(spend) OVER (ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)` |
| Spend, year to date | Running total since January | `SUM(spend) OVER (PARTITION BY year ORDER BY month)` |

## Branches

| KPI | Definition | Formula |
|---|---|---|
| Spend rank | Position of the branch in the month, 1 = highest spend | `DENSE_RANK() OVER (PARTITION BY month ORDER BY spend DESC)` |
| Share of month spend | Part of the month's total spend made by the branch's customers | `spend / SUM(spend) OVER (PARTITION BY month)` |

A transaction belongs to the branch of the customer, not to the place where the card was used.

## Risk

| KPI | Definition | Formula | Why this denominator |
|---|---|---|---|
| Dispute rate | Share of card payments disputed by the customer | `Disputed payments / Card payments` | An ATM withdrawal cannot be disputed with a merchant: counting it would make the rate look better than it is |
| Flagged month | A merchant category whose disputes are far above what its own history predicts | `(disputes - expected) / SQRT(expected) > 4`, where expected = payments x median rate of the 6 previous months. No flag before six months of history exist. | The median is not moved by one earlier bad month |

## Customers

| KPI | Definition | Formula |
|---|---|---|
| Activation within 30 days | Share of new customers who activate their card within 30 days of onboarding | `Activated within 30 days / Customers onboarded` |
| Retention rate | Of the customers who first used their card in month M, share still active N months later. Customers onboarded during the reporting period only. | `Active in M+N / Cohort size` |

## Fee income against budget

| KPI | Definition | Formula |
|---|---|---|
| Total variance | Actual fee income minus budget | `actual_fee - budget_transactions x budget_fee_per_transaction` |
| Volume effect | What the difference in the number of transactions is worth, at the budgeted fee | `(actual_transactions - budget_transactions) x budget_fee_per_transaction` |
| Rate / mix effect | What the difference in fee per transaction is worth, on the actual volume. A change of tariff and a change of channel mix both land here. | `(actual_fee_per_transaction - budget_fee_per_transaction) x actual_transactions` |

Volume effect + rate / mix effect = total variance, to the cent. The pipeline checks it on every run (control M08).
