"""Tests of the drop folder: what is accepted, what is refused and why, and what is never loaded twice.

The first classes build small files in a temporary folder: they need nothing but the code.
The last one, AfterTheReplay, reads the warehouse and the outputs left by `python replay.py`.

    python replay.py
    python -m unittest discover -s tests -v
"""
import csv
import json
import shutil
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import duckdb
from openpyxl import Workbook

from src import config, intake

LEDGER, PROCESSOR, CRM, BUDGET = (intake.BY_KEY[k] for k in ("core_ledger", "processor", "crm", "budget"))


def ledger_rows(month, n=20, first=1):
    return [[str(i), f"TX{100000000 + i}", f"C{i:06d}", f"{month}-{1 + i % 27:02d}", "12.50", "0.0", "POS",
             "Groceries", "BOOKED", "False", "2026-12-01 02:00:00"] for i in range(first, first + n)]


def processor_rows(month, n=20, first=1):
    return [[f"TX{100000000 + i}", f"{month}-{1 + i % 27:02d}", "12.50", "VISA"] for i in range(first, first + n)]


def crm_rows(month, n=10):
    last_day = intake.month_end(month).isoformat()
    return [[f"C{i:06d}", "Anna", "Muller", f"anna.muller{i}@example.com", "1980-05-17", "Wiltz", "Retail", "WIL",
             "2024-03-02", "LEGACY", "2024-03-20" if i % 2 else "", last_day] for i in range(1, n + 1)]


def budget_rows(month):
    return [[f"{month}-01", segment, str(1000 + i), "0.25"] for i, segment in enumerate(["Premium", "Retail", "Young"])]


