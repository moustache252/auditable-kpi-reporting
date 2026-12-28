"""The daily run, one command:  python run.py

  1. take what is waiting in the drop folder: recognise each file, check it, file it, write the register
  2. work out which months can be published, and put the accepted files together (one per team and month)
  3. pseudonymise and minimise the customer data
  4. build the warehouse (staging, star schema, KPIs, reconciliation, analysis, files and questions)
  5. run the checks; a failed control stops the run and the previous report stays in place
  6. run the statistics
  7. write the deliverables to output/

Running it twice changes nothing: a file already taken is not in the drop folder any more, and the
report is rebuilt from the same accepted files.

    python run.py                          the run of today
    python run.py --now 2026-12-03T19:00   run as if it were that day (used by the replay and the tests)

To see it work on synthetic files, run  python replay.py  first: it drops a week of files, day by day.
"""
import argparse
import os
import sys
import time
import warnings
from datetime import datetime

from src import config, intake, pipeline, pseudonymise, quality, report, stats


def daily(now: datetime = None, simulated: bool = False, say=print) -> dict:
    """One pass. Returns what happened, for the caller to print or to test."""
    os.chdir(config.ROOT)
    warnings.filterwarnings("ignore", message="PSEUDO_KEY is not set")
    now = (now or datetime.now()).replace(microsecond=0)
    started = time.time()

    def step(label):
        say(f"[{time.time() - started:5.1f}s] {label}", flush=True)

    step(f"Looking in the drop folder ({intake.long_day(now)}, {now:%H:%M}{', simulated date' if simulated else ''})")
    verdicts = intake.scan(now)
    for v in verdicts:
        what = f"{intake.BY_KEY[v['source']].label}, {intake.month_label(v['period'])}" if v.get("period") else "?"
        say(f"         {v['status']:<8}  {v['file_name']}  ->  {what if v['status'] == intake.ACCEPTED else v['reason']}")
    if not verdicts:
        say("         no new file")

    register = intake.read_register()
    deliveries = intake.delivery_status(register, now.date())
    through = intake.closed_through(register)
    result = {"now": now, "verdicts": verdicts, "through": through, "deliveries": deliveries, "exit_code": 0}
    late = [d for d in deliveries if d["status"] == "LATE"]
    for d in late:
        say(f"         LATE      {d['team']}: {d['file_expected']} of {intake.month_label(d['period'])}, "
            f"{d['days_late']} day{'s' if d['days_late'] != 1 else ''} after the due date")

    if through is None:
        intake.update_run_log(config.DROP, now, simulated, register, None, deliveries, "no month can be published yet")
        say("\n  No month can be published yet: the ledger extract, the processor settlement file and the customer\n"
            f"  export of {intake.month_label(config.PERIOD_START[:7])} are needed first. "
            "Run `python replay.py` to see the demonstration.")
        return result

    period_end = intake.month_end(through).isoformat()
    step(f"Putting the accepted files together: published months up to {intake.month_label(through)}")
    loaded = intake.assemble(register, through)
    intake.publish_metadata(register, deliveries, loaded)
    step("Pseudonymising customer data")
    pseudonymise.run(period_end)
    step("Building the warehouse")
    con = pipeline.build(period_end)
    manifest = pipeline.manifest(con, loaded)
    pipeline.export_model(con)

    step("Running the checks")
    results = quality.run(con)
    quality.report(results, manifest)
    for r in results:
        say(f"         {r['check_id']}  {r['status']:<5}  {r['findings']:>6,}  {r['description']}")
    failures = quality.failed(results)
    controls = sum(r["kind"] == "MODEL" for r in results)
    if failures:
        intake.update_run_log(config.DROP, now, simulated, register, through, deliveries,
                              "STOPPED: " + ", ".join(r["check_id"] for r in failures))
        con.close()
        say(f"\nSTOPPED: {len(failures)} control(s) failed. No report was produced; the previous one stays in place.")
        return {**result, "exit_code": 1}
    run_log = intake.update_run_log(config.DROP, now, simulated, register, through, deliveries,
                                    f"{controls} of {controls} passed")

    step("Running statistics")
    statistics = stats.run(con)
    step("Writing charts, tables, Excel report, summaries and dashboard")
    facts = report.run(con, statistics, results, {"now": now, "simulated": simulated, "run_log": run_log})
    con.close()

    counts = manifest["row_counts"]
    step("Done")
    say(f"\n  Report published up to {intake.month_label(through)}, from {len(loaded)} accepted files")
    say(f"  {counts['ledger_rows_received']:,} ledger rows received, {counts['fact_rows']:,} in the fact table, "
        f"{counts['duplicate_loads_removed']} duplicates removed, {counts['rows_quarantined']} rows quarantined, "
        f"{counts['reconciliation_breaks']} reconciliation breaks listed")
    say("  Open output/dashboard.html or output/executive_summary.md")
    return {**result, "facts": facts, "manifest": manifest, "loaded": loaded}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The daily run: drop folder in, report out.")
    parser.add_argument("--now", help="run as if it were this moment, for example 2026-12-03T19:00")
    args = parser.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else None
    return daily(now, simulated=bool(args.now))["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
