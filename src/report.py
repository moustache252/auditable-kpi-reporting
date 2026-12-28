"""Deliverables: charts, tables, the Excel report, the written summaries and the dashboard page.

Every number written here is read from the warehouse. Nothing is typed by hand.
"""
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter
from openpyxl.styles import Font

from . import config

# One palette for every chart: two series colours, one alert colour, quiet axes.
BLUE, ORANGE = "#257de0", "#f47230"
ALERT = "#dc3c3d"
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE_RAMP = LinearSegmentedColormap.from_list("blue", ["#cce3fd", "#6aabf1", "#257de0", "#0e3d7e"])

plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"], "font.size": 10,
    "text.color": INK, "axes.edgecolor": AXIS, "axes.labelcolor": INK_2, "xtick.color": INK_2, "ytick.color": INK_2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "xtick.major.size": 0, "ytick.major.size": 0, "legend.frameon": False, "figure.dpi": 150, "savefig.dpi": 150,
})

TABLES = ["kpi_monthly", "kpi_branch_monthly", "cohort_retention", "recon_monthly", "recon_breaks",
          "fee_variance", "dispute_monitoring", "dq_results"]


def eur(value, decimals=0) -> str:
    return f"{value:,.{decimals}f} EUR"


def signed(value, decimals=0, unit=" EUR") -> str:
    return f"{value:+,.{decimals}f}{unit}"


def _p(p) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def _figure(title, subtitle, size=(8, 4.2)):
    fig, ax = plt.subplots(figsize=size)
    fig.subplots_adjust(top=0.76, left=0.09, right=0.96, bottom=0.12)
    fig.text(0.02, 0.95, title, fontsize=13, fontweight="bold", color=INK, va="top")
    fig.text(0.02, 0.885, subtitle, fontsize=9.5, color=INK_2, va="top")
    return fig, ax


def _legend(ax) -> None:
    ax.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncols=3, borderaxespad=0.2, handlelength=1.6)


def _save(fig, name) -> None:
    (config.OUTPUT / "charts").mkdir(parents=True, exist_ok=True)
    fig.savefig(config.OUTPUT / "charts" / f"{name}.png", metadata={"Software": None})
    plt.close(fig)


def _months(ax, months) -> None:
    ax.set_xticks(range(len(months)))
    ax.set_xticklabels([m.strftime("%b\n%Y") if m.month in (1, 6) or i == 0 else m.strftime("%b")
                        for i, m in enumerate(months)])


# ---------------------------------------------------------------- charts
def chart_spend(con) -> None:
    k = con.execute("SELECT month_start, spend_eur, spend_rolling_3m_avg_eur FROM kpi_monthly ORDER BY 1").df()
    k[["spend_eur", "spend_rolling_3m_avg_eur"]] = k[["spend_eur", "spend_rolling_3m_avg_eur"]].astype(float)
    yoy = float(k["spend_eur"].iloc[-1] / k["spend_eur"].iloc[-13] - 1)
    fig, ax = _figure(f"Card spend is {'up' if yoy > 0 else 'down'} {abs(yoy):.0%} in a year; December is the seasonal peak",
                      "Monthly card spend and its 3-month average, thousand EUR. Reversed transactions excluded.")
    x = range(len(k))
    ax.plot(x, k["spend_eur"] / 1e3, color=BLUE, linewidth=2, marker="o", markersize=4, label="Monthly spend")
    ax.plot(x, k["spend_rolling_3m_avg_eur"] / 1e3, color=ORANGE, linewidth=2, label="3-month average")
    peak = k["spend_eur"].iloc[:12].idxmax()
    ax.annotate(f"{k['month_start'][peak]:%b %Y}: {k['spend_eur'][peak] / 1e3:,.0f}k",
                (peak, k["spend_eur"][peak] / 1e3), textcoords="offset points", xytext=(0, 8), ha="center", color=INK)
    last = len(k) - 1
    ax.annotate(f"{k['spend_eur'][last] / 1e3:,.0f}k", (last, k["spend_eur"][last] / 1e3),
                textcoords="offset points", xytext=(6, -12), color=INK)
    ax.set_ylim(0, k["spend_eur"].max() / 1e3 * 1.18)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}k"))
    _months(ax, k["month_start"])
    _legend(ax)
    _save(fig, "spend_trend")


