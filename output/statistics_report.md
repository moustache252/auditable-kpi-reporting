# Statistics report

Synthetic data. The rule applied throughout: a difference is presented as a finding only if it is statistically significant at the 5% level and its confidence interval excludes zero.

## A/B test: onboarding flow and card activation within 30 days

| | Flow A (current) | Flow B (new) |
|---|---:|---:|
| Customers | 648 | 675 |
| Activated within 30 days | 48.6% | 60.3% |

| Check | Result | Reading |
|---|---|---|
| Difference B - A | +11.7 points, 95 % CI +6.4 to +17.0 | The interval excludes zero |
| Two-proportion z-test | z = 4.27, p < 0.001 | Significant at 5% |
| Sample ratio (chi-square) | p = 0.458 | Groups are balanced, the split worked |
| Sensitivity of the test | 7.7 points | Smallest lift a test of this size detects with 80 % power |

### By segment (p-values corrected for three comparisons, Holm method)

| Segment | Customers | Flow A | Flow B | Difference | Raw p | Corrected p | Significant |
|---|---:|---:|---:|---:|---:|---:|---|
| Premium | 235 | 46.0% | 57.8% | +11.8 pts | 0.072 | 0.072 | No |
| Retail | 846 | 49.1% | 59.6% | +10.4 pts | 0.002 | 0.007 | Yes |
| Young | 242 | 49.6% | 65.3% | +15.7 pts | 0.014 | 0.027 | Yes |

Cutting a test into segments multiplies the chances of a false positive. The correction is what stops a small segment from being presented as a discovery.

Does the effect differ between segments? Likelihood-ratio test of the flow x segment interaction (logistic regression): p = 0.748. No evidence that it does: the overall lift is the figure to report.

### Secondary question: do flow B customers spend more once active?

Welch t-test on log monthly spend, 377 and 417 active customers. Median monthly spend 154 EUR (A) and 154 EUR (B). Difference -2.5 %, 95 % CI -9.9 % to +5.4 %, p = 0.518. No evidence of an effect: this is not reported as a finding.

## Regression: what goes with a higher monthly card spend

Ordinary least squares on log monthly spend, 5,553 customers with at least three active months, heteroskedasticity-robust standard errors (HC3). Effects are in % of monthly spend, all else equal.

| Factor | Effect on monthly spend | 95 % CI | p | Significant |
|---|---:|---:|---:|---|
| Premium segment (vs Retail) | +185.8 % | +181.5 % to +190.1 % | < 0.001 | Yes |
| Young segment (vs Retail) | +8.4 % | +5.4 % to +11.3 % | < 0.001 | Yes |
| Age 18-27 (vs 40-54) | -10.6 % | -12.9 % to -8.2 % | < 0.001 | Yes |
| Age 28-39 (vs 40-54) | -5.1 % | -6.8 % to -3.4 % | < 0.001 | Yes |
| Age 55-69 (vs 40-54) | +4.3 % | +2.5 % to +6.2 % | < 0.001 | Yes |
| Age 70+ (vs 40-54) | +11.2 % | +7.7 % to +14.7 % | < 0.001 | Yes |
| One more year as a customer | +3.4 % | +3.1 % to +3.6 % | < 0.001 | Yes |
| Online share of payments, +10 points | +1.1 % | +0.7 % to +1.5 % | < 0.001 | Yes |

R² = 0.767 on the data used to fit the model, 0.766 on customers it has not seen (5-fold cross-validation). The two are close: the model is not over-fitted.

Reading limits. This is observational data: the regression shows what goes together, not what causes what. Only the A/B test above, where customers were assigned at random, supports a causal statement.
