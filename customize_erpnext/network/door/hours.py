# -*- coding: utf-8 -*-
"""Working hours of the doors: Door Settings > Work Start / End Time, every day,
except days off (17/12/2026): a Sunday or holiday of the company's Holiday List is
outside working hours all day -- unless someone checked in that day (Employee
Checkin = overtime on a day off): then it is a normal working day. Shared by the Telegram alerts (alerts.py) and the
ESP32 buzzer flag of sensor.report, so both always agree.

Imports nothing from alerts.py / control.py / sensor.py (all of them import it).
"""

from datetime import datetime, time as dtime, timedelta

import frappe
from frappe.utils import get_datetime, getdate


def to_time(value):
    """Time field values come back as timedelta from the DB, str from a form."""
    if isinstance(value, dtime):
        return value
    if isinstance(value, timedelta):
        secs = int(value.total_seconds()) % 86400
        return dtime(secs // 3600, (secs % 3600) // 60, secs % 60)
    return datetime.strptime(str(value or "00:00:00").split(".")[0], "%H:%M:%S").time()


def in_work_hours(dt, start, end):
    """True when `dt` falls in the working period; end < start = past midnight.

    The part after midnight of an overnight period belongs to the day it started:
    a holiday drops that day's whole period, not the night shift of the day before.
    """
    dt = get_datetime(dt)
    t, start, end = dt.time(), to_time(start), to_time(end)
    if start == end:
        working, day = True, dt.date()
    elif start < end:
        working, day = start <= t < end, dt.date()
    else:
        working = t >= start or t < end
        day = dt.date() - timedelta(days=1) if t < end else dt.date()
    return working and not is_day_off(day)


CHECKIN_CACHE_S = 300      # a day off with no checkin yet is asked again after 5 minutes


def is_day_off(day):
    """Holiday (Sunday included, as weekly off rows) of the Holiday List covering `day`
    (the company's default list when it covers the day, else the newest list that does)
    on which nobody checked in. No list covering the day = not a day off.
    Memoised per request / job."""
    day = getdate(day)
    memo = getattr(frappe.local, "door_days_off", None)
    if memo is None:
        memo = frappe.local.door_days_off = {}
    if day not in memo:
        holiday_list = _holiday_list(day)
        holiday = bool(holiday_list and frappe.db.exists("Holiday", {"parent": holiday_list, "holiday_date": day}))
        memo[day] = holiday and not has_checkins(day)
    return memo[day]


def has_checkins(day):
    """Any Employee Checkin on `day` (overtime on a day off). Cached in Redis: no index
    starts with `time`, an empty day costs a ~0.2 s index scan; heartbeats come every 60 s."""
    key = f"door_hours:checkins:{day}"
    value = frappe.cache.get_value(key)
    if value is None:
        value = 1 if frappe.db.sql(
            "select 1 from `tabEmployee Checkin` where time >= %s and time < %s + interval 1 day limit 1",
            (day, day),
        ) else 0
        frappe.cache.set_value(key, value, expires_in_sec=CHECKIN_CACHE_S)
    return bool(value)


def _holiday_list(day):
    lists = frappe.get_all("Holiday List", filters={"from_date": ("<=", day), "to_date": (">=", day)},
                           pluck="name", order_by="from_date desc")
    if not lists:
        return None
    company = frappe.defaults.get_global_default("company")
    default = frappe.db.get_value("Company", company, "default_holiday_list") if company else None
    return default if default in lists else lists[0]
