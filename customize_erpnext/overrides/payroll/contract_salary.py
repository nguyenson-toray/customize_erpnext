# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Contract salary (lương trên HĐLĐ) - plan .claude/plans/contract_salary_ssa.md.

The 11 amounts written on the labor contract live on the HRMS Salary Structure
Assignment (SSA): `base` + 10 custom fields. The Salary Structure
"TIQN - Contract Salary" has one earnings row per component whose formula reads that
field, so HRMS computes `annual_gross_earning` = contract gross x 12. When payroll
starts, the same components become the first lines of the HRMS payslip (formulas then
prorate by working days; new lines such as overtime go into a new structure version).

This module holds:
- the component <-> SSA field map shared by the importer, the Labor Contract form,
  the Export and the download;
- the SSA validate hooks (contract gross, contract link, proposer / approver);
- the importer of HR's salary file (`run` for bench, preview / start / status for the
  button on the SSA list);
- the download of current salaries in HR's layout.

Amounts are HR's: nothing here recomputes them, it only refuses what cannot be right
(negative amounts, base = 0, a contract of another employee).
"""

import csv
import io
import os
import re
from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, get_link_to_form, getdate, now_datetime

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import (
	APPENDIX,
	CONTRACT,
	CONTRACT_1_YEAR,
	PROBATION_30,
	PROBATION_60,
	business_today,
	contract_in_force,
	tracking_start_date,
)
from customize_erpnext.overrides.salary_structure_assignment.salary_structure_assignment import (
	si_base_fields,
)

SSA = "Salary Structure Assignment"
LABOR_CONTRACT = "Labor Contract"
CONTRACT_STRUCTURE = "TIQN - Contract Salary"
INSURANCE_COMPONENT = "IS"  # statistical: formula custom_si_base
# Proposer / approver: any user (user 14/12/2026; was: an HR role since 27/11/2026)

# (Salary Component, code in HR's file, SSA field, label) - order of the file's columns.
# `Basic` is the HRMS default component (kept as it is, abbr B); the others are named
# by their file code, "-" written "_" so formulas can use them (A_Pos, not A-Pos).
CONTRACT_COMPONENTS = (
	("Basic", "Bas", "base", "Basic Salary"),
	("Tech", "Tech", "custom_technical_allowance", "Technical Allowance"),
	("A_Pos", "A_Pos", "custom_position_allowance", "Position Allowance"),
	("A_Hom", "A_Hom", "custom_accommodation_allowance", "Accommodation Allowance"),
	("A_Mov", "A_Mov", "custom_commuting_allowance", "Commuting Allowance"),
	("A_Phone", "A_Phone", "custom_phone_allowance", "Phone Allowance"),
	("A_Fire", "A_Fire", "custom_pccc_allowance", "Fire Prevention Allowance"),
	("A_Safe", "A_Safe", "custom_atvs_allowance", "Safety & Hygiene Allowance"),
	("A_Job", "A_Job", "custom_supporting_stages_allowance", "Supporting Stages Allowance"),
	("I_Att", "I_Att", "custom_attendance_incentive", "Attendance Incentive"),
	("I_Res", "I_Res", "custom_responsibility_incentive", "Responsibility Incentive"),
	# 02/12/2026 (user): printed on the contract; not in the insurance salary
	("I_Eff", "I_Eff", "custom_work_efficiency_incentive", "Work Efficiency Incentive"),
)
CONTRACT_FIELDS = tuple(c[2] for c in CONTRACT_COMPONENTS)
INFO_FIELDS = (
	"custom_labor_contract",
	"custom_salary_change_reason",
	"custom_proposed_by",
	"custom_approved_by",
	"custom_salary_note",
)

# Salary scale (plan .claude/plans/salary_grade_scale.md): one company-wide ladder of levels
# (HR's Bang_Luong_Va_Phu_Cap.xlsx, 17 levels in 2026). A level sets these 4 components;
# the other 7 depend on the person (housing, fire team...) and are entered separately.
SCALE_DT = "Salary Scale"
SCALE_LEVEL_DT = "Salary Scale Level"
# (Salary Scale Level column, SSA field, label)
SCALE_FIELDS = (
	("base", "base", "Basic Salary"),
	("technical_allowance", "custom_technical_allowance", "Technical Allowance"),
	("commuting_allowance", "custom_commuting_allowance", "Commuting Allowance"),
	("attendance_incentive", "custom_attendance_incentive", "Attendance Incentive"),
)
# Left out of the "on scale" check: employees on the company bus get no commuting
# allowance (user 27/11/2026).
SCALE_NOT_COMPARED = ("custom_commuting_allowance",)


def contract_gross(values):
	"""Gross salary on the contract = the 11 amounts added up."""
	return flt(sum(flt(values.get(f)) for f in CONTRACT_FIELDS))


def insurance_salary(values):
	"""Insurance salary by the rule (si_base_fields(): Salary Component "In Insurance Salary")."""
	return flt(sum(flt(values.get(f)) for f in si_base_fields()))


def can_read_salary():
	return bool(frappe.has_permission(SSA, "read"))


# ---------------------------------------------------------------------------
# SSA hooks (hooks.py doc_events)
# ---------------------------------------------------------------------------
def validate_contract_salary(doc, method=None):
	"""validate: refuse negative amounts, keep the contract gross, check the info fields."""
	for _component, _code, field, label in CONTRACT_COMPONENTS:
		if flt(doc.get(field)) < 0:
			frappe.throw(_("{0} cannot be negative.").format(_(label)))
	doc.custom_contract_gross = contract_gross(doc)
	validate_contract_info(doc)
	validate_opening_binding(doc)


def validate_contract_info(doc, method=None):
	"""Also before_update_after_submit: the info fields (and the salary level) stay
	editable after submit."""
	apply_salary_level(doc)
	if doc.get("custom_labor_contract"):
		lc = frappe.db.get_value(
			LABOR_CONTRACT,
			doc.custom_labor_contract,
			["employee", "document_type", "start_date", "end_date"],
			as_dict=True,
		)
		if not lc:
			frappe.throw(_("Labor Contract {0} does not exist.").format(doc.custom_labor_contract))
		if lc.employee != doc.employee:
			frappe.throw(
				_("Labor Contract {0} belongs to employee {1}, not {2}.").format(
					doc.custom_labor_contract, lc.employee, doc.employee
				)
			)
		from_date = getdate(doc.from_date) if doc.from_date else None
		if from_date and lc.start_date:
			if lc.document_type == APPENDIX and from_date != getdate(lc.start_date):
				_warn(
					_("From Date {0} is not the start date {1} of appendix {2}.").format(
						frappe.format(from_date, "Date"),
						frappe.format(lc.start_date, "Date"),
						doc.custom_labor_contract,
					)
				)
			elif lc.document_type == CONTRACT and (
				from_date < getdate(lc.start_date) or (lc.end_date and from_date > getdate(lc.end_date))
			):
				_warn(
					_("From Date {0} is outside contract {1}.").format(
						frappe.format(from_date, "Date"), doc.custom_labor_contract
					)
				)


def _warn(message):
	frappe.msgprint(message, title=_("Check the contract"), indicator="orange", alert=True)


# ---------------------------------------------------------------------------
# Salary scale
# ---------------------------------------------------------------------------
def scale_for(on_date):
	"""Name of the Salary Scale in force on `on_date` (latest valid_from <= on_date)."""
	if not on_date:
		return None
	return frappe.db.get_value(
		SCALE_DT, {"valid_from": ("<=", getdate(on_date))}, "name", order_by="valid_from desc"
	)


def scale_level(scale, level):
	"""Level row of a scale: level, tier, level_title, total + `amounts` {SSA field: amount}."""
	if not (scale and cint(level)):
		return None
	row = frappe.db.get_value(
		SCALE_LEVEL_DT,
		{"parent": scale, "parenttype": SCALE_DT, "level": cint(level)},
		["level", "tier", "level_title", "total", *[col for col, _f, _l in SCALE_FIELDS]],
		as_dict=True,
	)
	if not row:
		return None
	row.amounts = {field: flt(row[col]) for col, field, _l in SCALE_FIELDS}
	return row


def scale_differences(values, row):
	"""Labels of the compared components whose amount differs from the level row."""
	return [
		_(label)
		for _col, field, label in SCALE_FIELDS
		if field not in SCALE_NOT_COMPARED and flt(values.get(field)) != row.amounts[field]
	]


def apply_salary_level(doc):
	"""A level, when set, must be in the scale in force on From Date; keep the scale, the
	level name and the "on scale" flag (amounts may differ: a warning, never a block)."""
	level = cint(doc.get("custom_salary_level"))
	if not level:
		doc.custom_salary_level = 0
		doc.custom_salary_level_title = None
		doc.custom_salary_scale = None
		doc.custom_on_scale = 0
		return
	scale = scale_for(doc.from_date)
	if not scale:
		frappe.throw(_("No Salary Scale is in force on {0}.").format(frappe.format(doc.from_date, "Date")))
	row = scale_level(scale, level)
	if not row:
		frappe.throw(_("Level {0} is not in Salary Scale {1}.").format(level, scale))
	doc.custom_salary_scale = scale
	doc.custom_salary_level_title = row.level_title
	diffs = scale_differences(doc, row)
	doc.custom_on_scale = 0 if diffs else 1
	if diffs:
		_warn(
			_("Level {0} ({1}): {2} differ from the salary scale.").format(level, row.level_title, ", ".join(diffs))
		)


def refresh_scale_flags(scale):
	"""Salary Scale edited: recompute the level name and "on scale" flag of the
	assignments that use it (amounts never change)."""
	for a in frappe.get_all(
		SSA,
		filters={"custom_salary_scale": scale, "docstatus": ("<", 2)},
		fields=["name", "custom_salary_level", *[f for _c, f, _l in SCALE_FIELDS]],
	):
		row = scale_level(scale, a.custom_salary_level)
		frappe.db.set_value(
			SSA,
			a.name,
			{
				"custom_salary_level_title": row.level_title if row else None,
				"custom_on_scale": 0 if (not row or scale_differences(a, row)) else 1,
			},
			update_modified=False,
		)


@frappe.whitelist()
def get_scale_levels(on_date=None):
	"""Levels of the scale in force on `on_date` for the level picker on the SSA form."""
	frappe.has_permission(SSA, "read", throw=True)
	scale = scale_for(on_date or business_today())
	if not scale:
		return {"scale": None, "levels": []}
	rows = frappe.get_all(
		SCALE_LEVEL_DT,
		filters={"parent": scale, "parenttype": SCALE_DT},
		fields=["level", "tier", "level_title", "total", *[col for col, _f, _l in SCALE_FIELDS]],
		order_by="level asc",
	)
	return {
		"scale": scale,
		"valid_from": cstr(frappe.db.get_value(SCALE_DT, scale, "valid_from")),
		"components": [{"field": f, "label": _(label)} for _c, f, label in SCALE_FIELDS],
		"levels": [
			{
				"level": r.level,
				"tier": r.tier,
				"level_title": r.level_title,
				"total": flt(r.total),
				"amounts": {f: flt(r[col]) for col, f, _l in SCALE_FIELDS},
			}
			for r in rows
		],
	}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def hr_user_query(doctype, txt, searchfield, start, page_len, filters):
	"""Link search for Proposed By / Approved By: any enabled user (user 14/12/2026)."""
	if not can_read_salary():
		return []
	return frappe.db.sql(
		"""
		SELECT u.name, u.full_name
		FROM `tabUser` u
		WHERE u.enabled = 1 AND u.name NOT IN ('Guest')
		  AND (u.name LIKE %(txt)s OR u.full_name LIKE %(txt)s)
		ORDER BY u.full_name
		LIMIT %(start)s, %(page_len)s
		""",
		{"txt": f"%{txt}%", "start": cint(start), "page_len": cint(page_len)},
	)


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------
def assignment_at(employee, on_date, fields=None):
	"""Submitted SSA in force on `on_date` (latest from_date <= on_date), as a dict."""
	fields = fields or [
		"name", "from_date", "custom_si_base", "custom_si_base_override", "custom_salary_level", *CONTRACT_FIELDS
	]
	rows = frappe.get_all(
		SSA,
		filters={"employee": employee, "docstatus": 1, "from_date": ("<=", getdate(on_date))},
		fields=fields,
		order_by="from_date desc",
		limit=1,
	)
	return rows[0] if rows else None


def assignment_before(employee, on_date, fields=None):
	"""Submitted SSA in force the day before `on_date` (the "old salary" of an appendix)."""
	return assignment_at(employee, add_days(getdate(on_date), -1), fields)


def salary_document_at(employee, as_of):
	"""(start date, Labor Contract name) of the document that set the salary in force on
	`as_of`: the latest of the contract in force and an appendix signed under it. A 1-year
	contract that follows probation starts at the probation start - probation salary is
	always the official salary (user 27/11/2026), so one SSA covers both."""
	contract = contract_in_force(employee, as_of)
	if not contract:
		return None, None
	lc = frappe.db.get_value(LABOR_CONTRACT, contract, ["name", "contract_type", "start_date"], as_dict=True)
	start, name = getdate(lc.start_date), lc.name
	appendix = frappe.get_all(
		LABOR_CONTRACT,
		filters={
			"employee": employee,
			"document_type": APPENDIX,
			"start_date": ("between", [start, getdate(as_of)]),
		},
		fields=["name", "start_date"],
		order_by="start_date desc",
		limit=1,
	)
	if appendix:
		return getdate(appendix[0].start_date), appendix[0].name
	if lc.contract_type == CONTRACT_1_YEAR:
		probation = frappe.get_all(
			LABOR_CONTRACT,
			filters={
				"employee": employee,
				"document_type": CONTRACT,
				"contract_type": ("in", [PROBATION_30, PROBATION_60]),
				"end_date": add_days(start, -1),
			},
			fields=["name", "start_date"],
			limit=1,
		)
		if probation:
			return getdate(probation[0].start_date), probation[0].name
	return start, name


# ---------------------------------------------------------------------------
# Reading HR's file
# ---------------------------------------------------------------------------
CODE_ALIASES = {"Code": "employee", "Name": "employee_name", "Con": "labor_contract", "Salary": "gross",
                "IS": "insurance", "Eff": "from_date", "Reason": "reason", "PropBy": "proposed_by",
                "ApprBy": "approved_by", "Note": "note", "Lvl": "level",
                # 1 = keep the IS amount of the file (Override Insurance Salary); 0 / blank = the rule.
                # A file without this column: IS different from the rule = override (user 14/12/2026)
                "IS_Override": "si_override"}
AMOUNT_CODES = {code: field for _c, code, field, _l in CONTRACT_COMPONENTS}
# Columns added after HR's file layout (02/12/2026): a file without them still imports;
# the amount then stays as it is (the SSA in force), 0 for a new employee.
OPTIONAL_AMOUNT_CODES = ("I_Eff",)
# Columns HR has not given a code yet: found by their title (row 1/2), any language.
TITLE_KEYWORDS = (
	("from_date", ("hiệu lực", "effective")),
	("reason", ("lý do", "reason")),
	("proposed_by", ("đề xuất", "proposed")),
	("approved_by", ("duyệt", "approved")),
	("note", ("ghi chú", "note")),
	("level", ("bậc", "level")),
)
DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y")
CODE_ROW_SCAN = 15  # the code row ("Code", "Bas", "Tech"...) is in the first rows


def _norm_code(value):
	return cstr(value).strip().replace("-", "_")


def read_workbook(content):
	"""(as_of, columns, rows) from HR's salary file (bytes). `rows` = raw dicts of the
	data rows (employee code starts with TIQN); totals / order rows are ignored."""
	import openpyxl

	try:
		wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
	except Exception:
		frappe.throw(_("Cannot read the file. Upload the Excel file (.xlsx) of contract salaries."))
	ws = wb.worksheets[0]
	sheet_rows = list(ws.iter_rows(values_only=True))
	as_of = None
	if re.fullmatch(r"\d{8}", ws.title or ""):
		try:
			as_of = datetime.strptime(ws.title, "%Y%m%d").date()
		except ValueError:
			as_of = None

	code_row = next(
		(i for i, row in enumerate(sheet_rows[:CODE_ROW_SCAN]) if any(_norm_code(v) == "Code" for v in row)),
		None,
	)
	if code_row is None:
		frappe.throw(_("Cannot find the code row (Code, Bas, Tech, ...) in the first {0} rows.").format(CODE_ROW_SCAN))

	columns = {}
	for idx, value in enumerate(sheet_rows[code_row]):
		code = _norm_code(value)
		if code in CODE_ALIASES:
			columns.setdefault(CODE_ALIASES[code], idx)
		elif code in AMOUNT_CODES:
			columns.setdefault(AMOUNT_CODES[code], idx)
	width = max(len(r) for r in sheet_rows[: code_row + 1])
	for key, words in TITLE_KEYWORDS:
		if key in columns:
			continue
		for idx in range(width):
			if idx in columns.values():
				continue
			title = " ".join(
				cstr(r[idx]) for r in sheet_rows[:code_row] if idx < len(r) and r[idx] is not None
			).lower()
			if any(w in title for w in words):
				columns[key] = idx
				break
	missing = [
		code for code, field in AMOUNT_CODES.items() if field not in columns and code not in OPTIONAL_AMOUNT_CODES
	]
	absent = [AMOUNT_CODES[code] for code in OPTIONAL_AMOUNT_CODES if AMOUNT_CODES[code] not in columns]
	if "employee" not in columns or missing:
		frappe.throw(
			_("Missing columns: {0}.").format(", ".join((["Code"] if "employee" not in columns else []) + missing))
		)

	rows = []
	for offset, row in enumerate(sheet_rows[code_row + 1 :], start=code_row + 2):
		employee = row[columns["employee"]] if columns["employee"] < len(row) else None
		if not (isinstance(employee, str) and employee.strip().upper().startswith("TIQN")):
			continue
		raw = {"row": offset}
		for key, idx in columns.items():
			raw[key] = row[idx] if idx < len(row) else None
		raw["employee"] = employee.strip().upper()
		raw["_absent"] = absent
		rows.append(raw)
	return as_of, columns, rows


def _parse_amount(value):
	"""(amount, warning) - empty = 0; VND has no decimals (float noise is rounded quietly)."""
	if value is None or (isinstance(value, str) and not value.strip()):
		return 0, None
	if isinstance(value, str):
		cleaned = re.sub(r"[\s,.]", "", value)
		if not re.fullmatch(r"-?\d+", cleaned):
			raise ValueError(value)
		return int(cleaned), None
	amount = flt(value)
	rounded = round(amount)
	warning = None
	if abs(amount - rounded) >= 0.01:
		warning = _("{0} rounded to {1:,.0f}").format(value, rounded)
	return int(rounded), warning


def _parse_date(value):
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	text = cstr(value).strip()
	for fmt in DATE_FORMATS:
		try:
			return datetime.strptime(text, fmt).date()
		except ValueError:
			continue
	raise ValueError(value)


def _resolve_hr_user(value):
	"""(user, warning) from what HR typed: user ID / email, full name, or employee code."""
	text = cstr(value).strip()
	if not text:
		return None, None
	user = None
	if frappe.db.exists("User", text):
		user = text
	else:
		by_name = frappe.get_all("User", filters={"full_name": text, "enabled": 1}, pluck="name")
		if len(by_name) == 1:
			user = by_name[0]
		elif not by_name:
			user = frappe.db.get_value("Employee", text.upper(), "user_id")
	if not user:
		return None, _("\"{0}\": no matching user - left empty").format(text)
	return user, None


# ---------------------------------------------------------------------------
# Planning one row
# ---------------------------------------------------------------------------
CREATE, SKIP, ERROR = "Create", "Skip", "Error"
UPDATE_DRAFT = "Update Draft"


def plan_rows(rows, as_of, overwrite_drafts=False):
	"""One result per row: action Create / Update Draft / Skip / Error + messages. Writes nothing.
	`overwrite_drafts` (Import Contract Salary, user 14/12/2026): a row for an employee with a
	draft SSA writes into that draft (it stays a draft) instead of being an error."""
	as_of = getdate(as_of or business_today())
	seen = set()
	planned = [_plan_row(raw, as_of, seen) for raw in rows]
	# A draft is edited and submitted on its own form (opening drafts, 12/12/2026):
	# creating another assignment next to it would leave two.
	# A file downloaded while the salaries are drafts holds the drafts' amounts: an unchanged
	# row is skipped, not an error.
	drafts = {
		d.employee: d
		for d in frappe.get_all(
			SSA,
			filters={"employee": ("in", [r.employee for r in planned] or [""]), "docstatus": 0},
			fields=["employee", "name", "from_date", "custom_si_base", "custom_si_base_override", "custom_source_doctype", "custom_source_name", *CONTRACT_FIELDS],
			order_by="from_date asc",
		)
	}
	for r in planned:
		draft = drafts.get(r.employee) if r.action == CREATE else None
		if not draft:
			continue
		if _same_salary(draft, r) and (not r.from_date or getdate(r.from_date) == getdate(draft.from_date)):
			r.action = SKIP
			r.messages.append(_("Unchanged draft {0}: not submitted yet.").format(draft.name))
		elif not overwrite_drafts:
			r.action = ERROR
			r.messages.append(
				_("Draft {0} already exists for this employee: submit or delete it first.").format(draft.name)
			)
		elif draft.custom_source_doctype:
			# made by a Promotion / Transfer: its date and amounts belong to that document
			r.action = ERROR
			r.messages.append(
				_("Draft {0} belongs to {1} {2}: edit it on its form.").format(
					draft.name, _(draft.custom_source_doctype), draft.custom_source_name
				)
			)
		else:
			r.from_date = r.from_date or getdate(draft.from_date)
			bound_end = _bound_contract_end(draft.name)
			if bound_end and r.from_date > getdate(bound_end):
				r.action = ERROR
				r.messages.append(
					_("Effective date {0} is after the end of the contract bound to {1} ({2}).").format(
						frappe.format(r.from_date, "Date"), draft.name, frappe.format(bound_end, "Date")
					)
				)
				continue
			tracking = _opening_tracking_limit(draft.name)
			if tracking and r.from_date > tracking:
				# an opening contract accepts only a salary in force by the Tracking Start Date
				r.action = ERROR
				r.messages.append(
					_("Effective date {0} is after the Tracking Start Date {1} of the opening contract bound to {2}.").format(
						frappe.format(r.from_date, "Date"), frappe.format(tracking, "Date"), draft.name
					)
				)
				continue
			r.action, r.draft = UPDATE_DRAFT, draft.name
			r.messages.append(_("Overwrites draft {0} (stays a draft: submit it after checking).").format(draft.name))
	for r in planned:
		if r.action == CREATE:
			_compare(r, assignment_at(r.employee, r.from_date))
		elif r.action == UPDATE_DRAFT:
			_compare(r, drafts[r.employee])
	return planned


def _compare(r, base):
	"""Old -> new for the preview (user 14/12/2026): old gross, difference, the amounts that
	change, and a warning for every amount that drops to 0 (an emptied cell = 0)."""
	if not base:
		r.old_gross, r.difference, r.changes = None, None, ""
		return
	r.old_gross = contract_gross(base)
	r.difference = flt(r.gross) - flt(r.old_gross)
	parts = []
	for _component, code, field, label in CONTRACT_COMPONENTS:
		old, new = flt(base.get(field)), flt(r.amounts.get(field))
		if old == new:
			continue
		parts.append(f"{code} {old:,.0f} → {new:,.0f}")
		if old and not new:
			r.messages.append(_("{0} ({1}): {2:,.0f} → 0 (empty cell = 0).").format(_(label), code, old))
	r.changes = "; ".join(parts)


def _opening_tracking_limit(ssa):
	"""Tracking Start Date when an opening contract is bound to this SSA, else None."""
	if not frappe.db.exists("Labor Contract", {"salary_structure_assignment": ssa, "is_opening": 1}):
		return None
	from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import tracking_start_date

	limit = tracking_start_date()
	return getdate(limit) if limit else None


def _bound_contract_end(ssa):
	"""Latest end date of the Contracts using this SSA (None: none, or one without end)."""
	rows = frappe.get_all(
		"Labor Contract", filters={"salary_structure_assignment": ssa, "document_type": "Contract"}, pluck="end_date"
	)
	if not rows or any(not d for d in rows):
		return None
	return max(getdate(d) for d in rows)


def _plan_row(raw, as_of, seen):
	r = frappe._dict(row=raw["row"], employee=raw["employee"], action=CREATE, messages=[], amounts={})

	def fail(message):
		r.action = ERROR
		r.messages.append(message)
		return r

	emp = frappe.db.get_value(
		"Employee",
		r.employee,
		["name", "employee_name", "status", "company", "date_of_joining", "relieving_date"],
		as_dict=True,
	)
	if not emp:
		return fail(_("Employee {0} does not exist.").format(r.employee))
	r.employee_name = emp.employee_name
	if r.employee in seen:
		return fail(_("Employee appears twice in the file."))
	seen.add(r.employee)
	if emp.status == "Left":
		r.action = SKIP
		r.messages.append(_("Employee has left."))
		return r
	file_name = " ".join(cstr(raw.get("employee_name")).split())
	if file_name and file_name.lower() != " ".join(cstr(emp.employee_name).split()).lower():
		r.messages.append(_("Name in file \"{0}\" differs from \"{1}\".").format(file_name, emp.employee_name))

	try:
		level = _parse_level(raw.get("level"))
	except ValueError:
		return fail(_("Level \"{0}\" is not a number.").format(raw.get("level")))
	blank = {f for f in CONTRACT_FIELDS if _is_blank(raw.get(f))}
	if len(blank) == len(CONTRACT_FIELDS) and not level:
		# e.g. an employee without salary yet in a downloaded file: nothing to import
		r.action = SKIP
		r.messages.append(_("No salary in the file."))
		return r

	has_assignment = frappe.db.exists(SSA, {"employee": r.employee, "docstatus": 1})
	try:
		r.from_date = _parse_date(raw.get("from_date"))
	except ValueError:
		return fail(_("Effective date \"{0}\" is not a date (dd/mm/yyyy).").format(raw.get("from_date")))
	# No guessing (user 12/12/2026): HR fills the effective date - a first assignment without
	# one is an error below (was: the contract in force, else the joining date).

	# Level: empty cells of the scale's components come from the scale in force on the
	# effective date (the file's date when the row has none yet)
	r.level, scale_row = level, None
	if level:
		scale_date = r.from_date or as_of
		r.scale = scale_for(scale_date)
		if not r.scale:
			return fail(_("No Salary Scale is in force on {0}.").format(frappe.format(scale_date, "Date")))
		scale_row = scale_level(r.scale, level)
		if not scale_row:
			return fail(_("Level {0} is not in Salary Scale {1}.").format(level, r.scale))
		r.level_title = scale_row.level_title

	absent = set(raw.get("_absent") or ())
	kept = assignment_at(r.employee, r.from_date or as_of) if absent else None
	for _component, code, field, label in CONTRACT_COMPONENTS:
		if field in absent:  # column not in the file: keep the amount in force
			r.amounts[field] = int(flt(kept.get(field))) if kept else 0
			continue
		if field in blank and scale_row and field in scale_row.amounts:
			r.amounts[field] = int(scale_row.amounts[field])
			continue
		try:
			amount, warning = _parse_amount(raw.get(field))
		except ValueError:
			return fail(_("{0} ({1}): \"{2}\" is not an amount.").format(_(label), code, raw.get(field)))
		if amount < 0:
			return fail(_("{0} cannot be negative.").format(_(label)))
		if warning:
			r.messages.append(f"{_(label)}: {warning}")
		r.amounts[field] = amount
	if scale_row:
		diffs = scale_differences(r.amounts, scale_row)
		if diffs:
			r.messages.append(_("Level {0}: {1} differ from the salary scale.").format(level, ", ".join(diffs)))
	if not r.amounts["base"]:
		return fail(_("Basic Salary is 0."))
	r.gross = contract_gross(r.amounts)
	try:
		file_gross, _w = _parse_amount(raw.get("gross")) if raw.get("gross") not in (None, "") else (None, None)
		file_is, _w = _parse_amount(raw.get("insurance")) if raw.get("insurance") not in (None, "") else (None, None)
	except ValueError:
		file_gross = file_is = None
	if file_gross is not None and file_gross != r.gross:
		r.messages.append(_("Gross in file {0:,.0f} differs from the total {1:,.0f}.").format(file_gross, r.gross))
	r.insurance = insurance_salary(r.amounts)
	r.si_override = 0
	if "si_override" in raw:
		# IS_Override column (user 14/12/2026): explicit, as the checkbox on the form
		flag = cstr(raw.get("si_override")).strip()
		if flag in ("1", "1.0"):
			if file_is is None:
				return fail(_("IS_Override = 1 needs the insurance salary in IS."))
			r.insurance, r.si_override = file_is, 1
			if file_is != insurance_salary(r.amounts):
				r.messages.append(
					_("Insurance salary overridden: {0:,.0f} (rule {1:,.0f}).").format(file_is, insurance_salary(r.amounts))
				)
		elif flag not in ("", "0", "0.0", "None"):
			return fail(_("IS_Override: \"{0}\" - write 1, or 0 / leave it blank.").format(flag))
		elif file_is is not None and file_is != r.insurance:
			return fail(
				_("Insurance salary in IS {0:,.0f} differs from the rule {1:,.0f}: set IS_Override = 1 to keep it, or clear IS.").format(
					file_is, r.insurance
				)
			)
	elif file_is is not None and file_is != r.insurance:
		r.messages.append(
			_("Insurance salary in file {0:,.0f} differs from the rule {1:,.0f}: file value kept (manual override).").format(
				file_is, r.insurance
			)
		)
		r.insurance, r.si_override = file_is, 1

	if not r.from_date:
		# The employee already has a salary: re-importing a whole file, unchanged rows need
		# no date; a change does. A first salary always needs one.
		if not has_assignment:
			return fail(_("Effective date is required: fill in the date this salary applies from."))
		current = assignment_at(r.employee, as_of)
		if current and _same_salary(current, r):
			return _skip_unchanged(r, current)
		return fail(_("Effective date is required: the employee already has a salary assignment."))
	if emp.date_of_joining and r.from_date < getdate(emp.date_of_joining):
		return fail(_("Effective date {0} is before the joining date {1}.").format(
			frappe.format(r.from_date, "Date"), frappe.format(emp.date_of_joining, "Date")))
	if emp.relieving_date and r.from_date > getdate(emp.relieving_date):
		return fail(_("Effective date {0} is after the relieving date {1}.").format(
			frappe.format(r.from_date, "Date"), frappe.format(emp.relieving_date, "Date")))

	# The contract points to its SSA, not the other way round (28/11/2026): the file's
	# "Con" column is not used; contracts are created / bound from the SSA.
	r.labor_contract = None

	for key in ("proposed_by", "approved_by"):
		user, warning = _resolve_hr_user(raw.get(key))
		r[key] = user
		if warning:
			r.messages.append(warning)
	r.reason = cstr(raw.get("reason")).strip()
	r.note = cstr(raw.get("note")).strip()
	if not r.reason and not has_assignment:
		r.reason = _("Initial load (HR file {0})").format(frappe.format(as_of, "Date"))

	current = assignment_at(r.employee, r.from_date)
	if current and _same_salary(current, r):
		return _skip_unchanged(r, current)
	if current and getdate(current.from_date) == r.from_date:
		return fail(
			_("{0} already starts on {1} with other amounts: cancel and amend it instead.").format(
				current.name, frappe.format(r.from_date, "Date")
			)
		)
	# User 14/12/2026: a salary change needs its reason (the first salary gets "Initial load")
	if not r.reason:
		return fail(_("Reason for Salary Change is required: the salary changes."))
	return r


def _same_salary(current, r):
	# the override flag counts too (IS_Override column, 14/12/2026): fixing IS at the rule's
	# amount is a change - it no longer follows the amounts
	return (
		all(flt(current.get(f)) == flt(r.amounts[f]) for f in CONTRACT_FIELDS)
		and flt(current.custom_si_base) == flt(r.insurance)
		and cint(current.get("custom_si_base_override")) == cint(r.si_override)
	)


def _skip_unchanged(r, current):
	r.action = SKIP
	r.messages.append(_("Unchanged since {0} ({1}).").format(frappe.format(current.from_date, "Date"), current.name))
	if r.get("level") and cint(current.get("custom_salary_level")) != r.level:
		r.messages.append(
			_("Level {0} in the file is not on {1} (level {2}): set it on the assignment if needed.").format(
				r.level, current.name, cint(current.get("custom_salary_level")) or "-"
			)
		)
	return r


def _is_blank(value):
	return value is None or (isinstance(value, str) and not value.strip())


def _parse_level(value):
	"""0 = no level (levels start at 1)."""
	if _is_blank(value):
		return 0
	if isinstance(value, (int, float)) and float(value).is_integer():
		return int(value)
	text = cstr(value).strip()
	if re.fullmatch(r"\d+", text):
		return int(text)
	raise ValueError(value)


def _assignment_values(r):
	"""SSA fields of one planned row."""
	values = {
		"from_date": r.from_date,
		"custom_salary_change_reason": r.reason or None,
		"custom_proposed_by": r.proposed_by,
		"custom_approved_by": r.approved_by,
		"custom_salary_note": r.note or None,
		"custom_salary_level": r.get("level") or 0,
		"custom_si_base_override": 1 if r.si_override else 0,
		**r.amounts,
	}
	if r.si_override:
		values["custom_si_base"] = r.insurance
	return values


def create_assignment(r, structure=CONTRACT_STRUCTURE, submit=True):
	"""Insert (+ submit) the SSA of one planned row (permissions of the session user).
	The Contract Salary Tool leaves drafts (submit=False) for the approver to submit."""
	emp = frappe.db.get_value("Employee", r.employee, ["company"], as_dict=True)
	doc = frappe.new_doc(SSA)
	doc.update(
		{
			"employee": r.employee,
			"salary_structure": structure,
			"company": emp.company,
			"currency": frappe.get_cached_value("Company", emp.company, "default_currency"),
			**_assignment_values(r),
		}
	)
	# bulk: no "compared with the previous assignment" message per row; the file has its own
	# reason / approver columns (overrides/payroll/salary_change.py)
	doc.flags.ignore_salary_comparison = True
	doc.flags.from_salary_import = submit
	doc.insert()
	if submit:
		doc.submit()
	return doc.name


def update_draft(r):
	"""Write the row into the employee's draft SSA (Import, user 14/12/2026); it stays a draft.
	Its Labor Contracts follow (snapshot of a draft is refreshed on save)."""
	doc = frappe.get_doc(SSA, r.draft)
	if doc.docstatus != 0:
		frappe.throw(_("{0} is no longer a draft.").format(doc.name))
	values = _assignment_values(r)
	# Info cells left empty in the file keep what HR typed on the draft (code review 14/12/2026)
	for field in ("custom_salary_change_reason", "custom_proposed_by", "custom_approved_by", "custom_salary_note", "custom_salary_level"):
		if not values.get(field):
			values.pop(field, None)
	doc.update(values)
	doc.flags.ignore_salary_comparison = True
	doc.save()
	return doc.name


def import_rows(planned, structure=CONTRACT_STRUCTURE, progress=None):
	"""Create drafts / overwrite drafts for the planned rows, each in its own transaction
	(one failure never blocks the others). Returns (done [(employee, ssa, action)],
	failed [(employee, message)], log path)."""
	done, failed = [], []
	todo = [r for r in planned if r.action in (CREATE, UPDATE_DRAFT)]
	for i, r in enumerate(todo, start=1):
		try:
			# drafts: checked and submitted by hand (user 14/12/2026)
			name = update_draft(r) if r.action == UPDATE_DRAFT else create_assignment(r, structure, submit=False)
			frappe.db.commit()
			done.append((r.employee, name, r.action))
		except Exception as exc:
			frappe.db.rollback()
			message = cstr(getattr(exc, "message", None) or exc) or exc.__class__.__name__
			failed.append((r.employee, re.sub(r"<[^>]+>", "", message)))
			frappe.clear_messages()
		if progress:
			progress(i, len(todo))
	log = _write_log(done, planned) if done else None
	return done, failed, log


def _write_log(created, planned=()):
	"""CSV of the SSAs created / overwritten - to undo an import (cancel + delete the created
	ones; the overwritten drafts keep their old amounts in their Version history)."""
	folder = frappe.get_site_path("private", "backups")
	os.makedirs(folder, exist_ok=True)
	path = os.path.join(folder, f"contract_salary_import_{now_datetime():%Y%m%d_%H%M%S}.csv")
	with open(path, "w", encoding="utf-8-sig", newline="") as fh:
		writer = csv.writer(fh)
		writer.writerow(["employee", "salary_structure_assignment", "action"])
		writer.writerows(created)
	return path


# ---------------------------------------------------------------------------
# bench execute
# ---------------------------------------------------------------------------
def run(path, as_of=None, commit=False):
	"""bench --site erp.tiqn.local execute customize_erpnext.overrides.payroll.contract_salary.run
	--kwargs "{'path': '/path/file.xlsx'}"   (dry-run; add 'commit': 1 to create)"""
	with open(path, "rb") as fh:
		file_as_of, _columns, rows = read_workbook(fh.read())
	as_of = getdate(as_of) if as_of else (file_as_of or getdate(business_today()))
	planned = plan_rows(rows, as_of, overwrite_drafts=True)
	print(f"File {os.path.basename(path)} - {len(rows)} rows - as of {as_of}")
	for r in planned:
		print(
			f"  r{r.row:<3} {r.employee:10} {r.action:6} L{cstr(r.get('level') or '-'):3} {cstr(r.get('from_date')):10} "
			f"{cstr(r.get('labor_contract')):16} gross={flt(r.get('gross')):>13,.0f}  {' | '.join(r.messages)}"
		)
	counts = {a: sum(1 for r in planned if r.action == a) for a in (CREATE, UPDATE_DRAFT, SKIP, ERROR)}
	print(f"=> Create {counts[CREATE]} · Update Draft {counts[UPDATE_DRAFT]} · Skip {counts[SKIP]} · Error {counts[ERROR]}")
	if not cint(commit):
		print(">>> DRY-RUN - nothing written. Pass commit=1 to create.")
		return counts
	created, failed, log = import_rows(planned)
	for employee, message in failed:
		print(f"  FAILED {employee}: {message}")
	print(f">>> Done {len(created)} · failed {len(failed)} · log {log}")
	return counts


# ---------------------------------------------------------------------------
# Button on the SSA list (phase 3): preview -> background import -> status
# ---------------------------------------------------------------------------
IMPORT_CACHE = "contract_salary_import:"


def _uploaded_file(file_name):
	"""The private, unattached File the session user just uploaded."""
	file = frappe.get_doc("File", file_name)
	if (
		not file.is_private
		or file.attached_to_doctype
		or (file.owner != frappe.session.user and "System Manager" not in frappe.get_roles())
	):
		frappe.throw(_("This file cannot be used for the import."), frappe.PermissionError)
	return file


def _check_import_permission():
	if not (frappe.has_permission(SSA, "create") and frappe.has_permission(SSA, "submit")):
		frappe.throw(_("Not permitted to create Salary Structure Assignments."), frappe.PermissionError)


def _row_out(r):
	return {
		"row": r.row,
		"employee": r.employee,
		"employee_name": r.get("employee_name"),
		"action": r.action,
		"level": r.get("level") or None,
		"level_title": r.get("level_title"),
		"from_date": cstr(r.get("from_date") or ""),
		"labor_contract": r.get("labor_contract"),
		"gross": flt(r.get("gross")),
		"old_gross": r.get("old_gross"),
		"difference": r.get("difference"),
		"changes": r.get("changes") or "",
		"insurance": flt(r.get("insurance")),
		"messages": r.messages,
	}


@frappe.whitelist()
def preview_import(file_name):
	_check_import_permission()
	file = _uploaded_file(file_name)
	file_as_of, _columns, rows = read_workbook(file.get_content())
	as_of = file_as_of or getdate(business_today())
	planned = plan_rows(rows, as_of, overwrite_drafts=True)
	frappe.db.rollback()  # planning writes nothing; make sure of it
	return {
		"as_of": cstr(as_of),
		"rows": [_row_out(r) for r in planned],
		"counts": {a: sum(1 for r in planned if r.action == a) for a in (CREATE, UPDATE_DRAFT, SKIP, ERROR)},
	}


@frappe.whitelist()
def start_import(file_name):
	_check_import_permission()
	_uploaded_file(file_name)
	key = IMPORT_CACHE + frappe.generate_hash(length=12)
	frappe.cache.set_value(key, {"status": "Queued", "done": 0, "total": 0}, expires_in_sec=86400)
	frappe.enqueue(
		"customize_erpnext.overrides.payroll.contract_salary._import_job",
		queue="long",
		timeout=3600,
		key=key,
		file_name=file_name,
	)
	return key


def _import_job(key, file_name):
	state = {"status": "Running", "done": 0, "total": 0}
	try:
		file = frappe.get_doc("File", file_name)
		file_as_of, _columns, rows = read_workbook(file.get_content())
		planned = plan_rows(rows, file_as_of or getdate(business_today()), overwrite_drafts=True)
		state["total"] = sum(1 for r in planned if r.action in (CREATE, UPDATE_DRAFT))
		frappe.cache.set_value(key, state, expires_in_sec=86400)

		def progress(done, total):
			state["done"] = done
			frappe.cache.set_value(key, state, expires_in_sec=86400)

		created, failed, log = import_rows(planned, progress=progress)
		state.update(
			status="Done",
			created=[{"employee": e, "name": n} for e, n, a in created if a == CREATE],
			updated=[{"employee": e, "name": n} for e, n, a in created if a == UPDATE_DRAFT],
			failed=[{"employee": e, "message": m} for e, m in failed],
			log=os.path.basename(log) if log else None,
		)
	except Exception:
		frappe.db.rollback()
		state.update(status="Failed", error=frappe.get_traceback(with_context=False)[-1500:])
		frappe.log_error(title="Contract salary import failed")
	finally:
		_delete_upload(file_name)
		frappe.cache.set_value(key, state, expires_in_sec=86400)


@frappe.whitelist()
def import_status(key):
	_check_import_permission()
	if not cstr(key).startswith(IMPORT_CACHE):
		frappe.throw(_("Invalid import key."))
	return frappe.cache.get_value(key) or {"status": "Unknown"}


@frappe.whitelist()
def discard_upload(file_name):
	"""Dialog closed without importing: remove the uploaded file (no junk in File)."""
	_uploaded_file(file_name)
	_delete_upload(file_name)


def _delete_upload(file_name):
	if frappe.db.exists("File", file_name):
		frappe.delete_doc("File", file_name, ignore_permissions=True, force=True)
		frappe.db.commit()


# ---------------------------------------------------------------------------
# Download current salaries in HR's layout (phase 3)
# ---------------------------------------------------------------------------
# (title row 1, title row 2, code row 4, width) of each column, as in HR's file.
LAYOUT = (
	("STT", None, "No", 6),
	("Employee ID/ Mã NV", None, "Code", 11),
	("Full name/\nHọ tên", None, "Name", 24),
	("Direct/ Indirect", None, "Type", 10),
	("Group/ Nhóm", None, "Group", 13),  # 02/12/2026 (user): was "Line/ Chuyền" - Employee.custom_group
	("Section/ Bộ phận", None, "Sec", 13),
	("Position/Chức vụ", None, "Pos", 16),
	("Joining date/ Ngày vào làm", None, "DoJ", 11),
	("Số HĐ, PLHĐ", None, "Con", 16),
	("Contract date/ Ngày kí HĐ", None, "DoC", 11),
	("Ngày hiệu lực áp dụng lương", None, "Eff", 13),
	("Lý do thay đổi lương", None, "Reason", 16),
	("Người đề xuất thay đổi", None, "PropBy", 16),
	("Người duyệt", None, "ApprBy", 16),
	("Bậc lương/ Salary level", None, "Lvl", 9),
	("Salary in Labour Contract", "Basic salary in labour contract/Lương trên HĐLĐ", "Bas", 16),
	(None, "Technical allowance/Phụ cấp kỹ thuật", "Tech", 14),
	(None, "Position allowance/Phụ cấp chức vụ", "A_Pos", 13),
	(None, "Accommodation allowance/Phụ cấp nhà ở", "A_Hom", 13),
	(None, "Commuting allowance/Phụ cấp xăng xe", "A_Mov", 13),
	(None, "Phone allowance/Phụ cấp điện thoại", "A_Phone", 13),
	(None, "Fire prevention and fighting allowance/Phụ cấp phòng cháy và chữa cháy", "A_Fire", 13),
	(None, "Safety and hygiene allowance/Phụ cấp an toàn vệ sinh viên", "A_Safe", 13),
	(None, "Supporting stages allowance/Phụ cấp hỗ trợ công đoạn", "A_Job", 13),
	(None, "Attendance incentive/Thưởng Chuyên cần", "I_Att", 14),
	(None, "Responsibility incentive/Thưởng trách nhiệm", "I_Res", 14),
	(None, "Work efficiency incentive/Thưởng hiệu suất công việc", "I_Eff", 14),
	("Gross salary", None, "Salary", 16),
	("Insurance salary", None, "IS", 14),
	("Override Insurance Salary (1 = yes)", None, "IS_Override", 11),
	("Note", None, "Note", 16),
)
FIRST_DATA_ROW = 5


@frappe.whitelist()
def download_contract_salary(as_of=None, filters=None):
	"""xlsx of the employees' contract salary in force on `as_of`, in HR's layout: HR edits
	amounts + the effective date, imports it back (unchanged rows are skipped). No `as_of`
	(02/12/2026, user): every submitted SSA, one row each (salary history - to look at; an
	employee with several rows cannot be imported back as is). `filters` (JSON):
	employee_status (Active default; "" = Active + Inactive), employee, direct_indirect,
	section, group, designation, salary_level, salary = All / With Salary / Without Salary,
	joined_from / joined_to (Date of Joining)."""
	frappe.has_permission(SSA, "read", throw=True)
	as_of = getdate(as_of) if as_of else None
	stamp = f"{as_of:%Y%m%d}" if as_of else f"all_{getdate(business_today()):%Y%m%d}"
	frappe.response["filename"] = f"contract_salary_{stamp}.xlsx"
	frappe.response["filecontent"] = build_workbook(as_of, frappe.parse_json(filters) if filters else None)
	frappe.response["type"] = "binary"


WITH_SALARY, WITHOUT_SALARY = "With Salary", "Without Salary"


def _download_employees(filters):
	filters = frappe._dict(filters or {})
	status = filters.get("employee_status", "Active")
	conditions = {"status": status} if status else {"status": ("!=", "Left")}
	for key, field in (
		("employee", "name"),
		("direct_indirect", "custom_direct_indirect"),
		("section", "custom_section"),
		("group", "custom_group"),
		("designation", "designation"),
	):
		if filters.get(key):
			conditions[field] = filters.get(key)
	joined_from, joined_to = filters.get("joined_from"), filters.get("joined_to")
	if joined_from and joined_to:
		conditions["date_of_joining"] = ("between", [getdate(joined_from), getdate(joined_to)])
	elif joined_from:
		conditions["date_of_joining"] = (">=", getdate(joined_from))
	elif joined_to:
		conditions["date_of_joining"] = ("<=", getdate(joined_to))
	return frappe.get_all(
		"Employee",
		filters=conditions,
		fields=["name", "employee_name", "custom_direct_indirect", "custom_group", "custom_section",
		        "designation", "date_of_joining"],
		order_by="name asc",
	)


def build_workbook(as_of, filters=None):
	import openpyxl
	from openpyxl.styles import Alignment, Font, PatternFill
	from openpyxl.utils import get_column_letter

	filters = frappe._dict(filters or {})
	employees = _download_employees(filters)
	# as_of: the SSA in force on that day; none: every submitted SSA (history)
	in_force = (
		"""JOIN (
			SELECT employee, MAX(from_date) AS from_date FROM `tabSalary Structure Assignment`
			WHERE docstatus = 1 AND from_date <= %(as_of)s GROUP BY employee
		) m ON m.employee = s.employee AND m.from_date = s.from_date"""
		if as_of
		else ""
	)
	assignments = {}  # employee -> [SSA rows by from_date]
	for a in frappe.db.sql(
		f"""
		SELECT s.name, s.employee, s.from_date, s.custom_si_base, s.custom_si_base_override,
		       s.custom_salary_level,
		       {", ".join("s." + f for f in CONTRACT_FIELDS)}
		FROM `tabSalary Structure Assignment` s
		{in_force}
		WHERE s.docstatus = 1
		ORDER BY s.employee, s.from_date
		""",
		{"as_of": as_of},
		as_dict=True,
	):
		assignments.setdefault(a.employee, []).append(a)
	# Opening salary assignments are still drafts (12/12/2026): an employee without any
	# submitted one shows the draft instead, so the file is not empty.
	without = [e.name for e in employees if e.name not in assignments]
	for a in frappe.db.sql(
		f"""
		SELECT s.name, s.employee, s.from_date, s.custom_si_base, s.custom_si_base_override,
		       s.custom_salary_level,
		       {", ".join("s." + f for f in CONTRACT_FIELDS)}
		FROM `tabSalary Structure Assignment` s
		WHERE s.docstatus = 0 AND s.employee IN %(employees)s
		  AND (%(as_of)s IS NULL OR s.from_date <= %(as_of)s)
		ORDER BY s.employee, s.from_date
		""",
		{"as_of": as_of, "employees": without or [""]},
		as_dict=True,
	) if without else []:
		rows_of = assignments.setdefault(a.employee, [])
		if as_of:
			rows_of[:] = [a]  # in force on as_of: the latest draft
		else:
			rows_of.append(a)
	salary_filter = filters.get("salary") or ""
	if salary_filter == WITH_SALARY:
		employees = [e for e in employees if e.name in assignments]
	elif salary_filter == WITHOUT_SALARY:
		employees = [e for e in employees if e.name not in assignments]
	level = cint(filters.get("salary_level"))
	rows = []  # (employee, SSA or None): one per SSA, or one empty row for an employee without
	for e in employees:
		ssas = assignments.get(e.name) or [None]
		if level:
			ssas = [a for a in ssas if a and cint(a.custom_salary_level) == level]
		rows += [(e, a) for a in ssas]
	# Latest document bound to each SSA (one SSA may back several)
	latest_contract = {
		ssa: docs[-1] for ssa, docs in bound_contracts([a.name for a_list in assignments.values() for a in a_list]).items()
	}

	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = f"{as_of:%Y%m%d}" if as_of else "All"
	bold, wrap = Font(bold=True), Alignment(wrap_text=True, vertical="center", horizontal="center")
	fill = PatternFill("solid", fgColor="DDEBF7")
	col = {code: i + 1 for i, (_t1, _t2, code, _w) in enumerate(LAYOUT)}
	letter = {code: get_column_letter(i) for code, i in col.items()}
	for i, (title1, title2, code, width) in enumerate(LAYOUT, start=1):
		ws.column_dimensions[get_column_letter(i)].width = width
		if title1:
			ws.cell(1, i, title1)
		if title2:
			ws.cell(2, i, title2)
		ws.cell(4, i, code)
		for r in (1, 2, 4):
			ws.cell(r, i).font, ws.cell(r, i).alignment, ws.cell(r, i).fill = bold, wrap, fill
		if title2 is None:
			ws.merge_cells(start_row=1, start_column=i, end_row=2, end_column=i)
	ws.merge_cells(start_row=1, start_column=col["Bas"], end_row=1, end_column=col[CONTRACT_COMPONENTS[-1][1]])
	ws.row_dimensions[2].height = 60
	last = FIRST_DATA_ROW + max(len(rows), 1) - 1
	for code in [c for _f, c, _fld, _l in CONTRACT_COMPONENTS] + ["Salary", "IS"]:
		cell = ws.cell(3, col[code], f"=SUBTOTAL(9,{letter[code]}{FIRST_DATA_ROW}:{letter[code]}{last})")
		cell.font, cell.number_format = bold, "#,##0"

	si_fields = si_base_fields()
	si_codes = {code for _c, code, field, _l in CONTRACT_COMPONENTS if field in si_fields}
	for n, (emp, a) in enumerate(rows, start=1):
		r = FIRST_DATA_ROW + n - 1
		values = {
			"No": n, "Code": emp.name, "Name": emp.employee_name, "Type": emp.custom_direct_indirect,
			"Group": emp.custom_group, "Sec": emp.custom_section, "Pos": emp.designation,
			"DoJ": emp.date_of_joining,
		}
		if a:
			lc = latest_contract.get(a.name)
			values["Eff"] = a.from_date  # change the amounts -> change this date too
			values["Con"] = lc.name if lc else None
			values["Lvl"] = cint(a.custom_salary_level) or None
			values["DoC"] = lc.start_date if lc else None
			for _c, code, field, _l in CONTRACT_COMPONENTS:
				values[code] = int(flt(a.get(field)))
		for code, value in values.items():
			cell = ws.cell(r, col[code], value)
			if code in ("DoJ", "DoC") and value:
				cell.number_format = "dd/mm/yyyy"
		amount_cells = [f"{letter[code]}{r}" for _c, code, _f, _l in CONTRACT_COMPONENTS]
		ws.cell(r, col["Salary"], "=" + "+".join(amount_cells))
		if a and cint(a.custom_si_base_override):
			ws.cell(r, col["IS"], int(flt(a.custom_si_base)))  # registered with social insurance
			ws.cell(r, col["IS_Override"], 1)
		else:
			ws.cell(r, col["IS"], "=" + "+".join(f"{letter[c]}{r}" for c in letter if c in si_codes))
		for code in [c for _f, c, _fld, _l in CONTRACT_COMPONENTS] + ["Salary", "IS"]:
			ws.cell(r, col[code]).number_format = "#,##0"
		ws.cell(r, col["Eff"]).number_format = "dd/mm/yyyy"
	ws.freeze_panes = ws.cell(FIRST_DATA_ROW, col["Type"]).coordinate
	# Import reads only the FIRST sheet: the extra sheets go after it (user 14/12/2026)
	_scale_sheet(wb, as_of, bold, wrap, fill)
	_note_sheet(wb, bold)

	out = io.BytesIO()
	wb.save(out)
	return out.getvalue()


def _scale_sheet(wb, as_of, bold, wrap, fill):
	"""Sheet "Thang lương": the Salary Scale in force on the file's date (or today)."""
	from openpyxl.utils import get_column_letter

	on_date = getdate(as_of or business_today())
	scale = scale_for(on_date)
	ws = wb.create_sheet("Thang lương")
	if not scale:
		ws.cell(1, 1, f"Không có thang lương hiệu lực ngày {on_date:%d/%m/%Y}.")
		return
	valid_from = frappe.db.get_value(SCALE_DT, scale, "valid_from")
	ws.cell(1, 1, f"{scale} — hiệu lực từ {getdate(valid_from):%d/%m/%Y}. Chỉ áp cho nhân viên Grade = Worker.").font = bold
	ws.cell(2, 1, "Điền số bậc vào cột Lvl của sheet dữ liệu: các cột Bas, Tech, A_Mov, I_Att để trống sẽ lấy số tiền theo bậc.")
	code_of = {field: code for _c, code, field, _l in CONTRACT_COMPONENTS}
	columns = [("Bậc", None, 7), ("Nhóm bậc", None, 34), ("Tên bậc", None, 34)] + [
		(f"{label} ({code_of[field]})", col, 16) for col, field, label in SCALE_FIELDS
	] + [("Total Gross", "total", 16)]
	for i, (title, _col, width) in enumerate(columns, start=1):
		cell = ws.cell(4, i, title)
		cell.font, cell.alignment, cell.fill = bold, wrap, fill
		ws.column_dimensions[get_column_letter(i)].width = width
	levels = frappe.get_all(
		SCALE_LEVEL_DT,
		filters={"parent": scale, "parenttype": SCALE_DT},
		fields=["level", "tier", "level_title", "total", *[c for c, _f, _l in SCALE_FIELDS]],
		order_by="level asc",
	)
	for r, row in enumerate(levels, start=5):
		ws.cell(r, 1, cint(row.level))
		ws.cell(r, 2, row.tier)
		ws.cell(r, 3, row.level_title)
		for i, (_t, column, _w) in enumerate(columns[3:], start=4):
			ws.cell(r, i, int(flt(row.get(column)))).number_format = "#,##0"
	ws.freeze_panes = "B5"


