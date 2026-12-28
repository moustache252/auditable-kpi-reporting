"""Generate the files of a fictional Luxembourg retail bank, as each team would export them.

ALL DATA IS SYNTHETIC. No real customer, card or bank is described here.

Four teams deliver one file a month. The generator writes those monthly files to
data/demo/exports/, where the replay (src/demo.py) takes them to drop them in the drop folder:
  core_ledger/<month>.csv   card transactions as booked in the core banking ledger
  processor/<month>.csv     the card processor's settlement file (POS and online payments)
  crm/<month>.csv           customer master data at month end, with personal data (fake)
  budget/<month>.xlsx       the fee income budget of the month, by customer segment, kept in Excel
  ref_branches.csv          branch reference data, written to data/raw/ (not a monthly delivery)

Defects are planted on purpose (duplicates, breaks between the two systems, bad
values) and written to _planted_defects.json. That answer key is what lets the
tests prove that the controls catch every one of them.
"""
import json
import shutil
from datetime import datetime

import numpy as np
import pandas as pd

from . import config

BRANCHES = [  # code, name, region, share of customers
    ("LUX", "Luxembourg-Ville", "Centre", 0.30),
    ("ESC", "Esch-sur-Alzette", "Sud", 0.18),
    ("DIF", "Differdange", "Sud", 0.10),
    ("DUD", "Dudelange", "Sud", 0.09),
    ("ETT", "Ettelbruck", "Nord", 0.10),
    ("DIE", "Diekirch", "Nord", 0.07),
    ("WIL", "Wiltz", "Nord", 0.05),
    ("GRE", "Grevenmacher", "Est", 0.11),
]
SEGMENTS = ["Retail", "Young", "Premium"]
FIRST_NAMES = ["Anna", "Luca", "Marie", "Tom", "Lea", "Paul", "Sara", "Max", "Emma", "Noah", "Julie", "Ben",
               "Laura", "David", "Nina", "Leo", "Clara", "Hugo", "Mia", "Sam", "Eva", "Louis", "Ines", "Adam"]
LAST_NAMES = ["Muller", "Weber", "Schmit", "Hoffmann", "Wagner", "Thill", "Klein", "Becker", "Kieffer", "Faber",
              "Reuter", "Braun", "Meyer", "Lentz", "Simon", "Martin", "Dupont", "Lambert", "Ferreira", "Costa"]

POS_CATEGORIES = (["Groceries", "Restaurants", "Fuel", "Retail shops", "Travel"], [0.35, 0.20, 0.15, 0.20, 0.10])
ONLINE_CATEGORIES = (["Online marketplaces", "Subscriptions", "Travel", "Retail shops"], [0.45, 0.20, 0.20, 0.15])

