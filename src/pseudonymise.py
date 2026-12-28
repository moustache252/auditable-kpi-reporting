"""Data protection by design: nothing personal goes past the landing zone.

What this step does before any analysis happens:
  1. Pseudonymisation  customer_id becomes a keyed hash (HMAC-SHA256). Without the key,
                       the hash cannot be recomputed from a customer number.
  2. Minimisation      name, e-mail, birth date and commune are dropped. The analysis only
                       needs an age band, a segment and a branch.
  3. Generalisation    exact onboarding and activation dates become a month and two derived
                       facts (activated within 30 days, days to activation).

The key is read from the PSEUDO_KEY environment variable. In production it would live in a
secrets vault, owned by the data protection officer, not by the analyst.
"""
import hashlib
import hmac
import os
import warnings

import pandas as pd

from . import config

DIRECT_IDENTIFIERS = ["customer_id", "first_name", "last_name", "email", "birth_date", "commune"]
AGE_BANDS = [(18, 27, "18-27"), (28, 39, "28-39"), (40, 54, "40-54"), (55, 69, "55-69"), (70, 200, "70+")]


def _key() -> bytes:
    key = os.environ.get("PSEUDO_KEY")
    if not key:
        warnings.warn("PSEUDO_KEY is not set: using the public demo key. Fine for synthetic data only.")
        key = "demo-key-for-synthetic-data-only"
    return key.encode()


def pseudonym(key: bytes, customer_id: str) -> str:
    return hmac.new(key, customer_id.encode(), hashlib.sha256).hexdigest()[:16]


def _age_band(age: int) -> str:
    # The synthetic customers are 18 at the end of the generated data: published a month earlier, a few are
    # still 17. They stay in the first band.
    return next(label for low, high, label in AGE_BANDS if low <= max(age, 18) <= high)


def run(period_end: str) -> dict:
    key = _key()
    config.STAGING.mkdir(parents=True, exist_ok=True)

    crm = pd.read_csv(config.RAW / "crm_customers.csv", parse_dates=["birth_date", "onboarding_date", "card_activation_date"])
    age = ((pd.Timestamp(period_end) - crm["birth_date"]).dt.days // 365.25).astype(int)
    days_to_activation = (crm["card_activation_date"] - crm["onboarding_date"]).dt.days
    customers = pd.DataFrame({
        "customer_key": crm["customer_id"].map(lambda c: pseudonym(key, c)),
        "segment": crm["segment"],
        "branch_code": crm["branch_code"],
        "age_band": age.map(_age_band),
        "onboarding_month": crm["onboarding_date"].dt.to_period("M").dt.to_timestamp().dt.date,
        "onboarding_flow": crm["onboarding_flow"],
        "activated_within_30d": days_to_activation.le(30),
        "days_to_activation": days_to_activation.astype("Int64"),
    })
    customers.to_csv(config.STAGING / "customers.csv", index=False)

    ledger = pd.read_csv(config.RAW / "core_ledger_transactions.csv", dtype=str, keep_default_na=False)
    mapping = {c: pseudonym(key, c) for c in ledger["customer_id"].unique()}
    ledger.insert(2, "customer_key", ledger.pop("customer_id").map(mapping))
    ledger.to_csv(config.STAGING / "ledger.csv", index=False)

    return {"customers": len(customers), "ledger_rows": len(ledger),
            "columns_dropped": [c for c in DIRECT_IDENTIFIERS if c != "customer_id"],
            "columns_pseudonymised": ["customer_id"]}
