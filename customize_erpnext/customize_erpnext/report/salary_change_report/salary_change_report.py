# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Salary Change Report (plan .claude/plans/contract_salary_reports.md, P2, user 14/12/2026).

One row = one submitted Salary Structure Assignment that changes the contract salary of an
employee: old -> new gross, the difference, which amounts changed, why, who approved it, where it
came from and the appendix that carries it. Amounts: only for whoever can read SSAs (user 14/12).
"""

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, get_first_day, getdate

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import business_today, positions_at
from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_COMPONENTS, CONTRACT_FIELDS, contract_gross

SSA = "Salary Structure Assignment"
LABEL = {c[2]: c[3] for c in CONTRACT_COMPONENTS}
SOURCES = {
	"Employee Promotion": "Promotion",
	"Employee Transfer": "Transfer",
}
MANUAL = "Manual"


def execute(filters=None):
	frappe.has_permission(SSA, "read", throw=True)
	filters = frappe._dict(filters or {})
	today = getdate(business_today())
	filters.from_date = getdate(filters.from_date or get_first_day(today).replace(month=1))
	filters.to_date = getdate(filters.to_date or today)
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data), get_summary(data)


def get_data(filters):
	conditions, values = ["s.docstatus = 1", "s.from_date BETWEEN %(from_date)s AND %(to_date)s"], dict(filters)
	for key, column in (
		("employee", "s.employee"),
		("section", "e.custom_section"),
		("group", "e.custom_group"),
		("grade", "e.grade"),
		("direct_indirect", "e.custom_direct_indirect"),
	):
		if filters.get(key):
			conditions.append(f"{column} = %({key})s")
	amounts = ", ".join(f"s.{f}" for f in CONTRACT_FIELDS)
	rows = frappe.db.sql(
		f"""
		SELECT s.name AS ssa, s.employee, s.from_date, s.custom_previous_assignment AS previous_ssa,
			s.custom_salary_change_reason AS reason, s.custom_proposed_by AS proposed_by,
			s.custom_approved_by AS approved_by, s.custom_source_doctype AS source_doctype,
			s.custom_source_name AS source_name, s.custom_salary_level AS salary_level, {amounts},
			e.employee_name, e.custom_section AS section, e.custom_group AS `group`, e.grade,
			e.custom_direct_indirect AS direct_indirect
		FROM `tab{SSA}` s
		INNER JOIN `tabEmployee` e ON e.name = s.employee
		WHERE {" AND ".join(conditions)}
		ORDER BY s.from_date DESC, s.employee
		""",
		values,
		as_dict=True,
	)
	_fill_previous(rows)
	previous = _assignments([r.previous_ssa for r in rows if r.previous_ssa])
	appendix = _documents([r.ssa for r in rows])
	positions = positions_at([(r.employee, r.from_date) for r in rows])

	out = []
	for r, pos in zip(rows, positions):
		prev = previous.get(r.previous_ssa)
		if not prev and not filters.include_first:
			continue  # first / opening assignment: nothing to compare with
		r.designation = pos.get("designation")
		if filters.designation and r.designation != filters.designation:
			continue
		r.new_gross = contract_gross(r)
		r.old_gross = contract_gross(prev) if prev else None
		r.difference = r.new_gross - r.old_gross if prev else None
		r.percent = (r.difference / r.old_gross * 100) if prev and r.old_gross else None
		if prev and not r.difference and _same(r, prev):
			continue  # date / note only: not a salary change
		if filters.change == "Increase" and not (r.difference or 0) > 0:
			continue
		if filters.change == "Decrease" and not (r.difference or 0) < 0:
			continue
		r.changes = _changes(r, prev) if prev else _("First assignment")
		r.old_level = prev.custom_salary_level if prev else None
		r.levels = _levels(r.old_level, r.salary_level)
		r.source = _(SOURCES.get(r.source_doctype, MANUAL))
		if filters.source and SOURCES.get(r.source_doctype, MANUAL) != filters.source:
			continue
		doc = appendix.get(r.ssa)
		r.document, r.document_status = (doc.name, _(doc.status)) if doc else (None, None)
		out.append(r)
	return out


def _fill_previous(rows):
	"""SSAs made before the Previous Assignment field existed: the submitted one just before."""
	for r in rows:
		if r.previous_ssa:
			continue
		found = frappe.db.sql(
			f"""SELECT name FROM `tab{SSA}` WHERE employee = %(e)s AND docstatus = 1 AND name != %(n)s
			AND from_date < %(f)s ORDER BY from_date DESC, creation DESC LIMIT 1""",
			{"e": r.employee, "n": r.ssa, "f": r.from_date},
		)
		r.previous_ssa = found[0][0] if found else None


def _assignments(names):
	if not names:
		return {}
	rows = frappe.get_all(SSA, filters={"name": ("in", list(set(names)))}, fields=["name", "custom_salary_level", *CONTRACT_FIELDS])
	return {r.name: r for r in rows}


def _documents(ssas):
	"""Latest Labor Contract document bound to each SSA (the appendix carrying the change)."""
	if not ssas:
		return {}
	rows = frappe.get_all(
		"Labor Contract",
		filters={"salary_structure_assignment": ("in", ssas)},
		fields=["name", "status", "salary_structure_assignment"],
		order_by="start_date asc, creation asc",
	)
	return {r.salary_structure_assignment: r for r in rows}


def _same(new, old):
	return all(flt(new.get(f)) == flt(old.get(f)) for f in CONTRACT_FIELDS)


def _changes(new, old):
	parts = []
	for f in CONTRACT_FIELDS:
		delta = flt(new.get(f)) - flt(old.get(f))
		if delta:
			parts.append(f"{_(LABEL[f])} {'+' if delta > 0 else '−'}{fmt_money(abs(delta), precision=0)}")
	return "; ".join(parts)


def _levels(old, new):
	if not (old or new):
		return ""
	return f"{old or '-'} → {new or '-'}" if old != new else str(new)


# ---------------------------------------------------------------------------
def get_columns():
	def col(fieldname, label, fieldtype="Data", width=110, options=None):
		c = {"fieldname": fieldname, "label": _(label), "fieldtype": fieldtype, "width": width}
		if options:
			c["options"] = options
		return c

	return [
		col("employee", "Employee", "Link", 105, "Employee"),
		col("employee_name", "Employee Name", width=170),
		col("section", "Section", "Link", 100, "Section"),
		col("group", "Group", "Link", 100, "Group"),
		col("grade", "Grade", width=90),
		col("designation", "Designation", "Link", 140, "Designation"),
		col("from_date", "Effective Date", "Date", 100),
		col("ssa", "Salary Structure Assignment", "Link", 150, SSA),
		col("previous_ssa", "Previous Assignment", "Link", 150, SSA),
		col("old_gross", "Old Gross", "Currency", 110),
		col("new_gross", "New Gross", "Currency", 110),
		col("difference", "Difference", "Currency", 110),
		col("percent", "Change %", "Percent", 80),
		col("changes", "Changed Amounts", width=280),
		col("levels", "Salary Level", width=80),
		col("reason", "Salary Change Reason", width=180),
		col("proposed_by", "Proposed By", "Link", 140, "User"),
		col("approved_by", "Approved By", "Link", 140, "User"),
		col("source", "Source", width=100),
		col("source_name", "Source Document", "Dynamic Link", 150, "source_doctype"),
		{**col("source_doctype", "Source Document Type"), "hidden": 1},
		col("document", "Labor Contract", "Link", 150, "Labor Contract"),
		col("document_status", "Document Status", width=90),
	]


def get_summary(data):
	changed = [r for r in data if r.difference is not None]
	total = sum(r.difference for r in changed)
	percents = [r.percent for r in changed if r.percent is not None]
	without_paper = sum(1 for r in changed if not r.document)
	return [
		{"value": len(changed), "label": _("Salary Changes"), "datatype": "Int", "indicator": "Blue"},
		{"value": total, "label": _("Total Difference / Month"), "datatype": "Currency", "indicator": "Green" if total >= 0 else "Red"},
		{"value": (sum(percents) / len(percents)) if percents else 0, "label": _("Average Change %"), "datatype": "Percent", "indicator": "Blue"},
		{"value": without_paper, "label": _("Without Labor Contract Document"), "datatype": "Int", "indicator": "Red" if without_paper else "Green"},
	]


def get_chart(data):
	by_section = {}
	for r in data:
		if r.difference is not None:
			key = r.section or _("Not Set")
			by_section[key] = by_section.get(key, 0) + r.difference
	if not by_section:
		return None
	labels = sorted(by_section, key=lambda k: -by_section[k])
	return {
		"data": {"labels": labels, "datasets": [{"name": _("Difference / Month"), "values": [by_section[k] for k in labels]}]},
		"type": "bar",
		"fieldtype": "Currency",
	}