# Basic instructions for HR, in Vietnamese (user 14/12/2026); keep in step with plan_rows / _plan_row
NOTE_LINES = (
	("HƯỚNG DẪN FILE LƯƠNG HỢP ĐỒNG", "title"),
	("", None),
	("1. Cấu trúc file", "head"),
	("• Sheet đầu tiên (tên dạng yyyymmdd) là dữ liệu. Import CHỈ đọc sheet này: không đổi thứ tự sheet, không đổi tên mã cột ở dòng 4 (Code, Bas, Tech...).", None),
	("• Mỗi dòng là 1 nhân viên, mã ở cột Code (TIQN-xxxx), không để trùng mã. Có thể xoá bớt dòng nhân viên không đổi lương.", None),
	("• Các cột Name, Type, Group, Sec, Pos, DoJ, Con, DoC chỉ để xem, Import không dùng.", None),
	("• Cột Salary (Gross) và IS (lương đóng BH) là công thức, tự tính lại khi sửa số.", None),
	("", None),
	("2. Sửa lương", "head"),
	("• Sửa số tiền ở các cột Bas … I_Eff. Ô trống = 0. Nhập số nguyên (VND), không ghi chữ hay ký hiệu.", None),
	("• Khi đổi lương: BẮT BUỘC điền Ngày hiệu lực (cột Eff) và Lý do (cột Reason).", None),
	("• Người đề xuất (PropBy) và Người duyệt (ApprBy): không bắt buộc; ghi tên hoặc email user ERPNext.", None),
	("• Bậc lương (Lvl): chỉ cho Worker, xem sheet \"Thang lương\". Có bậc mà để trống Bas/Tech/A_Mov/I_Att thì lấy số theo bậc; số khác thang chỉ cảnh báo, không chặn.", None),
	# {si} / {no_si}: filled from Salary Component "In Insurance Salary" (_note_sheet)
	("• Lương đóng BH (IS) = {si} (công thức). Không đóng BH: {no_si}. (Theo ô \"In Insurance Salary\" của Salary Component.)", None),
	("• IS_Override (giống ô Override Insurance Salary trên SSA): ghi 1 để giữ số tự nhập ở cột IS; 0 hoặc bỏ trống = tính theo công thức. IS khác công thức mà IS_Override không phải 1 → lỗi. Người đang override mà đổi lương: số IS KHÔNG tự đổi, sửa lại IS nếu cần.", None),
	("", None),
	("3. Import (danh sách Salary Structure Assignment > Import Contract Salary)", "head"),
	("• Bước Xem trước chưa ghi gì: mỗi dòng là Create / Update Draft / Skip / Error. Kiểm tra cột Old → New Gross, Changed Amounts và các cảnh báo trước khi bấm Import.", None),
	("• Dòng không đổi số tiền nào → Skip. Nhân viên đã nghỉ việc → Skip.", None),
	("• Import tạo SSA NHÁP (hoặc ghi đè SSA nháp đang có). HR mở từng SSA kiểm tra rồi Submit; bấm \"Open Imported Drafts\" để xem danh sách.", None),
	("• Sau khi Submit: danh sách SSA > Create Labor Contract để tạo phụ lục lương (L), rồi Print Contracts để in và ký.", None),
	("", None),
	("4. Các lỗi thường gặp", "head"),
	("• Thiếu Ngày hiệu lực hoặc Lý do khi đổi lương.", None),
	("• Ngày hiệu lực trước ngày vào làm, hoặc sau ngày nghỉ việc.", None),
	("• Đã có SSA đã Submit cùng ngày hiệu lực nhưng số khác: sửa trên form SSA (Cancel → Amend), không Import đè.", None),
	("• SSA nháp do Promotion/Transfer tạo: sửa trên form, Import không ghi đè.", None),
	("• Mã nhân viên sai hoặc trùng dòng; Basic (Bas) = 0.", None),
	("", None),
	("5. Lưu ý", "head"),
	("• Cảnh báo \"→ 0\": một khoản đang có tiền bị để trống. Kiểm tra lại nếu không cố ý bỏ khoản đó.", None),
	("• File có thông tin lương: chỉ lưu và gửi trong phòng Nhân sự.", None),
)


