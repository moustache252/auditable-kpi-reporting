# Auditable KPI reporting

**From a monthly Excel report built by hand to a pipeline that reconciles two systems, checks itself, and says how sure it is of each result.**

A data analyst project in SQL, Python and Power BI, set in a fictional Luxembourg retail bank.
All data is synthetic: no real customer, card or bank appears anywhere in this repository.

![Card spend by month](output/charts/spend_trend.png)

## The business problem

A card payments team builds its monthly report in Excel. Two extracts are pasted in by hand, one from the
core banking ledger and one from the card processor. Nobody can say whether the two agree, a figure cannot
be traced back to its source, and customer names sit in the workbook.

The business asks three questions:

1. **Can we trust the monthly figures?**
2. **How is the card business doing, and where should we look?**
3. **Did the new onboarding flow work, and are we sure?**

## What the pipeline answers

The full text, with every figure, is in [`output/executive_summary.md`](output/executive_summary.md).

| Question | Answer from the data | Evidence |
|---|---|---|
| Can we trust the figures? | The ledger and the processor disagree on 570 of 261,102 card payments. Every euro of difference is explained by a listed break; 120 settled payments are missing in the ledger. | [reconciliation](output/tables/recon_monthly.csv), [break list](output/tables/recon_breaks.csv) |
| Is the data clean? | 22 checks run on every load. The checks on the source files raised 4,950 findings: each one is repaired, quarantined or reported. The 11 controls on the model pass. | [data quality report](output/data_quality_report.md) |
| How is the business doing? | Card spend is up 34 % on the same month a year earlier; 81 % of new customers still use their card three months later. | [monthly KPIs](output/tables/kpi_monthly.csv) |
| Where should we look? | Disputes on online marketplaces went from 1.3 % to 4.4 % of payments for two months. Fee income is close to budget, but two opposite effects hide behind the total: more fee per transaction, fewer transactions. | [dispute monitoring](output/tables/dispute_monitoring.csv), [fee variance](output/tables/fee_variance.csv) |
| Did the new onboarding flow work? | Yes: +11.7 points of card activation (95 % CI +6.4 to +17.0, p < 0.001). It does not show that those customers spend more, nor that one segment reacts more than another. | [statistics report](output/statistics_report.md) |

![Reconciliation breaks](output/charts/reconciliation_breaks.png)
![A/B test](output/charts/ab_test.png)
![Dispute monitoring](output/charts/dispute_monitoring.png)
![Fee variance](output/charts/fee_variance.png)

## How it works

```mermaid
flowchart LR
    A[Source extracts<br>CRM, ledger, processor, budget] --> B[Pseudonymise<br>and minimise]
    B --> C[Staging<br>typed, standardised,<br>deduplicated]
    C --> Q[(Quarantine<br>with a reason)]
    C --> D[Star schema<br>1 fact, 3 dimensions]
    D --> E[KPIs, reconciliation,<br>variance, monitoring]
    E --> F{22 checks}
    F -- a control fails --> S[Run stops,<br>no report]
    F -- all controls pass --> G[Dashboard, Excel report,<br>summaries, Power BI model]
```

One command runs everything, in about a minute:

```bash
pip install -r requirements.txt
python run.py
python -m unittest discover -s tests -v
```

## What each part shows

| Skill | Where to look |
|---|---|
| SQL: joins, CTEs, window functions | [`sql/03_kpis.sql`](sql/03_kpis.sql) (`LAG`, rolling `AVG`, year-to-date `SUM`, `DENSE_RANK`, `FIRST_VALUE`), [`sql/01_staging.sql`](sql/01_staging.sql) (`ROW_NUMBER` to remove duplicate loads), [`sql/05_analysis.sql`](sql/05_analysis.sql) (`MEDIAN` over a moving window) |
| Data modelling: star schema | [`sql/02_star_schema.sql`](sql/02_star_schema.sql), [`powerbi/README.md`](powerbi/README.md) |
| Data quality and reconciliation | [`src/quality.py`](src/quality.py), [`sql/04_reconciliation.sql`](sql/04_reconciliation.sql) |
| Applied statistics | [`src/stats.py`](src/stats.py): two-proportion z-test, confidence intervals, sample ratio check, test sensitivity, Holm correction, interaction test, regression with robust errors and cross-validation |
| KPI design | [`docs/kpi_dictionary.md`](docs/kpi_dictionary.md): one definition, one formula, one owner per KPI |
| Dashboards and Power BI | [`powerbi/measures.dax`](powerbi/measures.dax), [`output/dashboard.html`](output/dashboard.html) |
| Replacing manual Excel reporting | [`output/monthly_report.xlsx`](output/monthly_report.xlsx), written by the pipeline |
| Variance analysis | Fee income against budget, split into a volume effect and a rate / mix effect that add up to the total |
| Data protection (GDPR) | [`src/pseudonymise.py`](src/pseudonymise.py), [`docs/data_protection.md`](docs/data_protection.md) |
| Traceability | [`docs/data_lineage.md`](docs/data_lineage.md), [`output/run_manifest.json`](output/run_manifest.json) |
| Telling the story | [`output/executive_summary.md`](output/executive_summary.md): five findings, each with a recommendation |

## How I know the controls work

The data generator breaks the data on purpose and writes down exactly which rows it broke.
The tests then compare that answer key with what the pipeline found, row by row.

| Defect planted in the source data | Planted | Found | What the pipeline does |
|---|---:|---:|---|
| Rows loaded twice | 180 | 180 | Keeps the most recent load |
| Amount zero or negative | 25 | 25 | Quarantine |
| Date outside the reporting period | 15 | 15 | Quarantine |
| Customer unknown to the CRM | 40 | 40 | Quarantine |
| Channel code that does not exist | 10 | 10 | Quarantine |
| Channel typed in a non-standard way | 4,430 | 4,430 | Standardised |
| Merchant category missing | 250 | 250 | Labelled "Unknown", reported |
| Payment missing in the ledger | 120 | 120 | Listed for investigation |
| Payment missing at the processor | 60 | 60 | Listed for investigation |
| Different amount in the two systems | 90 | 90 | Listed for investigation |
| Settled in one month, booked in the next | 300 | 300 | Listed, month totals explained |
| Two months of abnormal disputes | 2 | 2 | Flagged, no false alarm in 18 months |

20 tests, run on every push by GitHub Actions.

## Limits

- **The data is synthetic.** The defects and the effects were planted, so the pipeline finds what it was built
  to find. Real data is messier and would need more rules.
- **No Power BI report file.** The repository contains the star schema, ready to load, and the DAX measures.
  The report itself is not included.
- **One local engine.** The SQL runs on DuckDB. A few functions (`FILTER`, `EXCLUDE`, `MEDIAN` as a window
  function) would need adapting on another platform.
- **The regression is observational.** It shows what goes together, not what causes what. Only the A/B test,
  where customers were assigned at random, supports a causal statement.

Built with an AI coding assistant (Claude Code). The answer key and the tests are what make the output
something to verify rather than something to trust.

## Author

Mustapha Mohamed Yusuf, data analyst · [LinkedIn](https://www.linkedin.com/in/mustapha-yusuf-84243a217)

© 2026 Mustapha Mohamed Yusuf. All rights reserved. The code is published to be read; please ask before reusing it.
