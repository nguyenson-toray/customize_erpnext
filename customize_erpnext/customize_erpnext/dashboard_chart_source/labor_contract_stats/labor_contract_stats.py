# Thin adapter: logic in api/labor_contract_dashboard.py (same numbers as the Monday email and
# the Contract Compliance Check report). filters_json {"chart": contract_types | expiring_by_month | signed_by_month}

import frappe

from customize_erpnext.api.labor_contract_dashboard import chart


@frappe.whitelist()
def get_data(
	chart_name=None,
	chart_doc=None,
	no_cache=None,
	filters=None,
	from_date=None,
	to_date=None,
	timespan=None,
	time_interval=None,
	heatmap_year=None,
	**kwargs,
):
	return chart(filters)
