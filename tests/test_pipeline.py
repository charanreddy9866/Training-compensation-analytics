"""Tests: plan rules, reconciliation, and that the validation catches every injected error."""
import json, subprocess, sys
from pathlib import Path
from datetime import date
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comp_rules import eligible, merit_pct, bonus_amount, proration


@pytest.fixture(scope="module")
def metrics():
    subprocess.run([sys.executable, "generate_data.py"], cwd=ROOT, check=True, capture_output=True)
    subprocess.run([sys.executable, "run.py"], cwd=ROOT, check=True, capture_output=True)
    return json.loads((ROOT / "output" / "metrics.json").read_text())


def test_eligibility_rules():
    assert eligible("2020-05-01", "Active", None, 3)
    assert not eligible("2025-10-15", "Active", None, 3)      # hired after cutoff
    assert not eligible("2020-05-01", "Terminated", "2025-06-01", 4)
    assert not eligible("2020-05-01", "Active", None, 1)      # rating too low


def test_merit_matrix_and_bonus():
    assert merit_pct(5, 20000, 1) == 0.06                     # below range, top rating
    assert merit_pct(3, 45000, 3) == 0.025                    # at midpoint
    assert proration("2025-07-01") == 0.5
    assert bonus_amount(45000, 3, 3, "2019-01-01") == round(45000 * 0.06 * 1.0 * 1.05, 2)


def test_reconciliation_ties_out(metrics):
    r = metrics["reconciliation"]
    assert r["raw_lms_records"] - r["removed"] == r["clean_lms_records"]


def test_data_quality_finds_injected_issues(metrics):
    dq = metrics["data_quality"]
    assert dq["Duplicate LMS completion records"] == 40
    assert dq["LMS records with no matching HR employee (orphans)"] == 12
    assert dq["Completion dated before assignment"] >= 1
    assert dq["Post-assessment score above 100"] == 6


def test_comp_validation_catches_every_injected_error(metrics):
    by_type = metrics["compensation_cycle"]["exceptions_by_type"]
    assert by_type["Implemented merit increase does not match the merit matrix"] == 18
    assert by_type["Bonus paid to ineligible employee"] == 7
    assert by_type["Bonus calculation error"] == 12


def test_access_review_flags_shared_and_unknown(metrics):
    a = metrics["access_review"]
    assert a["Shared account: assign to a named person or disable"] == 2
    assert a["No matching HR record: disable"] == 2


def test_compliance_is_a_percentage(metrics):
    assert 0 < metrics["training_compliance_pct"] <= 100
