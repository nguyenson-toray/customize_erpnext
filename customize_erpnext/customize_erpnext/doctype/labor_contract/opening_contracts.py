# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Opening contracts - plan .claude/plans/opening_balance_contract_salary.md (user 12/12/2026).

HR only has the current salary of the employees at work, no history: salaries and contracts
are tracked from Labor Contract Settings > Tracking Start Date (26/12/2026) on. Each employee
who joined before it gets:
- one opening salary assignment (Contract Salary Tool, effective date filled in by HR);
- one opening contract (here): the contract in force TODAY (user 12/12/2026: "contracts are
  right up to today"; the joining date for someone who has not started yet), Signed, signed on its
  start date, bound to the salary assignment in force on that date (`is_opening`) - a draft
  is accepted (12/12/2026: salaries are drafts for now); the contract's salary follows the
  draft until it is submitted.

The contract is derived from the fixed chain with no gaps - probation (Probation Days) from
the Date of Joining -> 1 year -> 3 years -> indefinite - and checked against the employee's
Employment Type: rows that differ are left for HR to look at (ticked by hand or created on
the form with "Opening Contract" ticked).

Labor Contract List > ⋯ > Create Opening Contracts: preview -> Excel -> create.
"""

import csv
import io
import os

import frappe
from frappe import _
from frappe.utils import add_days, cstr, date_diff, formatdate, getdate, now_datetime

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import (
	CONTRACT,
	NEXT_CONTRACT_TYPE,
	OPENING_ROLES,
	SKIP_MISSING_PROBATION_DAYS,
	_get_employment_type_periods,
	_probation_skip_message,
	classify_probation_days,
	compute_end_date,
	business_today,
	tracking_start_date,
)

LABOR_CONTRACT = "Labor Contract"
SSA = "Salary Structure Assignment"

READY = "Ready"  # derived contract = Employment Type, salary in force: ticked
CHECK = "Check"  # differs from Employment Type (or none): HR decides
ERROR = "Error"  # cannot be created (no salary, no probation period...)
SKIP = "Skip"  # Probation Days empty: title without contract tracking (user 21/10/2026)

ENDS_SOON_DAYS = 30  # flag contracts ending within 30 days from today
SYNC_LIMIT = 20  # more rows -> background job
METHOD = "customize_erpnext.customize_erpnext.doctype.labor_contract.opening_contracts"


def _check_role():
	if not set(frappe.get_roles()) & set(OPENING_ROLES):
		frappe.throw(_("Only an HR Manager can create opening contracts."), frappe.PermissionError)


def _start_date():
	start = tracking_start_date()
	if not start:
		frappe.throw(_("Set the Tracking Start Date in Labor Contract Settings first."))
	return start


def derive_contract(first_type, date_of_joining, on_date, periods=None):
	"""(contract_type, start_date, end_date) in force on `on_date`, walking the chain from the
	probation contract `first_type` starting on the joining date. end_date None = indefinite."""
	periods = periods if periods is not None else _get_employment_type_periods()
	contract_type, start = first_type, getdate(date_of_joining)
	end = compute_end_date(contract_type, start, periods.get(contract_type))
	while end and getdate(end) < on_date:
		next_type = NEXT_CONTRACT_TYPE.get(contract_type)
		if not next_type:
			return None
		contract_type, start = next_type, add_days(end, 1)
		end = compute_end_date(contract_type, start, periods.get(contract_type))
	return contract_type, getdate(start), getdate(end) if end else None


def opening_reference_date(date_of_joining, today=None):
	"""Day the opening contract must be in force on: today, or the joining date when later."""
	today = getdate(today or business_today())
	return max(today, getdate(date_of_joining)) if date_of_joining else today


def _salary_assignments(employees, on_date):
	"""employee -> (SSA in force on `on_date`, first SSA starting after it). Drafts count: the
	opening salaries stay drafts for now, HR fixes them later (user 12/12/2026)."""
	if not employees:
		return {}
	out = {}
	for a in frappe.get_all(
		SSA,
		filters={"employee": ("in", employees), "docstatus": ("<", 2)},
		fields=["name", "employee", "from_date"],
		order_by="from_date asc, docstatus asc, creation asc",
	):
		in_force, later = out.get(a.employee, (None, None))
		if getdate(a.from_date) <= on_date:
			in_force = a
		elif not later:
			later = a
		out[a.employee] = (in_force, later)
	return out


def opening_rows(employees=None):
	"""One row per Active employee who joined before the Tracking Start Date and has no contract yet."""
	start = _start_date()
	conditions = ""
	values = {"start": start}
	if employees:
		conditions = "AND e.name IN %(employees)s"
		values["employees"] = tuple(employees)
	employees_rows = frappe.db.sql(
		f"""
		SELECT e.name AS employee, e.employee_name, e.custom_section AS section, e.custom_group AS `group`,
		       e.designation, e.date_of_joining, e.custom_probation_days AS probation_days, e.employment_type
		FROM `tabEmployee` e
		WHERE e.status = 'Active'
		  AND e.date_of_joining < %(start)s
		  AND NOT EXISTS (
			SELECT 1 FROM `tabLabor Contract` lc WHERE lc.employee = e.name AND lc.document_type = 'Contract'
		  )
		  {conditions}
		ORDER BY e.name
		""",
		values,
		as_dict=True,
	)
	periods = _get_employment_type_periods()
	today = getdate(business_today())
	salaries = _salary_assignments([e.employee for e in employees_rows], start)
	rows = []
	for e in employees_rows:
		row = frappe._dict(e, status=READY, notes=[], ends_soon=0)
		rows.append(row)
		first_type, skip_reason = classify_probation_days(e.probation_days)
		if skip_reason:
			row.status = SKIP if skip_reason == SKIP_MISSING_PROBATION_DAYS else ERROR
			row.notes.append(_probation_skip_message(skip_reason))
			continue
		on_date = opening_reference_date(e.date_of_joining, today)
		derived = derive_contract(first_type, e.date_of_joining, on_date, periods)
		if not derived:
			row.status = ERROR
			row.notes.append(_("Cannot derive the contract in force on {0}.").format(formatdate(on_date)))
			continue
		row.contract_type, row.start_date, row.end_date = derived
		if row.end_date and date_diff(row.end_date, today) <= ENDS_SOON_DAYS:
			row.ends_soon = 1
			row.notes.append(_("Ends on {0}: renew it right away.").format(formatdate(row.end_date)))

		in_force, later = salaries.get(e.employee, (None, None))
		if in_force:
			row.salary_structure_assignment, row.salary_from = in_force.name, in_force.from_date
		else:
			row.status = ERROR
			row.notes.insert(
				0,
				_("Salary assignment {0} starts on {1}, after {2}.").format(
					later.name, formatdate(later.from_date), formatdate(start)
				)
				if later
				else _("No salary assignment: import the salary first (Contract Salary Tool)."),
			)
			continue
		if not e.employment_type:
			row.status = CHECK
			row.notes.insert(0, _("The employee has no Employment Type."))
		elif e.employment_type != row.contract_type:
			row.status = CHECK
			row.notes.insert(0, _("The employee's Employment Type is {0}.").format(_(e.employment_type)))
	for row in rows:
		row.note = " ".join(row.notes)
		del row["notes"]
	return start, rows


@frappe.whitelist()
def get_opening_preview():
	_check_role()
	start, rows = opening_rows()
	return {"tracking_start_date": start, "today": business_today(), "rows": rows}


@frappe.whitelist()
def download_opening_preview():
	"""xlsx of the preview, for HR to look through."""
	_check_role()
	import openpyxl
	from openpyxl.styles import Font, PatternFill

	start, rows = opening_rows()
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = f"{start:%Y%m%d}"
	columns = (
		("employee", _("Employee"), 12), ("employee_name", _("Employee Name"), 26), ("section", _("Section"), 14),
		("group", _("Group"), 14), ("designation", _("Designation"), 20), ("date_of_joining", _("Date of Joining"), 12),
		("probation_days", _("Probation Days"), 9), ("employment_type", _("Employment Type"), 28),
		("contract_type", _("Opening Contract Type"), 28), ("start_date", _("Start Date"), 12),
		("end_date", _("End Date"), 12), ("salary_structure_assignment", _("Salary Assignment"), 20),
		("salary_from", _("Salary From"), 12), ("status", _("Status"), 9), ("note", _("Note"), 60),
	)
	fills = {CHECK: "FFF2CC", ERROR: "F8CBAD", SKIP: "EDEDED"}
	for i, (_key, label, width) in enumerate(columns, start=1):
		cell = ws.cell(1, i, label)
		cell.font = Font(bold=True)
		ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = width
	for r, row in enumerate(rows, start=2):
		for i, (key, _label, _width) in enumerate(columns, start=1):
			value = row.get(key)
			if key in ("employment_type", "contract_type", "status") and value:
				value = _(value)
			cell = ws.cell(r, i, value)
			if key in ("date_of_joining", "start_date", "end_date", "salary_from") and value:
				cell.number_format = "dd/mm/yyyy"
		if row.status in fills:
			for i in range(1, len(columns) + 1):
				ws.cell(r, i).fill = PatternFill("solid", fgColor=fills[row.status])
	ws.freeze_panes = "C2"
	ws.auto_filter.ref = ws.dimensions
	out = io.BytesIO()
	wb.save(out)
	frappe.response["filename"] = f"opening_contracts_{start:%Y%m%d}.xlsx"
	frappe.response["filecontent"] = out.getvalue()
	frappe.response["type"] = "binary"


@frappe.whitelist()
def create_opening_contracts(employees):
	"""Create the opening contracts of the ticked employees (rows re-derived here, never taken
	from the browser). More than SYNC_LIMIT -> background job, result by realtime event."""
	_check_role()
	employees = list(dict.fromkeys(frappe.parse_json(employees) or []))
	if not employees:
		frappe.throw(_("Tick at least one employee."))
	if len(employees) <= SYNC_LIMIT:
		return _create(employees)
	frappe.enqueue(
		f"{METHOD}._create_job",
		queue="long",
		timeout=3600,
		employees=employees,
		user=frappe.session.user,
		enqueue_after_commit=True,
	)
	return {"queued": True, "total": len(employees)}


def _create_job(employees, user):
	result = _create(employees)
	frappe.publish_realtime("labor_contract_opening_complete", result, user=user)


def _create(employees):
	_start, rows = opening_rows(employees)
	rows = {r.employee: r for r in rows}
	created, failed = [], []
	for employee in employees:
		row = rows.get(employee)
		if not row:
			failed.append({"employee": employee, "message": _("Not listed any more: has a contract, left, or joined on/after the Tracking Start Date.")})
			continue
		if row.status not in (READY, CHECK):
			failed.append({"employee": employee, "message": row.note})
			continue
		try:
			doc = frappe.get_doc(
				{
					"doctype": LABOR_CONTRACT,
					"employee": employee,
					"document_type": CONTRACT,
					"contract_type": row.contract_type,
					"start_date": row.start_date,
					"status": "Signed",
					"signed_on": row.start_date,
					"is_opening": 1,
					"salary_structure_assignment": row.salary_structure_assignment,
				}
			).insert()
			frappe.db.commit()
			created.append((employee, doc.name))
		except Exception as exc:
			frappe.db.rollback()
			message = cstr(getattr(exc, "message", None) or exc) or exc.__class__.__name__
			failed.append({"employee": employee, "message": frappe.utils.strip_html(message)})
			frappe.clear_messages()
	log = _write_log(created) if created else None
	return {"created": len(created), "failed": failed, "log": log}


def _write_log(created):
	"""CSV of the contracts created - to undo a run (delete exactly these)."""
	folder = frappe.get_site_path("private", "backups")
	os.makedirs(folder, exist_ok=True)
	path = os.path.join(folder, f"opening_contracts_{now_datetime():%Y%m%d_%H%M%S}.csv")
	with open(path, "w", encoding="utf-8-sig", newline="") as fh:
		writer = csv.writer(fh)
		writer.writerow(["employee", "labor_contract"])
		writer.writerows(created)
	return os.path.basename(path)
