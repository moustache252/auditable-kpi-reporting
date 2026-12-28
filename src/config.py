"""Shared settings: reporting period, paths, thresholds.

Everything that changes a number in the report lives here, so a reviewer can see
the assumptions in one place.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Reporting period (inclusive). Fixed so that every run gives the same figures.
PERIOD_START = "2025-06-01"
PERIOD_END = "2026-11-30"

# A business event the analysis has to know about: the ATM withdrawal fee changed on this date
FEE_CHANGE_DATE = "2026-07-01"

# Synthetic data
SEED = 42
N_CUSTOMERS = 8000

# Folders
RAW = ROOT / "data" / "raw"            # landing zone: contains (fake) personal data, never committed
STAGING = ROOT / "data" / "staging"    # pseudonymised and minimised
MODEL = ROOT / "data" / "model"        # star schema exported for Power BI
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
SQL = ROOT / "sql"
OUTPUT = ROOT / "output"

# Reconciliation: amounts are compared to the cent
RECON_TOLERANCE_EUR = 0.005

# Data protection: a published cell must describe at least this many customers
MIN_CELL_SIZE = 5

# Statistics
ALPHA = 0.05
