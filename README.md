# Training Compliance, ROI & Compensation Analytics

An end-to-end analytics project for a **Learning & Development (L&D) and Compensation** team: training compliance and effectiveness dashboards, training ROI, training rationalization, LMS support tickets, a system access review, and validation of an annual merit and bonus cycle.

It uses a **synthetic** shipboard workforce (10 ships, 3,000 crew, plan year 2025). No real company or employee data is used. A fixed random seed means every number below reproduces exactly with one command.

```bash
pip install -r requirements.txt
python generate_data.py   # builds the synthetic source systems in data/raw
python run.py             # data quality checks, SQL metrics, comp validation, all outputs
pytest -q                 # 7 tests
```

Open `output/dashboard.html` in a browser for the dashboard.

## Source systems (data/raw)

| File | Simulates | Rows |
|---|---|---|
| `hris_employees.csv` | HR information system (ship, department, rank, hire date, status, salary, rating) | 3,000 |
| `lms_courses.csv` | LMS course catalog (category, audience, hours, cost, recertification) | 16 |
| `lms_completions.csv` | LMS assignments and completions with pre/post assessment scores | 27,190 |
| `training_survey.csv` | Post-course survey system (satisfaction, relevance) | ~8,400 |
| `support_tickets.csv` | Support and ticketing system (LMS issues) | 900 |
| `hess_incidents.csv` | Health, Environment, Safety and Security (HESS) incident log | ~1,400 |
| `lms_accounts.csv` | LMS user accounts and roles | 3,004 |
| `comp_cycle_payroll.csv` | What payroll implemented for merit increases and bonuses | 3,000 |

Known problems are injected on purpose (duplicates, orphan records, bad dates, impossible scores, payroll errors, shared accounts) so the checks have something real to catch.

## What it answers

**1. Data quality and reconciliation** (`sql/01_clean.sql`)
40 duplicate LMS records, 12 orphan records with no HR match, 15 completions dated before assignment, and 6 scores above 100 are flagged and handled. A reconciliation must tie out or the run fails: 27,190 raw - 52 removed = 27,138 clean records.

**2. Training compliance** (`sql/02_training.sql`)
81.5% of 24,845 assignments due for active crew were completed on time; 2,609 are overdue. Compliance is lowest on Isla (72.1%) and Dawn (74.9%) and in Entertainment (77.0%), with an overdue list by ship and course for follow-up.

**3. Training effectiveness (Kirkpatrick levels 1 and 2)**
Survey satisfaction (level 1) and pre vs. post assessment lift (level 2) per course. Health and safety courses lift scores by 21 to 24 points; Guest Service Fundamentals lifts them by only 2.8 with 3.1 / 5 satisfaction.

**4. Training ROI** (`sql/03_roi_access.sql`)
The Food Safety Refresh reached five ships on Jul 1; the other five did not get it yet. A difference-in-differences on monthly health incidents (so a fleet-wide trend is not credited to training) shows about 1 fewer incident per ship per month: **29 incidents avoided in 6 months, about $167K avoided cost against $36K training cost (delivery plus paid time), a 366% ROI**.

**5. Training rationalization**
Guest Service Fundamentals overlaps Guest Service Excellence (same audience, length, and category) with weaker results: merge or retire. Advanced Bridge Simulation has almost no enrollment: review the need.

**6. LMS support tickets**
900 tickets; login and access issues are 32% of volume, with median resolution time per category.

**7. System access review**
LMS accounts compared with the HR roster: 253 terminated employees still enabled, 26 privileged accounts inactive 90+ days, 2 shared accounts, and 2 accounts with no HR record.

**8. Compensation cycle validation** (`comp_rules.py`, `run.py`)
Plan rules in one file: a merit matrix (rating x position in range), bonus = salary x target % x individual factor x company factor x proration, and eligibility (hired before Oct 1, active, rating 2+). The validation recomputes every employee and finds all **37 injected payroll errors**: 18 merit increases off the matrix, 12 bonus calculation errors, and 7 bonuses paid to ineligible employees (**$12.5K overpayment caught**). 2,620 of 3,000 are eligible; merit budget $2.43M; bonus pool $6.10M. Sample plain-language participant statements are in `output/participant_statements/`.

## Outputs

- `output/dashboard.html`: self-contained dashboard (light and dark mode)
- `output/LD_Compensation_Report.xlsx`: Excel workbook. The **Comp Validation** sheet recalculates eligibility, compa-ratio, merit %, proration, and bonus with live formulas (`XLOOKUP`, nested `IF`, `AND`) against a **Plan Rules** sheet, so a reviewer can audit any number in Excel
- `output/*.csv` and `output/metrics.json`: every metric table
- `powerbi/model/*.csv` and `powerbi/measures.dax`: a star schema (training, incidents, survey and ticket facts; employee, course and date dimensions) and DAX measures for a Power BI report

## Tech

Python (pandas, NumPy), SQL (DuckDB: CTEs, window functions, FILTER aggregates), Excel (openpyxl, live formulas), Power BI model and DAX, pytest.

## Limits

The data is synthetic, so the patterns are built in; the point is the method (metric definitions, checks, ROI design, and validation), not the specific results. A real training ROI study would also need to control for seasonality and itinerary, and would use real incident costs.
