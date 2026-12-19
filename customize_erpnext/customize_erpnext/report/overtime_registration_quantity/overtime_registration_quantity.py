# Copyright (c) 2025, IT Team - TIQN and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import formatdate

from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import ot_hours_sql

def execute(filters=None):
    # Submitted/Draft split only means something while the DocType is submittable
    submittable = bool(frappe.get_meta("Overtime Registration").is_submittable)
    columns = get_columns() if submittable else get_columns_not_submittable()
    data = get_data(filters)
    if not submittable:
        # Every saved registration is docstatus 0, so the "draft" totals are the totals
        for row in data:
            row.total_employees = row.total_employees_draft
            row.total_hours = row.total_hours_draft
    return columns, data

def get_columns_not_submittable():
    return [
        {"fieldname": "group", "label": _("Group"), "fieldtype": "Data", "width": 120},
        {"fieldname": "total_employees", "label": _("Total Employees"), "fieldtype": "Int", "width": 200},
        {"fieldname": "total_hours", "label": _("Total Hours"), "fieldtype": "Float", "width": 200, "precision": 1},
    ]

def get_columns():
    return [
        {
            "fieldname": "group",
            "label": _("Group"),
            "fieldtype": "Data",
            "width": 120
        },
        {
            "fieldname": "total_employees_submitted",
            "label": _("Total Employee (Submitted)"),
            "fieldtype": "Int",
            "width": 200
        },
        {
            "fieldname": "total_hours_submitted",
            "label": _("Total Hours (Submitted)"),
            "fieldtype": "Float",
            "width": 200,
            "precision": 1
        },
        {
            "fieldname": "total_employees_draft",
            "label": _("Total Employee (Draft)"),
            "fieldtype": "Int",
            "width": 200
        },
        {
            "fieldname": "total_hours_draft",
            "label": _("Total Hours (Draft)"),
            "fieldtype": "Float",
            "width": 200,
            "precision": 1
        }
    ]

def get_data(filters=None):
    if not filters:
        filters = {}
    
    # Rejected registrations (workflow) are submitted but never count
    conditions = ["IFNULL(parent.workflow_state, '') != 'Rejected'"]
    values = {}
    
    if filters.get("from_date"):
        conditions.append("detail.date >= %(from_date)s")
        values["from_date"] = filters.get("from_date")
    
    if filters.get("to_date"):
        conditions.append("detail.date <= %(to_date)s")
        values["to_date"] = filters.get("to_date")
    
    if filters.get("group"):
        conditions.append("detail.group = %(group)s")
        values["group"] = filters.get("group")
    
    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)
    
    query = f"""
        SELECT 
            COALESCE(detail.group, 'No Group') as `group`,
            COUNT(DISTINCT CASE WHEN parent.docstatus = 1 THEN detail.employee END) as total_employees_submitted,
            SUM(
                CASE 
                    WHEN parent.docstatus = 1 AND detail.begin_time IS NOT NULL AND detail.end_time IS NOT NULL 
                    THEN {ot_hours_sql("detail")}
                    ELSE 0 
                END
            ) as total_hours_submitted,
            COUNT(DISTINCT CASE WHEN parent.docstatus = 0 THEN detail.employee END) as total_employees_draft,
            SUM(
                CASE 
                    WHEN parent.docstatus = 0 AND detail.begin_time IS NOT NULL AND detail.end_time IS NOT NULL 
                    THEN {ot_hours_sql("detail")}
                    ELSE 0 
                END
            ) as total_hours_draft
            
        FROM `tabOvertime Registration` parent
        JOIN `tabOvertime Registration Detail` detail ON parent.name = detail.parent
        {where_clause}
        GROUP BY COALESCE(detail.group, 'No Group')
        ORDER BY COALESCE(detail.group, 'No Group')
    """
    
    data = frappe.db.sql(query, values, as_dict=1)
    
    # Ensure numeric fields are properly formatted
    for row in data:
        row.group = row.get('group') or 'No Group'
        row.total_employees_submitted = row.total_employees_submitted or 0
        row.total_hours_submitted = row.total_hours_submitted or 0.0
        row.total_employees_draft = row.total_employees_draft or 0
        row.total_hours_draft = row.total_hours_draft or 0.0
    
    return data
