"""Build the warehouse: run the SQL files in order, then export the star schema."""
import hashlib
import json

import duckdb

from . import config

MODEL_TABLES = ["dim_date", "dim_customer", "dim_branch", "fact_card_transactions", "stg_budget"]


def _sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> duckdb.DuckDBPyConnection:
    config.WAREHOUSE.unlink(missing_ok=True)
    con = duckdb.connect(str(config.WAREHOUSE))
    con.execute(
        """CREATE TABLE run_params AS
           SELECT CAST(? AS DATE) AS period_start, CAST(? AS DATE) AS period_end,
                  CAST(? AS INTEGER) AS min_cell_size, CAST(? AS DECIMAL(6, 3)) AS recon_tolerance_eur""",
        [config.PERIOD_START, config.PERIOD_END, config.MIN_CELL_SIZE, config.RECON_TOLERANCE_EUR],
    )
    for script in sorted(config.SQL.glob("*.sql")):
        con.execute(script.read_text(encoding="utf-8"))
    return con


def export_model(con) -> None:
    """The star schema as files, ready to be loaded in Power BI (see powerbi/README.md)."""
    config.MODEL.mkdir(parents=True, exist_ok=True)
    for table in MODEL_TABLES:
        name = "fact_budget" if table == "stg_budget" else table
        con.execute(f"COPY {table} TO '{(config.MODEL / (name + '.parquet')).as_posix()}' (FORMAT PARQUET)")


def manifest(con) -> dict:
    """What went in and what came out: file fingerprints and row counts at every step."""
    def count(table):
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    files = ["crm_customers.csv", "core_ledger_transactions.csv", "processor_settlement.csv",
             "finance_budget.csv", "ref_branches.csv"]
    result = {
        "period": {"start": config.PERIOD_START, "end": config.PERIOD_END},
        "inputs": {f: {"sha256": _sha256(config.RAW / f)} for f in files},
        "row_counts": {
            "ledger_rows_received": count("stg_ledger_raw"),
            "duplicate_loads_removed": count("stg_ledger_raw") - count("stg_ledger"),
            "rows_quarantined": count("quarantine_ledger"),
            "fact_rows": count("fact_card_transactions"),
            "processor_rows_received": count("stg_processor"),
            "reconciliation_breaks": count("recon_breaks"),
        },
    }
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    (config.OUTPUT / "run_manifest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
