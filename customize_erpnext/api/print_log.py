"""Print / PDF clicks on the Print page -> Info comment in the document's Activity
(user 09/12/2026). Called by public/js/print_activity_log.js (page_js of "print")."""

import frappe
from frappe import _
from frappe.utils import add_to_date, now_datetime

# Keep in step with DOCTYPES in public/js/print_activity_log.js
PRINT_LOG_DOCTYPES = ("Overtime Registration",)

# Same user + same text within this many seconds = one click (double click, Print then Ctrl+P)
DEDUPE_SECONDS = 10


@frappe.whitelist(methods=["POST"])
def log_print(doctype, name, print_format=None, action="Print"):
	if doctype not in PRINT_LOG_DOCTYPES:
		return
	doc = frappe.get_doc(doctype, name)
	if not (doc.has_permission("print") or doc.has_permission("read")):
		return
	fmt = print_format or "Standard"
	if action == "PDF":
		content = _("Downloaded PDF ({0})").format(fmt)
	else:
		content = _("Printed ({0})").format(fmt)

	if frappe.db.exists("Comment", {
		"reference_doctype": doctype,
		"reference_name": name,
		"comment_type": "Info",
		"owner": frappe.session.user,
		"content": content,
		"creation": [">", add_to_date(now_datetime(), seconds=-DEDUPE_SECONDS)],
	}):
		return
	doc.add_comment("Info", content)
