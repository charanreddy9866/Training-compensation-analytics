-- 02_training.sql: training compliance, effectiveness, rationalization, and LMS support metrics.

-- Compliance: of the training due by the end of the cycle for active crew, how much was done on time?
CREATE OR REPLACE TABLE compliance_base AS
SELECT c.*, k.title, k.category,
       (c.completion_date IS NOT NULL AND c.completion_date <= c.due_date) AS on_time,
       (c.completion_date IS NULL AND c.due_date < DATE '2025-12-31') AS overdue
FROM completions c JOIN lms_courses k USING (course_id)
WHERE c.status = 'Active' AND c.due_date <= DATE '2025-12-31';

CREATE OR REPLACE TABLE compliance_by_ship AS
SELECT ship, COUNT(*) AS assignments_due, SUM(on_time::INT) AS completed_on_time, SUM(overdue::INT) AS overdue,
       ROUND(100.0 * SUM(on_time::INT) / COUNT(*), 1) AS compliance_pct
FROM compliance_base GROUP BY ship ORDER BY compliance_pct;

CREATE OR REPLACE TABLE compliance_by_department AS
SELECT department, COUNT(*) AS assignments_due, ROUND(100.0 * SUM(on_time::INT) / COUNT(*), 1) AS compliance_pct
FROM compliance_base GROUP BY department ORDER BY compliance_pct;

CREATE OR REPLACE TABLE overdue_by_ship_course AS
SELECT ship, course_id, title, COUNT(*) AS overdue_crew
FROM compliance_base WHERE overdue GROUP BY ALL ORDER BY overdue_crew DESC;

-- Effectiveness: Kirkpatrick level 1 (reaction, from the survey) and level 2 (learning: pre vs. post score)
CREATE OR REPLACE TABLE course_effectiveness AS
WITH learn AS (
  SELECT course_id, COUNT(*) FILTER (WHERE completion_date IS NOT NULL) AS completions,
         ROUND(100.0 * COUNT(*) FILTER (WHERE completion_date IS NOT NULL) / COUNT(*), 1) AS completion_pct,
         ROUND(AVG(pre_score) FILTER (WHERE post_score IS NOT NULL), 1) AS avg_pre,
         ROUND(AVG(post_score), 1) AS avg_post,
         ROUND(AVG(post_score - pre_score), 1) AS avg_lift
  FROM completions GROUP BY course_id
), react AS (
  SELECT course_id, COUNT(*) AS survey_responses, ROUND(AVG(satisfaction_1to5), 2) AS avg_satisfaction,
         ROUND(AVG(relevance_1to5), 2) AS avg_relevance
  FROM training_survey GROUP BY course_id
)
SELECT k.course_id, k.title, k.category, k.mandatory_for, k.duration_hrs, k.cost_per_learner_usd,
       l.completions, l.completion_pct, l.avg_pre, l.avg_post, l.avg_lift,
       r.survey_responses, r.avg_satisfaction, r.avg_relevance
FROM lms_courses k LEFT JOIN learn l USING (course_id) LEFT JOIN react r USING (course_id)
ORDER BY k.course_id;

-- Rationalization: flag courses to retire or merge
CREATE OR REPLACE TABLE rationalization AS
SELECT course_id, title, completions, completion_pct, avg_lift, avg_satisfaction,
  CASE
    WHEN completions IS NULL OR completions < 25 THEN 'Low enrollment: review need or retire'
    WHEN course_id IN (SELECT a.course_id FROM lms_courses a JOIN lms_courses b
                       ON a.mandatory_for = b.mandatory_for AND a.category = b.category AND a.course_id <> b.course_id
                       AND a.duration_hrs = b.duration_hrs)
         AND avg_lift < 10 THEN 'Overlaps another course with weaker results: merge or retire'
    WHEN avg_satisfaction < 3.5 THEN 'Low learner satisfaction: redesign'
    ELSE 'Keep'
  END AS recommendation
FROM course_effectiveness;

-- LMS support tickets (support and ticketing system)
CREATE OR REPLACE TABLE ticket_summary AS
SELECT category, COUNT(*) AS tickets, ROUND(MEDIAN(resolution_hours), 1) AS median_resolution_hrs,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_tickets
FROM support_tickets GROUP BY category ORDER BY tickets DESC;
