# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Contract salary from the Salary Structure Assignments, with the columns of HR's salary file
(File luong mau-Thu nghiem ERP.xlsx): employee, contract, effective date, reason, proposer /
approver, level, the 11 components, gross, insurance salary, note.

Show:
  In Force - the assignment in force on "As Of" (one row per employee)
  History  - every submitted assignment starting on or before "As Of"
  Drafts   - assignments not submitted yet (e.g. made by the Contract Salary Tool)
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from customize_erpnext.overrides.payroll.contract_salary import (
	CONTRACT_COMPONENTS,
	CONTRACT_FIELDS,
	business_today,
	contract_gross,
)

IN_FORCE, HISTORY, DRAFTS = "In Force", "History", "Drafts"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	frappe.has_permission("Salary Structure Assignment", "read", throw=True)
	filters.show = filters.show or IN_FORCE
	filters.as_of = getdate(filters.as_of or business_today())
	return get_columns(filters), get_data(filters)


def get_columns(filters):
	def col(fieldname, label, fieldtype="Data", width=110, options=None):
		c = {"fieldname": fieldname, "label": _(label), "fieldtype": fieldtype, "width": width}
		if options:
			c["options"] = options
		return c

	columns = [
		col("employee", "Employee", "Link", 105, "Employee"),
		col("employee_name", "Employee Name", width=170),
		col("direct_indirect", "Direct / Indirect", width=90),
		col("group", "Group", "Link", 100, "Group"),
		col("section", "Section", "Link", 100, "Section"),
		col("designation", "Designation", "Link", 130, "Designation"),
		col("date_of_joining", "Date of Joining", "Date", 100),
		# Documents bound to the assignment (one SSA may back several): latest first
		col("labor_contract", "Labor Contract", "Data", 150),
		col("contract_date", "Contract Date", "Date", 100),
		col("from_date", "Effective Date", "Date", 100),
		col("reason", "Salary Change Reason", width=140),
		col("proposed_by", "Proposed By", width=130),
		col("approved_by", "Approved By", width=130),
		# Data, not Int: the total row must not add the levels up
		col("salary_level", "Salary Level", width=70),
	]
	columns += [col(field, label, "Currency", 120) for _c, _code, field, label in CONTRACT_COMPONENTS]
	columns += [
		col("gross", "Gross Salary", "Currency", 125),
		col("insurance_salary", "Insurance Salary", "Currency", 125),
		col("on_scale", "On Scale", "Check", 70),
		col("note", "Note", width=150),
		col("salary_structure_assignment", "Salary Structure Assignment", "Link", 150, "Salary Structure Assignment"),
	]
	if filters.show == DRAFTS:
		columns.append(col("owner", "Created By", width=130))
	return columns


def get_data(filters):
	values = {"as_of": filters.as_of}
	if filters.show == HISTORY:
		ssa = "SELECT * FROM `tabSalary Structure Assignment` WHERE docstatus = 1 AND from_date <= %(as_of)s"
	elif filters.show == DRAFTS:
		ssa = "SELECT * FROM `tabSalary Structure Assignment` WHERE docstatus = 0"
	else:
		ssa = """
			SELECT s.* FROM `tabSalary Structure Assignment` s
			JOIN (
				SELECT employee, MAX(from_date) AS from_date FROM `tabSalary Structure Assignment`
				WHERE docstatus = 1 AND from_date <= %(as_of)s GROUP BY employee
			) m ON m.employee = s.employee AND m.from_date = s.from_date
			WHERE s.docstatus = 1
		"""
	join = "LEFT JOIN" if (filters.show == IN_FORCE and cint(filters.without_salary)) else "JOIN"

	conditions = []
	for key, column in (
		("employee_status", "e.status"),
		("employee", "e.name"),
		("direct_indirect", "e.custom_direct_indirect"),
		("section", "e.custom_section"),
		("group", "e.custom_group"),
		("designation", "e.designation"),
	):
		if filters.get(key):
			conditions.append(f"{column} = %({key})s")
			values[key] = filters.get(key)
	if cint(filters.salary_level):
		conditions.append("s.custom_salary_level = %(salary_level)s")
		values["salary_level"] = cint(filters.salary_level)
	where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

	rows = frappe.db.sql(
		f"""
		SELECT e.name AS employee, e.employee_name, e.custom_direct_indirect AS direct_indirect,
		       e.custom_group AS `group`, e.custom_section AS section, e.designation, e.date_of_joining,
		       s.name AS salary_structure_assignment, s.from_date, lc.labor_contract, lc.contract_date, s.custom_salary_change_reason AS reason,
		       COALESCE(up.full_name, s.custom_proposed_by) AS proposed_by,
		       COALESCE(ua.full_name, s.custom_approved_by) AS approved_by,
		       s.custom_salary_level AS salary_level, s.custom_on_scale AS on_scale,
		       s.custom_si_base AS insurance_salary, s.custom_salary_note AS note, s.owner,
		       {", ".join("s." + f for f in CONTRACT_FIELDS)}
		FROM `tabEmployee` e
		{join} ({ssa}) s ON s.employee = e.name
		LEFT JOIN (
			SELECT salary_structure_assignment,
			       GROUP_CONCAT(name ORDER BY start_date DESC SEPARATOR ', ') AS labor_contract,
			       MAX(start_date) AS contract_date
			FROM `tabLabor Contract` WHERE IFNULL(salary_structure_assignment, '') != ''
			GROUP BY salary_structure_assignment
		) lc ON lc.salary_structure_assignment = s.name
		LEFT JOIN `tabUser` up ON up.name = s.custom_proposed_by
		LEFT JOIN `tabUser` ua ON ua.name = s.custom_approved_by
		{where}
		ORDER BY e.name, s.from_date
		""",
		values,
		as_dict=True,
	)
	for r in rows:
		r.salary_level = cint(r.salary_level) or None
		if r.salary_structure_assignment:
			r.gross = contract_gross(r)
			r.insurance_salary = flt(r.insurance_salary)
	return rows
