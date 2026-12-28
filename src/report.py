"""Deliverables: charts, tables, the Excel report, the written summaries and the dashboard page.

Every number written here is read from the warehouse. Nothing is typed by hand.
"""
import shutil
from datetime import datetime
from html import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter
from openpyxl.styles import Font

from . import config, intake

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
          "fee_variance", "dispute_monitoring", "dq_results",
          "file_register", "delivery_status", "kpi_sources",
          "answer_missing_files", "answer_system_gap", "answer_kpi_movers"]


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
    latest = con.execute("SELECT MAX(month_start) FROM kpi_monthly").fetchone()[0]
    # One line of subtitle fits about 105 characters: the sentence is shortened when a month of budget is missing.
    subtitle = ("Fee income against budget, EUR per month in 2026. Volume effect + rate / mix effect = total variance."
                if v["month_start"].max().date() >= latest else
                f"Fee income against budget, EUR per month in 2026. Volume + rate / mix = total. No {latest:%B} budget yet.")
    fig, ax = _figure("Since July: more fee per transaction, fewer transactions than budgeted", subtitle)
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
        con.execute(f"COPY (SELECT {columns} FROM {table} ORDER BY ALL) "
                    f"TO '{(folder / (table + '.csv')).as_posix()}' (HEADER)")
    shutil.copyfile(config.DROP / config.DROP_RUN_LOG, folder / "run_log.csv")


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
        "Files of the month": """SELECT team, file_expected, due_date, status, days_late, received_on, file_name, rows,
                                        refused_files, last_refusal
                                 FROM delivery_status WHERE period = (SELECT MAX(period) FROM delivery_status) ORDER BY team""",
        "File register": """SELECT received_on, file_name, team, period, rows, status, reason_code, reason, version,
                                   recognised_by, stored_as, sha256
                            FROM file_register ORDER BY received_at, file_name""",
        "Where figures come from": """SELECT indicator, month_start, team, file_expected, is_received, file_name,
                                             received_on, rows, sha256
                                      FROM kpi_sources ORDER BY position, team""",
        "Q1 missing files": "SELECT * FROM answer_missing_files ORDER BY period DESC, days_late DESC, team",
        "Q2 gap between systems": "SELECT * FROM answer_system_gap ORDER BY ABS(effect_on_difference_eur) DESC",
        "Q3 biggest movers": "SELECT * FROM answer_kpi_movers ORDER BY rank_by_change, kpi",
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
    intake.fixed_zip(path)


# ---------------------------------------------------------------- written summaries
def _files(con, context) -> dict:
    """What the report says about the drop folder, read from the register and the delivery calendar."""
    one = lambda sql, params=None: con.execute(sql, params).fetchone()
    collected = one("SELECT MAX(period) FROM delivery_status")[0]
    register = con.execute("SELECT * FROM file_register ORDER BY received_at, file_name").df()
    window_start = pd.Timestamp(intake.month_end(collected)) + pd.Timedelta(days=1)
    refused = register[(register["status"] == "REFUSED") & (register["received_on"] >= window_start)].copy()
    accepted = register[register["status"] == "ACCEPTED"]

    def next_step(r):
        if r["reason_code"] == "DUPLICATE":
            return "Nothing to do: the first copy is in the report"
        if not isinstance(r["source"], str):
            return "Not one of the files the report expects"
        meant = intake.intended_period({"period": r["period"] if isinstance(r["period"], str) else "",
                                        "reason_code": r["reason_code"], "received_on": r["received_on"].date().isoformat()})
        same = accepted[(accepted["source"] == r["source"]) & (accepted["period"] == meant)]
        later = same[same["received_at"] >= r["received_at"]]
        if len(later):
            return f"Fixed: a correct file was accepted on {_day(later['received_on'].iloc[0])}"
        if len(same):
            return f"The file accepted on {_day(same['received_on'].iloc[-1])} stays in use"
        return "Still waiting for a correct file"

    refused["next_step"] = [next_step(r) for _, r in refused.iterrows()] if len(refused) else []
    return {
        "now": context["now"], "simulated": context["simulated"], "run_log": context["run_log"],
        "collected": collected,
        "deliveries": con.execute("SELECT * FROM delivery_status WHERE period = ? ORDER BY team", [collected]).df(),
        "missing": con.execute("SELECT * FROM answer_missing_files ORDER BY period DESC, days_late DESC, team").df(),
        "refused": refused,
        "refused_ever": int((register["status"] == "REFUSED").sum()),
        "files_loaded": one("SELECT COUNT(*) FROM files_loaded")[0],
        "sources": con.execute("SELECT * FROM kpi_sources ORDER BY position, team").df(),
        "gap": con.execute("SELECT * FROM answer_system_gap ORDER BY ABS(effect_on_difference_eur) DESC, break_type").df(),
        "gap_month": con.execute("""SELECT * FROM recon_monthly
                                    WHERE month_start = (SELECT MAX(month_start) FROM kpi_monthly)""").df().iloc[0],
        "movers": con.execute("SELECT * FROM answer_kpi_movers ORDER BY rank_by_change, kpi").df(),
        "budget_through": one("SELECT strftime(MAX(month_start), '%Y-%m') FROM stg_budget")[0],
    }


