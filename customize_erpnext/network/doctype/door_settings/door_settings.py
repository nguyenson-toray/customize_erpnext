# -*- coding: utf-8 -*-
# Door Settings (Single; was "Door Alert Setting" + "Door Sensor Settings", merged 17/12/2026):
# - Telegram alerts (customize_erpnext.network.door.alerts). Created switched OFF with
#   no recipients on purpose: an admin fills in the chats and turns it on (same rule
#   as every alert/e-mail feature of this app).
# - Door sensor, Unlock Permissions (permlevel 1, read-only for Door Control).
# - Firmware (OTA) of the ESP32 sensors (permlevel 2, System Manager only), served to
#   the boards by customize_erpnext.network.door.sensor.firmware. The file must be
#   Private: the build holds the Wi-Fi password and the API token.

import hashlib
import re
from pathlib import Path

import frappe
from frappe import _
from frappe.model.document import Document

VERSION_RE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")
ESP_IMAGE_MAGIC = 0xE9            # first byte of every ESP32 app image
MAX_FIRMWARE_BYTES = 4 * 1024 * 1024
OTA_FIELDS = ("target_firmware_version", "firmware_file")


class DoorSettings(Document):
	def onload(self):
		# options of Unlock Permissions > Door (a Select filled by the form script):
		# doors are rows of a Single, not documents, so a Link field cannot point at them
		from customize_erpnext.network.biometric.machines import get_machines

		self.set_onload("doors", [
			{"device_name": d["device_name"], "enable": d["enable"]} for d in get_machines(door_only=True)
		])

	def validate(self):
		if not (1 <= (self.check_interval_minutes or 0) <= 60):
			frappe.throw(_("Check Interval (Minutes) must be between 1 and 60"))
		if self.alert_device_offline and not (1 <= (self.offline_after_minutes or 0) <= 1440):
			frappe.throw(_("Offline After (Minutes) must be between 1 and 1440"))
		if self.alert_not_locked_after_hours and not (5 <= (self.not_locked_repeat_minutes or 0) <= 720):
			frappe.throw(_("Remind Every (Minutes) must be between 5 and 720"))
		if self.log_refresh_seconds and not (3 <= self.log_refresh_seconds <= 300):
			frappe.throw(_("Logs Auto Refresh (Seconds) must be 0 (manual) or between 3 and 300"))
		if self.board_temp_limit and not (30 <= self.board_temp_limit <= 110):
			frappe.throw(_("Board Temperature Limit (°C) must be 0 (off) or between 30 and 110"))
		for row in self.recipients or []:
			row.chat_id = (row.chat_id or "").strip()
		self._validate_unlock_permissions()
		self._validate_firmware()
		if self.enabled:
			if not self.get_password("bot_token", raise_exception=False):
				frappe.throw(_("Enter the Bot Token before enabling door alerts"))
			if not any(r.enabled and r.chat_id for r in self.recipients or []):
				frappe.throw(_("Add at least one enabled recipient before enabling door alerts"))

	def _validate_unlock_permissions(self):
		"""Unlock Permissions rows: Door -> Device Name (a unique Location is accepted),
		Users -> existing user IDs, normalised to "a@x, b@x"."""
		# without write access at permlevel 1 the table was just reset to the saved rows:
		# a Door Control user saving the alert settings must not be blocked by them
		if not self.has_permlevel_access_to("unlock_permissions", permission_type="write"):
			return

		from customize_erpnext.network.biometric.machines import get_machines
		from customize_erpnext.network.door.control import split_users

		doors = get_machines(door_only=True)
		by_name = {d["device_name"].lower(): d["device_name"] for d in doors}
		by_location = {}
		for d in doors:
			if d["location"]:
				by_location.setdefault(d["location"].strip().lower(), []).append(d["device_name"])

		seen = set()
		without_role = set()
		for row in self.unlock_permissions or []:
			key = (row.door or "").strip().lower()
			located = by_location.get(key) or []
			door = by_name.get(key) or (located[0] if len(located) == 1 else None)
			if not door:
				frappe.throw(
					_("Unlock Permissions row {0}: {1} is not a door controller. Use one of: {2}").format(
						row.idx, row.door, ", ".join(sorted(by_name.values()))
					)
				)
			if door in seen:
				frappe.throw(_("Unlock Permissions row {0}: {1} is listed twice").format(row.idx, door))
			seen.add(door)
			row.door = door

			users = []
			unknown = []
			for u in split_users(row.users):
				name = frappe.db.get_value("User", u, "name")
				if name:
					users.append(name)
					if "Door Control" not in frappe.get_roles(name):
						without_role.add(name)
				else:
					unknown.append(u)
			if unknown:
				frappe.throw(
					_("Unlock Permissions row {0}: user not found: {1}").format(row.idx, ", ".join(unknown))
				)
			row.users = ", ".join(users)

		if without_role:
			frappe.msgprint(
				_("These users do not have the Door Control role and cannot open /door_control yet: {0}").format(
					", ".join(sorted(without_role))
				),
				indicator="orange",
				alert=True,
			)

	def _validate_firmware(self):
		"""Firmware (OTA) tab. Checked only when it changed, so a Door Control user saving
		the alert settings (no access to permlevel 2) is never blocked by the firmware."""
		if not self.has_permlevel_access_to("firmware_file", permission_type="write"):
			return
		before = self.get_doc_before_save()
		if before and all(before.get(f) == self.get(f) for f in OTA_FIELDS) and self.firmware_md5:
			return

		self.target_firmware_version = (self.target_firmware_version or "").strip() or None
		version = self.target_firmware_version
		if version and not VERSION_RE.match(version):
			frappe.throw(_("Target Firmware Version must look like 1.0.2 (x.y.z)"))
		if version and not self.firmware_file:
			frappe.throw(_("Attach the Firmware File of version {0}").format(version))
		if not self.firmware_file:
			self.firmware_size = None
			self.firmware_md5 = None
			return
		data = firmware_bytes(self.firmware_file)
		self.firmware_size = len(data)
		self.firmware_md5 = hashlib.md5(data).hexdigest()


def firmware_bytes(file_url):
	"""Content of the private .bin at file_url; throws if it is not one."""
	if not file_url.startswith("/private/files/"):
		frappe.throw(_("The Firmware File must be Private: it contains the Wi-Fi password and the API token. "
		               "Remove it, delete the public file and upload it again with Private ticked."))
	if not file_url.lower().endswith(".bin"):
		frappe.throw(_("The Firmware File must be the .bin of the build"))
	name = frappe.db.get_value("File", {"file_url": file_url}, "name")
	if not name:
		frappe.throw(_("File {0} not found").format(file_url))
	path = Path(frappe.get_doc("File", name).get_full_path())
	if not path.is_file():
		frappe.throw(_("File {0} is missing on disk").format(file_url))
	data = path.read_bytes()
	if not data or data[0] != ESP_IMAGE_MAGIC:
		frappe.throw(_("{0} is not an ESP32 firmware image").format(file_url))
	if len(data) > MAX_FIRMWARE_BYTES:
		frappe.throw(_("The Firmware File is larger than {0} MB").format(MAX_FIRMWARE_BYTES // (1024 * 1024)))
	return data
