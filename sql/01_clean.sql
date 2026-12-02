-- 01_clean.sql: data quality checks and the clean completion table.
-- Each check counts the problem rows so the report can show what was removed and why.

CREATE OR REPLACE TABLE dq_checks AS
WITH ranked AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY employee_id, course_id, assigned_date ORDER BY record_id) AS rn
  FROM lms_completions
)
SELECT 'Duplicate LMS completion records' AS check_name, COUNT(*) AS rows_flagged FROM ranked WHERE rn > 1
UNION ALL
SELECT 'Completion dated before assignment', COUNT(*) FROM lms_completions WHERE completion_date < assigned_date
UNION ALL
SELECT 'LMS records with no matching HR employee (orphans)', COUNT(*)
FROM lms_completions l LEFT JOIN hris_employees h USING (employee_id) WHERE h.employee_id IS NULL
UNION ALL
SELECT 'Post-assessment score above 100', COUNT(*) FROM lms_completions WHERE post_score > 100;

CREATE OR REPLACE TABLE completions AS
WITH ranked AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY employee_id, course_id, assigned_date ORDER BY record_id) AS rn
  FROM lms_completions
)
SELECT r.record_id, r.employee_id, r.course_id, r.assigned_date, r.due_date,
       CASE WHEN r.completion_date < r.assigned_date THEN NULL ELSE r.completion_date END AS completion_date,
       r.pre_score,
       CASE WHEN r.post_score > 100 THEN NULL ELSE r.post_score END AS post_score,
       h.ship, h.department, h.rank_level, h.status, h.termination_date
FROM ranked r JOIN hris_employees h USING (employee_id)
WHERE r.rn = 1;
