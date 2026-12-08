# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Salary Scale (bảng bậc lương) - plan .claude/plans/salary_grade_scale.md.

One record = one version of HR's salary scale ("BẢNG QUY ĐỊNH BẬC LƯƠNG VÀ PHỤ CẤP"):
a company-wide ladder of levels, each setting Basic Salary, Technical Allowance,
Commuting Allowance and Attendance Incentive. A Salary Structure Assignment that picks a
level copies these amounts (overrides/payroll/contract_salary.py); the scale in force is
the latest one with Valid From <= the assignment's From Date. Editing a scale never
changes an assignment's amounts, only its "On Salary Scale" flag.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from customize_erpnext.overrides.payroll.contract_salary import SCALE_FIELDS, refresh_scale_flags


class SalaryScale(Document):
	def validate(self):
		seen = set()
		for row in self.levels:
			level = cint(row.level)
			if level < 1:
				frappe.throw(_("Row {0}: Level must be 1 or more.").format(row.idx))
			if level in seen:
				frappe.throw(_("Level {0} appears twice.").format(level))
			seen.add(level)
			for column, _field, label in SCALE_FIELDS:
				if flt(row.get(column)) < 0:
					frappe.throw(_("Level {0}: {1} cannot be negative.").format(level, _(label)))
			row.total = flt(sum(flt(row.get(column)) for column, _f, _l in SCALE_FIELDS))
		self.levels.sort(key=lambda r: cint(r.level))
		for i, row in enumerate(self.levels, start=1):
			row.idx = i

	def on_update(self):
		refresh_scale_flags(self.name)
