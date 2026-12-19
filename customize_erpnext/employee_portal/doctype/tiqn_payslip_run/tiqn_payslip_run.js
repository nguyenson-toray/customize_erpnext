// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// A payment outside the monthly payroll (Tet bonus): pick a Payslip Structure with
// Usage = Pay Run. Template / upload / publish: Payslip Upload page, Payslip Type = Pay Run.
frappe.ui.form.on('TIQN Payslip Run', {
	setup(frm) {
		frm.set_query('structure', () => ({ filters: { usage: 'Pay Run' } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__('Payslips'), () => frappe.set_route('List', 'TIQN Payslip', { pay_run: frm.doc.name }));
		frm.add_custom_button(__('Payslip Upload'), () => frappe.set_route('payslip-upload'));
	},
});