def _note_sheet(wb, bold):
	from openpyxl.styles import Alignment, Font

	ws = wb.create_sheet("Ghi chú")
	ws.column_dimensions["A"].width = 130
	si_fields = si_base_fields()
	si = " + ".join(code for _c, code, f, _l in CONTRACT_COMPONENTS if f in si_fields)
	no_si = ", ".join(code for _c, code, f, _l in CONTRACT_COMPONENTS if f not in si_fields) or "-"
	for r, (text, style) in enumerate(NOTE_LINES, start=1):
		text = text.replace("{si}", si).replace("{no_si}", no_si)
		cell = ws.cell(r, 1, text)
		cell.alignment = Alignment(wrap_text=True, vertical="top")
		if style == "title":
			cell.font = Font(bold=True, size=14)
		elif style == "head":
			cell.font = bold


# ---------------------------------------------------------------------------
# Labor Contract form (phase 2)
# ---------------------------------------------------------------------------
def component_rows():
	"""[{component, field, label, order}] in contract order (Salary Component.custom_contract_order)."""
	orders = dict(
		frappe.get_all(
			"Salary Component",
			filters={"name": ("in", [c[0] for c in CONTRACT_COMPONENTS])},
			fields=["name", "custom_contract_order"],
			as_list=True,
		)
	)
	rows = [
		{"component": c, "field": f, "label": _(label), "label_en": label, "order": cint(orders.get(c)) or 99 + i}
		for i, (c, _code, f, label) in enumerate(CONTRACT_COMPONENTS)
	]
	return sorted(rows, key=lambda x: x["order"])


