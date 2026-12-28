"""The drop folder: recognise, check and file what the teams drop, and keep a register.

A person does one thing: put a file in drop_folder/1_drop_your_file_here/.
At each run the automation then takes every file it finds there and:

  1. reads it, Excel or CSV, whatever its name
  2. recognises it from its content: which team's file it is and which month it covers
  3. checks it: headers, dates, values, month, duplicate
  4. files it: an accepted file goes to 2_accepted/<source>/<month>/, a refused file goes to
     3_refused/ with a note that says why in plain words and what to do
  5. writes one line in the register: who, which month, how many rows, accepted or refused,
     why, when

The report is rebuilt from the accepted files only, and from one file per team and month (the
latest accepted version). Dropping the same file twice can therefore never load its rows twice.
"""
import csv
import hashlib
import io
import re
import shutil
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from . import config

ACCEPTED, REFUSED = "ACCEPTED", "REFUSED"
HEADER_SEARCH_ROWS = 20      # a title or a blank line above the headers is fine
SAMPLE_ROWS = 200            # rows read to recognise a file whose headers were changed
STRAY_DATE_SHARE = 0.05      # up to 5 % of rows dated outside the month are left to the row controls
REGISTER_COLUMNS = ["received_on", "received_at", "file_name", "team", "source", "period", "rows", "status",
                    "reason_code", "reason", "version", "replaces", "recognised_by", "stored_as", "sha256",
                    "content_hash"]
RUN_LOG_COLUMNS = ["run_date", "run_at", "files_found", "accepted", "refused", "report_through",
                   "deliveries_late", "controls", "simulated_date"]
IGNORED_NAMES = {".gitkeep", "desktop.ini", "thumbs.db", ".ds_store"}


@dataclass(frozen=True)
class Source:
    key: str
    team: str                  # who drops the file
    label: str                 # what the file is, in words
    columns: tuple             # the headers of the template
    date_column: str           # the column that says which month the file covers
    types: dict                # columns the pipeline cannot repair by itself, and what they must hold
    unique: tuple              # columns that identify a row; empty when reloads are handled downstream
    needed_to_publish: bool    # a month is published once every file of this kind is accepted
    raw_name: str              # the file the pipeline reads once the accepted files are put together
    values: tuple              # what the columns hold: recognises a file whose headers were changed
    not_values: tuple
    name_hints: tuple          # only used to guess the team of a file that cannot be read at all
    template: str


SOURCES = [
    Source("core_ledger", "Core Banking Operations", "Ledger extract",
           ("ledger_id", "txn_ref", "customer_id", "booking_date", "amount_eur", "fee_eur", "channel",
            "merchant_category", "status", "dispute_flag", "loaded_at"),
           "booking_date",
           {"ledger_id": "whole number", "txn_ref": "text", "customer_id": "text", "dispute_flag": "true or false",
            "loaded_at": "date and time"},
           (), True, "core_ledger_transactions.csv", ("txn", "status"), (), ("ledger",),
           "ledger_extract_TEMPLATE.csv"),
    Source("processor", "Card Operations", "Processor settlement file",
           ("txn_ref", "settlement_date", "amount_eur", "card_scheme"),
           "settlement_date",
           {"txn_ref": "text", "settlement_date": "date", "amount_eur": "number"},
           ("txn_ref",), True, "processor_settlement.csv", ("txn", "scheme"), (), ("settlement", "processor"),
           "processor_settlement_TEMPLATE.csv"),
    Source("crm", "Customer Data", "Customer export",
           ("customer_id", "first_name", "last_name", "email", "birth_date", "commune", "segment", "branch_code",
            "onboarding_date", "onboarding_flow", "card_activation_date", "extract_date"),
           "extract_date",
           {"customer_id": "text", "birth_date": "date", "segment": "text", "branch_code": "text",
            "onboarding_date": "date", "onboarding_flow": "text", "card_activation_date": "date or empty"},
           ("customer_id",), True, "crm_customers.csv", ("customer", "email"), (), ("customer", "crm"),
           "customer_export_TEMPLATE.csv"),
    Source("budget", "Finance Controlling", "Fee budget",
           ("month_start", "segment", "budget_transactions", "budget_fee_per_transaction_eur"),
           "month_start",
           {"month_start": "date", "segment": "text", "budget_transactions": "whole number",
            "budget_fee_per_transaction_eur": "number"},
           ("month_start", "segment"), False, "finance_budget.csv", ("segment",), ("txn", "customer"), ("budget",),
           "fee_budget_TEMPLATE.xlsx"),
]
BY_KEY = {s.key: s for s in SOURCES}

