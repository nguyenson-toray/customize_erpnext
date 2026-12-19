# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Home screen - API_CONTRACT.md §7 `get_home` (screens 06 and 10)."""

import frappe
from frappe import _
from frappe.utils import nowdate

from customize_erpnext.api.employee_portal.auth import OA_ACCOUNT_FIELDS, employee_chat_payload, employee_payload, oa_payload
from customize_erpnext.api.employee_portal.core import access_payload, ctx, feature_enabled, fmt_date, fmt_datetime, portal_api
from customize_erpnext.api.employee_portal.notifications import latest_notification, unread_count
from customize_erpnext.api.employee_portal.payslip_response import ROW_FIELDS, list_response
from customize_erpnext.employee_portal import attendance_data as ad
from customize_erpnext.employee_portal.utils import history_from_month, home_notice, period_label, period_of_date


def pending_run_payslips(employee):
	"""Published Pay Run payslips not opened yet, or opened and still waiting for CORRECT /
	HAS A QUESTION (response.needs_action) - the Home card points to them."""
	from customize_erpnext.api.employee_portal.payslip import _published, run_item

	items = [run_item(r) for r in _published(employee, runs=True)]
	return [i for i in items if i["is_new"] or (i["response"] or {}).get("needs_action")]


@portal_api(methods=("GET",))
def get_home():
	c = ctx()
	account = frappe.db.get_value("TIQN Portal Account", c.account, OA_ACCOUNT_FIELDS, as_dict=True)
	data = {
		"employee": employee_payload(c.employee),
		"access": access_payload(c),
		"today": None,
		"annual_leave": None,
		"attendance": None,
		"overtime": None,
		"latest_payslip": None,
		# 1.15.0: Pay Run payslips (Tet bonus...) not opened yet / waiting for CORRECT.
		"payslip_runs_pending": None,
		"notifications": None,
		"oa": oa_payload(account),
		"chat": employee_chat_payload(c.employee),
		# 1.13.0: Settings > Home Notice, highlighted on the home screen; null = show nothing.
		"notice": home_notice(),
	}

	if feature_enabled("attendance"):
		today = ad.employee_today(c.employee)
		today["date"] = fmt_date(today["date"])
		today["updated_at"] = fmt_datetime(today["updated_at"])
		data["today"] = today

		period = period_of_date(nowdate())
		s = ad.period_summary(c.employee, period)
		month = period.split("-")[1]
		data["attendance"] = {
			"period": period,
			"period_label": _("Attendance {0}", context="Portal").format(month),
			"payable_days": s["payable_days"],
			"standard_days": s["standard_days"],
			"source": s["source"],
			"provisional": s["provisional"],
		}
		if feature_enabled("overtime"):
			data["overtime"] = {"period": period, "hours": s["ot_hours"], "source": s["source"]}

	if feature_enabled("leave_view"):
		balances = ad.leave_balances(c.employee)
		for leave_type in ad.annual_leave_types():
			if leave_type in balances:
				b = balances[leave_type]
				data["annual_leave"] = {"year": int(nowdate()[:4]), "remaining": b["remaining"], "available": b["available"]}
				break

	if feature_enabled("payslip"):
		filters = {"employee": c.employee, "status": "Published", "pay_run": ("is", "not set")}
		start = history_from_month()
		if start:  # Settings > History (Months), same window as get_payslip
			filters["period"] = [">=", start]
		latest = frappe.get_all(
			"TIQN Payslip",
			filters=filters,
			fields=list(dict.fromkeys(ROW_FIELDS + ["content_version"])),
			order_by="period desc",
			limit=1,
		)
		if latest:
			data["latest_payslip"] = {
				"period": latest[0].period,
				"label": _("Payslip {0}").format(period_label(latest[0].period)),
				"published_on": fmt_date(latest[0].published_on),
				# Cache key of the payslip (1.5.0): same value as get_payslip_periods.items[].published_on.
				"published_at": fmt_datetime(latest[0].published_on),
				# 1.9.0: + content_version in the cache key (labels may change after publishing).
				"content_version": latest[0].content_version,
				# 1.14.0: needs_action + reminder = the Home reminder card; null while off
				"response": list_response(latest[0]),
			}
		data["payslip_runs_pending"] = pending_run_payslips(c.employee)

	if feature_enabled("notifications"):
		data["notifications"] = {"unread": unread_count(c.employee, c.account), "latest": latest_notification(c.employee, c.account)}
	return data
