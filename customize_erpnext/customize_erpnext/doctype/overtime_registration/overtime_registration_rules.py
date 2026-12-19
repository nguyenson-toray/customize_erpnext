# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt
"""Overtime Registration: every data rule, written ONCE (server side).

    collect_ot_issues(doc) -> [issue, ...]     runs EVERY rule, never stops at the first one

Used by
- OvertimeRegistration.validate(): throws the "block" issues in ONE message, so the form,
  Data Import, API, Bulk Edit, workflow actions and background jobs are checked the same way
  (warnings are not shown there: the form asked about them before saving);
- precheck_ot() (whitelisted): the form before saving and the "Select Employees" dialog
  (Add Selected) get every issue, warnings included, without saving anything.
The JS never re-implements a rule: it only shows these issues and applies their `fix`.

Issue = {
    "code": "R7", "level": "block" | "warn",
    "rows": [row name, ...],      # rows[0] = the row the fix applies to; [] = the form itself
    "row_keys": ["EMP|YYYY-MM-DD|HH:MM|HH:MM", ...],
    "employee", "employee_name", "date",
    "label": "Row 3 · TIQN-0148 Nguyễn Văn A · 14-12-2026 17:00–19:00",
    "message": safe HTML (user data escaped),
    "fix": None
         | {"type": "delete", "kind": "duplicate" | "covered" | None}
         | {"type": "trim", "kind": "trim", "begin": "HH:MM:SS", "end": "HH:MM:SS"}
         | {"type": "maternity_shift", "adjust_hours", "shift_end", "adjusted_shift_end", ...},
    "others": [{"doc", "idx", "begin", "end"}],   # R9 / R10: rows of the other registrations
}

Rows are matched by their `name` (stable on the client until the form is saved), never by
`idx`: Frappe renumbers idx when a row is removed (OTR-261112-0002).

TEMPORARY - MongoDB -> ERPNext job (to be removed): rows it imports skip the ERP-only rules,
see LEGACY_MARKER, is_legacy_row(), is_legacy_import() and _legacy_trusted(). When the job is
removed, delete those and the `imports` column of RULES.
"""

from collections import namedtuple
from datetime import time, timedelta

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, formatdate, get_time, getdate, nowdate

from customize_erpnext.customize_erpnext.doctype.attendance_calculation_setting.attendance_calculation_setting import (
    get_attendance_settings,
)

BLOCK, WARN = "block", "warn"

# Max OT hours per employee per day, every registration not cancelled counted (user
# 03/12/2026): Monday-Saturday 4h; Sunday and holidays 12h (R12, user 07/12/2026).
MAX_OT_HOURS_WEEKDAY = 4
MAX_OT_HOURS_SUNDAY = 12
# R15 (warning): labour-law limits per employee. R15 is commented out in RULES (07/12/2026)
MAX_OT_HOURS_MONTH = 40
MAX_OT_HOURS_YEAR = 300
# R18: OT dated more than this many days before today can only be registered by HR
MAX_BACKDATE_DAYS = 42
# How many blocking issues validate() lists before "... and N more"
MAX_LISTED_ISSUES = 20


# ── TEMPORARY: rows imported by the MongoDB -> ERPNext job ──────────────────────
LEGACY_MARKER = "Request number:"


def is_legacy_row(row):
    """TEMP: row imported from MongoDB (its reason carries "Request number: ...")."""
    return LEGACY_MARKER in (row.get("reason") or "")


def is_legacy_import(doc):
    """TEMP: registration imported from MongoDB (at least one imported row)."""
    return any(is_legacy_row(d) for d in doc.get("ot_employees") or [])


def _legacy_trusted(doc):
    """TEMP: imported rows skip the ERP-only rules only when the marker really comes from
    the import job: the job saves with ignore_permissions, or the registration was already
    imported before this save. Typing "Request number:" into a reason (form, Data Import,
    API) does not switch the rules off."""
    if not is_legacy_import(doc):
        return False
    if doc.flags.ignore_permissions:
        return True
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    return bool(before and is_legacy_import(before))


# ── small helpers (also imported by overtime_registration.py) ─────────────────────
def get_hour_reduction_hours():
    """Hours the shift end is reduced for maternity benefit (Attendance Calculation Setting)."""
    return flt(get_attendance_settings().hour_reduction_hours)