VALUE_KINDS = {
    "txn": lambda v: re.fullmatch(r"TX\d{6,}", v) is not None,
    "status": lambda v: v.upper() in ("BOOKED", "REVERSED"),
    "scheme": lambda v: v.upper() in ("VISA", "MASTERCARD"),
    "customer": lambda v: re.fullmatch(r"C\d{6}", v) is not None,
    "email": lambda v: "@" in v,
    "segment": lambda v: v in ("Retail", "Young", "Premium"),
}

WHAT_TO_DO = {
    "UNREADABLE": "Save the table as Excel (.xlsx) or CSV and drop it again.",
    "EMPTY": "Fill the file in, then drop it again.",
    "UNRECOGNISED": "Start from the template of your team (folder templates) and drop the file again.",
    "MISSING_COLUMN": "Put the missing column back, with the header of the template, and drop the file again.",
    "RENAMED_HEADER": "Put the headers of the template back, exactly as they are written, and drop the file again.",
    "UNREADABLE_DATES": "Write the dates as year-month-day, for example 2026-11-30, and drop the file again.",
    "SEVERAL_MONTHS": "Drop one file per month.",
    "WRONG_PERIOD": "Check the month of the export, then drop the right file.",
    "INVALID_VALUES": "Correct the rows listed above and drop the file again.",
    "DUPLICATE_ROWS": "Remove the repeated rows and drop the file again.",
    "DUPLICATE": "Nothing to do: the first copy is already in the report.",
}

MONTH_WORDS = {name: i for i, names in enumerate([
    ("jan", "january", "janvier"), ("feb", "february", "fev", "fevrier", "février"), ("mar", "march", "mars"),
    ("apr", "april", "avr", "avril"), ("may", "mai"), ("jun", "june", "juin"), ("jul", "july", "juil", "juillet"),
    ("aug", "august", "aout", "août"), ("sep", "sept", "september", "septembre"), ("oct", "october", "octobre"),
    ("nov", "november", "novembre"), ("dec", "december", "décembre", "decembre")], start=1) for name in names}


class Refusal(Exception):
    """A file that cannot be accepted, with the reason to give to the team."""

    def __init__(self, code, reason, **known):
        super().__init__(reason)
        self.code, self.reason, self.known = code, reason, known


# ---------------------------------------------------------------- small helpers
def month_label(period: str) -> str:
    return datetime.strptime(period, "%Y-%m").strftime("%B %Y") if period else ""


def long_day(day) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def month_end(period: str) -> date:
    year, month = map(int, period.split("-"))
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def due_date(period: str) -> date:
    return month_end(period) + timedelta(days=config.DUE_DAY)


def months(first: str, last: str) -> list[str]:
    result, (year, month) = [], map(int, first.split("-"))
    while f"{year:04d}-{month:02d}" <= last:
        result.append(f"{year:04d}-{month:02d}")
        year, month = year + month // 12, month % 12 + 1
    return result


def last_finished_month(today: date) -> str:
    return (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def _norm(header) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(header).strip().lower()).strip("_")