@frappe.whitelist()
def new_assignment_values(labor_contract):
	"""Values of a new SSA for this contract / appendix: amounts copied from the SSA in
	force (HR only changes what changes)."""
	frappe.has_permission(SSA, "create", throw=True)
	lc = frappe.get_doc(LABOR_CONTRACT, labor_contract)
	lc.check_permission("read")
	emp = frappe.db.get_value("Employee", lc.employee, ["company"], as_dict=True)
	values = {
		"employee": lc.employee,
		"from_date": cstr(lc.start_date),
		"company": emp.company,
	}
	if frappe.db.exists("Salary Structure", {"name": CONTRACT_STRUCTURE, "docstatus": 1}):
		values["salary_structure"] = CONTRACT_STRUCTURE
	source = assignment_at(lc.employee, lc.start_date or business_today()) or assignment_at(
		lc.employee, business_today()
	)
	if source:
		values.update({f: flt(source.get(f)) for f in CONTRACT_FIELDS})
		if cint(source.get("custom_salary_level")):
			values["custom_salary_level"] = cint(source.custom_salary_level)
		if cint(source.custom_si_base_override):
			values.update(custom_si_base_override=1, custom_si_base=flt(source.custom_si_base))
	return values


# ---------------------------------------------------------------------------
# Labor Contract <-> SSA (user 28/11/2026, plan .claude/plans/contract_bound_to_ssa.md):
# every contract / appendix is bound to ONE Salary Structure Assignment
# (Labor Contract.salary_structure_assignment, permlevel 1) and keeps a snapshot of its
# components > 0 for the export and the printed contract. Refreshed from the bound SSA while
# the document is not signed; taken one last time when it is marked Signed (which needs a
# submitted SSA), then frozen. One SSA may back several documents (a 3-year contract after
# a 1-year one, salary unchanged).
# ---------------------------------------------------------------------------
DETAIL_DT = "Labor Contract Salary Detail"
SALARY_CHANGE = "L"  # Labor Contract.change_type: L = salary, C = position, LC = both
POSITION_CHANGE, BOTH_CHANGE = "C", "LC"
SALARY_CHANGES = (SALARY_CHANGE, BOTH_CHANGE)
SNAPSHOT_FIELDS = ["name", "employee", "from_date", "docstatus", "custom_si_base", *CONTRACT_FIELDS]


