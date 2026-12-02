"""Generate a realistic, synthetic shipboard workforce dataset for L&D and compensation analytics.

All data is fake. A fixed seed keeps every run identical, so the numbers in the README reproduce.
Known data issues are injected on purpose so the data quality checks have something to find.
"""
from datetime import date, timedelta
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 42
RAW = Path(__file__).parent / "data" / "raw"

SHIPS = ["Aurora", "Breeze", "Celeste", "Dawn", "Ember", "Fiesta", "Glory", "Horizon", "Isla", "Jubilee"]
DEPTS = {"Deck": 0.10, "Engine": 0.12, "Hotel": 0.25, "Galley": 0.18, "Guest Services": 0.12,
         "Entertainment": 0.08, "Security": 0.07, "Medical": 0.03, "Spa & Retail": 0.05}
BASE_PAY = {1: 24000, 2: 32000, 3: 45000, 4: 62000, 5: 85000}
CYCLE_START, CYCLE_END = date(2025, 1, 1), date(2025, 12, 31)
ROLLOUT = date(2025, 7, 1)  # Food Safety Refresh: ships A-E get it on Jul 1, F-J later (comparison group)


def d(x):
    return pd.Timestamp(x)


def make_hris(rng):
    n = 3000
    dept = rng.choice(list(DEPTS), n, p=list(DEPTS.values()))
    level = rng.choice([1, 2, 3, 4, 5], n, p=[0.38, 0.30, 0.18, 0.10, 0.04])
    hire = [date(2016, 1, 1) + timedelta(days=int(x)) for x in rng.integers(0, 3600, n)]
    rating = rng.choice([1, 2, 3, 4, 5], n, p=[0.03, 0.12, 0.50, 0.27, 0.08])
    salary = np.round([BASE_PAY[l] * rng.uniform(0.82, 1.18) for l in level], -1)
    term = rng.random(n) < 0.09
    term_date = [CYCLE_START + timedelta(days=int(rng.integers(30, 360))) if t else None for t in term]
    return pd.DataFrame({
        "employee_id": [f"E{100000 + i}" for i in range(n)],
        "ship": rng.choice(SHIPS, n), "department": dept, "rank_level": level,
        "hire_date": hire, "status": np.where(term, "Terminated", "Active"), "termination_date": term_date,
        "base_salary_usd": salary, "performance_rating": rating,
    })


def make_courses():
    rows = [
        ("C01", "Basic Safety Training (STCW)", "Safety", "ALL", 8, 120, 60),
        ("C02", "Crowd Management", "Safety", "Guest Services|Hotel|Security|Entertainment", 4, 60, 60),
        ("C03", "Fire Prevention & Firefighting", "Safety", "Deck|Engine|Security", 16, 300, 60),
        ("C04", "Environmental Compliance (HESS)", "Environment", "ALL", 2, 25, 12),
        ("C05", "Waste Management Onboard", "Environment", "Galley|Hotel|Engine", 2, 25, 24),
        ("C06", "Ship Security Awareness", "Security", "ALL", 2, 30, 60),
        ("C07", "Food Safety & Hygiene", "Health", "Galley|Hotel", 4, 45, 24),
        ("C08", "Food Safety Refresh 2025", "Health", "Galley|Hotel", 2, 30, 12),
        ("C09", "Outbreak Prevention", "Health", "ALL", 1, 15, 12),
        ("C10", "Guest Service Excellence", "Guest Experience", "Guest Services|Hotel|Spa & Retail", 6, 80, 0),
        ("C11", "Guest Service Fundamentals", "Guest Experience", "Guest Services|Hotel|Spa & Retail", 6, 80, 0),  # overlaps C10
        ("C12", "Leadership Onboard", "Leadership", "LEVEL4+", 12, 450, 0),
        ("C13", "Respect & Protect: Workplace Conduct", "Compliance", "ALL", 1, 10, 12),
        ("C14", "Data Privacy Basics", "Compliance", "ALL", 1, 10, 12),
        ("C15", "Medical Emergency Response", "Health", "Medical|Security", 8, 200, 24),
        ("C16", "Advanced Bridge Simulation", "Technical", "NONE", 24, 1200, 0),  # almost never assigned
    ]
    return pd.DataFrame(rows, columns=["course_id", "title", "category", "mandatory_for", "duration_hrs",
                                       "cost_per_learner_usd", "validity_months"])


