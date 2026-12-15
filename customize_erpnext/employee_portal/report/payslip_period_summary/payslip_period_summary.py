# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""One pay period: how many payslips are published, how many employees opened theirs,
how many confirmed them (CORRECT + signature) or asked a question, and the main figures
per employee. Only CnB / System Manager open this report (roles in the JSON)."""

import frappe
from frappe import _
from frappe.utils import escape_html, flt

from customize_erpnext.employee_portal.utils import validate_period

# Main figures of the payslip: TIQN Payslip columns filled from the lines that carry a
# Report Column in the Payslip Structure (28/10/2026) - the same whatever the lines are.
MAIN_FIELDS = ("basic_pay", "overtime_pay", "gross_pay", "total_deductions", "net_pay")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	try:
		period = validate_period(filters.period)
	except frappe.ValidationError:
		frappe.throw(_("Period must look like YYYY-MM."))

	meta = frappe.get_meta("TIQN Payslip")
	main = [(f, _(meta.get_label(f))) for f in MAIN_FIELDS]

	conditions = {"period": period}
	if filters.status:
		conditions["status"] = filters.status
	if filters.viewed:
		conditions["first_viewed_on"] = ["is", "set" if filters.viewed == "Viewed" else "not set"]
	# Employee answer in the Mini App (1.14.0)
	if filters.confirmation == "Confirmed":
		conditions["response_status"] = "Confirmed"
	elif filters.confirmation == "Questioned":
		conditions["response_status"] = "Questioned"
	elif filters.confirmation == "Viewed - No Response":
		conditions["response_status"] = ["is", "not set"]
		conditions["first_viewed_on"] = ["is", "set"]
		conditions["status"] = ["in", ["Published"] if filters.status in (None, "", "Published") else []]
	elif filters.confirmation == "Not Viewed":
		conditions["response_status"] = ["is", "not set"]
		conditions["first_viewed_on"] = ["is", "not set"]
		conditions["status"] = ["in", ["Published"] if filters.status in (None, "", "Published") else []]
	if filters.final_settlement:
		conditions["final_settlement"] = 1 if filters.final_settlement == "Yes" else 0
	rows = frappe.get_all(
		"TIQN Payslip",
		filters=conditions,
		fields=[
			"name", "employee", "employee_name", "designation", "department", "section", "group", "status",
			"final_settlement", "period_from", "period_to", "pay_date", "published_on", "first_viewed_on",
			"response_status", "confirmed_on", "questioned_on", "question_count", "employee_signature",
		]
		+ [f for f, _l in main],
		order_by="employee",
	)
	for no, r in enumerate(rows, start=1):
		r.no = no
		# "Viewed - No Response" / "Not Viewed" only for what the employee can see now (Published);
		# a Withdrawn / Draft payslip keeps only an answer it already had.
		r.response_code = r.response_status or (
			("Viewed - No Response" if r.first_viewed_on else "Not Viewed") if r.status == "Published" else ""
		)
		r.response_status = _(r.response_code) if r.response_code else ""
		# Private file: opens for whoever may read the payslip (CnB / System Manager)
		r.signature = (
			f'<a href="{escape_html(r.employee_signature)}" target="_blank" rel="noopener">{escape_html(_("View"))}</a>'
			if r.employee_signature and r.response_code == "Confirmed"
			else ""
		)

	columns = [
		{"fieldname": "no", "label": _("No."), "fieldtype": "Int", "width": 55},
		{"fieldname": "name", "label": _("Payslip"), "fieldtype": "Link", "options": "TIQN Payslip", "width": 150},
		{"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 105},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "designation", "label": _("Designation"), "fieldtype": "Data", "width": 140},
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Data", "width": 120},
		{"fieldname": "section", "label": _("Section"), "fieldtype": "Data", "width": 100},
		{"fieldname": "group", "label": _("Group"), "fieldtype": "Data", "width": 100},
		# Employee answer right after the employee (user 14/12/2026), money columns after it
		{"fieldname": "response_status", "label": _("Employee Response"), "fieldtype": "Data", "width": 150},
		{"fieldname": "first_viewed_on", "label": _("First Viewed On"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "confirmed_on", "label": _("Confirmed On"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "signature", "label": _("Signature"), "fieldtype": "HTML", "width": 80},
		{"fieldname": "questioned_on", "label": _("Last Question On"), "fieldtype": "Datetime", "width": 150},
		{"fieldname": "question_count", "label": _("Questions"), "fieldtype": "Int", "width": 80},
		{"fieldname": "response_code", "label": _("Response Code"), "fieldtype": "Data", "hidden": 1},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "final_settlement", "label": _("Final Settlement"), "fieldtype": "Check", "width": 80},
		{"fieldname": "period_from", "label": _("Period From"), "fieldtype": "Date", "width": 95},
		{"fieldname": "period_to", "label": _("Period To"), "fieldtype": "Date", "width": 95},
		{"fieldname": "pay_date", "label": _("Pay Date"), "fieldtype": "Date", "width": 95},
	]
	columns += [
		{"fieldname": f, "label": label, "fieldtype": "Float", "precision": 0, "width": 130}
		for f, label in main
	]
	columns += [
		{"fieldname": "published_on", "label": _("Published On"), "fieldtype": "Datetime", "width": 150},
	]
	published = [r for r in rows if r.status == "Published"]
	viewed = sum(1 for r in published if r.first_viewed_on)
	summary = [
		{"label": _("Published"), "value": len(published), "indicator": "green"},
		{"label": _("Viewed"), "value": viewed, "indicator": "blue"},
		{"label": _("Not Viewed"), "value": len(published) - viewed, "indicator": "orange"},
		{
			"label": _("% Viewed"),
			"value": f"{round(100 * viewed / len(published))}%" if published else "-",
			"indicator": "blue",
		},
		{"label": _("Confirmed"), "value": sum(1 for r in published if r.response_code == "Confirmed"), "indicator": "green"},
		{"label": _("Questioned"), "value": sum(1 for r in published if r.response_code == "Questioned"), "indicator": "red"},
		{
			"label": _("Viewed - No Response"),
			"value": sum(1 for r in published if r.response_code == "Viewed - No Response"),
			"indicator": "orange",
		},
		{"label": _("Draft"), "value": sum(1 for r in rows if r.status == "Draft"), "indicator": "gray"},
		{"label": _("Final Settlement"), "value": sum(1 for r in rows if r.final_settlement), "indicator": "gray"},
		{
			"label": _("Total Net Pay"),
			"value": sum(flt(r.net_pay) for r in rows),
			"datatype": "Int",
			"indicator": "green",
		},
	]
	return columns, rows, None, None, summary
