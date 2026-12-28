"""Data quality checks, run on every load and stored so that they can be audited later.

Four kinds of checks:
  FILES           looks at the drop folder: files refused at the door, files that are late,
                  files replaced by a correction. Findings are reported to the teams.
  LANDING         looks at what the source systems sent. Findings are expected: the pipeline
                  repairs or quarantines them and reports the count to the data owner.
  RECONCILIATION  compares the ledger with the card processor. Findings are listed in
                  recon_breaks for investigation.
  MODEL           looks at what the report is built on. Any finding here stops the run.
"""
from datetime import datetime, timezone

from . import config

# (id, kind, what is checked, SQL returning the number of findings, what the pipeline does about it)
CHECKS = [
    ("F01", "FILES", "Files refused at the door since the first month (never loaded)",
     "SELECT COUNT(*) FROM file_register WHERE status = 'REFUSED'",
     "Moved to 3_refused with the reason in plain words"),
    ("F02", "FILES", "Files expected and not delivered after their due date",
     "SELECT COUNT(*) FROM delivery_status WHERE status = 'LATE'",
     "Listed on the dashboard with the team and the number of days"),
    ("F03", "FILES", "Accepted files later replaced by a correction",
     "SELECT COUNT(*) FROM file_register WHERE status = 'ACCEPTED' AND version > 1",
     "Latest version loaded, earlier version kept in the archive"),

    ("L01", "LANDING", "Ledger rows loaded more than once",
     "SELECT (SELECT COUNT(*) FROM stg_ledger_raw) - (SELECT COUNT(*) FROM stg_ledger)",
     "Deduplicated, most recent load kept"),
    ("L02", "LANDING", "Amount missing, zero or negative",
     "SELECT COUNT(*) FROM quarantine_ledger WHERE reason = 'NON_POSITIVE_AMOUNT'", "Quarantined"),
    ("L03", "LANDING", "Booking date outside the reporting period",
     "SELECT COUNT(*) FROM quarantine_ledger WHERE reason = 'DATE_OUT_OF_PERIOD'", "Quarantined"),
    ("L04", "LANDING", "Customer not found in the CRM extract",
     "SELECT COUNT(*) FROM quarantine_ledger WHERE reason = 'UNKNOWN_CUSTOMER'", "Quarantined"),
    ("L05", "LANDING", "Channel code not in the reference list",
     "SELECT COUNT(*) FROM quarantine_ledger WHERE reason = 'UNKNOWN_CHANNEL'", "Quarantined"),
    ("L06", "LANDING", "Channel typed in a non-standard way (pos, E-COM, trailing spaces)",
     "SELECT COUNT(*) FROM stg_ledger WHERE channel IS NOT NULL AND channel_as_received <> channel",
     "Standardised to POS / ONLINE / ATM"),
    ("L07", "LANDING", "Card payment without a merchant category",
     "SELECT COUNT(*) FROM stg_ledger WHERE merchant_category IS NULL AND channel IN ('POS', 'ONLINE')",
     "Reported as 'Unknown', raised with the data owner"),

    ("R01", "RECONCILIATION", "Settled by the processor, missing in the ledger",
     "SELECT COUNT(*) FROM recon_breaks WHERE break_type = 'MISSING_IN_LEDGER'", "Listed for investigation"),
    ("R02", "RECONCILIATION", "Booked in the ledger, missing at the processor",
     "SELECT COUNT(*) FROM recon_breaks WHERE break_type = 'MISSING_IN_PROCESSOR'", "Listed for investigation"),
    ("R03", "RECONCILIATION", "Same payment, different amount in the two systems",
     "SELECT COUNT(*) FROM recon_breaks WHERE break_type = 'AMOUNT_MISMATCH'", "Listed for investigation"),
    ("R04", "RECONCILIATION", "Settled in one month, booked in the next",
     "SELECT COUNT(*) FROM recon_breaks WHERE break_type = 'TIMING_DIFFERENCE'", "Listed, no amount at stake"),

    ("M01", "MODEL", "Fact table: a transaction reference appears twice",
     "SELECT COUNT(*) - COUNT(DISTINCT txn_ref) FROM fact_card_transactions", None),
    ("M02", "MODEL", "Fact table: a key or an amount is empty",
     """SELECT COUNT(*) FROM fact_card_transactions
        WHERE txn_ref IS NULL OR date_key IS NULL OR customer_key IS NULL OR branch_code IS NULL
           OR channel IS NULL OR amount_eur IS NULL OR fee_eur IS NULL""", None),
    ("M03", "MODEL", "Fact table: a row points to a customer, date or branch that does not exist",
     """SELECT COUNT(*) FROM fact_card_transactions f
        WHERE NOT EXISTS (SELECT 1 FROM dim_customer c WHERE c.customer_key = f.customer_key)
           OR NOT EXISTS (SELECT 1 FROM dim_date d WHERE d.date_key = f.date_key)
           OR NOT EXISTS (SELECT 1 FROM dim_branch b WHERE b.branch_code = f.branch_code)""", None),
    ("M04", "MODEL", "Fact table: amount not positive or fee negative",
     "SELECT COUNT(*) FROM fact_card_transactions WHERE amount_eur <= 0 OR fee_eur < 0", None),
    ("M05", "MODEL", "Row count control: rows received = fact + duplicates + quarantine",
     """SELECT ABS((SELECT COUNT(*) FROM stg_ledger_raw)
                 - (SELECT COUNT(*) FROM fact_card_transactions)
                 - ((SELECT COUNT(*) FROM stg_ledger_raw) - (SELECT COUNT(*) FROM stg_ledger))
                 - (SELECT COUNT(*) FROM quarantine_ledger))""", None),
    ("M06", "MODEL", "Reconciliation control: a month has a difference not explained by a listed break",
     "SELECT COUNT(*) FROM recon_monthly WHERE ABS(unexplained_eur) > 0.005", None),
    ("M07", "MODEL", "KPI control: monthly spend does not add up to the fact table",
     """SELECT CAST(ABS((SELECT SUM(spend_eur) FROM kpi_monthly)
                      - (SELECT SUM(amount_eur) FROM fact_card_transactions WHERE NOT is_reversed)) > 0.005 AS INTEGER)""",
     None),
    ("M08", "MODEL", "Variance control: volume effect + rate effect differs from the total variance",
     "SELECT COUNT(*) FROM fee_variance WHERE ABS(volume_effect_eur + rate_mix_effect_eur - total_variance_eur) > 0.005",
     None),
    ("M09", "MODEL", "Completeness: a calendar day of the period has no transaction",
     """SELECT COUNT(*) FROM dim_date d
        WHERE NOT EXISTS (SELECT 1 FROM fact_card_transactions f WHERE f.date_key = d.date_key)""", None),
    ("M10", "MODEL", "Privacy: a published cell describes fewer customers than the minimum cell size",
     """SELECT COUNT(*) FROM pub_activity_by_profile p CROSS JOIN run_params r
        WHERE NOT p.is_suppressed AND p.customers < r.min_cell_size""", None),
    ("M11", "MODEL", "Privacy: a direct identifier column is present in the warehouse",
     """SELECT COUNT(*) FROM information_schema.columns
        WHERE column_name IN ('customer_id', 'first_name', 'last_name', 'email', 'birth_date', 'commune')""", None),
    ("M12", "MODEL", "Load control: a file has more or fewer rows in the warehouse than when it was accepted",
     """WITH in_warehouse AS (
            SELECT source_file, COUNT(*) AS n FROM stg_ledger_raw GROUP BY 1
            UNION ALL SELECT source_file, COUNT(*) FROM stg_processor GROUP BY 1
            UNION ALL SELECT source_file, COUNT(*) FROM stg_budget GROUP BY 1
            UNION ALL SELECT (SELECT source_file FROM files_loaded WHERE source = 'crm'), COUNT(*) FROM stg_customers)
        SELECT COUNT(*) FROM files_loaded f
        LEFT JOIN in_warehouse w USING (source_file)
        JOIN file_register r ON r.stored_as = f.source_file
        WHERE w.n IS NULL OR w.n <> f.rows OR w.n <> r.rows""", None),
    ("M13", "MODEL", "Load control: two files loaded for one team and month, or a file loaded that is not accepted",
     """SELECT (SELECT COUNT(*) FROM (SELECT source, period FROM files_loaded GROUP BY 1, 2 HAVING COUNT(*) > 1))
             + (SELECT COUNT(*) FROM files_loaded f
                WHERE NOT EXISTS (SELECT 1 FROM file_register r
                                  WHERE r.stored_as = f.source_file AND r.status = 'ACCEPTED'))
             + (SELECT COUNT(*) FROM (SELECT source_file FROM stg_ledger_raw UNION SELECT source_file FROM stg_processor
                                      UNION SELECT source_file FROM stg_budget) s
                WHERE NOT EXISTS (SELECT 1 FROM files_loaded f WHERE f.source_file = s.source_file))""", None),
]