def maternity_adjusted_end(shift_end):
    """Shift end time (time) reduced by the maternity benefit hours."""
    secs = max(_time_secs(shift_end) - int(round(get_hour_reduction_hours() * 3600)), 0)
    return time(secs // 3600, secs % 3600 // 60)


def max_ot_hours_for(date, rest_day=None):
    """Daily cap: 12h on Sunday / a holiday (pass rest_day), 4h otherwise."""
    if rest_day is None:
        rest_day = getdate(date).weekday() == 6
    return MAX_OT_HOURS_SUNDAY if rest_day else MAX_OT_HOURS_WEEKDAY


def to_seconds(value):
    """time / timedelta / 'H:MM[:SS]' -> seconds since midnight (raises on bad input)."""
    if hasattr(value, "total_seconds"):
        return int(value.total_seconds())
    if isinstance(value, time):
        return _time_secs(value)
    t = get_time(value)
    return t.hour * 3600 + t.minute * 60 + t.second


def merged_hours(intervals):
    """Hours covered by (start, end) second intervals, overlaps counted once."""
    total, cur_start, cur_end = 0, None, None
    for start, end in sorted(i for i in intervals if i[1] > i[0]):
        if cur_end is None or start > cur_end:
            if cur_end is not None:
                total += cur_end - cur_start
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    if cur_end is not None:
        total += cur_end - cur_start
    return total / 3600


def sunday_lunch_break():
    """(start, end) in seconds of the lunch break taken off Sunday overtime: the break of the
    default shift, as attendance does (Sundays always use that shift). None without a break."""
    cfg = get_shift_config(get_attendance_settings().default_shift)
    if not cfg or cfg["break_end"] <= cfg["break_start"]:
        return None
    return _time_secs(cfg["break_start"]), _time_secs(cfg["break_end"])


def row_ot_hours(date, begin, end):
    """Overtime hours of one row, the ONE formula of every total (form, print, reports):
    end - begin, minus the lunch break on Sundays (08:00-17:00 = 8h, same as the approved
    hours of attendance). Monday-Saturday overtime lies outside the shift, nothing is taken off.
    The form script has the same formula (ot_cell_hours), reports in SQL: ot_hours_sql()."""
    b, e = _secs_or_none(begin), _secs_or_none(end)
    if b is None or e is None:
        return 0.0
    secs = e - b
    lunch = sunday_lunch_break() if date and getdate(date).weekday() == 6 else None
    if lunch:
        secs -= max(min(e, lunch[1]) - max(b, lunch[0]), 0)
    return secs / 3600


def ot_hours_sql(alias="detail"):
    """row_ot_hours() as an SQL expression on `tabOvertime Registration Detail` AS alias."""
    b, e = f"TIME_TO_SEC({alias}.begin_time)", f"TIME_TO_SEC({alias}.end_time)"
    secs = f"{e} - {b}"
    lunch = sunday_lunch_break()
    if lunch:
        secs += (f" - IF(WEEKDAY({alias}.date) = 6, "
                 f"GREATEST(LEAST({e}, {int(lunch[1])}) - GREATEST({b}, {int(lunch[0])}), 0), 0)")
    return f"(({secs}) / 3600.0)"


def get_shift_config(shift_type):
    """Shift Type times (time objects) + allow_overtime, cached 5 minutes; None if unknown."""
    if not shift_type:
        return None
    cache_key = f"ot_shift_config:{shift_type}"
    cached = frappe.cache().get_value(cache_key)
    if cached:
        return cached
    shift_doc = frappe.db.get_value(
        "Shift Type", shift_type,
        ["start_time", "end_time", "custom_begin_break_time", "custom_end_break_time", "allow_overtime"],
        as_dict=True,
    )
    if not shift_doc:
        return None

    def as_time(val):
        if val in (None, ""):
            return None
        secs = to_seconds(val)
        return time(secs // 3600 % 24, secs % 3600 // 60)

    start, end = as_time(shift_doc.start_time), as_time(shift_doc.end_time)
    if not start or not end:
        return None
    config = {
        "start": start,
        "end": end,
        "break_start": as_time(shift_doc.custom_begin_break_time) or start,
        "break_end": as_time(shift_doc.custom_end_break_time) or start,
        "allows_ot": bool(shift_doc.allow_overtime) if shift_doc.allow_overtime is not None else True,
    }
    frappe.cache().set_value(cache_key, config, expires_in_sec=300)
    return config


def shift_choices():
    """Shifts that can be chosen on a row = options of Overtime Registration Detail.shift_type."""
    options = frappe.get_meta("Overtime Registration Detail").get_options("shift_type") or ""
    return [o.strip() for o in options.split("\n") if o.strip()]


@frappe.whitelist()
def get_ot_shift_options():
    """Shift field of the form / dialog: is it switched on (Attendance Calculation Setting),
    and the shifts with their hours. Users who register OT cannot read that setting.
    `sunday_break`: [start, end] in minutes, taken off Sunday overtime (row_ot_hours)."""
    sunday_break = [secs // 60 for secs in sunday_lunch_break() or ()]
    if not cint(get_attendance_settings().allow_shift_choice_on_ot):
        return {"enabled": 0, "options": [], "sunday_break": sunday_break}
    options = []
    for shift in shift_choices():
        cfg = get_shift_config(shift)
        if cfg:
            options.append({"shift": shift, "start": _hm(_time_secs(cfg["start"])),
                            "end": _hm(_time_secs(cfg["end"]))})
    return {"enabled": 1, "options": options, "sunday_break": sunday_break}


def load_maternity_records(employees):
    """{employee: [Employee Maternity rows]} in the order pick_maternity_phase() needs
    (same columns / ORDER BY as get_employee_maternity_phase)."""
    if not employees:
        return {}
    rows = frappe.db.sql("""
        SELECT name, employee,
               pregnant_from_date, pregnant_to_date, estimated_due_date,
               maternity_from_date, maternity_to_date,
               youg_child_from_date, youg_child_to_date,
               apply_hour_reduction
        FROM `tabEmployee Maternity`
        WHERE employee IN %(employees)s
        ORDER BY pregnant_from_date DESC, creation DESC
    """, {"employees": list(employees)}, as_dict=1)
    by_emp = {}
    for rec in rows:
        by_emp.setdefault(rec.employee, []).append(rec)
    return by_emp


def maternity_phase_range(status, em):
    """(from_date, to_date) of the phase `status` on Employee Maternity record `em`."""
    if status == "Maternity Leave":
        return em.maternity_from_date, em.maternity_to_date
    if status == "Young Child":
        return em.youg_child_from_date, em.youg_child_to_date
    return em.pregnant_from_date, em.pregnant_to_date or em.estimated_due_date


def _time_secs(t):
    return t.hour * 3600 + t.minute * 60 + t.second


def _secs_or_none(value):
    if value in (None, ""):
        return None
    try:
        return to_seconds(value)
    except Exception:
        return None


def _hm(secs):
    return f"{secs // 3600:02d}:{secs % 3600 // 60:02d}"


def _hms(secs):
    return f"{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}"


def _span(b, e):
    return f"{_hm(b)}–{_hm(e)}"


def _num(hours):
    return "%g" % flt(hours, 2)


def _form_link(name):
    safe = escape_html(name)
    return f'<a href="/app/overtime-registration/{safe}" target="_blank">{safe}</a>'


def _blocks(intervals):
    """Number of separate blocks; touching intervals (17-18, 18-19) join."""
    count, end = 0, None
    for b, e in sorted(intervals):
        if end is None or b > end:
            count += 1
            end = e
        else:
            end = max(end, e)
    return count


def _free_parts(b, e, taken):
    """Parts of [b, e) not covered by any `taken` interval."""
    free = [(b, e)]
    for tb, te in taken:
        nxt = []
        for x, y in free:
            if te <= x or tb >= y:
                nxt.append((x, y))
                continue
            if tb > x:
                nxt.append((x, tb))
            if te < y:
                nxt.append((te, y))
        free = nxt
    return free


def _longest(parts):
    """Longest part, the earlier one on a tie."""
    return max(parts, key=lambda p: (p[1] - p[0], -p[0])) if parts else None


def _overlap_fix(b, e, taken):
    """Fix for a row overlapping `taken`: delete an exact duplicate / a fully covered row,
    otherwise trim it to its longest part that is still free."""
    if any(tb == b and te == e for tb, te in taken):
        return {"type": "delete", "kind": "duplicate"}
    best = _longest(_free_parts(b, e, taken))
    if not best:
        return {"type": "delete", "kind": "covered"}
    return {"type": "trim", "kind": "trim", "begin": _hms(best[0]), "end": _hms(best[1])}


def _zone(w, b, e):
    """Where [b, e) sits against the shift window `w`: pre / lunch / post / None (inside)."""
    if e <= w.start and b < w.start:
        return "pre"
    if w.break_start != w.break_end and b >= w.break_start and e <= w.break_end:
        return "lunch"
    if b >= w.end:
        return "post"
    return None


# ── rows of the registration being checked ────────────────────────────────────────
class _Row:
    """One child row, times as seconds since midnight."""

    __slots__ = ("child", "name", "idx", "employee", "employee_name", "date", "b", "e", "legacy", "preview",
                 "shift_type")

    def __init__(self, child, legacy=False, preview=False):
        self.child = child
        self.name = child.get("name")
        self.idx = child.get("idx")
        self.employee = child.get("employee") or ""
        self.employee_name = child.get("employee_name") or ""
        try:
            self.date = getdate(child.get("date")) if child.get("date") else None
        except Exception:
            self.date = None
        self.b = _secs_or_none(child.get("begin_time"))
        self.e = _secs_or_none(child.get("end_time"))
        self.legacy = legacy
        self.preview = preview
        self.shift_type = (child.get("shift_type") or "").strip()   # chosen in the form

    @property
    def complete(self):
        return bool(self.employee and self.date and self.b is not None and self.e is not None)

    @property
    def key(self):
        times = f"{_hm(self.b)}|{_hm(self.e)}" if self.b is not None and self.e is not None else "|"
        return f"{self.employee}|{self.date or ''}|{times}"


def _label(r):
    parts = [_("Row {0}", context="OT row number").format(r.idx) if r.idx and not r.preview else _("New row")]
    who = f"{r.employee} {r.employee_name}".strip()
    if who:
        parts.append(escape_html(who))
    if r.date:
        when = formatdate(r.date)
        if r.b is not None and r.e is not None:
            when += " " + _span(r.b, r.e)
        parts.append(when)
    return " · ".join(parts)


def _issue(rows, message, fix=None, **extra):
    """Issue about `rows` (rows[0] = the row the fix applies to; [] = the whole form)."""
    rows = list(rows)
    first = rows[0] if rows else None
    issue = {
        "rows": [r.name for r in rows],
        "row_keys": [r.key for r in rows],
        "employee": first.employee if first else None,
        "employee_name": first.employee_name if first else None,
        "date": str(first.date) if first and first.date else None,
        "label": _label(first) if first else "",
        "message": message,
        "fix": fix,
    }
    issue.update(extra)
    return issue


def _employee_label(rows):
    """Label of an issue about several rows of one employee (month / year totals)."""
    first = rows[0]
    who = escape_html(f"{first.employee} {first.employee_name}".strip())
    return who + " · " + (_("1 row") if len(rows) == 1 else _("{0} rows").format(len(rows)))


def _preview_first(rows):
    """Put rows about to be added (dialog preview) first: they take the blame and the fix."""
    return sorted(rows, key=lambda r: not r.preview)


def _by_emp_date(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r.employee, r.date), []).append(r)
    return groups


# ── database access, batched (replaceable in tests: data_factory) ──────────────────
class OTData:
    """Everything the rules read from the database, loaded lazily in batches, once per check."""

    def __init__(self, doc_name, rows):
        self.doc_name = doc_name or "new"
        self.pairs = {(r.employee, r.date) for r in rows}
        self.employees = sorted({r.employee for r in rows})
        self.dates = sorted({r.date for r in rows})
        self._employees = None
        self._assignments = None
        self._maternity = None
        self._windows = {}
        self._holiday_lists = None
        self._holidays = None
        self._others = None
        self._leaves = None
        self._settings = None
        self._row_shifts = {}
        for r in rows:
            if r.shift_type:
                self._row_shifts.setdefault((r.employee, r.date), r.shift_type)

    @property
    def settings(self):
        if self._settings is None:
            self._settings = get_attendance_settings()
        return self._settings

    @property
    def shift_choice_on(self):
        """Attendance Calculation Setting > Allow Choosing Shift on OT Registration."""
        return bool(cint(self.settings.allow_shift_choice_on_ot))

    # employees ------------------------------------------------------------------
    def employee(self, employee):
        """Employee name / company / default shift / joining & relieving dates, or None."""
        if self._employees is None:
            self._employees = {}
            if self.employees:
                for e in frappe.get_all(
                    "Employee", filters={"name": ["in", self.employees]},
                    fields=["name", "employee_name", "company", "default_shift",
                            "date_of_joining", "relieving_date"],
                ):
                    self._employees[e.name] = e
        return self._employees.get(employee)

    # shift + maternity ----------------------------------------------------------
    def shift_type(self, employee, date):
        """Sunday -> default shift; else Shift Assignment, the shift chosen on the row (when
        the setting is on), Employee default shift, default."""
        if date.weekday() == 6:
            return self.settings.default_shift
        return (self.assigned_shift(employee, date) or self.chosen_shift(employee, date)
                or self.default_shift(employee))

    def assigned_shift(self, employee, date):
        """Shift Assignment (submitted) covering that date, or None."""
        if self._assignments is None:
            self._load_assignments()
        return self._assignments.get((employee, date))

    def chosen_shift(self, employee, date):
        """Shift chosen in this registration, None when the setting is off or not a choice."""
        shift = self._row_shifts.get((employee, date)) if self.shift_choice_on else None
        return shift if shift and shift in shift_choices() else None

    def default_shift(self, employee):
        return (self.employee(employee) or {}).get("default_shift") or self.settings.default_shift

    def _load_assignments(self):
        self._assignments = {}
        if not self.employees:
            return
        # No status filter: HRMS marks expired assignments "Inactive", still valid for their dates
        rows = frappe.db.sql("""
            SELECT employee, shift_type, start_date, end_date
            FROM `tabShift Assignment`
            WHERE employee IN %(employees)s AND docstatus = 1
              AND start_date <= %(max_date)s
              AND (end_date IS NULL OR end_date >= %(min_date)s)
            ORDER BY start_date DESC, creation DESC
        """, {"employees": self.employees, "min_date": self.dates[0], "max_date": self.dates[-1]},
            as_dict=1)
        by_emp = {}
        for a in rows:
            by_emp.setdefault(a.employee, []).append(a)
        for employee, date in self.pairs:
            for a in by_emp.get(employee, []):   # newest first
                if getdate(a.start_date) <= date and (a.end_date is None or date <= getdate(a.end_date)):
                    self._assignments[(employee, date)] = a.shift_type
                    break

    def maternity(self, employee, date):
        """{status, from_date, to_date} when the employee gets the hour reduction that day."""
        from customize_erpnext.api.employee.employee_utils import pick_maternity_phase

        if self._maternity is None:
            self._maternity = load_maternity_records(self.employees)
        records = self._maternity.get(employee)
        if not records:
            return None
        status, has_benefit, rec = pick_maternity_phase(records, date)
        if not has_benefit:
            return None
        from_date, to_date = maternity_phase_range(status, rec)
        return frappe._dict(status=status, from_date=from_date, to_date=to_date)

    def window(self, employee, date):
        """Shift times of that day in seconds; `end` already reduced for maternity."""
        key = (employee, date)
        if key not in self._windows:
            self._windows[key] = self._make_window(employee, date)
        return self._windows[key]

    def _make_window(self, employee, date):
        shift_type = self.shift_type(employee, date)
        cfg = get_shift_config(shift_type)
        if not cfg:
            return None
        normal_end = _time_secs(cfg["end"])
        mat = self.maternity(employee, date)
        reduction = int(round(get_hour_reduction_hours() * 3600)) if mat else 0
        return frappe._dict(
            shift_type=shift_type, allows_ot=cfg["allows_ot"],
            start=_time_secs(cfg["start"]), end=normal_end - reduction, normal_end=normal_end,
            break_start=_time_secs(cfg["break_start"]), break_end=_time_secs(cfg["break_end"]),
            maternity=mat, reduction_hours=reduction / 3600,
        )

    # rest days ------------------------------------------------------------------
    def rest_day(self, employee, date):
        """"Sunday", "Holiday" (employee's holiday list on that date) or None."""
        if date.weekday() == 6:
            return "Sunday"
        if self._holidays is None:
            self._load_holidays()
        holiday_list = self._holiday_lists.get((employee, date))
        return "Holiday" if holiday_list and (holiday_list, date) in self._holidays else None

    def _load_holidays(self):
        self._holiday_lists, self._holidays = {}, set()
        if not self.pairs:
            return
        companies = {e: (self.employee(e) or {}).get("company") for e in self.employees}
        try:
            # HRMS: Holiday List Assignment (employee first, then company) as on the date
            from hrms.utils.holiday_list import (
                get_holiday_list_assignments,
                resolve_holiday_list_assignment,
            )
        except ImportError:
            defaults = {c: frappe.db.get_value("Company", c, "default_holiday_list")
                        for c in set(companies.values()) if c}
            for employee, date in self.pairs:
                self._holiday_lists[(employee, date)] = defaults.get(companies.get(employee))
        else:
            assignments = get_holiday_list_assignments(
                list(self.employees) + [c for c in set(companies.values()) if c])
            for employee, date in self.pairs:
                a = resolve_holiday_list_assignment(
                    assignments.get(employee, []), assignments.get(companies.get(employee), []), date)
                self._holiday_lists[(employee, date)] = a.holiday_list if a else None
        lists = sorted({hl for hl in self._holiday_lists.values() if hl})
        if lists:
            for h in frappe.db.sql("""
                SELECT parent, holiday_date FROM `tabHoliday`
                WHERE parent IN %(lists)s AND holiday_date IN %(dates)s
            """, {"lists": lists, "dates": self.dates}, as_dict=1):
                self._holidays.add((h.parent, getdate(h.holiday_date)))

    # other registrations ----------------------------------------------------------
    def _other_rows_query(self, date_condition, values):
        return frappe.db.sql(f"""
            SELECT child.parent, child.idx, child.employee, child.date,
                   child.begin_time, child.end_time
            FROM `tabOvertime Registration Detail` AS child
            JOIN `tabOvertime Registration` AS parent ON parent.name = child.parent
            WHERE child.employee IN %(employees)s AND {date_condition}
              AND parent.name != %(name)s
              AND parent.docstatus < 2
              AND IFNULL(parent.workflow_state, '') != 'Rejected'
              AND child.begin_time IS NOT NULL AND child.end_time IS NOT NULL
            ORDER BY child.date, child.begin_time
        """, dict(values, employees=self.employees, name=self.doc_name), as_dict=1)

    @staticmethod
    def _other_row(r):
        b, e = _secs_or_none(r.begin_time), _secs_or_none(r.end_time)
        if b is None or e is None or b >= e:
            return None
        return frappe._dict(parent=r.parent, idx=r.idx, employee=r.employee,
                            date=getdate(r.date), b=b, e=e)

    def others(self, employee, date):
        """Rows of OTHER registrations (not cancelled / rejected) for that employee and day."""
        if self._others is None:
            self._others = {}
            if self.employees:
                for r in self._other_rows_query("child.date IN %(dates)s", {"dates": self.dates}):
                    row = self._other_row(r)
                    if row:
                        self._others.setdefault((row.employee, row.date), []).append(row)
        return self._others.get((employee, date), [])

    def others_between(self, date_from, date_to):
        """Rows of OTHER registrations of these employees between two dates (R15)."""
        if not self.employees:
            return []
        rows = self._other_rows_query("child.date BETWEEN %(date_from)s AND %(date_to)s",
                                      {"date_from": date_from, "date_to": date_to})
        return [row for row in map(self._other_row, rows) if row]

    # leave --------------------------------------------------------------------------
    def leaves(self, employee):
        """Approved Leave Applications of the employee overlapping the checked dates."""
        if self._leaves is None:
            self._leaves = {}
            if self.employees:
                for lv in frappe.db.sql("""
                    SELECT name, employee, leave_type, from_date, to_date, half_day, half_day_date
                    FROM `tabLeave Application`
                    WHERE employee IN %(employees)s AND docstatus = 1 AND status = 'Approved'
                      AND from_date <= %(max_date)s AND to_date >= %(min_date)s
                """, {"employees": self.employees, "min_date": self.dates[0],
                      "max_date": self.dates[-1]}, as_dict=1):
                    self._leaves.setdefault(lv.employee, []).append(lv)
        return self._leaves.get(employee, [])


# ── the check context ──────────────────────────────────────────────────────────────
class _Ctx:
    def __init__(self, doc, action, data_factory=None, preview_names=None, today=None, is_hr=None):
        self.doc = doc
        self.action = action
        self.today = getdate(today or nowdate())
        self._is_hr = is_hr
        preview_names = set(preview_names or ())
        trusted = _legacy_trusted(doc)
        parsed = [
            _Row(child, legacy=trusted and is_legacy_row(child), preview=child.get("name") in preview_names)
            for child in doc.get("ot_employees") or []
        ]
        complete = [r for r in parsed if r.complete]
        self.data = (data_factory or OTData)(doc.get("name"), complete)

        self.incomplete, self.unknown, self.bad_order, self.rows = [], [], [], []
        for r in parsed:
            if not r.complete:
                self.incomplete.append(r)
                continue
            info = self.data.employee(r.employee)
            if not info:
                self.unknown.append(r)   # validate() drops these rows before the rules run
                continue
            r.employee_name = r.employee_name or info.get("employee_name") or ""
            if r.b >= r.e:
                self.bad_order.append(r)
                continue
            self.rows.append(r)
        self.erp_rows = [r for r in self.rows if not r.legacy]

    @property
    def is_hr(self):
        if self._is_hr is None:
            from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration import (
                can_edit_synced,
            )
            self._is_hr = can_edit_synced()
        return self._is_hr

    def form_rows(self, employee, date):
        """Every complete row of this registration for that employee and day."""
        return [r for r in self.rows if r.employee == employee and r.date == date]


# ── the rules ──────────────────────────────────────────────────────────────────────
def _r1_required(ctx, rows):
    for r in ctx.incomplete:
        yield _issue([r], _("Employee, Date, Begin Time and End Time are required"))


def _r2_time_order(ctx, rows):
    for r in ctx.bad_order:
        yield _issue([r], _("Begin Time {0} must be before End Time {1}").format(_hm(r.b), _hm(r.e)))


def _r3_unknown_employee(ctx, rows):
    for r in ctx.unknown:
        yield _issue([r], _("Employee {0} does not exist, this row will be removed when saving").format(
            escape_html(r.employee)), fix={"type": "delete", "kind": None})


def _r4_overlap_in_form(ctx, rows):
    for group in _by_emp_date(rows).values():
        earlier = []
        for r in sorted(group, key=lambda x: (x.preview, x.idx or 0)):
            hits = [o for o in earlier if r.b < o.e and o.b < r.e]
            if hits:
                fix = _overlap_fix(r.b, r.e, [(o.b, o.e) for o in hits])
                spans = ", ".join(_span(o.b, o.e) for o in hits)
                message = (_("Same time as another row of this employee on this day ({0})")
                           if fix["kind"] == "duplicate"
                           else _("Overlaps another row of this employee on this day ({0})")).format(spans)
                yield _issue([r] + hits, message, fix=fix)
            earlier.append(r)


def _r6_shift_without_ot(ctx, rows):
    for r in rows:
        if ctx.data.rest_day(r.employee, r.date):
            continue
        w = ctx.data.window(r.employee, r.date)
        if w and not w.allows_ot:
            yield _issue([r], _("Shift {0} does not allow overtime").format(escape_html(w.shift_type)),
                         fix={"type": "delete", "kind": None})


def _r7_inside_shift(ctx, rows):
    for r in rows:
        if ctx.data.rest_day(r.employee, r.date):
            continue
        w = ctx.data.window(r.employee, r.date)
        if not w or not w.allows_ot or _zone(w, r.b, r.e):
            continue
        has_lunch = w.break_start != w.break_end
        allowed = [(0, w.start), (w.end, 24 * 3600)] + ([(w.break_start, w.break_end)] if has_lunch else [])
        parts = [(max(r.b, a), min(r.e, z)) for a, z in allowed if max(r.b, a) < min(r.e, z)]
        best = _longest(parts)
        fix = ({"type": "trim", "kind": "trim", "begin": _hms(best[0]), "end": _hms(best[1])}
               if best else {"type": "delete", "kind": None})
        if has_lunch:
            message = _("Inside the working hours of shift {0} ({1}–{2}). Overtime must end by {1}, "
                        "fit in the lunch break {3}–{4} or start from {2}").format(
                escape_html(w.shift_type), _hm(w.start), _hm(w.end), _hm(w.break_start), _hm(w.break_end))
        else:
            message = _("Inside the working hours of shift {0} ({1}–{2}). Overtime must end by {1} "
                        "or start from {2}").format(escape_html(w.shift_type), _hm(w.start), _hm(w.end))
        yield _issue([r], message, fix=fix)


def _r8_continuous_in_form(ctx, rows):
    """Same day in this form: at most one block before the shift and one after it, each
    continuous (lunch-break OT is not constrained, as before)."""
    for (employee, date), group in _by_emp_date(rows).items():
        if len(group) < 2:
            continue
        w = ctx.data.window(employee, date)
        if not w:
            continue
        for side in ("pre", "post"):
            side_rows = sorted((r for r in group if _zone(w, r.b, r.e) == side), key=lambda x: (x.b, x.e))
            for prev, cur in zip(side_rows, side_rows[1:]):
                if cur.b <= prev.e:
                    continue   # touching = continuous; overlapping = R4
                message = (_("Overtime before the shift must be one continuous block (gap {0}–{1})")
                           if side == "pre"
                           else _("Overtime after the shift must be one continuous block (gap {0}–{1})")
                           ).format(_hm(prev.e), _hm(cur.b))
                yield _issue(_preview_first([cur, prev]), message)


def _other_refs(others):
    return [{"doc": o.parent, "idx": o.idx, "begin": _hms(o.b), "end": _hms(o.e)} for o in others]


def _r9_overlap_other_forms(ctx, rows):
    for r in rows:
        hits = [o for o in ctx.data.others(r.employee, r.date) if r.b < o.e and o.b < r.e]
        if not hits:
            continue
        where = "; ".join(_("{0} row {1}: {2}").format(_form_link(o.parent), o.idx, _span(o.b, o.e))
                          for o in hits)
        yield _issue([r], _("Already registered in {0}").format(where),
                     fix=_overlap_fix(r.b, r.e, [(o.b, o.e) for o in hits]), others=_other_refs(hits))


def _r10_continuous_other_forms(ctx, rows):
    """Before / after the shift, this form's OT and the OT of other registrations must form
    one continuous block (checked on the merged blocks, so 17-19 elsewhere + 19-20, 20-21
    here passes)."""
    for (employee, date), group in _by_emp_date(rows).items():
        others = ctx.data.others(employee, date)
        w = ctx.data.window(employee, date) if others else None
        if not w:
            continue
        mine_all = ctx.form_rows(employee, date)
        for side in ("pre", "post"):
            targets = [r for r in group if _zone(w, r.b, r.e) == side]
            other_side = [o for o in others if _zone(w, o.b, o.e) == side]
            if not targets or not other_side:
                continue
            mine = [(r.b, r.e) for r in mine_all if _zone(w, r.b, r.e) == side]
            theirs = [(o.b, o.e) for o in other_side]
            if _blocks(mine + theirs) <= max(_blocks(mine), _blocks(theirs)):
                continue
            where = ", ".join(f"{_form_link(o.parent)} ({_span(o.b, o.e)})" for o in other_side)
            message = (_("Not continuous with the overtime before the shift already registered in {0}. "
                         "It must be one continuous block")
                       if side == "pre"
                       else _("Not continuous with the overtime after the shift already registered in {0}. "
                              "It must be one continuous block")).format(where)
            yield _issue(_preview_first(targets), message, others=_other_refs(other_side))


def _r11_daily_cap(ctx, rows):
    for (employee, date), group in sorted(_by_emp_date(rows).items(), key=lambda kv: (kv[0][1], kv[0][0])):
        others = ctx.data.others(employee, date)
        intervals = [(r.b, r.e) for r in ctx.form_rows(employee, date)] + [(o.b, o.e) for o in others]
        total = merged_hours(intervals)
        rest = ctx.data.rest_day(employee, date)
        limit = max_ot_hours_for(date, rest_day=bool(rest))
        if total <= limit + 1e-6:
            continue
        message = (_("{0}h of overtime on this day, maximum {1}h on Sundays and holidays") if rest
                   else _("{0}h of overtime on this day, maximum {1}h from Monday to Saturday")
                   ).format(_num(total), limit)
        if others:
            names = sorted({o.parent for o in others})
            message += " " + _("(including {0})").format(", ".join(_form_link(n) for n in names))
        yield _issue(_preview_first(group), message)


def _r13_employment(ctx, rows):
    for r in rows:
        info = ctx.data.employee(r.employee) or {}
        relieving, joining = info.get("relieving_date"), info.get("date_of_joining")
        # relieving_date = first day off (user 07/12/2026)
        if relieving and r.date >= getdate(relieving):
            yield _issue([r], _("The employee has left the company since {0}").format(formatdate(relieving)),
                         fix={"type": "delete", "kind": None})
        elif joining and r.date < getdate(joining):
            yield _issue([r], _("The employee only joins the company on {0}").format(formatdate(joining)),
                         fix={"type": "delete", "kind": None})


def _r14_on_leave(ctx, rows):
    for r in rows:
        for lv in ctx.data.leaves(r.employee):
            if not (getdate(lv.from_date) <= r.date <= getdate(lv.to_date)):
                continue
            # half_day: only half_day_date is a half day (the single day when from = to)
            if lv.half_day and getdate(lv.half_day_date or lv.from_date) == r.date:
                continue
            yield _issue([r], _("Approved full-day leave on this day ({0})").format(escape_html(lv.leave_type)),
                         fix={"type": "delete", "kind": None})
            break


def _r15_period_hours(ctx, rows):
    """Per employee: more than 40h in a month / 300h in a year, this form and every other
    registration not cancelled (overlaps counted once). Only the months / years this form
    adds OT to are reported.

    Commented out in RULES since 07/12/2026 (user request); kept to switch it back on."""
    months = {(r.employee, r.date.year, r.date.month) for r in rows}
    if not months:
        return
    years = sorted({y for _e, y, _m in months})
    by_day = {}
    for o in ctx.data.others_between(getdate(f"{years[0]}-01-01"), getdate(f"{years[-1]}-12-31")):
        by_day.setdefault((o.employee, o.date), []).append((o.b, o.e))
    for r in ctx.rows:
        by_day.setdefault((r.employee, r.date), []).append((r.b, r.e))
    month_total, year_total = {}, {}
    for (employee, date), intervals in by_day.items():
        hours = merged_hours(intervals)
        month_total[(employee, date.year, date.month)] = month_total.get((employee, date.year, date.month), 0) + hours
        year_total[(employee, date.year)] = year_total.get((employee, date.year), 0) + hours

    for employee, year, month in sorted(months, key=lambda k: (k[1], k[2], k[0])):
        total = month_total.get((employee, year, month), 0)
        if total > MAX_OT_HOURS_MONTH + 1e-6:
            mine = [r for r in rows if r.employee == employee and (r.date.year, r.date.month) == (year, month)]
            yield _issue(mine, _("{0}h of overtime in {1}, above {2}h per month").format(
                _num(total), f"{month:02d}/{year}", MAX_OT_HOURS_MONTH), label=_employee_label(mine))
    for employee, year in sorted({(e, y) for e, y, _m in months}, key=lambda k: (k[1], k[0])):
        total = year_total.get((employee, year), 0)
        if total > MAX_OT_HOURS_YEAR + 1e-6:
            mine = [r for r in rows if r.employee == employee and r.date.year == year]
            yield _issue(mine, _("{0}h of overtime in {1}, above {2}h per year").format(
                _num(total), year, MAX_OT_HOURS_YEAR), label=_employee_label(mine))


def _r16_reason(ctx, rows):
    """Common reason: validate() fills it from the rows' reasons first, so it only blocks
    when the form and every row have no reason."""
    from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration import (
        summarize_row_reasons,
    )

    if not rows:
        return
    if (ctx.doc.get("reason") or "").strip() or summarize_row_reasons(ctx.doc.get("ot_employees")):
        return
    yield _issue([], _("Reason is required"))


def _r17_maternity_start(ctx, rows):
    """Pregnant / young child / maternity leave with the hour reduction: the shift ends early,
    OT starting at the NORMAL shift end should move back (2 ways, chosen in the form)."""
    for r in rows:
        if ctx.data.rest_day(r.employee, r.date):
            continue
        w = ctx.data.window(r.employee, r.date)
        if not w or not w.maternity or r.b != w.normal_end or w.end == w.normal_end:
            continue
        m = w.maternity
        yield _issue([r], _("Shift ends at {0} instead of {1} (maternity benefit), so overtime "
                            "should start at {0}").format(_hm(w.end), _hm(w.normal_end)),
                     fix={
                         "type": "maternity_shift",
                         "adjust_hours": w.reduction_hours,
                         "shift_type": w.shift_type,
                         "shift_end": _hm(w.normal_end),
                         "adjusted_shift_end": _hm(w.end),
                         "benefit_status": m.status,   # English key, the client translates
                         "from_date": formatdate(m.from_date) if m.from_date else "",
                         "to_date": formatdate(m.to_date) if m.to_date else "",
                     })


def _r18_backdated(ctx, rows):
    oldest = ctx.today - timedelta(days=MAX_BACKDATE_DAYS)
    if not any(r.date < oldest for r in rows) or ctx.is_hr:
        return
    for r in rows:
        if r.date < oldest:
            yield _issue([r], _("More than {0} days ago: only HR can register overtime this far back").format(
                MAX_BACKDATE_DAYS), fix={"type": "delete", "kind": None})


def _rows_label(rows):
    """Label of an issue about many rows: the row itself, else "N employees · M rows"."""
    if len(rows) == 1:
        return _label(rows[0])
    employees = len({r.employee for r in rows})
    if employees == 1:
        return _employee_label(rows)
    return _("{0} employees").format(employees) + " · " + _("{0} rows").format(len(rows))


def _chosen_rows(rows):
    """Rows with a chosen shift; Sundays always use the default shift, so they are left out."""
    return [r for r in rows if r.shift_type and r.date.weekday() != 6]


def _r20_two_shifts(ctx, rows):
    """One employee has one shift a day."""
    for group in _by_emp_date(_chosen_rows(rows)).values():
        shifts = sorted({r.shift_type for r in group})
        if len(shifts) > 1:
            yield _issue(_preview_first(group), _("Two different shifts chosen on the same day ({0}). "
                                                  "Choose one shift").format(escape_html(", ".join(shifts))))


def _r21_shift_not_assigned_one(ctx, rows):
    """The chosen shift is not the assigned one: the assignment is used."""
    groups = {}
    for r in _chosen_rows(rows):
        assigned = ctx.data.assigned_shift(r.employee, r.date)
        if assigned and assigned != r.shift_type:
            groups.setdefault((r.shift_type, assigned), []).append(r)
    for (chosen, assigned), hit in sorted(groups.items()):
        yield _issue(hit, _("{0} is chosen but HR assigned {1}: the overtime is checked and counted with {1}").format(
            escape_html(chosen), escape_html(assigned)), label=_rows_label(hit))


def _r22_shift_to_assign(ctx, rows):
    """Chosen shift without any Shift Assignment: attendance would still use the default shift."""
    groups = {}
    for r in _chosen_rows(rows):
        if ctx.data.assigned_shift(r.employee, r.date):
            continue
        default = ctx.data.default_shift(r.employee)
        if default != r.shift_type:
            groups.setdefault((r.shift_type, default), []).append(r)
    for (chosen, default), hit in sorted(groups.items()):
        yield _issue(hit, _("{0} is not assigned in the system yet. HR must assign it, otherwise attendance uses "
                            "shift {1} and this overtime may not be counted").format(
            escape_html(chosen), escape_html(default)), label=_rows_label(hit))


def _rule_titles():
    """Short name of each rule (summary of the pre-save check, grouped by rule)."""
    return {
        "R1": _("Missing information"),
        "R2": _("Begin time after end time"),
        "R3": _("Employee not found"),
        "R4": _("Overlaps another row"),
        "R6": _("Shift without overtime"),
        "R7": _("Inside working hours"),
        "R8": _("Not one continuous block"),
        "R9": _("Already registered in another form"),
        "R10": _("Not continuous with another form"),
        "R11": _("Above the daily limit"),
        "R13": _("Not working at the company"),
        "R14": _("On leave"),
        "R15": _("Above the monthly / yearly hours"),
        "R16": _("Reason is required"),
        "R17": _("Maternity: shift ends early"),
        "R18": _("Too far back"),
        "R20": _("Two shifts on one day"),
        "R21": _("Different from the assigned shift"),
        "R22": _("Shift not assigned yet"),
    }


_Rule = namedtuple("_Rule", "code level check on_submit imports")

# Order = order shown to the user. on_submit=False: skipped when submitting (comparisons with
# other registrations). imports=True: also checks rows imported from MongoDB (TEMP).
RULES = (
    _Rule("R1", BLOCK, _r1_required, True, True),
    _Rule("R2", BLOCK, _r2_time_order, True, True),
    _Rule("R3", WARN, _r3_unknown_employee, True, True),
    _Rule("R4", BLOCK, _r4_overlap_in_form, True, True),
    _Rule("R6", BLOCK, _r6_shift_without_ot, True, True),
    _Rule("R7", BLOCK, _r7_inside_shift, True, False),
    _Rule("R8", BLOCK, _r8_continuous_in_form, True, True),
    _Rule("R9", BLOCK, _r9_overlap_other_forms, False, False),
    _Rule("R10", BLOCK, _r10_continuous_other_forms, False, False),
    _Rule("R11", BLOCK, _r11_daily_cap, True, False),
    _Rule("R13", BLOCK, _r13_employment, True, False),
    _Rule("R16", BLOCK, _r16_reason, True, False),
    _Rule("R18", BLOCK, _r18_backdated, True, False),
    _Rule("R14", WARN, _r14_on_leave, True, False),
    # R15 (> 40h/month, > 300h/year) commented out 07/12/2026 at the user's request: the
    # warning showed on almost every registration. Remove the "# " to switch it back on.
    # _Rule("R15", WARN, _r15_period_hours, True, False),
    _Rule("R17", WARN, _r17_maternity_start, True, False),
    _Rule("R20", BLOCK, _r20_two_shifts, True, False),
    _Rule("R21", WARN, _r21_shift_not_assigned_one, True, False),
    _Rule("R22", WARN, _r22_shift_to_assign, True, False),
)

# Only checked when Attendance Calculation Setting > Allow Choosing Shift on OT Registration is on
SHIFT_CHOICE_RULES = {"R20", "R21", "R22"}


@frappe.whitelist()
def get_ot_rule_summary():
    """Rules tab of the list's Help dialog: which rules are switched on (RULES, in order) and
    the limits they use, so the help text follows the code (e.g. R15 commented out)."""
    shift_choice = cint(get_attendance_settings().allow_shift_choice_on_ot)
    return {
        "rules": [{"code": r.code, "level": r.level} for r in RULES
                  if shift_choice or r.code not in SHIFT_CHOICE_RULES],
        "limits": {
            "weekday": MAX_OT_HOURS_WEEKDAY,
            "rest_day": MAX_OT_HOURS_SUNDAY,
            "month": MAX_OT_HOURS_MONTH,
            "year": MAX_OT_HOURS_YEAR,
            "backdate_days": MAX_BACKDATE_DAYS,
        },
    }


def collect_ot_issues(doc, action="save", include_warnings=True, preview_names=None,
                      data_factory=None, today=None, is_hr=None):
    """Run every rule on `doc` (saved or not) and return all issues, blocking ones first.

    action: "save" | "submit" (submit skips the comparisons with other registrations).
    preview_names: names of rows about to be added from the dialog (they take the blame).
    data_factory / today / is_hr: for tests.
    """
    ctx = _Ctx(doc, action, data_factory=data_factory, preview_names=preview_names,
               today=today, is_hr=is_hr)
    issues = []
    titles = _rule_titles()
    for rule in RULES:
        if rule.level == WARN and not include_warnings:
            continue
        if action == "submit" and not rule.on_submit:
            continue
        if rule.code in SHIFT_CHOICE_RULES and not ctx.data.shift_choice_on:
            continue
        rows = ctx.rows if rule.imports else ctx.erp_rows
        for issue in rule.check(ctx, rows) or ():
            issue["code"], issue["level"], issue["title"] = rule.code, rule.level, titles.get(rule.code, rule.code)
            issues.append(issue)
    issues.sort(key=lambda i: i["level"] != BLOCK)   # stable: rule order kept inside each level
    return issues


def throw_blocking_issues(issues):
    """One error listing every blocking issue (at most MAX_LISTED_ISSUES + "... and N more")."""
    blocking = [i for i in issues if i["level"] == BLOCK]
    if not blocking:
        return
    lines = [(f"<b>{i['label']}</b>: " if i.get("label") else "") + i["message"] for i in blocking]
    shown = lines[:MAX_LISTED_ISSUES]
    more = len(lines) - len(shown)
    frappe.throw(
        _("Please fix the following before saving:")
        + "<ul><li>" + "</li><li>".join(shown) + "</li></ul>"
        + (_("... and {0} more").format(more) if more > 0 else ""),
        title=_("Cannot save overtime registration"),
    )


@frappe.whitelist()
def precheck_ot(doc, preview_rows=None):
    """Issues of the form as it is on screen (not saved), plus `preview_rows`: cells the
    "Select Employees" dialog is about to add (each with a temporary unique `name`).
    Same rules as validate(), warnings included. Nothing is saved."""
    doc = frappe.parse_json(doc) if isinstance(doc, str) else dict(doc or {})
    preview_rows = frappe.parse_json(preview_rows) if isinstance(preview_rows, str) else (preview_rows or [])
    doc["doctype"] = "Overtime Registration"
    for row in doc.get("ot_employees") or []:
        row["doctype"] = "Overtime Registration Detail"

    reg = frappe.get_doc(doc)
    name = doc.get("name")
    if not doc.get("__islocal") and name and frappe.db.exists("Overtime Registration", name):
        saved = frappe.get_doc("Overtime Registration", name)
        saved.check_permission("write")
        reg._doc_before_save = saved   # legacy-import check compares with the saved version
    else:
        frappe.has_permission("Overtime Registration", "create", throw=True)

    preview_names = []
    for row in preview_rows:
        row = dict(row, doctype="Overtime Registration Detail")
        if not row.get("name"):
            continue
        preview_names.append(row["name"])
        reg.append("ot_employees", row)

    return {"issues": collect_ot_issues(reg, action="save", preview_names=preview_names)}


def audit_saved_registrations(limit=None):
    """bench execute: blocking rules a plain re-save would hit today, on every registration
    created in ERPNext that can still be saved (docstatus 0). Read only.

        bench --site <site> execute customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules.audit_saved_registrations
    """
    from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration import (
        can_edit_synced,
    )

    names = frappe.get_all("Overtime Registration", filters={"docstatus": 0}, pluck="name",
                           order_by="creation desc", limit=limit or 0)
    per_code, per_form = {}, {}
    for name in names:
        doc = frappe.get_doc("Overtime Registration", name)
        if is_legacy_import(doc):
            continue
        # as if the creator opened it and pressed Save (R18 lets HR through)
        for issue in collect_ot_issues(doc, include_warnings=False, is_hr=can_edit_synced(doc.owner)):
            per_code[issue["code"]] = per_code.get(issue["code"], 0) + 1
            per_form.setdefault(name, []).append(f"{issue['code']} {issue['label']}: {issue['message']}")
    print(f"Checked {len(names)} registrations, {len(per_form)} would be blocked")
    for code in sorted(per_code, key=lambda c: int(c[1:])):
        print(f"  {code}: {per_code[code]} issue(s)")
    for name, lines in per_form.items():
        print(f"\n{name}")
        for line in lines[:10]:
            print("   ", frappe.utils.strip_html(line))
        if len(lines) > 10:
            print(f"    ... and {len(lines) - 10} more")
    return {"blocked_forms": len(per_form), "per_code": per_code}
