# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Zalo Mini App "Cổng nhân viên" API.

Every endpoint is reachable as
`/api/method/customize_erpnext.api.employee_portal.<name>` - the contract is
`customize_erpnext/employee_portal/API_CONTRACT.md`. Read core.py before adding one:
all of them must go through `portal_api`.
"""

from customize_erpnext.api.employee_portal.attendance import (
	get_attendance_calendar,
	get_attendance_day,
	get_attendance_request,
	get_attendance_requests,
	get_attendance_summary,
	get_overtime,
)
from customize_erpnext.api.employee_portal.auth import (
	dev_login,
	get_config,
	link_employee_request,
	login,
	logout,
	me,
	set_id_by_oa,
	set_oa_follow,
)
from customize_erpnext.api.employee_portal.home import get_home
from customize_erpnext.api.employee_portal.leave import (
	download_document,
	get_leave_application,
	get_leave_applications,
	get_leave_balances,
)
from customize_erpnext.api.employee_portal.notifications import get_notifications, mark_notifications_read
from customize_erpnext.api.employee_portal.payslip import get_payslip, get_payslip_periods
from customize_erpnext.api.employee_portal.payslip_response import (
	ask_payslip_question,
	confirm_payslip,
	get_payslip_response,
	mark_payslip_viewed,
)

__all__ = [
	"get_config",
	"login",
	"link_employee_request",
	"dev_login",
	"logout",
	"me",
	"set_oa_follow",
	"set_id_by_oa",
	"get_notifications",
	"mark_notifications_read",
	"get_payslip",
	"get_payslip_periods",
	"mark_payslip_viewed",
	"get_payslip_response",
	"confirm_payslip",
	"ask_payslip_question",
	"get_home",
	"get_leave_balances",
	"get_leave_applications",
	"get_leave_application",
	"download_document",
	"get_attendance_calendar",
	"get_attendance_day",
	"get_attendance_summary",
	"get_overtime",
	"get_attendance_requests",
	"get_attendance_request",
]