def run(con) -> list[dict]:
    """Run every check, store the results in dq_results and return them."""
    run_at = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
    results = []
    for check_id, kind, description, sql, action in CHECKS:
        findings = int(con.execute(sql).fetchone()[0])
        if kind == "MODEL":
            status = "PASS" if findings == 0 else "FAIL"
        else:
            status = "OK" if findings == 0 else "FOUND"
        results.append({"check_id": check_id, "kind": kind, "description": description, "findings": findings,
                        "status": status, "action": action or ("None needed" if findings == 0 else "RUN STOPPED")})

    con.execute("""CREATE OR REPLACE TABLE dq_results (
        run_at TIMESTAMP, check_id VARCHAR, kind VARCHAR, description VARCHAR,
        findings BIGINT, status VARCHAR, action VARCHAR)""")
    con.executemany("INSERT INTO dq_results VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [[run_at, r["check_id"], r["kind"], r["description"], r["findings"], r["status"], r["action"]]
                     for r in results])
    return results


def failed(results: list[dict]) -> list[dict]:
    return [r for r in results if r["status"] == "FAIL"]


def report(results: list[dict], manifest: dict) -> str:
    counts = manifest["row_counts"]
    lines = [
        "# Data quality report",
        "",
        f"Reporting period: {manifest['period']['start']} to {manifest['period']['end']}. Synthetic data.",
        "",
        f"Built from {manifest['inputs']['files_loaded']} accepted files: one per team and month, the latest version, "
        "and only the latest customer export (it is a snapshot).",
        "",
        "## Row count control",
        "",
        "| Step | Rows |",
        "|---|---:|",
        f"| Ledger rows received | {counts['ledger_rows_received']:,} |",
        f"| Duplicate loads removed | {counts['duplicate_loads_removed']:,} |",
        f"| Rows quarantined | {counts['rows_quarantined']:,} |",
        f"| Rows in the fact table | {counts['fact_rows']:,} |",
        "",
        "Rows received = fact + duplicates + quarantine. No row disappears without a reason (check M05).",
        "",
    ]
    titles = {"FILES": "What the teams dropped", "LANDING": "What the source systems sent",
              "RECONCILIATION": "Ledger against card processor", "MODEL": "What the report is built on"}
    for kind, title in titles.items():
        lines += [f"## {title}", "", "| Check | What is checked | Findings | Status | Action |", "|---|---|---:|---|---|"]
        lines += [f"| {r['check_id']} | {r['description']} | {r['findings']:,} | {r['status']} | {r['action']} |"
                  for r in results if r["kind"] == kind]
        lines.append("")
    lines += ["Status: FOUND = an issue in the files or in the source data, handled and reported. "
              "PASS / FAIL = a control on the model; one FAIL stops the run before any report is produced.", ""]
    text = "\n".join(lines)
    (config.OUTPUT / "data_quality_report.md").write_text(text, encoding="utf-8")
    return text
