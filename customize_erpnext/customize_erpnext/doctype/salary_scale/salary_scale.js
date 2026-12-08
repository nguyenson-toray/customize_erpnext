// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Total Gross of a level = the 4 amounts (the server recomputes it on save).
const SALARY_SCALE_COLUMNS = ['base', 'technical_allowance', 'commuting_allowance', 'attendance_incentive'];

frappe.ui.form.on('Salary Scale Level', SALARY_SCALE_COLUMNS.reduce((handlers, field) => {
	handlers[field] = (frm, cdt, cdn) => {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, 'total', SALARY_SCALE_COLUMNS.reduce((sum, f) => sum + flt(row[f]), 0));
	};
	return handlers;
}, {}));