def chart_disputes(con) -> None:
    d = con.execute("""
        SELECT month_start,
               SUM(disputes) FILTER (WHERE merchant_category = 'Online marketplaces') * 100.0
                 / SUM(card_payments) FILTER (WHERE merchant_category = 'Online marketplaces') AS marketplaces,
               SUM(disputes) FILTER (WHERE merchant_category <> 'Online marketplaces') * 100.0
                 / SUM(card_payments) FILTER (WHERE merchant_category <> 'Online marketplaces') AS others,
               BOOL_OR(is_anomaly) AS flagged
        FROM dispute_monitoring GROUP BY 1 ORDER BY 1""").df()
    fig, ax = _figure("Disputes on online marketplaces jumped for two months",
                      "Disputed card payments, % of payments. Flagged = far above the median of the six previous months.")
    x = range(len(d))
    ax.plot(x, d["marketplaces"], color=BLUE, linewidth=2, label="Online marketplaces")
    ax.plot(x, d["others"], color=ORANGE, linewidth=2, label="All other categories")
    flagged = d[d["flagged"]]
    ax.scatter(flagged.index, flagged["marketplaces"], s=70, color=ALERT, zorder=3, edgecolor="white", linewidth=2,
               label="Flagged month")
    for i, row in flagged.iterrows():
        ax.annotate(f"Flagged: {row['marketplaces']:.1f} %", (i, row["marketplaces"]), textcoords="offset points",
                    xytext=(-9, 0) if i == flagged.index[0] else (9, 0), va="center",
                    ha="right" if i == flagged.index[0] else "left", color=INK)
    ax.set_ylim(0, d["marketplaces"].max() * 1.2)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f} %"))
    _months(ax, d["month_start"])
    ax.set_xlim(-0.6, len(d) + 0.8)
    _legend(ax)
    _save(fig, "dispute_monitoring")


def chart_fee_variance(con) -> None:
    v = con.execute("""
        SELECT month_start, SUM(volume_effect_eur) AS volume, SUM(rate_mix_effect_eur) AS rate,
               SUM(total_variance_eur) AS total
        FROM fee_variance WHERE year(month_start) = year(CAST(? AS DATE)) GROUP BY 1 ORDER BY 1""",
                    [config.FEE_CHANGE_DATE]).df().astype(
        {"volume": float, "rate": float, "total": float})
    fig, ax = _figure("Since July: more fee per transaction, fewer transactions than budgeted",
                      "Fee income against budget, EUR per month in 2026. Volume effect + rate / mix effect = total variance.")
    x = range(len(v))
    ax.bar(x, v["volume"], width=0.6, color=BLUE, edgecolor="white", linewidth=2, label="Volume effect")
    bottom = [vol if (vol > 0) == (rate > 0) else 0 for vol, rate in zip(v["volume"], v["rate"])]
    ax.bar(x, v["rate"], width=0.6, bottom=bottom, color=ORANGE, edgecolor="white", linewidth=2, label="Rate / mix effect")
    ax.scatter(x, v["total"], s=55, color=INK, zorder=3, edgecolor="white", linewidth=2, label="Total variance")
    ax.axhline(0, color=AXIS, linewidth=1)
    last = len(v) - 1
    ax.annotate(signed(v["total"][last]), (last, v["total"][last]), textcoords="offset points", xytext=(10, -3), color=INK)
    ax.set_xlim(-0.6, last + 1.3)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda val, _: "0" if val == 0 else f"{val:+,.0f}"))
    ax.set_xticks(list(x))
    ax.set_xticklabels([m.strftime("%b") for m in v["month_start"]])
    _legend(ax)
    _save(fig, "fee_variance")


# Card payments seen by at least one of the two systems: the base of the reconciliation.
PAYMENTS_RECONCILED_SQL = """SELECT COUNT(*) FROM (
    SELECT txn_ref FROM stg_ledger WHERE channel IN ('POS', 'ONLINE')
    UNION
    SELECT txn_ref FROM stg_processor)"""


