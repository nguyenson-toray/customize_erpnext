frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Labor Contract Stats"] = {
	method: "customize_erpnext.customize_erpnext.dashboard_chart_source.labor_contract_stats.labor_contract_stats.get_data",
	filters: [],
};
