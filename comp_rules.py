"""Compensation plan rules for the annual cycle: one place, used by both the payroll simulation and the validation.

Merit: a merit matrix by performance rating and compa-ratio band (pay vs. the midpoint for the rank level).
Bonus: base salary x target % (by rank level) x individual factor (by rating) x company factor x proration.
Eligibility: hired before Oct 1 of the plan year, active on the payout date, and rating of 2 or higher.
"""
from datetime import date
import pandas as pd

PLAN_YEAR = 2025
MIDPOINT = {1: 24000, 2: 32000, 3: 45000, 4: 62000, 5: 85000}
MERIT_MATRIX = {  # rating -> (below 0.95, 0.95-1.05, above 1.05)
    5: (0.060, 0.050, 0.040), 4: (0.045, 0.035, 0.025), 3: (0.030, 0.025, 0.015), 2: (0.010, 0.0, 0.0), 1: (0.0, 0.0, 0.0)}
BONUS_TARGET = {1: 0.03, 2: 0.04, 3: 0.06, 4: 0.10, 5: 0.15}
INDIVIDUAL_FACTOR = {5: 1.5, 4: 1.2, 3: 1.0, 2: 0.5, 1: 0.0}
COMPANY_FACTOR = 1.05
ELIG_CUTOFF = date(PLAN_YEAR, 10, 1)


def _d(x):
    if x is None or (isinstance(x, float) and pd.isna(x)) or x == "":
        return None
    return pd.Timestamp(x).date()


def eligible(hire_date, status, termination_date, rating):
    return _d(hire_date) < ELIG_CUTOFF and status == "Active" and int(rating) >= 2


def compa_band(salary, level):
    cr = salary / MIDPOINT[int(level)]
    return 0 if cr < 0.95 else (1 if cr <= 1.05 else 2)


def merit_pct(rating, salary, level):
    return MERIT_MATRIX[int(rating)][compa_band(salary, level)]


def proration(hire_date):
    h = _d(hire_date)
    if h <= date(PLAN_YEAR, 1, 1):
        return 1.0
    months = 12 - h.month + 1
    return months / 12


def bonus_amount(salary, level, rating, hire_date):
    return round(salary * BONUS_TARGET[int(level)] * INDIVIDUAL_FACTOR[int(rating)] * COMPANY_FACTOR * proration(hire_date), 2)
