"""Tests: the controls must catch every planted defect, and every figure must tie out.

The generator writes an answer key (data/raw/_planted_defects.json) with the exact
transactions it broke. These tests compare what the pipeline found with that key.

Run after `python replay.py`, which drops the synthetic files and runs the daily command:

    python -m unittest discover -s tests -v
"""
import json
import math
import re
import unittest

import duckdb

from src import config, pseudonymise


class WarehouseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(str(config.WAREHOUSE), read_only=True)
        cls.key = json.loads((config.RAW / "_planted_defects.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def scalar(self, sql):
        return self.con.execute(sql).fetchone()[0]

    def refs(self, sql):
        return sorted(row[0] for row in self.con.execute(sql).fetchall())


class PlantedDefectsAreFound(WarehouseTest):
    def test_duplicate_loads_are_removed_and_kept_once(self):
        removed = self.scalar("SELECT (SELECT COUNT(*) FROM stg_ledger_raw) - (SELECT COUNT(*) FROM stg_ledger)")
        self.assertEqual(removed, self.key["counts"]["duplicate_load"])
        duplicated = self.key["txn_refs"]["duplicate_load"]
        kept = self.refs(f"SELECT txn_ref FROM fact_card_transactions WHERE txn_ref IN {tuple(duplicated)}")
        self.assertEqual(kept, duplicated)

    def test_quarantine_holds_exactly_the_bad_rows(self):
        reasons = {"NON_POSITIVE_AMOUNT": "non_positive_amount", "DATE_OUT_OF_PERIOD": "date_out_of_period",
                   "UNKNOWN_CUSTOMER": "unknown_customer", "UNKNOWN_CHANNEL": "unknown_channel"}
        for reason, planted in reasons.items():
            with self.subTest(reason=reason):
                found = self.refs(f"SELECT txn_ref FROM quarantine_ledger WHERE reason = '{reason}'")
                self.assertEqual(found, self.key["txn_refs"][planted])

    def test_reconciliation_lists_exactly_the_breaks(self):
        types = {"MISSING_IN_LEDGER": "missing_in_ledger", "MISSING_IN_PROCESSOR": "missing_in_processor",
                 "AMOUNT_MISMATCH": "amount_mismatch", "TIMING_DIFFERENCE": "timing_difference"}
        for break_type, planted in types.items():
            with self.subTest(break_type=break_type):
                found = self.refs(f"SELECT txn_ref FROM recon_breaks WHERE break_type = '{break_type}'")
                self.assertEqual(found, self.key["txn_refs"][planted])

    def test_missing_merchant_categories_are_labelled_unknown(self):
        found = self.refs("SELECT txn_ref FROM fact_card_transactions WHERE merchant_category = 'Unknown'")
        self.assertEqual(found, self.key["txn_refs"]["missing_merchant_category"])

    def test_channel_spellings_are_standardised(self):
        respelled = self.scalar("SELECT COUNT(*) FROM stg_ledger WHERE channel IS NOT NULL AND channel_as_received <> channel")
        self.assertEqual(respelled, self.key["counts"]["non_standard_channel_spelling"])
        self.assertEqual(self.refs("SELECT DISTINCT channel FROM fact_card_transactions"), ["ATM", "ONLINE", "POS"])


class FiguresTieOut(WarehouseTest):
    def test_no_row_disappears_without_a_reason(self):
        received = self.scalar("SELECT COUNT(*) FROM stg_ledger_raw")
        fact = self.scalar("SELECT COUNT(*) FROM fact_card_transactions")
        duplicates = received - self.scalar("SELECT COUNT(*) FROM stg_ledger")
        quarantined = self.scalar("SELECT COUNT(*) FROM quarantine_ledger")
        self.assertEqual(received, fact + duplicates + quarantined)

    def test_fact_has_one_row_per_transaction(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) - COUNT(DISTINCT txn_ref) FROM fact_card_transactions"), 0)

    def test_every_month_reconciles_to_the_cent(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM recon_monthly WHERE ABS(unexplained_eur) > 0.005"), 0)
        difference = self.scalar("SELECT SUM(difference_eur) FROM recon_monthly")
        breaks = self.scalar("SELECT SUM(difference_eur) FROM recon_breaks")
        self.assertEqual(difference, breaks)

    def test_monthly_kpis_add_up_to_the_fact_table(self):
        for kpi, column in {"spend_eur": "amount_eur", "fee_income_eur": "fee_eur"}.items():
            with self.subTest(kpi=kpi):
                self.assertEqual(self.scalar(f"SELECT SUM({kpi}) FROM kpi_monthly"),
                                 self.scalar(f"SELECT SUM({column}) FROM fact_card_transactions WHERE NOT is_reversed"))
        self.assertEqual(self.scalar("SELECT SUM(transactions) FROM kpi_monthly"),
                         self.scalar("SELECT COUNT(*) FROM fact_card_transactions WHERE NOT is_reversed"))

    def test_branch_shares_add_up_to_one_each_month(self):
        worst = self.scalar("""SELECT MAX(ABS(total - 1)) FROM (
                                   SELECT SUM(share_of_month_spend) AS total FROM kpi_branch_monthly GROUP BY month_start)""")
        self.assertLess(worst, 1e-9)

    def test_variance_effects_add_up_to_the_total(self):
        self.assertEqual(self.scalar("""SELECT COUNT(*) FROM fee_variance
                                        WHERE volume_effect_eur + rate_mix_effect_eur <> total_variance_eur"""), 0)

    def test_no_control_failed_and_every_check_was_stored(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM dq_results WHERE status = 'FAIL'"), 0)
        kinds = dict(self.con.execute("SELECT kind, COUNT(*) FROM dq_results GROUP BY 1").fetchall())
        self.assertEqual(kinds, {"FILES": 3, "LANDING": 7, "RECONCILIATION": 4, "MODEL": 13})

    def test_planted_dispute_spike_is_flagged_and_nothing_else(self):
        flagged = self.con.execute("""SELECT merchant_category, strftime(month_start, '%Y-%m')
                                      FROM dispute_monitoring WHERE is_anomaly ORDER BY 2""").fetchall()
        self.assertEqual(flagged, [("Online marketplaces", "2026-09"), ("Online marketplaces", "2026-10")])


class PersonalDataIsProtected(WarehouseTest):
    def test_no_direct_identifier_leaves_the_landing_zone(self):
        for name in ["customers.csv", "ledger.csv"]:
            with self.subTest(file=name), open(config.STAGING / name, encoding="utf-8") as handle:
                header = handle.readline().strip().split(",")
                self.assertFalse(set(header) & set(pseudonymise.DIRECT_IDENTIFIERS))
                sample = handle.read(2_000_000)
                self.assertIsNone(re.search(r"\bC\d{6}\b", sample), "a raw customer number was found")
                self.assertNotIn("@", sample, "an e-mail address was found")
        leaked = self.scalar(f"""SELECT COUNT(*) FROM information_schema.columns
                                 WHERE column_name IN {tuple(pseudonymise.DIRECT_IDENTIFIERS)}""")
        self.assertEqual(leaked, 0)

    def test_pseudonym_needs_the_key(self):
        one = pseudonymise.pseudonym(b"key-one", "C000001")
        self.assertEqual(one, pseudonymise.pseudonym(b"key-one", "C000001"))
        self.assertNotEqual(one, pseudonymise.pseudonym(b"key-two", "C000001"))
        self.assertNotIn("C000001", one)

    def test_small_cells_are_suppressed(self):
        self.assertEqual(self.scalar(f"""SELECT COUNT(*) FROM pub_activity_by_profile
                                         WHERE customers < {config.MIN_CELL_SIZE}"""), 0)
        self.assertEqual(self.scalar("""SELECT COUNT(*) FROM pub_activity_by_profile
                                        WHERE is_suppressed AND (customers IS NOT NULL OR spend_eur IS NOT NULL)"""), 0)
        self.assertGreater(self.scalar("SELECT COUNT(*) FROM pub_activity_by_profile WHERE is_suppressed"), 0)


class StatisticsAreSound(WarehouseTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stats = json.loads((config.OUTPUT / "statistics.json").read_text(encoding="utf-8"))

    def test_ab_z_statistic_matches_the_textbook_formula(self):
        rows = dict((flow, (n, x)) for flow, n, x in self.con.execute("""
            SELECT onboarding_flow, COUNT(*), SUM(CAST(activated_within_30d AS INTEGER))
            FROM dim_customer WHERE onboarding_flow IN ('A', 'B') GROUP BY 1""").fetchall())
        (n_a, x_a), (n_b, x_b) = rows["A"], rows["B"]
        pooled = (x_a + x_b) / (n_a + n_b)
        z = (x_b / n_b - x_a / n_a) / math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
        self.assertAlmostEqual(z, self.stats["ab_test"]["z"], places=9)

    def test_ab_confidence_interval_contains_the_estimate(self):
        ab = self.stats["ab_test"]
        self.assertLess(ab["ci_low_points"], ab["lift_points"])
        self.assertLess(ab["lift_points"], ab["ci_high_points"])
        self.assertTrue(ab["srm_ok"], "sample ratio mismatch: the A/B split is unbalanced")

    def test_holm_correction_never_lowers_a_p_value(self):
        for segment in self.stats["ab_test"]["by_segment"]:
            self.assertGreaterEqual(segment["p_value_holm"], segment["p_value"])

    def test_regression_holds_out_of_sample(self):
        regression = self.stats["regression"]
        self.assertLess(abs(regression["r2"] - regression["r2_cross_validated"]), 0.05)


if __name__ == "__main__":
    unittest.main()
