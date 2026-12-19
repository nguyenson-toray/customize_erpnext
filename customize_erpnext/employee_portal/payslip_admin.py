# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Desk side of payslips: Excel template, upload (preview -> import as Draft),
publish and withdraw - a whole period from the `payslip-upload` page, single payslips
(30/11/2026) from the TIQN Payslip form / ticked rows of the list. CnB (and System Manager) only.

Excel layout (one row per employee; template since 24/10/2026):

    No. | Period | Period From | Period To | Pay Date | Employee | Employee Name |
    Designation | Department | Section | Group | Note | <components>

No. and Designation are for HR's eyes only - never read back. Note (27/10/2026) = optional
free text for the whole payslip (Mini App + printout), at most NOTE_MAX characters. The older Vietnamese
headers (Kỳ lương | MSNV | Họ tên | dept | custom_section | custom_group) are still read.
Period From / To may be cut inside the period (joined / left during it); empty = the
controller works them out. Pay Date empty = the monthly pay day (or relieving + 14 days).

Two templates (download_template):
- monthly: everyone on the payroll for the WHOLE end of the period - not those who left
  before or during it (left during it = final settlement, paid separately), not those on
  maternity leave for the whole period. Settings > Resigned on Monthly Template From Day
  (31/10/2026) adds those who left from that day of the period's last month on: still a
  final settlement, but paid with everyone (Period To = last working day, Pay Date = the
  monthly pay day);
- resigned: everyone whose relieving_date falls in a date range HR picks, each in the
  period of their last working day, Period To and Pay Date filled in - minus those the
  monthly template already holds.

Line columns follow the TIQN Payslip Structure of the period (28/10/2026, see
payslip_structure.py) and are matched by the leading code of the header
("3.2 Technical allowance/ Phụ cấp kỹ thuật" -> line "3.2"), so HR may keep the long
bilingual names, reorder columns or fix a typo in the text part. "<code> Days" /
"<code> Hours" (older files: "... - Days" / "Unit/ĐVT") is the Unit/ĐVT number of that line
- e.g. the 27 days of 1.2; the template puts it just before the amount. All periods of one
file must use the same structure. A line missing from the file is 0 (listed for HR).

Numbers are taken exactly as HR computed them - no formula is checked (user, 28/10/2026).
Only impossible numbers are refused (payslip_structure.absurd_errors); a negative net
salary is a warning HR confirms.