def salary_snapshot(ssa):
	"""frappe._dict(ssa, rows, gross, insurance) of an SSA - rows = components > 0 in contract order."""
	a = frappe.db.get_value(SSA, ssa, SNAPSHOT_FIELDS, as_dict=True) if ssa else None
	if not a:
		return frappe._dict(ssa=None, rows=[], gross=0, insurance=0)
	rows = [
		{"salary_component": c["component"], "label": c["label_en"], "amount": flt(a.get(c["field"]))}
		for c in component_rows()
		if flt(a.get(c["field"])) > 0
	]
	return frappe._dict(ssa=a.name, rows=rows, gross=contract_gross(a), insurance=flt(a.custom_si_base))


def check_binding(doc, ssa):
	"""The SSA a document is bound to must belong to its employee and be in force on its
	start date; a salary appendix starts on the SSA's From Date. Returns the SSA row."""
	a = frappe.db.get_value(SSA, ssa, ["name", "employee", "from_date", "docstatus"], as_dict=True)
	if not a:
		frappe.throw(_("Salary Structure Assignment {0} does not exist.").format(ssa))
	if a.employee != doc.employee:
		frappe.throw(_("Salary Structure Assignment {0} belongs to employee {1}, not {2}.").format(ssa, a.employee, doc.employee))
	if a.docstatus == 2:
		frappe.throw(_("Salary Structure Assignment {0} is cancelled: choose the submitted one.").format(ssa))
	# Opening contract: started before salaries were tracked - bound to the SSA in force on the
	# Tracking Start Date instead of its own start date
	opening = doc.get("is_opening") and doc.document_type == CONTRACT and tracking_start_date()
	on_date = opening or doc.start_date
	if on_date and getdate(a.from_date) > getdate(on_date):
		frappe.throw(
			_("Salary Structure Assignment {0} starts on {1}, after the Tracking Start Date ({2}).").format(
				ssa, frappe.format(a.from_date, "Date"), frappe.format(on_date, "Date")
			)
			if opening
			else _("Salary Structure Assignment {0} starts on {1}, after this document ({2}).").format(
				ssa, frappe.format(a.from_date, "Date"), frappe.format(doc.start_date, "Date")
			)
		)
	if doc.document_type == APPENDIX and doc.change_type == SALARY_CHANGE and doc.start_date and getdate(a.from_date) != getdate(doc.start_date):
		frappe.throw(
			_("A salary appendix starts on the From Date of its Salary Structure Assignment ({0}).").format(
				frappe.format(a.from_date, "Date")
			)
		)
	if on_date and a.docstatus == 1:
		in_force = assignment_at(doc.employee, on_date, ["name", "from_date"])
		if in_force and in_force.name != a.name:
			_warn(
				_("{0} is in force on {1} (newer than {2}).").format(
					in_force.name, frappe.format(on_date, "Date"), a.name
				)
			)
	return a