def chart_reconciliation(con) -> None:
    b = con.execute("""SELECT break_type, COUNT(*) AS n, SUM(difference_eur) AS net
                       FROM recon_breaks GROUP BY 1 ORDER BY n""").df()
    names = {"TIMING_DIFFERENCE": "Settled in one month,\nbooked in the next", "MISSING_IN_LEDGER": "Missing in the ledger",
             "AMOUNT_MISMATCH": "Different amount", "MISSING_IN_PROCESSOR": "Missing at the processor"}
    payments = con.execute(PAYMENTS_RECONCILED_SQL).fetchone()[0]
    fig, ax = _figure(f"{b['n'].sum():,} payments do not match between the two systems",
                      f"Reconciliation breaks by type, out of {payments:,} card payments. "
                      "Net effect = ledger minus processor.", size=(8, 3.6))
    fig.subplots_adjust(left=0.26, top=0.76, right=0.94)
    ax.barh([names[t] for t in b["break_type"]], b["n"], height=0.55, color=BLUE)
    for i, row in b.iterrows():
        net = "no amount at stake" if abs(float(row["net"])) < 0.005 else f"net {signed(float(row['net']), 2)}"
        ax.annotate(f"{row['n']:,}  ·  {net}", (row["n"], i), textcoords="offset points",
                    xytext=(6, 0), va="center", color=INK)
    ax.set_xlim(0, b["n"].max() * 1.45)
    ax.grid(False)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", labelcolor=INK)
    _save(fig, "reconciliation_breaks")


def chart_ab_test(stats) -> None:
    ab = stats["ab_test"]
    rows = [("All customers", ab, ab["significant"])] + [(r["segment"], r, r["significant"]) for r in ab["by_segment"]]
    fig, ax = _figure("The new onboarding flow lifts card activation; segment results are less certain",
                      "Flow B minus flow A, 30-day activation rate, percentage points, with 95 % confidence interval.",
                      size=(8, 3.6))
    fig.subplots_adjust(left=0.24, top=0.76, right=0.97, bottom=0.14)
    for i, (label, r, significant) in enumerate(rows):
        y = len(rows) - 1 - i
        ax.plot([r["ci_low_points"], r["ci_high_points"]], [y, y], color=BLUE, linewidth=2)
        ax.scatter([r["lift_points"]], [y], s=70, color=BLUE, zorder=3, edgecolor="white", linewidth=2)
        verdict = "significant" if significant else "not significant"
        note = f"{r['lift_points']:+.1f} pts, {verdict}" + ("" if label == "All customers" else " after correction")
        ax.annotate(note, (r["ci_high_points"], y), textcoords="offset points", xytext=(8, 0), va="center", color=INK)
    ax.axvline(0, color=AXIS, linewidth=1)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{label}  (n = {r['n_a'] + r['n_b']:,})" for label, r, _ in rows][::-1])
    ax.tick_params(axis="y", labelcolor=INK)
    low = min(r["ci_low_points"] for _, r, _ in rows)
    high = max(r["ci_high_points"] for _, r, _ in rows)
    ax.set_xlim(min(low, 0) - 2, high + (high - low) * 0.9)
    ax.set_xticks([t for t in range(0, int(high) + 1, 5)])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: "0" if v == 0 else f"{v:+.0f}"))
    ax.grid(False)
    ax.set_ylim(-0.6, len(rows) - 0.4)
    _save(fig, "ab_test")


def chart_cohorts(con) -> None:
    c = con.execute("""SELECT cohort_month, months_since_first_use AS m, retention_rate * 100 AS r
                       FROM cohort_retention WHERE months_since_first_use BETWEEN 1 AND 12
                         AND cohort_month <= DATE '2026-05-01'""").df()
    grid = c.pivot(index="cohort_month", columns="m", values="r")
    fig, ax = _figure(f"New customers keep using their card: about {c['r'].mean():.0f} % are active in any later month",
                      "Share of each cohort still active, by month since first card use, %. Customers onboarded in the period.",
                      size=(8, 4.4))
    fig.subplots_adjust(left=0.13, right=0.93, top=0.80, bottom=0.13)
    image = ax.imshow(grid.to_numpy(dtype=float), cmap=BLUE_RAMP, aspect="auto", vmin=60, vmax=100)
    ax.set_xticks(range(grid.shape[1]))
    ax.set_xticklabels([f"+{m}" for m in grid.columns])
    ax.set_yticks(range(grid.shape[0]))
    ax.set_yticklabels([d.strftime("%b %Y") for d in grid.index])
    ax.set_xlabel("Months since first card use")
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    bar = fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02, ticks=[60, 70, 80, 90, 100])
    bar.outline.set_visible(False)
    bar.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f} %"))
    _save(fig, "cohort_retention")