def required(course, dept, level):
    m = course.mandatory_for
    if m == "ALL":
        return True
    if m == "NONE":
        return False
    if m == "LEVEL4+":
        return level >= 4
    return dept in m.split("|")


def make_lms(rng, hris, courses):
    recs, survey = [], []
    for e in hris.itertuples():
        for c in courses.itertuples():
            if c.course_id == "C08" and e.ship >= "F":
                continue  # comparison ships get the refresh after the cycle
            if not required(c, e.department, e.rank_level) and not (c.course_id == "C16" and rng.random() < 0.002):
                continue
            assigned = CYCLE_START + timedelta(days=int(rng.integers(0, 150)))
            if c.course_id == "C08":
                assigned = ROLLOUT
            due = assigned + timedelta(days=60)
            # completion behaviour varies by ship and department so the dashboard has real patterns
            p_done = 0.93 - (0.10 if e.ship in ("Dawn", "Isla") else 0) - (0.06 if e.department == "Entertainment" else 0)
            if c.course_id == "C11":
                p_done -= 0.25
            done = rng.random() < p_done
            if e.status == "Terminated" and e.termination_date and e.termination_date < due:
                done = done and rng.random() < 0.5
            comp = assigned + timedelta(days=int(rng.gamma(2.2, 14))) if done else None
            pre = int(np.clip(rng.normal(58, 12), 10, 100))
            lift = {"Safety": 22, "Health": 25, "Environment": 18, "Security": 15}.get(c.category, 12)
            if c.course_id == "C11":
                lift = 3
            post = int(np.clip(pre + rng.normal(lift, 8), 0, 100)) if done else None
            recs.append((e.employee_id, c.course_id, assigned, due, comp, pre, post))
            if done and rng.random() < 0.35:
                base = 4.3 if c.course_id != "C11" else 3.1
                survey.append((e.employee_id, c.course_id, comp + timedelta(days=1),
                               int(np.clip(round(rng.normal(base, 0.7)), 1, 5)),
                               int(np.clip(round(rng.normal(base - 0.2, 0.8)), 1, 5))))
    lms = pd.DataFrame(recs, columns=["employee_id", "course_id", "assigned_date", "due_date",
                                      "completion_date", "pre_score", "post_score"])
    # injected data issues
    dup = lms.sample(40, random_state=SEED)
    lms = pd.concat([lms, dup], ignore_index=True)
    bad_dates = lms.sample(15, random_state=7).index
    lms.loc[bad_dates, "completion_date"] = lms.loc[bad_dates, "assigned_date"] - pd.Timedelta(days=5)
    orphans = pd.DataFrame({"employee_id": [f"E9{n:05d}" for n in range(12)], "course_id": "C01",
                            "assigned_date": CYCLE_START, "due_date": CYCLE_START + timedelta(days=60),
                            "completion_date": None, "pre_score": 50, "post_score": None})
    lms = pd.concat([lms, orphans], ignore_index=True)
    over = lms[lms.post_score.notna()].sample(6, random_state=3).index
    lms.loc[over, "post_score"] = 104
    lms.insert(0, "record_id", [f"L{i:06d}" for i in range(len(lms))])
    sv = pd.DataFrame(survey, columns=["employee_id", "course_id", "response_date", "satisfaction_1to5", "relevance_1to5"])
    sv.insert(0, "response_id", [f"S{i:06d}" for i in range(len(sv))])
    return lms, sv


def make_tickets(rng, hris):
    cats = ["Login / access", "Course not loading", "Wrong course assigned", "Certificate missing", "Score not recorded"]
    n = 900
    emp = rng.choice(hris.employee_id, n)
    opened = [CYCLE_START + timedelta(days=int(x)) for x in rng.integers(0, 365, n)]
    cat = rng.choice(cats, n, p=[0.32, 0.22, 0.18, 0.18, 0.10])
    hrs = np.round(rng.gamma(2, 9, n), 1)
    return pd.DataFrame({"ticket_id": [f"T{i:05d}" for i in range(n)], "employee_id": emp, "opened_date": opened,
                         "category": cat, "resolution_hours": hrs})


