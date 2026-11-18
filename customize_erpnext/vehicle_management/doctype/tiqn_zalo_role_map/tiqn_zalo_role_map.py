# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from customize_erpnext.vehicle_management import zalo_identity


# Zalo IDs seen on this site are 19 digits. The floor is set well below that so a
# genuine ID is never refused; it exists only to catch "34"-style placeholders.
MIN_ID_BY_OA_DIGITS = 10


class TIQNZaloRoleMap(Document):
	"""Một tài khoản Zalo = một bản ghi. Đây là bảng DANH TÍNH duy nhất của module.

	DocType `TIQN Driver` cũ đã bỏ (23/09/2026): tài xế giờ chính là một tài khoản Zalo
	được quản lý nâng vai trò và gán xe. Trước đây một người có HAI bản ghi - một Driver
	và một Role Map - và chúng lệch nhau được. Đã lệch thật: ba tài khoản Zalo khác nhau
	cùng trỏ `driver_ref` về một tài xế.

	Mọi người vào app lần đầu là `requester`; quản lý nâng lên `driver` hoặc `dispatcher`.
	"""

	def validate(self):
		self.zalo_user_id = (self.zalo_user_id or "").strip()
		if not self.zalo_user_id:
			frappe.throw(_("Zalo User ID is required"))

		if not self.role:
			self.role = "requester"

		if self.role == "driver" and not self.vehicle:
			frappe.throw(_("Vehicle is required when role is driver"))

		if self.role != "driver":
			# Xe và cờ tổ trưởng chỉ có nghĩa với tài xế. Để sót lại thì bộ lọc
			# "tài xế của xe X" sẽ nhặt phải một requester.
			self.vehicle = None
			self.is_leader = 0

		if self.role != "dispatcher":
			self.is_primary_dispatcher = 0

		self.validate_id_by_oa()
		self.set_phone_and_employee()

	def on_update(self):
		self.keep_one_primary_dispatcher()

	def keep_one_primary_dispatcher(self):
		"""Exactly one row answers "Chat với điều hành" (user, 18/11/2026: option 2 - one primary
		dispatcher, not a list). Ticking this row unticks the previous one."""
		if not self.is_primary_dispatcher:
			return
		others = frappe.get_all(
			"TIQN Zalo Role Map",
			{"is_primary_dispatcher": 1, "name": ["!=", self.name]},
			pluck="name",
		)
		for name in others:
			frappe.db.set_value("TIQN Zalo Role Map", name, "is_primary_dispatcher", 0, update_modified=False)
		if others:
			frappe.msgprint(
				_("Primary Dispatcher moved from {0} to this account.").format(", ".join(others)), alert=True
			)
		if not self.id_by_oa:
			frappe.msgprint(
				_("This Primary Dispatcher has no ID By OA yet, so the Mini App cannot open a chat with them."),
				indicator="orange",
				alert=True,
			)

	def set_phone_and_employee(self):
		"""Phone typed on the form / sent by REST, and the employee matched from it.

		The API paths (decode_phone_token, sync_zalo_profile) write with db.set_value through
		`zalo_identity` and never come here. Here:
		- phone -> "+84-xxxxxxxxx" (what decode_phone_token stores and the Phone fieldtype
		  accepts), phone_source = Manual;
		- Employee picked by hand -> employee_source = Manual (never replaced by a phone);
		  Employee cleared -> matched from the phone again;
		- a phone that matches no employee is allowed (an outside driver), with a warning.
		"""
		if self.phone:
			phone = zalo_identity.plus84(self.phone)
			if not phone:
				frappe.throw(_("Phone {0} is not a valid mobile number.").format(self.phone))
			self.phone = phone
		phone_changed = self.is_new() or self.has_value_changed("phone")
		if phone_changed:
			self.phone_source = "Manual" if self.phone else None
		if self.is_new() or self.has_value_changed("employee"):
			self.employee_source = "Manual" if self.employee else None

		self.update(zalo_identity.resolve_employee(self))

		if phone_changed and self.phone and not self.employee and not self.is_new():
			frappe.msgprint(
				_("Phone {0} does not match the Cell Number or Zalo phone of any employee.").format(self.phone),
				alert=True,
			)

	def validate_id_by_oa(self):
		"""Catch a placeholder typed into ID by OA before it reaches openChat().

		🔴 Seen for real 22/09/2026: the dispatcher row was saved with
		`id_by_oa = "34"`. Real Zalo IDs on this site are 19-digit numbers
		(4295057266797901281, 7664780689128284452). A value like "34" is not null,
		so `get_dispatcher_zalo_id()` happily returns it, the Mini App SHOWS the chat
		button, and the button does nothing - the exact silent failure the no-fallback
		rule was written to avoid, except this time the bad value came from the data
		rather than from the code.

		Deliberately a shape check, not a format spec: Zalo does not publish an ID
		length. Digits-only and at least MIN_DIGITS long rejects typos and
		placeholders while leaving every genuine ID alone.
		"""
		self.id_by_oa = (self.id_by_oa or "").strip() or None
		if not self.id_by_oa:
			return

		if not self.id_by_oa.isdigit() or len(self.id_by_oa) < MIN_ID_BY_OA_DIGITS:
			frappe.throw(
				_("ID by OA {0} does not look like a Zalo ID - it should be digits only, "
				  "at least {1} of them. This value comes from getUserInfo().idByOA in the "
				  "Mini App, not typed by hand.").format(self.id_by_oa, MIN_ID_BY_OA_DIGITS)
			)
