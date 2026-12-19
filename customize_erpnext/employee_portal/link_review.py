# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""TIQN Portal Link Request list > "Check Issues": employees, requests and Zalo accounts that
could let somebody into the wrong employee's payslips, or keep the right one out.

Read-only: every fix is made by HR on the record itself (Employee phone, Link Request,
Zalo Account). The rules mirror `utils.find_employees_by_phone` (what sign-in really does).
"""

from collections import defaultdict

import frappe
from frappe import _

from customize_erpnext.employee_portal.utils import PHONE_FIELDS, local_phone, phone_key

LINK_REQUEST = "TIQN Portal Link Request"
ACCOUNT = "TIQN Portal Account"
CELL, ZALO = PHONE_FIELDS


@frappe.whitelist(methods=["GET"])
def get_issues():
	"""[{key, title, hint, groups: [{label, note, rows}]}] - only the checks that found something."""
	# Phone numbers and names of employees: the people who review the requests.
	frappe.has_permission(LINK_REQUEST, "write", throw=True)
	employees = _employees()
	accounts = _accounts()
	requests = _requests()
	checks = [
		_shared_cell(employees, accounts),
		_shared_zalo(employees, accounts),
		_zalo_is_other_cell(employees, accounts),
		_several_requests(requests, employees),
		_blocked_requests(requests, employees, accounts),
		_several_accounts(employees, accounts),
	]
	return [c for c in checks if c["groups"]]


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def _employees():
	fields = ["name", "employee_name", "status", "date_of_joining", "relieving_date", CELL, "department"]
	has_zalo = frappe.get_meta("Employee").has_field(ZALO)
	if has_zalo:
		fields.append(ZALO)
	rows = frappe.get_all("Employee", fields=fields, limit=0)
	for r in rows:
		r.status = (r.status or "").strip()  # some rows hold "Left "
		r.cell_key = phone_key(r.get(CELL))
		r.zalo_key = phone_key(r.get(ZALO)) if has_zalo else None
	return {r.name: r for r in rows}


def _accounts():
	"""{employee: [enabled Zalo accounts]}"""
	out = defaultdict(list)
	for a in frappe.get_all(
		ACCOUNT,
		filters={"disabled": 0, "employee": ["is", "set"]},
		fields=["name", "zalo_name", "employee", "phone", "last_login"],
		order_by="last_login desc",
		limit=0,
	):
		out[a.employee].append(a)
	return out


def _requests():
	return frappe.get_all(
		LINK_REQUEST,
		filters={"employee": ["is", "set"]},
		fields=["name", "employee", "status", "account", "zalo_name", "phone", "last_requested_on", "reviewed_by"],
		order_by="last_requested_on",
		limit=0,
	)


def _newest(rows):
	"""The employee sign-in picks for a shared phone - same order as find_employees_by_phone."""
	return max(rows, key=lambda r: (str(r.date_of_joining or ""), r.name))


def _employee_row(r, accounts, phone=None):
	return {
		"employee": r.name,
		"employee_name": r.employee_name,
		"department": r.department,
		"status": r.status,
		"phone": local_phone(phone) or phone,
		"accounts": [_account_cell(a) for a in accounts.get(r.name, [])],
	}


def _account_cell(a):
	return {"name": a.name, "zalo_name": a.zalo_name, "phone": a.phone, "last_login": a.last_login}


def _request_row(q, employees):
	e = employees.get(q.employee) or frappe._dict()
	return {
		"request": q.name,
		"employee": q.employee,
		"employee_name": e.employee_name,
		"status": q.status,
		"zalo_name": q.zalo_name,
		"last_requested_on": q.last_requested_on,
	}


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def _shared(employees, accounts, key_field, phone_field):
	"""Groups of employees holding one number, at least one of them Active. A number shared
	only with people who left is fine as long as the Active one is who sign-in picks (a
	rehired employee keeps the old number)."""
	by_key = defaultdict(list)
	for r in employees.values():
		if r[key_field]:
			by_key[r[key_field]].append(r)
	groups = []
	for rows in by_key.values():
		active = [r for r in rows if r.status == "Active"]
		if not active:
			continue
		winner = _newest(rows)
		if len(active) < 2 and winner.status == "Active":
			continue
		shown = sorted(active if winner.status == "Active" else [*active, winner], key=lambda r: r.name)
		groups.append(
			{
				"label": local_phone(shown[0][phone_field]),
				"note": _("This number signs in as {0} {1}.").format(winner.name, winner.employee_name or ""),
				"rows": [_employee_row(r, accounts, r[phone_field]) for r in shown],
			}
		)
	return sorted(groups, key=lambda g: g["rows"][0]["employee"])


def _shared_cell(employees, accounts):
	return {
		"key": "shared_cell",
		"title": _("Active employees with the same Cell Number"),
		"hint": _("Whoever uses this number in Zalo sees the payslips of ONE of them only (the newest employee). Correct Cell Number on the wrong employee."),
		"groups": _shared(employees, accounts, "cell_key", CELL),
	}


def _shared_zalo(employees, accounts):
	return {
		"key": "shared_zalo",
		"title": _("Active employees with the same Zalo phone"),
		"hint": _("Only the newest employee can sign in with it. Clear or correct the Zalo phone on the wrong employee."),
		"groups": _shared(employees, accounts, "zalo_key", ZALO),
	}


def _zalo_is_other_cell(employees, accounts):
	by_cell = defaultdict(list)
	for r in employees.values():
		if r.cell_key:
			by_cell[r.cell_key].append(r)
	groups = []
	for r in employees.values():
		# Their own Cell Number may be the same: then it is the shared_cell check's business.
		if r.status != "Active" or not r.zalo_key or r.zalo_key == r.cell_key:
			continue
		others = by_cell.get(r.zalo_key)
		if not others:
			continue
		winner = _newest(others)
		groups.append(
			{
				"label": local_phone(r[ZALO]),
				"note": _("Zalo phone of {0}, but Cell Number of {1}: it signs in as {1}.").format(r.name, winner.name),
				"rows": [_employee_row(r, accounts, r[ZALO]), _employee_row(winner, accounts, winner[CELL])],
			}
		)
	return {
		"key": "zalo_is_cell",
		"title": _("Zalo phone that is the Cell Number of another employee"),
		"hint": _("Cell Number always wins, so the first employee cannot sign in with their Zalo phone. Find out whose number it is and correct the other record."),
		"groups": sorted(groups, key=lambda g: g["rows"][0]["employee"]),
	}


def _several_requests(requests, employees):
	by_employee = defaultdict(list)
	for q in requests:
		by_employee[q.employee].append(q)
	groups = []
	for employee, rows in sorted(by_employee.items()):
		pending = sum(1 for q in rows if q.status == "Pending")
		approved = sum(1 for q in rows if q.status == "Approved")
		# One Approved + the rest Rejected is settled.
		if len(rows) < 2 or not (pending or approved > 1):
			continue
		groups.append(
			{
				"label": f"{employee} {(employees.get(employee) or {}).get('employee_name') or ''}".strip(),
				"note": _("{0} requests, {1} pending").format(len(rows), pending),
				"rows": [_request_row(q, employees) for q in rows],
			}
		)
	return {
		"key": "several_requests",
		"title": _("Several requests for the same employee"),
		"hint": _("Only one can be right. Call the employee on the Cell Number in their record before approving; the other pending requests are then rejected automatically."),
		"groups": groups,
	}


def _blocked_requests(requests, employees, accounts):
	groups = []
	for q in requests:
		if q.status != "Pending":
			continue
		doc = frappe.get_doc(LINK_REQUEST, q.name)
		notes = []
		others = [a for a in accounts.get(q.employee, []) if a.name != q.account]
		if others:
			notes.append(
				_("The employee already signs in from another Zalo account: {0}.").format(
					", ".join(f"{a.zalo_name or ''} ({a.name})".strip() for a in others)
				)
			)
		owner = doc.phone_owner()
		if owner:
			notes.append(_("The Zalo phone already belongs to {0}.").format(owner))
		if notes:
			groups.append({"label": q.name, "note": " ".join(notes), "rows": [_request_row(q, employees)]})
	return {
		"key": "blocked_requests",
		"title": _("Pending requests that cannot be approved"),
		"hint": _("Reject the request, or disable the old Zalo account / correct the phone first."),
		"groups": groups,
	}


def _several_accounts(employees, accounts):
	groups = []
	for employee, rows in sorted(accounts.items()):
		e = employees.get(employee)
		if not e or len(rows) < 2:
			continue
		groups.append(
			{
				"label": f"{employee} {e.employee_name or ''}".strip(),
				"note": _("{0} Zalo accounts").format(len(rows)),
				"rows": [_employee_row(e, accounts, e.get(CELL))],
			}
		)
	return {
		"key": "several_accounts",
		"title": _("Employees with more than one active Zalo account"),
		"hint": _("Every one of these accounts can read the payslips. Disable the account that is not the employee's."),
		"groups": groups,
	}