class DropFolder(unittest.TestCase):
    """A temporary drop folder, and a report that starts in September 2026."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="drop_"))
        self.drop = self.tmp / "drop_folder"
        self.inbox = self.drop / config.DROP_INBOX
        self.inbox.mkdir(parents=True)
        patcher = mock.patch.object(config, "PERIOD_START", "2026-09-01")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def put_csv(self, name, source, rows, header=None, delimiter=","):
        with open(self.inbox / name, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter=delimiter, lineterminator="\n")
            writer.writerow(header or source.columns)
            writer.writerows(rows)

    def put_xlsx(self, name, source, rows, header=None, title=None):
        book = Workbook()
        sheet = book.active
        if title:
            sheet.append([title])
            sheet.append([])
        sheet.append(list(header or source.columns))
        for row in rows:
            sheet.append([intake._as_date(v) or v for v in row])
        book.save(self.inbox / name)

    def scan(self, day):
        return intake.scan(datetime.fromisoformat(day + "T19:00"), self.drop)

    def one(self, day):
        verdicts = self.scan(day)
        self.assertEqual(len(verdicts), 1)
        return verdicts[0]

    def register(self):
        return intake.read_register(self.drop)

    def assertRefused(self, verdict, code, *words):
        self.assertEqual((verdict["status"], verdict["reason_code"]), ("REFUSED", code), verdict["reason"])
        for word in words:
            self.assertIn(word, verdict["reason"])
        stored = self.drop / verdict["stored_as"]
        self.assertTrue(stored.exists(), "the refused file is kept aside")
        note = stored.with_name(stored.name + ".WHY.txt").read_text(encoding="utf-8")
        self.assertIn(verdict["reason"], note)
        self.assertIn("What to do:", note)
        self.assertEqual(list(self.inbox.iterdir()), [], "the drop folder is empty again")
        self.assertFalse(any(p.is_file() for p in (self.drop / config.DROP_ACCEPTED).rglob("*")), "nothing was accepted")


class AcceptedFiles(DropFolder):
    def test_a_file_is_recognised_by_its_content_whatever_its_name(self):
        self.put_csv("export (3).csv", LEDGER, ledger_rows("2026-10"))
        v = self.one("2026-11-02")
        self.assertEqual((v["status"], v["source"], v["team"], v["period"], v["rows"]),
                         ("ACCEPTED", "core_ledger", "Core Banking Operations", "2026-10", 20))
        self.assertEqual(v["stored_as"], "2_accepted/core_ledger/2026-10/export (3).csv")
        self.assertTrue((self.drop / v["stored_as"]).exists())
        self.assertEqual(list(self.inbox.iterdir()), [])
        line = self.register()[0]
        self.assertEqual((line["received_on"], line["file_name"], line["status"], line["version"]),
                         ("2026-11-02", "export (3).csv", "ACCEPTED", "1"))

    def test_each_team_file_is_told_apart(self):
        self.put_csv("a.csv", LEDGER, ledger_rows("2026-10"))
        self.put_csv("b.csv", PROCESSOR, processor_rows("2026-10"))
        self.put_csv("c.csv", CRM, crm_rows("2026-10"))
        self.put_csv("d.csv", BUDGET, budget_rows("2026-10"))
        found = {v["file_name"]: (v["status"], v["team"], v["period"]) for v in self.scan("2026-11-02")}
        self.assertEqual(found, {"a.csv": ("ACCEPTED", "Core Banking Operations", "2026-10"),
                                 "b.csv": ("ACCEPTED", "Card Operations", "2026-10"),
                                 "c.csv": ("ACCEPTED", "Customer Data", "2026-10"),
                                 "d.csv": ("ACCEPTED", "Finance Controlling", "2026-10")})

    def test_excel_with_a_title_above_the_headers_is_accepted(self):
        self.put_xlsx("Fee budget.xlsx", BUDGET, budget_rows("2026-10"), title="Fee budget, October 2026")
        v = self.one("2026-11-03")
        self.assertEqual((v["status"], v["source"], v["period"], v["rows"]), ("ACCEPTED", "budget", "2026-10", 3))

    def test_semicolons_capitals_and_spaces_in_headers_do_not_matter(self):
        header = ["TXN_REF", " Settlement Date ", "Amount EUR", "card_scheme"]
        self.put_csv("settlement.csv", PROCESSOR, processor_rows("2026-10"), header=header, delimiter=";")
        self.assertEqual(self.one("2026-11-02")["status"], "ACCEPTED")

    def test_a_few_rows_of_another_month_are_left_to_the_row_controls(self):
        rows = ledger_rows("2026-10", 60)
        rows[5][3] = "2027-01-15"
        self.put_csv("ledger.csv", LEDGER, rows)
        v = self.one("2026-11-02")
        self.assertEqual((v["status"], v["period"]), ("ACCEPTED", "2026-10"))
        self.assertIn("1 row dated outside October 2026", v["reason"])

    def test_lock_files_and_placeholders_are_left_alone(self):
        for name in ("~$Fee budget.xlsx", ".gitkeep", "desktop.ini"):
            (self.inbox / name).write_text("x", encoding="utf-8")
        self.assertEqual(self.scan("2026-11-02"), [])
        self.assertEqual(len(list(self.inbox.iterdir())), 3)

    def test_a_file_still_open_elsewhere_waits_for_the_next_run(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-10"))
        with mock.patch.object(intake.shutil, "move", side_effect=PermissionError):
            self.assertEqual(self.one("2026-11-02")["status"], "IN USE")
        self.assertEqual(self.register(), [])
        self.assertEqual(self.one("2026-11-03")["status"], "ACCEPTED")


class RefusedFiles(DropFolder):
    def test_unreadable_a_pdf(self):
        (self.inbox / "Budget Oct 2026.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        v = self.one("2026-11-02")
        self.assertRefused(v, "UNREADABLE", "PDF")
        self.assertEqual((v["team"], v["recognised_by"]), ("Finance Controlling", "file name only"))

    def test_unreadable_a_damaged_workbook(self):
        (self.inbox / "ledger.xlsx").write_bytes(b"PK\x03\x04 this is not a workbook")
        self.assertRefused(self.one("2026-11-02"), "UNREADABLE", "damaged")

    def test_empty_file_and_headers_without_rows(self):
        (self.inbox / "empty.csv").write_bytes(b"")
        self.put_csv("only_headers.csv", PROCESSOR, [])
        by_name = {v["file_name"]: v for v in self.scan("2026-11-02")}
        self.assertEqual({v["reason_code"] for v in by_name.values()}, {"EMPTY"})
        self.assertEqual(by_name["only_headers.csv"]["team"], "Card Operations")

    def test_unrecognised_a_table_that_is_none_of_the_four(self):
        self.put_csv("lunch.csv", None, [["Monday", "Finance", "4"]], header=["Day", "Team", "Table booked"])
        v = self.one("2026-11-02")
        self.assertRefused(v, "UNRECOGNISED")
        self.assertEqual(v["team"], "")

    def test_missing_column(self):
        header = [c for c in PROCESSOR.columns if c != "card_scheme"]
        self.put_csv("settlement.csv", PROCESSOR, [r[:3] for r in processor_rows("2026-10")], header=header)
        v = self.one("2026-11-02")
        self.assertRefused(v, "MISSING_COLUMN", "card_scheme")
        self.assertEqual((v["team"], v["period"]), ("Card Operations", "2026-10"))

    def test_renamed_headers_the_file_is_still_recognised_from_its_values(self):
        header = ["Mois", "Segment", "Nb transactions budget", "Frais par transaction (EUR)"]
        self.put_xlsx("Budget.xlsx", BUDGET, budget_rows("2026-10"), header=header, title="Budget octobre")
        v = self.one("2026-11-02")
        self.assertRefused(v, "RENAMED_HEADER", "month_start", "Mois", "Nb transactions budget")
        self.assertEqual((v["team"], v["period"], v["recognised_by"]), ("Finance Controlling", "2026-10", "values"))

    def test_renamed_header_one_column(self):
        header = ["txn_ref", "settlement_date", "Montant", "card_scheme"]
        self.put_csv("settlement.csv", PROCESSOR, processor_rows("2026-10"), header=header)
        self.assertRefused(self.one("2026-11-02"), "RENAMED_HEADER", "amount_eur", "Montant")

    def test_unreadable_dates(self):
        rows = [[r[0], f"{r[1][8:]}/{r[1][5:7]}/{r[1][:4]}", r[2], r[3]] for r in processor_rows("2026-10")]
        self.put_csv("settlement.csv", PROCESSOR, rows)
        self.assertRefused(self.one("2026-11-02"), "UNREADABLE_DATES", "settlement_date", "2026-11-30")

    def test_several_months_in_one_file(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-09", 10) + ledger_rows("2026-10", 10, first=11))
        self.assertRefused(self.one("2026-11-02"), "SEVERAL_MONTHS", "September 2026", "October 2026")

    def test_wrong_period_the_name_says_one_month_and_the_rows_another(self):
        self.put_csv("settlement_2026-11.csv", PROCESSOR, processor_rows("2026-10"))
        v = self.one("2026-12-02")
        self.assertRefused(v, "WRONG_PERIOD", "November 2026", "October 2026")
        self.assertEqual(intake.intended_period(v), "2026-11")

    def test_wrong_period_a_month_that_is_not_over(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-11"))
        self.assertRefused(self.one("2026-11-28"), "WRONG_PERIOD", "not over")

    def test_wrong_period_before_the_first_month_of_the_report(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-03"))
        self.assertRefused(self.one("2026-11-02"), "WRONG_PERIOD", "before the first month")

    def test_invalid_values_a_decimal_comma_and_a_word_for_a_number(self):
        rows = processor_rows("2026-10")
        rows[3][2] = "12,50"
        self.put_csv("settlement.csv", PROCESSOR, rows, delimiter=";")
        self.assertRefused(self.one("2026-11-02"), "INVALID_VALUES", "amount_eur", "row 5")
        rows = budget_rows("2026-10")
        rows[1][2] = "about a thousand"
        self.put_csv("budget.csv", BUDGET, rows)
        self.assertEqual(self.one("2026-11-03")["reason_code"], "INVALID_VALUES")

    def test_duplicate_rows_inside_a_file(self):
        rows = processor_rows("2026-10")
        self.put_csv("settlement.csv", PROCESSOR, rows + [rows[0]])
        self.assertRefused(self.one("2026-11-02"), "DUPLICATE_ROWS", "txn_ref", "row 22")

    def test_no_cell_value_of_a_customer_is_quoted_in_a_reason(self):
        rows = crm_rows("2026-10")
        rows[2][4] = "17 May 1980"
        self.put_csv("customers.csv", CRM, rows)
        v = self.one("2026-11-02")
        self.assertRefused(v, "INVALID_VALUES", "birth_date", "row 4")
        self.assertNotIn("1980", v["reason"])


class NothingIsLoadedTwice(DropFolder):
    def assemble(self, through="2026-10"):
        loaded = intake.assemble(self.register(), through, self.drop, self.tmp / "raw")
        with open(self.tmp / "raw" / "core_ledger_transactions.csv", encoding="utf-8", newline="") as handle:
            return loaded, list(csv.DictReader(handle))

    def test_the_same_file_dropped_twice(self):
        self.put_csv("ledger_extract_2026-10.csv", LEDGER, ledger_rows("2026-10"))
        self.assertEqual(self.one("2026-11-02")["status"], "ACCEPTED")
        self.put_csv("Copy of ledger_extract_2026-10.csv", LEDGER, ledger_rows("2026-10"))
        again = self.scan("2026-11-03")[0]
        self.assertEqual((again["status"], again["reason_code"]), ("REFUSED", "DUPLICATE"))
        self.assertIn("accepted on 2026-11-02 as ledger_extract_2026-10.csv", again["reason"])
        loaded, rows = self.assemble()
        self.assertEqual(len(rows), 20)
        self.assertEqual([f["rows"] for f in loaded if f["source"] == "core_ledger"], [20])

    def test_the_same_rows_in_another_format_and_another_order(self):
        rows = processor_rows("2026-10")
        self.put_csv("settlement.csv", PROCESSOR, rows)
        self.assertEqual(self.one("2026-11-02")["status"], "ACCEPTED")
        self.put_xlsx("settlement resent.xlsx", PROCESSOR, rows[::-1], title="Settlement, October")
        self.assertEqual(self.scan("2026-11-03")[0]["reason_code"], "DUPLICATE")

    def test_a_correction_replaces_the_file_it_corrects(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-10", 20))
        self.scan("2026-11-02")
        self.put_csv("ledger corrected.csv", LEDGER, ledger_rows("2026-10", 23))
        v = self.one("2026-11-04")
        self.assertEqual((v["status"], v["version"], v["replaces"]),
                         ("ACCEPTED", 2, "2_accepted/core_ledger/2026-10/ledger.csv"))
        self.assertIn("correction", v["reason"])
        loaded, rows = self.assemble()
        self.assertEqual(len(rows), 23, "only the latest version is loaded")
        self.assertEqual({r["source_file"] for r in rows}, {"2_accepted/core_ledger/2026-10/v2_ledger corrected.csv"})
        self.assertTrue((self.drop / "2_accepted/core_ledger/2026-10/ledger.csv").exists(), "the first version is kept")

    def test_every_row_keeps_the_name_of_its_file_and_months_do_not_mix(self):
        for month, day in (("2026-09", "2026-10-02"), ("2026-10", "2026-11-02")):
            self.put_csv(f"ledger_{month}.csv", LEDGER, ledger_rows(month, 20, first=1 if month.endswith("09") else 101))
            self.scan(day)
        _, rows = self.assemble("2026-10")
        self.assertEqual(len(rows), 40)
        self.assertEqual({r["source_file"] for r in rows}, {"2_accepted/core_ledger/2026-09/ledger_2026-09.csv",
                                                            "2_accepted/core_ledger/2026-10/ledger_2026-10.csv"})
        _, rows = self.assemble("2026-09")
        self.assertEqual(len(rows), 20, "a month that is not published is not loaded")

    def test_running_again_changes_nothing(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-10"))
        self.put_csv("settlement.csv", PROCESSOR, processor_rows("2026-10"))
        self.scan("2026-11-02")
        fingerprint = lambda: ((self.drop / config.DROP_REGISTER).read_bytes(),
                               sorted(p.relative_to(self.drop).as_posix() for p in self.drop.rglob("*") if p.is_file()),
                               json.dumps(intake.delivery_status(self.register(), date(2026, 11, 2))),
                               json.dumps(self.assemble()))
        before = fingerprint()
        self.assertEqual(self.scan("2026-11-02"), [])
        self.assertEqual(self.scan("2026-11-02"), [])
        self.assertEqual(fingerprint(), before)


class WhoIsLate(DropFolder):
    def status(self, day, source="processor", period="2026-10"):
        lines = intake.delivery_status(self.register(), date.fromisoformat(day))
        return next(d for d in lines if d["source"] == source and d["period"] == period)

    def test_waiting_until_the_due_date_then_late(self):
        self.scan("2026-11-01")
        self.assertEqual(intake.due_date("2026-10"), date(2026, 11, 5))
        self.assertEqual((self.status("2026-11-05")["status"], self.status("2026-11-05")["days_late"]), ("WAITING", 0))
        self.assertEqual((self.status("2026-11-06")["status"], self.status("2026-11-06")["days_late"]), ("LATE", 1))
        self.assertEqual(self.status("2026-11-12")["days_late"], 7)

    def test_received_on_time_and_received_late(self):
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-10"))
        self.scan("2026-11-05")
        self.put_csv("settlement.csv", PROCESSOR, processor_rows("2026-10"))
        self.scan("2026-11-09")
        on_time, late = self.status("2026-11-20", "core_ledger"), self.status("2026-11-20")
        self.assertEqual((on_time["status"], on_time["days_late"], on_time["file_name"]), ("ON_TIME", 0, "ledger.csv"))
        self.assertEqual((late["status"], late["days_late"], late["received_on"]), ("RECEIVED_LATE", 4, "2026-11-09"))

    def test_a_refused_file_does_not_count_as_delivered(self):
        self.put_csv("settlement_2026-10.csv", PROCESSOR, processor_rows("2026-09"))
        self.assertEqual(self.one("2026-11-03")["reason_code"], "WRONG_PERIOD")
        line = self.status("2026-11-08")
        self.assertEqual((line["status"], line["days_late"], line["refused_files"]), ("LATE", 3, 1))
        self.assertIn("2026-11-03", line["last_refusal"])

    def test_a_month_is_published_only_when_the_files_it_needs_are_in(self):
        closed = lambda: intake.closed_through(self.register())
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-09"))
        self.put_csv("settlement.csv", PROCESSOR, processor_rows("2026-09"))
        self.scan("2026-10-02")
        self.assertIsNone(closed(), "the customer export is missing")
        self.put_csv("customers.csv", CRM, crm_rows("2026-09"))
        self.scan("2026-10-03")
        self.assertEqual(closed(), "2026-09", "the budget is not needed to publish")
        self.put_csv("ledger.csv", LEDGER, ledger_rows("2026-11"))
        self.put_csv("settlement.csv", PROCESSOR, processor_rows("2026-11"))
        self.put_csv("customers.csv", CRM, crm_rows("2026-11"))
        self.scan("2026-12-02")
        self.assertEqual(closed(), "2026-09", "October is missing: November waits")


class FileNames(unittest.TestCase):
    def test_the_month_announced_by_a_name(self):
        cases = {"settlement_2026-11.csv": (2026, 11), "ledger 202610.csv": (2026, 10), "budget_11-2026.xlsx": (2026, 11),
                 "Budget Nov 2026.pdf": (2026, 11), "Customers nov.xlsx": (None, 11), "budget novembre.xlsx": (None, 11),
                 "export (3).csv": None, "extract_2026-12-01.csv": None, "ledger.csv": None}
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(intake.period_in_name(name), expected)

    def test_due_dates_and_months(self):
        self.assertEqual(intake.month_end("2026-12"), date(2026, 12, 31))
        self.assertEqual(intake.due_date("2026-12"), date(2027, 1, 5))
        self.assertEqual(intake.months("2026-11", "2027-02"), ["2026-11", "2026-12", "2027-01", "2027-02"])
        self.assertEqual(intake.last_finished_month(date(2027, 1, 1)), "2026-12")


class AfterTheReplay(unittest.TestCase):
    """The state left by `python replay.py`: seventeen months of history, then six evenings of December 2026."""

    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(str(config.WAREHOUSE), read_only=True)
        cls.register = intake.read_register()
        cls.week = [r for r in cls.register if r["received_on"] >= "2026-12-01"]

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def scalar(self, sql):
        return self.con.execute(sql).fetchone()[0]

    def test_the_week_shows_six_kinds_of_refusal_and_three_accepted_files(self):
        self.assertEqual(sorted(r["reason_code"] for r in self.week if r["status"] == "REFUSED"),
                         ["DUPLICATE", "MISSING_COLUMN", "RENAMED_HEADER", "UNREADABLE", "UNRECOGNISED", "WRONG_PERIOD"])
        self.assertEqual(sorted(r["file_name"] for r in self.week if r["status"] == "ACCEPTED"),
                         ["Customers nov.xlsx", "export (3).csv", "settlement_2026-11_corrected.csv"])

    def test_every_refused_file_is_kept_aside_with_its_reason(self):
        for line in self.register:
            if line["status"] == "REFUSED":
                with self.subTest(file=line["file_name"]):
                    stored = config.DROP / line["stored_as"]
                    self.assertTrue(stored.exists())
                    self.assertIn(line["reason"], stored.with_name(stored.name + ".WHY.txt").read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in (config.DROP / config.DROP_INBOX).iterdir() if p.name != ".gitkeep"], [])

    def test_the_report_is_built_from_one_file_per_team_and_month(self):
        by_source = dict(self.con.execute("SELECT source, COUNT(*) FROM files_loaded GROUP BY 1").fetchall())
        self.assertEqual(by_source, {"core_ledger": 18, "processor": 18, "crm": 1, "budget": 17})
        self.assertEqual(self.scalar("""SELECT COUNT(*) FROM (SELECT source, period FROM files_loaded
                                                             GROUP BY 1, 2 HAVING COUNT(*) > 1)"""), 0)

    def test_the_ledger_extract_dropped_twice_was_loaded_once(self):
        accepted = sum(int(r["rows"]) for r in self.register if r["status"] == "ACCEPTED" and r["source"] == "core_ledger")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM stg_ledger_raw"), accepted)
        november = self.scalar("SELECT COUNT(*) FROM stg_ledger_raw WHERE source_file LIKE '%/2026-11/%'")
        twice = [int(r["rows"]) for r in self.week if r["source"] == "core_ledger"]
        self.assertEqual(twice, [november, november], "dropped twice with the same rows")

    def test_every_row_of_the_fact_table_names_an_accepted_file(self):
        self.assertEqual(self.scalar("""SELECT COUNT(*) FROM fact_card_transactions f
                                        WHERE NOT EXISTS (SELECT 1 FROM file_register r
                                                          WHERE r.stored_as = f.source_file AND r.status = 'ACCEPTED')"""), 0)
        self.assertEqual(self.scalar("SELECT COUNT(DISTINCT source_file) FROM fact_card_transactions"), 18)

    def test_question_1_finance_has_not_delivered_november(self):
        missing = self.con.execute("""SELECT period, team, status, days_late, refused_files
                                      FROM answer_missing_files""").fetchall()
        self.assertEqual(missing, [("2026-11", "Finance Controlling", "LATE", 3, 2)])
        self.assertEqual(self.scalar("SELECT strftime(MAX(month_start), '%Y-%m') FROM fee_variance"), "2026-10")
        page = (config.OUTPUT / "dashboard.html").read_text(encoding="utf-8")
        for words in ("Last update: Tuesday 8 December 2026 at 19:00", "Late by 3 days", "Finance Controlling",
                      "3 of 4 files of November 2026 accepted", "Which team has not delivered its file this month?"):
            self.assertIn(words, page)

    def test_question_2_the_gap_between_the_two_systems_adds_up(self):
        explained = self.scalar("SELECT SUM(effect_on_difference_eur) FROM answer_system_gap")
        difference = self.scalar("""SELECT difference_eur FROM recon_monthly
                                    WHERE month_start = (SELECT MAX(month_start) FROM kpi_monthly)""")
        self.assertEqual(explained, difference)
        self.assertEqual(self.scalar("SELECT strftime(MIN(month_start), '%Y-%m') FROM answer_system_gap"), "2026-11")

    def test_question_3_the_biggest_mover_is_ranked_first(self):
        movers = self.con.execute("SELECT kpi, relative_change, rank_by_change FROM answer_kpi_movers ORDER BY 3").fetchall()
        self.assertEqual(len(movers), 7)
        self.assertEqual(abs(movers[0][1]), max(abs(m[1]) for m in movers))
        k = self.con.execute("SELECT dispute_rate FROM kpi_monthly ORDER BY month_start DESC LIMIT 2").fetchall()
        dispute = next(m for m in movers if m[0] == "Dispute rate")
        self.assertAlmostEqual(dispute[1], k[0][0] / k[1][0] - 1, places=12)

    def test_each_indicator_names_the_file_it_comes_from(self):
        sources = self.con.execute("SELECT indicator, team, is_received, file_name FROM kpi_sources").fetchall()
        self.assertIn(("Card spend", "Core Banking Operations", True, "export (3).csv"), sources)
        self.assertIn(("Reconciliation of the two systems", "Card Operations", True, "settlement_2026-11_corrected.csv"), sources)
        self.assertIn(("Fee income against budget", "Finance Controlling", False, None), sources)
        self.assertIn(("Customer segment, age band and branch", "Customer Data", True, "Customers nov.xlsx"), sources)

    def test_november_was_published_the_day_the_last_file_it_needs_arrived(self):
        with open(config.OUTPUT / "tables" / "run_log.csv", encoding="utf-8", newline="") as handle:
            log = {r["run_date"]: r for r in csv.DictReader(handle)}
        self.assertEqual([log[d]["report_through"] for d in sorted(log)],
                         ["2026-10", "2026-10", "2026-11", "2026-11", "2026-11", "2026-11"])
        self.assertEqual([log[d]["deliveries_late"] for d in sorted(log)], ["0", "0", "0", "0", "1", "1"])
        self.assertEqual((log["2026-12-08"]["files_found"], log["2026-12-08"]["controls"]), ("0", "13 of 13 passed"))
        snapshots = sorted(p.name for p in (config.OUTPUT / "replay").glob("day_*.html"))
        self.assertEqual(len(snapshots), 6)
        first = (config.OUTPUT / "replay" / snapshots[0]).read_text(encoding="utf-8")
        self.assertIn("Card payments report, October 2026", first)
        self.assertIn("November 2026 is not published yet", first)

    def test_two_late_deliveries_of_the_past_are_remembered(self):
        late = self.con.execute("""SELECT period, team, days_late FROM delivery_status
                                   WHERE status = 'RECEIVED_LATE' ORDER BY 1""").fetchall()
        self.assertEqual(late, [("2026-02", "Card Operations", 4), ("2026-08", "Finance Controlling", 2)])


if __name__ == "__main__":
    unittest.main()
