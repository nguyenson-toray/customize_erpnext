# -*- coding: utf-8 -*-
# Door access log of the IT room (ZKTeco F21Lite controller).
# Kept separate from Employee Checkin on purpose: these punches are room
# access, not attendance, and must never reach the attendance engine.

import frappe
from frappe.model.document import Document
from frappe.query_builder import Interval
from frappe.query_builder.functions import Now


class DoorAccessLog(Document):
    @staticmethod
    def clear_old_logs(days=365):
        """Log Settings (daily job) deletes punches older than `days` by punch time;
        registered through hooks.default_log_clearing_doctypes. "Get logs" reads the
        last 30 days only, so deleted punches do not come back from the device."""
        table = frappe.qb.DocType("Door Access Log")
        frappe.db.delete(table, filters=(table.timestamp < (Now() - Interval(days=days))))


def on_doctype_update():
    # One punch = one (user_id, timestamp). The device keeps every log it ever
    # recorded, so "Get logs" is pressed over the same range again and again;
    # the unique key is what makes re-fetching idempotent at the DB level.
    frappe.db.add_unique("Door Access Log", ["user_id", "timestamp"], constraint_name="unique_user_timestamp")
