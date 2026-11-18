# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from customize_erpnext.employee_portal.utils import local_phone
from customize_erpnext.vehicle_management import zalo_identity


class VehicleManagementSettings(Document):
	"""Settings of the vehicle Mini App: who is blocked, reviewer phones, legal pages.

	The Zalo secret key stays in site_config.json on purpose - anything here can be read by
	every Desk user with access to this form.
	"""

	def validate(self):
		phones = []
		for raw in zalo_identity.split_phones(self.reviewer_phones):
			phone = local_phone(raw)
			if not phone:
				frappe.throw(_("Reviewer phone {0} is not a valid mobile number.").format(raw))
			if phone not in phones:
				phones.append(phone)
		self.reviewer_phones = "\n".join(phones)

	def on_update(self):
		# The list columns `access` / `employee_status` follow the new rules at once; the block
		# itself is decided live and needs nothing.
		frappe.clear_document_cache(self.doctype, self.name)
		zalo_identity.apply_changes(zalo_identity.refresh_rows(rematch=False))
