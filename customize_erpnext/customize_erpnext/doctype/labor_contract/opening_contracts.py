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

Labor Contract List > ⋯ > Initial Contract & SSA (Administrator only, user 14/12/2026; the HR
tool "Create Opening Contracts" was removed the same day). One opening contract can also be made on
the form with "Opening Contract" ticked.
"""

import csv
import os
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import add_days, cstr, date_diff, formatdate, getdate, now_datetime

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import (
	CONTRACT,
	NEXT_CONTRACT_TYPE,
	SKIP_MISSING_PROBATION_DAYS,
	_get_employment_type_periods,
	_only_administrator,
	_probation_skip_message,
	excluded_employees,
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


def _salary_lists(employees, ignore=()):
	"""employee -> its salary assignments (draft or submitted), oldest first; `ignore`: names
	about to be deleted."""
	out = {}
	for a in frappe.get_all(
		SSA,
		filters={"employee": ("in", employees or [""]), "docstatus": ("<", 2), "name": ("not in", list(ignore) or [""])},
		fields=["name", "employee", "from_date"],
		order_by="from_date asc, docstatus asc, creation asc",
	):
		out.setdefault(a.employee, []).append(a)
	return out


def opening_rows(employees=None, as_of=None, replace=(), salary_on_contract_start=False, ignore_salaries=()):
	"""One row per Active employee who joined before the Tracking Start Date and has no contract yet.
	`as_of`: the opening contract is the one in force on that day (default today).
	`replace`: contracts about to be deleted (Initial Contract & SSA) - ignored here.
	`salary_on_contract_start`: the salary assignment (draft accepted) must be in force on the
	contract's start date (Initial Contract & SSA), instead of on the Tracking Start Date (Create)."""
	start = _start_date()
	conditions = ""
	values = {"start": start, "excluded": excluded_employees(), "replace": tuple(replace) or ("",)}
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
		  AND e.name NOT IN %(excluded)s
		  AND NOT EXISTS (
			SELECT 1 FROM `tabLabor Contract` lc WHERE lc.employee = e.name AND lc.document_type = 'Contract'
			  AND lc.name NOT IN %(replace)s
		  )
		  {conditions}
		ORDER BY e.name
		""",
		values,
		as_dict=True,
	)
	periods = _get_employment_type_periods()
	today = getdate(as_of or business_today())
	salaries = _salary_assignments([e.employee for e in employees_rows], start)
	all_salaries = _salary_lists([e.employee for e in employees_rows], ignore_salaries) if salary_on_contract_start else {}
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

		if salary_on_contract_start:
			in_force = None
			for a in all_salaries.get(e.employee, ()):
				if getdate(a.from_date) <= row.start_date:
					in_force = a
			if not in_force:
				row.status = ERROR
				row.notes.insert(0, _("No salary assignment (draft accepted) in force on {0}, the contract start.").format(
					formatdate(row.start_date)))
				continue
			row.salary_structure_assignment, row.salary_from = in_force.name, in_force.from_date
		else:
			in_force, later = salaries.get(e.employee, (None, None))
			if not in_force:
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
			row.salary_structure_assignment, row.salary_from = in_force.name, in_force.from_date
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


def _create(employees, rows=None, as_of=None):
	if rows is None:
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
			)
			doc.flags.opening_as_of = as_of
			doc.flags.from_initial_contract_ssa = True
			doc.insert()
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


# ---------------------------------------------------------------------------
# Initial Contract & SSA (user 14/12/2026, Administrator only, switch in Labor Contract Settings):
# sample data for HR to follow - a DRAFT salary assignment with sensible amounts for every employee,
# then the opening contract bound to it. Run again any time (as of a date): sample drafts and opening
# contracts are deleted and made again. Disabled once HR has entered the real data.
# Kept: employees who have left or already have other documents (next contract, appendix), and
# every salary assignment HR has touched (submitted, or a draft last saved by someone else).
# ---------------------------------------------------------------------------
INITIAL_EVENT = "labor_contract_initial_done"
SAMPLE_REASON = "Opening balance - sample data"
SAMPLE_NOTE = "Sample data (Initial Contract & SSA) - HR to replace"
SAMPLE_NOTES = (SAMPLE_NOTE, "Random test data (12/12/2026) - HR to replace")

# grade -> {SSA field: (min, max)} in VND (rounded to 50,000); Worker uses the Salary Scale
SAMPLE_PROFILES = {
	"Sub Leader": {"base": (6_500_000, 8_500_000), "custom_technical_allowance": (500_000, 1_500_000),
		"custom_commuting_allowance": (300_000, 300_000), "custom_attendance_incentive": (1_000_000, 1_000_000),
		"custom_responsibility_incentive": (300_000, 800_000)},
	"Staff": {"base": (6_600_000, 13_000_000), "custom_position_allowance": (0, 1_000_000),
		"custom_commuting_allowance": (300_000, 300_000), "custom_phone_allowance": (0, 300_000),
		"custom_attendance_incentive": (1_000_000, 1_000_000), "custom_work_efficiency_incentive": (0, 1_000_000)},
	"Leader": {"base": (7_500_000, 10_500_000), "custom_position_allowance": (1_000_000, 2_000_000),
		"custom_commuting_allowance": (300_000, 300_000), "custom_phone_allowance": (0, 200_000),
		"custom_attendance_incentive": (1_000_000, 1_000_000), "custom_responsibility_incentive": (800_000, 1_500_000)},
	"Assistant manager": {"base": (17_000_000, 20_000_000), "custom_position_allowance": (2_000_000, 2_600_000),
		"custom_commuting_allowance": (300_000, 300_000), "custom_phone_allowance": (450_000, 450_000),
		"custom_attendance_incentive": (1_000_000, 1_000_000), "custom_responsibility_incentive": (1_500_000, 1_500_000)},
	"Manager": {"base": (21_000_000, 28_000_000), "custom_position_allowance": (3_200_000, 3_900_000),
		"custom_commuting_allowance": (300_000, 300_000), "custom_phone_allowance": (550_000, 700_000),
		"custom_attendance_incentive": (1_000_000, 1_000_000), "custom_responsibility_incentive": (3_000_000, 3_750_000)},
}
# Worker levels: mostly the low ones (as the real ladder)
WORKER_LEVEL_WEIGHTS = {1: 12, 2: 12, 3: 13, 4: 15, 5: 5, 6: 6, 7: 5, 8: 5, 9: 1.5, 10: 1.5, 11: 2, 12: 2,
	13: 2, 14: 1.5, 15: 2, 16: 1.3, 17: 1.2}


@contextmanager
def _inline_dynamic_links():
	"""frappe.delete_doc enqueues one delete_dynamic_links job per document: ~2,000 at once
	overflow the queue ("Too many queued background jobs", 14/12/2026). Run them inline here."""
	from frappe.model import delete_doc as delete_module

	method = "frappe.model.delete_doc.delete_dynamic_links"
	real = frappe.enqueue

	def enqueue(target, *args, **kwargs):
		if target == method:
			return delete_module.delete_dynamic_links(kwargs["doctype"], kwargs["name"])
		return real(target, *args, **kwargs)

	frappe.enqueue = enqueue
	try:
		yield
	finally:
		frappe.enqueue = real


def _check_initial():
	_only_administrator()
	if not frappe.db.get_single_value("Labor Contract Settings", "initial_data_enabled"):
		frappe.throw(_("Initial Contract & SSA is disabled in Labor Contract Settings."))


def _sample_amounts(employee, grade, from_date):
	"""(level, {SSA field: amount}) - the same employee always gets the same sample."""
	import random

	from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_FIELDS, SCALE_DT, scale_for, scale_level

	rng = random.Random(employee)
	amounts = {f: 0 for f in CONTRACT_FIELDS}
	if grade == "Worker" or grade not in SAMPLE_PROFILES:
		if grade == "Worker":
			levels = list(WORKER_LEVEL_WEIGHTS)
			level = rng.choices(levels, weights=[WORKER_LEVEL_WEIGHTS[x] for x in levels])[0]
			scale = scale_for(from_date) or frappe.db.get_value(SCALE_DT, {}, "name", order_by="valid_from asc")
			row = scale_level(scale, level)
			if row:
				amounts.update({k: int(v) for k, v in row.amounts.items()})
				return (level if scale_for(from_date) else 0), amounts
		profile = SAMPLE_PROFILES["Staff"]
	else:
		profile = SAMPLE_PROFILES[grade]
	for field, (low, high) in profile.items():
		amounts[field] = int(round(rng.uniform(low, high) / 50_000) * 50_000)
	return 0, amounts


def _sample_drafts(employees):
	"""Sample draft SSAs of these employees that nobody else has saved since."""
	if not employees:
		return []
	return frappe.get_all(
		SSA,
		filters={"employee": ("in", employees), "docstatus": 0, "custom_salary_note": ("in", SAMPLE_NOTES),
			"modified_by": "Administrator"},
		pluck="name",
	)


MISSING, REBUILD, CONTRACTS_ONLY = "missing", "rebuild", "contracts_only"
MODES = (MISSING, REBUILD, CONTRACTS_ONLY)


def _initial_targets(mode):
	"""(opening contracts to delete, kept employees, sample drafts to delete). Only REBUILD deletes;
	the other modes work on the employees without a contract."""
	if mode != REBUILD:
		return [], [], []
	opening = frappe.get_all(LABOR_CONTRACT, filters={"is_opening": 1}, fields=["name", "employee"])
	others = set(frappe.get_all(LABOR_CONTRACT, filters={"is_opening": 0}, pluck="employee"))
	others |= set(frappe.get_all("Employee", filters={"status": "Left", "name": ("in", [r.employee for r in opening] or [""])}, pluck="name"))
	delete = [r for r in opening if r.employee not in others]
	kept = sorted({r.employee for r in opening if r.employee in others})
	_start, rows = opening_rows(replace=[r.name for r in delete])
	drafts = _sample_drafts([r.employee for r in rows])
	return delete, kept, drafts


def _initial_rows(as_of, delete=(), drafts=()):
	_start, rows = opening_rows(as_of=as_of, replace=[r.name for r in delete], salary_on_contract_start=True,
		ignore_salaries=drafts)
	return rows


def _mode(mode):
	mode = mode or MISSING
	if mode not in MODES:
		frappe.throw(_("Unknown option {0}.").format(mode))
	return mode


def _employees_with_salary(employees, exclude=()):
	"""Employees holding a non-cancelled salary assignment (draft or submitted), `exclude` = names about to be deleted."""
	filters = {"docstatus": ("<", 2), "employee": ("in", list(employees) or [""])}
	if exclude:
		filters["name"] = ("not in", list(exclude))
	return set(frappe.get_all(SSA, filters=filters, pluck="employee"))


@frappe.whitelist()
def initial_preview(as_of=None, mode=None):
	_check_initial()
	mode = _mode(mode)
	as_of = getdate(as_of or business_today())
	delete, kept, drafts = _initial_targets(mode)
	rows = _initial_rows(as_of, delete, drafts)
	no_salary = [r for r in rows if r.get("start_date") and not r.get("salary_structure_assignment")]
	other = _employees_with_salary([r.employee for r in no_salary], exclude=drafts)
	later = [r for r in no_salary if r.employee in other]
	no_salary = [r for r in no_salary if r.employee not in other]
	for r in later:
		r.note = _("Has a salary assignment that is not in force on {0}: no sample is created; fix its From Date.").format(
			frappe.format(r.start_date, "Date"))
	with_salary = [r for r in rows if r.status in (READY, CHECK)]
	problems = [r for r in rows if not r.get("start_date")] + later
	if mode == CONTRACTS_ONLY:
		problems += no_salary
	return {
		"as_of": as_of,
		"mode": mode,
		"delete_contracts": len(delete),
		"delete_salaries": len(drafts),
		"new_salaries": 0 if mode == CONTRACTS_ONLY else len(no_salary),
		"contracts": len(with_salary) if mode == CONTRACTS_ONLY else len(with_salary) + len(no_salary),
		"kept": kept,
		"problems": [{"employee": r.employee, "employee_name": r.employee_name, "note": r.note} for r in problems],
	}


@frappe.whitelist(methods=["POST"])
def run_initial(as_of=None, mode=None):
	_check_initial()
	mode = _mode(mode)
	as_of = getdate(as_of or business_today())
	frappe.enqueue(
		f"{METHOD}._initial_job",
		queue="long",
		timeout=7200,
		as_of=as_of,
		mode=mode,
		user=frappe.session.user,
		job_id="labor_contract::initial_contract_ssa",
		deduplicate=True,
		enqueue_after_commit=True,
	)
	return {"queued": True}


def _initial_job(as_of, user, mode=MISSING):
	import json

	from customize_erpnext.overrides.payroll.contract_salary import create_assignment

	as_of = getdate(as_of)
	mode = _mode(mode)
	delete, kept, drafts = _initial_targets(mode)
	backup = None
	if delete or drafts:
		folder = frappe.get_site_path("private", "backups")
		os.makedirs(folder, exist_ok=True)
		backup = os.path.join(folder, f"initial_contract_ssa_deleted_{now_datetime():%Y%m%d_%H%M%S}.json")
		with open(backup, "w", encoding="utf-8") as fh:
			json.dump({"contracts": [frappe.get_doc(LABOR_CONTRACT, r.name).as_dict() for r in delete],
				"salaries": [frappe.get_doc(SSA, n).as_dict() for n in drafts]}, fh, default=str, ensure_ascii=False)
	failed = []
	# Commit after every item: a rollback on one failure must not undo the items done before it
	# (code review 14/12/2026 - batching 50 then rolling back lost up to 49 counted items).
	# 1. delete: contracts first (they point to the drafts), then the sample drafts
	deleted = {LABOR_CONTRACT: 0, SSA: 0}
	for doctype, name, employee in [(LABOR_CONTRACT, r.name, r.employee) for r in delete] + [(SSA, n, None) for n in drafts]:
		try:
			with _inline_dynamic_links():
				frappe.delete_doc(doctype, name, ignore_permissions=True)
			frappe.db.commit()
			deleted[doctype] += 1
		except Exception as exc:
			frappe.db.rollback()
			failed.append({"employee": employee or name, "message": _("Not deleted {0}: {1}").format(name, frappe.utils.strip_html(cstr(exc)))})
	# 2. sample draft salaries, effective on the start of the contract to create (not in CONTRACTS_ONLY)
	_start, rows = opening_rows(as_of=as_of, salary_on_contract_start=True)
	if mode == CONTRACTS_ONLY:
		rows = []
	grades = dict(frappe.get_all("Employee", filters={"name": ("in", [r.employee for r in rows] or [""])}, fields=["name", "grade"], as_list=True))
	salaries = 0
	# An employee who already has a salary assignment (draft or submitted) that is not in force on
	# the contract start gets no random sample next to it: step 3 reports them (code review 14/12/2026).
	with_salary = _employees_with_salary([r.employee for r in rows])
	for r in [r for r in rows if r.get("start_date") and not r.get("salary_structure_assignment")]:
		if r.employee in with_salary:
			continue
		level, amounts = _sample_amounts(r.employee, grades.get(r.employee), r.start_date)
		planned = frappe._dict(employee=r.employee, from_date=r.start_date, reason=SAMPLE_REASON, note=SAMPLE_NOTE,
			proposed_by=None, approved_by=None, level=level, amounts=amounts, si_override=0)
		try:
			create_assignment(planned, submit=False)
			frappe.db.commit()
			salaries += 1
		except Exception as exc:
			frappe.db.rollback()
			failed.append({"employee": r.employee, "message": _("Sample salary not created: {0}").format(frappe.utils.strip_html(cstr(exc)))})
		frappe.clear_messages()
	# 3. opening contracts bound to them
	_start, rows = opening_rows(as_of=as_of, salary_on_contract_start=True)
	todo = [r for r in rows if r.status in (READY, CHECK)]
	result = _create([r.employee for r in todo], rows=rows, as_of=as_of)
	result.update(deleted_contracts=deleted[LABOR_CONTRACT], deleted_salaries=deleted[SSA], salaries=salaries, kept=kept,
		backup=os.path.basename(backup) if backup else None, as_of=str(as_of), mode=mode)
	result["failed"] = failed + result["failed"] + [
		{"employee": r.employee, "message": r.note} for r in rows if r.status == ERROR
	]
	frappe.publish_realtime(INITIAL_EVENT, result, user=user)
	return result
