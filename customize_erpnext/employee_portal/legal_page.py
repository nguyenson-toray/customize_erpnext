# Shared renderer of the public pages /portal-policy, /portal-terms (Employee Portal) and
# /vehicle-policy, /vehicle-terms (Vehicle Management Settings, 17/11/2026) in www/.
import frappe
from frappe.utils import format_date
from frappe.utils.html_utils import sanitize_html


def build_context(context, fieldname, title, doctype="Employee Portal Settings"):
	frappe.local.lang = "vi"
	s = frappe.get_cached_doc(doctype)
	context.no_cache = 1
	context.page_title = frappe._(title)
	# Vehicle Management Settings has no company_display_name: borrow the portal's Vietnamese
	# name before falling back to the (English) default company.
	context.company = (
		s.get("company_display_name")
		or frappe.db.get_single_value("Employee Portal Settings", "company_display_name")
		or frappe.defaults.get_global_default("company")
	)
	context.version = format_date(s.legal_version) if s.legal_version else None
	context.content = sanitize_html(s.get(fieldname) or "")