def apply_contract_snapshot(doc):
	"""Labor Contract validate: binding + snapshot.
	- new document: an SSA is required (contract and appendix are always bound to one);
	- not signed: snapshot refreshed from the bound SSA;
	- switched to Signed: needs a submitted SSA, last snapshot;
	- signed: frozen. A signed document still without an SSA (signed before salaries were in
	  the system) may get one once, never another."""
	stored = None if doc.is_new() else doc.get_db_value("salary_structure_assignment")
	signing = doc.status == "Signed" and not doc.is_new() and doc.has_value_changed("status")
	# Opening contract on a draft SSA (random data for now, HR fixes the salary - user 12/12/2026):
	# follows the draft until it is submitted, then frozen like any signed document
	opening_draft = bool(doc.get("is_opening") and stored and frappe.db.get_value(SSA, stored, "docstatus") == 0)
	if doc.status == "Signed" and not doc.is_new() and not signing and stored and not opening_draft:
		doc.salary_structure_assignment = stored  # frozen
		return
	ssa = doc.salary_structure_assignment
	if not ssa:
		if doc.is_new() or signing:
			frappe.throw(missing_salary_message(doc))
		doc.salary_gross = doc.insurance_salary = 0
		doc.set("salary_details", [])
		doc.flags.salary_snapshot = salary_snapshot(None)
		return
	a = check_binding(doc, ssa)
	if (
		(doc.is_new() or signing)
		and a.docstatus != 1
		and not (doc.get("is_opening") and a.docstatus == 0)
		and not (doc.is_new() and a.docstatus == 0 and _keeps_opening_draft(doc, ssa))
	):
		frappe.throw(_("Submit Salary Structure Assignment {0} first.").format(ssa))
	snap = salary_snapshot(ssa)
	doc.salary_gross = snap.gross
	doc.insurance_salary = snap.insurance
	doc.set("salary_details", snap.rows)
	doc.flags.salary_snapshot = snap


def _keeps_opening_draft(doc, ssa):
	"""The next contract or a position-only appendix (C) keeps the salary of the opening contract,
	whose SSA may still be the opening draft (user 15/12/2026): it may be created on it; printing
	(labor_contract_print.missing_data) and marking it Signed need the SSA submitted."""
	keeps_salary = doc.document_type == CONTRACT or (doc.document_type == APPENDIX and doc.change_type == "C")
	return keeps_salary and bool(
		frappe.db.exists("Labor Contract", {"is_opening": 1, "salary_structure_assignment": ssa})
	)


def persist_contract_snapshot(doc):
	"""Labor Contract on_update: make sure the snapshot is stored - for a user without
	access to the salary fields (permlevel 1) Frappe puts the stored values back on save."""
	snap = doc.flags.get("salary_snapshot")
	if snap is not None:
		write_snapshot(doc.name, snap)


def missing_salary_message(doc):
	return _("{0}: a contract or appendix must be bound to a submitted Salary Structure Assignment (create it from the assignment, or choose it in the Salary section).").format(
		doc.name or _("New document")
	)


def salary_missing(doc):
	"""Reason a document cannot be signed yet (no submitted SSA bound), else None."""
	ssa = doc.get("salary_structure_assignment")
	if ssa and frappe.db.get_value(SSA, ssa, "docstatus") == 1:
		return None
	return missing_salary_message(doc)