def _as_date(value: str):
    value = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T]00:00(:00)?)?", value):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _holds(kind: str, value: str) -> bool:
    value = value.strip()
    if kind == "date or empty":
        return value == "" or _as_date(value) is not None
    if value == "":
        return False
    if kind == "text":
        return True
    if kind == "date":
        return _as_date(value) is not None
    if kind == "whole number":
        return re.fullmatch(r"-?\d+", value) is not None
    if kind == "number":
        return re.fullmatch(r"-?\d+(\.\d+)?", value) is not None
    if kind == "true or false":
        return value.lower() in ("true", "false", "1", "0")
    if kind == "date and time":
        try:
            datetime.fromisoformat(value)
            return re.match(r"\d{4}-\d{2}-\d{2}", value) is not None
        except ValueError:
            return False
    raise ValueError(kind)


def _rows_text(numbers: list[int]) -> str:
    shown = ", ".join(str(n) for n in numbers[:5])
    return f"row{'s' if len(numbers) > 1 else ''} {shown}" + (" and others" if len(numbers) > 5 else "") + " of the file"


def period_in_name(name: str):
    """The month a file name announces, as (year or None, month), or None when it says nothing clear."""
    stem = Path(name).stem.lower()
    if re.search(r"(?<!\d)20\d{2}[-_. ]?\d{2}[-_. ]?\d{2}(?!\d)", stem):
        return None                                   # a full date is usually the day of the export
    found = re.search(r"(?<!\d)(20\d{2})[-_. ]?(0[1-9]|1[0-2])(?!\d)", stem)
    if found:
        return int(found.group(1)), int(found.group(2))
    found = re.search(r"(?<!\d)(0[1-9]|1[0-2])[-_. ](20\d{2})(?!\d)", stem)
    if found:
        return int(found.group(2)), int(found.group(1))
    words = re.findall(r"[a-zéû]+|\d+", stem)
    named = [MONTH_WORDS[w] for w in words if w in MONTH_WORDS]
    if len(named) == 1:
        years = [int(w) for w in words if re.fullmatch(r"20\d{2}", w)]
        return (years[0] if len(years) == 1 else None), named[0]
    return None


def source_in_name(name: str):
    hits = [s for s in SOURCES if any(hint in name.lower() for hint in s.name_hints)]
    return hits[0] if len(hits) == 1 else None


