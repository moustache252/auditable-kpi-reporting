"""The demonstration, one command:  python replay.py

  1. generates the synthetic monthly files of the four teams (with planted defects)
  2. drops seventeen months of history in the drop folder, file by file, on the day each was delivered
  3. replays the first week of December 2026: each day some files are dropped (right ones,
     wrong ones, none), then the daily command runs as if it were that evening
  4. writes what happened each day to output/replay_log.md and keeps one snapshot of the
     dashboard per day in output/replay/

It starts from an empty drop folder every time. A file the replay did not drop itself is never
deleted: it is moved to drop_folder/kept_from_before_replay/.

    python replay.py                  everything, about three minutes
    python replay.py --keep-exports   reuse the monthly files already generated in data/demo/exports/
"""
import argparse
import sys

from run import daily
from src import demo


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Replay a week of drops on synthetic files.")
    parser.add_argument("--keep-exports", action="store_true", help="do not regenerate the synthetic monthly files")
    args = parser.parse_args(argv)
    return demo.run(daily, generate=not args.keep_exports)


if __name__ == "__main__":
    sys.exit(main())
