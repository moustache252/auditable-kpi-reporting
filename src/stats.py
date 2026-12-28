"""Statistics: is the result real before anyone presents it?

  1. A/B test    did the new onboarding flow raise the 30-day card activation rate?
  2. Regression  what goes with a higher monthly card spend per customer?

Every result comes with its uncertainty (confidence interval, p-value) and with the checks
that say whether it can be trusted: sample ratio, sensitivity, multiple comparisons, out-of-sample fit.
"""
import json

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats as sps
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold, cross_val_score
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

from . import config


def _two_proportions(x_b, n_b, x_a, n_a) -> dict:
    z, p = proportions_ztest([x_b, x_a], [n_b, n_a])
    low, high = confint_proportions_2indep(x_b, n_b, x_a, n_a, method="wald", alpha=config.ALPHA)
    return {"n_a": int(n_a), "n_b": int(n_b), "rate_a": x_a / n_a, "rate_b": x_b / n_b,
            "lift_points": (x_b / n_b - x_a / n_a) * 100, "ci_low_points": low * 100, "ci_high_points": high * 100,
            "z": float(z), "p_value": float(p)}


def ab_test(con) -> dict:
    groups = con.execute("""
        SELECT onboarding_flow AS flow, segment, COUNT(*) AS n, SUM(CAST(activated_within_30d AS INTEGER)) AS activated
        FROM dim_customer WHERE onboarding_flow IN ('A', 'B') GROUP BY 1, 2""").df()
    total = groups.groupby("flow")[["n", "activated"]].sum()
    a, b = total.loc["A"], total.loc["B"]
    result = _two_proportions(b["activated"], b["n"], a["activated"], a["n"])

    # Sample ratio mismatch: a 50/50 split that is far from 50/50 means the test itself is broken
    result["srm_p_value"] = float(sps.chisquare([a["n"], b["n"]]).pvalue)
    result["srm_ok"] = bool(result["srm_p_value"] > 0.001)

    # Sensitivity: the smallest lift a test of this size detects four times out of five (80 % power)
    h = NormalIndPower().solve_power(nobs1=a["n"], alpha=config.ALPHA, power=0.8, ratio=b["n"] / a["n"])
    detectable = np.sin(np.arcsin(np.sqrt(result["rate_a"])) + h / 2) ** 2 - result["rate_a"]
    result["minimum_detectable_lift_points"] = float(detectable * 100)
    result["significant"] = bool(result["p_value"] < config.ALPHA and result["ci_low_points"] > 0)

    # The same test by segment. Three tests instead of one: p-values are corrected (Holm)
    by_segment = []
    for segment, g in groups.groupby("segment"):
        g = g.set_index("flow")
        r = _two_proportions(g.loc["B", "activated"], g.loc["B", "n"], g.loc["A", "activated"], g.loc["A", "n"])
        by_segment.append({"segment": segment, **r})
    adjusted = multipletests([r["p_value"] for r in by_segment], alpha=config.ALPHA, method="holm")
    for r, p_adj, reject in zip(by_segment, adjusted[1], adjusted[0]):
        r["p_value_holm"], r["significant"] = float(p_adj), bool(reject)
    result["by_segment"] = by_segment

    # Does the effect differ between segments? Likelihood-ratio test of the flow x segment interaction
    customers = con.execute("""
        SELECT onboarding_flow AS flow, segment, CAST(activated_within_30d AS INTEGER) AS activated
        FROM dim_customer WHERE onboarding_flow IN ('A', 'B') ORDER BY customer_key""").df()
    with_interaction = smf.logit("activated ~ C(flow) * C(segment)", data=customers).fit(disp=0)
    without = smf.logit("activated ~ C(flow) + C(segment)", data=customers).fit(disp=0)
    likelihood_ratio = 2 * (with_interaction.llf - without.llf)
    result["segment_interaction_p_value"] = float(
        sps.chi2.sf(likelihood_ratio, with_interaction.df_model - without.df_model))

    # Secondary question: do customers of flow B also spend more once active? (Welch t-test on log spend)
    spend = con.execute("""SELECT onboarding_flow AS flow, spend_per_active_month_eur AS spend
                           FROM customer_spend WHERE onboarding_flow IN ('A', 'B') ORDER BY customer_key""").df()
    log_a, log_b = np.log(spend.loc[spend.flow == "A", "spend"]), np.log(spend.loc[spend.flow == "B", "spend"])
    t = sps.ttest_ind(log_b, log_a, equal_var=False)
    ci = t.confidence_interval(1 - config.ALPHA)
    result["secondary_spend"] = {
        "n_a": int(len(log_a)), "n_b": int(len(log_b)),
        "median_a_eur": float(np.exp(log_a.median())), "median_b_eur": float(np.exp(log_b.median())),
        "difference_pct": float(np.expm1(log_b.mean() - log_a.mean()) * 100),
        "ci_low_pct": float(np.expm1(ci.low) * 100), "ci_high_pct": float(np.expm1(ci.high) * 100),
        "p_value": float(t.pvalue), "significant": bool(t.pvalue < config.ALPHA)}
    return result