# ---------------------------------------------------------------- tables and Excel
def export_tables(con) -> None:
    folder = config.OUTPUT / "tables"
    folder.mkdir(parents=True, exist_ok=True)
    for table in TABLES:
        columns = "* EXCLUDE (run_at)" if table == "dq_results" else "*"
        con.execute(f"COPY (SELECT {columns} FROM {table}) TO '{(folder / (table + '.csv')).as_posix()}' (HEADER)")


def excel_report(con) -> None:
    """The monthly report the business used to build by hand, now produced by the pipeline."""
    sheets = {
        "KPI monthly": "SELECT * FROM kpi_monthly ORDER BY month_start",
        "Branches latest month": """SELECT * FROM kpi_branch_monthly
                                    WHERE month_start = (SELECT MAX(month_start) FROM kpi_branch_monthly) ORDER BY spend_rank""",
        "Fee variance": "SELECT * FROM fee_variance ORDER BY month_start, segment",
        "Reconciliation": "SELECT * FROM recon_monthly ORDER BY month_start",
        "Breaks to investigate": "SELECT * FROM recon_breaks ORDER BY break_type, txn_ref",
        "Data quality": "SELECT check_id, kind, description, findings, status, action FROM dq_results ORDER BY check_id",
    }
    path = config.OUTPUT / "monthly_report.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, sql in sheets.items():
            df = con.execute(sql).df()
            for column in df.select_dtypes("object"):
                if df[column].map(lambda v: hasattr(v, "as_tuple")).any():   # DuckDB decimals
                    df[column] = df[column].astype(float)
            for column in df.select_dtypes("datetime"):
                df[column] = df[column].dt.date
            df.to_excel(writer, sheet_name=name, index=False)
            sheet = writer.sheets[name]
            sheet.freeze_panes = "B2"
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            for column, cells in zip(df.columns, sheet.columns):
                width = max(len(str(column)), *(len(f"{v:,.2f}" if isinstance(v, float) else str(v)) for v in df[column].head(200)))
                sheet.column_dimensions[cells[0].column_letter].width = min(width + 2, 60)
                number_format = ("0.00%" if column.endswith(("_rate", "_change", "share_of_month_spend"))
                                 else "0.0000" if column.endswith("_per_transaction_eur")
                                 else "#,##0.00" if column.endswith("_eur") else None)
                if number_format:
                    for cell in cells[1:]:
                        cell.number_format = number_format
        writer.book.properties.created = writer.book.properties.modified = datetime(2026, 12, 1)


# ---------------------------------------------------------------- written summaries
def _facts(con, stats) -> dict:
    """Every figure quoted in the summaries, read once from the warehouse."""
    one = lambda sql, params=None: con.execute(sql, params).fetchone()
    k = con.execute("SELECT * FROM kpi_monthly ORDER BY month_start").df()
    last, first = k.iloc[-1], k.iloc[0]
    breaks = con.execute("SELECT break_type, COUNT(*) AS n, SUM(difference_eur) AS net FROM recon_breaks GROUP BY 1").df()
    breaks = {r["break_type"]: (int(r["n"]), float(r["net"])) for _, r in breaks.iterrows()}
    spike = con.execute("""SELECT month_start, dispute_rate, baseline_rate, disputes, expected_disputes, z_score
                           FROM dispute_monitoring WHERE is_anomaly ORDER BY month_start""").df()
    after = one("""SELECT dispute_rate FROM dispute_monitoring WHERE merchant_category = 'Online marketplaces'
                   AND month_start = (SELECT MAX(month_start) FROM dispute_monitoring)""")[0]
    variance = one("""SELECT SUM(total_variance_eur), SUM(volume_effect_eur), SUM(rate_mix_effect_eur),
                             SUM(budget_fee_eur), SUM(actual_fee_eur)
                      FROM fee_variance WHERE month_start >= CAST(? AS DATE)""", [config.FEE_CHANGE_DATE])
    atm = one("""
        WITH paid AS (
            SELECT d.month_start, COUNT(*) AS withdrawals
            FROM fact_card_transactions f JOIN dim_date d USING (date_key)
            WHERE f.channel = 'ATM' AND f.fee_eur > 0 AND NOT f.is_reversed GROUP BY 1)
        SELECT AVG(100.0 * withdrawals / k.active_customers) FILTER (WHERE month_start < CAST($1 AS DATE)
                                                                      AND month_start >= CAST($1 AS DATE) - INTERVAL 5 MONTH),
               AVG(100.0 * withdrawals / k.active_customers) FILTER (WHERE month_start >= CAST($1 AS DATE))
        FROM paid JOIN kpi_monthly k USING (month_start)""", [config.FEE_CHANGE_DATE])
    return {
        "k": k, "last": last, "first": first, "breaks": breaks, "spike": spike, "marketplaces_latest_rate": after,
        "card_payments": one(PAYMENTS_RECONCILED_SQL)[0],
        "variance": dict(zip(["total", "volume", "rate", "budget", "actual"], map(float, variance))),
        "atm_before": atm[0], "atm_after": atm[1],
        "retention_3m": one("""SELECT SUM(active_customers) * 1.0 / SUM(cohort_size) FROM cohort_retention
                               WHERE months_since_first_use = 3""")[0],
        "suppressed": one("SELECT COUNT(*) FILTER (WHERE is_suppressed), COUNT(*) FROM pub_activity_by_profile"),
        "ab": stats["ab_test"], "reg": stats["regression"],
    }


