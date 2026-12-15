// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Contract Compliance Check: one row per problem with contracts / salary papers (plan
// .claude/plans/contract_salary_reports.md, P1). Issue codes: contract_compliance_check.py ISSUES.
const CCC_ISSUES = [
	['NO_CONTRACT', __('No contract')],
	['UNSIGNED_IN_FORCE', __('Contract in force not signed')],
	['OVERDUE_30', __('Not signed more than 30 days')],
	['SALARY_WITHOUT_APPENDIX', __('Salary changed without appendix')],
	['POSITION_WITHOUT_APPENDIX', __('Designation changed without appendix')],
	['EMPLOYMENT_TYPE_MISMATCH', __('Employment Type differs from the contract')],
	['SIGNED_NO_SCAN', __('Signed without scan')],
	['AUTO_SUBMIT_FAILED', __('Auto submit failed')],
	['DRAFT_SSA', __('Bound to a draft salary assignment')],
];

frappe.query_reports['Contract Compliance Check'] = {
	filters: [
		{
			fieldname: 'as_of',
			label: __('As Of'),
			fieldtype: 'Date',
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: 'issue',
			label: __('Issue'),
			fieldtype: 'MultiSelectList',
			get_data: (txt) =>
				CCC_ISSUES.filter(([, label]) => !txt || label.toLowerCase().includes(txt.toLowerCase())).map(
					([value, label]) => ({ value, description: label })
				),
			description: __('Empty = every issue except "Bound to a draft salary assignment".'),
		},
		{ fieldname: 'employee', label: __('Employee'), fieldtype: 'Link', options: 'Employee' },
		{ fieldname: 'section', label: __('Section'), fieldtype: 'Link', options: 'Section' },
		{ fieldname: 'group', label: __('Group'), fieldtype: 'Link', options: 'Group' },
	],
};
