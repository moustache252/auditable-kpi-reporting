"""Run the last day again and check that nothing changed: not a file, not a row, not a figure.

To be run after `python replay.py`:

    python tests/rerun_changes_nothing.py

It takes the date of the last run from the run log, runs the daily command once more for that
same date, and compares a fingerprint of everything before and after: the register, the content
of the drop folder, the files given to the pipeline, and every file of output/.
"""
import csv
import hashlib
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from run import daily            # noqa: E402
from src import config           # noqa: E402


def fingerprint() -> dict:
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    files = [p for folder in (config.OUTPUT, config.RAW) for p in folder.rglob("*") if p.is_file()]
    files += [config.DROP / config.DROP_REGISTER, config.DROP / config.DROP_RUN_LOG]
    result = {p.relative_to(config.ROOT).as_posix(): sha(p) for p in files}
    result["files in the drop folder"] = sorted(p.relative_to(config.DROP).as_posix()
                                                for p in config.DROP.rglob("*") if p.is_file())
    return result


def main() -> int:
    with open(config.DROP / config.DROP_RUN_LOG, encoding="utf-8", newline="") as handle:
        last = list(csv.DictReader(handle))[-1]
    before = fingerprint()
    result = daily(datetime.fromisoformat(last["run_at"]), simulated=last["simulated_date"] == "yes",
                   say=lambda *a, **k: None)
    after = fingerprint()
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    print(f"Run of {last['run_date']} done again: {len(result['verdicts'])} new file, "
          f"{len(before) - 1} files compared, {len(changed)} changed.")
    for name in changed:
        print("  changed:", name)
    return 1 if changed or result["exit_code"] else 0


if __name__ == "__main__":
    sys.exit(main())
