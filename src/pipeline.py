"""Build the warehouse: run the SQL files in order, then export the star schema."""
import hashlib
import json

import duckdb

from . import config

MODEL_TABLES = ["dim_date", "dim_customer", "dim_branch", "fact_card_transactions", "stg_budget"]


def _sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(period_end: str) -> duckdb.DuckDBPyConnection:
    """period_end: last day of the last month that can be published (see intake.closed_through)."""
    config.WAREHOUSE.unlink(missing_ok=True)
    con = duckdb.connect(str(config.WAREHOUSE))
    con.execute(
        """CREATE TABLE run_params AS
           SELECT CAST(? AS DATE) AS period_start, CAST(? AS DATE) AS period_end,
                  CAST(? AS INTEGER) AS min_cell_size, CAST(? AS DECIMAL(6, 3)) AS recon_tolerance_eur""",
        [config.PERIOD_START, period_end, config.MIN_CELL_SIZE, config.RECON_TOLERANCE_EUR],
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


def manifest(con, loaded: list[dict]) -> dict:
    """What went in and what came out: the files loaded, their fingerprints and row counts at every step."""
    def count(table):
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    period_end = con.execute("SELECT strftime(period_end, '%Y-%m-%d') FROM run_params").fetchone()[0]
    result = {
        "period": {"start": config.PERIOD_START, "end": period_end},
        "inputs": {
            "files_loaded": len(loaded),
            "one_file_per_team_and_month": [
                {"file": f["source_file"], "team": f["team"], "month": f["period"], "rows": f["rows"],
                 "received_on": f["received_on"], "sha256": f["sha256"]} for f in loaded],
            "reference": {"ref_branches.csv": {"sha256": _sha256(config.RAW / "ref_branches.csv")}},
        },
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