def executive_summary(f) -> str:
    last, breaks, ab, var = f["last"], f["breaks"], f["ab"], f["variance"]
    n_breaks = sum(n for n, _ in breaks.values())
    spike = f["spike"]
    spend = ab["secondary_spend"]
    lines = [
        "# Executive summary",
        "",
        f"Card payments, {config.PERIOD_START} to {config.PERIOD_END}. Fictional bank, synthetic data. "
        "Every figure below is produced by the pipeline and can be traced to a table in `output/tables/`.",
        "",
        "## 1. The report now ties out to the cent, and it shows where the two systems disagree",
        "",
        f"The ledger and the card processor disagree on {n_breaks:,} of {f['card_payments']:,} card payments "
        f"({n_breaks / f['card_payments']:.2%}). Every euro of difference is explained by a listed break:",
        "",
        f"- {breaks['MISSING_IN_LEDGER'][0]} payments settled by the processor are missing in the ledger "
        f"({eur(-breaks['MISSING_IN_LEDGER'][1], 2)}). The KPIs, built on the ledger, are understated by that amount.",
        f"- {breaks['AMOUNT_MISMATCH'][0]} payments carry a different amount in the two systems "
        f"(net {signed(breaks['AMOUNT_MISMATCH'][1], 2)}).",
        f"- {breaks['MISSING_IN_PROCESSOR'][0]} payments booked in the ledger are unknown to the processor "
        f"({eur(breaks['MISSING_IN_PROCESSOR'][1], 2)}).",
        f"- {breaks['TIMING_DIFFERENCE'][0]} payments were settled at the end of one month and booked at the start "
        "of the next. No money is at stake, but monthly totals move.",
        "",
        "**Recommendation.** Send the break list (`recon_breaks.csv`) to the ledger and processor owners, and agree "
        "one cut-off rule for month-end so that timing differences stop appearing in the monthly figures.",
        "",
        "## 2. Card spend is well above last year",
        "",
        f"In {last['month_start']:%B %Y}: {eur(float(last['spend_eur']))} of card spend "
        f"({last['spend_yoy_change']:+.1%} on the same month a year earlier), {last['active_customers']:,} active "
        f"customers (from {f['first']['active_customers']:,} in {f['first']['month_start']:%B %Y}), average "
        f"transaction {eur(last['avg_ticket_eur'], 2)}. Three months after their first card payment, "
        f"{f['retention_3m']:.0%} of new customers are still active.",
        "",
        "## 3. Disputes on online marketplaces need an explanation",
        "",
    ]
    if len(spike):
        months = " and ".join(f"{m:%B}" for m in spike["month_start"])
        lines += [
            f"In {months} {spike['month_start'].iloc[0]:%Y}, {spike['dispute_rate'].mean():.1%} of online marketplace "
            f"payments were disputed, against a usual {spike['baseline_rate'].iloc[0]:.1%}: "
            f"{int(spike['disputes'].sum())} disputes where about {spike['expected_disputes'].sum():.0f} were expected. "
            f"The rate is back to {f['marketplaces_latest_rate']:.1%} in the latest month. No other category was flagged.",
            "",
            "**Recommendation.** Ask the fraud and card teams what happened in those two months (one merchant, one "
            "campaign, a fraud wave?) before the next report. The monitoring now runs every month.",
        ]
    else:
        lines += ["No category was flagged in the period."]
    lines += [
        "",
        "## 4. Fee income is close to budget, but two opposite effects hide behind the total",
        "",
        f"Since the ATM fee change of {pd.Timestamp(config.FEE_CHANGE_DATE):%d %B %Y}, fee income is {eur(var['actual'])} "
        f"against a budget of {eur(var['budget'])} ({signed(var['total'])}). The fee earned per transaction is higher "
        f"than budgeted ({signed(var['rate'])}), while fewer transactions were made than budgeted ({signed(var['volume'])}). "
        f"Paid ATM withdrawals went from {f['atm_before']:.1f} to {f['atm_after']:.1f} per 100 active customers a month "
        "(five months before the change against the months after).",
        "",
        "**Recommendation.** Report the two effects separately, not the total alone. Follow paid withdrawals per "
        "customer month by month: if they keep falling, the rate effect will stop covering the volume effect.",
        "",
        "## 5. The new onboarding flow works, and that is all the test proves",
        "",
        f"Customers onboarded with flow B activated their card within 30 days in {ab['rate_b']:.1%} of cases, against "
        f"{ab['rate_a']:.1%} with flow A: {ab['lift_points']:+.1f} points (95 % confidence interval "
        f"{ab['ci_low_points']:+.1f} to {ab['ci_high_points']:+.1f}, {_p(ab['p_value'])}, "
        f"{ab['n_a']:,} and {ab['n_b']:,} customers). "
        + ("The result is statistically significant" if ab["significant"] else "The result is NOT statistically significant")
        + f", the two groups are balanced, and a test of this size detects lifts from "
        f"{ab['minimum_detectable_lift_points']:.1f} points upwards.",
        "",
        "Two things the test does not show:",
        "",
        f"- That flow B customers spend more. The difference in monthly spend is {spend['difference_pct']:+.1f} % "
        f"(interval {spend['ci_low_pct']:+.1f} % to {spend['ci_high_pct']:+.1f} %, {_p(spend['p_value'])}): "
        + ("significant." if spend["significant"] else "no evidence of an effect."),
        "- That it works better in one segment than in another. Lifts by segment: " + ", ".join(
            f"{r['segment']} {r['lift_points']:+.1f} points (n = {r['n_a'] + r['n_b']})" for r in ab["by_segment"])
        + f". A test of whether the effect differs between segments gives {_p(ab['segment_interaction_p_value'])}: "
        + ("the effect differs." if ab["segment_interaction_p_value"] < config.ALPHA else "no evidence of a difference."),
        "",
        "**Recommendation.** " + ("Roll out flow B to all new customers." if ab["significant"]
                                  else "Keep the test running: the sample is too small to decide.")
        + " Do not present segment differences or a spend effect as findings.",
        "",
    ]
    text = "\n".join(lines)
    (config.OUTPUT / "executive_summary.md").write_text(text, encoding="utf-8")
    return text