Pay Run (16/12/2026, TIQN Payslip Run - Tet bonus...): a payment outside the monthly
payroll. Its template has a "Pay Run" column instead of Period / From / To / Pay Date
(RUN_TEMPLATE_IDENT) and lists everyone working on the day it is downloaded (C&B removes
or adds rows). A file with a Pay Run column is imported into that run (its structure,
its period = month of its pay date). Publish / withdraw / delete take `pay_run` instead of
`period`; the monthly ones always filter `pay_run` empty (MONTHLY): a run's period may be
a monthly period too.
"""

import io
import re
import unicodedata

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, format_datetime, formatdate, getdate, now_datetime, today

from customize_erpnext.customize_erpnext.doctype.attendance_calculation_setting.attendance_calculation_setting import (
	get_excluded_employee_ids,
)
from customize_erpnext.employee_portal import payslip_structure as pss
from customize_erpnext.employee_portal.doctype.tiqn_payslip.tiqn_payslip import FINAL_SETTLEMENT_PAY_DAYS
from customize_erpnext.employee_portal.notify import notify, notify_all
from customize_erpnext.employee_portal.utils import (
	expected_pay_date,
	parse_period_cell,
	period_bounds,
	period_label,
	period_of_date,
	resigned_monthly_from,
	shift_period,
	strip_company_suffix,
	validate_period,
)

ROLES = ("CnB", "System Manager")
QUEUE_THRESHOLD = 150

IDENT_COLUMNS = {
	"pay_run": ("pay run", "pay run id", "dot chi tra", "dot"),
	"period": ("ky luong", "ky", "period", "thang"),
	"period_from": ("period from", "tu ngay"),
	"period_to": ("period to", "den ngay"),
	"pay_date": ("pay date", "ngay tra luong", "ngay thanh toan"),
	"employee": ("msnv", "ma nv", "ma nhan vien", "employee", "employee id"),
	"employee_name": ("ho ten", "ho va ten", "ten", "employee name", "full name"),
	"department": ("dept", "department", "phong ban"),
	"section": ("custom_section", "section"),
	"group": ("custom_group", "group", "to"),
	"note": ("note", "notes", "ghi chu", "remark", "remarks"),
}
IGNORED_COLUMNS = ("stt", "no", "no.", "#", "designation", "chuc danh", "chuc vu")
TEMPLATE_IDENT = (
	"No.", "Period", "Period From", "Period To", "Pay Date", "Employee", "Employee Name",
	"Designation", "Department", "Section", "Group", "Note",
)
RUN_TEMPLATE_IDENT = ("No.", "Pay Run", "Employee", "Employee Name", "Designation", "Department", "Section", "Group", "Note")
# Monthly payslips only: a Pay Run payslip may share the period (16/12/2026).
MONTHLY = {"pay_run": ("is", "not set")}
RUN_NOTIFICATION = "PAYSLIP_RUN_PUBLISHED"
NOTE_MAX = 1000
CODE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)(?=\s|$|/|\(|-)")
PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")
QTY_LABELS = {"Day": "Days", "Hour": "Hours"}
# On the _norm()-ed header, when it is not exactly a field label: "<code> Day(s)/Hour(s)"
# alone, or "- Days" at the END (older files) - never a bare "days" inside a name:
# "1.1 Standard Working Days" is not a days column.
QTY_RE = re.compile(r"^\d+(?:\.\d+)*\s+(?:days?|hours?)$|-\s*(?:days?|hours?)\s*$|unit\s*/\s*dvt|\bdvt\b")


def amount_header(line):
	"""Template header of a line: "<code> <English label>"."""
	return f"{line.code} {line.label_en}".strip()


def qty_header(line):
	"""Template header of the Unit/ĐVT number of a line: "1.2 Days" / "2.1 Hours"."""
	return f"{line.code} {QTY_LABELS.get(line.quantity_unit, 'Days')}"


def _check_role():
	frappe.only_for(ROLES)


def _norm(text):
	text = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D")
	text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
	return re.sub(r"\s+", " ", text).strip().lower()


def _run(pay_run):
	"""The TIQN Payslip Run row, or a clear error."""
	row = frappe.db.get_value(
		pss.RUN_DT, pay_run, ["name", "title_vi", "title_en", "period", "pay_date", "structure"], as_dict=True
	) if pay_run else None
	if not row:
		frappe.throw(_("Pay Run {0} does not exist.").format(pay_run or "-"))
	return row


def scope_filters(period=None, pay_run=None):
	"""Filters of one period's MONTHLY payslips, or of one pay run's payslips."""
	if pay_run:
		return {"pay_run": _run(pay_run).name}
	try:
		return {"period": validate_period(period), **MONTHLY}
	except frappe.ValidationError:
		frappe.throw(_("Period must look like YYYY-MM."))


def scope_run(scope):
	"""The Pay Run id of a scope_filters() result, None for monthly (its pay_run is a filter)."""
	run = scope.get("pay_run")
	return run if isinstance(run, str) else None


def report_scope(value):
	"""Pay Period filter of the payslip reports / PDF dialog: "YYYY-MM" = that period's
	monthly payslips, anything else = a Pay Run id (it always has letters)."""
	value = (value or "").strip()
	if PERIOD_RE.match(value):
		return scope_filters(period=value)
	return scope_filters(pay_run=value)


def run_options(limit=50):
	"""Pay runs, latest pay date first: [{value, label, period, pay_date}]."""
	return [
		{"value": r.name, "label": f"{r.title_vi} ({r.name})", "period": r.period, "pay_date": str(r.pay_date)}
		for r in frappe.get_all(
			pss.RUN_DT, fields=["name", "title_vi", "period", "pay_date"], order_by="pay_date desc", limit=limit
		)
	]


def scope_label(period=None, pay_run=None):
	return pay_run if pay_run else period_label(period)


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------
@frappe.whitelist(methods=["GET"])
def get_template_periods():
	"""Periods offered by the "Download Template" dialog: the current one and the 12
	before it. Default = the last period that has ENDED (the one HR is computing)."""
	_check_role()
	current = period_of_date(today())
	out = []
	for i in range(13):
		p = shift_period(current, -i)
		start, end = period_bounds(p)
		out.append(
			{
				"value": p,
				"label": f"{period_label(p)} ({formatdate(start)} - {formatdate(end)})",
				"from_date": str(start),
				"to_date": str(end),
			}
		)
	day = resigned_monthly_from(current)
	return {
		"default": shift_period(current, -1),
		"periods": out,
		"resigned_monthly_from_day": day.day if day else 0,
		# Payslip Type = Pay Run (16/12/2026)
		"runs": run_options(),
	}


@frappe.whitelist(methods=["GET"])
def get_report_periods():
	"""Pay Period filter of the payslip reports: the periods that have payslips, newest
	first. Default = the newest one. HR User too: Payslip Period Summary (status only)."""
	frappe.only_for((*ROLES, "HR User"))
	periods = sorted(frappe.get_all("TIQN Payslip", filters=MONTHLY, pluck="period", distinct=True), reverse=True)
	out = []
	for p in periods:
		start, end = period_bounds(p)
		out.append({"value": p, "label": f"{period_label(p)} ({formatdate(start)} - {formatdate(end)})", "sort": p})
	# Pay runs that have payslips (16/12/2026): value = the run id (report_scope), placed
	# by the month of their pay date (just above that month's monthly payslips).
	used = set(frappe.get_all("TIQN Payslip", filters={"pay_run": ("is", "set")}, pluck="pay_run", distinct=True))
	for r in run_options(limit=0):
		if r["value"] in used:
			out.append({"value": r["value"], "label": r["label"], "sort": r["period"] + "-0"})
	out.sort(key=lambda o: o.pop("sort"), reverse=True)
	return {"default": periods[0] if periods else (out[0]["value"] if out else None), "periods": out}


def template_employees(period):
	"""Monthly template: on the payroll until the END of the period. Not those who left
	before or during it (🔴 relieving_date = first day OFF; left during it = final
	settlement, see resigned_employees), not those on maternity leave for the whole
	period (no working day in it), not Attendance Calculation Setting > Exclude Employees.
	Plus those who left from resigned_monthly_from(period) on (paid with the monthly payroll)."""
	start, end = period_bounds(period)
	from_date = resigned_monthly_from(period) or add_days(end, 1)
	return _not_excluded(frappe.db.sql(
		"""
		SELECT e.name, e.employee_name, e.designation, e.department, e.custom_section, e.custom_group,
		       e.date_of_joining, e.relieving_date, e.holiday_list
		FROM `tabEmployee` e
		WHERE (e.date_of_joining IS NULL OR e.date_of_joining <= %(end)s)
		  AND (e.relieving_date IS NULL OR e.relieving_date >= %(from_date)s)
		  AND (e.relieving_date IS NULL OR e.date_of_joining IS NULL OR e.date_of_joining < e.relieving_date)
		  AND NOT EXISTS (
			SELECT 1 FROM `tabEmployee Maternity` m
			WHERE m.employee = e.name
			  AND m.maternity_from_date <= %(start)s AND m.maternity_to_date >= %(end)s
		  )
		ORDER BY e.name
		""",
		{"start": start, "end": end, "from_date": from_date},
		as_dict=True,
	))


def resigned_employees(from_date, to_date):
	"""Resigned template: relieving_date in [from_date, to_date], whatever the period.
	Attendance Calculation Setting > Exclude Employees left out too, and so are those
	whose last working day is the LAST day of a period (relieving_date = the 26th): they
	worked the whole period, so they are on the monthly template (paid on the 5th, still
	within the 14 days) - listing them here too would make a second payslip (26/10/2026).
	Same for those the monthly template takes from resigned_monthly_from on (31/10/2026)."""
	return [
		e for e in _resigned_in_range(from_date, to_date)
		if not _left_at_period_end(e.relieving_date) and not _on_monthly_template(e.relieving_date)
	]


def _on_monthly_template(relieving_date):
	start = resigned_monthly_from(period_of_date(relieving_date))
	return bool(start) and getdate(relieving_date) >= start


def _left_at_period_end(relieving_date):
	last = add_days(relieving_date, -1)
	return getdate(last) == period_bounds(period_of_date(last))[1]


def _resigned_in_range(from_date, to_date):
	return _not_excluded(frappe.db.sql(
		"""
		SELECT name, employee_name, designation, department, custom_section, custom_group,
		       date_of_joining, relieving_date, holiday_list
		FROM `tabEmployee`
		WHERE relieving_date BETWEEN %(from_date)s AND %(to_date)s
		  AND (date_of_joining IS NULL OR date_of_joining < relieving_date)
		ORDER BY relieving_date, name
		""",
		{"from_date": getdate(from_date), "to_date": getdate(to_date)},
		as_dict=True,
	))


def _not_excluded(employees):
	"""Drop Attendance Calculation Setting > Exclude Employees (test codes, people not on
	this payroll) - the same list headcount and attendance leave out."""
	excluded = get_excluded_employee_ids()
	return [e for e in employees if e.name not in excluded]


def template_row(e, period=None):
	"""Period, From, To, Pay Date of one template row. Resigned (no `period`): the
	period of the last working day, cut at relieving_date - 1, paid 14 days after. Left
	during a monthly `period` (resigned_monthly_from): cut the same, paid on the monthly
	pay day - written out, an empty Pay Date would be relieving + 14."""
	if period:
		start, end = period_bounds(period)
		last, pay = end, None
		if e.relieving_date and getdate(e.relieving_date) <= end:
			last, pay = add_days(e.relieving_date, -1), expected_pay_date(period)
	else:
		last = add_days(e.relieving_date, -1)
		period = period_of_date(last)
		start, end = period_bounds(period)
		pay = add_days(e.relieving_date, FINAL_SETTLEMENT_PAY_DAYS)
	first = max(start, getdate(e.date_of_joining)) if e.date_of_joining else start
	return period, first, last, pay


def standard_days(period, holiday_list=None):
	"""Standard working days of a pay period = its days - the weekly offs (Sundays) of the
	Holiday List. Public holidays are paid, so they count (hooks.py "Salary Slip"). The
	WHOLE period, also for those who joined / left during it: the day rate stays the same,
	their actual days (line 1.2) are what drops. Employee.holiday_list is empty at TIQN -> the
	lists covering the period; no list at all -> Sundays."""
	start, end = period_bounds(period)
	lists = [holiday_list] if holiday_list else frappe.get_all(
		"Holiday List", filters={"from_date": ["<=", end], "to_date": [">=", start]}, pluck="name"
	)
	days = [add_days(start, i) for i in range((end - start).days + 1)]
	if not lists:
		return sum(1 for d in days if d.weekday() != 6)
	offs = {
		getdate(d)
		for d in frappe.get_all(
			"Holiday",
			filters={"parent": ["in", lists], "holiday_date": ["between", [start, end]], "weekly_off": 1},
			pluck="holiday_date",
		)
	}
	return sum(1 for d in days if d not in offs)


def _standard_days_column(lines, headers):
	"""Template column of the line carrying Report Column "Standard Days" (1.1), else None."""
	line = next((l for l in lines if l.report_key == "Standard Days"), None)
	if not line:
		return None
	header = qty_header(line) if line.quantity_unit else amount_header(line)
	return headers.index(header) if header in headers else None


def run_template_employees():
	"""Pay Run template (16/12/2026): everyone working on the day it is downloaded - status
	Active, not left yet (🔴 relieving_date = first day OFF) - minus Attendance Calculation
	Setting > Exclude Employees. C&B removes those not entitled and adds others in Excel."""
	return _not_excluded(frappe.db.sql(
		"""
		SELECT name, employee_name, designation, department, custom_section, custom_group
		FROM `tabEmployee`
		WHERE status = 'Active' AND (relieving_date IS NULL OR relieving_date > %(today)s)
		ORDER BY name
		""",
		{"today": getdate(today())},
		as_dict=True,
	))


def _run_template(pay_run, sections, groups, sample=0):
	"""Excel of a Pay Run: Pay Run | Employee ... | Note | the lines of the run's structure.
	`sample`: the first rows get sample numbers (payslip_sample.fill_run), [SAMPLE] in Note."""
	from openpyxl import Workbook
	from openpyxl.styles import Alignment, Font, PatternFill

	run = _run(pay_run)
	lines = pss.structure_lines(run.structure)
	wb = Workbook()
	ws = wb.active
	ws.title = "Payslip"
	headers = list(RUN_TEMPLATE_IDENT)
	for line in lines:
		if line.quantity_unit:
			headers.append(qty_header(line))
		headers.append(amount_header(line))
	ws.append(headers)
	blanks = [None] * (len(headers) - len(RUN_TEMPLATE_IDENT))
	employees = [
		e for e in run_template_employees()
		if (not sections or e.custom_section in sections) and (not groups or e.custom_group in groups)
	]
	for no, e in enumerate(employees, start=1):
		ws.append(
			[no, run.name, e.name, e.employee_name, e.designation, strip_company_suffix(e.department),
			 e.custom_section, e.custom_group, None]
			+ blanks
		)
	if sample and employees:
		from customize_erpnext.employee_portal import payslip_sample

		payslip_sample.fill_run(ws, lines, employees, headers, run, amount_header)
	for cell in ws[1]:
		cell.font = Font(bold=True)
		cell.fill = PatternFill("solid", fgColor="DDEBF7")
		cell.alignment = Alignment(wrap_text=True, vertical="top")
	ws.row_dimensions[1].height = 60
	for i in range(1, len(headers) + 1):
		ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 16
	# No. | Pay Run | Employee | Name | Designation | Dept | Section | Group | Note
	for letter, width in zip("ABCDEFGHI", (6, 13, 11, 26, 10, 10, 9, 9, 10)):
		ws.column_dimensions[letter].width = width
	ws.freeze_panes = ws.cell(row=2, column=RUN_TEMPLATE_IDENT.index("Employee Name") + 2).coordinate
	for row in ws.iter_rows(min_row=2, max_row=max(ws.max_row, 1000)):
		row[1].number_format = row[2].number_format = "@"
	out = io.BytesIO()
	wb.save(out)
	what = run.name + (" SAMPLE" if sample else "")
	for picked, many in ((sections, "Sections"), (groups, "Groups")):
		if picked:
			what += " " + (_safe_name(picked[0]) if len(picked) == 1 else f"{len(picked)} {many}")
	frappe.response["filename"] = f"Payslip {what} {now_datetime().strftime('%y%m%d %H%M%S')}.xlsx"
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["type"] = "binary"


@frappe.whitelist(methods=["GET"])
def download_template(period=None, resigned=0, from_date=None, to_date=None, sections=None, groups=None, sample=0, pay_run=None):
	"""Excel template, employee columns filled in - HR only types the numbers.
	`period`: monthly template. `resigned` + `period` (+ optional from/to inside it, empty =
	the whole period): employees whose relieving date falls in that range - every row then
	belongs to `period` (26/10/2026: the range can no longer span periods).
	`sections` / `groups` (03/12/2026): only employees whose Section / Group is in the list
	(both given = both must match; empty = everyone).
	`sample` (05/12/2026): the first rows get sample numbers (payslip_sample) - marked
	[SAMPLE] in Note and refused by parse_upload.
	`pay_run` (16/12/2026): the template of that TIQN Payslip Run (_run_template).
	Neither: header + one example row."""
	_check_role()
	resigned, sample = cint(resigned), cint(sample)
	sections, groups = _str_list(sections), _str_list(groups)
	if pay_run:
		return _run_template(pay_run, sections, groups, sample)
	from openpyxl import Workbook
	from openpyxl.styles import Alignment, Font, PatternFill

	if period or resigned:
		try:
			period = validate_period(period)
		except frappe.ValidationError:
			frappe.throw(_("Period must look like YYYY-MM."))
	if resigned:
		start, end = period_bounds(period)
		from_date = getdate(from_date) if from_date else start
		to_date = getdate(to_date) if to_date else end
		if not start <= from_date <= to_date <= end:
			frappe.throw(
				_("The relieving date range must be inside period {0} ({1} - {2}), From <= To.").format(
					period_label(period), formatdate(start), formatdate(end)
				)
			)

	if period or resigned:
		_structure, lines = pss.period_structure_lines(period)
	else:
		latest = frappe.db.get_value(pss.STRUCTURE_DT, pss.MONTHLY_STRUCTURE, "name", order_by="valid_from desc")
		if not latest:
			frappe.throw(_("Create a Payslip Structure first."))
		lines = pss.structure_lines(latest)

	wb = Workbook()
	ws = wb.active
	ws.title = "Payslip"
	headers = list(TEMPLATE_IDENT)
	for line in lines:
		if line.quantity_unit:
			headers.append(qty_header(line))
		headers.append(amount_header(line))
	ws.append(headers)
	blanks = [None] * (len(headers) - len(TEMPLATE_IDENT))
	if period or resigned:
		employees = resigned_employees(from_date, to_date) if resigned else template_employees(period)
		if sections or groups:
			employees = [
				e for e in employees
				if (not sections or e.custom_section in sections) and (not groups or e.custom_group in groups)
			]
		# Standard working days filled in (user, 31/10/2026): the same for everyone of a
		# period / Holiday List, HR only checks it.
		std_col, std_cache = _standard_days_column(lines, headers), {}
		for no, e in enumerate(employees, start=1):
			row_period, first, last, pay = template_row(e, None if resigned else period)
			values = list(blanks)
			if std_col is not None:
				key = (row_period, e.holiday_list)
				if key not in std_cache:
					std_cache[key] = standard_days(*key)
				values[std_col - len(TEMPLATE_IDENT)] = std_cache[key]
			ws.append(
				[no, row_period, first, last, pay, e.name, e.employee_name, e.designation,
				 strip_company_suffix(e.department), e.custom_section, e.custom_group, None]
				+ values
			)
		if sample and employees:
			from customize_erpnext.employee_portal import payslip_sample

			payslip_sample.fill(ws, lines, employees, headers, len(TEMPLATE_IDENT), amount_header, qty_header)
	else:
		example_from, example_to = period_bounds("2026-10")
		ws.append([1, "2026-10", example_from, example_to, None, "TIQN-0001", "", "", "", "", "", ""] + blanks)
	bold = Font(bold=True)
	fill = PatternFill("solid", fgColor="DDEBF7")
	for cell in ws[1]:
		cell.font = bold
		cell.fill = fill
		cell.alignment = Alignment(wrap_text=True, vertical="top")
	ws.row_dimensions[1].height = 60
	for i in range(1, len(headers) + 1):
		ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 14 if i > len(TEMPLATE_IDENT) else 16
	# No. | Period | From | To | Pay Date | Employee | Name | Designation | Dept | Section | Group | Note
	for letter, width in zip("ABCDEFGHIJKL", (6, 9, 11, 11, 11, 11, 26, 10, 10, 9, 9, 10)):
		ws.column_dimensions[letter].width = width
	# Frozen up to Employee Name (27/10/2026): who the row is stays in view while scrolling.
	ws.freeze_panes = ws.cell(row=2, column=TEMPLATE_IDENT.index("Employee Name") + 2).coordinate
	# Period and Employee must stay text, or Excel turns "10-2026" into a date and
	# "0148" into 148; Period From / To and Pay Date are real dates.
	for row in ws.iter_rows(min_row=2, max_row=max(ws.max_row, 1000)):
		row[1].number_format = row[5].number_format = "@"
		row[2].number_format = row[3].number_format = row[4].number_format = "dd/mm/yyyy"

	out = io.BytesIO()
	wb.save(out)
	if period or resigned:
		# Holds the employee list of that moment: data file -> time stamp (app-wide rule).
		what = f"{period} Resigned {from_date.strftime('%y%m%d')}-{to_date.strftime('%y%m%d')}" if resigned else period
		for picked, many in ((sections, "Sections"), (groups, "Groups")):
			if picked:
				what += " " + (_safe_name(picked[0]) if len(picked) == 1 else f"{len(picked)} {many}")
		if sample:
			what += " SAMPLE"
		filename = f"Payslip {what} {now_datetime().strftime('%y%m%d %H%M%S')}.xlsx"
	else:
		filename = "payslip_template.xlsx"
	frappe.response["filename"] = filename
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["type"] = "binary"


def _str_list(value):
	"""A JSON list / one value / list from the client -> [unique non-empty strings]."""
	if isinstance(value, str):
		value = frappe.parse_json(value) if value.strip().startswith("[") else [value]
	return list(dict.fromkeys(str(v) for v in (value or []) if v))


def _safe_name(value):
	return re.sub(r'[\\/:*?"<>|]+', "-", value).strip()


# ---------------------------------------------------------------------------
# Parse + validate
# ---------------------------------------------------------------------------
def _read_rows(file_url):
	from openpyxl import load_workbook

	file_doc = frappe.get_doc("File", {"file_url": file_url})
	if not (file_doc.file_name or "").lower().endswith(".xlsx"):
		frappe.throw(_("Please upload an .xlsx file."))
	wb = load_workbook(io.BytesIO(file_doc.get_content()), read_only=True, data_only=True)
	ws = wb.worksheets[0]
	return [list(r) for r in ws.iter_rows(values_only=True)]


def _find_header(rows):
	for i, row in enumerate(rows[:20]):
		names = {_norm(c) for c in row if c not in (None, "")}
		if names & set(IDENT_COLUMNS["employee"]):
			return i
	frappe.throw(_("Could not find the header row. It must contain an MSNV column."))


def _map_columns(header, lines, structure, run=None):
	"""mapping["components"] = {column index: (line, "amount" | "quantity", is_qty)}."""
	by_code = {line.code: line for line in lines}
	mapping = {"ident": {}, "components": {}}
	errors, seen = [], {}
	for idx, raw in enumerate(header):
		if raw in (None, ""):
			continue
		norm = _norm(raw)
		ident = next((k for k, names in IDENT_COLUMNS.items() if norm in names), None)
		if ident and ident not in mapping["ident"]:
			mapping["ident"][ident] = idx
			continue
		if norm in IGNORED_COLUMNS:
			continue
		m = CODE_RE.match(str(raw))
		line = by_code.get(m.group(1)) if m else None
		if not line:
			errors.append(_("Column \"{0}\" does not match any line of Payslip Structure {1}.").format(raw, structure or "-"))
			continue
		# "1.2 Days" (Unit/ĐVT number) vs "1.1 Standard Working Days" (a days-only line,
		# despite the "Days"). Older files: "<bilingual label> - Days" or "Unit/ĐVT" (QTY_RE).
		if line.quantity_unit and norm == _norm(qty_header(line)):
			is_qty = True
		elif norm == _norm(amount_header(line)):
			is_qty = False
		else:
			is_qty = bool(QTY_RE.search(norm))
		if is_qty and not line.quantity_unit:
			errors.append(_("Column \"{0}\": line {1} has no Unit/ĐVT column.").format(raw, line.code))
			continue
		key = (line.code, is_qty)
		if key in seen:
			errors.append(_("Columns \"{0}\" and \"{1}\" are both line {2}.").format(seen[key], raw, line.code))
			continue
		seen[key] = raw
		target = "quantity" if is_qty or line.unit != "VND" else "amount"
		mapping["components"][idx] = (line, target, is_qty)
	for required in ("pay_run", "employee") if run else ("period", "employee"):
		if required not in mapping["ident"]:
			errors.append(_("Missing column {0}.").format({"period": "Kỳ lương", "employee": "MSNV", "pay_run": "Pay Run"}[required]))
	missing = [amount_header(line) for line in lines if (line.code, False) not in seen]
	missing += [qty_header(line) for line in lines if line.quantity_unit and (line.code, True) not in seen]
	return mapping, errors, missing


def _file_structure(rows, h):
	"""(structure, lines, error, run) of the file. Monthly: its periods must share one
	structure. A Pay Run column (16/12/2026): one existing run for the whole file, its
	structure."""
	header = rows[h]

	def col_of(key):
		return next((i for i, raw in enumerate(header) if raw not in (None, "") and _norm(raw) in IDENT_COLUMNS[key]), None)

	run_col = col_of("pay_run")
	if run_col is not None:
		if col_of("period") is not None:
			return None, [], _("A payslip file has a Pay Run column or a Period column, not both."), None
		ids = sorted({
			str(r[run_col]).strip().upper() for r in rows[h + 1 :] if run_col < len(r) and r[run_col] not in (None, "")
		})
		if not ids:
			return None, [], _("The Pay Run column is empty."), None
		if len(ids) > 1:
			return None, [], _("The file mixes pay runs ({0}). Upload one file per pay run.").format(", ".join(ids)), None
		if not frappe.db.exists(pss.RUN_DT, ids[0]):
			return None, [], _("Pay Run {0} does not exist. Create it first (TIQN Payslip Run).").format(ids[0]), None
		run = _run(ids[0])
		return run.structure, pss.structure_lines(run.structure), None, run
	col = col_of("period")
	if col is None:
		return None, [], _("Missing column {0}.").format("Kỳ lương"), None
	periods = sorted({p for p in (parse_period_cell(r[col]) if col is not None and col < len(r) else None for r in rows[h + 1 :]) if p})
	if not periods:
		return None, [], None, None  # the rows report the unreadable periods
	found = {}
	for p in periods:
		found.setdefault(pss.structure_for_period(p), []).append(p)
	if None in found:
		return None, [], _("No Payslip Structure covers period(s) {0}. Create one first.").format(", ".join(found[None])), None
	if len(found) > 1:
		return None, [], _("The file mixes periods of different Payslip Structures ({0}). Upload one file per structure.").format(
			"; ".join(f"{s}: {', '.join(ps)}" for s, ps in found.items())
		), None
	structure = next(iter(found))
	return structure, pss.structure_lines(structure), None, None


def _resolve_employee(value, cache):
	text = str(value or "").strip()
	if isinstance(value, float) and value.is_integer():
		text = str(int(value))
	if not text:
		return None
	if text in cache:
		return cache[text]
	name = text if frappe.db.exists("Employee", text) else None
	if not name and text.isdigit():
		guess = f"TIQN-{int(text):04d}"
		name = guess if frappe.db.exists("Employee", guess) else None
	cache[text] = name
	return name


def _date_cell(value):
	"""A Period From / To cell -> date, None when empty, False when unreadable."""
	if value in (None, ""):
		return None
	try:
		return getdate(value)
	except Exception:
		return False


def _number(value):
	if value in (None, ""):
		return 0.0, True
	if isinstance(value, (int, float)):
		return float(value), True
	text = str(value).strip().replace(",", "")
	try:
		return float(text), True
	except ValueError:
		return None, False


def parse_upload(file_url):
	rows = _read_rows(file_url)
	if not rows:
		frappe.throw(_("The file is empty."))
	h = _find_header(rows)
	structure, lines, structure_error, run = _file_structure(rows, h)
	if not structure and not structure_error:
		structure_error = _("Cannot read any period in the Period column (MM-YYYY, e.g. 10-2026).")
	if structure_error:
		# Without the structure every line column would also be "unknown" - report the cause only.
		return {"structure": None, "pay_run": None, "header_errors": [structure_error], "missing_components": [], "rows": [],
			"periods": [], "error_count": 1, "warning_count": 0}
	mapping, header_errors, missing_components = _map_columns(rows[h], lines, structure, run)

	result = {
		"structure": structure,
		# Pay Run file (16/12/2026): every row goes to this run; None = monthly payslips.
		"pay_run": run.name if run else None,
		"pay_run_title": run.title_vi if run else None,
		"header_errors": header_errors,
		"missing_components": missing_components,
		"rows": [],
		"periods": [],
		"error_count": 0,
		"warning_count": 0,
	}
	if header_errors:
		result["error_count"] = len(header_errors)
		return result

	ident = mapping["ident"]
	emp_cache, seen = {}, {}
	employees = {}
	existing = {}

	for offset, row in enumerate(rows[h + 1 :], start=h + 2):
		def cell(key):
			idx = ident.get(key)
			return row[idx] if idx is not None and idx < len(row) else None

		raw_emp = cell("employee")
		if raw_emp in (None, ""):
			continue
		errors, warnings = [], []
		if run:  # Pay Run file: the run's period, no From / To / Pay Date of its own
			period = run.period
			if str(cell("pay_run") or "").strip().upper() != run.name:
				errors.append(_("Pay Run must be {0} on every row.").format(run.name))
		else:
			period = parse_period_cell(cell("period"))
			if not period:
				errors.append(_("Cannot read the period \"{0}\" - use MM-YYYY, e.g. 10-2026.").format(cell("period") or ""))
		employee = _resolve_employee(raw_emp, emp_cache)
		if not employee:
			errors.append(_("Employee {0} does not exist.").format(raw_emp))
		dates = {}
		for key, label in (("period_from", "Period From"), ("period_to", "Period To"), ("pay_date", "Pay Date")):
			given = None if run else _date_cell(cell(key))
			if given is False:
				errors.append(_("{0}: cannot read the date \"{1}\".").format(_(label), cell(key)))
				given = None
			dates[key] = given
		# Free text for the whole payslip (27/10/2026). Empty / no column = no note: like the
		# amounts, nothing is kept from an earlier upload.
		note = str(cell("note") or "").strip() or None
		if note and len(note) > NOTE_MAX:
			errors.append(_("Note is longer than {0} characters.").format(NOTE_MAX))
		if note and note.startswith("[SAMPLE]"):
			errors.append(_("Sample row of the template: type the real numbers and clear the Note."))
		if period and not run:
			start, end = period_bounds(period)
			first, last = dates["period_from"] or start, dates["period_to"] or end
			if not start <= first <= last <= end:
				errors.append(
					_("Period From / To must be inside period {0} ({1} - {2}).").format(period, formatdate(start), formatdate(end))
				)

		values = {}
		for idx, (line, target, is_qty) in mapping["components"].items():
			raw = row[idx] if idx < len(row) else None
			value, ok = _number(raw)
			if not ok:
				label = qty_header(line) if is_qty else line.code
				errors.append(_("{0}: \"{1}\" is not a number.").format(label, raw))
				continue
			values.setdefault(line.code, {})[target] = value
		snapshot = pss.make_snapshot(lines, values)
		net_pay = pss.key_values(snapshot)["net_pay"]
		if period:
			errors += pss.absurd_errors(snapshot, None if run else period)
		if net_pay < 0:
			warnings.append(_("Net salary is negative."))

		label = run.name if run else period_label(period) if period else ""
		if employee and period:
			key = (employee, period)
			if key in seen:
				errors.append(_("Duplicate of row {0} (same employee and period).").format(seen[key]))
			seen[key] = offset
			if key not in existing:
				existing[key] = frappe.db.get_value(
					"TIQN Payslip",
					{"employee": employee, **({"pay_run": run.name} if run else {"period": period, **MONTHLY})},
					["status", "import_batch", "modified", "period_from", "period_to", "pay_date", "note", "structure"],
					as_dict=True,
				) or frappe._dict()
			old = existing[key]
			if old.structure and structure and old.structure != structure:
				errors.append(
					_("The {0} payslip uses Payslip Structure {1}, this file {2}. Delete or withdraw it first.").format(
						label, old.structure, structure
					)
				)
			if old.status == "Published":
				errors.append(_("The {0} payslip is already published. Withdraw it first.").format(label))
			elif old.status:
				# Draft / Withdrawn would be replaced silently - e.g. a resigned file imported
				# over the monthly one. HR confirms like any other warning (26/10/2026).
				warnings.append(
					_("Overwrites the existing {0} payslip of {1} (batch {2}, saved {3}).").format(
						_(old.status, context="Payslip"), label, old.import_batch or "-", format_datetime(old.modified)
					)
				)
				for field, label in (("period_from", "Period From"), ("period_to", "Period To"), ("pay_date", "Pay Date")):
					if dates.get(field) and old.get(field) and getdate(dates[field]) != getdate(old[field]):
						warnings.append(
							_("{0}: {1} now, {2} in the file.").format(_(label), formatdate(old[field]), formatdate(dates[field]))
						)
				if (old.note or None) != note:
					warnings.append(_("Note: \"{0}\" now, \"{1}\" in the file.").format(old.note or "-", note or "-"))

		if employee:
			if employee not in employees:
				employees[employee] = frappe.db.get_value(
					"Employee", employee, ["employee_name", "status", "relieving_date"], as_dict=True
				)
			emp = employees[employee]
			name_in_file = str(cell("employee_name") or "").strip()
			if name_in_file and _norm(name_in_file) != _norm(emp.employee_name):
				warnings.append(_("Name in file \"{0}\" differs from ERP \"{1}\".").format(name_in_file, emp.employee_name))
			if run:
				if emp.relieving_date and getdate(emp.relieving_date) <= getdate(run.pay_date):
					warnings.append(_("Employee left on {0}, before the pay date of {1}.").format(formatdate(emp.relieving_date), run.name))
			elif period and emp.relieving_date and getdate(emp.relieving_date) <= period_bounds(period)[0]:
				warnings.append(_("Employee left on {0}, before this period started.").format(emp.relieving_date))
			elif dates["period_to"] and emp.relieving_date and getdate(dates["period_to"]) >= getdate(emp.relieving_date):
				# Monthly file downloaded before the relieving date was entered: the controller
				# keeps the file's Period To, so it would stay past the last working day (26/10/2026).
				warnings.append(
					_("Employee left on {0} (last working day {1}), but Period To in the file is {2}.").format(
						formatdate(emp.relieving_date),
						formatdate(add_days(emp.relieving_date, -1)),
						formatdate(dates["period_to"]),
					)
				)

		result["rows"].append(
			{
				"row": offset,
				"employee": employee,
				"employee_raw": str(raw_emp),
				"employee_name": str(cell("employee_name") or "").strip() or None,
				# Department / Section / Group columns are only for reading: the payslip takes
				# them from the Employee record (07/12/2026).
				"note": note,
				"period": period,
				**dates,
				"net_pay": net_pay,
				"values": values,
				"errors": errors,
				"warnings": warnings,
				"existing_status": (existing.get((employee, period)) or {}).get("status") if employee and period else None,
			}
		)
		result["error_count"] += len(errors)
		result["warning_count"] += len(warnings)

	result["periods"] = [] if run else sorted({r["period"] for r in result["rows"] if r["period"]})
	if not result["rows"]:
		result["header_errors"].append(_("No employee rows found under the header."))
		result["error_count"] += 1
	return result


@frappe.whitelist(methods=["POST"])
def preview_upload(file_url):
	_check_role()
	data = parse_upload(file_url)
	# The page shows a summary; the full component list per row is not needed there.
	for r in data["rows"]:
		r["component_count"] = len(r.pop("values"))
	return data


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
@frappe.whitelist(methods=["POST"])
def import_upload(file_url, confirm_warnings=0):
	_check_role()
	data = parse_upload(file_url)
	if data["error_count"]:
		frappe.throw(_("The file still has {0} error(s). Fix them and upload again.").format(data["error_count"]))
	if data["warning_count"] and not cint(confirm_warnings):
		frappe.throw(_("Please confirm the warnings before importing."))

	batch = "UP-" + now_datetime().strftime("%Y%m%d-%H%M%S")
	if len(data["rows"]) > QUEUE_THRESHOLD:
		frappe.enqueue(
			_import_rows,
			queue="long",
			timeout=1800,
			rows=data["rows"],
			batch=batch,
			file_url=file_url,
			user=frappe.session.user,
			structure=data["structure"],
			pay_run=data.get("pay_run"),
		)
		return {"queued": True, "batch": batch, "rows": len(data["rows"])}
	count = _import_rows(data["rows"], batch, file_url, frappe.session.user, data["structure"], data.get("pay_run"))
	return {"queued": False, "batch": batch, "rows": count}


def _import_rows(rows, batch, file_url, user, structure, pay_run=None):
	count = 0
	lines = pss.structure_lines(structure)
	for r in rows:
		scope = {"pay_run": pay_run} if pay_run else {"period": r["period"], **MONTHLY}
		name = frappe.db.get_value("TIQN Payslip", {"employee": r["employee"], **scope})
		doc = frappe.get_doc("TIQN Payslip", name) if name else frappe.new_doc("TIQN Payslip")
		if doc.status == "Published":
			# Re-checked here: it may have been published between preview and import.
			frappe.throw(_("{0} {1} is already published.").format(r["employee"], pay_run or r["period"]))
		if pay_run and not name:
			doc.pay_run = pay_run
		# A Withdrawn payslip was published once: employees may have opened it. Keep it
		# Withdrawn (Publish takes Withdrawn too) - the page shows it was published before.
		was_published = doc.status == "Withdrawn"
		doc.update(
			{
				"employee": r["employee"],
				"employee_name": r["employee_name"] or frappe.db.get_value("Employee", r["employee"], "employee_name"),
				"period": r["period"],
				# Empty = worked out again by the controller (joined / left during the period).
				"period_from": r.get("period_from"),
				"period_to": r.get("period_to"),
				"pay_date": r.get("pay_date"),
				"note": r.get("note"),
				"status": "Withdrawn" if was_published else "Draft",
				"import_batch": batch,
			}
		)
		# The structure's lines + the file's numbers; a line missing from the file is 0,
		# never left over from an earlier upload.
		doc.structure = structure
		doc.lines_json = pss.dump_snapshot(pss.make_snapshot(lines, r["values"]))
		doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)
		count += 1
	_delete_upload_file(file_url)
	if frappe.flags.in_test:
		return count
	frappe.db.commit()
	frappe.publish_realtime(
		"payslip_import_done", {"batch": batch, "rows": count}, user=user, after_commit=True
	)
	return count


def _delete_upload_file(file_url):
	"""The uploaded workbook holds every salary of the period - do not leave it in File."""
	for name in frappe.get_all("File", {"file_url": file_url}, pluck="name"):
		frappe.delete_doc("File", name, ignore_permissions=True, force=True)


@frappe.whitelist(methods=["POST"])
def discard_upload(file_url):
	_check_role()
	_delete_upload_file(file_url)


# ---------------------------------------------------------------------------
# Publish / withdraw
# ---------------------------------------------------------------------------
@frappe.whitelist(methods=["GET"])
def get_period_summary():
	_check_role()
	# One row per period of monthly payslips, and one per Pay Run (16/12/2026, `pay_run` set).
	rows = frappe.db.sql(
		"""
		SELECT period, IFNULL(pay_run, '') AS pay_run, status, COUNT(*) AS n, SUM(net_pay) AS net_total,
		       COUNT(first_viewed_on) AS viewed, SUM(final_settlement) AS final_settlement,
		       MAX(published_on) AS published_on, MAX(modified) AS modified
		FROM `tabTIQN Payslip`
		GROUP BY period, IFNULL(pay_run, ''), status
		ORDER BY period DESC, IFNULL(pay_run, '') DESC
		""",
		as_dict=True,
	)
	runs = {
		r.name: r
		for r in frappe.get_all(pss.RUN_DT, fields=["name", "title_vi", "pay_date"], filters={"name": ("in", [x.pay_run for x in rows if x.pay_run] or [""])})
	}
	periods = {}
	for r in rows:
		run = runs.get(r.pay_run) if r.pay_run else None
		p = periods.setdefault(
			(r.period, r.pay_run),
			{"period": r.period, "pay_run": r.pay_run or None, "pay_run_title": run.title_vi if run else None,
			 "pay_date": run.pay_date if run else None,
			 "Draft": 0, "Published": 0, "Withdrawn": 0, "net_total": 0, "published_on": None, "viewed": 0,
			 "withdrawn_viewed": 0, "final_settlement": 0},
		)
		p[r.status] = r.n
		p["final_settlement"] += cint(r.final_settlement)
		if r.status == "Published":
			# Employees who opened their (currently published) payslip at least once.
			p["viewed"] = cint(r.viewed)
		elif r.status == "Withdrawn":
			# Shown before "Delete Payslips": withdrawn payslips some employees already read.
			p["withdrawn_viewed"] = cint(r.viewed)
		p["net_total"] += flt(r.net_total)
		if r.published_on and (not p["published_on"] or r.published_on > p["published_on"]):
			p["published_on"] = r.published_on
	out = []
	for p in periods.values():
		p["from_date"], p["to_date"] = (None, None) if p["pay_run"] else period_bounds(p["period"])
		out.append(p)
	return out


@frappe.whitelist(methods=["GET"])
def get_config_errors():
	"""Shown on the Payslip Upload page: the period HR is about to compute (the last one
	that ended) has no Payslip Structure - the template and the upload would refuse it."""
	_check_role()
	period = shift_period(period_of_date(today()), -1)
	if pss.structure_for_period(period):
		return []
	return [_("No Payslip Structure covers period {0} yet. Create one before downloading the template.").format(period)]


@frappe.whitelist(methods=["POST"])
def publish_period(period=None, pay_run=None):
	"""Publish every Draft / Withdrawn payslip of `period`, then ONE company-wide
	notification for the period (shown only to employees with a published payslip).
	Final settlements (left during the period, paid separately) alone send none: HR
	tells those people directly; the notification belongs to the monthly payroll.
	When the period's notification already exists (late payslips published later), the
	newly published monthly payslips get a personal one instead - the old row may already
	count as read for them.
	`pay_run` (16/12/2026): the payslips of that TIQN Payslip Run instead; notification
	PAYSLIP_RUN_PUBLISHED titled with the run (released Mini App builds show it as text)."""
	_check_role()
	rows = frappe.get_all(
		"TIQN Payslip",
		filters={**scope_filters(period, pay_run), "status": ["in", ["Draft", "Withdrawn"]]},
		fields=["name", "employee", "final_settlement"],
	)
	_check_structure(rows, period, pay_run)
	_set_published(rows)
	monthly = [r.employee for r in rows if not r.final_settlement]
	notified = False
	if monthly:
		kind, target, title_args = _notification_of(period, pay_run)
		if _period_notification(period, pay_run):
			_notify_employees(period, monthly, pay_run)
		else:
			notify_all(kind, "Payslip {0}" if not pay_run else "{0}", "has been published", title_args=title_args, target_id=target)
		notified = True
	return {"published": len(rows), "final_settlement": len(rows) - len(monthly), "notified": notified}


@frappe.whitelist(methods=["POST"])
def withdraw_period(period=None, pay_run=None):
	"""Hide every Published payslip of `period` (or of `pay_run`) from the Mini App (to fix and republish)."""
	_check_role()
	names = frappe.get_all("TIQN Payslip", filters={**scope_filters(period, pay_run), "status": "Published"}, pluck="name")
	for name in names:
		doc = frappe.get_doc("TIQN Payslip", name)
		doc.status = "Withdrawn"
		doc.flags.portal_status_change = True
		doc.save(ignore_permissions=True)
	# A "payslip published" pointing at a withdrawn payslip only leads to "not found".
	# Publishing again creates a fresh one (shown as new). Company-wide AND personal ones.
	kind, target, _args = _notification_of(period, pay_run)
	for n in frappe.get_all("TIQN Portal Notification", filters={"type": kind, "target_id": target}, pluck="name"):
		frappe.delete_doc("TIQN Portal Notification", n, ignore_permissions=True, force=True)
	return {"withdrawn": len(names)}


@frappe.whitelist(methods=["POST"])
def publish_payslips(names):
	"""Publish single payslips (form button / ticked rows of the list), user 30/11/2026.
	Same checks as publish_period, per period. Monthly payslips get a PERSONAL notification:
	the company-wide one of the period, if any, is old news for them. Already Published
	ones are skipped and reported."""
	_check_role()
	rows = _payslip_rows(names)
	todo = [r for r in rows if r.status in ("Draft", "Withdrawn")]
	skipped = [
		_("{0} {1}: already published").format(r.employee, scope_label(r.period, r.pay_run)) for r in rows if r.status == "Published"
	]
	# Per period of monthly payslips, per Pay Run of the others (16/12/2026).
	groups = sorted({(None, r.pay_run) if r.pay_run else (r.period, None) for r in todo}, key=lambda g: (g[0] or "", g[1] or ""))
	in_group = lambda r, g: (r.pay_run == g[1]) if g[1] else (not r.pay_run and r.period == g[0])
	for g in groups:
		_check_structure([r for r in todo if in_group(r, g)], *g)
	_set_published(todo)
	notified = 0
	for g in groups:
		monthly = [r.employee for r in todo if in_group(r, g) and not r.final_settlement]
		if monthly:
			_notify_employees(g[0], monthly, g[1])
			notified += len(monthly)
	return {"published": len(todo), "notified": notified, "skipped": skipped}


@frappe.whitelist(methods=["POST"])
def withdraw_payslips(names):
	"""Withdraw single payslips: only these employees stop seeing them. The company-wide
	notification of the period hides itself for them (it needs a Published payslip); their
	personal one goes. A comment on the payslip records who withdrew it."""
	_check_role()
	rows = _payslip_rows(names)
	todo = [r for r in rows if r.status == "Published"]
	skipped = [
		_("{0} {1}: not published").format(r.employee, scope_label(r.period, r.pay_run)) for r in rows if r.status != "Published"
	]
	for r in todo:
		doc = frappe.get_doc("TIQN Payslip", r.name)
		doc.status = "Withdrawn"
		doc.flags.portal_status_change = True
		doc.save(ignore_permissions=True)
		doc.add_comment("Info", _("Withdrawn by {0}").format(frappe.session.user))
		_drop_personal_notification(r.period, r.employee, r.pay_run)
	return {"withdrawn": len(todo), "skipped": skipped}


def _payslip_rows(names):
	names = frappe.parse_json(names) if isinstance(names, str) else names
	names = list(dict.fromkeys(names or []))
	if not names:
		frappe.throw(_("Pick at least one payslip."))
	rows = frappe.get_all(
		"TIQN Payslip",
		filters={"name": ("in", names)},
		fields=["name", "employee", "period", "pay_run", "status", "final_settlement"],
	)
	missing = set(names) - {r.name for r in rows}
	if missing:
		frappe.throw(_("Payslip not found: {0}").format(", ".join(sorted(missing))))
	return rows


def _check_structure(rows, period=None, pay_run=None):
	"""Every payslip must use the period's Payslip Structure - or its Pay Run's - (upload again otherwise)."""
	expected = _run(pay_run).structure if pay_run else pss.structure_for_period(period)
	period = scope_label(period, pay_run) if pay_run else period
	stale = frappe.get_all(
		"TIQN Payslip",
		filters={"name": ("in", [r.name for r in rows] or [""]), "structure": ("!=", expected or "")},
		pluck="employee",
	)
	if stale:
		frappe.throw(
			_("{0} payslip(s) of {1} do not use its Payslip Structure {2} (e.g. {3}). Upload them again.").format(
				len(stale), period, expected or "-", ", ".join(stale[:5])
			)
		)
	# The structure's lines may have changed after the upload (allowed while none of its
	# payslips is Published, 03/12/2026): those payslips must be uploaded again.
	signature = pss.structural_signature(pss.structure_lines(expected))
	old = [
		ps.employee
		for ps in frappe.get_all(
			"TIQN Payslip", filters={"name": ("in", [r.name for r in rows] or [""])}, fields=["employee", "lines_json"]
		)
		if pss.structural_signature(pss.snapshot_of(ps)) != signature
	]
	if old:
		frappe.throw(
			_("{0} payslip(s) of {1} were uploaded before the lines of Payslip Structure {2} changed (e.g. {3}). Upload them again.").format(
				len(old), period, expected, ", ".join(sorted(old)[:5])
			)
		)


# Employee answer of the previous version - cleared by _set_published.
RESPONSE_FIELDS = (
	"response_status", "confirmed_on", "confirmed_received_on", "confirmed_net_pay", "confirmed_by_account",
	"employee_signature", "confirmation_statement", "questioned_on", "question_count", "confirmation_hash",
	"response_request_ids",
)


def _set_published(rows):
	now = now_datetime()
	for r in rows:
		doc = frappe.get_doc("TIQN Payslip", r.name)
		doc.status = "Published"
		doc.flags.portal_status_change = True
		doc.published_on = now
		doc.published_by = frappe.session.user
		# Publishing again (after Withdraw / re-upload) is a new version: the employee has
		# not seen it yet, so "viewed" starts over (14/12/2026) - and so does the answer
		# (CORRECT + signature / HAS A QUESTION, 1.14.0). The old signature File stays
		# attached and the comments keep the history.
		doc.first_viewed_on = None
		doc.first_viewed_received_on = None
		for field in RESPONSE_FIELDS:
			doc.set(field, None)
		doc.save(ignore_permissions=True)


def _notification_of(period=None, pay_run=None):
	"""(type, target_id, title args) of the "published" notification: the period's
	PAYSLIP_PUBLISHED "Payslip MM/YYYY", or the run's PAYSLIP_RUN_PUBLISHED titled with it."""
	if pay_run:
		return RUN_NOTIFICATION, pay_run, (_run(pay_run).title_vi,)
	return "PAYSLIP_PUBLISHED", period, (period_label(period),)


