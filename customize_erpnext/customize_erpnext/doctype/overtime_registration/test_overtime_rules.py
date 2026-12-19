# Copyright (c) 2026, IT Team - TIQN and Contributors
# See license.txt
"""Unit tests of overtime_registration_rules.py, one block per rule.

Nothing is written to the database: the registration is built with frappe.get_doc() (not
inserted) and the rules read shifts / holidays / other registrations from FakeData instead
of the database.

    bench --site <site> run-tests --module customize_erpnext.customize_erpnext.doctype.overtime_registration.test_overtime_rules
"""

import unittest
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import getdate

from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import (
    OTData,
    RULES,
    collect_ot_issues,
    row_ot_hours,
    throw_blocking_issues,
)

# R15 (month / year hours) is commented out in RULES since 07/12/2026
R15_ON = any(rule.code == "R15" for rule in RULES)

H = 3600
TODAY = getdate("2026-12-07")
SUNDAY = "2026-12-13"
MONDAY = "2026-12-14"
TUESDAY = "2026-12-15"
HOLIDAY = "2026-12-16"      # a Wednesday, holiday in FakeData

EMP = "EMP-A"
EMP2 = "EMP-B"


def window(**kw):
    """Day shift 08:00-17:00, lunch 12:00-13:00 (seconds)."""
    w = frappe._dict(shift_type="Day", allows_ot=True, start=8 * H, end=17 * H, normal_end=17 * H,
                     break_start=12 * H, break_end=13 * H, maternity=None, reduction_hours=0)
    w.update(kw)
    return w


MATERNITY = window(end=16 * H, reduction_hours=1,
                   maternity=frappe._dict(status="Young Child", from_date=getdate("2026-06-01"),
                                          to_date=getdate("2027-05-31")))


def other(parent, date, b, e, employee=EMP, idx=1):
    return frappe._dict(parent=parent, idx=idx, employee=employee, date=getdate(date), b=b * H, e=e * H)


class FakeData:
    shift_choice_on = False

    def __init__(self, employees=None, windows=None, holidays=(), others=(), leaves=None):
        self.employees = employees or {
            EMP: frappe._dict(employee_name="Nguyen Van A", relieving_date=None, date_of_joining=None),
            EMP2: frappe._dict(employee_name="Tran Thi B", relieving_date=None, date_of_joining=None),
        }
        self.windows = windows or {}
        self.holidays = {getdate(d) for d in holidays}
        self.other_rows = list(others)
        self.leave_rows = leaves or {}

    def __call__(self, doc_name, rows):   # used as data_factory
        return self

    def employee(self, employee):
        return self.employees.get(employee)

    def window(self, employee, date):
        return self.windows.get((employee, str(date)), self.windows.get(employee, window()))

    def rest_day(self, employee, date):
        if date.weekday() == 6:
            return "Sunday"
        return "Holiday" if date in self.holidays else None

    def others(self, employee, date):
        return [o for o in self.other_rows if o.employee == employee and o.date == date]

    def others_between(self, date_from, date_to):
        return [o for o in self.other_rows if date_from <= o.date <= date_to]

    def leaves(self, employee):
        return self.leave_rows.get(employee, [])


def row(begin, end, date=MONDAY, employee=EMP, reason="SX", **kw):
    return dict(employee=employee, date=date, begin_time=begin, end_time=end, reason=reason, **kw)


def make_doc(rows, reason="SX", name="OTR-TEST-0001"):
    return frappe.get_doc({
        "doctype": "Overtime Registration",
        "name": name,
        "reason": reason,
        "ot_employees": [
            dict(r, doctype="Overtime Registration Detail", name=r.get("name") or f"row-{i}", idx=i)
            for i, r in enumerate(rows, start=1)
        ],
    })


def check(rows, data=None, action="save", is_hr=False, reason="SX", doc=None, preview=None):
    doc = doc or make_doc(rows, reason=reason)
    return collect_ot_issues(doc, action=action, data_factory=data or FakeData(), today=TODAY,
                             is_hr=is_hr, preview_names=preview)


def codes(issues, level=None):
    return [i["code"] for i in issues if level is None or i["level"] == level]