ATM_FEE_CHANGE = pd.Timestamp("2026-07-01")   # ATM fee goes from 2.00 to 2.50 EUR, withdrawals fall
AB_START, AB_END = pd.Timestamp("2026-03-01"), pd.Timestamp("2026-08-31")   # onboarding test window
SPIKE_MONTHS = {pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-01")}      # planted dispute anomaly

PLANTED = {  # how many defects of each kind are injected
    "duplicate_load": 180,
    "missing_in_ledger": 120,
    "missing_in_processor": 60,
    "amount_mismatch": 90,
    "timing_difference": 300,
    "non_positive_amount": 25,
    "date_out_of_period": 15,
    "unknown_customer": 40,
    "unknown_channel": 10,
    "missing_merchant_category": 250,
}
DIRTY_CHANNEL_SHARE = 0.015   # valid channels typed in a non-standard way ("pos", "E-COM", ...)


def _customers(rng: np.random.Generator) -> pd.DataFrame:
    n = config.N_CUSTOMERS
    start, end = pd.Timestamp(config.PERIOD_START), pd.Timestamp(config.SYNTHETIC_END)
    codes = [b[0] for b in BRANCHES]
    segment = rng.choice(SEGMENTS, n, p=[0.62, 0.20, 0.18])
    branch = rng.choice(codes, n, p=[b[3] for b in BRANCHES])

    # 55 % were customers before the period, 45 % are onboarded during it
    hist_start, last_onboarding = pd.Timestamp("2019-01-01"), pd.Timestamp("2026-10-31")
    before = start + pd.to_timedelta(-rng.integers(1, (start - hist_start).days, n), "D")
    during = start + pd.to_timedelta(rng.integers(0, (last_onboarding - start).days + 1, n), "D")
    onboarding = pd.DatetimeIndex(np.where(rng.random(n) < 0.55, before, during))

    age = np.where(segment == "Young", rng.integers(18, 28, n),
                   np.where(segment == "Premium", np.clip(rng.normal(52, 12, n), 30, 88),
                            np.clip(rng.normal(45, 14, n), 18, 85))).astype(int)
    birth = end - pd.to_timedelta((age * 365.25).astype(int) + 1 + rng.integers(0, 364, n), "D")

    # Onboarding A/B test: flow B (new) lifts the 30-day card activation rate by 8 points
    in_test = (onboarding >= AB_START) & (onboarding <= AB_END)
    flow = np.where(in_test, rng.choice(["A", "B"], n), "LEGACY")
    p_activation = 0.50 + 0.08 * (flow == "B") + 0.04 * (segment == "Young") - 0.02 * (segment == "Premium")
    within_30 = rng.random(n) < p_activation
    later = rng.random(n) < 0.55
    delay = np.where(within_30, rng.integers(1, 31, n), np.where(later, rng.integers(31, 150, n), -1))
    activation = pd.Series(onboarding + pd.to_timedelta(np.maximum(delay, 0), "D")).where(delay >= 0)

    first = rng.choice(FIRST_NAMES, n)
    last = rng.choice(LAST_NAMES, n)
    ids = [f"C{i:06d}" for i in range(1, n + 1)]
    return pd.DataFrame({
        "customer_id": ids,
        "first_name": first,
        "last_name": last,
        "email": [f"{f}.{l}{i}@example.com".lower() for f, l, i in zip(first, last, range(1, n + 1))],
        "birth_date": birth.date,
        "commune": pd.Series(branch).map({b[0]: b[1] for b in BRANCHES}),
        "segment": segment,
        "branch_code": branch,
        "onboarding_date": onboarding.date,
        "onboarding_flow": flow,
        "card_activation_date": activation.dt.date,
        # latent behaviour, used only to generate transactions (not exported)
        "_age": age,
        "_online_affinity": np.where(segment == "Young", rng.beta(4, 3, n), rng.beta(2, 3, n)),
        "_churn_month": np.where(rng.random(n) < 0.12, rng.integers(3, 18, n), 99),
    })


def _transactions(rng: np.random.Generator, cust: pd.DataFrame) -> pd.DataFrame:
    start, end = pd.Timestamp(config.PERIOD_START), pd.Timestamp(config.SYNTHETIC_END)
    months = pd.date_range(start, end, freq="MS")
    month_end = months + pd.offsets.MonthEnd(0)
    n, m = len(cust), len(months)

    onboarding = pd.to_datetime(cust["onboarding_date"]).to_numpy()
    activation = pd.to_datetime(cust["card_activation_date"]).to_numpy()
    segment = cust["segment"].to_numpy()

    # Expected number of transactions per customer and month
    base = pd.Series(segment).map({"Retail": 3.0, "Young": 4.0, "Premium": 5.5}).to_numpy()[:, None]
    tenure = np.clip((months.to_numpy()[None, :] - onboarding[:, None]) / np.timedelta64(365, "D"), 0, 6)
    season = np.array([{12: 1.25, 7: 1.10, 8: 1.10, 1: 0.90}.get(d.month, 1.0) for d in months])
    trend = 1.005 ** np.arange(m)
    lam = base * (1 + 0.04 * tenure) * season[None, :] * trend[None, :]

    has_card = ~np.isnat(activation)[:, None] & (activation[:, None] <= month_end.to_numpy()[None, :])
    not_churned = np.arange(m)[None, :] < cust["_churn_month"].to_numpy()[:, None]
    active = has_card & not_churned & (rng.random((n, m)) < 0.85)
    counts = rng.poisson(lam) * active

    ci, mi = np.nonzero(counts)
    reps = counts[ci, mi]
    ci, mi = np.repeat(ci, reps), np.repeat(mi, reps)
    rows = len(ci)

    # A card is used from its activation day on
    first_day = np.maximum(months.to_numpy()[mi], activation[ci])
    span = (month_end.to_numpy()[mi] - first_day) / np.timedelta64(1, "D") + 1
    date = pd.DatetimeIndex(first_day + (rng.random(rows) * span).astype(int) * np.timedelta64(1, "D")).normalize()

    seg = segment[ci]
    is_atm = rng.random(rows) < 0.12
    is_online = ~is_atm & (rng.random(rows) < 0.8 * cust["_online_affinity"].to_numpy()[ci])
    channel = np.where(is_atm, "ATM", np.where(is_online, "ONLINE", "POS"))

    mu = (3.3 + np.where(seg == "Premium", 0.45, np.where(seg == "Young", -0.20, 0.0))
          + 0.004 * (cust["_age"].to_numpy()[ci] - 40)
          + np.where(is_online, 0.15, 0.0) + np.where(is_atm, 0.90, 0.0))
    amount = np.maximum(np.round(np.exp(mu + 0.75 * rng.standard_normal(rows)), 2), 0.50)
    amount = np.where(is_atm, np.maximum(np.round(amount / 10) * 10, 10.0), amount)

    category = np.full(rows, "Cash withdrawal", dtype=object)
    pos = channel == "POS"
    category[pos] = rng.choice(POS_CATEGORIES[0], pos.sum(), p=POS_CATEGORIES[1])
    category[is_online] = rng.choice(ONLINE_CATEGORIES[0], is_online.sum(), p=ONLINE_CATEGORIES[1])

    after_change = date >= ATM_FEE_CHANGE
    fee = np.zeros(rows)
    fee[is_atm & (seg != "Premium")] = 2.00
    fee[is_atm & (seg != "Premium") & after_change] = 2.50
    foreign = is_online & (rng.random(rows) < 0.12)
    fee[foreign] = np.round(amount[foreign] * 0.015, 2)

    p_dispute = np.where(pos, 0.004, np.where(is_online, 0.012, 0.0))
    spike = is_online & (category == "Online marketplaces") & date.to_period("M").to_timestamp().isin(list(SPIKE_MONTHS))
    p_dispute = np.where(spike, 0.05, p_dispute)

    tx = pd.DataFrame({
        "txn_ref": [f"TX{i}" for i in rng.permutation(rows) + 100_000_000],
        "customer_id": cust["customer_id"].to_numpy()[ci],
        "booking_date": date,
        "amount_eur": amount,
        "fee_eur": fee,
        "channel": channel,
        "merchant_category": category,
        "status": np.where(rng.random(rows) < 0.015, "REVERSED", "BOOKED"),
        "dispute_flag": rng.random(rows) < p_dispute,
        "_segment": seg,
    })
    # After the fee rise, 15 % of the paying customers' withdrawals disappear
    drop = (tx["channel"] == "ATM") & (tx["_segment"] != "Premium") & after_change & (rng.random(rows) < 0.15)
    return tx[~drop].sort_values(["booking_date", "txn_ref"]).reset_index(drop=True)


def _budget(rng: np.random.Generator, tx: pd.DataFrame) -> pd.DataFrame:
    """Finance's budget: built before the ATM fee change, so it misses both of its effects."""
    booked = tx[tx["status"] == "BOOKED"].assign(month_start=lambda d: d["booking_date"].dt.to_period("M").dt.to_timestamp())
    actual = booked.groupby(["month_start", "_segment"]).agg(txn=("txn_ref", "size"), fee=("fee_eur", "sum")).reset_index()
    first_year = actual[actual["month_start"] < pd.Timestamp("2026-06-01")].groupby("_segment")[["txn", "fee"]].sum()
    rate = (first_year["fee"] / first_year["txn"]).round(4)
    optimism = np.where(actual["month_start"] >= ATM_FEE_CHANGE, rng.uniform(1.04, 1.09, len(actual)),
                        rng.uniform(0.97, 1.05, len(actual)))
    return pd.DataFrame({
        "month_start": actual["month_start"].dt.date,
        "segment": actual["_segment"],
        "budget_transactions": (actual["txn"] * optimism).round().astype(int),
        "budget_fee_per_transaction_eur": actual["_segment"].map(rate),
    })


def _plant_defects(rng: np.random.Generator, tx: pd.DataFrame):
    """Split the clean transactions into a ledger extract and a processor file, then break them."""
    ledger = tx.drop(columns="_segment").copy()
    ledger["loaded_at"] = "2026-12-01 02:00:00"
    card = ledger["channel"].isin(["POS", "ONLINE"])
    processor = pd.DataFrame({
        "txn_ref": ledger.loc[card, "txn_ref"],
        "settlement_date": ledger.loc[card, "booking_date"].dt.date,
        "amount_eur": ledger.loc[card, "amount_eur"],
        "card_scheme": rng.choice(["VISA", "MASTERCARD"], card.sum(), p=[0.6, 0.4]),
    })

    last_month = ledger["booking_date"].dt.to_period("M") == pd.Period(config.SYNTHETIC_END, "M")
    month_tail = (ledger["booking_date"] + pd.Timedelta(days=2)).dt.month != ledger["booking_date"].dt.month
    key = {}

    def pick(mask, name, taken):
        pool = ledger.index[mask & ~ledger.index.isin(taken)]
        chosen = rng.choice(pool, PLANTED[name], replace=False)
        taken.update(chosen)
        key[name] = sorted(ledger.loc[chosen, "txn_ref"])
        return chosen

    taken = set()
    timing = pick(card & month_tail & ~last_month, "timing_difference", taken)
    missing_ledger = pick(card, "missing_in_ledger", taken)
    missing_processor = pick(card, "missing_in_processor", taken)
    mismatch = pick(card, "amount_mismatch", taken)
    atm = ledger["channel"] == "ATM"
    non_positive = pick(atm, "non_positive_amount", taken)
    out_of_period = pick(atm, "date_out_of_period", taken)
    orphan = pick(atm, "unknown_customer", taken)
    bad_channel = pick(atm, "unknown_channel", taken)
    no_category = pick(card, "missing_merchant_category", taken)
    duplicated = pick(card | atm, "duplicate_load", taken)

    ledger.loc[timing, "booking_date"] += pd.Timedelta(days=3)          # booked in the following month
    ledger["_extract_month"] = ledger["booking_date"].dt.strftime("%Y-%m")   # the monthly extract a row sits in
    ledger.loc[mismatch, "amount_eur"] = (
        ledger.loc[mismatch, "amount_eur"] + rng.choice([0.10, 1.00, 9.00, 10.00, 100.00], len(mismatch))).round(2)
    ledger.loc[non_positive[:15], "amount_eur"] *= -1
    ledger.loc[non_positive[15:], "amount_eur"] = 0.0
    ledger.loc[out_of_period, "booking_date"] = pd.Timestamp("2027-01-15")
    ledger.loc[orphan, "customer_id"] = [f"C9{i:05d}" for i in range(1, len(orphan) + 1)]
    ledger.loc[bad_channel, "channel"] = "??"
    ledger.loc[no_category, "merchant_category"] = ""

    clean = ledger.index[~ledger.index.isin(taken)]
    dirty = rng.choice(clean, int(len(ledger) * DIRTY_CHANNEL_SHARE), replace=False)
    respell = {"POS": ["pos", "POS ", "Pos"], "ONLINE": ["online", "E-COM", " ONLINE"], "ATM": ["atm", "Atm "]}
    ledger.loc[dirty, "channel"] = [rng.choice(respell[c]) for c in ledger.loc[dirty, "channel"]]
    key["non_standard_channel_spelling"] = len(dirty)

    copies = ledger.loc[duplicated].assign(loaded_at="2026-12-01 02:10:00")   # the same rows loaded twice
    processor = processor[~processor["txn_ref"].isin(ledger.loc[missing_processor, "txn_ref"])]
    ledger = pd.concat([ledger.drop(index=missing_ledger), copies], ignore_index=True)
    ledger = ledger.sort_values(["loaded_at", "booking_date", "txn_ref"]).reset_index(drop=True)
    ledger.insert(0, "ledger_id", np.arange(1, len(ledger) + 1))
    ledger["booking_date"] = ledger["booking_date"].dt.date
    return ledger, processor, key


def _budget_workbook(path, month: str, rows: pd.DataFrame) -> None:
    """The budget as Finance keeps it: an Excel sheet with a title above the headers."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .intake import fixed_zip
    book = Workbook()
    sheet = book.active
    sheet.title = "Fee budget"
    sheet["A1"] = f"Fee budget, {pd.Timestamp(month + '-01'):%B %Y}"
    sheet["A1"].font = Font(bold=True, size=12)
    for i, name in enumerate(rows.columns, start=1):
        sheet.cell(row=3, column=i, value=name).font = Font(bold=True)
    for r, row in enumerate(rows.itertuples(index=False), start=4):
        for c, value in enumerate(row, start=1):
            sheet.cell(row=r, column=c, value=value.item() if hasattr(value, "item") else value)
    book.properties.created = book.properties.modified = datetime(2026, 12, 1)
    book.save(path)
    fixed_zip(path)


def generate() -> dict:
    rng = np.random.default_rng(config.SEED)
    config.RAW.mkdir(parents=True, exist_ok=True)
    exports = config.DEMO / "exports"
    shutil.rmtree(exports, ignore_errors=True)

    customers = _customers(rng)
    transactions = _transactions(rng, customers)
    budget = _budget(rng, transactions)
    ledger, processor, key = _plant_defects(rng, transactions)
    customers = customers.drop(columns=[c for c in customers if c.startswith("_")])

    periods = [m.strftime("%Y-%m") for m in pd.date_range(config.PERIOD_START, config.SYNTHETIC_END, freq="MS")]
    for name in ("core_ledger", "processor", "crm", "budget"):
        (exports / name).mkdir(parents=True)
    settled = pd.to_datetime(processor["settlement_date"]).dt.strftime("%Y-%m")
    budget_month = pd.to_datetime(budget["month_start"]).dt.strftime("%Y-%m")
    onboarded = pd.to_datetime(customers["onboarding_date"])
    for month in periods:
        ledger[ledger["_extract_month"] == month].drop(columns="_extract_month").to_csv(
            exports / "core_ledger" / f"{month}.csv", index=False)
        processor[settled == month].to_csv(exports / "processor" / f"{month}.csv", index=False)
        last_day = pd.Timestamp(month + "-01") + pd.offsets.MonthEnd(0)
        customers[onboarded <= last_day].assign(extract_date=last_day.date()).to_csv(
            exports / "crm" / f"{month}.csv", index=False)
        _budget_workbook(exports / "budget" / f"{month}.xlsx", month, budget[budget_month == month])

    pd.DataFrame(BRANCHES, columns=["branch_code", "branch_name", "region", "_share"]).drop(columns="_share").to_csv(
        config.RAW / "ref_branches.csv", index=False)

    key_counts = {k: (v if isinstance(v, int) else len(v)) for k, v in key.items()}
    (config.RAW / "_planted_defects.json").write_text(json.dumps({"counts": key_counts, "txn_refs": {
        k: v for k, v in key.items() if not isinstance(v, int)}}, indent=1), encoding="utf-8")
    return {"customers": len(customers), "ledger_rows": len(ledger), "processor_rows": len(processor),
            "months": periods, "planted_defects": key_counts}


if __name__ == "__main__":
    print(json.dumps(generate(), indent=2))