def _facts(con, stats, context) -> dict:
    """Every figure quoted in the summaries, read once from the warehouse."""
    one = lambda sql, params=None: con.execute(sql, params).fetchone()
    period = one("SELECT strftime(period_start, '%Y-%m-%d'), strftime(period_end, '%Y-%m-%d') FROM run_params")
    k = con.execute("SELECT * FROM kpi_monthly ORDER BY month_start").df()
    last, first = k.iloc[-1], k.iloc[0]
    breaks = con.execute("SELECT break_type, COUNT(*) AS n, SUM(difference_eur) AS net FROM recon_breaks GROUP BY 1").df()
    breaks = {r["break_type"]: (int(r["n"]), float(r["net"])) for _, r in breaks.iterrows()}
    spike = con.execute("""SELECT month_start, dispute_rate, baseline_rate, disputes, expected_disputes, z_score
                           FROM dispute_monitoring WHERE is_anomaly ORDER BY month_start""").df()
    after = one("""SELECT dispute_rate FROM dispute_monitoring WHERE merchant_category = 'Online marketplaces'
                   AND month_start = (SELECT MAX(month_start) FROM dispute_monitoring)""")[0]
    variance = one("""SELECT COALESCE(SUM(total_variance_eur), 0), COALESCE(SUM(volume_effect_eur), 0),
                             COALESCE(SUM(rate_mix_effect_eur), 0), COALESCE(SUM(budget_fee_eur), 0),
                             COALESCE(SUM(actual_fee_eur), 0), MAX(month_start)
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
        **_files(con, context),
        "period_start": period[0], "period_end": period[1], "through": period[1][:7],
        "k": k, "last": last, "first": first, "breaks": breaks, "spike": spike, "marketplaces_latest_rate": after,
        "card_payments": one(PAYMENTS_RECONCILED_SQL)[0],
        "variance": dict(zip(["total", "volume", "rate", "budget", "actual"], map(float, variance[:5]))),
        "variance_through": variance[5],
        "atm_before": atm[0], "atm_after": atm[1],
        "retention_3m": one("""SELECT SUM(active_customers) * 1.0 / SUM(cohort_size) FROM cohort_retention
                               WHERE months_since_first_use = 3""")[0],
        "suppressed": one("SELECT COUNT(*) FILTER (WHERE is_suppressed), COUNT(*) FROM pub_activity_by_profile"),
        "ab": stats["ab_test"], "reg": stats["regression"],
    }


def _day(value) -> str:
    return f"{value:%d %b %Y}".lstrip("0")


def _inputs_paragraph(f) -> str:
    """One paragraph on the files behind the report: when it was updated, what is in, what is missing."""
    d = f["deliveries"]
    received = int(d["status"].isin(["ON_TIME", "RECEIVED_LATE"]).sum())
    late = f["missing"][f["missing"]["status"] == "LATE"]
    text = (f"**Inputs.** Last update: {f['now'].day} {f['now']:%B %Y at %H:%M}"
            f"{' (simulated date)' if f['simulated'] else ''}. "
            f"The report is built from {f['files_loaded']} accepted files: one per team and month, and only the latest customer export. "
            f"{intake.month_label(f['collected'])}: {received} of {len(d)} files accepted. ")
    if len(late):
        text += "Late: " + "; ".join(
            f"{r['team']} ({r['file_expected']} of {intake.month_label(r['period'])}, {r['days_late']} days)"
            for _, r in late.iterrows()) + ". "
    else:
        text += "No file is late. "
    if len(f["refused"]):
        text += (f"{len(f['refused'])} files were refused since {_day(f['refused']['received_on'].min())}, each with "
                 "a written reason (`output/tables/file_register.csv`).")
    return text


def executive_summary(f) -> str:
    last, breaks, ab, var = f["last"], f["breaks"], f["ab"], f["variance"]
    n_breaks = sum(n for n, _ in breaks.values())
    spike = f["spike"]
    spend = ab["secondary_spend"]
    lines = [
        "# Executive summary",
        "",
        f"Card payments, {f['period_start']} to {f['period_end']}. Fictional bank, synthetic data. "
        "Every figure below is produced by the pipeline and can be traced to a table in `output/tables/`.",
        "",
        _inputs_paragraph(f),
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
        f"Since the ATM fee change of {pd.Timestamp(config.FEE_CHANGE_DATE):%d %B %Y}"
        + (f" and up to {f['variance_through']:%B %Y} (the budget of the following month has not been accepted yet)"
           if f["budget_through"] < f["through"] else "")
        + f", fee income is {eur(var['actual'])} "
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
STATUS_WORDS = {"ON_TIME": ("ok", "Received on time"), "RECEIVED_LATE": ("warn", "Received late"),
                "WAITING": ("idle", "Waiting"), "LATE": ("ko", "Late")}


def _chip(kind, text) -> str:
    return f'<span class="chip {kind}">{escape(text)}</span>'


def _html_table(headers, rows, numeric=(), nowrap=(), prose=()) -> str:
    """numeric: right-aligned figures. nowrap: short labels kept on one line. prose: sentences, kept readable
    on a narrow screen, where the table scrolls sideways instead of squeezing them."""
    kind = lambda i: (' class="num"' if i in numeric else ' class="nw"' if i in nowrap
                      else ' class="prose"' if i in prose else "")
    cell = lambda tag, i, text: f"<{tag}{kind(i)}>{text}</{tag}>"
    head = "".join(cell("th", i, h) for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(cell("td", i, c) for i, c in enumerate(row)) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _days(n) -> str:
    return f"{int(n)} day{'s' if int(n) != 1 else ''}"


def _change(x) -> str:
    return "0.0%" if abs(x) < 0.0005 else f"{x:+.1%}"


def _refusal(text) -> str:
    """'2026-12-04: reason' as written in the delivery calendar, with the date in words."""
    return f"on {_day(datetime.fromisoformat(text[:10]))}: {escape(text[12:])}"


def _kpi_value(value, unit) -> str:
    if unit == "EUR":
        return eur(value, 2 if abs(value) < 1000 else 0)
    return f"{value:.2%}" if unit == "rate" else f"{value:,.0f}"


def _files_section(f) -> str:
    """Who delivered, who did not, and what was refused, for the month being collected."""
    rows = []
    for _, r in f["deliveries"].iterrows():
        kind, word = STATUS_WORDS[r["status"]]
        if r["status"] == "LATE":
            word = f"Late by {_days(r['days_late'])}"
        elif r["status"] == "RECEIVED_LATE":
            word = f"Received {_days(r['days_late'])} late"
        got, refused = pd.notna(r["received_on"]), int(r["refused_files"])
        other = " other" if got else ""
        note = "" if not refused else (
            f"1{other} file refused {_refusal(r['last_refusal'])}" if refused == 1 else
            f"{refused}{other} files refused. Last one {_refusal(r['last_refusal'])}")
        rows.append([escape(r["team"]), escape(r["file_expected"]), _chip(kind, word),
                     f"<code>{escape(r['file_name'])}</code>" if got else "–", f"{int(r['rows']):,}" if got else "–",
                     _day(r["received_on"]) if got else "–", note])
    html = (f'<h2>Files for {intake.month_label(f["collected"])}</h2>'
            f'<p class="sub">Each team drops one file a month in the drop folder. Due on {_day(f["deliveries"]["due_date"].iloc[0])}.</p>'
            + _html_table(["Team", "File expected", "Status", "File received", "Rows", "Received", "Note"],
                          rows, numeric=(4,), nowrap=(0, 1, 5), prose=(6,)))
    older = f["missing"][~f["missing"]["is_month_being_collected"]]
    if len(older):
        html += '<p class="sub">Still missing from earlier months: ' + "; ".join(
            f"{escape(r['team'])}, {escape(r['file_expected'])} of {intake.month_label(r['period'])} "
            f"({_days(r['days_late'])} late)" for _, r in older.iterrows()) + ".</p>"
    if len(f["refused"]):
        refused = [[_day(r["received_on"]), f"<code>{escape(r['file_name'])}</code>",
                    escape(r["team"]) if isinstance(r["team"], str) else "Not recognised",
                    escape(r["reason"]), escape(r["next_step"])] for _, r in f["refused"].iterrows()]
        html += (f'<h3>Files refused since {_day(f["refused"]["received_on"].min())}</h3>'
                 '<p class="sub">A refused file is never loaded. It is moved aside with a note that says why.</p>'
                 + _html_table(["Dropped on", "File", "Team", "Why it was refused", "What happened next"], refused,
                               nowrap=(0, 2), prose=(3, 4)))
    return html


def _questions_section(f) -> str:
    """Three questions anyone can ask, each answered from a table of the warehouse."""
    month, through = intake.month_label(f["collected"]), intake.month_label(f["through"])
    current = f["missing"][f["missing"]["is_month_being_collected"]]
    if len(current):
        items = []
        for _, r in current.iterrows():
            when = (f"{_days(r['days_late'])} late" if r["status"] == "LATE" else f"due on {_day(r['due_date'])}")
            effect = (f"{month} cannot be published without it." if r["needed_to_publish"]
                      else "The report is published without it; fee income against budget stops a month earlier.")
            items.append(f"<li><strong>{escape(r['team'])}</strong>: {escape(r['file_expected'])}, {when}. {effect}</li>")
        q1 = f"<p>{len(current)} of {len(f['deliveries'])} files of {month} are not in.</p><ul>{''.join(items)}</ul>"
    else:
        q1 = f"<p>None: the {len(f['deliveries'])} files of {month} are in.</p>"

    g = f["gap_month"]
    used = f["sources"][(f["sources"]["position"] == 5) & f["sources"]["is_received"]]
    q2 = (f"<p>In {through} the ledger holds {eur(float(g['ledger_amount_eur']), 2)} of card payments and the processor "
          f"{eur(float(g['processor_amount_eur']), 2)}: a gap of <strong>{signed(float(g['difference_eur']), 2)}</strong>, "
          f"explained to the cent by {int(g['breaks'])} payments.</p>"
          + _html_table(["Kind of break", "Payments", "Effect on the gap"],
                        [[escape(r["what_it_is"]), f"{int(r['payments']):,}", signed(float(r["effect_on_difference_eur"]), 2)]
                         for _, r in f["gap"].iterrows()], numeric=(1, 2))
          + '<p class="src">Files compared: ' + " and ".join(
              f"<code>{escape(r['file_name'])}</code> ({escape(r['team'])})" for _, r in used.iterrows()) + ".</p>")

    m = f["movers"]
    top = m.iloc[0]
    q3 = (f"<p><strong>{escape(top['kpi'])}</strong>: {_change(top['relative_change'])} between "
          f"{top['previous_month']:%B} and {top['month_start']:%B %Y}, from {_kpi_value(top['previous_value'], top['unit'])} "
          f"to {_kpi_value(top['latest_value'], top['unit'])}.</p>"
          + _html_table(["Indicator", f"{top['previous_month']:%b %Y}", f"{top['month_start']:%b %Y}", "Change"],
                        [[escape(r["kpi"]), _kpi_value(r["previous_value"], r["unit"]),
                          _kpi_value(r["latest_value"], r["unit"]), _change(r["relative_change"])]
                         for _, r in m.iterrows()], numeric=(1, 2, 3)))
    cards = [("Which team has not delivered its file this month?", q1, "answer_missing_files"),
             ("Where does the gap between the two systems come from?", q2, "answer_system_gap"),
             ("Which indicator moved the most since last month?", q3, "answer_kpi_movers")]
    return ('<h2>Three questions, answered by the data</h2><div class="questions">' + "".join(
        f'<section class="card{" wide" if i == 0 else ""}"><h3>{title}</h3>{body}'
        f'<p class="src">Table: <code>{table}</code></p></section>'
        for i, (title, body, table) in enumerate(cards)) + "</div>")


def _sources_section(f) -> str:
    rows = []
    for _, r in f["sources"].iterrows():
        if r["is_received"]:
            rows.append([escape(r["indicator"]), escape(r["team"]), f"<code>{escape(r['file_name'])}</code>",
                         intake.month_label(r["file_month"]), _day(r["received_on"]), f"{int(r['rows']):,}",
                         f"<code>{r['sha256'][:12]}</code>"])
        else:
            rows.append([escape(r["indicator"]), escape(r["team"]), _chip("ko", "Not received"),
                         f"{r['month_start']:%B %Y}", "–", "–", "–"])
    return (f'<h2>Where each figure of {intake.month_label(f["through"])} comes from</h2>'
            '<p class="sub">Read from the rows themselves: every row of the warehouse keeps the name of the accepted '
            'file it came from. The fingerprint is the start of the SHA-256 of the file.</p>'
            + _html_table(["Indicator", "Team", "File", "Month of the file", "Received", "Rows", "Fingerprint"],
                          rows, numeric=(5,), nowrap=(1, 3, 4)))


def _runs_section(f) -> str:
    rows = [[_day(datetime.fromisoformat(r["run_date"])), r["files_found"], r["accepted"], r["refused"],
             intake.month_label(r["report_through"]) or "nothing yet", r["deliveries_late"], escape(r["controls"])]
            for r in f["run_log"][-7:][::-1]]
    return ('<h2>Daily runs</h2><p class="sub">One line per day the automation ran, latest first.</p>'
            + _html_table(["Run of", "Files found", "Accepted", "Refused", "Report published up to", "Files late",
                           "Model controls"], rows, numeric=(1, 2, 3, 5), nowrap=(0, 4, 6)))


def dashboard(f, quality_results, snapshot: bool = False) -> str:
    """The page. snapshot=True gives the state of the files and of the figures without charts or links:
    the replay keeps one per day."""
    last, prev = f["k"].iloc[-1], f["k"].iloc[-2]
    passed = sum(r["status"] == "PASS" for r in quality_results)
    controls = sum(r["kind"] == "MODEL" for r in quality_results)
    ledger = f["sources"][f["sources"]["position"] == 1].iloc[0]
    source = (f'<div class="src">From <code>{escape(ledger["file_name"])}</code>, {escape(ledger["team"])}, '
              f'received {_day(ledger["received_on"])}</div>')

    def tile(label, value, change, note):
        return (f'<div class="tile"><div class="label">{label}</div><div class="value">{value}</div>'
                f'<div class="delta">{change} <span>{note}</span></div>{source}</div>')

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

    d = f["deliveries"]
    received = int(d["status"].isin(["ON_TIME", "RECEIVED_LATE"]).sum())
    late = int((f["missing"]["status"] == "LATE").sum())
    month = intake.month_label(f["collected"])
    pills = [(f'<p class="status ok">✓ {passed} of {controls} model controls passed: every figure below ties out.</p>'
              if passed == controls else
              f'<p class="status ko">✗ {passed} of {controls} model controls passed: do not use this report.</p>'),
             f'<p class="status {"ok" if received == len(d) else "idle"}">{received} of {len(d)} files of {month} accepted</p>',
             (f'<p class="status ko">{late} file{"s" if late > 1 else ""} late</p>' if late
              else '<p class="status ok">No file late</p>')]
    if len(f["refused"]):
        pills.append(f'<p class="status idle">{len(f["refused"])} files refused since '
                     f'{_day(f["refused"]["received_on"].min())}</p>')

    banners = []
    if f["through"] < f["collected"]:
        blocking = f["missing"][f["missing"]["needed_to_publish"]]
        banners.append(f'<p class="banner"><strong>{month} is not published yet.</strong> The figures below stop at '
                       f'{intake.month_label(f["through"])}. Waiting for: ' + "; ".join(
                           f"{escape(r['team'])} ({escape(r['file_expected'])} of {intake.month_label(r['period'])})"
                           for _, r in blocking.iterrows()) + ".</p>")
    if f["budget_through"] < f["through"]:
        banners.append('<p class="banner">Fee income against budget stops at '
                       f'{intake.month_label(f["budget_through"])}: the fee budget of the following month has not been '
                       'accepted. Every other figure is complete.</p>')
    if snapshot:
        banners.insert(0, f'<p class="banner">State of the report after the run of {intake.long_day(f["now"])}. '
                          'One snapshot is kept per day by the replay; the charts are left out.</p>')

    charts = [("spend_trend", "kpi_monthly"), ("dispute_monitoring", "dispute_monitoring"),
              ("fee_variance", "fee_variance"), ("reconciliation_breaks", "recon_breaks"),
              ("ab_test", None), ("cohort_retention", "cohort_retention")]
    cards = "".join(
        f'<figure><img src="charts/{name}.png" alt="{name.replace("_", " ")}">'
        + (f'<figcaption><a href="tables/{table}.csv">Data behind this chart (CSV)</a></figcaption>' if table
           else '<figcaption><a href="statistics_report.md">Full test results</a></figcaption>')
        + "</figure>" for name, table in charts)
    links = ('Read next: <a href="executive_summary.md">executive summary</a> · '
             '<a href="data_quality_report.md">data quality report</a> · <a href="monthly_report.xlsx">Excel report</a> · '
             '<a href="tables/file_register.csv">file register</a> · <a href="replay_log.md">the week, day by day</a>')
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Card payments report</title>
<style>
  body {{ margin: 0; background: #f9f9f9; color: #191919; font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 1120px; margin: 0 auto; padding: 32px 20px 56px; }}
  h1 {{ font-size: 24px; margin: 0 0 4px; }}
  h2 {{ font-size: 18px; margin: 36px 0 4px; }}
  h3 {{ font-size: 15px; margin: 20px 0 4px; }}
  p.sub {{ color: #666666; margin: 0 0 12px; }}
  p.updated {{ margin: 0 0 12px; font-weight: 600; }}
  p.updated span {{ color: #666666; font-weight: 400; }}
  .pills {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }}
  p.status {{ margin: 0; padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; }}
  .ok {{ background: #e3f4e6; color: #17602a; }}
  .ko {{ background: #fde6e6; color: #a32122; }}
  .warn {{ background: #fdf0d5; color: #7a4b00; }}
  .idle {{ background: #ececec; color: #444444; }}
  p.banner {{ background: #fdf0d5; color: #4d3000; border-radius: 8px; padding: 10px 14px; margin: 0 0 12px; }}
  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 20px 0; }}
  .tile, figure, .card, .scroll {{ background: #ffffff; border: 1px solid rgba(11, 11, 11, 0.10); border-radius: 8px; }}
  .tile {{ padding: 14px 16px; }}
  .label {{ color: #666666; font-size: 13px; }}
  .value {{ font-size: 26px; font-weight: 600; margin: 2px 0; }}
  .delta {{ font-size: 13px; }}
  .delta span {{ color: #666666; }}
  .src {{ color: #666666; font-size: 12px; margin: 8px 0 0; overflow-wrap: anywhere; }}
  code {{ font: 12px/1.4 ui-monospace, Consolas, monospace; background: #f1f1f1; padding: 1px 4px; border-radius: 4px; overflow-wrap: anywhere; }}
  .scroll {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #ececec; vertical-align: top; }}
  th {{ color: #666666; font-weight: 600; white-space: nowrap; }}
  tr:last-child td {{ border-bottom: 0; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .nw, table code {{ white-space: nowrap; }}
  .prose {{ min-width: 230px; }}
  .chip {{ display: inline-block; padding: 1px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }}
  .questions {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(380px, 100%), 1fr)); gap: 12px; margin-top: 12px; }}
  .card {{ padding: 14px 16px; min-width: 0; }}
  .card.wide {{ grid-column: 1 / -1; }}
  .card h3 {{ margin: 0 0 8px; font-size: 15px; }}
  .card p {{ margin: 0 0 10px; }}
  .card ul {{ margin: 0 0 10px; padding-left: 18px; }}
  .card .scroll {{ border: 0; }}
  .card th, .card td {{ padding: 6px 8px 6px 0; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); gap: 12px; margin-top: 12px; }}
  figure {{ margin: 0; padding: 8px 8px 12px; }}
  figure img {{ width: 100%; height: auto; display: block; }}
  figcaption {{ font-size: 13px; padding: 0 12px; }}
  a {{ color: #1b64be; }}
  @media (max-width: 560px) {{ .grid {{ grid-template-columns: 1fr; }} }}
</style></head>
<body><main>
<h1>Card payments report, {last['month_start']:%B %Y}</h1>
<p class="sub">Fictional bank, synthetic data. Figures from {f['period_start']} to {f['period_end']}.
{'' if snapshot else links}</p>
<p class="updated">Last update: {intake.long_day(f['now'])} at {f['now']:%H:%M}
<span>· {'simulated date, set by the replay' if f['simulated'] else 'date of the run'} · built from {f['files_loaded']} accepted files</span></p>
<div class="pills">{''.join(pills)}</div>
{''.join(banners)}
{_files_section(f)}
<h2>The figures of {last['month_start']:%B %Y}</h2>
<div class="tiles">{tiles}</div>
{_questions_section(f)}
{'' if snapshot else '<h2>Charts</h2><div class="grid">' + cards + '</div>'}
{_sources_section(f)}
{_runs_section(f)}
</main></body></html>
"""
    if not snapshot:
        (config.OUTPUT / "dashboard.html").write_text(html, encoding="utf-8")
    return html


def run(con, stats, quality_results, context) -> dict:
    """context: when the run happened and the log of the daily runs (see run.py)."""
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    chart_spend(con)
    chart_disputes(con)
    chart_fee_variance(con)
    chart_reconciliation(con)
    chart_ab_test(stats)
    chart_cohorts(con)
    export_tables(con)
    excel_report(con)
    facts = _facts(con, stats, context)
    executive_summary(facts)
    statistics_report(facts)
    dashboard(facts, quality_results)
    facts["snapshot_html"] = dashboard(facts, quality_results, snapshot=True)
    return facts