# ---------------------------------------------------------------- reading
def _cell(value) -> str:
    """An Excel cell as the text a CSV export would hold."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def read_grids(path: Path) -> list[list[list[str]]]:
    """The file as one grid of text cells per sheet. Raises Refusal when it cannot be read as a table."""
    raw = path.read_bytes()
    if not raw.strip():
        raise Refusal("EMPTY", "The file is empty.")
    kind = path.suffix.lower().lstrip(".") or "file without extension"
    if raw[:4] == b"%PDF":
        raise Refusal("UNREADABLE", "This file cannot be read as a table: it is a PDF.")
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise Refusal("UNREADABLE", "This file cannot be read: it is in an old Office format (.xls or .doc).")
    if raw[:4] == b"PK\x03\x04":
        try:
            from openpyxl import load_workbook
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            grids = [[[_cell(v) for v in row] for row in sheet.iter_rows(values_only=True)] for sheet in book.worksheets]
            book.close()
        except Exception:
            raise Refusal("UNREADABLE", f"This file cannot be read as a table: it is not an Excel workbook "
                                        f"(.{kind}), or it is damaged.") from None
        grids = [g for g in grids if any(any(c.strip() for c in row) for row in g)]
        if not grids:
            raise Refusal("EMPTY", "The workbook has no filled sheet.")
        return grids
    if b"\x00" in raw[:4096] or kind in ("png", "jpg", "jpeg", "gif", "docx", "pptx", "zip", "msg"):
        raise Refusal("UNREADABLE", f"This file cannot be read as a table (.{kind}).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    lines = [line for line in text.splitlines() if line.strip()][:HEADER_SEARCH_ROWS]
    delimiter = max(",;\t|", key=lambda d: sum(line.count(d) for line in lines))
    return [list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))]


def _data_rows(grid: list[list[str]], header_at: int) -> list[list[str]]:
    """The rows under the headers, blank lines left out. Used to count a file and to load it: same rule."""
    return [row for row in grid[header_at + 1:] if "".join(row).strip()]


def _column_kinds(header_width: int, rows: list[list[str]]) -> set:
    kinds = set()
    for i in range(header_width):
        cells = [row[i].strip() for row in rows if i < len(row) and row[i].strip()]
        for kind, test in VALUE_KINDS.items():
            if cells and sum(1 for v in cells if test(v)) >= 0.9 * len(cells):
                kinds.add(kind)
    return kinds


def recognise(grid: list[list[str]]):
    """(source, index of the header row, how it was recognised), or None. Headers first, then values."""
    best = (0.0, 0, None)
    for i, row in enumerate(grid[:HEADER_SEARCH_ROWS]):
        names = {_norm(c) for c in row}
        for source in SOURCES:
            score = sum(c in names for c in source.columns) / len(source.columns)
            if score > best[0]:
                best = (score, i, source)
    if best[0] >= 0.6:
        return best[2], best[1], "headers"
    for i, row in enumerate(grid[:HEADER_SEARCH_ROWS]):
        if sum(bool(c.strip()) for c in row) >= 2:
            kinds = _column_kinds(len(row), grid[i + 1:i + 1 + SAMPLE_ROWS])
            for source in SOURCES:
                if all(k in kinds for k in source.values) and not any(k in kinds for k in source.not_values):
                    return source, i, "values"
            return None
    return None


# ---------------------------------------------------------------- the register
def read_register(drop: Path = None) -> list[dict]:
    path = Path(drop or config.DROP) / config.DROP_REGISTER
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with open(temporary, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def active_files(register: list[dict]) -> dict:
    """The file that counts for each team and month: the latest accepted version."""
    active = {}
    for line in register:
        if line["status"] == ACCEPTED:
            active[(line["source"], line["period"])] = line
    return active


def closed_through(register: list[dict]):
    """The last month that can be published: every month up to it has all the files needed."""
    active, last = active_files(register), None
    needed = [s.key for s in SOURCES if s.needed_to_publish]
    for period in months(config.PERIOD_START[:7], max([p for _, p in active] or ["0000-00"])):
        if not all((key, period) in active for key in needed):
            break
        last = period
    return last


# ---------------------------------------------------------------- checking one file
def check(path: Path, register: list[dict], today: date) -> dict:
    """Everything the register says about one file, except where it was filed."""
    path = Path(path)
    raw = path.read_bytes()
    line = {"file_name": path.name, "team": "", "source": "", "period": "", "rows": "", "status": REFUSED,
            "reason_code": "", "reason": "", "version": "", "replaces": "", "recognised_by": "",
            "sha256": hashlib.sha256(raw).hexdigest(), "content_hash": ""}
    try:
        line.update(_examine(path, register, today))
        line["status"] = ACCEPTED
    except Refusal as refusal:
        line.update(refusal.known)
        line.update(reason_code=refusal.code, reason=refusal.reason)
        if not line["source"]:                       # the name is only a last resort, and it is said
            guess = source_in_name(path.name)
            if guess:
                line.update(source=guess.key, team=guess.team, recognised_by="file name only")
    return line


def _examine(path: Path, register: list[dict], today: date) -> dict:
    known = {}
    try:
        for grid in read_grids(path):
            found = recognise(grid)
            if found:
                break
        else:
            raise Refusal("UNRECOGNISED", "This file does not look like any of the four files the report expects "
                                          "(ledger extract, processor settlement file, customer export, fee budget).")
        source, header_at, how = found
        header = [c.strip() for c in grid[header_at]]
        rows = _data_rows(grid, header_at)
        known.update(source=source.key, team=source.team, recognised_by=how, rows=len(rows))

        names = [_norm(c) for c in header]
        missing = [c for c in source.columns if c not in names]
        unknown = [h for h, n in zip(header, names) if n and n not in source.columns]
        position = {c: names.index(c) for c in source.columns if c in names}
        column = lambda name: [row[position[name]] if position[name] < len(row) else "" for row in rows]

        # Which month is it about? Worked out before the header check, so that a refusal can say it.
        if source.date_column in position:
            dates = column(source.date_column)
        else:                                          # header changed: take the column that holds dates
            candidates = [[row[i] if i < len(row) else "" for row in rows] for i in range(len(header))]
            candidates = [c for c in candidates if c and all(_as_date(v) for v in c)]
            dates = candidates[0] if len(candidates) == 1 else []
        parsed = [_as_date(v) for v in dates]
        by_month = Counter(d.strftime("%Y-%m") for d in parsed if d)
        if by_month:
            known["period"] = by_month.most_common(1)[0][0]

        if missing:
            same_shape = len(header) == len(source.columns)
            renamed = unknown and all(
                (same_shape and names[source.columns.index(m)] not in source.columns)
                or any(SequenceMatcher(None, m, _norm(u)).ratio() >= 0.6 for u in unknown) for m in missing)
            expected = ", ".join(missing)
            if renamed:
                raise Refusal("RENAMED_HEADER", f"The headers were changed. Expected and not found: {expected}. "
                                                f"Found instead: {', '.join(unknown)}.")
            raise Refusal("MISSING_COLUMN", f"{'A column is' if len(missing) == 1 else 'Columns are'} missing: {expected}.")
        if not rows:
            raise Refusal("EMPTY", "The file has headers but no row.")

        unreadable = [header_at + 2 + i for i, (v, d) in enumerate(zip(dates, parsed)) if d is None and v.strip()]
        if len(unreadable) > STRAY_DATE_SHARE * len(rows):
            example = dates[unreadable[0] - header_at - 2].strip()[:20]
            raise Refusal("UNREADABLE_DATES", f"Column {source.date_column} must hold dates written like 2026-11-30. "
                                              f"{len(unreadable):,} of {len(rows):,} rows are written differently "
                                              f"(for example {example}).")
        if not by_month:
            raise Refusal("UNREADABLE_DATES", f"Column {source.date_column} is empty: the month of the file is unknown.")
        period, in_month = by_month.most_common(1)[0]
        if in_month < (1 - STRAY_DATE_SHARE) * sum(by_month.values()):
            shares = ", ".join(f"{month_label(p)}: {n / sum(by_month.values()):.0%} of the rows"
                               for p, n in by_month.most_common(3))
            raise Refusal("SEVERAL_MONTHS", f"The file mixes several months ({shares}).")

        announced = period_in_name(path.name)
        if announced and (announced[1] != int(period[5:]) or announced[0] not in (None, int(period[:4]))):
            said = month_label(f"{announced[0] or int(period[:4]):04d}-{announced[1]:02d}")
            said = said if announced[0] else said.split()[0]
            raise Refusal("WRONG_PERIOD", f"The name of the file says {said}, but its rows are dated {month_label(period)}.")
        if period < config.PERIOD_START[:7]:
            raise Refusal("WRONG_PERIOD", f"The rows are dated {month_label(period)}, before the first month of the "
                                          f"report ({month_label(config.PERIOD_START[:7])}).")
        if month_end(period) >= today:
            raise Refusal("WRONG_PERIOD", f"The rows are dated {month_label(period)}, a month that is not over yet.")

        for name, kind in source.types.items():
            wrong = [header_at + 2 + i for i, v in enumerate(column(name)) if not _holds(kind, v)]
            if wrong:
                raise Refusal("INVALID_VALUES", f"Column {name} must hold a {kind}. {len(wrong):,} row"
                                                f"{'s do' if len(wrong) > 1 else ' does'} not: {_rows_text(wrong)}.")
        if source.unique:
            seen, repeated = {}, []
            for i, key in enumerate(zip(*(column(c) for c in source.unique))):
                if key in seen:
                    repeated.append(header_at + 2 + i)
                seen.setdefault(key, i)
            if repeated:
                raise Refusal("DUPLICATE_ROWS", f"The same {' and '.join(source.unique)} appears more than once: "
                                                f"{_rows_text(repeated)}.")

        # Same content whatever the order of the rows, the separator or the format: Excel or CSV.
        canonical = sorted("\x1f".join(row[position[c]] if position[c] < len(row) else "" for c in source.columns)
                           for row in rows)
        known["content_hash"] = hashlib.sha256("\x1e".join(canonical).encode("utf-8")).hexdigest()
        versions = [r for r in register if r["status"] == ACCEPTED and r["source"] == source.key and r["period"] == period]
        if versions and versions[-1]["content_hash"] == known["content_hash"]:
            first = versions[-1]
            raise Refusal("DUPLICATE", f"This file is already in the report: the same rows were accepted on "
                                       f"{first['received_on']} as {first['file_name']}. Nothing was loaded twice.")
        known.update(version=len(versions) + 1, replaces=versions[-1]["stored_as"] if versions else "")
        notes = []
        stray = sum(by_month.values()) - in_month
        if stray:
            notes.append(f"{stray} row{'s' if stray > 1 else ''} dated outside {month_label(period)}: left to the row controls")
        if unknown:
            notes.append(f"extra column{'s' if len(unknown) > 1 else ''} ignored: {', '.join(unknown)}")
        if versions:
            notes.append(f"correction: replaces the file accepted on {versions[-1]['received_on']}")
        known["reason"] = "; ".join(notes)
        return known
    except Refusal as refusal:
        refusal.known = {**known, **refusal.known}
        raise


# ---------------------------------------------------------------- filing and the daily scan
def _free_name(folder: Path, name: str) -> Path:
    target, n = folder / name, 2
    while target.exists():
        target, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
    return target


def scan(now: datetime = None, drop: Path = None) -> list[dict]:
    """Take every file waiting in the drop folder, check it, file it and write it in the register."""
    drop = Path(drop or config.DROP)
    now = (now or datetime.now()).replace(microsecond=0)
    inbox = drop / config.DROP_INBOX
    for folder in (inbox, drop / config.DROP_ACCEPTED, drop / config.DROP_REFUSED):
        folder.mkdir(parents=True, exist_ok=True)
    register, verdicts = read_register(drop), []
    waiting = sorted((p for p in inbox.iterdir() if p.is_file() and p.name.lower() not in IGNORED_NAMES
                      and not p.name.startswith(("~$", "."))), key=lambda p: p.name.lower())
    for path in waiting:
        try:
            line = check(path, register, now.date())
            if line["status"] == ACCEPTED:
                folder = drop / config.DROP_ACCEPTED / line["source"] / line["period"]
                name = path.name if line["version"] == 1 else f"v{line['version']}_{path.name}"
            else:
                folder, name = drop / config.DROP_REFUSED, f"{now:%Y-%m-%d}_{path.name}"
            folder.mkdir(parents=True, exist_ok=True)
            target = _free_name(folder, name)
            shutil.move(str(path), str(target))
        except PermissionError:                        # still open in Excel: taken at the next run
            verdicts.append({"file_name": path.name, "status": "IN USE", "reason": "open in another program"})
            continue
        line.update(received_on=now.date().isoformat(), received_at=now.isoformat(sep=" "),
                    stored_as=target.relative_to(drop).as_posix())
        if line["status"] == REFUSED:
            target.with_name(target.name + ".WHY.txt").write_text("\n".join([
                f"REFUSED: {path.name}",
                f"Received: {now.day} {now:%B %Y}" + (f"   Recognised as: {BY_KEY[line['source']].label} "
                                               f"({line['team']})" if line["source"] else ""),
                "",
                f"Why: {line['reason']}",
                f"What to do: {WHAT_TO_DO[line['reason_code']]}",
                "",
                "Nothing from this file was loaded in the report.", ""]), encoding="utf-8")
        register.append(line)
        verdicts.append(line)
    _write_csv(drop / config.DROP_REGISTER, REGISTER_COLUMNS, register)
    return verdicts


# ---------------------------------------------------------------- who delivered, who is late
def intended_period(line: dict) -> str:
    """The month a refused file was meant for. When the file itself cannot say (unreadable, or rows of
    another month), it is the month being collected on the day it was dropped."""
    if line["period"] and line["reason_code"] != "WRONG_PERIOD":
        return line["period"]
    return last_finished_month(date.fromisoformat(str(line["received_on"])[:10]))


def delivery_status(register: list[dict], today: date) -> list[dict]:
    """One line per team and month since the start: on time, received late, waiting or late."""
    result = []
    for period in months(config.PERIOD_START[:7], last_finished_month(today)):
        due = due_date(period)
        for source in SOURCES:
            mine = [r for r in register if r["source"] == source.key]
            accepted = [r for r in mine if r["status"] == ACCEPTED and r["period"] == period]
            refused = [r for r in mine if r["status"] == REFUSED and r["reason_code"] != "DUPLICATE"
                       and intended_period(r) == period]
            line = {"period": period, "team": source.team, "source": source.key, "file_expected": source.label,
                    "due_date": due.isoformat(), "received_on": "", "file_name": "", "rows": "", "version": "",
                    "stored_as": "", "refused_files": len(refused),
                    "last_refusal": f"{refused[-1]['received_on']}: {refused[-1]['reason']}" if refused else ""}
            if accepted:
                first, current = accepted[0], accepted[-1]
                late = max(0, (date.fromisoformat(first["received_on"]) - due).days)
                line.update(status="RECEIVED_LATE" if late else "ON_TIME", days_late=late,
                            received_on=first["received_on"], file_name=current["file_name"], rows=current["rows"],
                            version=current["version"], stored_as=current["stored_as"])
            elif today > due:
                line.update(status="LATE", days_late=(today - due).days)
            else:
                line.update(status="WAITING", days_late=0)
            result.append(line)
    return result


DELIVERY_COLUMNS = ["period", "team", "source", "file_expected", "due_date", "status", "days_late", "received_on",
                    "file_name", "rows", "version", "refused_files", "last_refusal", "stored_as"]


# ---------------------------------------------------------------- from accepted files to pipeline inputs
def _table(path: Path, source: Source) -> list[list[str]]:
    """The rows of an accepted file, in the column order of the template."""
    for grid in read_grids(path):
        found = recognise(grid)
        if found and found[0] is source:
            names = [_norm(c) for c in grid[found[1]]]
            at, rows = [names.index(c) for c in source.columns], _data_rows(grid, found[1])
            if at == list(range(len(at))) and all(len(row) == len(at) for row in rows):
                return rows                                # already in the order of the template
            return [[row[i] if i < len(row) else "" for i in at] for row in rows]
    raise ValueError(f"{path} is in the register as an accepted {source.label} but cannot be read as one")


def assemble(register: list[dict], through: str, drop: Path = None, raw: Path = None) -> list[dict]:
    """Write the pipeline's input files from the accepted files of the published months.

    One file per team and month, the latest accepted version: this is what makes a double load
    impossible. Every row keeps the name of the file it came from (column source_file).
    """
    drop, raw = Path(drop or config.DROP), Path(raw or config.RAW)
    raw.mkdir(parents=True, exist_ok=True)
    loaded = []
    for source in SOURCES:
        files = sorted((line for (key, period), line in active_files(register).items()
                        if key == source.key and period <= through), key=lambda line: line["period"])
        if source.key == "crm":                        # a customer export is a snapshot: the latest one counts
            files = files[-1:]
        with open(raw / source.raw_name, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow([*source.columns, "source_file"])
            for line in files:
                rows = _table(drop / line["stored_as"], source)
                writer.writerows([row + [line["stored_as"]] for row in rows])
                loaded.append({"source": source.key, "team": source.team, "period": line["period"],
                               "source_file": line["stored_as"], "file_name": line["file_name"], "rows": len(rows),
                               "received_on": line["received_on"], "version": line["version"],
                               "sha256": line["sha256"]})
    return loaded


LOADED_COLUMNS = ["source", "team", "period", "source_file", "file_name", "rows", "received_on", "version", "sha256"]


def update_run_log(drop: Path, now: datetime, simulated: bool, register: list[dict], through,
                   deliveries: list[dict], controls: str) -> list[dict]:
    """One line per day the automation ran. Running twice the same day rewrites the line of that day."""
    path = Path(drop) / config.DROP_RUN_LOG
    log = []
    if path.exists():
        with open(path, encoding="utf-8", newline="") as handle:
            log = [line for line in csv.DictReader(handle) if line["run_date"] != now.date().isoformat()]
    today = [r for r in register if r["received_on"] == now.date().isoformat()]
    log.append({"run_date": now.date().isoformat(), "run_at": now.isoformat(sep=" "), "files_found": len(today),
                "accepted": sum(r["status"] == ACCEPTED for r in today),
                "refused": sum(r["status"] == REFUSED for r in today), "report_through": through or "",
                "deliveries_late": sum(d["status"] == "LATE" for d in deliveries), "controls": controls,
                "simulated_date": "yes" if simulated else "no"})
    log.sort(key=lambda line: line["run_date"])
    _write_csv(path, RUN_LOG_COLUMNS, log)
    return log


def publish_metadata(register, deliveries, loaded) -> None:
    """Copies of the register and of the delivery calendar for the warehouse and the report."""
    _write_csv(config.STAGING / "file_register.csv", REGISTER_COLUMNS, register)
    _write_csv(config.STAGING / "delivery_status.csv", DELIVERY_COLUMNS, deliveries)
    _write_csv(config.STAGING / "files_loaded.csv", LOADED_COLUMNS, loaded)
    _write_csv(config.STAGING / "source_catalogue.csv", ["source", "team", "file_expected", "needed_to_publish"],
               [{"source": s.key, "team": s.team, "file_expected": s.label,
                 "needed_to_publish": s.needed_to_publish} for s in SOURCES])


# ---------------------------------------------------------------- templates
def fixed_zip(path: Path, stamp=(2026, 12, 1, 0, 0, 0)) -> None:
    """Rewrite an .xlsx with fixed internal dates, so that the same content gives the same file:
    the date of each member of the archive, and the "created" and "modified" dates Excel shows in the properties."""
    import zipfile
    with zipfile.ZipFile(path) as source:
        members = [(info.filename, source.read(info.filename)) for info in source.infolist()]
    written = "{:04d}-{:02d}-{:02d}T{:02d}:{:02d}:{:02d}Z".format(*stamp).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in members:
            if name == "docProps/core.xml":
                data = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>" + written, data)
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, data)


def write_templates(drop: Path = None) -> None:
    """One empty file per team with the expected headers."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    folder = Path(drop or config.DROP) / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    for source in SOURCES:
        if source.template.endswith(".csv"):
            (folder / source.template).write_text(",".join(source.columns) + "\n", encoding="utf-8", newline="\n")
            continue
        book = Workbook()
        sheet = book.active
        sheet.title = source.label
        sheet["A1"] = f"{source.label}: one file per month. Keep the headers of row 3 as they are."
        sheet["A1"].font = Font(bold=True)
        for i, name in enumerate(source.columns, start=1):
            sheet.cell(row=3, column=i, value=name).font = Font(bold=True)
            sheet.column_dimensions[sheet.cell(row=3, column=i).column_letter].width = len(name) + 4
        book.properties.created = book.properties.modified = datetime(2026, 12, 1)
        book.save(folder / source.template)
        fixed_zip(folder / source.template)
