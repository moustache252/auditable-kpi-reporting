"""The demonstration: synthetic files dropped day after day, and the report after each day.

History first: seventeen months already delivered (June 2025 to October 2026), each file dropped
on the day its team delivered it. Then the first days of December 2026, when the November files
arrive: some are right, some are not, and one team is late.

Every file is synthetic. The dates are simulated: the replay runs the daily command as if it were
each of those evenings (python run.py --now ...).
"""
import csv
import hashlib
import shutil
from datetime import date, datetime
from pathlib import Path

from . import config, generate_data, intake

RUN_HOUR = 19                   # the daily run is meant for the evening: a file dropped during the day counts that day
NAMES = {"core_ledger": "ledger_extract_{m}.csv", "processor": "settlement_{m}.csv",
         "crm": "customers_export_{m}.csv", "budget": "Fee budget {m}.xlsx"}
HISTORY_DAY = {"core_ledger": 1, "processor": 2, "crm": 2, "budget": 3}       # day of the following month
HISTORY_LATE = {("processor", "2026-02"): 9, ("budget", "2026-08"): 7}        # two late deliveries in the past
MARKER = "dropped_by_replay.txt"


def _export(source: str, month: str) -> Path:
    return config.DEMO / "exports" / source / f"{month}.{'xlsx' if source == 'budget' else 'csv'}"


# ---------------------------------------------------------------- the files with a problem
def _copy(source: str, month: str):
    return lambda target: shutil.copyfile(_export(source, month), target)


def _pdf(target: Path) -> None:
    """Not a real budget: the first bytes of a PDF are enough for a program to see that it is not a table."""
    target.write_bytes(b"%PDF-1.4\n% Synthetic placeholder: a budget sent as a PDF instead of a table.\n%%EOF\n")


def _workbook(target: Path, rows: list[list], title: str = None) -> None:
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    if title:
        sheet.append([title])
        sheet.append([])
    for row in rows:
        sheet.append(row)
    book.properties.created = book.properties.modified = datetime(2026, 12, 1)
    book.save(target)
    intake.fixed_zip(target)