def _period_notification(period, pay_run=None):
	kind, target, _args = _notification_of(period, pay_run)
	return frappe.db.get_value("TIQN Portal Notification", {"audience": "All", "type": kind, "target_id": target})


def _notify_employees(period, employees, pay_run=None):
	"""One personal "Payslip MM/YYYY" row for these employees. Anyone with a personal row
	of the period no longer sees the company-wide one (notifications.VISIBLE) - no double.
	Their older personal row of the period goes: the new one replaces it. Same per Pay Run."""
	for e in employees:
		_drop_personal_notification(period, e, pay_run)
	kind, target, title_args = _notification_of(period, pay_run)
	notify(employees, kind, "{0}" if pay_run else "Payslip {0}", "has been published", title_args=title_args, target_id=target)


def _drop_personal_notification(period, employee, pay_run=None):
	"""Take `employee` off the personal PAYSLIP_PUBLISHED rows of `period` (or the
	PAYSLIP_RUN_PUBLISHED ones of `pay_run`); a row left with nobody is deleted."""
	kind, target, _args = _notification_of(period, pay_run)
	rows = frappe.get_all(
		"TIQN Portal Notification",
		filters={"audience": "Employees", "type": kind, "target_id": target},
		pluck="name",
	)
	for name in rows:
		doc = frappe.get_doc("TIQN Portal Notification", name)
		keep = [r for r in doc.employees if r.employee != employee]
		if len(keep) == len(doc.employees):
			continue
		if keep:
			doc.set("employees", keep)
			doc.save(ignore_permissions=True)
		else:
			frappe.delete_doc("TIQN Portal Notification", name, ignore_permissions=True, force=True)


