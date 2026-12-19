# Copyright (c) 2025, IT Team - TIQN and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import formatdate, format_time

from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import row_ot_hours

def execute(filters=None):
    # Status (Draft/Submitted/...) only means something while the DocType is submittable
    submittable = bool(frappe.get_meta("Overtime Registration").is_submittable)
    columns = get_columns(submittable)
    data = get_data(filters, submittable)
    return columns, data

def get_columns(submittable=True):
    columns = [
        {
            "fieldname": "overtime_registration",
            "label": _("Overtime Registration"),
            "fieldtype": "Link",
            "options": "Overtime Registration",
            "width": 180
        },
        {
            "fieldname": "date",
            "label": _("Date"),
            "fieldtype": "Date",
            "width": 100
        },
        {
            "fieldname": "employee",
            "label": _("Employee"),
            "fieldtype": "Link",
            "options": "Employee",
            "width": 150
        },
        {
            "fieldname": "employee_name",
            "label": _("Employee Name"),
            "fieldtype": "Data",
            "width": 150
        },
        {
            "fieldname": "group",
            "label": _("Group"),
            "fieldtype": "Data",
            "width": 150
        },
        {
            "fieldname": "begin_time",
            "label": _("Begin Time"),
            "fieldtype": "Time",
            "width": 100
        },
        {
            "fieldname": "end_time",
            "label": _("End Time"),
            "fieldtype": "Time",
            "width": 100
        },
        {
            "fieldname": "hours",
            "label": _("Hours"),
            "fieldtype": "Float",
            "width": 80,
            "precision": 2
        },
        {
            "fieldname": "reason",
            "label": _("Reason"),
            "fieldtype": "Data",
            "width": 300
        },
    ]
    if submittable:
        columns.append({
            "fieldname": "status",
            "label": _("Status"),
            "fieldtype": "Data",
            "width": 100
        })
    return columns

def get_data(filters=None, submittable=True):
    if not filters:
        filters = {}
    
    conditions = []

    # TIQN Staff / Employee ("Only If Creator"): own + shared registrations only
    from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration import (
        get_owner_only_condition,
    )
    owner_only = get_owner_only_condition("parent")
    if owner_only:
        conditions.append(owner_only)
    values = {}
    
    if filters.get("from_date"):
        conditions.append("detail.date >= %(from_date)s")
        values["from_date"] = filters.get("from_date")
    
    if filters.get("to_date"):
        conditions.append("detail.date <= %(to_date)s")
        values["to_date"] = filters.get("to_date")
    
    if filters.get("employee"):
        conditions.append("detail.employee = %(employee)s")
        values["employee"] = filters.get("employee")
    
    if filters.get("group"):
        conditions.append("detail.`group` = %(group)s")
        values["group"] = filters.get("group")
    
    if submittable and filters.get("status"):
        if filters.get("status") == "Draft":
            conditions.append("parent.docstatus = 0")
        elif filters.get("status") == "Submitted":
            conditions.append("parent.docstatus = 1 AND IFNULL(parent.workflow_state, '') != 'Rejected'")
        elif filters.get("status") == "Rejected":
            conditions.append("parent.workflow_state = 'Rejected'")
        elif filters.get("status") == "Cancelled":
            conditions.append("parent.docstatus = 2")
    
    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)
    
    query = f"""
        SELECT 
            parent.name as overtime_registration,
            detail.date,
            detail.employee,
            detail.employee_name,
            detail.group,
            detail.begin_time,
            detail.end_time,
            detail.reason,
            CASE 
                WHEN parent.workflow_state = 'Rejected' THEN 'Rejected'
                WHEN parent.docstatus = 0 THEN 'Draft'
                WHEN parent.docstatus = 1 THEN 'Submitted'
                WHEN parent.docstatus = 2 THEN 'Cancelled'
            END as status
        FROM `tabOvertime Registration` parent
        JOIN `tabOvertime Registration Detail` detail ON parent.name = detail.parent
        LEFT JOIN `tabEmployee` emp ON detail.employee = emp.name
        {where_clause}
        ORDER BY detail.date DESC, detail.begin_time ASC
    """
    
    data = frappe.db.sql(query, values, as_dict=1)
    
    for row in data:
        if row.begin_time and row.end_time:
            row.hours = row_ot_hours(row.date, row.begin_time, row.end_time)
        else:
            row.hours = 0.0
    
    return data