class ShiftData(OTData):
    """Real shift resolution (OTData), shifts / assignments / settings given by the test."""

    CONFIG = {
        "Day": window(),
        "Shift 1": window(shift_type="Shift 1", start=6 * H, end=14 * H, normal_end=14 * H,
                          break_start=10 * H, break_end=10 * H),
        "Shift 2": window(shift_type="Shift 2", start=14 * H, end=22 * H, normal_end=22 * H,
                          break_start=18 * H, break_end=18 * H),
    }

    def __init__(self, doc_name, rows, on=True, assigned=None):
        super().__init__(doc_name, rows)
        self._settings = frappe._dict(allow_shift_choice_on_ot=int(on), default_shift="Day")
        self._employees = {e: frappe._dict(employee_name=e, default_shift="Day") for e in (EMP, EMP2)}
        self._assignments = {(e, getdate(d)): s for (e, d), s in (assigned or {}).items()}

    def window(self, employee, date):
        return self.CONFIG[self.shift_type(employee, date)]

    def rest_day(self, employee, date):
        return "Sunday" if date.weekday() == 6 else None

    def others(self, employee, date):
        return []

    def leaves(self, employee):
        return []


def check_shift(rows, on=True, assigned=None, action="save"):
    return check(rows, data=lambda name, parsed: ShiftData(name, parsed, on=on, assigned=assigned), action=action)


class TestRowHours(UnitTestCase):
    """Sunday: lunch break of the default shift (Day 12:00-13:00) taken off."""

    def test_hours(self):
        module = "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules"
        with patch(f"{module}.sunday_lunch_break", return_value=(12 * H, 13 * H)):
            for date, begin, end, hours in (
                (SUNDAY, "08:00", "17:00", 8), (SUNDAY, "08:00:00", "12:30:00", 4), (SUNDAY, "13:00", "17:00", 4),
                (SUNDAY, "08:00", "12:00", 4), (SUNDAY, "17:00", "19:00", 2), (MONDAY, "12:00", "14:00", 2),
                (MONDAY, "17:00", "19:30", 2.5), (SUNDAY, None, "17:00", 0),
            ):
                self.assertEqual(row_ot_hours(date, begin, end), hours, (date, begin, end))
        with patch(f"{module}.sunday_lunch_break", return_value=None):
            self.assertEqual(row_ot_hours(SUNDAY, "08:00", "17:00"), 9)


class TestShiftChoice(UnitTestCase):
    """Attendance Calculation Setting > Allow Choosing Shift on OT Registration."""

    def test_setting_off_ignores_the_chosen_shift(self):
        self.assertEqual(codes(check_shift([row("14:00", "16:00", shift_type="Shift 1")], on=False)), ["R7"])
        self.assertEqual(check_shift([row("17:00", "19:00", shift_type="Shift 1")], on=False), [])

    def test_chosen_shift_is_used_when_nothing_is_assigned(self):
        issues = check_shift([row("14:00", "16:00", shift_type="Shift 1")])
        self.assertEqual([(i["code"], i["level"]) for i in issues], [("R22", "warn")])
        # still inside the hours of the chosen shift
        self.assertEqual(codes(check_shift([row("13:00", "16:00", shift_type="Shift 1")]), "block"), ["R7"])
        self.assertEqual(codes(check_shift([row("17:00", "19:00", shift_type="Shift 2")]), "block"), ["R7"])

    def test_no_shift_chosen_is_checked_as_before(self):
        self.assertEqual(codes(check_shift([row("14:00", "16:00")])), ["R7"])
        self.assertEqual(check_shift([row("17:00", "19:00")]), [])

    def test_assignment_comes_first(self):
        assigned = {(EMP, MONDAY): "Shift 2"}
        issues = check_shift([row("14:00", "16:00", shift_type="Shift 1")], assigned=assigned)
        self.assertEqual(codes(issues), ["R7", "R21"])
        self.assertEqual(codes(check_shift([row("10:00", "14:00", shift_type="Shift 1")], assigned=assigned)), ["R21"])
        same = check_shift([row("14:00", "16:00", shift_type="Shift 1")], assigned={(EMP, MONDAY): "Shift 1"})
        self.assertEqual(same, [])

    def test_two_shifts_on_one_day(self):
        rows = [row("04:00", "06:00", shift_type="Shift 1"), row("22:00", "23:00", shift_type="Shift 2")]
        self.assertIn("R20", codes(check_shift(rows), "block"))
        self.assertIn("R20", codes(check_shift(rows, action="submit"), "block"))
        rows[1]["date"] = TUESDAY
        self.assertEqual(codes(check_shift(rows), "block"), [])

    def test_many_rows_give_one_warning(self):
        issues = check_shift([row("14:00", "16:00", date=d, employee=e, shift_type="Shift 1")
                              for e in (EMP, EMP2) for d in (MONDAY, TUESDAY)])
        self.assertEqual(codes(issues), ["R22"])
        self.assertEqual(len(issues[0]["rows"]), 4)

    def test_sunday_and_unknown_choice(self):
        self.assertEqual(check_shift([row("09:00", "11:00", date=SUNDAY, shift_type="Shift 1")]), [])
        # a value that is not a choice never switches the shift rules off
        self.assertIn("R7", codes(check_shift([row("14:00", "16:00", shift_type="Canteen")]), "block"))


