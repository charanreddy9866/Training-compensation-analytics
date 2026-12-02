"""One command: load raw data, run data quality checks and SQL metrics, validate the compensation cycle,
and write every output (CSV tables, metrics.json, Excel workbook, participant statements, dashboard)."""
import json
from pathlib import Path
import duckdb
import pandas as pd
from comp_rules import eligible, merit_pct, bonus_amount

ROOT = Path(__file__).parent
RAW, OUT = ROOT / "data" / "raw", ROOT / "output"
TABLES = ["dq_checks", "compliance_by_ship", "compliance_by_department", "overdue_by_ship_course",
          "course_effectiveness", "rationalization", "ticket_summary", "roi_incident_rates", "roi_summary",
          "access_findings"]


def load(con):
    for f in sorted(RAW.glob("*.csv")):
        con.execute(f"CREATE OR REPLACE TABLE {f.stem} AS SELECT * FROM read_csv_auto('{f.as_posix()}', header=true)")
    for f in sorted((ROOT / "sql").glob("*.sql")):
        con.execute(f.read_text())


def reconcile(con):
    raw = con.execute("SELECT COUNT(*) FROM lms_completions").fetchone()[0]
    clean = con.execute("SELECT COUNT(*) FROM completions").fetchone()[0]
    dq = dict(con.execute("SELECT check_name, rows_flagged FROM dq_checks").fetchall())
    removed = dq["Duplicate LMS completion records"] + dq["LMS records with no matching HR employee (orphans)"]
    assert raw - removed == clean, f"Reconciliation failed: {raw} - {removed} != {clean}"
    return {"raw_lms_records": raw, "removed": removed, "clean_lms_records": clean}


def validate_comp(con):
    hris = con.execute("SELECT * FROM hris_employees").df()
    paid = con.execute("SELECT * FROM comp_cycle_payroll").df()
    df = hris.merge(paid, on="employee_id", how="left", validate="one_to_one")
    df["eligible"] = [eligible(r.hire_date, r.status, r.termination_date, r.performance_rating) for r in df.itertuples()]
    df["expected_merit_pct"] = [merit_pct(r.performance_rating, r.base_salary_usd, r.rank_level) if r.eligible else 0.0
                                for r in df.itertuples()]
    df["expected_bonus_usd"] = [bonus_amount(r.base_salary_usd, r.rank_level, r.performance_rating, r.hire_date)
                                if r.eligible else 0.0 for r in df.itertuples()]
    df["finding"] = None
    df.loc[(~df.eligible) & (df.bonus_paid_usd > 0), "finding"] = "Bonus paid to ineligible employee"
    df.loc[df.finding.isna() & ((df.merit_pct_implemented - df.expected_merit_pct).abs() > 1e-9),
           "finding"] = "Implemented merit increase does not match the merit matrix"
    df.loc[df.finding.isna() & ((df.bonus_paid_usd - df.expected_bonus_usd).abs() > 0.01),
           "finding"] = "Bonus calculation error"
    df["bonus_overpaid_usd"] = (df.bonus_paid_usd - df.expected_bonus_usd).clip(lower=0).round(2)
    exceptions = df[df.finding.notna()]
    summary = {
        "employees_in_cycle": int(len(df)),
        "eligible_employees": int(df.eligible.sum()),
        "merit_budget_usd": round(float((df.base_salary_usd * df.expected_merit_pct).sum()), 0),
        "avg_merit_pct_eligible": round(100 * float(df.loc[df.eligible, "expected_merit_pct"].mean()), 2),
        "bonus_pool_usd": round(float(df.expected_bonus_usd.sum()), 0),
        "exceptions": int(len(exceptions)),
        "exceptions_by_type": exceptions.finding.value_counts().to_dict(),
        "overpayment_caught_usd": round(float(exceptions.bonus_overpaid_usd.sum()), 0),
    }
    return df, exceptions, summary


