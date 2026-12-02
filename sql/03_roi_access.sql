-- 03_roi_access.sql: training ROI (HESS health incidents) and the LMS system access review.

-- ROI of the Food Safety Refresh: ships Aurora-Ember got it on Jul 1; Fiesta-Jubilee did not (comparison group).
-- Difference-in-differences on monthly health incidents, so a fleet-wide trend is not counted as training impact.
CREATE OR REPLACE TABLE roi_incident_rates AS
SELECT CASE WHEN ship < 'F' THEN 'Trained ships' ELSE 'Comparison ships' END AS grp,
       CASE WHEN incident_date >= DATE '2025-07-01' THEN 'After' ELSE 'Before' END AS period,
       COUNT(*) AS health_incidents,
       ROUND(COUNT(*) / (5.0 * 6), 2) AS incidents_per_ship_month,
       ROUND(AVG(cost_usd), 0) AS avg_cost_usd
FROM hess_incidents WHERE hess_category = 'Health'
GROUP BY ALL ORDER BY grp DESC, period DESC;

CREATE OR REPLACE TABLE roi_summary AS
WITH r AS (SELECT grp, period, incidents_per_ship_month AS rate FROM roi_incident_rates),
did AS (
  SELECT (MAX(rate) FILTER (WHERE grp='Trained ships' AND period='Before') - MAX(rate) FILTER (WHERE grp='Trained ships' AND period='After'))
       - (MAX(rate) FILTER (WHERE grp='Comparison ships' AND period='Before') - MAX(rate) FILTER (WHERE grp='Comparison ships' AND period='After'))
       AS reduction_per_ship_month
  FROM r
), cost AS (
  SELECT COUNT(*) AS learners_completed,
         SUM(k.cost_per_learner_usd) AS delivery_cost_usd,
         SUM(k.duration_hrs * h.base_salary_usd / 2080.0) AS paid_time_cost_usd
  FROM completions c JOIN lms_courses k USING (course_id) JOIN hris_employees h USING (employee_id)
  WHERE c.course_id = 'C08' AND c.completion_date IS NOT NULL
), avg_cost AS (SELECT AVG(cost_usd) AS c FROM hess_incidents WHERE hess_category = 'Health')
SELECT ROUND(did.reduction_per_ship_month, 2) AS incidents_avoided_per_ship_month,
       ROUND(did.reduction_per_ship_month * 5 * 6, 0) AS incidents_avoided_6mo,
       ROUND(did.reduction_per_ship_month * 5 * 6 * avg_cost.c, 0) AS avoided_cost_usd,
       cost.learners_completed,
       ROUND(cost.delivery_cost_usd + cost.paid_time_cost_usd, 0) AS training_cost_usd,
       ROUND(100.0 * (did.reduction_per_ship_month * 5 * 6 * avg_cost.c - (cost.delivery_cost_usd + cost.paid_time_cost_usd))
             / (cost.delivery_cost_usd + cost.paid_time_cost_usd), 0) AS roi_pct
FROM did, cost, avg_cost;

-- System access review: LMS accounts compared with the HR roster
CREATE OR REPLACE TABLE access_review AS
SELECT a.account_id, a.employee_id, a.lms_role, a.last_login,
  CASE
    WHEN a.employee_id LIKE 'SHARED%' THEN 'Shared account: assign to a named person or disable'
    WHEN h.employee_id IS NULL THEN 'No matching HR record: disable'
    WHEN h.status = 'Terminated' THEN 'Terminated employee with enabled access: disable'
    WHEN a.lms_role IN ('Admin','Reporter') AND a.last_login < DATE '2025-12-31' - INTERVAL 90 DAY
      THEN 'Privileged account inactive 90+ days: confirm need'
  END AS finding
FROM lms_accounts a LEFT JOIN hris_employees h USING (employee_id)
WHERE a.account_status = 'Enabled';

CREATE OR REPLACE TABLE access_findings AS
SELECT finding, COUNT(*) AS accounts, COUNT(*) FILTER (WHERE lms_role IN ('Admin','Reporter')) AS privileged
FROM access_review WHERE finding IS NOT NULL GROUP BY finding ORDER BY accounts DESC;