def make_incidents(rng):
    rows = []
    for s in SHIPS:
        early = s < "F"
        for m in range(1, 13):
            month_start = date(2025, m, 1)
            rate = 6.0
            if early and month_start >= ROLLOUT:
                rate = 4.9  # Food Safety Refresh reduces health incidents on rollout ships
            for _ in range(max(0, int(round(rng.normal(rate, 1.0))))):
                rows.append((s, month_start + timedelta(days=int(rng.integers(0, 27))), "Health",
                             int(rng.integers(1, 4)), int(rng.integers(2500, 9000))))
            for cat in ("Environment", "Safety", "Security"):
                for _ in range(rng.poisson(2.0)):
                    rows.append((s, month_start + timedelta(days=int(rng.integers(0, 27))), cat,
                                 int(rng.integers(1, 4)), int(rng.integers(1500, 12000))))
    df = pd.DataFrame(rows, columns=["ship", "incident_date", "hess_category", "severity_1to3", "cost_usd"])
    df.insert(0, "incident_id", [f"I{i:05d}" for i in range(len(df))])
    return df


def make_accounts(rng, hris):
    acc = hris[["employee_id"]].copy()
    acc["lms_role"] = rng.choice(["Learner", "Reporter", "Admin"], len(acc), p=[0.95, 0.04, 0.01])
    acc["account_status"] = "Enabled"
    acc["last_login"] = [CYCLE_END - timedelta(days=int(x)) for x in rng.gamma(1.5, 40, len(acc))]
    # issues for the access review: shared and unknown accounts
    extra = pd.DataFrame({"employee_id": ["SHARED_TRAINER", "SHARED_BRIDGE", "E777777", "E888888"],
                          "lms_role": ["Admin", "Reporter", "Admin", "Learner"], "account_status": "Enabled",
                          "last_login": [date(2025, 12, 1)] * 4})
    acc = pd.concat([acc, extra], ignore_index=True)
    acc.insert(0, "account_id", [f"A{i:05d}" for i in range(len(acc))])
    return acc


def make_comp_cycle(rng, hris):
    """What the payroll system says was paid. The validation step recomputes it from the plan rules."""
    from comp_rules import merit_pct, bonus_amount, eligible
    rows = []
    for e in hris.itertuples():
        el = eligible(e.hire_date, e.status, e.termination_date, e.performance_rating)
        m = merit_pct(e.performance_rating, e.base_salary_usd, e.rank_level) if el else 0.0
        b = bonus_amount(e.base_salary_usd, e.rank_level, e.performance_rating, e.hire_date) if el else 0.0
        rows.append([e.employee_id, m, round(e.base_salary_usd * (1 + m), 2), b])
    df = pd.DataFrame(rows, columns=["employee_id", "merit_pct_implemented", "new_salary_usd", "bonus_paid_usd"])
    # injected processing errors that the validation must catch
    idx = df.sample(18, random_state=11).index
    df.loc[idx, "merit_pct_implemented"] += 0.01
    df.loc[idx, "new_salary_usd"] = (hris.loc[idx, "base_salary_usd"] * (1 + df.loc[idx, "merit_pct_implemented"])).round(2)
    inel = hris[(hris.status == "Terminated")].sample(7, random_state=5).index
    df.loc[inel, "bonus_paid_usd"] = 1500.0
    calc = df[df.bonus_paid_usd > 0].sample(12, random_state=9).index
    df.loc[calc, "bonus_paid_usd"] = (df.loc[calc, "bonus_paid_usd"] * 1.1).round(2)
    return df


def main():
    rng = np.random.default_rng(SEED)
    RAW.mkdir(parents=True, exist_ok=True)
    hris = make_hris(rng)
    courses = make_courses()
    lms, survey = make_lms(rng, hris, courses)
    out = {"hris_employees": hris, "lms_courses": courses, "lms_completions": lms, "training_survey": survey,
           "support_tickets": make_tickets(rng, hris), "hess_incidents": make_incidents(rng),
           "lms_accounts": make_accounts(rng, hris), "comp_cycle_payroll": make_comp_cycle(rng, hris)}
    for name, df in out.items():
        df.to_csv(RAW / f"{name}.csv", index=False)
        print(f"{name}: {len(df):,} rows")


if __name__ == "__main__":
    main()
