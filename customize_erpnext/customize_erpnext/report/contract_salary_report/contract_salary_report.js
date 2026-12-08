// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Contract salary from the Salary Structure Assignments, columns of HR's salary file.
// "Download HR Layout" = the same xlsx as Download Contract Salary on the SSA list
// (2-row header + codes row, ready to edit and import back).

frappe.query_reports['Contract Salary Report'] = {
	filters: [
		{
			fieldname: 'show',
			label: __('Show'),
			fieldtype: 'Select',
			options: [
				{ value: 'In Force', label: __('In Force') },
				{ value: 'History', label: __('History') },
				{ value: 'Drafts', label: __('Drafts') },
			],
			default: 'In Force',
			reqd: 1,
			description: __('In Force: the salary on the As Of date, one row per employee. History: every submitted assignment. Drafts: not submitted yet.'),
		},
		{
			fieldname: 'as_of',
			label: __('As Of'),
			fieldtype: 'Date',
			default: frappe.datetime.get_today(),
			depends_on: "eval:doc.show != 'Drafts'",
		},
		{
			fieldname: 'without_salary',
			label: __('Include Employees Without Salary'),
			fieldtype: 'Check',
			default: 0,
			depends_on: "eval:doc.show == 'In Force'",
		},
		{
			fieldname: 'employee_status',
			label: __('Employee Status'),
			fieldtype: 'Select',
			options: [
				{ value: '', label: '' },
				{ value: 'Active', label: __('Active') },
				{ value: 'Inactive', label: __('Inactive') },
				{ value: 'Left', label: __('Left') },
			],
			default: 'Active',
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
				{ value: 'Management', label: __('Management') },
			],
		},
		{ fieldname: 'section', label: __('Section'), fieldtype: 'Link', options: 'Section' },
		{ fieldname: 'group', label: __('Group'), fieldtype: 'Link', options: 'Group' },
		{ fieldname: 'designation', label: __('Designation'), fieldtype: 'Link', options: 'Designation' },
		{ fieldname: 'salary_level', label: __('Salary Level'), fieldtype: 'Int' },
	],

	onload(report) {
		// Same filters as the report (salary in force on As Of)
		report.page.add_inner_button(__('Download HR Layout'), () => {
			const v = report.get_filter_values(false) || {};
			const as_of = v.as_of || frappe.datetime.get_today();
			const filters = { employee_status: v.employee_status || '' };
			['employee', 'direct_indirect', 'section', 'group', 'designation', 'salary_level'].forEach((k) => {
				if (v[k]) filters[k] = v[k];
			});
			if (!v.without_salary) filters.salary = 'With Salary';
			window.open(
				`/api/method/customize_erpnext.overrides.payroll.contract_salary.download_contract_salary?as_of=${encodeURIComponent(as_of)}` +
					`&filters=${encodeURIComponent(JSON.stringify(filters))}`
			);
		});
	},
};