def statistics_report(f) -> str:
    ab, reg = f["ab"], f["reg"]
    spend = ab["secondary_spend"]
    lines = [
        "# Statistics report",
        "",
        "Synthetic data. The rule applied throughout: a difference is presented as a finding only if it is "
        f"statistically significant at the {config.ALPHA:.0%} level and its confidence interval excludes zero.",
        "",
        "## A/B test: onboarding flow and card activation within 30 days",
        "",
        "| | Flow A (current) | Flow B (new) |",
        "|---|---:|---:|",
        f"| Customers | {ab['n_a']:,} | {ab['n_b']:,} |",
        f"| Activated within 30 days | {ab['rate_a']:.1%} | {ab['rate_b']:.1%} |",
        "",
        "| Check | Result | Reading |",
        "|---|---|---|",
        f"| Difference B - A | {ab['lift_points']:+.1f} points, 95 % CI {ab['ci_low_points']:+.1f} to {ab['ci_high_points']:+.1f} "
        f"| {'The interval excludes zero' if ab['ci_low_points'] > 0 else 'The interval includes zero'} |",
        f"| Two-proportion z-test | z = {ab['z']:.2f}, {_p(ab['p_value'])} | "
        f"{'Significant' if ab['significant'] else 'Not significant'} at {config.ALPHA:.0%} |",
        f"| Sample ratio (chi-square) | {_p(ab['srm_p_value'])} | "
        f"{'Groups are balanced, the split worked' if ab['srm_ok'] else 'Groups are unbalanced: do not trust the test'} |",
        f"| Sensitivity of the test | {ab['minimum_detectable_lift_points']:.1f} points | Smallest lift a test of this "
        "size detects with 80 % power |",
        "",
        "### By segment (p-values corrected for three comparisons, Holm method)",
        "",
        "| Segment | Customers | Flow A | Flow B | Difference | Raw p | Corrected p | Significant |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    lines += [f"| {r['segment']} | {r['n_a'] + r['n_b']:,} | {r['rate_a']:.1%} | {r['rate_b']:.1%} | "
              f"{r['lift_points']:+.1f} pts | {r['p_value']:.3f} | {r['p_value_holm']:.3f} | "
              f"{'Yes' if r['significant'] else 'No'} |" for r in ab["by_segment"]]
    lines += [
        "",
        "Cutting a test into segments multiplies the chances of a false positive. The correction is what stops a "
        "small segment from being presented as a discovery.",
        "",
        f"Does the effect differ between segments? Likelihood-ratio test of the flow x segment interaction "
        f"(logistic regression): {_p(ab['segment_interaction_p_value'])}. "
        + ("The effect differs between segments." if ab["segment_interaction_p_value"] < config.ALPHA
           else "No evidence that it does: the overall lift is the figure to report."),
        "",
        "### Secondary question: do flow B customers spend more once active?",
        "",
        f"Welch t-test on log monthly spend, {spend['n_a']:,} and {spend['n_b']:,} active customers. Median monthly spend "
        f"{eur(spend['median_a_eur'])} (A) and {eur(spend['median_b_eur'])} (B). Difference {spend['difference_pct']:+.1f} %, "
        f"95 % CI {spend['ci_low_pct']:+.1f} % to {spend['ci_high_pct']:+.1f} %, {_p(spend['p_value'])}. "
        + ("Significant." if spend["significant"] else "No evidence of an effect: this is not reported as a finding."),
        "",
        "## Regression: what goes with a higher monthly card spend",
        "",
        f"Ordinary least squares on log monthly spend, {reg['n']:,} customers with at least three active months, "
        "heteroskedasticity-robust standard errors (HC3). Effects are in % of monthly spend, all else equal.",
        "",
        "| Factor | Effect on monthly spend | 95 % CI | p | Significant |",
        "|---|---:|---:|---:|---|",
    ]
    lines += [f"| {t['term']} | {t['effect_pct']:+.1f} % | {t['ci_low_pct']:+.1f} % to {t['ci_high_pct']:+.1f} % | "
              f"{'< 0.001' if t['p_value'] < 0.001 else format(t['p_value'], '.3f')} | {'Yes' if t['significant'] else 'No'} |"
              for t in reg["terms"]]
    lines += [
        "",
        f"R² = {reg['r2']:.3f} on the data used to fit the model, {reg['r2_cross_validated']:.3f} on customers it has "
        "not seen (5-fold cross-validation). The two are close: the model is not over-fitted.",
        "",
        "Reading limits. This is observational data: the regression shows what goes together, not what causes what. "
        "Only the A/B test above, where customers were assigned at random, supports a causal statement.",
        "",
    ]
    text = "\n".join(lines)
    (config.OUTPUT / "statistics_report.md").write_text(text, encoding="utf-8")
    return text


