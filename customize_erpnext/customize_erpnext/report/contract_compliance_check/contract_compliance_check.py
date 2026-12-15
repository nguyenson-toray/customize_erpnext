# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Contract Compliance Check (plan .claude/plans/contract_salary_reports.md, P1, user 14/12/2026).

One row = one problem with an employee's contracts / salary papers, with what to do about it.
No amounts are shown (HR User reads it; amounts are in the Salary Change Report).
`get_issues()` is shared with the Labor Contract dashboard and the Monday email.
"""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, getdate

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import APPENDIX, business_today, excluded_employees
from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_FIELDS

OVERDUE_LEGAL_DAYS = 30  # Labor Code 2019, Article 20.2 (as Labor Contract Report)

# code: (title, action) - no severity (user 14/12/2026); rows follow this order
ISSUES = {
	"NO_CONTRACT": ("No contract", "Create the contract (or the opening contract)."),
	"UNSIGNED_IN_FORCE": ("Contract in force not signed", "Print, sign, then Mark as Signed."),
	"OVERDUE_30": ("Not signed more than 30 days", "Sign now: past 30 days a fixed-term contract may become indefinite-term."),
	"SALARY_WITHOUT_APPENDIX": ("Salary changed without appendix", "Create the salary appendix (L) from the Salary Structure Assignment."),
	"POSITION_WITHOUT_APPENDIX": ("Designation changed without appendix", "Create Contract Appendix on the Promotion / Transfer."),
	"EMPLOYMENT_TYPE_MISMATCH": ("Employment Type differs from the contract", "Save the contract again (or wait for the nightly job)."),
	"SIGNED_NO_SCAN": ("Signed without scan", "Upload the signed scan."),
	"AUTO_SUBMIT_FAILED": ("Auto submit failed", "Fix the reason, then submit the document."),
	"DRAFT_SSA": ("Bound to a draft salary assignment", "Enter the real salary and submit the Salary Structure Assignment."),
}
DEFAULT_HIDDEN = ("DRAFT_SSA",)  # 1 row per opening contract while the opening salaries are drafts


def execute(filters=None):
	filters = frappe._dict(filters or {})
	as_of = getdate(filters.as_of or business_today())
	codes = _codes(filters)
	rows = get_issues(as_of, codes)
	rows = [r for r in rows if _match(r, filters)]
	return get_columns(), rows, None, None, get_summary(rows)


def _codes(filters):
	chosen = filters.get("issue") or []
	if isinstance(chosen, str):
		chosen = frappe.parse_json(chosen) if chosen.startswith("[") else [c for c in chosen.split(",") if c]
	return [c for c in chosen if c in ISSUES] or [c for c in ISSUES if c not in DEFAULT_HIDDEN]


def _match(row, filters):
	for field in ("employee", "section", "group"):
		if filters.get(field) and row.get(field) != filters.get(field):
			return False
	return True


# ---------------------------------------------------------------------------
# Issues
# ---------------------------------------------------------------------------
def get_issues(as_of=None, codes=None):
	"""[dict] sorted by issue (ISSUES order), employee. `codes` None = every issue."""
	as_of = getdate(as_of or business_today())
	codes = list(codes or ISSUES)
	employees = _employees(as_of)
	rows = []
	for code in codes:
		finder = FINDERS[code]
		for found in finder(as_of, employees):
			emp = employees.get(found.get("employee")) or frappe._dict()
			title, action = ISSUES[code]
			rows.append(frappe._dict(
				issue_code=code,
				issue=_(title),
				employee=found.get("employee"),
				employee_name=emp.get("employee_name") or found.get("employee_name"),
				section=emp.get("custom_section"),
				group=emp.get("custom_group"),
				document_type=found.get("document_type"),
				document=found.get("document"),
				salary_assignment=found.get("salary_assignment"),
				detail=found.get("detail") or "",
				action=_(action),
			))
	order = list(ISSUES)
	rows.sort(key=lambda r: (order.index(r.issue_code), r.employee or ""))
	return rows


def _employees(as_of):
	"""Employees working on `as_of` (relieving_date = first day off)."""
	rows = frappe.db.sql(
		"""
		SELECT name, employee_name, custom_section, custom_group, employment_type,
			custom_probation_days, date_of_joining
		FROM `tabEmployee`
		WHERE status != 'Left' AND date_of_joining <= %(d)s
		  AND (relieving_date IS NULL OR relieving_date > %(d)s)
		  AND name NOT IN %(excluded)s
		""",
		{"d": as_of, "excluded": excluded_employees()},
		as_dict=True,
	)
	return {r.name: r for r in rows}


def _in(employees):
	return tuple(employees) or ("",)


def _contracts_in_force(as_of, employees):
	"""{employee: latest Contract covering as_of}."""
	rows = frappe.db.sql(
		"""
		SELECT name, employee, contract_type, status, start_date, is_opening, salary_structure_assignment
		FROM `tabLabor Contract`
		WHERE document_type = 'Contract' AND employee IN %(emps)s
		  AND start_date <= %(d)s AND (end_date IS NULL OR end_date >= %(d)s)
		ORDER BY start_date ASC, creation ASC
		""",
		{"emps": _in(employees), "d": as_of},
		as_dict=True,
	)
	return {r.employee: r for r in rows}  # the last one (latest start) wins


def _no_contract(as_of, employees):
	in_force = _contracts_in_force(as_of, employees)
	for name, emp in employees.items():
		if name in in_force:
			continue
		detail = _("Joined {0}.").format(frappe.format(emp.date_of_joining, "Date"))
		if not (emp.custom_probation_days or "").strip():
			detail += " " + _("Probation Days is empty on the Employee.")
		yield {"employee": name, "detail": detail}


def _unsigned_in_force(as_of, employees):
	for c in _contracts_in_force(as_of, employees).values():
		if c.status == "Signed":
			continue
		late = date_diff(as_of, c.start_date)
		if late > OVERDUE_LEGAL_DAYS:
			continue  # OVERDUE_30
		yield {"employee": c.employee, "document_type": "Contract", "document": c.name,
			"detail": _("{0}, from {1}, status {2}.").format(_(c.contract_type), frappe.format(c.start_date, "Date"), _(c.status))}


def _overdue_30(as_of, employees):
	rows = frappe.db.sql(
		"""
		SELECT lc.name, lc.employee, lc.document_type, lc.contract_type, lc.change_type, lc.start_date
		FROM `tabLabor Contract` lc
		INNER JOIN `tabEmployee` emp ON emp.name = lc.employee
		WHERE lc.status IN ('Upcoming', 'Overdue') AND lc.employee IN %(emps)s
		  AND lc.start_date < %(limit)s
		  AND (emp.relieving_date IS NULL OR emp.relieving_date > lc.start_date)
		""",
		{"emps": _in(employees), "limit": add_days(as_of, -OVERDUE_LEGAL_DAYS)},
		as_dict=True,
	)
	for r in rows:
		kind = _("Appendix {0}").format(r.change_type or "") if r.document_type == APPENDIX else _(r.contract_type)
		yield {"employee": r.employee, "document_type": r.document_type, "document": r.name,
			"detail": _("{0}, from {1}: {2} days not signed.").format(kind, frappe.format(r.start_date, "Date"), date_diff(as_of, r.start_date))}


def _salary_without_appendix(as_of, employees):
	"""The submitted SSA in force is bound to no document and its contract amounts differ from
	the SSA of the latest document that started before it (salary raised, no appendix L)."""
	fields = ", ".join(f"s.{f}" for f in CONTRACT_FIELDS)
	current = frappe.db.sql(
		f"""
		SELECT s.name, s.employee, s.from_date, {fields}
		FROM `tabSalary Structure Assignment` s
		WHERE s.docstatus = 1 AND s.employee IN %(emps)s AND s.from_date <= %(d)s
		  AND NOT EXISTS (SELECT 1 FROM `tabSalary Structure Assignment` n
			WHERE n.employee = s.employee AND n.docstatus = 1 AND n.from_date <= %(d)s
			  AND (n.from_date > s.from_date OR (n.from_date = s.from_date AND n.creation > s.creation)))
		  AND NOT EXISTS (SELECT 1 FROM `tabLabor Contract` lc WHERE lc.salary_structure_assignment = s.name)
		""",
		{"emps": _in(employees), "d": as_of},
		as_dict=True,
	)
	for s in current:
		doc = frappe.db.sql(
			"""
			SELECT name, document_type, salary_structure_assignment, start_date FROM `tabLabor Contract`
			WHERE employee = %(e)s AND start_date < %(f)s AND salary_structure_assignment IS NOT NULL
			ORDER BY start_date DESC, creation DESC LIMIT 1
			""",
			{"e": s.employee, "f": s.from_date},
			as_dict=True,
		)
		if not doc:
			continue  # no contract at all: NO_CONTRACT
		doc = doc[0]
		bound = frappe.db.get_value("Salary Structure Assignment", doc.salary_structure_assignment, list(CONTRACT_FIELDS), as_dict=True) or {}
		if all(flt(s.get(f)) == flt(bound.get(f)) for f in CONTRACT_FIELDS):
			continue  # same contract salary: nothing to sign
		yield {"employee": s.employee, "salary_assignment": s.name, "document_type": doc.document_type, "document": doc.name,
			"detail": _("{0} from {1}; the last document {2} has {3}.").format(
				s.name, frappe.format(s.from_date, "Date"), doc.name, doc.salary_structure_assignment)}


def _position_without_appendix(as_of, employees):
	"""Submitted Promotion / Transfer changing the designation, effective from the Tracking Start
	Date (earlier changes are on paper outside the system), with no appendix."""
	start = frappe.db.get_single_value("Labor Contract Settings", "tracking_start_date")
	for doctype, date_field in (("Employee Promotion", "promotion_date"), ("Employee Transfer", "transfer_date")):
		rows = frappe.db.sql(
			f"""
			SELECT d.name, d.employee, d.{date_field} AS effective, h.current, h.new
			FROM `tab{doctype}` d
			INNER JOIN `tabEmployee Property History` h ON h.parent = d.name AND h.parenttype = %(dt)s
				AND h.fieldname = 'designation'
			WHERE d.docstatus = 1 AND d.employee IN %(emps)s AND d.{date_field} <= %(d)s
			  AND (%(start)s IS NULL OR d.{date_field} >= %(start)s)
			  AND IFNULL(h.current, '') != IFNULL(h.new, '')
			  AND NOT EXISTS (SELECT 1 FROM `tabLabor Contract` lc
				WHERE lc.reference_doctype = %(dt)s AND lc.reference_name = d.name)
			""",
			{"dt": doctype, "emps": _in(employees), "d": as_of, "start": start},
			as_dict=True,
		)
		for r in rows:
			yield {"employee": r.employee, "document_type": doctype, "document": r.name,
				"detail": _("{0} → {1} from {2}.").format(r.current or "", r.new or "", frappe.format(r.effective, "Date"))}


def _employment_type_mismatch(as_of, employees):
	for c in _contracts_in_force(as_of, employees).values():
		emp = employees[c.employee]
		if c.status == "Signed" and c.contract_type and emp.employment_type != c.contract_type:
			yield {"employee": c.employee, "document_type": "Contract", "document": c.name,
				"detail": _("Employee: {0} · contract: {1}.").format(_(emp.employment_type or "-"), _(c.contract_type))}


def _signed_no_scan(as_of, employees):
	"""Opening contracts left out: signed on paper before the system (user 14/12/2026)."""
	rows = frappe.db.sql(
		"""
		SELECT name, employee, document_type, contract_type, change_type, signed_on
		FROM `tabLabor Contract`
		WHERE status = 'Signed' AND IFNULL(scan, '') = '' AND employee IN %(emps)s
		  AND IFNULL(is_opening, 0) = 0
		""",
		{"emps": _in(employees)},
		as_dict=True,
	)
	for r in rows:
		yield {"employee": r.employee, "document_type": r.document_type, "document": r.name,
			"detail": _("Signed on {0}.").format(frappe.format(r.signed_on, "Date")) if r.signed_on else ""}


def _auto_submit_failed(as_of, employees):
	from customize_erpnext.overrides.employee_property.auto_submit import due_drafts, last_failure

	if as_of != getdate(business_today()):
		return  # the drafts due "today" only
	for doctype, r in due_drafts():
		if r.employee not in employees:
			continue
		yield {"employee": r.employee, "employee_name": r.employee_name, "document_type": doctype, "document": r.name,
			"detail": last_failure(doctype, r.name)}


def _draft_ssa(as_of, employees):
	rows = frappe.db.sql(
		"""
		SELECT lc.name, lc.employee, lc.document_type, lc.salary_structure_assignment
		FROM `tabLabor Contract` lc
		INNER JOIN `tabSalary Structure Assignment` s ON s.name = lc.salary_structure_assignment AND s.docstatus = 0
		WHERE lc.employee IN %(emps)s
		""",
		{"emps": _in(employees)},
		as_dict=True,
	)
	for r in rows:
		yield {"employee": r.employee, "document_type": r.document_type, "document": r.name,
			"salary_assignment": r.salary_structure_assignment}


FINDERS = {
	"NO_CONTRACT": _no_contract,
	"UNSIGNED_IN_FORCE": _unsigned_in_force,
	"OVERDUE_30": _overdue_30,
	"SALARY_WITHOUT_APPENDIX": _salary_without_appendix,
	"POSITION_WITHOUT_APPENDIX": _position_without_appendix,
	"EMPLOYMENT_TYPE_MISMATCH": _employment_type_mismatch,
	"SIGNED_NO_SCAN": _signed_no_scan,
	"AUTO_SUBMIT_FAILED": _auto_submit_failed,
	"DRAFT_SSA": _draft_ssa,
}


def count_issues(as_of=None):
	"""Number of issues shown by default (dashboard card + Monday email)."""
	return len(get_issues(as_of, [c for c in ISSUES if c not in DEFAULT_HIDDEN]))


# ---------------------------------------------------------------------------
# Columns / summary
# ---------------------------------------------------------------------------
def get_columns():
	return [
		{"fieldname": "issue", "label": _("Issue"), "fieldtype": "Data", "width": 230},
		{"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 110},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 170},
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Link", "options": "Section", "width": 110},
		{"fieldname": "group", "label": _("Group"), "fieldtype": "Link", "options": "Group", "width": 110},
		{"fieldname": "document_type", "label": _("Document Type"), "fieldtype": "Data", "hidden": 1},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 170},
		{"fieldname": "salary_assignment", "label": _("Salary Structure Assignment"), "fieldtype": "Link",
			"options": "Salary Structure Assignment", "width": 160},
		{"fieldname": "detail", "label": _("Detail"), "fieldtype": "Data", "width": 300},
		{"fieldname": "action", "label": _("What to Do"), "fieldtype": "Data", "width": 300},
		{"fieldname": "issue_code", "label": _("Issue Code"), "fieldtype": "Data", "hidden": 1},
	]


def get_summary(rows):
	"""Total + one card per issue found."""
	out = [{"value": len(rows), "label": _("Issues"), "indicator": "Red" if rows else "Green", "datatype": "Int"}]
	for code, (title, _action) in ISSUES.items():
		n = sum(1 for r in rows if r.issue_code == code)
		if n:
			out.append({"value": n, "label": _(title), "indicator": "Orange", "datatype": "Int"})
	return out


@frappe.whitelist()
def issue_options():
	return [{"value": code, "label": _(ISSUES[code][0])} for code in ISSUES]
