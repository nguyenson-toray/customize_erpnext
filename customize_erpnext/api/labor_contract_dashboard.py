# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Dashboard "Labor Contract" (plan .claude/plans/contract_salary_reports.md, P3, user 14/12/2026).

Number cards + charts, no amounts (HR User sees them). The numbers come from the same queries as
the Monday email (labor_contract_settings) and the Contract Compliance Check report, so the three
never disagree.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, get_first_day, get_last_day, getdate

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import business_today, excluded_employees

DASHBOARD_ROLES = ("HR Manager", "HR User", "CnB", "System Manager")


def _check():
	frappe.only_for(DASHBOARD_ROLES)


def _today():
	return getdate(business_today())


# ---------------------------------------------------------------------------
# Number cards
# ---------------------------------------------------------------------------
def expiring_without_next():
	"""Contracts ending within the reminder days whose next contract is not signed yet."""
	from customize_erpnext.customize_erpnext.doctype.labor_contract_settings.labor_contract_settings import _expiring

	days = cint(frappe.db.get_single_value("Labor Contract Settings", "expiry_reminder_days")) or 7
	today = _today()
	return sum(
		1 for r in _expiring(today, add_days(today, days))
		if not (r.next_document and r.next_document.split("|", 1)[1] == "Signed")
	)


def unsigned_documents():
	from customize_erpnext.customize_erpnext.doctype.labor_contract_settings.labor_contract_settings import _unsigned

	return len(_unsigned())


def overdue_30():
	from customize_erpnext.customize_erpnext.report.contract_compliance_check.contract_compliance_check import get_issues

	return len(get_issues(_today(), ["OVERDUE_30"]))


def compliance_issues():
	from customize_erpnext.customize_erpnext.report.contract_compliance_check.contract_compliance_check import count_issues

	return count_issues(_today())


def draft_ssa():
	return frappe.db.sql(
		"""
		SELECT COUNT(*) FROM `tabSalary Structure Assignment` s
		INNER JOIN `tabEmployee` e ON e.name = s.employee AND e.status != 'Left'
		WHERE s.docstatus = 0 AND e.name NOT IN %(excluded)s
		""",
		{"excluded": excluded_employees()},
	)[0][0]


CARD_METRICS = {
	"expiring": expiring_without_next,
	"unsigned": unsigned_documents,
	"overdue_30": overdue_30,
	"compliance_high": compliance_issues,
	"draft_ssa": draft_ssa,
}


@frappe.whitelist()
def card(filters=None):
	_check()
	filters = frappe.parse_json(filters) if filters else {}
	metric = (filters or {}).get("metric")
	if metric not in CARD_METRICS:
		frappe.throw(_("Unknown metric {0}").format(metric))
	return {"value": CARD_METRICS[metric](), "fieldtype": "Int"}


# ---------------------------------------------------------------------------
# Charts (Dashboard Chart Source "Labor Contract Stats", filters_json {"chart": ...})
# ---------------------------------------------------------------------------
def contract_types():
	"""Contract in force today of every working employee, by type (+ none)."""
	today = _today()
	rows = frappe.db.sql(
		"""
		SELECT IFNULL((SELECT lc.contract_type FROM `tabLabor Contract` lc
			WHERE lc.employee = e.name AND lc.document_type = 'Contract'
			  AND lc.start_date <= %(d)s AND (lc.end_date IS NULL OR lc.end_date >= %(d)s)
			ORDER BY lc.start_date DESC, lc.creation DESC LIMIT 1), '') AS contract_type,
			COUNT(*) AS n
		FROM `tabEmployee` e
		WHERE e.status != 'Left' AND e.date_of_joining <= %(d)s
		  AND (e.relieving_date IS NULL OR e.relieving_date > %(d)s)
		  AND e.name NOT IN %(excluded)s
		GROUP BY 1 ORDER BY 2 DESC
		""",
		{"d": today, "excluded": excluded_employees()},
		as_dict=True,
	)
	return {
		"labels": [_(r.contract_type) if r.contract_type else _("No contract") for r in rows],
		"datasets": [{"name": _("Employees"), "values": [r.n for r in rows]}],
	}


def expiring_by_month(months=12):
	"""Contracts ending per month over the next 12 months (employees still working then)."""
	start = get_first_day(_today())
	end = get_last_day(add_months(start, months - 1))
	rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(lc.end_date, '%%Y-%%m') AS ym, COUNT(*) AS n
		FROM `tabLabor Contract` lc
		INNER JOIN `tabEmployee` e ON e.name = lc.employee AND e.status != 'Left'
		WHERE lc.document_type = 'Contract' AND lc.end_date BETWEEN %(s)s AND %(e)s
		  AND (e.relieving_date IS NULL OR e.relieving_date > DATE_ADD(lc.end_date, INTERVAL 1 DAY))
		  AND e.name NOT IN %(excluded)s
		GROUP BY ym
		""",
		{"s": start, "e": end, "excluded": excluded_employees()},
		as_dict=True,
	)
	counts = {r.ym: r.n for r in rows}
	keys = [add_months(start, i).strftime("%Y-%m") for i in range(months)]
	return {
		"labels": [f"{k[5:]}/{k[:4]}" for k in keys],
		"datasets": [{"name": _("Contracts Ending"), "values": [counts.get(k, 0) for k in keys]}],
	}


def signed_by_month(months=12):
	"""Documents signed per month over the last 12 months (opening contracts left out: they
	were signed on paper before the system)."""
	end = get_last_day(_today())
	start = get_first_day(add_months(end, -(months - 1)))
	rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(signed_on, '%%Y-%%m') AS ym, document_type, COUNT(*) AS n
		FROM `tabLabor Contract`
		WHERE status = 'Signed' AND IFNULL(is_opening, 0) = 0 AND signed_on BETWEEN %(s)s AND %(e)s
		GROUP BY ym, document_type
		""",
		{"s": start, "e": end},
		as_dict=True,
	)
	counts = {(r.ym, r.document_type): r.n for r in rows}
	keys = [add_months(start, i).strftime("%Y-%m") for i in range(months)]
	return {
		"labels": [f"{k[5:]}/{k[:4]}" for k in keys],
		"datasets": [
			{"name": _("Contract"), "values": [counts.get((k, "Contract"), 0) for k in keys]},
			{"name": _("Appendix"), "values": [counts.get((k, "Appendix"), 0) for k in keys]},
		],
	}


CHARTS = {
	"contract_types": contract_types,
	"expiring_by_month": expiring_by_month,
	"signed_by_month": signed_by_month,
}


def chart(filters=None):
	_check()
	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
	name = (filters or {}).get("chart")
	if name not in CHARTS:
		frappe.throw(_("Unknown chart {0}").format(name))
	return CHARTS[name]()