@frappe.whitelist(methods=["POST"])
def delete_period(period=None, pay_run=None):
	"""Delete every Draft AND Withdrawn payslip of a period (user, 28/10/2026: a wrong upload,
	or a withdrawn period to redo from scratch). Published ones are never touched - withdraw
	them first. Frappe keeps each deleted payslip in Deleted Document (System Manager can
	restore it). Their notifications went with Withdraw. Over QUEUE_THRESHOLD in the background."""
	_check_role()
	scope = scope_filters(period, pay_run)
	period = pay_run and scope["pay_run"] or scope["period"]  # what the "done" message names
	rows = frappe.get_all(
		"TIQN Payslip",
		filters={**scope, "status": ["in", ["Draft", "Withdrawn"]]},
		fields=["name", "status", "first_viewed_on"],
	)
	names = [r.name for r in rows]
	result = {
		"deleted": len(names),
		"withdrawn": sum(1 for r in rows if r.status == "Withdrawn"),
		"viewed": sum(1 for r in rows if r.first_viewed_on),
	}
	if len(names) > QUEUE_THRESHOLD and not frappe.flags.in_test:
		frappe.enqueue(_delete_payslips, queue="long", timeout=1800, names=names, period=period, user=frappe.session.user)
		return {**result, "queued": True}
	_delete_payslips(names, period, frappe.session.user)
	return {**result, "queued": False}


def _delete_payslips(names, period, user):
	# delete_doc queues one delete_dynamic_links job per document: a whole period (~1.000)
	# overflows the queue (QueueOverloaded, 29/10/2026) and blocks every other job of the
	# site. Do that cleanup (comments, versions... of the payslip) here, in this job.
	from frappe.model.delete_doc import delete_dynamic_links

	enqueue = frappe.enqueue

	def inline_dynamic_links(method, *args, **kwargs):
		if method == "frappe.model.delete_doc.delete_dynamic_links":
			return delete_dynamic_links(kwargs["doctype"], kwargs["name"])
		return enqueue(method, *args, **kwargs)

	frappe.enqueue = inline_dynamic_links
	try:
		for name in names:
			frappe.delete_doc("TIQN Payslip", name, ignore_permissions=True)
	finally:
		frappe.enqueue = enqueue
	if frappe.flags.in_test:
		return
	frappe.db.commit()
	frappe.publish_realtime("payslip_delete_done", {"period": period, "deleted": len(names)}, user=user, after_commit=True)
