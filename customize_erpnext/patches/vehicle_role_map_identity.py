"""post_model_sync, 17/11/2026: TIQN Zalo Role Map gets employee matching by phone + the new
Vehicle Management Settings. Idempotent.

1. Settings: Reviewer Phones = the 3 Zalo review-team numbers when empty; Message When
   Blocked = default when empty. Blocking stays OFF (ticked by hand after the smoke test).
2. Rows that already have an Employee (picked by hand before employee_source existed)
   -> employee_source = Manual, so a phone never replaces them.
3. Every row: match the phone, fill employee_status / access.
"""

import frappe

from customize_erpnext.vehicle_management import zalo_identity

REVIEWER_PHONES = "0831111111\n0768068594\n0768068930"


def execute():
	frappe.reload_doc("vehicle_management", "doctype", "vehicle_management_settings")
	frappe.reload_doc("vehicle_management", "doctype", "tiqn_zalo_role_map")

	values = {}
	if not frappe.db.get_single_value(zalo_identity.SETTINGS, "reviewer_phones"):
		values["reviewer_phones"] = REVIEWER_PHONES
	if not frappe.db.get_single_value(zalo_identity.SETTINGS, "blocked_message"):
		values["blocked_message"] = zalo_identity.DEFAULT_BLOCKED_MESSAGE
	for field, value in values.items():
		frappe.db.set_single_value(zalo_identity.SETTINGS, field, value)
	frappe.clear_document_cache(zalo_identity.SETTINGS, zalo_identity.SETTINGS)

	frappe.db.sql(
		"""UPDATE `tabTIQN Zalo Role Map` SET employee_source = 'Manual'
		WHERE IFNULL(employee, '') != '' AND IFNULL(employee_source, '') = ''"""
	)
	zalo_identity.apply_changes(zalo_identity.refresh_rows(rematch=True))
