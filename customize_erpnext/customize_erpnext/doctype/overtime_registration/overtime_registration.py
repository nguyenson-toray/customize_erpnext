# Copyright (c) 2025, IT Team - TIQN and contributors
# For license information, please see license.txt

import json

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, flt, formatdate, get_datetime, get_fullname
from frappe import _

from hrms.hr.doctype.leave_application.leave_application import get_employee_leave_approver

# Every data rule lives in overtime_registration_rules.py (one place, server side)
from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import (
    OTData,
    collect_ot_issues,
    get_hour_reduction_hours,
    is_legacy_import,
    is_legacy_row,
    load_maternity_records,
    row_ot_hours,
    throw_blocking_issues,
    to_seconds,
)


# Roles that may still edit / delete a registration already synced to MongoDB
# (synced = printed, approved and sent to the payroll team).
SYNCED_EDIT_ROLES = ("HR Manager", "HR User", "System Manager")


def can_edit_synced(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(set(frappe.get_roles(user)) & set(SYNCED_EDIT_ROLES))


def _pushed_rows_signature(doc):
    """What Sync to MongoDB sends per row, as a comparable sorted list."""
    return sorted(
        (d.employee or "", str(getdate(d.date)) if d.date else "",
         _hhmm_key(d.begin_time), _hhmm_key(d.end_time))
        for d in doc.ot_employees or []
    )


def _hhmm_key(value):
    # "17:00", "17:00:00", time and timedelta all compare equal
    return f"{to_seconds(value) // 60:05d}" if value else ""


def reason_key(text):
    """Comparison key for reasons: case, punctuation, spacing and Vietnamese
    accents ignored ("SX hàng Mammut." == "sx hang mammut")."""
    import re
    import unicodedata
    text = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn").lower()
    return " ".join(re.sub(r"[^\w\s]|_", " ", text).split())


def _group_set_key(text):
    """Order-insensitive key of a ", " separated group list."""
    return tuple(sorted({reason_key(g) for g in (text or "").split(",") if reason_key(g)}))


def summarize_row_groups(rows):
    """Distinct groups of the rows joined by ", ": the group with the most
    employees first, ties in row order."""
    order, members = [], {}
    for row in rows or []:
        group = (row.get("group") or "").strip()
        if not group:
            continue
        if group not in members:
            order.append(group)
            members[group] = set()
        members[group].add(row.get("employee") or row.get("name"))
    order.sort(key=lambda g: -len(members[g]))  # stable: ties keep row order
    return ", ".join(order)


def summarize_row_reasons(rows):
    """Distinct row reasons in row order (first spelling kept), joined by "; ".
    Near-duplicates (see reason_key) count once. Reasons of rows imported from
    MongoDB ("... Request number: ...") are left out."""
    seen, keys = [], set()
    for row in rows or []:
        text = (row.get("reason") or "").strip()
        key = reason_key(text)
        if key and not is_legacy_row(row) and key not in keys:
            keys.add(key)
            seen.append(text)
    return "; ".join(seen)


class OvertimeRegistration(Document):
    def validate(self):
        """Save / submit: fill the automatic fields, then every data rule at once
        (overtime_registration_rules.py) - blocking issues are thrown in one message."""
        self.check_synced_lock(_("edited"))
        self.set_common_group()
        self.set_requester_and_approver()
        self.validate_approver_for_workflow()
        self.set_common_reason()
        self.set_synced_to_mongodb()

        # warnings are not shown here: the form asked about them before saving
        throw_blocking_issues(collect_ot_issues(
            self, action="submit" if self._action == "submit" else "save", include_warnings=False))

        self.calculate_totals_and_apply_reason()

    def get_requester_employee(self):
        """Employee of the user who created the registration (the requester)."""
        user = self.owner or frappe.session.user
        return frappe.db.get_value("Employee", {"user_id": user}, ["name", "employee_name", "custom_group"], as_dict=True)

    def get_requester_name(self):
        emp = self.get_requester_employee()
        return (emp and emp.employee_name) or frappe.utils.get_fullname(self.owner or frappe.session.user)

    def set_requester_and_approver(self):
        """Requester = Employee of the creating user; approver = Leave Approver.

        Approver follows the HRMS Leave Application rule (Employee.leave_approver,
        else the department's first Leave Approver) and is refreshed while the
        doc is still a draft so the approval workflow always targets the
        current approver.
        """
        emp = self.get_requester_employee()
        if not emp:
            return
        if not self.request_by_group:
            self.request_by_group = emp.custom_group

        if self.docstatus == 0:
            approver = get_employee_leave_approver(emp.name)
            if approver:
                self.approver = approver
        if self.approver:
            self.approver_full_name = frappe.db.get_value(
                "Employee", {"user_id": self.approver}, "employee_name"
            ) or frappe.utils.get_fullname(self.approver)

    def set_common_group(self):
        """Group (printed): the distinct groups of the rows' employees, joined
        by ", ". Follows the rows while it is empty, the creator's own group
        (the default) or the summary of the rows before this save; a value the
        user typed is kept. No rows -> creator's group (set_requester_and_approver).
        Registrations imported from MongoDB ("Request number:" rows) are left as they come
        (no Group), like the common reason."""
        if is_legacy_import(self):   # TEMP: MongoDB import
            return
        summary = summarize_row_groups(self.ot_employees)
        if not summary:
            return
        current = (self.request_by_group or "").strip()
        if not current:
            self.request_by_group = summary
            return
        before_rows = (self.get_doc_before_save() or frappe._dict()).get("ot_employees")
        auto_values = {_group_set_key(summarize_row_groups(before_rows)), _group_set_key(summary)}
        emp = self.get_requester_employee()
        if emp and emp.custom_group:
            auto_values.add(_group_set_key(emp.custom_group))
        if _group_set_key(current) in auto_values:
            self.request_by_group = summary

    def set_common_reason(self):
        """Common reason (printed): left empty -> filled from the rows' reasons.
        Never overwrites what the user typed (the form keeps it in step while
        it still matches the rows' summary)."""
        current = (self.reason or "").strip()
        if not current:
            self.reason = summarize_row_reasons(self.ot_employees)
            return
        # Still the automatic summary of the rows as they were before this save
        # (not typed by the user) -> follow the rows, whatever client saved it
        before = self.get_doc_before_save()
        if before and reason_key(current) == reason_key(summarize_row_reasons(before.ot_employees)):
            self.reason = summarize_row_reasons(self.ot_employees) or current

    def check_synced_lock(self, action):
        """A registration synced to MongoDB (printed, approved, sent to payroll)
        can only be edited / deleted by HR or an administrator. System flows
        (MongoDB import, sync) run with ignore_permissions and are not blocked."""
        if self.flags.ignore_permissions or can_edit_synced():
            return
        if self.is_new():
            return
        before = self.get_doc_before_save()
        synced = before.synced_to_mongodb if before else frappe.db.get_value(
            "Overtime Registration", self.name, "synced_to_mongodb")
        if synced:
            frappe.throw(
                _("This registration has been confirmed, so it cannot be {0}. Please ask HR.").format(action),
                frappe.PermissionError,
                title=_("Registration locked"),
            )

    def on_trash(self):
        self.check_synced_lock(_("deleted"))
        # A deleted registration's number is never given out again (user 12/12/2026):
        # Frappe lowers the series counter when the last number is deleted, so the next
        # registration took the same number (OTR-261211-0007 = 4 different registrations,
        # papers printed with the same number). delete_doc reverts the series only when
        # doc.naming_series is set (update_naming_series, after on_trash) -> blank it here,
        # put it back in after_delete (before the Deleted Document copy is written).
        self.flags.ot_naming_series = self.naming_series
        self.naming_series = None

    def after_delete(self):
        if self.flags.get("ot_naming_series"):
            self.naming_series = self.flags.ot_naming_series

    def set_synced_to_mongodb(self):
        """Imported from MongoDB -> already there (ticked). A registration pushed
        by "Sync to MongoDB" is unticked when the pushed values of its rows
        (employee, date, begin, end) change, so it shows up as "not synced"."""
        if is_legacy_import(self):   # TEMP: MongoDB import
            self.synced_to_mongodb = 1
            return
        if not self.synced_to_mongodb or self.is_new():
            return
        before = self.get_doc_before_save()
        if before and _pushed_rows_signature(before) != _pushed_rows_signature(self):
            self.synced_to_mongodb = 0
            self.confirm_approved_by = None   # the confirmation was for the old rows

    def validate_approver_for_workflow(self):
        """Workflow has ONE approval level: the requester's Leave Approver.

        Sending to "Pending" without an approver would park the registration
        where nobody can act on it.
        """
        if self.get("workflow_state") == "Pending" and not self.approver:
            frappe.throw(
                _("No approver found for {0}. Ask HR to set a Leave Approver for the employee's department.").format(
                    self.get_requester_name()
                ),
                title=_("Missing Approver"),
            )

    def on_update(self):
        self.share_with_approver()

    def share_with_approver(self):
        """Give the approver read/write/submit on this registration.

        Approvers may hold only the Employee role (if_owner), which would hide
        other people's registrations and block the Approve/Reject transition.
        """
        if self.get("workflow_state") != "Pending" or not self.approver:
            return
        if self.approver in ("Administrator", self.owner):
            return
        from frappe.share import add_docshare

        add_docshare(
            self.doctype, self.name, self.approver,
            read=1, write=1, submit=1,
            flags={"ignore_share_permission": True},
        )

    def _validate_links(self):
        """Skip rows whose Employee does not exist instead of rejecting the doc.

        Frappe validates links before `validate()` runs on insert, so a couple of
        stale/placeholder codes coming from the MongoDB OT sync (e.g. "TIQN-")
        used to fail the whole registration. Drop those rows first, then let the
        core check the remaining links.
        """
        self.drop_unknown_employees()
        super()._validate_links()

    def drop_unknown_employees(self):
        """Remove OT rows pointing at an Employee that no longer exists."""
        rows = self.ot_employees or []
        if not rows:
            return

        codes = {d.employee for d in rows if d.employee}
        existing = set()
        if codes:
            existing = {
                r.name
                for r in frappe.get_all(
                    "Employee", filters={"name": ["in", list(codes)]}, fields=["name"]
                )
            }

        kept = [d for d in rows if d.employee in existing]
        skipped = [d for d in rows if d.employee not in existing]
        if not skipped:
            return

        skipped_codes = sorted({(d.employee or "").strip() or "(empty)" for d in skipped})

        if not kept:
            frappe.throw(
                _("No valid employee in this registration. Unknown employee: {0}").format(
                    ", ".join(skipped_codes)
                )
            )

        for idx, d in enumerate(kept, start=1):
            d.idx = idx
        self.set("ot_employees", kept)

        message = _("Skipped {0} row(s) with unknown Employee: {1}").format(
            len(skipped), ", ".join(skipped_codes)
        )
        frappe.msgprint(message, title=_("Employee Not Found"), indicator="orange")
        frappe.logger("overtime_registration").warning(
            f"{self.name or 'new'}: {message}"
        )

    def calculate_totals_and_apply_reason(self):
        """Doc-level totals (hidden fields, used by the approval e-mail)."""
        distinct_employees = set()
        total_hours = 0.0
        for d in self.ot_employees or []:
            if d.employee:
                distinct_employees.add(d.employee)
            if d.get("begin_time") and d.get("end_time"):
                total_hours = flt(total_hours + self.row_hours(d), 2)

        self.total_employees = len(distinct_employees)
        self.total_hours = flt(total_hours, 2)

    def row_hours(self, row):
        """OT hours of a row (lunch break taken off on Sundays); also used by the print format."""
        return row_ot_hours(row.get("date"), row.get("begin_time"), row.get("end_time"))


@frappe.whitelist()
def get_ot_registered_elsewhere(employees, dates, current_doc_name="new"):
    """OT rows already registered in OTHER registrations for these employees/dates.

    Feeds the "Select Employees for Overtime Registration" dialog (user chốt 13/11/2026,
    option a): an employee already registered on every selected day (overlapping the
    chosen time) cannot be ticked; one registered on some days is ticked normally and
    those days are skipped when adding. Same scope as rule R9 of
    overtime_registration_rules.py (docstatus < 2, not Rejected, Draft and MongoDB-synced
    forms included). Only IDs, dates, times and form names are returned.
    """
    frappe.has_permission("Overtime Registration", "read", throw=True)
    employees = frappe.parse_json(employees) if isinstance(employees, str) else employees
    dates = frappe.parse_json(dates) if isinstance(dates, str) else dates
    if not employees or not dates:
        return []

    rows = frappe.db.sql("""
        SELECT child.employee, child.date, child.begin_time, child.end_time, child.parent
        FROM `tabOvertime Registration Detail` AS child
        JOIN `tabOvertime Registration` AS parent ON child.parent = parent.name
        WHERE child.employee IN %(employees)s
          AND child.date IN %(dates)s
          AND parent.name != %(current_doc_name)s
          AND parent.docstatus < 2
          AND IFNULL(parent.workflow_state, '') != 'Rejected'
        ORDER BY child.date, child.begin_time
    """, {
        "employees": list(employees),
        "dates": [str(d) for d in dates],
        "current_doc_name": current_doc_name or "new",
    }, as_dict=1)
    return [{
        "employee": r.employee,
        "date": str(r.date),
        "from": str(r.begin_time),
        "to": str(r.end_time),
        "doc": r.parent,
    } for r in rows]


# Fields copied row by row when registrations are merged (Overtime Registration Detail)
MERGE_ROW_FIELDS = ("employee", "employee_name", "group", "date", "begin_time", "end_time", "shift_type", "reason")


@frappe.whitelist(methods=["POST"])
def merge_ot_registrations(names):
    """Merge several registrations into the one with the LARGEST number (list button
    "Merge Registrations", Administrator only — user 11/12/2026). The largest is kept
    because Frappe hands the number of a deleted registration out again when it was the
    last of its series (revert_series_if_last): a printed form of it would then point to
    a new registration.

    The other registrations' rows are appended to it in number order, a row identical to
    one already there (same employee, date, begin and end time) is skipped, then the
    other registrations are deleted (Frappe keeps them in Deleted Document).
    All in one transaction: the sources are deleted before the target is saved, so the
    save rules do not see their rows as "registered in another form"; if the save is
    refused nothing is changed.
    Confirmed registrations (pushed to MongoDB) are refused: deleting them would remove
    their rows from MongoDB, which a rollback cannot undo.
    """
    if frappe.session.user != "Administrator":
        frappe.throw(_("Only the Administrator can merge registrations."), frappe.PermissionError)
    from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb import _was_synced

    names = frappe.parse_json(names) if isinstance(names, str) else names
    names = sorted({str(n) for n in (names or []) if n})
    if len(names) < 2:
        frappe.throw(_("Select at least two registrations to merge."))

    docs = [frappe.get_doc("Overtime Registration", n) for n in names]
    errors = []
    for d in docs:
        if d.docstatus != 0:
            errors.append(_("{0} is not a draft").format(d.name))
        elif d.synced_to_mongodb or _was_synced(d.name):
            errors.append(_("{0} has been confirmed (sent to MongoDB)").format(d.name))
    if errors:
        frappe.throw("<br>".join(errors), title=_("Cannot merge"))

    target, sources = docs[-1], docs[:-1]
    secs = lambda v: to_seconds(v) if v not in (None, "") else None
    key = lambda r: (r.employee or "", str(getdate(r.date)) if r.date else "",
                     secs(r.begin_time), secs(r.end_time))
    seen = {key(r): r for r in target.ot_employees}
    added = skipped = 0
    for src in sources:
        for r in src.ot_employees:
            k = key(r)
            if k in seen:
                skipped += 1
                # identical row: keep the shift chosen on the one that is dropped
                if r.shift_type and not seen[k].shift_type:
                    seen[k].shift_type = r.shift_type
                continue
            seen[k] = target.append("ot_employees", {f: r.get(f) for f in MERGE_ROW_FIELDS})
            added += 1

    for src in sources:
        frappe.delete_doc("Overtime Registration", src.name)
    target.save()
    target.add_comment("Info", _("Merged from {0}: {1} row(s) added, {2} identical row(s) skipped").format(
        ", ".join(s.name for s in sources), added, skipped))
    return {"target": target.name, "deleted": [s.name for s in sources], "added": added, "skipped": skipped,
            "rows": len(target.ot_employees)}


def _only_administrator():
    # Not rolled out to HR yet (user 18/12/2026)
    if frappe.session.user != "Administrator":
        frappe.throw(_("Only the Administrator can assign the chosen shifts."), frappe.PermissionError)


@frappe.whitelist()
def get_ot_shifts_to_assign(from_date=None, to_date=None):
    """List button "Shifts to Assign" (Administrator): rows whose shift was chosen in the
    registration but has no submitted Shift Assignment yet, or another one (`assigned`).
    `draft`: Shift Assignment still in Draft on those days. `conflict`: registrations that
    choose two different shifts for the same day. Consecutive days with the same state are one
    line (a Sunday ends it: Sundays always use the default shift). Cancelled / rejected
    registrations are left out. Read only."""
    _only_administrator()
    conditions, values = "", {}
    if from_date:
        conditions += " AND d.date >= %(from_date)s"
        values["from_date"] = getdate(from_date)
    if to_date:
        conditions += " AND d.date <= %(to_date)s"
        values["to_date"] = getdate(to_date)
    rows = frappe.db.sql(f"""
        SELECT d.employee, d.employee_name, d.`group`, d.date, d.shift_type, d.parent
        FROM `tabOvertime Registration Detail` d
        JOIN `tabOvertime Registration` p ON p.name = d.parent
        WHERE IFNULL(d.shift_type, '') != '' AND d.employee IS NOT NULL AND d.date IS NOT NULL
          AND WEEKDAY(d.date) != 6
          AND p.docstatus < 2 AND IFNULL(p.workflow_state, '') != 'Rejected' {conditions}
        ORDER BY d.employee, d.shift_type, d.date, d.parent
    """, values, as_dict=1)
    if not rows:
        return []

    data = OTData(None, [frappe._dict(employee=r.employee, date=getdate(r.date), shift_type="") for r in rows])
    drafts = frappe.get_all("Shift Assignment", filters={"docstatus": 0, "employee": ["in", data.employees]},
                            fields=["name", "employee", "shift_type", "start_date", "end_date"])
    chosen = {}
    for r in rows:
        chosen.setdefault((r.employee, getdate(r.date)), set()).add(r.shift_type)

    lines = []
    for r in rows:
        date = getdate(r.date)
        assigned = data.assigned_shift(r.employee, date)
        if assigned == r.shift_type or (not assigned and data.default_shift(r.employee) == r.shift_type):
            continue
        draft = next((d for d in drafts if d.employee == r.employee and getdate(d.start_date) <= date
                      and (not d.end_date or date <= getdate(d.end_date))), None)
        state = {"employee": r.employee, "shift_type": r.shift_type, "assigned": assigned,
                 "draft": draft.name if draft else None, "draft_shift": draft.shift_type if draft else None,
                 "conflict": len(chosen[(r.employee, date)]) > 1}
        last = lines[-1] if lines else None
        if (last and all(last[k] == v for k, v in state.items()) and (date - last["to_date"]).days <= 1):
            last["to_date"] = date
        else:
            last = dict(state, employee_name=r.employee_name, group=r.group, from_date=date, to_date=date,
                        registrations=[])
            lines.append(last)
        if r.parent not in last["registrations"]:
            last["registrations"].append(r.parent)
    for line in lines:
        line["days"] = (line["to_date"] - line["from_date"]).days + 1
        line["can_create"] = not (line["assigned"] or line["draft"] or line["conflict"])
    return sorted(lines, key=lambda x: (x["from_date"], x["group"] or "", x["employee"]))


@frappe.whitelist(methods=["POST"])
def create_draft_shift_assignments(from_date=None, to_date=None):
    """"Shifts to Assign" > Create Drafts (Administrator): one DRAFT Shift Assignment per line
    without any Shift Assignment (submitted or draft) on those days. Only the registered days
    are covered. Never submitted here: attendance counts them once someone submits them."""
    _only_administrator()
    created, errors = [], []
    for line in get_ot_shifts_to_assign(from_date, to_date):
        if not line["can_create"]:
            continue
        frappe.db.savepoint("ot_shift_draft")
        try:
            doc = frappe.get_doc({
                "doctype": "Shift Assignment",
                "employee": line["employee"],
                "shift_type": line["shift_type"],
                "company": frappe.db.get_value("Employee", line["employee"], "company"),
                "start_date": line["from_date"],
                "end_date": line["to_date"],
                "status": "Active",
            }).insert()
            doc.add_comment("Info", _("Created from Overtime Registration {0}").format(", ".join(line["registrations"])))
            created.append(doc.name)
        except frappe.ValidationError as e:
            frappe.db.rollback(save_point="ot_shift_draft")
            frappe.clear_last_message()
            errors.append({"employee": line["employee"], "error": frappe.utils.strip_html(str(e))})
    return {"created": created, "errors": errors}


@frappe.whitelist()
def get_ot_maternity_benefits(employees, dates):
	"""Note column of the OT summary table: who finishes the shift early on the OT dates.

	Same rule as the pre-save check (pick_maternity_phase): a phase is listed only when
	the employee actually gets the hour reduction on at least one of `dates` — e.g. a
	pregnant employee without "apply hour reduction" gets no icon. Replaces
	get_maternity_flags (12/11/2026), which flagged the whole pregnancy date range.
	Like get_ot_blocked_employees: no read permission on Employee Maternity needed —
	only employee IDs and phase names are returned.

	Returns {"hours": <hour reduction>, "employees": {employee: [phase, ...]}}.
	"""
	from customize_erpnext.api.employee.employee_utils import pick_maternity_phase

	employees = frappe.parse_json(employees) if isinstance(employees, str) else employees
	dates = frappe.parse_json(dates) if isinstance(dates, str) else dates
	result = {"hours": get_hour_reduction_hours(), "employees": {}}
	if not employees or not dates:
		return result

	for emp, records in load_maternity_records(employees).items():
		phases = []
		for dt in dates:
			status, has_benefit, _rec = pick_maternity_phase(records, dt)
			if has_benefit and status not in phases:
				phases.append(status)
		if phases:
			result["employees"][emp] = phases
	return result


@frappe.whitelist()
def get_ot_blocked_employees(employees, with_info=0):
	"""{employee: reason} — NV KHÔNG được chọn trong dialog "Select Employees for Overtime
	Registration" (user chốt 02/11/2026). Đọc ĐÚNG giá trị đang lưu trên hồ sơ Employee
	Maternity (job 00:10 + mỗi lần lưu giữ chúng cập nhật theo hôm nay), không tính theo ngày:
	  - status = "Maternity Leave"                          → "Maternity Leave"
	  - status = "Pregnant" và overtime_status = "Not Allowed" → "Pregnant"
	with_info=1 → {"blocked": {...như trên}, "info": {employee: "Pregnant" | "Young Child"}}:
	NV vẫn chọn được nhưng dialog hiện nhãn để user biết (mang thai chưa tới tháng 7 /
	chế độ con nhỏ — user 09/12/2026). Mang thai ưu tiên hơn con nhỏ.
	Như `get_ot_maternity_benefits`: không cần quyền đọc Employee Maternity, chỉ trả mã NV + lý do.
	"""
	if isinstance(employees, str):
		employees = frappe.parse_json(employees)
	with_info = frappe.utils.cint(with_info)
	if not employees:
		return {"blocked": {}, "info": {}} if with_info else {}

	blocked, info = {}, {}
	for rec in frappe.get_all(
		"Employee Maternity",
		filters={"employee": ["in", employees], "status": ["in", ["Maternity Leave", "Pregnant", "Young Child"]]},
		fields=["employee", "status", "overtime_status"],
	):
		if rec.status == "Maternity Leave":
			blocked[rec.employee] = "Maternity Leave"
		elif rec.status == "Pregnant" and rec.overtime_status == "Not Allowed":
			blocked.setdefault(rec.employee, "Pregnant")
		elif rec.status == "Pregnant":
			info[rec.employee] = "Pregnant"
		else:
			info.setdefault(rec.employee, "Young Child")
	if not with_info:
		return blocked
	return {"blocked": blocked, "info": {e: r for e, r in info.items() if e not in blocked}}


# Columns of the "Select Employees for Overtime Registration" dialog, and the only ones it filters on
OT_ROSTER_FIELDS = ("name", "employee_name", "custom_group", "department", "custom_section", "status")
OT_ROSTER_FILTERS = ("custom_group", "status", "department", "custom_section")


@frappe.whitelist()
def get_ot_roster(filters):
    """Employees for the "Select Employees" dialog. By design anyone who may create or edit a
    registration can register OT for any employee, so this does not go through Employee read
    permission: since 11/2026 ERPNext (develop) limits users who read Employee only through the
    Employee role to their own record and reportees (`is_limited_to_linked_employee`).
    Returns the dialog's columns only and filters only on them, by plain value."""
    if not (
        frappe.has_permission("Overtime Registration", "create")
        or frappe.has_permission("Overtime Registration", "write")
    ):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    if (
        not isinstance(filters, dict)
        or not filters.get("custom_group")
        or set(filters) - set(OT_ROSTER_FILTERS)
        or not all(isinstance(v, str) for v in filters.values())
    ):
        frappe.throw(_("Invalid employee filters"))
    return frappe.get_all(
        "Employee", filters=filters, fields=list(OT_ROSTER_FIELDS), order_by="name", limit_page_length=500
    )


@frappe.whitelist()
def get_ot_print_history(names):
    """{name: {count, last_on, last_by}} for the registrations among `names` that were printed
    or downloaded as PDF: Frappe writes an Access Log (method "Print") each time. Used to warn
    before deleting one that may already be signed on paper. Logs reach the table every 15
    minutes (deferred insert), so the ones still queued are counted too."""
    if isinstance(names, str):
        names = frappe.parse_json(names)
    names = list(names or [])
    names = frappe.get_list(
        "Overtime Registration", filters={"name": ["in", names]}, pluck="name", limit_page_length=len(names)
    )
    if not names:
        return {}

    logs = frappe.get_all(
        "Access Log",
        filters={"export_from": "Overtime Registration", "reference_document": ["in", names], "method": "Print"},
        fields=["reference_document", "user", "creation"],
        # explicit: Frappe 17 keeps logs in SQLite and there 0 ("no limit") becomes 20 rows
        limit_page_length=100000,
    )
    logs += _queued_print_logs(set(names))

    history = {}
    for log in logs:
        h = history.setdefault(log["reference_document"], {"count": 0, "last": None, "user": None})
        h["count"] += 1
        if h["last"] is None or log["creation"] > h["last"]:
            h["last"], h["user"] = log["creation"], log["user"]
    return {
        name: {
            "count": h["count"],
            "last_on": f"{formatdate(h['last'])} {h['last']:%H:%M}",
            "last_by": get_fullname(h["user"]),
        }
        for name, h in history.items()
    }


def _queued_print_logs(names):
    """Print logs of `names` still waiting in the Access Log deferred-insert queue."""
    from frappe.deferred_insert import queue_prefix

    logs = []
    for raw in frappe.cache.lrange(f"{queue_prefix}Access Log", 0, -1):
        records = json.loads(raw)
        for rec in records if isinstance(records, list) else [records]:
            if (
                rec.get("export_from") == "Overtime Registration"
                and rec.get("reference_document") in names
                and rec.get("method") == "Print"
            ):
                logs.append({
                    "reference_document": rec["reference_document"],
                    "user": rec.get("user"),
                    "creation": get_datetime(rec.get("creation") or rec.get("modified")),
                })
    return logs


def get_owner_only_condition(alias="parent", user=None):
    """SQL condition limiting raw-SQL reads to what the user may open.

    Users whose only read access comes from an "Only If Creator" permission
    (e.g. TIQN Staff / Employee) see the registrations they created plus the
    ones shared with them (the approver share). Any role with unrestricted
    read (HR Manager, TIQN Manager, ...) wins -> no condition.
    """
    user = user or frappe.session.user
    perms = frappe.permissions.get_role_permissions(frappe.get_meta("Overtime Registration"), user=user)
    if not perms.get("read") or "read" not in (perms.get("if_owner") or {}):
        return ""
    u = frappe.db.escape(user)
    return (
        f"({alias}.owner = {u} OR {alias}.name IN ("
        f"SELECT share_name FROM `tabDocShare` WHERE share_doctype = 'Overtime Registration'"
        f" AND `read` = 1 AND (user = {u} OR everyone = 1)))"
    )
