# -*- coding: utf-8 -*-
# State change of an ESP32 door sensor, written by customize_erpnext.network.door.sensor.report only.

import frappe
from frappe.model.document import Document
from frappe.query_builder import Interval
from frappe.query_builder.functions import Now


class DoorSensorEvent(Document):
	@staticmethod
	def clear_old_logs(days=60):
		"""Log Settings (daily job) deletes events older than `days`; registered through
		hooks.default_log_clearing_doctypes. A busy door writes ~2,000 rows a day."""
		table = frappe.qb.DocType("Door Sensor Event")
		frappe.db.delete(table, filters=(table.creation < (Now() - Interval(days=days))))
