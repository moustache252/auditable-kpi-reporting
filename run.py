"""Run the whole report with one command:  python run.py

  1. generate the synthetic source extracts (with planted defects)
  2. pseudonymise and minimise the customer data
  3. build the warehouse (staging, star schema, KPIs, reconciliation, analysis)
  4. run the data quality checks; a failed control stops the run
  5. run the statistics
  6. write the deliverables to output/
"""
import os
import sys
import time
import warnings

from src import config, generate_data, pipeline, pseudonymise, quality, report, stats


def main() -> int:
    os.chdir(config.ROOT)
    warnings.filterwarnings("ignore", message="PSEUDO_KEY is not set")
    started = time.time()

    def step(label):
        print(f"[{time.time() - started:5.1f}s] {label}", flush=True)

    step("Generating synthetic source extracts")
    generated = generate_data.generate()
    step("Pseudonymising customer data")
    pseudonymise.run()
    step("Building the warehouse")
    con = pipeline.build()
    manifest = pipeline.manifest(con)
    pipeline.export_model(con)

    step("Running data quality checks")
    results = quality.run(con)
    quality.report(results, manifest)
    for r in results:
        print(f"         {r['check_id']}  {r['status']:<5}  {r['findings']:>6,}  {r['description']}")
    failures = quality.failed(results)
    if failures:
        print(f"\nSTOPPED: {len(failures)} control(s) failed. No report was produced.")
        return 1

    step("Running statistics")
    statistics = stats.run(con)
    step("Writing charts, tables, Excel report, summaries and dashboard")
    report.run(con, statistics, results)
    con.close()

    counts = manifest["row_counts"]
    step("Done")
    print(f"\n  {generated['customers']:,} customers, {counts['ledger_rows_received']:,} ledger rows received, "
          f"{counts['fact_rows']:,} in the fact table")
    print(f"  {counts['duplicate_loads_removed']} duplicates removed, {counts['rows_quarantined']} rows quarantined, "
          f"{counts['reconciliation_breaks']} reconciliation breaks listed")
    print("  Open output/executive_summary.md or output/dashboard.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
