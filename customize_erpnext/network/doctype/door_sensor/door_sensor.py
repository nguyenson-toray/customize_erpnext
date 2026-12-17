# -*- coding: utf-8 -*-
# Door watched by an ESP32 board + magnetic sensor (open / closed, no lock).
# The status fields are written by customize_erpnext.network.door.sensor.report
# with db.set_value(update_modified=False): a heartbeat every minute must not
# create a Version or touch `modified` (track_changes is off on purpose).

import frappe
from frappe import _
from frappe.model.document import Document


class DoorSensor(Document):
	def validate(self):
		from customize_erpnext.network.biometric.machines import get_machines
		from customize_erpnext.network.door.sensor import SENSOR_ID_RE

		self.sensor_id = (self.sensor_id or "").strip()
		if not SENSOR_ID_RE.match(self.sensor_id):
			frappe.throw(_("Sensor ID may only contain letters, digits, '.', '_' and '-' (at most 32)"))
		# /door_control and the alert state key doors by name: a sensor must never
		# take the name of a door controller
		taken = {m["device_name"].strip().lower() for m in get_machines(include_door=True)}
		if self.sensor_id.lower() in taken:
			frappe.throw(_("{0} is already the Device Name of a machine in Attendance Machine Setting").format(self.sensor_id))
		if not self.last_state:
			self.last_state = "unknown"
		self._validate_pirs()

	def _validate_pirs(self):
		from customize_erpnext.network.door.sensor import PIR_GPIO

		if len(self.pirs) > len(PIR_GPIO):
			frappe.throw(_("A board has at most {0} PIR inputs").format(len(PIR_GPIO)))
		seen = set()
		for row in self.pirs:
			slot = int(row.slot or 0)
			if slot not in PIR_GPIO:
				frappe.throw(_("Row {0}: PIR slot must be 1, 2 or 3").format(row.idx))
			if slot in seen:
				frappe.throw(_("Row {0}: PIR slot {1} is used twice").format(row.idx, slot))
			seen.add(slot)
			row.gpio = PIR_GPIO[slot]
			row.location = (row.location or "").strip()