def spend_regression(con) -> dict:
    """log(monthly spend) on customer profile. Robust (HC3) standard errors, 5-fold cross-validation."""
    df = con.execute("SELECT * FROM customer_spend ORDER BY customer_key").df()   # fixed order: same folds, same result
    df["log_spend"] = np.log(df["spend_per_active_month_eur"])
    formula = ("log_spend ~ C(segment, Treatment('Retail')) + C(age_band, Treatment('40-54'))"
               " + tenure_years + online_share")
    model = smf.ols(formula, data=df).fit(cov_type="HC3")

    labels = {"C(segment, Treatment('Retail'))[T.Premium]": "Premium segment (vs Retail)",
              "C(segment, Treatment('Retail'))[T.Young]": "Young segment (vs Retail)",
              "C(age_band, Treatment('40-54'))[T.18-27]": "Age 18-27 (vs 40-54)",
              "C(age_band, Treatment('40-54'))[T.28-39]": "Age 28-39 (vs 40-54)",
              "C(age_band, Treatment('40-54'))[T.55-69]": "Age 55-69 (vs 40-54)",
              "C(age_band, Treatment('40-54'))[T.70+]": "Age 70+ (vs 40-54)",
              "tenure_years": "One more year as a customer",
              "online_share": "Online share of payments, +10 points"}
    conf = model.conf_int(alpha=config.ALPHA)
    terms = []
    for name, label in labels.items():
        scale = 0.1 if name == "online_share" else 1.0
        terms.append({"term": label,
                      "effect_pct": float(np.expm1(model.params[name] * scale) * 100),
                      "ci_low_pct": float(np.expm1(conf.loc[name, 0] * scale) * 100),
                      "ci_high_pct": float(np.expm1(conf.loc[name, 1] * scale) * 100),
                      "p_value": float(model.pvalues[name]),
                      "significant": bool(model.pvalues[name] < config.ALPHA)})

    # Robustness: does the model explain customers it has not seen as well as the ones it was fitted on?
    x = pd.get_dummies(df[["segment", "age_band"]], drop_first=True).assign(
        tenure_years=df["tenure_years"], online_share=df["online_share"]).astype(float)
    cv = cross_val_score(LinearRegression(), x, df["log_spend"], scoring="r2",
                         cv=KFold(n_splits=5, shuffle=True, random_state=config.SEED))
    return {"n": int(len(df)), "r2": float(model.rsquared), "r2_cross_validated": float(cv.mean()), "terms": terms}


def run(con) -> dict:
    result = {"ab_test": ab_test(con), "regression": spend_regression(con)}
    (config.OUTPUT / "statistics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
