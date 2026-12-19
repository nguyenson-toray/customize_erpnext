// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

frappe.listview_settings['TIQN Payslip Structure'] = {
	add_fields: ['usage'],
	formatters: {
		// Empty Valid To = no later structure yet. A Pay Run structure has no periods (16/12/2026).
		valid_to: (value, df, doc) => value || (doc.usage === 'Pay Run' ? '' : __('Ongoing', null, 'Payslip Structure')),
	},
};
