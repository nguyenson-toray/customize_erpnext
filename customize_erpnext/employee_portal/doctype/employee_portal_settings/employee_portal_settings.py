# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from customize_erpnext.employee_portal.utils import (
	CHAT_MESSAGE_MAX,
	CHAT_PLACEHOLDERS,
	HISTORY_MONTHS_MAX,
	HOME_NOTICE_MAX,
	OA_INTRO_MAX,
	PAYSLIP_RESPONSE_DAYS_MAX,
	PAYSLIP_RESPONSE_TEXTS,
	clean_id_by_oa,
	unknown_chat_placeholders,
)


class EmployeePortalSettings(Document):
	def validate(self):
		if self.min_client_version and not re.match(r"^\d+\.\d+\.\d+$", self.min_client_version.strip()):
			frappe.throw(_("Minimum Mini App Version must look like 1.0.0"))
		if self.expected_pay_day and not 1 <= self.expected_pay_day <= 31:
			frappe.throw(_("Pay Day of Month must be between 1 and 31"))
		if (self.get("resigned_monthly_from_day") or 0) and not 1 <= self.resigned_monthly_from_day <= 25:
			# The period ends on the 25th: a later day would never match anyone.
			frappe.throw(_("{0} must be between 1 and 25 (0 = off)").format(self.meta.get_label("resigned_monthly_from_day")))
		for field in ("read_only_days", "session_days", "max_files", "max_file_size_mb"):
			if (self.get(field) or 0) < 0:
				frappe.throw(_("{0} cannot be negative").format(self.meta.get_label(field)))
		if not (self.session_days or 0) >= 1:
			# 0 would end every new session the moment it is created.
			frappe.throw(_("{0} must be at least 1").format(self.meta.get_label("session_days")))
		self.clear_dependent_features()
		self.cb_chat_id_by_oa = clean_id_by_oa(self.cb_chat_id_by_oa)
		self.validate_chat_message()
		if not 0 <= cint(self.get("force_follow_delay")) <= 300:
			frappe.throw(_("{0} must be between 0 and 300").format(self.meta.get_label("force_follow_delay")))
		if not 0 <= cint(self.get("history_months")) <= HISTORY_MONTHS_MAX:
			frappe.throw(
				_("{0} must be between 0 and {1}").format(self.meta.get_label("history_months"), HISTORY_MONTHS_MAX)
			)
		if len((self.get("oa_intro") or "").strip()) > OA_INTRO_MAX:
			frappe.throw(_("{0} can hold at most {1} characters").format(self.meta.get_label("oa_intro"), OA_INTRO_MAX))
		if len((self.get("home_notice") or "").strip()) > HOME_NOTICE_MAX:
			frappe.throw(_("{0} can hold at most {1} characters").format(self.meta.get_label("home_notice"), HOME_NOTICE_MAX))
		self.validate_payslip_response()

	def validate_payslip_response(self):
		if not 0 <= cint(self.get("payslip_response_days")) <= PAYSLIP_RESPONSE_DAYS_MAX:
			frappe.throw(
				_("{0} must be between 0 and {1}").format(self.meta.get_label("payslip_response_days"), PAYSLIP_RESPONSE_DAYS_MAX)
			)
		for field, (limit, _default) in PAYSLIP_RESPONSE_TEXTS.items():
			text = (self.get(field) or "").strip()
			if len(text) > limit:
				frappe.throw(_("{0} can hold at most {1} characters").format(self.meta.get_label(field), limit))
		unknown = unknown_chat_placeholders(self.get("payslip_question_message"))
		if unknown:
			frappe.throw(
				_("{0}: unknown {1}. Only {2} can be used.").format(
					self.meta.get_label("payslip_question_message"), ", ".join(unknown), ", ".join(CHAT_PLACEHOLDERS)
				)
			)

	def validate_chat_message(self):
		message = (self.get("cb_chat_message") or "").strip()
		if len(message) > CHAT_MESSAGE_MAX:
			frappe.throw(_("{0} can hold at most {1} characters").format(self.meta.get_label("cb_chat_message"), CHAT_MESSAGE_MAX))
		unknown = unknown_chat_placeholders(message)
		if unknown:
			frappe.throw(
				_("{0}: unknown {1}. Only {2} can be used.").format(
					self.meta.get_label("cb_chat_message"), ", ".join(unknown), ", ".join(CHAT_PLACEHOLDERS)
				)
			)

	# feature -> features that only exist inside its screens
	FEATURE_DEPENDENTS = {
		"feature_attendance": ("feature_overtime", "feature_explanation_create"),
		"feature_leave_view": ("feature_leave_create",),
		"feature_payslip": ("feature_payslip_response",),
	}

	def clear_dependent_features(self):
		"""The form hides a dependent checkbox when its parent is off, but the value would
		stay 1 and the API (`features`) would still report it on."""
		for parent, dependents in self.FEATURE_DEPENDENTS.items():
			if not self.get(parent):
				for field in dependents:
					self.set(field, 0)
