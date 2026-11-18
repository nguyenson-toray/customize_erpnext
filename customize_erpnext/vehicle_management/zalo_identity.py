# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Who is behind a TIQN Zalo Role Map row - shared by the vehicle API, the Role Map form,
Vehicle Management Settings and the Employee hook.

Copied in spirit from the employee portal (TIQN Portal Account), 17/11/2026:
- name / avatar / phone come from Zalo's Graph API, never from the client;
- the employee is found by phone: cell_number first, then custom_cell_phone_zalo, newest
  employee wins (`employee_portal.utils.find_employees_by_phone`);
- an employee picked by hand on the form (employee_source = Manual) is never replaced.

Blocking (Vehicle Management Settings): a matched employee who is not Active is refused,
except drivers and the Zalo reviewer phones. Decided LIVE from Employee.status on every
call (`access_decision`), so someone who rejoins is let back in at once; the stored
`employee_status` / `access` columns are only for the list view.

🔴 Must not break the Mini App already in the field (user, 17/11/2026): this module only
ADDS fields. `phone` keeps the "+84-xxxxxxxxx" spelling decode_phone_token has always
stored, `display_name` is filled only while empty (it is the driver name on every trip),
`employee_id` is left alone, and a blocked user gets `null` from get_user_by_zalo_id -
exactly what a disabled one has always got.
"""

import re

import frappe
from frappe.utils import cint, now_datetime

from customize_erpnext.employee_portal.utils import find_employees_by_phone, phone_key

ROLE_MAP = "TIQN Zalo Role Map"
SETTINGS = "Vehicle Management Settings"
SECRET_CONF = "zalo_app_vehicle_management_secret_key"

ALLOWED, BLOCKED = "Allowed", "Blocked"
NOT_MATCHED, NO_PHONE = "Not Matched", "No Phone"
REASON_NOT_ACTIVE = "EMPLOYEE_NOT_ACTIVE"
REASON_NOT_MATCHED = "EMPLOYEE_NOT_MATCHED"
DEFAULT_BLOCKED_MESSAGE = "Tài khoản không còn hiệu lực. Vui lòng liên hệ phòng HR."

# Zalo app reviewers (Settings > Reviewer Phones) test as a SAMPLE employee, never a real one
# (user, 18/11/2026). Same sample person as the employee portal's reviewer mode
# (employee_portal/demo.py). Nothing is stored: no Employee row (it would leak into headcount,
# attendance and payroll), and the Role Map `employee` Link stays empty - only the API
# payload and create_request show these values. The list view shows employee_status "Demo".
DEMO_EMPLOYEE_ID = "DEMO-0001"
DEMO_EMPLOYEE_NAME = "Nguyễn Văn Mẫu"
DEMO = "Demo"

# Columns every helper below needs from a Role Map row.
ROW_FIELDS = [
	"name", "zalo_user_id", "role", "phone", "employee", "employee_source", "full_name",
	"disabled", "first_login",
]


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def get_settings():
	return frappe.get_cached_doc(SETTINGS)


def split_phones(text):
	"""One phone per line, or separated by "," / ";". Not by spaces: "+84 831 111 111" is ONE number."""
	return [p.strip() for p in re.split(r"[\n,;]+", text or "") if p.strip()]


def reviewer_phone_keys():
	return {k for k in (phone_key(p) for p in split_phones(get_settings().reviewer_phones)) if k}


def is_reviewer_phone(phone):
	key = phone_key(phone)
	return bool(key) and key in reviewer_phone_keys()


def is_demo(row):
	"""A reviewer row with no employee picked by hand -> shown as the sample employee."""
	return not row.get("employee") and is_reviewer_phone(row.get("phone"))


def blocked_message():
	return (get_settings().blocked_message or "").strip() or DEFAULT_BLOCKED_MESSAGE


# ---------------------------------------------------------------------------
# Phone spelling
# ---------------------------------------------------------------------------
def plus84(phone):
	"""Any VN mobile spelling -> "+84-962200089" (the format decode_phone_token stores and
	the Phone fieldtype accepts). None if it has fewer than 9 digits."""
	key = phone_key(phone)
	return f"+84-{key}" if key else None


# ---------------------------------------------------------------------------
# Employee + access
# ---------------------------------------------------------------------------
def employee_status_of(employee):
	"""(status, employee_name) of an employee, status stripped ("Left " exists on some rows)."""
	row = frappe.db.get_value("Employee", employee, ["status", "employee_name"], as_dict=True)
	if not row:
		return None, None
	return (row.status or "").strip() or None, row.employee_name


def access_decision(role, phone, employee, status=None):
	"""(blocked, reason). `status` is read from Employee when not given - pass it only when
	it was read in this same request."""
	s = get_settings()
	block_inactive, block_unmatched = cint(s.block_inactive_employees), cint(s.block_unmatched)
	if not (block_inactive or block_unmatched):
		return False, None
	if role == "driver" or is_reviewer_phone(phone):
		return False, None
	if not employee:
		return (True, REASON_NOT_MATCHED) if block_unmatched else (False, None)
	if status is None:
		status = employee_status_of(employee)[0]
	if block_inactive and status != "Active":
		return True, REASON_NOT_ACTIVE
	return False, None


def resolve_employee(row, rematch=True):
	"""Field values for `row` (dict or Document) after matching its phone to an employee.

	Returns a dict to write back: employee, employee_source, full_name, employee_status, access.
	rematch=False keeps the current employee and only refreshes status / name / access
	(used when an Employee or the Settings change).
	"""
	# Anything not matched by phone counts as hand-picked - including an employee set before
	# employee_source existed (the patch marks those Manual, this keeps them safe until it runs).
	manual = row.get("employee") and row.get("employee_source") != "Phone"
	if manual:
		employee, source = row.get("employee"), row.get("employee_source") or "Manual"
	elif is_reviewer_phone(row.get("phone")):
		# 🔴 Never matched to a real employee - also when the number became a reviewer phone
		# after it had been matched (Settings save, rematch=False): the reviewer would see
		# that person's name and photo. A manager's hand-pick above still wins.
		employee, source = None, None
	elif not rematch:
		employee = row.get("employee")
		source = (row.get("employee_source") or "Manual") if employee else None
	else:
		matches = find_employees_by_phone(row.get("phone")) if row.get("phone") else []
		employee = matches[0].name if matches else None
		source = "Phone" if employee else None

	out = {"employee": employee, "employee_source": source if employee else None}
	if employee:
		status, name = employee_status_of(employee)
		out["employee_status"] = status or NOT_MATCHED
		out["full_name"] = name
	else:
		status = None
		if is_reviewer_phone(row.get("phone")):  # not is_demo(row): row still holds the OLD employee
			out["employee_status"] = DEMO
		else:
			out["employee_status"] = NOT_MATCHED if row.get("phone") else NO_PHONE
		# A name typed by hand (e.g. an outside driver) stays; one that came with an
		# automatic match goes with it.
		if row.get("employee_source") == "Phone":
			out["full_name"] = None
	blocked, _reason = access_decision(row.get("role"), row.get("phone"), employee, status)
	out["access"] = BLOCKED if blocked else ALLOWED
	return out


def _row(name):
	return frappe.db.get_value(ROLE_MAP, name, ROW_FIELDS, as_dict=True)


def _write(name, values, update_modified=True):
	"""db.set_value on purpose (same as decode_phone_token always did): a save() would re-run
	validation unrelated to the change - an old bad `id_by_oa` must not stop a phone being stored."""
	frappe.db.set_value(ROLE_MAP, name, values, update_modified=update_modified)


def store_phone(name, raw_phone, source):
	"""Store a phone on a Role Map row and re-match the employee. Returns the stored phone."""
	row = _row(name)
	phone = plus84(raw_phone)
	if not row or not phone:
		return None
	row.phone = phone
	values = {"phone": phone, "phone_source": source}
	values.update(resolve_employee(row))
	_write(name, values)
	return phone


def store_profile(name, zalo_name=None, avatar=None):
	"""Zalo name / avatar from the Graph API. display_name only while empty: it is the
	driver name on every trip and a manager may have typed "Mr. Lương" there."""
	values = {}
	if zalo_name:
		values["zalo_name"] = zalo_name
		if not (frappe.db.get_value(ROLE_MAP, name, "display_name") or "").strip():
			values["display_name"] = zalo_name
	if avatar:
		values["zalo_avatar"] = avatar
	if values:
		_write(name, values)


def touch_login(name):
	"""first_login (once) + last_login. Called from a short job - see get_user_by_zalo_id."""
	row = frappe.db.get_value(ROLE_MAP, name, ["name", "first_login"], as_dict=True)
	if not row:
		return
	now = now_datetime()
	values = {"last_login": now}
	if not row.first_login:
		values["first_login"] = now
	_write(name, values, update_modified=False)


def refresh_rows(names=None, rematch=False):
	"""Recompute employee / status / access for some or all rows. Writes nothing: returns the
	changed rows as [{name, display_name, changes: {field: [old, new]}, values}] for
	`apply_changes`."""
	changed = []
	filters = {"name": ["in", names]} if names else {}
	for row in frappe.get_all(ROLE_MAP, filters=filters, fields=ROW_FIELDS + ["display_name", "employee_status", "access"]):
		new = resolve_employee(row, rematch=rematch)
		diff = {k: [row.get(k), v] for k, v in new.items() if (row.get(k) or None) != (v or None)}
		if diff:
			changed.append({"name": row.name, "display_name": row.display_name, "changes": diff, "values": new})
	return changed


def apply_changes(changed):
	for item in changed:
		_write(item["name"], item["values"], update_modified=False)


# ---------------------------------------------------------------------------
# Hook: Employee.on_update
# ---------------------------------------------------------------------------
def on_employee_update(doc, method=None):
	"""Employee status / name changed -> refresh the Role Map columns of that employee.

	The block itself never depends on this (it reads Employee.status live); this only keeps
	the list-view columns honest. Never allowed to break an Employee save.
	"""
	try:
		if not (doc.has_value_changed("status") or doc.has_value_changed("employee_name")):
			return
		names = frappe.get_all(ROLE_MAP, {"employee": doc.name}, pluck="name")
		if names:
			apply_changes(refresh_rows(names, rematch=False))
	except Exception:
		frappe.log_error(title="Zalo Role Map refresh after Employee update failed", message=frappe.get_traceback())


# ---------------------------------------------------------------------------
# Desk: "Match Employees" on the Role Map list
# ---------------------------------------------------------------------------
@frappe.whitelist(methods=["POST"])
def rematch_employees(dry_run=1):
	"""Match every row's phone to an employee again (hand-picked employees are kept).
	dry_run=1 lists the changes only."""
	frappe.has_permission(ROLE_MAP, "write", throw=True)
	changed = refresh_rows(rematch=True)
	if not cint(dry_run):
		apply_changes(changed)
	return {
		"dry_run": cint(dry_run),
		"count": len(changed),
		"rows": [{"name": c["name"], "display_name": c["display_name"], "changes": c["changes"]} for c in changed],
	}


def throw_if_blocked(zalo_user_id):
	"""For endpoints that act on behalf of a Zalo user (create_request, get_my_requests)."""
	if not zalo_user_id:
		return
	row = frappe.db.get_value(ROLE_MAP, {"zalo_user_id": str(zalo_user_id).strip()}, ["role", "phone", "employee"], as_dict=True)
	if row and access_decision(row.role, row.phone, row.employee)[0]:
		frappe.throw(blocked_message(), frappe.PermissionError)
