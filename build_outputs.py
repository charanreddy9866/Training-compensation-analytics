"""Build the Excel workbook (with live formulas) and the self-contained HTML dashboard."""
import html
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from comp_rules import MERIT_MATRIX, BONUS_TARGET, INDIVIDUAL_FACTOR, COMPANY_FACTOR, MIDPOINT

HEAD = PatternFill("solid", fgColor="1F3A5F")


def _sheet(wb, title, df, table_name):
    ws = wb.create_sheet(title)
    ws.append(list(df.columns))
    for row in df.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and v != v) else (v.isoformat() if hasattr(v, "isoformat") else v) for v in row])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
    for i, col in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(12, min(48, len(str(col)) + 4))
    if len(df):
        ref = f"A1:{get_column_letter(len(df.columns))}{len(df) + 1}"
        t = Table(displayName=table_name, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
    ws.freeze_panes = "A2"
    return ws


def build_workbook(con, comp_all, path):
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Compliance by Ship", con.execute("SELECT * FROM compliance_by_ship").df(), "ShipCompliance")
    _sheet(wb, "Course Effectiveness", con.execute("SELECT * FROM course_effectiveness").df(), "Effectiveness")
    _sheet(wb, "Rationalization", con.execute("SELECT * FROM rationalization").df(), "Rationalization")
    _sheet(wb, "Access Review", con.execute("SELECT * FROM access_review WHERE finding IS NOT NULL").df(), "AccessReview")

    # Plan rules sheet: the formulas on the Comp Validation sheet read from here
    rules = wb.create_sheet("Plan Rules")
    rules.append(["Rank level", "Range midpoint (USD)", "Bonus target %"])
    for lvl in sorted(MIDPOINT):
        rules.append([lvl, MIDPOINT[lvl], BONUS_TARGET[lvl]])
    rules.append([])
    rules.append(["Rating", "Merit: compa < 0.95", "Merit: 0.95-1.05", "Merit: > 1.05", "Individual bonus factor"])
    for r in sorted(MERIT_MATRIX, reverse=True):
        rules.append([r, *MERIT_MATRIX[r], INDIVIDUAL_FACTOR[r]])
    rules.append([])
    rules.append(["Company factor", COMPANY_FACTOR])
    rules.append(["Eligibility cutoff (hired before)", "2025-10-01"])
    for c in (rules[1] + rules[8]):
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
    for col in "ABCDE":
        rules.column_dimensions[col].width = 24

    # Comp validation sheet with live Excel formulas, so a reviewer can audit every number
    ws = wb.create_sheet("Comp Validation", 0)
    cols = ["employee_id", "ship", "department", "rank_level", "status", "hire_date", "performance_rating",
            "base_salary_usd", "merit_pct_implemented", "bonus_paid_usd",
            "Eligible (formula)", "Compa-ratio (formula)", "Expected merit % (formula)", "Months prorated (formula)",
            "Expected bonus (formula)", "Merit check", "Bonus check"]
    ws.append(cols)
    sub = comp_all[cols[:10]]
    for i, row in enumerate(sub.itertuples(index=False), start=2):
        vals = [v.isoformat() if hasattr(v, "isoformat") else v for v in row]
        ws.append(vals + [
            f'=AND(DATEVALUE(F{i})<DATEVALUE("2025-10-01"),E{i}="Active",G{i}>=2)',
            f"=H{i}/XLOOKUP(D{i},'Plan Rules'!$A$2:$A$6,'Plan Rules'!$B$2:$B$6)",
            f"=IF(K{i},XLOOKUP(G{i},'Plan Rules'!$A$9:$A$13,IF(L{i}<0.95,'Plan Rules'!$B$9:$B$13,IF(L{i}<=1.05,'Plan Rules'!$C$9:$C$13,'Plan Rules'!$D$9:$D$13))),0)",
            f'=IF(DATEVALUE(F{i})<=DATE(2025,1,1),12,13-MONTH(DATEVALUE(F{i})))',
            f"=IF(K{i},ROUND(H{i}*XLOOKUP(D{i},'Plan Rules'!$A$2:$A$6,'Plan Rules'!$C$2:$C$6)*XLOOKUP(G{i},'Plan Rules'!$A$9:$A$13,'Plan Rules'!$E$9:$E$13)*'Plan Rules'!$B$15*N{i}/12,2),0)",
            f'=IF(ABS(I{i}-M{i})<0.000001,"OK","CHECK")',
            f'=IF(ABS(J{i}-O{i})<0.01,"OK","CHECK")',
        ])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(wrap_text=True)
    for i in range(1, len(cols) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 15
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(sub) + 1}"
    wb.save(path)


def _bars(rows, label, value, fmt="{:.1f}%", max_v=None, color="var(--accent)"):
    max_v = max_v or max(r[value] for r in rows) or 1
    out = []
    for r in rows:
        w = 100 * r[value] / max_v
        out.append(f'<div class="bar"><span class="lbl">{html.escape(str(r[label]))}</span>'
                   f'<span class="track"><span class="fill" style="width:{w:.1f}%;background:{color}"></span></span>'
                   f'<span class="val">{fmt.format(r[value])}</span></div>')
    return "\n".join(out)


def build_dashboard(con, m, path):
    ship = con.execute("SELECT ship, compliance_pct FROM compliance_by_ship ORDER BY compliance_pct DESC").df().to_dict("records")
    dept = con.execute("SELECT department, compliance_pct FROM compliance_by_department ORDER BY compliance_pct DESC").df().to_dict("records")
    eff = con.execute("SELECT title, avg_lift, avg_satisfaction, completion_pct FROM course_effectiveness WHERE avg_lift IS NOT NULL ORDER BY avg_lift DESC").df().to_dict("records")
    rat = con.execute("SELECT title, recommendation FROM rationalization WHERE recommendation <> 'Keep'").df().to_dict("records")
    roi_rates = con.execute("SELECT grp, period, incidents_per_ship_month FROM roi_incident_rates").df().to_dict("records")
    tk = con.execute("SELECT category, tickets, median_resolution_hrs FROM ticket_summary").df().to_dict("records")
    acc = con.execute("SELECT finding, accounts FROM access_findings").df().to_dict("records")
    dq = m["data_quality"]
    roi, comp = m["food_safety_refresh_roi"], m["compensation_cycle"]

    def kpi(v, l):
        return f'<div class="kpi"><div class="v">{v}</div><div class="l">{l}</div></div>'

    rows = lambda items, a, b: "".join(f"<tr><td>{html.escape(str(i[a]))}</td><td>{html.escape(str(i[b]))}</td></tr>" for i in items)
    eff_rows = "".join(f"<tr><td>{html.escape(e['title'])}</td><td>{e['completion_pct']}%</td><td>+{e['avg_lift']}</td>"
                       f"<td>{e['avg_satisfaction'] if e['avg_satisfaction'] == e['avg_satisfaction'] else '-'}</td></tr>" for e in eff)
    roi_rows = "".join(f"<tr><td>{r['grp']}</td><td>{r['period']}</td><td>{r['incidents_per_ship_month']}</td></tr>" for r in roi_rates)
    exc_rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in comp["exceptions_by_type"].items())
    dq_rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in dq.items())
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>L&amp;D and Compensation Analytics</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1c2430;--muted:#5b6675;--line:#e3e7ec;--accent:#1f5f99;--warn:#b5532a;--good:#2e7d4f}}
@media (prefers-color-scheme:dark){{:root{{--bg:#12161c;--card:#1b2129;--ink:#e7ebf0;--muted:#9aa5b3;--line:#2b333d;--accent:#6aa7e0;--warn:#e08a5f;--good:#6cc596}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:24px 16px}} h1{{font-size:24px;margin:0 0 4px}} h2{{font-size:16px;margin:0 0 12px}}
.sub{{color:var(--muted);margin:0 0 20px}} .grid{{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}}
.kpis{{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));margin-bottom:16px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}} .kpi .v{{font-size:24px;font-weight:700}} .kpi .l{{color:var(--muted);font-size:13px}}
.bar{{display:grid;grid-template-columns:110px 1fr 56px;gap:8px;align-items:center;margin:5px 0;font-size:13px}}
.track{{background:var(--line);border-radius:4px;height:12px;display:block}} .fill{{display:block;height:12px;border-radius:4px}}
.val{{text-align:right;font-variant-numeric:tabular-nums}} table{{width:100%;border-collapse:collapse;font-size:13px}}
td,th{{text-align:left;padding:6px 4px;border-bottom:1px solid var(--line)}} th{{color:var(--muted);font-weight:600}}
.note{{color:var(--muted);font-size:12px;margin-top:8px}}
</style></head><body><main>
<h1>Learning &amp; Development and Compensation Analytics</h1>
<p class="sub">Synthetic fleet of 10 ships and 3,000 crew, plan year 2025. Every number is produced by <code>python run.py</code>.</p>
<div class="kpis">
{kpi(f"{m['training_compliance_pct']}%", "Training compliance (on-time, active crew)")}
{kpi(f"{m['overdue_assignments']:,}", "Overdue training assignments")}
{kpi(f"{roi['roi_pct']:.0f}%", "ROI, Food Safety Refresh")}
{kpi(f"{comp['exceptions']}", "Compensation exceptions caught")}
{kpi(f"${comp['overpayment_caught_usd']:,.0f}", "Bonus overpayment prevented")}
{kpi(f"{sum(a['accounts'] for a in acc)}", "LMS access findings")}
</div>
<div class="grid">
<div class="card"><h2>Training compliance by ship</h2>{_bars(ship, 'ship', 'compliance_pct', max_v=100)}</div>
<div class="card"><h2>Training compliance by department</h2>{_bars(dept, 'department', 'compliance_pct', max_v=100)}</div>
<div class="card"><h2>Course effectiveness (Kirkpatrick L1 and L2)</h2><table><tr><th>Course</th><th>Completion</th><th>Score lift</th><th>Satisfaction</th></tr>{eff_rows}</table></div>
<div class="card"><h2>Training ROI: Food Safety Refresh</h2><table><tr><th>Group</th><th>Period</th><th>Health incidents / ship / month</th></tr>{roi_rows}</table>
<p class="note">Difference-in-differences vs. ships not yet trained: {roi['incidents_avoided_6mo']:.0f} incidents avoided in 6 months, ${roi['avoided_cost_usd']:,.0f} avoided cost vs. ${roi['training_cost_usd']:,.0f} training cost (delivery + paid time).</p></div>
<div class="card"><h2>Training rationalization</h2><table><tr><th>Course</th><th>Recommendation</th></tr>{rows(rat,'title','recommendation')}</table></div>
<div class="card"><h2>LMS support tickets</h2>{_bars(tk, 'category', 'tickets', fmt='{:.0f}', color='var(--warn)')}</div>
<div class="card"><h2>System access review</h2><table><tr><th>Finding</th><th>Accounts</th></tr>{rows(acc,'finding','accounts')}</table></div>
<div class="card"><h2>Compensation cycle validation</h2><table><tr><th>Exception</th><th>Employees</th></tr>{exc_rows}</table>
<p class="note">{comp['eligible_employees']:,} eligible of {comp['employees_in_cycle']:,}; merit budget ${comp['merit_budget_usd']:,.0f}; bonus pool ${comp['bonus_pool_usd']:,.0f}.</p></div>
<div class="card"><h2>Data quality checks</h2><table><tr><th>Check</th><th>Rows</th></tr>{dq_rows}</table>
<p class="note">Reconciliation: {m['reconciliation']['raw_lms_records']:,} raw - {m['reconciliation']['removed']} removed = {m['reconciliation']['clean_lms_records']:,} clean records.</p></div>
</div></main></body></html>"""
    path.write_text(page)
