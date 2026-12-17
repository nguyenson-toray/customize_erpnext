# -*- coding: utf-8 -*-
# Audit trail of /door_control: one row per open / close command, written by
# customize_erpnext.network.door.control only. ZKTeco devices do not log a
# software unlock, so without this nobody could tell who opened a door.

import frappe
from frappe.model.document import Document
from frappe.query_builder import Interval
from frappe.query_builder.functions import Now


class DoorControlAction(Document):
	@staticmethod
	def clear_old_logs(days=365):
		"""Log Settings (daily job) deletes commands older than `days`; registered through
		hooks.default_log_clearing_doctypes."""
		table = frappe.qb.DocType("Door Control Action")
		frappe.db.delete(table, filters=(table.timestamp < (Now() - Interval(days=days))))
