"""Door Settings is a Single: a field added later has no row in tabSingles and reads as 0, not as
its default. Without this, a site that takes the 19/12/2026 update gets silent buzzers and no logs
auto refresh. Only missing rows are written: a saved value (also 0) is kept."""

import frappe

DEFAULTS = {"buzzer_enabled": 1, "log_refresh_seconds": 5, "board_temp_limit": 50}


def execute():
	saved = {
		r[0]
		for r in frappe.db.sql(
			"select field from tabSingles where doctype = 'Door Settings' and field in %s", (tuple(DEFAULTS),)
		)
	}
	missing = {field: value for field, value in DEFAULTS.items() if field not in saved}
	if missing:
		frappe.db.set_single_value("Door Settings", missing, update_modified=False)