def participant_statements(df, n=3):
    """Employee communications: a plain-language statement per participant (a sample is written to disk)."""
    folder = OUT / "participant_statements"
    folder.mkdir(exist_ok=True)
    for r in df[df.eligible & df.finding.isna()].head(n).itertuples():
        text = (f"Annual Compensation Statement - {r.employee_id}\n\n"
                f"Ship: {r.ship} | Department: {r.department} | Rank level: {r.rank_level}\n"
                f"Performance rating: {r.performance_rating}\n\n"
                f"Merit increase: {r.expected_merit_pct:.1%}\n"
                f"Base salary: ${r.base_salary_usd:,.2f} -> ${r.base_salary_usd * (1 + r.expected_merit_pct):,.2f}\n"
                f"Annual bonus: ${r.expected_bonus_usd:,.2f}\n\n"
                "Your merit increase comes from the merit matrix (rating and position in range). Your bonus is\n"
                "base salary x target % for your rank x individual factor x company factor, prorated for months worked.\n")
        (folder / f"{r.employee_id}.txt").write_text(text)


def export_powerbi(con):
    """Star schema for Power BI: one fact table of training assignments plus employee, course, and date dimensions."""
    pb = ROOT / "powerbi" / "model"
    pb.mkdir(parents=True, exist_ok=True)
    q = {
        "fact_training": "SELECT record_id, employee_id, course_id, assigned_date, due_date, completion_date, pre_score, post_score FROM completions",
        "fact_incidents": "SELECT * FROM hess_incidents",
        "fact_survey": "SELECT * FROM training_survey",
        "fact_tickets": "SELECT * FROM support_tickets",
        "dim_employee": "SELECT employee_id, ship, department, rank_level, hire_date, status, termination_date FROM hris_employees",
        "dim_course": "SELECT * FROM lms_courses",
        "dim_date": "SELECT CAST(d AS DATE) AS date, year(d) AS year, month(d) AS month, strftime(d, '%Y-%m') AS year_month "
                    "FROM range(DATE '2025-01-01', DATE '2026-03-01', INTERVAL 1 DAY) t(d)",
    }
    for name, sql in q.items():
        con.execute(sql).df().to_csv(pb / f"{name}.csv", index=False)


def main():
    OUT.mkdir(exist_ok=True)
    con = duckdb.connect()
    load(con)
    rec = reconcile(con)
    for t in TABLES:
        con.execute(f"SELECT * FROM {t}").df().to_csv(OUT / f"{t}.csv", index=False)
    comp_all, exceptions, comp = validate_comp(con)
    exceptions[["employee_id", "ship", "department", "finding", "merit_pct_implemented", "expected_merit_pct",
                "bonus_paid_usd", "expected_bonus_usd"]].to_csv(OUT / "comp_exceptions.csv", index=False)
    participant_statements(comp_all)

    q = lambda s: con.execute(s).fetchone()
    overall = q("SELECT ROUND(100.0*SUM(on_time::INT)/COUNT(*),1), SUM(overdue::INT), COUNT(*) FROM compliance_base")
    worst = q("SELECT ship, compliance_pct FROM compliance_by_ship ORDER BY compliance_pct LIMIT 1")
    roi = con.execute("SELECT * FROM roi_summary").df().iloc[0].to_dict()
    metrics = {
        "reconciliation": rec,
        "data_quality": dict(con.execute("SELECT check_name, rows_flagged FROM dq_checks").fetchall()),
        "training_compliance_pct": overall[0], "overdue_assignments": int(overall[1]), "assignments_due": int(overall[2]),
        "lowest_compliance_ship": {"ship": worst[0], "compliance_pct": worst[1]},
        "food_safety_refresh_roi": {k: (float(v) if v is not None else None) for k, v in roi.items()},
        "rationalization": con.execute("SELECT course_id, title, recommendation FROM rationalization WHERE recommendation <> 'Keep'").df().to_dict("records"),
        "lms_tickets": {"total": int(q("SELECT COUNT(*) FROM support_tickets")[0]),
                        "top_category": q("SELECT category, pct_of_tickets FROM ticket_summary LIMIT 1")},
        "access_review": dict(con.execute("SELECT finding, accounts FROM access_findings").fetchall()),
        "compensation_cycle": comp,
    }
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    export_powerbi(con)
    from build_outputs import build_workbook, build_dashboard
    build_workbook(con, comp_all, OUT / "LD_Compensation_Report.xlsx")
    build_dashboard(con, metrics, OUT / "dashboard.html")
    print(json.dumps(metrics, indent=2, default=str))


if __name__ == "__main__":
    main()
