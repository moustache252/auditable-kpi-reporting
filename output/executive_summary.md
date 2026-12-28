# Executive summary

Card payments, 2025-06-01 to 2026-11-30. Fictional bank, synthetic data. Every figure below is produced by the pipeline and can be traced to a table in `output/tables/`.

**Inputs.** Last update: 8 December 2026 at 19:00 (simulated date). The report is built from 54 accepted files: one per team and month, and only the latest customer export. November 2026: 3 of 4 files accepted. Late: Finance Controlling (Fee budget of November 2026, 3 days). 6 files were refused since 2 Dec 2026, each with a written reason (`output/tables/file_register.csv`).

## 1. The report now ties out to the cent, and it shows where the two systems disagree

The ledger and the card processor disagree on 570 of 261,102 card payments (0.22%). Every euro of difference is explained by a listed break:

- 120 payments settled by the processor are missing in the ledger (4,658.62 EUR). The KPIs, built on the ledger, are understated by that amount.
- 90 payments carry a different amount in the two systems (net +1,632.90 EUR).
- 60 payments booked in the ledger are unknown to the processor (3,152.03 EUR).
- 300 payments were settled at the end of one month and booked at the start of the next. No money is at stake, but monthly totals move.

**Recommendation.** Send the break list (`recon_breaks.csv`) to the ledger and processor owners, and agree one cut-off rule for month-end so that timing differences stop appearing in the monthly figures.

## 2. Card spend is well above last year

In November 2026: 937,499 EUR of card spend (+34.1% on the same month a year earlier), 4,447 active customers (from 2,829 in June 2025), average transaction 49.02 EUR. Three months after their first card payment, 81% of new customers are still active.

## 3. Disputes on online marketplaces need an explanation

In September and October 2026, 4.4% of online marketplace payments were disputed, against a usual 1.3%: 241 disputes where about 71 were expected. The rate is back to 1.3% in the latest month. No other category was flagged.

**Recommendation.** Ask the fraud and card teams what happened in those two months (one merchant, one campaign, a fraud wave?) before the next report. The monitoring now runs every month.

## 4. Fee income is close to budget, but two opposite effects hide behind the total

Since the ATM fee change of 01 July 2026 and up to October 2026 (the budget of the following month has not been accepted yet), fee income is 16,777 EUR against a budget of 16,637 EUR (+140 EUR). The fee earned per transaction is higher than budgeted (+1,137 EUR), while fewer transactions were made than budgeted (-997 EUR). Paid ATM withdrawals went from 38.3 to 34.2 per 100 active customers a month (five months before the change against the months after).

**Recommendation.** Report the two effects separately, not the total alone. Follow paid withdrawals per customer month by month: if they keep falling, the rate effect will stop covering the volume effect.

## 5. The new onboarding flow works, and that is all the test proves

Customers onboarded with flow B activated their card within 30 days in 60.3% of cases, against 48.6% with flow A: +11.7 points (95 % confidence interval +6.4 to +17.0, p < 0.001, 648 and 675 customers). The result is statistically significant, the two groups are balanced, and a test of this size detects lifts from 7.7 points upwards.

Two things the test does not show:

- That flow B customers spend more. The difference in monthly spend is -2.5 % (interval -9.9 % to +5.4 %, p = 0.518): no evidence of an effect.
- That it works better in one segment than in another. Lifts by segment: Premium +11.8 points (n = 235), Retail +10.4 points (n = 846), Young +15.7 points (n = 242). A test of whether the effect differs between segments gives p = 0.748: no evidence of a difference.

**Recommendation.** Roll out flow B to all new customers. Do not present segment differences or a spend effect as findings.