def _as_excel(source: str, month: str):
    """The same rows as the CSV export, saved from Excel: dates become real dates."""
    def build(target):
        with open(_export(source, month), encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        typed = [rows[0]] + [[intake._as_date(v) or v for v in row] for row in rows[1:]]
        _workbook(target, typed)
    return build


def _renamed_headers(month: str):
    """The November budget with the headers translated by hand."""
    def build(target):
        grid = intake.read_grids(_export("budget", month))[0]
        rows = [[intake._as_date(row[0]), row[1], int(row[2]), float(row[3])] for row in grid[3:]]
        _workbook(target, [["Mois", "Segment", "Nb transactions budget", "Frais par transaction (EUR)"], *rows],
                  title=grid[0][0])
    return build


def _without_column(source: str, month: str, column: str):
    def build(target):
        with open(_export(source, month), encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        at = rows[0].index(column)
        with open(target, "w", encoding="utf-8", newline="") as handle:
            csv.writer(handle, lineterminator="\n").writerows(row[:at] + row[at + 1:] for row in rows)
    return build


def _lunch_rota(target: Path) -> None:
    _workbook(target, [["Day", "Team", "Table booked"], ["Monday", "Card Operations", 6],
                       ["Tuesday", "Finance Controlling", 4], ["Thursday", "Customer Data", 5]])


# What is dropped each day of the first week of December 2026: (file name as dropped, how it is built).
WEEK = [
    ("2026-12-01", "Core Banking Operations and Customer Data deliver November.",
     [("export (3).csv", _copy("core_ledger", "2026-11")),
      ("Customers nov.xlsx", _as_excel("crm", "2026-11"))]),
    ("2026-12-02", "Card Operations exports the wrong month. Finance sends a PDF.",
     [("settlement_2026-11.csv", _copy("processor", "2026-10")),
      ("Budget Nov 2026.pdf", _pdf)]),
    ("2026-12-03", "Card Operations drops the right file. Someone drops the ledger extract a second time.",
     [("settlement_2026-11_corrected.csv", _copy("processor", "2026-11")),
      ("Copy of export (3).csv", _copy("core_ledger", "2026-11"))]),
    ("2026-12-04", "Finance sends an Excel file with the headers translated. A file lands in the wrong folder.",
     [("Budget Nov 2026.xlsx", _renamed_headers("2026-11")),
      ("Team lunch rota.xlsx", _lunch_rota)]),
    ("2026-12-07", "The due date (5 December) has passed. Customer Data re-exports with a column missing.",
     [("customers_export_2026-11_v2.csv", _without_column("crm", "2026-11", "branch_code"))]),
    ("2026-12-08", "Nothing is dropped.", []),
]


# ---------------------------------------------------------------- dropping
def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reset_drop_folder() -> list[Path]:
    """Empty the drop folder of what an earlier replay put there. A file the replay did not drop is
    never deleted: it is moved to kept_from_before_replay/."""
    drop = config.DROP
    marker = config.DEMO / MARKER
    ours = set(marker.read_text(encoding="utf-8").split()) if marker.exists() else set()
    kept = []
    for name in (config.DROP_INBOX, config.DROP_ACCEPTED, config.DROP_REFUSED):
        folder = drop / name
        folder.mkdir(parents=True, exist_ok=True)
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.name != ".gitkeep"):
            if path.name.endswith(".WHY.txt") or _sha(path) in ours:
                path.unlink()
            else:
                target = drop / "kept_from_before_replay" / path.relative_to(drop)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(intake._free_name(target.parent, target.name)))
                kept.append(target)
        for sub in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()
    for name in (config.DROP_REGISTER, config.DROP_RUN_LOG):
        (drop / name).unlink(missing_ok=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")
    return kept


def drop(name: str, build) -> Path:
    """Put one file in the drop folder, as a person would, and remember that the replay did it."""
    target = config.DROP / config.DROP_INBOX / name
    build(target)
    with open(config.DEMO / MARKER, "a", encoding="utf-8") as handle:
        handle.write(_sha(target) + "\n")
    return target


def history(periods: list[str]) -> int:
    """The months before the demonstration: each file dropped and taken on the day it was delivered."""
    by_day = {}
    for month in periods:
        year, m = map(int, month.split("-"))
        following = (year + m // 12, m % 12 + 1)
        for source in NAMES:
            day = date(*following, HISTORY_LATE.get((source, month), HISTORY_DAY[source]))
            by_day.setdefault(day, []).append((source, month))
    for day in sorted(by_day):
        for source, month in by_day[day]:
            drop(NAMES[source].format(m=month), _copy(source, month))
        refused = [v for v in intake.scan(datetime(day.year, day.month, day.day, RUN_HOUR)) if v["status"] != intake.ACCEPTED]
        if refused:
            raise RuntimeError(f"a history file was refused on {day}: {refused}")
    return sum(len(files) for files in by_day.values())


# ---------------------------------------------------------------- the replay
def _short(day: str) -> str:
    return f"{date.fromisoformat(day).day} {date.fromisoformat(day):%B %Y}"


def _money(value) -> str:
    return f"{float(value):,.0f} EUR"


def _day_summary(day: str, story: str, result: dict) -> dict:
    collected = intake.last_finished_month(result["now"].date())
    mine = [d for d in result["deliveries"] if d["period"] == collected]
    facts = result.get("facts")
    summary = {
        "day": day, "story": story, "verdicts": result["verdicts"], "through": result["through"],
        "collected": collected,
        "in": sum(d["status"] in ("ON_TIME", "RECEIVED_LATE") for d in mine),
        "waiting": [d for d in mine if d["status"] == "WAITING"],
        "late": [d for d in result["deliveries"] if d["status"] == "LATE"],
        "files_loaded": len(result.get("loaded", [])),
    }
    if facts is not None:
        last = facts["last"]
        summary.update(month=f"{last['month_start']:%B %Y}", spend=_money(last["spend_eur"]),
                       customers=f"{last['active_customers']:,}", fact_rows=result["manifest"]["row_counts"]["fact_rows"],
                       breaks=result["manifest"]["row_counts"]["reconciliation_breaks"],
                       budget_through=facts["budget_through"])
    return summary


def replay_log(days: list[dict], history_files: int, first: str, last: str) -> str:
    """What happened each day and what the report showed afterwards, written to output/replay_log.md."""
    pretty = lambda day: intake.long_day(datetime.fromisoformat(day))
    lines = [
        "# Replay: one week of drops, and the report after each day",
        "",
        "Written by `python replay.py`. Synthetic files, simulated dates: the daily command is run as if it were "
        f"each of these evenings at {RUN_HOUR}:00.",
        "",
        f"Before the week starts: {history_files} files already delivered and accepted, four a month from "
        f"{intake.month_label(first)} to {intake.month_label(last)}.",
        "",
        "| Day | Dropped | Accepted | Refused | The report shows | Card spend of that month | "
        f"{intake.month_label(days[0]['collected'])} files in | Late |",
        "|---|---:|---:|---:|---|---:|---:|---|",
    ]
    for d in days:
        accepted = sum(v["status"] == intake.ACCEPTED for v in d["verdicts"])
        late = ", ".join(f"{x['team']} ({x['days_late']} d)" for x in d["late"]) or "nobody"
        lines.append(f"| {pretty(d['day'])} | {len(d['verdicts'])} | {accepted} | {len(d['verdicts']) - accepted} | "
                     f"{d.get('month', 'nothing yet')} | {d.get('spend', '')} | {d['in']} of 4 | {late} |")
    for d in days:
        lines += ["", f"## {pretty(d['day'])}", "", d["story"], ""]
        if d["verdicts"]:
            lines += ["| File dropped | Verdict | Recognised as | What the automation says |", "|---|---|---|---|"]
            for v in d["verdicts"]:
                what = intake.BY_KEY[v["source"]].label if v["source"] else "not recognised"
                what += f", {intake.month_label(v['period'])}" if v["period"] else ""
                what += f" ({v['recognised_by']})" if v["recognised_by"] and v["recognised_by"] != "headers" else ""
                says = v["reason"] if v["status"] != intake.ACCEPTED else (
                    f"{int(v['rows']):,} rows, filed in {v['stored_as'].rsplit('/', 1)[0]}/"
                    + (f". {v['reason'][0].upper()}{v['reason'][1:]}." if v["reason"] else ""))
                lines.append(f"| `{v['file_name']}` | {v['status']} | {what} | {says} |")
        else:
            lines.append("No file in the drop folder.")
        lines += ["", f"After the run: the report is published up to **{d.get('month', 'nothing yet')}**, built from "
                      f"{d['files_loaded']} accepted files ({d.get('fact_rows', 0):,} rows in the fact table, "
                      f"{d.get('breaks', 0)} reconciliation breaks listed). "
                      f"{intake.month_label(d['collected'])}: {d['in']} of 4 files accepted."]
        for x in d["waiting"]:
            lines.append(f"- Waiting for {x['team']} ({x['file_expected']}), due on {_short(x['due_date'])}."
                         + (f" Last file refused, {x['last_refusal']}" if x["last_refusal"] else ""))
        for x in d["late"]:
            lines.append(f"- **Late: {x['team']}** ({x['file_expected']} of {intake.month_label(x['period'])}), "
                         f"{x['days_late']} day{'s' if x['days_late'] != 1 else ''} after the due date "
                         f"of {_short(x['due_date'])}."
                         + (f" Last file refused, {x['last_refusal']}" if x["last_refusal"] else ""))
        if d.get("budget_through") and d["through"] and d["budget_through"] < d["through"]:
            lines.append(f"- Fee income against budget stops at {intake.month_label(d['budget_through'])}: "
                         "the budget of the following month has not been accepted.")
    lines.append("")
    text = "\n".join(lines)
    (config.OUTPUT / "replay_log.md").write_text(text, encoding="utf-8")
    return text


def run(daily, say=print, generate: bool = True) -> int:
    """daily: the function behind `python run.py` (passed in so that this module does not import run.py)."""
    if "KPI_DROP_FOLDER" in __import__("os").environ:
        say("KPI_DROP_FOLDER is set: the replay only works in the demonstration folder of the repository. Nothing done.")
        return 2
    if generate or not (config.DEMO / "exports").exists():
        say("Generating the synthetic monthly files of the four teams")
        generate_data.generate()
    periods = sorted(p.stem for p in (config.DEMO / "exports" / "core_ledger").glob("*.csv"))
    kept = reset_drop_folder()
    if kept:
        say(f"{len(kept)} file(s) that the replay did not drop were moved to drop_folder/kept_from_before_replay/")
    intake.write_templates()
    say(f"History: dropping the files of {intake.month_label(periods[0])} to {intake.month_label(periods[-2])}")
    history_files = history(periods[:-1])
    say(f"         {history_files} files accepted\n")

    snapshots = config.OUTPUT / "replay"
    shutil.rmtree(snapshots, ignore_errors=True)
    snapshots.mkdir(parents=True)
    days = []
    for number, (day, story, drops) in enumerate(WEEK, start=1):
        say(f"=== Day {number}: {intake.long_day(datetime.fromisoformat(day))}. {story}", flush=True)
        for name, build in drops:
            drop(name, build)
        result = daily(datetime.fromisoformat(f"{day}T{RUN_HOUR:02d}:00"), simulated=True, say=say)
        if result["exit_code"]:
            return result["exit_code"]
        (snapshots / f"day_{number}_{day}.html").write_text(result["facts"]["snapshot_html"], encoding="utf-8")
        days.append(_day_summary(day, story, result))
        say("")
    replay_log(days, history_files, periods[0], periods[-2])
    say("Replay finished. Read output/replay_log.md, open output/dashboard.html, or look in drop_folder/.")
    return 0