def write_snapshot(name, snap):
	"""Store a snapshot straight in the DB (no save: no side effects, no modified), only
	when it differs from what is stored."""
	stored = frappe.db.get_value(
		LABOR_CONTRACT, name, ["salary_structure_assignment", "salary_gross", "insurance_salary"], as_dict=True
	)
	stored_rows = frappe.get_all(
		DETAIL_DT,
		filters={"parent": name, "parenttype": LABOR_CONTRACT, "parentfield": "salary_details"},
		fields=["salary_component", "label", "amount"],
		order_by="idx asc",
	)
	same = (
		stored
		and (stored.salary_structure_assignment or None) == (snap.ssa or None)
		and flt(stored.salary_gross) == flt(snap.gross)
		and flt(stored.insurance_salary) == flt(snap.insurance)
		and [(r.salary_component, r.label, flt(r.amount)) for r in stored_rows]
		== [(r["salary_component"], r["label"], flt(r["amount"])) for r in snap.rows]
	)
	if same:
		return False
	frappe.db.set_value(
		LABOR_CONTRACT,
		name,
		{"salary_structure_assignment": snap.ssa, "salary_gross": snap.gross, "insurance_salary": snap.insurance},
		update_modified=False,
	)
	frappe.db.delete(DETAIL_DT, {"parent": name, "parenttype": LABOR_CONTRACT, "parentfield": "salary_details"})
	for idx, row in enumerate(snap.rows, start=1):
		frappe.get_doc(
			{"doctype": DETAIL_DT, "parent": name, "parenttype": LABOR_CONTRACT, "parentfield": "salary_details",
			 "idx": idx, **row}
		).db_insert()
	return True


def bind_unbound_contracts(employee):
	"""Documents of the employee still without an SSA (made before salaries were in the
	system) get the SSA in force on their start date - signed ones too, only while empty
	(user 28/11/2026). Returns how many were bound."""
	bound = 0
	for lc in frappe.get_all(
		LABOR_CONTRACT,
		filters={"employee": employee, "salary_structure_assignment": ("is", "not set")},
		fields=["name", "start_date"],
	):
		a = assignment_at(employee, lc.start_date, ["name"]) if lc.start_date else None
		if a:
			bound += write_snapshot(lc.name, salary_snapshot(a.name))
	return bound


def rebind_unsigned(employee):
	"""Unsigned documents follow the SSA in force on their start date (02/12/2026): a contract
	drafted early (renewal made ~30 days ahead by the daily job) moves to a raise submitted later
	from its start date, and documents leave a cancelled SSA. A salary appendix (L / LC) only moves
	to an SSA starting on its own start date. Signed documents never move. Returns how many moved."""
	moved = 0
	for lc in frappe.get_all(
		LABOR_CONTRACT,
		filters={"employee": employee, "status": ("!=", "Signed"), "start_date": ("is", "set")},
		fields=["name", "start_date", "document_type", "change_type", "salary_structure_assignment"],
	):
		a = assignment_at(employee, lc.start_date, ["name", "from_date"])
		if not a or a.name == lc.salary_structure_assignment:
			continue
		if lc.document_type == APPENDIX and lc.change_type in SALARY_CHANGES and getdate(a.from_date) != getdate(lc.start_date):
			continue
		moved += write_snapshot(lc.name, salary_snapshot(a.name))
	return moved


def on_assignment_cancel(doc, method=None):
	"""SSA on_cancel (hooks.py): unsigned documents bound to it move to the SSA now in force."""
	rebind_unsigned(doc.employee)


def opening_contracts_of(ssa):
	return frappe.get_all(LABOR_CONTRACT, filters={"salary_structure_assignment": ssa, "is_opening": 1}, pluck="name")


def validate_opening_binding(doc):
	"""SSA validate: a draft bound to an opening contract must stay the employee's and be in force
	on the Tracking Start Date."""
	if doc.is_new() or doc.docstatus != 0:
		return
	contracts = frappe.get_all(
		LABOR_CONTRACT, filters={"salary_structure_assignment": doc.name, "is_opening": 1}, fields=["name", "employee"]
	)
	if not contracts:
		return
	start = tracking_start_date()
	if any(c.employee != doc.employee for c in contracts):
		frappe.throw(_("Opening contract {0} is bound to this assignment: the employee cannot change.").format(contracts[0].name))
	if start and doc.from_date and getdate(doc.from_date) > start:
		frappe.throw(
			_("Opening contract {0} is bound to this assignment: From Date must be on or before {1}.").format(
				contracts[0].name, frappe.format(start, "Date")
			)
		)


def on_assignment_update(doc, method=None):
	"""SSA on_update (hooks.py): the documents bound to this draft follow its amounts - the opening
	contract, and the next contract / position appendix that keep its salary (user 15/12/2026; they
	cannot be Signed while it is a draft)."""
	if doc.docstatus == 0:
		names = set(opening_contracts_of(doc.name)) | set(
			frappe.get_all(LABOR_CONTRACT, filters={"salary_structure_assignment": doc.name, "status": ("!=", "Signed")}, pluck="name")
		)
		for name in names:
			write_snapshot(name, salary_snapshot(doc.name))


def on_assignment_submit(doc, method=None):
	"""SSA on_submit (hooks.py): an amended SSA takes over the unsigned documents of the one
	it replaces; documents without an SSA get theirs; unsigned ones bound to it refresh;
	unsigned ones starting while it is in force move to it (rebind_unsigned)."""
	if doc.amended_from:
		for name in frappe.get_all(
			LABOR_CONTRACT,
			filters={"salary_structure_assignment": doc.amended_from, "status": ("!=", "Signed")},
			pluck="name",
		):
			write_snapshot(name, salary_snapshot(doc.name))
	bind_unbound_contracts(doc.employee)
	for name in frappe.get_all(
		LABOR_CONTRACT, filters={"salary_structure_assignment": doc.name, "status": ("!=", "Signed")}, pluck="name"
	) + opening_contracts_of(doc.name):  # opening contract: last snapshot, frozen from now on
		write_snapshot(name, salary_snapshot(doc.name))
	rebind_unsigned(doc.employee)


def block_cancel_if_signed(doc, method=None):
	"""SSA before_cancel (hooks.py): a signed contract / appendix stands on this SSA - a
	salary change is a new SSA + appendix, not a cancel."""
	signed = frappe.get_all(
		LABOR_CONTRACT, filters={"salary_structure_assignment": doc.name, "status": "Signed"}, pluck="name"
	)
	if signed:
		frappe.throw(
			_("{0} cannot be cancelled: signed document(s) {1} are bound to it. For a salary change create a new Salary Structure Assignment and a contract appendix.").format(
				doc.name, ", ".join(signed)
			)
		)


def bound_contracts(ssa_names):
	"""{SSA: [Labor Contract rows (name, document_type, start_date, status)]} by start date."""
	out = {}
	if not ssa_names:
		return out
	for lc in frappe.get_all(
		LABOR_CONTRACT,
		filters={"salary_structure_assignment": ("in", list(ssa_names))},
		fields=["name", "salary_structure_assignment", "document_type", "start_date", "status"],
		order_by="start_date asc",
	):
		out.setdefault(lc.salary_structure_assignment, []).append(lc)
	return out


# ---------------------------------------------------------------------------
# Create a contract / appendix from SSAs (button on the SSA form, action on the list)
# ---------------------------------------------------------------------------
NEW_CONTRACT, NEXT_CONTRACT, SALARY_APPENDIX = "New Contract", "Next Contract", "Salary Appendix"
MERGE_APPENDIX = "Salary + Position Appendix"  # the promotion's appendix (C) of that day becomes LC
CONTRACT_FROM_SSA_LIMIT = 200


def _check_contract_permission():
	if not (frappe.has_permission(LABOR_CONTRACT, "create") and can_read_salary()):
		frappe.throw(_("Not permitted to create Labor Contracts from salary assignments."), frappe.PermissionError)


def _propose(ssa):
	"""What "Create Labor Contract" makes from one SSA:
	- employee without any contract -> New Contract (probation, from the joining date);
	- SSA starting after the contract in force started -> Salary Appendix (change L) on its From Date,
	  or - an unsigned position appendix (C, promotion / transfer) already starts that day - that
	  appendix becomes salary + position (LC) on this SSA (Merge);
	- else the next stage of the latest contract (signed, next stage not made yet), when this SSA is
	  the one in force on its start - a renewal with the salary unchanged;
	otherwise nothing, with the reason."""
	from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import (
		_probation_skip_message,
		classify_probation_days,
		leaves_before,
		renewal_window_reason,
	)

	p = frappe._dict(ssa=ssa, action=None, reason=None)
	a = frappe.db.get_value(SSA, ssa, ["name", "employee", "employee_name", "from_date", "docstatus"], as_dict=True)
	if not a:
		p.reason = _("Salary Structure Assignment {0} does not exist.").format(ssa)
		return p
	p.update(employee=a.employee, employee_name=a.employee_name, from_date=cstr(a.from_date))
	if a.docstatus != 1:
		p.reason = _("Submit it first.")
		return p
	emp = frappe.db.get_value(
		"Employee", a.employee, ["status", "date_of_joining", "relieving_date", "custom_probation_days"], as_dict=True
	)
	if emp.status == "Left":
		p.reason = _("Employee has left.")
		return p

	def in_force_is_this(on_date):
		found = assignment_at(a.employee, on_date, ["name"])
		return bool(found and found.name == ssa)

	contracts = frappe.get_all(
		LABOR_CONTRACT,
		filters={"employee": a.employee, "document_type": CONTRACT},
		fields=["name", "start_date", "end_date", "status", "next_contract_type", "next_sign_date", "next_stage_created"],
		order_by="start_date desc",
	)
	if not contracts:
		contract_type, skip = classify_probation_days(emp.custom_probation_days)
		if skip:
			p.reason = _probation_skip_message(skip)
		elif not in_force_is_this(emp.date_of_joining):
			p.reason = _("Not the salary in force on the joining date {0}.").format(frappe.format(emp.date_of_joining, "Date"))
		else:
			p.update(action=NEW_CONTRACT, document_type=CONTRACT, contract_type=contract_type,
			         start_date=cstr(emp.date_of_joining))
		return p

	current = contract_in_force(a.employee, a.from_date)
	if current:
		start = frappe.db.get_value(LABOR_CONTRACT, current, "start_date")
		if getdate(a.from_date) > getdate(start) and not assignment_before(a.employee, a.from_date, ["name"]):
			# first salary of the employee in the system (initial load): no change to record
			p.reason = _("First salary assignment of the employee: no appendix (nothing changed).")
			return p
		if getdate(a.from_date) > getdate(start):
			existing = frappe.db.get_value(
				LABOR_CONTRACT,
				{"employee": a.employee, "document_type": APPENDIX, "start_date": a.from_date},
				["name", "change_type", "status"],
				as_dict=True,
			)
			if existing and existing.change_type == POSITION_CHANGE and existing.status != "Signed":
				p.update(action=MERGE_APPENDIX, document_type=APPENDIX, contract_type=None,
				         start_date=cstr(a.from_date), appendix=existing.name)
			elif existing:
				p.reason = _("Appendix {0} already starts on {1}.").format(existing.name, frappe.format(a.from_date, "Date"))
			else:
				p.update(action=SALARY_APPENDIX, document_type=APPENDIX, contract_type=None,
				         start_date=cstr(a.from_date), parent_contract=current)
			return p

	latest = contracts[0]
	bound = [lc.name for lc in bound_contracts([ssa]).get(ssa, [])]
	if not latest.next_contract_type:
		p.reason = _("{0} is indefinite-term: no next contract.").format(latest.name)
	elif latest.next_stage_created or latest.status != "Signed":
		p.reason = (
			_("Already bound to {0}.").format(", ".join(bound)) if bound
			else _("Current contract {0} is not signed yet.").format(latest.name)
		)
	elif leaves_before(emp.relieving_date, latest.next_sign_date):
		p.reason = _("Employee leaves on {0}: no next contract.").format(frappe.format(emp.relieving_date, "Date"))
	elif renewal_window_reason(latest.name, latest.end_date):
		p.reason = renewal_window_reason(latest.name, latest.end_date)
	elif not in_force_is_this(latest.next_sign_date):
		p.reason = _("Not the salary in force on {0}, when the next contract starts.").format(
			frappe.format(latest.next_sign_date, "Date")
		)
	else:
		p.update(action=NEXT_CONTRACT, document_type=CONTRACT, contract_type=latest.next_contract_type,
		         start_date=cstr(latest.next_sign_date), previous_contract=latest.name, previous_end=cstr(latest.end_date))
	return p


