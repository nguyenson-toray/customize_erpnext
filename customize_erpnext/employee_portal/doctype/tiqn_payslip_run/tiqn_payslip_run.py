# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from customize_erpnext.employee_portal import payslip_structure as pss

RUN_ID_RE = re.compile(r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")
TITLE_MAX = 140
NOTE_MAX = 1000


class TIQNPayslipRun(Document):
	"""A payment outside the monthly payroll (16/12/2026, plan payslip_pay_runs.md): Tet
	bonus, a second Tet payment... One TIQN Payslip per employee (`pay_run` = this,
	named PS-{run}-{employee}), uploaded / published / confirmed like the monthly ones
	but with the lines of its own Pay Run structure.

	Not tied to a pay period (user 16/12): `period` = the month of the pay date, kept
	only so the payslip sorts among the monthly ones and History (Months) applies to it.
	The run id is never a period ("TET-2027-1" has letters), so a value is either."""

	def autoname(self):
		# Named before validate runs: upper-case here so "tet-2027-1" becomes TET-2027-1.
		self.run_id = (self.run_id or "").strip().upper()
		self.name = self.run_id

	def validate(self):
		self.run_id = (self.run_id or "").strip().upper()
		if not RUN_ID_RE.match(self.run_id) or len(self.run_id) > 20 or not re.search(r"[A-Z]", self.run_id):
			frappe.throw(_("Pay Run ID: capital letters, digits and \"-\" only, at least one letter, at most 20 characters (e.g. TET-2027-1)."))
		for field in ("title_vi", "title_en"):
			self.set(field, " ".join((self.get(field) or "").split()))
			if len(self.get(field)) > TITLE_MAX:
				frappe.throw(_("{0} is longer than {1} characters.").format(_(self.meta.get_label(field)), TITLE_MAX))
		self.note = (self.note or "").strip() or None
		if self.note and len(self.note) > NOTE_MAX:
			frappe.throw(_("Note is longer than {0} characters.").format(NOTE_MAX))
		self.period = getdate(self.pay_date).strftime("%Y-%m")
		if frappe.db.get_value(pss.STRUCTURE_DT, self.structure, "usage") != pss.USAGE_PAY_RUN:
			frappe.throw(_("Pick a Payslip Structure with Usage = Pay Run."))
		self.block_locked_changes()

	def block_locked_changes(self):
		"""The payslips copied the structure's lines and the pay date when they were uploaded."""
		if self.is_new() or not (self.has_value_changed("structure") or self.has_value_changed("pay_date")):
			return
		if frappe.db.exists(pss.PAYSLIP_DT, {"pay_run": self.name}):
			frappe.throw(
				_("This pay run already has payslips: Payslip Structure and Pay Date can no longer change. Withdraw and delete them first (Payslip Upload page).")
			)
