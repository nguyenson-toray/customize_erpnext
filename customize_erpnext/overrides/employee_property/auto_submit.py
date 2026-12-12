# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt
"""Auto Submit on Effective Date (user 12/12/2026).

HRMS only lets an Employee Promotion / Transfer be submitted on or after its date
(ENFORCE_EFFECTIVE_DATE_NOT_FUTURE in work_history.py: submitting earlier would change the
Employee master at once). HR prepares the draft ahead (SSA, appendix, signing) and ticks
`custom_auto_submit_on_effective_date`; the daily job submits it on that day. A draft that
fails stays a draft, gets a comment and is listed in the Monday Labor Contract email until
HR fixes and submits it (the job retries every night).
"""

import frappe
from frappe import _
from frappe.utils import cstr, strip_html, today

AUTO_SUBMIT_FIELD = "custom_auto_submit_on_effective_date"
DATE_FIELD = {"Employee Promotion": "promotion_date", "Employee Transfer": "transfer_date"}


def due_drafts():
	"""[(doctype, row)] drafts with Auto Submit ticked whose date has come."""
	out = []
	for doctype, date_field in DATE_FIELD.items():
		for row in frappe.get_all(
			doctype,
			filters={"docstatus": 0, AUTO_SUBMIT_FIELD: 1, date_field: ("<=", today())},
			fields=["name", "employee", "employee_name", f"{date_field} as effective_date"],
			order_by=f"{date_field} asc, creation asc",
		):
			out.append((doctype, row))
	return out


def submit_due_property_updates():
	"""Scheduler (daily 00:20, after Left marking 00:00 and maternity 00:10)."""
	for doctype, row in due_drafts():
		frappe.db.savepoint("tiqn_auto_submit")
		try:
			doc = frappe.get_doc(doctype, row.name)
			doc.flags.auto_submit = True
			doc.submit()
			doc.add_comment("Info", _("Submitted automatically on the effective date."))
			frappe.db.commit()
		except Exception as e:
			# only this document's changes are undone
			frappe.db.rollback(save_point="tiqn_auto_submit")
			frappe.clear_messages()
			message = strip_html(cstr(e)) or e.__class__.__name__
			_comment_failure(doctype, row.name, message)
			frappe.db.commit()


def _comment_failure(doctype, name, message):
	text = _("Auto submit failed: {0}").format(message)
	# one comment per distinct reason: the job retries every night
	if not frappe.db.exists(
		"Comment",
		{"reference_doctype": doctype, "reference_name": name, "comment_type": "Info", "content": text},
	):
		frappe.get_doc(doctype, name).add_comment("Info", text)


def last_failure(doctype, name):
	content = frappe.db.get_value(
		"Comment",
		{"reference_doctype": doctype, "reference_name": name, "comment_type": "Info",
		 "content": ("like", _("Auto submit failed: {0}").format("%"))},
		"content",
		order_by="creation desc",
	)
	prefix = _("Auto submit failed: {0}").format("")
	text = strip_html(cstr(content))
	return text[len(prefix):] if text.startswith(prefix) else text
