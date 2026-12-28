"""Shared settings: reporting period, paths, thresholds.

Everything that changes a number in the report lives here, so a reviewer can see
the assumptions in one place.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# First month the teams are expected to deliver. The reporting period starts here and ends with the
# last month for which every file needed to publish has been accepted (see src/intake.py).
PERIOD_START = "2025-06-01"

# Horizon of the synthetic data written by the generator. The report itself never reads this:
# its end date comes from the files that were accepted.
SYNTHETIC_END = "2026-11-30"

# A business event the analysis has to know about: the ATM withdrawal fee changed on this date
FEE_CHANGE_DATE = "2026-07-01"

# Synthetic data
SEED = 42
N_CUSTOMERS = 8000

# The drop folder: where each team puts the file it prepared. Point KPI_DROP_FOLDER at a network
# share or a synced SharePoint folder to use a real one; the demo keeps it inside the repository.
DROP = Path(os.environ.get("KPI_DROP_FOLDER", ROOT / "drop_folder"))
DROP_INBOX = "1_drop_your_file_here"
DROP_ACCEPTED = "2_accepted"
DROP_REFUSED = "3_refused"
DROP_REGISTER = "file_register.csv"
DROP_RUN_LOG = "run_log.csv"

# A file for month M is due on this day of month M+1
DUE_DAY = 5

# Folders
RAW = ROOT / "data" / "raw"            # landing zone: contains (fake) personal data, never committed
STAGING = ROOT / "data" / "staging"    # pseudonymised and minimised
MODEL = ROOT / "data" / "model"        # star schema exported for Power BI
DEMO = ROOT / "data" / "demo"          # synthetic files waiting to be dropped by the replay
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
SQL = ROOT / "sql"
OUTPUT = ROOT / "output"

# Reconciliation: amounts are compared to the cent
RECON_TOLERANCE_EUR = 0.005

# Data protection: a published cell must describe at least this many customers
MIN_CELL_SIZE = 5

# Statistics
ALPHA = 0.05