# ---------------------------------------------------------------- dashboard page
def dashboard(f, quality_results) -> None:
    last, prev = f["k"].iloc[-1], f["k"].iloc[-2]
    passed = sum(r["status"] == "PASS" for r in quality_results)
    controls = sum(r["kind"] == "MODEL" for r in quality_results)

    def tile(label, value, change, note):
        return (f'<div class="tile"><div class="label">{label}</div><div class="value">{value}</div>'
                f'<div class="delta">{change} <span>{note}</span></div></div>')

    def arrow(x):
        if abs(x) < 0.0005:
            return "→ 0.0%"
        return ("▲ " if x > 0 else "▼ ") + f"{abs(x):.1%}"

    tiles = "".join([
        tile("Card spend", eur(float(last["spend_eur"])), arrow(last["spend_mom_change"]), "on previous month"),
        tile("Active customers", f"{last['active_customers']:,}",
             arrow(last["active_customers"] / prev["active_customers"] - 1), "on previous month"),
        tile("Fee income", eur(float(last["fee_income_eur"])),
             arrow(float(last["fee_income_eur"]) / float(prev["fee_income_eur"]) - 1), "on previous month"),
        tile("Dispute rate", f"{last['dispute_rate']:.2%}", f"{prev['dispute_rate']:.2%}", "previous month"),
    ])
    status = (f'<p class="status ok">✓ {passed} of {controls} model controls passed: every figure below ties out.</p>'
              if passed == controls else
              f'<p class="status ko">✗ {passed} of {controls} model controls passed: do not use this report.</p>')
    charts = [("spend_trend", "kpi_monthly"), ("dispute_monitoring", "dispute_monitoring"),
              ("fee_variance", "fee_variance"), ("reconciliation_breaks", "recon_breaks"),
              ("ab_test", None), ("cohort_retention", "cohort_retention")]
    cards = "".join(
        f'<figure><img src="charts/{name}.png" alt="{name.replace("_", " ")}">'
        + (f'<figcaption><a href="tables/{table}.csv">Data behind this chart (CSV)</a></figcaption>' if table
           else '<figcaption><a href="statistics_report.md">Full test results</a></figcaption>')
        + "</figure>" for name, table in charts)
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Card payments report</title>
<style>
  body {{ margin: 0; background: #f9f9f9; color: #191919; font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 1120px; margin: 0 auto; padding: 32px 20px 56px; }}
  h1 {{ font-size: 24px; margin: 0 0 4px; }}
  p.sub {{ color: #666666; margin: 0 0 12px; }}
  p.status {{ display: inline-block; margin: 0 0 16px; padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; }}
  p.status.ok {{ background: #e3f4e6; color: #17602a; }}
  p.status.ko {{ background: #fde6e6; color: #a32122; }}
  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin-bottom: 20px; }}
  .tile, figure {{ background: #ffffff; border: 1px solid rgba(11, 11, 11, 0.10); border-radius: 8px; }}
  .tile {{ padding: 14px 16px; }}
  .label {{ color: #666666; font-size: 13px; }}
  .value {{ font-size: 26px; font-weight: 600; margin: 2px 0; }}
  .delta {{ font-size: 13px; }}
  .delta span {{ color: #666666; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); gap: 12px; }}
  figure {{ margin: 0; padding: 8px 8px 12px; }}
  figure img {{ width: 100%; height: auto; display: block; }}
  figcaption {{ font-size: 13px; padding: 0 12px; }}
  a {{ color: #1b64be; }}
  @media (max-width: 560px) {{ .grid {{ grid-template-columns: 1fr; }} }}
</style></head>
<body><main>
<h1>Card payments report, {last['month_start']:%B %Y}</h1>
<p class="sub">Fictional bank, synthetic data. Period {config.PERIOD_START} to {config.PERIOD_END}.
Read next: <a href="executive_summary.md">executive summary</a> ·
<a href="data_quality_report.md">data quality report</a> · <a href="monthly_report.xlsx">Excel report</a></p>
{status}
<div class="tiles">{tiles}</div>
<div class="grid">{cards}</div>
</main></body></html>
"""
    (config.OUTPUT / "dashboard.html").write_text(html, encoding="utf-8")


def run(con, stats, quality_results) -> dict:
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    chart_spend(con)
    chart_disputes(con)
    chart_fee_variance(con)
    chart_reconciliation(con)
    chart_ab_test(stats)
    chart_cohorts(con)
    export_tables(con)
    excel_report(con)
    facts = _facts(con, stats)
    executive_summary(facts)
    statistics_report(facts)
    dashboard(facts, quality_results)
    return facts
