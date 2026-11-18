# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

from datetime import timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate


class TIQNFixedTripSchedule(Document):
	def validate(self):
		if self.from_location and self.to_location and self.from_location == self.to_location:
			frappe.throw(_("From Location and To Location must be different"))
		self.validate_week_rotation()

	def validate_week_rotation(self):
		self.repeat_every_weeks = max(cint(self.repeat_every_weeks), 1)
		if self.repeat_every_weeks == 1:
			return
		if not self.rotation_start_date:
			frappe.throw(
				_("Rotation Start Week is required when the schedule repeats every {0} weeks").format(
					self.repeat_every_weeks
				)
			)
		self.rotation_start_date = week_monday(self.rotation_start_date)


def week_monday(value):
	day = getdate(value)
	return day - timedelta(days=day.weekday())


def is_due_week(schedule, on_date):
	"""True when `on_date` falls in a week this schedule runs (week rotation, 18/11/2026).

	Bus 1 and Bus 2 take turns on the Tịnh Khê run: two schedules, Repeat Every = 2,
	start weeks one week apart.

	🔴 Weeks are counted in real days from the start week's Monday, never by ISO week
	number: 2026 has 53 ISO weeks, so week 53 and week 1/2027 are both odd and an
	odd/even rule would hand the same bus two weeks in a row, swapping every turn after.

	Accepts a document or a get_all() row. Python's floor division keeps dates before
	the start week correct too.
	"""
	every = cint(schedule.get("repeat_every_weeks"))
	start = schedule.get("rotation_start_date")
	if every <= 1 or not start:
		return True
	weeks = (week_monday(on_date) - week_monday(start)).days // 7
	return weeks % every == 0
