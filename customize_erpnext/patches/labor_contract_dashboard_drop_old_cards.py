"""Dashboard "Labor Contract" (user 15/12/2026): card "Compliance Issues" removed, "Overdue > 30 Days"
replaced by "Overdue" (every unsigned document past its start date). The new card and the dashboard
come from the module files; this deletes the two old Number Cards left in the database. Idempotent."""

import frappe

OLD_CARDS = ("Labor Contract - Compliance High", "Labor Contract - Overdue 30 Days")


def execute():
	for name in OLD_CARDS:
		frappe.db.delete("Number Card Link", {"card": name})
		if frappe.db.exists("Number Card", name):
			frappe.delete_doc("Number Card", name, force=True, ignore_permissions=True)