def pending_assignments():
	"""The latest submitted SSA of each Active employee without its own document: none starting
	on its From Date (a renewal starting later may stand on it - rebind_unsigned - and a
	position appendix alone does not count: it may still take the salary, MERGE_APPENDIX).
	Renewals are not here: the daily job / Review Expiring Contracts make them."""
	return frappe.db.sql(
		f"""
		SELECT ssa.name FROM `tab{SSA}` ssa
		JOIN `tabEmployee` emp ON emp.name = ssa.employee AND emp.status = 'Active'
		WHERE ssa.docstatus = 1
		  AND ssa.from_date = (
			SELECT MAX(s2.from_date) FROM `tab{SSA}` s2 WHERE s2.employee = ssa.employee AND s2.docstatus = 1)
		  AND NOT EXISTS (
			SELECT 1 FROM `tab{LABOR_CONTRACT}` lc
			WHERE lc.salary_structure_assignment = ssa.name AND lc.start_date = ssa.from_date
			  AND NOT (lc.document_type = %(appendix)s AND IFNULL(lc.change_type, '') = %(position)s))
		ORDER BY ssa.from_date, ssa.employee
		""",
		{"appendix": APPENDIX, "position": POSITION_CHANGE},
		pluck=True,
	)


def _ssa_names(assignments):
	names = frappe.parse_json(assignments) if isinstance(assignments, str) else assignments
	names = list(dict.fromkeys(names or []))
	if not names:
		frappe.throw(_("Select at least one Salary Structure Assignment."))
	if len(names) > CONTRACT_FROM_SSA_LIMIT:
		frappe.throw(_("At most {0} assignments at a time.").format(CONTRACT_FROM_SSA_LIMIT))
	return names


@frappe.whitelist()
def propose_contracts(assignments=None):
	"""Preview of "Create Labor Contract" - writes nothing. Without `assignments` (nothing
	ticked on the list): the SSAs still waiting for their document, only those with
	something to create, at most CONTRACT_FROM_SSA_LIMIT (create, then run again)."""
	_check_contract_permission()
	names = frappe.parse_json(assignments) if isinstance(assignments, str) else assignments
	if names:
		return {"rows": [_propose(name) for name in _ssa_names(names)], "more": 0}
	rows = [p for p in (_propose(name) for name in pending_assignments()) if p.action]
	return {"rows": rows[:CONTRACT_FROM_SSA_LIMIT], "more": max(len(rows) - CONTRACT_FROM_SSA_LIMIT, 0)}


@frappe.whitelist(methods=["POST"])
def create_contracts(assignments):
	"""Create the proposed documents (Upcoming, bound to their SSA); each row on its own
	savepoint, a failing row never blocks the others."""
	from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import (
		_create_initial_labor_contract,
		_draft_next_stage,
	)

	_check_contract_permission()
	out = []
	for name in _ssa_names(assignments):
		p = _propose(name)
		if p.action:
			frappe.db.savepoint("contract_from_ssa")
			try:
				if p.action == NEW_CONTRACT:
					p.labor_contract = _create_initial_labor_contract(p.employee, p.ssa)
				elif p.action == NEXT_CONTRACT:
					p.labor_contract = _draft_next_stage(
						p.previous_contract, p.employee, p.contract_type, p.previous_end, p.ssa
					)
				elif p.action == MERGE_APPENDIX:
					appendix = frappe.get_doc(LABOR_CONTRACT, p.appendix)
					appendix.change_type = BOTH_CHANGE
					appendix.salary_structure_assignment = p.ssa
					appendix.save(ignore_permissions=True)
					p.labor_contract = appendix.name
				else:
					p.labor_contract = frappe.get_doc(
						{
							"doctype": LABOR_CONTRACT,
							"employee": p.employee,
							"document_type": APPENDIX,
							"start_date": p.start_date,
							"change_type": SALARY_CHANGE,
							"status": "Upcoming",
							"reference_doctype": SSA,
							"reference_name": p.ssa,
							"salary_structure_assignment": p.ssa,
						}
					).insert(ignore_permissions=True).name
			except Exception as exc:
				frappe.db.rollback(save_point="contract_from_ssa")
				message = cstr(getattr(exc, "message", None) or exc) or exc.__class__.__name__
				p.reason, p.labor_contract = re.sub(r"<[^>]+>", "", message), None
			frappe.clear_messages()
		out.append(p)
	return out


def get_ssa_dashboard(data=None):
	"""override_doctype_dashboards (hooks.py): SSA Connections lists the Labor Contracts whose
	salary snapshot uses it (Labor Contract.salary_structure_assignment) - all of them, not
	only the one in the SSA's own custom_labor_contract field."""
	data = frappe._dict(data or {})
	field = "salary_structure_assignment"
	if not data.get("fieldname"):
		data.fieldname = field
	elif data.fieldname != field:
		data.setdefault("non_standard_fieldnames", {})[LABOR_CONTRACT] = field
	data.setdefault("transactions", []).append({"label": _("Labor Contract"), "items": [LABOR_CONTRACT]})
	return data


def salary_columns_for(rows):
	"""{Labor Contract name: {amounts, gross, previous_gross}} for the Export, from the
	snapshot stored on each document (what is printed / was signed). `rows` = documents
	with name, employee, start_date, document_type. Previous gross (appendix) = SSA in
	force the day before."""
	names = [r.name for r in rows]
	if not names:
		return {}
	field_of = {c[0]: c[2] for c in CONTRACT_COMPONENTS}
	heads = {
		h.name: h
		for h in frappe.get_all(
			LABOR_CONTRACT, filters={"name": ("in", names)}, fields=["name", "salary_structure_assignment", "salary_gross"]
		)
	}
	details = {}
	for d in frappe.get_all(
		DETAIL_DT,
		filters={"parent": ("in", names), "parenttype": LABOR_CONTRACT},
		fields=["parent", "salary_component", "amount"],
	):
		details.setdefault(d.parent, {})[field_of.get(d.salary_component)] = flt(d.amount)
	out = {}
	for r in rows:
		head = heads.get(r.name)
		if not (head and head.salary_structure_assignment):
			continue
		previous = None
		if r.document_type == APPENDIX and r.start_date:
			before = assignment_before(r.employee, r.start_date)
			previous = contract_gross(before) if before else None
		out[r.name] = {
			"amounts": {f: (details.get(r.name) or {}).get(f, 0) for f in CONTRACT_FIELDS},
			"gross": flt(head.salary_gross),
			"previous_gross": previous,
		}
	return out


# ---------------------------------------------------------------------------
# Contract Salary Tool (bulk create on the UI, plan .claude/plans/bulk_contract_salary.md)
# ---------------------------------------------------------------------------
# New hires come in small batches (3-9 people, twice a week). HR picks the employees, a level
# per row (amounts from the scale, editable), and the tool creates DRAFT assignments (user
# 28/11/2026) - the approver submits them (list view: select -> Actions -> Submit). Rows go
# through the same planner as the Excel import (`_plan_row`), so the checks are the same.
BULK_LIMIT = 100
CREATED = "Created"


def _check_bulk_permission():
	if not frappe.has_permission(SSA, "create"):
		frappe.throw(_("Not permitted to create Salary Structure Assignments."), frappe.PermissionError)


@frappe.whitelist()
def bulk_get_employees(joined_from, joined_to, department=None, designation=None):
	"""Employees not left, joined in the range, with no Salary Structure Assignment yet
	(draft or submitted). From Date = start of the document that sets the salary (new hire:
	the probation contract = joining date), as the import does."""
	_check_bulk_permission()
	if getdate(joined_from) > getdate(joined_to):
		frappe.throw(_("Joined From must be on or before Joined To."))
	filters = {
		"status": ("!=", "Left"),
		"date_of_joining": ("between", [getdate(joined_from), getdate(joined_to)]),
	}
	if department:
		filters["department"] = department
	if designation:
		filters["designation"] = designation
	employees = frappe.get_list(
		"Employee",
		filters=filters,
		fields=["name as employee", "employee_name", "designation", "department", "date_of_joining"],
		order_by="date_of_joining asc, name asc",
		limit_page_length=0,
	)
	if not employees:
		return []
	covered = set(
		frappe.get_all(
			SSA,
			filters={"employee": ("in", [e.employee for e in employees]), "docstatus": ("<", 2)},
			pluck="employee",
		)
	)
	today = getdate(business_today())
	out = []
	for e in employees:
		if e.employee in covered:
			continue
		start, _document = salary_document_at(e.employee, max(today, getdate(e.date_of_joining)))
		e.from_date = cstr(start or e.date_of_joining)
		e.date_of_joining = cstr(e.date_of_joining)
		out.append(e)
	return out


def _bulk_plan(rows, common):
	"""Planned rows (`_plan_row`) for the tool's grid rows + the common values."""
	rows = frappe.parse_json(rows) or []
	common = frappe._dict(frappe.parse_json(common) or {})
	rows = [frappe._dict(r) for r in rows if cstr(frappe._dict(r).employee).strip()]
	if not rows:
		frappe.throw(_("Add at least one employee."))
	if len(rows) > BULK_LIMIT:
		frappe.throw(
			_("At most {0} employees at a time: use Import Contract Salary for more.").format(BULK_LIMIT)
		)
	raw_rows = []
	for i, row in enumerate(rows, start=1):
		raw = {
			"row": cint(row.idx) or i,
			"employee": cstr(row.employee).strip(),
			"level": row.level or None,
			"from_date": row.from_date or None,
			"reason": common.reason,
			"proposed_by": common.proposed_by,
			"approved_by": common.approved_by,
			"note": row.note or common.note,
		}
		for field in CONTRACT_FIELDS:
			raw[field] = row.get(field)
		raw_rows.append(raw)
	return plan_rows(raw_rows, business_today())


def _bulk_out(r):
	out = _row_out(r)
	out["amounts"] = r.get("amounts") or {}
	out["ssa"] = r.get("ssa")
	return out


@frappe.whitelist()
def bulk_preview(rows, common=None):
	"""Check the rows without writing anything."""
	_check_bulk_permission()
	planned = _bulk_plan(rows, common)
	frappe.db.rollback()
	frappe.clear_messages()
	return [_bulk_out(r) for r in planned]


@frappe.whitelist(methods=["POST"])
def bulk_create(rows, common=None):
	"""Create a DRAFT assignment for each valid row, each in its own transaction (a failing
	row never blocks the others). Rows with errors or unchanged are left as they are."""
	_check_bulk_permission()
	planned = _bulk_plan(rows, common)
	for r in planned:
		if r.action != CREATE:
			continue
		try:
			r.ssa = create_assignment(r, submit=False)
			frappe.db.commit()
			r.action = CREATED
		except Exception as exc:
			frappe.db.rollback()
			message = cstr(getattr(exc, "message", None) or exc) or exc.__class__.__name__
			r.action = ERROR
			r.messages.append(re.sub(r"<[^>]+>", "", message))
		frappe.clear_messages()  # level warnings of each row: shown in the grid, not as popups
	return [_bulk_out(r) for r in planned]