class TestOvertimeRules(UnitTestCase):
    def test_every_issue_has_a_rule_title(self):
        issues = check([row("16:00", "19:00"), row("17:00", None, employee=EMP2)], reason="")
        self.assertTrue(issues)
        self.assertTrue(all(i["title"] and i["title"] != i["code"] for i in issues))

    def test_clean_registration_has_no_issue(self):
        self.assertEqual(check([row("17:00", "19:00"), row("17:00", "19:00", employee=EMP2)]), [])

    def test_r1_required_fields(self):
        issues = check([row("17:00", None)])
        self.assertEqual(codes(issues), ["R1"])
        self.assertEqual(issues[0]["rows"], ["row-1"])

    def test_r2_begin_before_end(self):
        self.assertEqual(codes(check([row("19:00", "17:00")])), ["R2"])
        self.assertEqual(codes(check([row("17:00", "17:00")])), ["R2"])

    def test_r3_unknown_employee_is_a_warning(self):
        issues = check([row("17:00", "19:00", employee="NOBODY")])
        self.assertEqual([(i["code"], i["level"]) for i in issues], [("R3", "warn")])

    def test_r4_duplicate_and_overlap_in_form(self):
        dup = check([row("17:00", "19:00"), row("17:00", "19:00")])
        self.assertEqual(codes(dup), ["R4"])
        self.assertEqual(dup[0]["rows"][0], "row-2")
        self.assertEqual(dup[0]["fix"], {"type": "delete", "kind": "duplicate"})

        part = check([row("17:00", "19:00"), row("18:00", "20:00")])
        self.assertEqual(codes(part), ["R4"])
        self.assertEqual((part[0]["fix"]["begin"], part[0]["fix"]["end"]), ("19:00:00", "20:00:00"))

        covered = check([row("17:00", "20:00"), row("18:00", "19:00")])
        self.assertEqual(covered[0]["fix"], {"type": "delete", "kind": "covered"})

        # touching rows do not overlap
        self.assertEqual(check([row("17:00", "18:00"), row("18:00", "19:00")]), [])

    def test_r6_shift_without_ot(self):
        data = FakeData(windows={EMP: window(allows_ot=False, shift_type="Shift 1")})
        self.assertEqual(codes(check([row("17:00", "19:00")], data)), ["R6"])
        # Sunday and holidays are not checked
        self.assertEqual(check([row("17:00", "19:00", date=SUNDAY)], data), [])
        data.holidays = {getdate(HOLIDAY)}
        self.assertEqual(check([row("17:00", "19:00", date=HOLIDAY)], data), [])

    def test_r7_inside_working_hours(self):
        issues = check([row("16:00", "19:00")])
        self.assertEqual(codes(issues), ["R7"])
        self.assertEqual((issues[0]["fix"]["begin"], issues[0]["fix"]["end"]), ("17:00:00", "19:00:00"))

        whole_day = check([row("09:00", "11:00")])
        self.assertEqual(whole_day[0]["fix"], {"type": "delete", "kind": None})

        for begin, end in (("06:00", "08:00"), ("12:00", "13:00"), ("17:00", "21:00")):
            self.assertEqual(check([row(begin, end)]), [], (begin, end))
        # Sunday / holiday: any time
        self.assertEqual(check([row("09:00", "11:00", date=SUNDAY)]), [])
        self.assertEqual(check([row("09:00", "11:00", date=HOLIDAY)], FakeData(holidays=[HOLIDAY])), [])

    def test_r7_maternity_shift_ends_early(self):
        data = FakeData(windows={EMP: MATERNITY})
        self.assertEqual(codes(check([row("16:00", "18:00")], data)), [])
        self.assertEqual(codes(check([row("15:30", "18:00")], data)), ["R7"])

    def test_r8_one_continuous_block_per_side(self):
        self.assertEqual(codes(check([row("17:00", "18:00"), row("19:00", "20:00")])), ["R8"])
        self.assertEqual(check([row("17:00", "18:00"), row("18:00", "19:00")]), [])
        # one block before and one after the shift
        self.assertEqual(check([row("06:00", "08:00"), row("17:00", "19:00")]), [])
        self.assertEqual(codes(check([row("05:00", "06:00"), row("07:00", "08:00")])), ["R8"])

    def test_r9_overlap_with_another_registration(self):
        data = FakeData(others=[other("OTR-X", MONDAY, 17, 19)])
        issues = check([row("18:00", "20:00")], data)
        self.assertEqual(codes(issues), ["R9"])
        self.assertEqual(issues[0]["others"][0]["doc"], "OTR-X")
        self.assertEqual((issues[0]["fix"]["begin"], issues[0]["fix"]["end"]), ("19:00:00", "20:00:00"))
        self.assertIn("/app/overtime-registration/OTR-X", issues[0]["message"])

        same = check([row("17:00", "19:00")], data)
        self.assertEqual(same[0]["fix"], {"type": "delete", "kind": "duplicate"})
        # not compared when submitting
        self.assertEqual(check([row("17:00", "19:00")], data, action="submit"), [])

    def test_r10_continuous_with_other_registrations(self):
        data = FakeData(others=[other("OTR-X", MONDAY, 17, 19)])
        self.assertEqual(codes(check([row("20:00", "21:00")], data)), ["R10"])
        self.assertEqual(check([row("19:00", "20:00")], data), [])
        # chained through this form's own rows: 17-19 elsewhere + 19-20, 20-21 here
        self.assertEqual(check([row("19:00", "20:00"), row("20:00", "21:00")], data), [])
        # other side of the shift is independent
        self.assertEqual(check([row("06:00", "08:00")], data), [])
        # the other registrations already have a gap: filling it is fine
        gap = FakeData(others=[other("OTR-X", MONDAY, 17, 18), other("OTR-Y", MONDAY, 19, 20)])
        self.assertEqual(check([row("18:00", "19:00")], gap), [])
        self.assertEqual(check([row("20:00", "21:00")], data, action="submit"), [])

    def test_r11_daily_cap(self):
        self.assertEqual(check([row("17:00", "21:00")]), [])
        self.assertEqual(codes(check([row("17:00", "21:30")])), ["R11"])
        # Sunday and holidays: 12h
        self.assertEqual(check([row("07:00", "19:00", date=SUNDAY)]), [])
        self.assertEqual(codes(check([row("07:00", "19:30", date=SUNDAY)])), ["R11"])
        self.assertEqual(check([row("07:00", "19:00", date=HOLIDAY)], FakeData(holidays=[HOLIDAY])), [])
        # every registration counts
        data = FakeData(others=[other("OTR-X", MONDAY, 17, 19)])
        issues = check([row("19:00", "22:00")], data)
        self.assertEqual(codes(issues), ["R11"])
        self.assertIn("OTR-X", issues[0]["message"])

    def test_r13_left_or_not_joined(self):
        data = FakeData()
        data.employees[EMP].relieving_date = getdate(TUESDAY)   # first day off
        self.assertEqual(codes(check([row("17:00", "19:00", date=TUESDAY)], data)), ["R13"])
        self.assertEqual(check([row("17:00", "19:00", date=MONDAY)], data), [])
        data.employees[EMP].relieving_date = None
        data.employees[EMP].date_of_joining = getdate(TUESDAY)
        self.assertEqual(codes(check([row("17:00", "19:00", date=MONDAY)], data)), ["R13"])
        self.assertEqual(check([row("17:00", "19:00", date=TUESDAY)], data), [])

    def test_r14_full_day_leave_warning(self):
        leave = frappe._dict(name="LA-1", leave_type="Annual Leave", from_date=getdate(MONDAY),
                             to_date=getdate(TUESDAY), half_day=0, half_day_date=None)
        data = FakeData(leaves={EMP: [leave]})
        issues = check([row("17:00", "19:00")], data)
        self.assertEqual([(i["code"], i["level"]) for i in issues], [("R14", "warn")])
        # half day on that date: no warning; the other day of the leave is still a full day
        leave.update(half_day=1, half_day_date=getdate(MONDAY))
        self.assertEqual(check([row("17:00", "19:00")], data), [])
        self.assertEqual(codes(check([row("17:00", "19:00", date=TUESDAY)], data)), ["R14"])

    @unittest.skipIf(R15_ON, "R15 is on")
    def test_r15_is_switched_off(self):
        others = [other("OTR-OLD", f"2026-12-{d:02d}", 17, 21) for d in (1, 2, 3, 4, 5, 7, 8, 9, 10)]
        data = FakeData(others=others)   # 36h already in December: 41h with this form
        self.assertEqual(check([row("17:00", "21:00"), row("17:00", "18:00", date=TUESDAY)], data), [])

    @unittest.skipUnless(R15_ON, "R15 is commented out in RULES (07/12/2026)")
    def test_r15_month_and_year_warning(self):
        others = [other("OTR-OLD", f"2026-12-{d:02d}", 17, 21) for d in (1, 2, 3, 4, 5, 7, 8, 9, 10)]
        data = FakeData(others=others)   # 36h already in December
        self.assertEqual(check([row("17:00", "21:00")], data), [])   # 40h: not above
        issues = check([row("17:00", "21:00"), row("17:00", "18:00", date=TUESDAY)], data)
        self.assertEqual([(i["code"], i["level"]) for i in issues], [("R15", "warn")])
        self.assertEqual(sorted(issues[0]["rows"]), ["row-1", "row-2"])
        self.assertEqual(issues[0]["label"], "EMP-A Nguyen Van A · 2 rows")

    def test_r16_reason_required(self):
        self.assertEqual(codes(check([row("17:00", "19:00", reason="")], reason="")), ["R16"])
        # the rows' reasons fill the common reason
        self.assertEqual(check([row("17:00", "19:00", reason="SX")], reason=""), [])

    def test_r17_maternity_should_start_earlier(self):
        data = FakeData(windows={EMP: MATERNITY})
        issues = check([row("17:00", "19:00")], data)
        self.assertEqual([(i["code"], i["level"]) for i in issues], [("R17", "warn")])
        fix = issues[0]["fix"]
        self.assertEqual((fix["type"], fix["shift_end"], fix["adjusted_shift_end"], fix["adjust_hours"]),
                         ("maternity_shift", "17:00", "16:00", 1))
        self.assertEqual(check([row("17:00", "19:00", date=SUNDAY)], data), [])

    def test_r18_backdated_more_than_42_days(self):
        old = "2026-10-25"     # 43 days before TODAY
        self.assertEqual(codes(check([row("17:00", "19:00", date=old)])), ["R18"])
        self.assertEqual(check([row("17:00", "19:00", date=old)], is_hr=True), [])
        self.assertEqual(check([row("17:00", "19:00", date="2026-10-26")]), [])

    def test_mongodb_import_skips_erp_rules(self):
        legacy = "Sync from MongoDB: Request number: V4-1"
        rows = [row("16:00", "19:00", reason=legacy, date="2026-10-01")]   # R7 + R18
        doc = make_doc(rows, reason="")
        doc.flags.ignore_permissions = True       # saved by the import job
        self.assertEqual(check(None, doc=doc), [])
        # rules that also apply to imports still run
        doc = make_doc([row("17:00", "19:00", reason=legacy), row("18:00", "20:00", reason=legacy)], reason="")
        doc.flags.ignore_permissions = True
        self.assertEqual(codes(check(None, doc=doc)), ["R4"])

    def test_typing_the_import_marker_does_not_bypass_the_rules(self):
        legacy = "Sync from MongoDB: Request number: V4-1"
        doc = make_doc([row("16:00", "19:00", reason=legacy)])
        self.assertEqual(codes(check(None, doc=doc)), ["R7"])

    def test_dialog_preview_takes_the_blame(self):
        doc = make_doc([row("17:00", "20:00"), row("20:00", "22:00", name="ot-preview-1")])
        issues = check(None, doc=doc, preview=["ot-preview-1"])
        self.assertEqual(codes(issues), ["R11"])
        self.assertEqual(issues[0]["rows"][0], "ot-preview-1")
        self.assertTrue(issues[0]["label"].startswith("New row"))

    def test_validate_throws_every_blocking_issue_at_once(self):
        issues = check([row("16:00", "19:00"), row("17:00", "18:00", employee=EMP2, date="2026-10-01")])
        self.assertEqual(sorted(codes(issues)), ["R18", "R7"])
        with self.assertRaises(frappe.ValidationError) as ctx:
            throw_blocking_issues(issues)
        self.assertIn("16:00–19:00", str(ctx.exception))
        self.assertIn("2026", str(ctx.exception))
        throw_blocking_issues([i for i in issues if i["level"] == "warn"])   # warnings never throw
