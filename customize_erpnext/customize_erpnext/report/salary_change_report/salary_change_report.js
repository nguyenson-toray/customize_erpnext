// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Salary Change Report: one row per submitted Salary Structure Assignment that changes the
// contract salary (plan .claude/plans/contract_salary_reports.md, P2). Only for SSA readers.
frappe.query_reports['Salary Change Report'] = {
	filters: [
		{
			fieldname: 'from_date',
			label: __('Effective From'),
			fieldtype: 'Date',
			default: frappe.datetime.year_start(),
			reqd: 1,
		},
		{
			fieldname: 'to_date',
			label: __('Effective To'),
			fieldtype: 'Date',
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: 'change',
			label: __('Change'),
			fieldtype: 'Select',
			options: [
				{ value: '', label: '' },
				{ value: 'Increase', label: __('Increase') },
				{ value: 'Decrease', label: __('Decrease') },
			],
		},
		{
			fieldname: 'source',
			label: __('Source'),
			fieldtype: 'Select',
			options: [
				{ value: '', label: '' },
				{ value: 'Promotion', label: __('Promotion') },
				{ value: 'Transfer', label: __('Transfer') },
				{ value: 'Manual', label: __('Manual') },
			],
		},
		{ fieldname: 'employee', label: __('Employee'), fieldtype: 'Link', options: 'Employee' },
		{
			fieldname: 'direct_indirect',
			label: __('Direct / Indirect'),
			fieldtype: 'Select',
			options: [
				{ value: '', label: '' },
				{ value: 'Direct', label: __('Direct') },
				{ value: 'Indirect', label: __('Indirect') },
			],
		},
		{ fieldname: 'section', label: __('Section'), fieldtype: 'Link', options: 'Section' },
		{ fieldname: 'group', label: __('Group'), fieldtype: 'Link', options: 'Group' },
		{ fieldname: 'grade', label: __('Grade'), fieldtype: 'Data' },
		{ fieldname: 'designation', label: __('Designation'), fieldtype: 'Link', options: 'Designation' },
		{
			fieldname: 'include_first',
			label: __('Include First Assignments'),
			fieldtype: 'Check',
			description: __('Also list the first (opening) salary of each employee, with nothing to compare.'),
		},
	],

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && ['difference', 'percent'].includes(column.fieldname) && data.difference) {
			const color = data.difference > 0 ? 'green' : 'red';
			return `<span style="color: var(--${color}-600)">${value}</span>`;
		}
		if (data && column.fieldname === 'document' && !data.document && data.difference !== null && data.difference !== undefined) {
			return `<span style="color: var(--red-600)">${__('No document')}</span>`;
		}
		return value;
	},
};
