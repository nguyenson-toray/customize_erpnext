# -*- coding: utf-8 -*-
# One PIR motion detector wired to an ESP32 door sensor board. Child of Door Sensor.
# Slot 1/2/3 = fixed GPIO of the standard board pin map (sensor.PIR_GPIO); the board
# reads only enabled slots. last_state / last_motion are written by sensor.report.

from frappe.model.document import Document


class DoorSensorPIR(Document):
	pass
