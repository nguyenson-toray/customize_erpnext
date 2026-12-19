# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt
#
# Counts how many employees registered overtime in each (begin_time, end_time)
# slot over a date window. "Employees" is DISTINCT employees — a person who
# registered the same slot on many days counts once. With "Split by Date"
# ticked, rows are (date, slot) and Employees is distinct per day. Reuses the join pattern of
# the Overtime Registration Quantity report.

import frappe
from frappe import _
from frappe.utils import get_first_day_of_week, get_last_day_of_week, getdate, today

from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import ot_hours_sql

# Rejected registrations (workflow) are submitted but never count
STATUS_DOCSTATUS = {
	"Draft": "parent.docstatus = 0",
	"Submitted": "parent.docstatus = 1 AND IFNULL(parent.workflow_state, '') != 'Rejected'",
	"All (except Cancelled)": "parent.docstatus < 2 AND IFNULL(parent.workflow_state, '') != 'Rejected'",
}
# Not submittable: every saved registration is docstatus 0, Status filter is moot
ALL_SAVED = "parent.docstatus < 2"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	_apply_defaults(filters)

	split = bool(filters.get("split_by_date"))
	columns = get_columns(split)
	data = get_data(filters, split)
	chart = get_date_chart(data) if split else get_chart(data)
	return columns, data, None, chart


def _apply_defaults(filters):
	if not filters.get("from_date"):
		filters.from_date = get_first_day_of_week(today())
	if not filters.get("to_date"):
		filters.to_date = get_last_day_of_week(today())
	if not filters.get("status"):
		filters.status = "Draft"


def get_columns(split=False):
	columns = [
		{"label": _("Time Slot"), "fieldname": "time_slot", "fieldtype": "Data", "width": 130},
		{"label": _("Begin Time"), "fieldname": "begin_time", "fieldtype": "Time", "width": 100},
		{"label": _("End Time"), "fieldname": "end_time", "fieldtype": "Time", "width": 100},
		{"label": _("Employees"), "fieldname": "employees", "fieldtype": "Int", "width": 110},
		{"label": _("Registrations"), "fieldname": "registrations", "fieldtype": "Int", "width": 120},
		{"label": _("Days"), "fieldname": "days", "fieldtype": "Int", "width": 80},
		{"label": _("Total Hours"), "fieldname": "total_hours", "fieldtype": "Float", "width": 110, "precision": 1},
	]
	if split:
		# One row per day: "Days" is always 1, and a person registers a slot once
		# a day, so "Registrations" just repeats "Employees"
		columns = [c for c in columns if c["fieldname"] not in ("days", "registrations")]
		columns.insert(0, {"label": _("Date"), "fieldname": "date", "fieldtype": "Date", "width": 100})
	return columns


def get_data(filters, split=False):
	if frappe.get_meta("Overtime Registration").is_submittable:
		conditions = [STATUS_DOCSTATUS.get(filters.status, STATUS_DOCSTATUS["Draft"])]
	else:
		conditions = [ALL_SAVED]
	values = {}

	if filters.get("from_date"):
		conditions.append("detail.date >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		conditions.append("detail.date <= %(to_date)s")
		values["to_date"] = filters.to_date
	if filters.get("group"):
		conditions.append("detail.group = %(group)s")
		values["group"] = filters.group

	section_join = ""
	if filters.get("section"):
		section_join = "JOIN `tabEmployee` emp ON emp.name = detail.employee"
		conditions.append("emp.custom_section = %(section)s")
		values["section"] = filters.section

	where_clause = "WHERE " + " AND ".join(conditions)

	date_select = "detail.date AS date," if split else ""
	group_by = "detail.begin_time, detail.end_time"
	order_by = "registrations DESC, detail.begin_time"
	if split:
		group_by = "detail.date, " + group_by
		order_by = "detail.date, " + order_by

	query = f"""
		SELECT
			{date_select}
			detail.begin_time AS begin_time,
			detail.end_time AS end_time,
			COUNT(DISTINCT detail.employee) AS employees,
			COUNT(*) AS registrations,
			COUNT(DISTINCT detail.date) AS days,
			SUM(
				CASE WHEN detail.begin_time IS NOT NULL AND detail.end_time IS NOT NULL
					THEN {ot_hours_sql("detail")}
					ELSE 0 END
			) AS total_hours
		FROM `tabOvertime Registration Detail` detail
		JOIN `tabOvertime Registration` parent ON parent.name = detail.parent
		{section_join}
		{where_clause}
		GROUP BY {group_by}
		ORDER BY {order_by}
	"""

	rows = frappe.db.sql(query, values, as_dict=True)
	for r in rows:
		r["time_slot"] = _slot_label(r["begin_time"], r["end_time"])
	return rows


def _slot_label(begin, end):
	def fmt(t):
		if t is None:
			return "—"
		secs = int(t.total_seconds()) if hasattr(t, "total_seconds") else int(t)
		return "%02d:%02d" % (secs // 3600, (secs % 3600) // 60)

	return f"{fmt(begin)} - {fmt(end)}"


# Bars shown on the report page. This chart lives on the REPORT PAGE, not on a
# dashboard: the query-report view rebuilds the chart from scratch on every
# filter change (empty + new frappe.Chart), while the dashboard widget re-renders
# Bar/Line via frappe-charts .update(), which piles up DOM and freezes the
# browser on this dataset. The report page path never hits .update().
CHART_TOP_N = 12


def get_chart(data):
	if not data:
		return None

	# Registrations = person-day entries = meals to provision. Top slots only for
	# readability; the table below still lists every slot with exact counts.
	rows = sorted(data, key=lambda r: r["registrations"], reverse=True)[:CHART_TOP_N]
	return {
		"data": {
			"labels": [r["time_slot"] for r in rows],
			"datasets": [{"name": _("Registrations"), "values": [r["registrations"] for r in rows]}],
		},
		"type": "bar",
		"colors": ["#4F9DD9"],
		"valuesOverPoints": 1,  # show the count on top of each bar
	}


# Split by Date: x = dates, one stacked series per busiest slot, the rest
# folded into "Other" so the legend stays readable.
DATE_CHART_TOP_SLOTS = 6
DATE_CHART_COLORS = ["#4F9DD9", "#F5A524", "#45B87A", "#E5534B", "#8E6CEF", "#2BB3B3", "#A0A0A0"]


def get_date_chart(data):
	if not data:
		return None

	dates = sorted({r["date"] for r in data})
	slot_totals = {}
	for r in data:
		slot_totals[r["time_slot"]] = slot_totals.get(r["time_slot"], 0) + r["registrations"]
	top = sorted(slot_totals, key=lambda s: slot_totals[s], reverse=True)[:DATE_CHART_TOP_SLOTS]
	other_label = _("Other")
	series = top + ([other_label] if len(slot_totals) > len(top) else [])

	counts = {(s, d): 0 for s in series for d in dates}
	for r in data:
		slot = r["time_slot"] if r["time_slot"] in top else other_label
		counts[(slot, r["date"])] += r["registrations"]

	return {
		"data": {
			"labels": [frappe.format(d, {"fieldtype": "Date"}) for d in dates],
			"datasets": [{"name": s, "values": [counts[(s, d)] for d in dates]} for s in series],
		},
		"type": "bar",
		"barOptions": {"stacked": 1},
		"colors": DATE_CHART_COLORS[: len(series)],
	}
