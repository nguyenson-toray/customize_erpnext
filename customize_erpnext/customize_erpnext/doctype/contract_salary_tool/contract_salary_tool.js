// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Contract Salary Tool — create DRAFT Salary Structure Assignments for a batch of employees
// (new hires). Never saved: the rows go to contract_salary.bulk_preview / bulk_create, which
// run the same checks as Import Contract Salary. The approver submits the drafts from the
// SSA list (select → Actions → Submit).

const CST_API = 'customize_erpnext.overrides.payroll.contract_salary.';
const CST_SSA = 'Salary Structure Assignment';
const CST_ROW = 'Contract Salary Tool Row';
const CST_AMOUNTS = [
	'base',
	'custom_technical_allowance',
	'custom_position_allowance',
	'custom_accommodation_allowance',
	'custom_commuting_allowance',
	'custom_phone_allowance',
	'custom_pccc_allowance',
	'custom_atvs_allowance',
	'custom_supporting_stages_allowance',
	'custom_attendance_incentive',
	'custom_responsibility_incentive',
	'custom_work_efficiency_incentive',
];
const CST_STATUS = { Create: __('Ready'), Skip: __('Skip'), Error: __('Error'), Created: __('Created') };

frappe.ui.form.on('Contract Salary Tool', {
	setup(frm) {
		frm.cst_levels = {};
		['proposed_by', 'approved_by'].forEach((f) =>
			frm.set_query(f, () => ({ query: `${CST_API}hr_user_query` }))
		);
	},

	onload(frm) {
		// A Single keeps its last values: start every visit clean
		frm.doc.employees = [];
		frm.doc.joined_to = frappe.datetime.get_today();
		frm.doc.joined_from = frm.doc.joined_to;
		frm.doc.reason = frm.doc.reason || 'New hire';
	},

	refresh(frm) {
		frm.disable_save();
		frm.page.clear_indicator();
		frm.set_intro(
			__(
				'Get the employees, choose the levels (amounts come from the salary scale and can be edited), then Create Drafts. The approver submits the drafts from the Salary Structure Assignment list.'
			)
		);
		frm.page.set_primary_action(__('Create Drafts'), () => cst_create(frm));
		frm.add_custom_button(__('View Current Salary Scale'), () => tiqn_salary_scale_dialog({}));
		cst_drafts_button(frm);
		cst_scale_link(frm.fields_dict.default_level, () =>
			tiqn_salary_scale_dialog({
				current: frm.doc.default_level,
				note: __('Also set on the rows without a level.'),
				on_pick: (level) => frm.set_value('default_level', level),
			})
		);
	},

	// Fills the rows that have no level yet (rows edited by hand keep theirs)
	async default_level(frm) {
		const level = cint(frm.doc.default_level);
		if (!level) return;
		const rows = (frm.doc.employees || []).filter((r) => r.employee && !r.level && !r.salary_structure_assignment);
		for (const row of rows) {
			row.level = level;
			cst_reset(row);
			await cst_fill_level(frm, row);
			cst_update_gross(row);
		}
		if (rows.length) frm.refresh_field('employees');
	},

	get_employees(frm) {
		if (!frm.doc.joined_from || !frm.doc.joined_to) {
			frappe.msgprint(__('Set Joined From and Joined To.'));
			return;
		}
		frappe
			.call({
				method: `${CST_API}bulk_get_employees`,
				args: {
					joined_from: frm.doc.joined_from,
					joined_to: frm.doc.joined_to,
					department: frm.doc.department || null,
					designation: frm.doc.designation || null,
				},
				freeze: true,
			})
			.then(async (r) => {
				const employees = r.message || [];
				frm.clear_table('employees');
				for (const e of employees) {
					const row = frm.add_child('employees', {
						employee: e.employee,
						employee_name: e.employee_name,
						designation: e.designation,
						date_of_joining: e.date_of_joining,
						from_date: e.from_date,
					});
					if (frm.doc.default_level) {
						row.level = frm.doc.default_level;
						await cst_fill_level(frm, row);
					}
					cst_update_gross(row);
				}
				frm.refresh_field('employees');
				frappe.show_alert({
					message: employees.length
						? __('{0} employee(s) without a salary assignment', [employees.length])
						: __('No employee without a salary assignment in this range.'),
					indicator: employees.length ? 'green' : 'orange',
				});
			});
	},
});

const cst_row_events = {
	// Row opened (✎): pick its level from the scale in force on its From Date
	form_render(frm, cdt, cdn) {
		const grid_row = frm.fields_dict.employees.grid.grid_rows_by_docname[cdn];
		const field = grid_row && grid_row.grid_form && grid_row.grid_form.fields_dict.level;
		cst_scale_link(field, () => {
			const row = locals[cdt][cdn];
			if (row.salary_structure_assignment) return;
			tiqn_salary_scale_dialog({
				on_date: row.from_date,
				current: row.level,
				on_pick: async (level) => {
					if (cint(row.level) !== level) {
						frappe.model.set_value(cdt, cdn, 'level', level);    // → level event fills the amounts
						return;
					}
					cst_reset(row);
					await cst_fill_level(frm, row);
					cst_update_gross(row);
					frm.refresh_field('employees');
				},
			});
		});
	},
	async employee(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		cst_reset(row);
		if (!row.employee) return;
		const r = await frappe.db.get_value('Employee', row.employee, 'date_of_joining');
		if (!row.from_date && r.message) {
			frappe.model.set_value(cdt, cdn, 'from_date', r.message.date_of_joining);
		}
	},
	async level(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		cst_reset(row);
		await cst_fill_level(frm, row);
		cst_update_gross(row);
		frm.refresh_field('employees');
	},
	from_date(frm, cdt, cdn) {
		cst_reset(locals[cdt][cdn]);
	},
};
CST_AMOUNTS.forEach((f) => {
	cst_row_events[f] = (frm, cdt, cdn) => {
		const row = locals[cdt][cdn];
		cst_reset(row);
		cst_update_gross(row);
		frm.refresh_field('employees');
	};
});
frappe.ui.form.on(CST_ROW, cst_row_events);

// Levels of the scale in force on a date (cached per date)
async function cst_levels(frm, on_date) {
	const key = on_date || frappe.datetime.get_today();
	if (!frm.cst_levels[key]) {
		const r = await frappe.call({ method: `${CST_API}get_scale_levels`, args: { on_date: key } });
		frm.cst_levels[key] = r.message || { levels: [] };
	}
	return frm.cst_levels[key];
}

async function cst_fill_level(frm, row) {
	if (!row.level) return;
	const data = await cst_levels(frm, row.from_date);
	const level = (data.levels || []).find((l) => l.level === cint(row.level));
	if (!level) {
		frappe.show_alert({
			message: __('Level {0} is not in the salary scale in force on {1}.', [
				row.level,
				frappe.datetime.str_to_user(row.from_date || frappe.datetime.get_today()),
			]),
			indicator: 'red',
		});
		return;
	}
	Object.entries(level.amounts).forEach(([field, amount]) => (row[field] = amount));
}

function cst_update_gross(row) {
	row.gross = CST_AMOUNTS.reduce((sum, f) => sum + flt(row[f]), 0);
}

// Edited after a Check: the old result no longer applies
function cst_reset(row) {
	if (row.salary_structure_assignment) return;
	row.status = '';
	row.message = '';
}

function cst_payload(frm) {
	const rows = (frm.doc.employees || []).filter((r) => r.employee && !r.salary_structure_assignment);
	return {
		rows: rows.map((r) => {
			const out = {
				idx: r.idx,
				employee: r.employee,
				level: r.level || null,
				from_date: r.from_date || null,
				note: r.note || null,
			};
			CST_AMOUNTS.forEach((f) => (out[f] = r[f] === undefined || r[f] === null ? null : r[f]));
			return out;
		}),
		common: {
			reason: frm.doc.reason || null,
			proposed_by: frm.doc.proposed_by || null,
			approved_by: frm.doc.approved_by || null,
		},
	};
}

function cst_apply(frm, results) {
	const by_idx = {};
	(results || []).forEach((r) => (by_idx[r.row] = r));
	(frm.doc.employees || []).forEach((row) => {
		const r = by_idx[row.idx];
		if (!r || row.salary_structure_assignment) return;
		row.status = CST_STATUS[r.action] || r.action;
		row.message = (r.messages || []).join('\n');
		if (r.action !== 'Error') {
			Object.entries(r.amounts || {}).forEach(([f, v]) => (row[f] = v));
			if (r.from_date) row.from_date = r.from_date;
			cst_update_gross(row);
		}
		if (r.ssa) row.salary_structure_assignment = r.ssa;
	});
	frm.refresh_field('employees');
	const count = (action) => (results || []).filter((r) => r.action === action).length;
	const created_names = (results || []).filter((r) => r.action === 'Created' && r.ssa).map((r) => r.ssa);
	return { ready: count('Create'), skip: count('Skip'), error: count('Error'), created: count('Created'), created_names };
}

// One button: check every row on the server (nothing written), show the result on the table,
// then create the ready rows after confirmation; rows with errors stay for fixing.
function cst_create(frm) {
	const payload = cst_payload(frm);
	if (!payload.rows.length) {
		frappe.msgprint(__('No row to create.'));
		return;
	}
	frappe
		.call({ method: `${CST_API}bulk_preview`, args: payload, freeze: true, freeze_message: __('Checking…') })
		.then((r) => {
			const c = cst_apply(frm, r.message);
			if (!c.ready) {
				frappe.msgprint({
					title: __('Nothing to create'),
					indicator: 'red',
					message: __('No row is ready: see the Status and Message columns (Skip {0} · Error {1}).', [c.skip, c.error]),
				});
				return;
			}
			const left_out = c.skip + c.error
				? ' ' + __('{0} row(s) skipped or with errors are left out (see the Message column).', [c.skip + c.error])
				: '';
			frappe.confirm(__('Create {0} draft Salary Structure Assignment(s)?', [c.ready]) + left_out, () =>
				frappe
					.call({
						method: `${CST_API}bulk_create`,
						args: payload,
						freeze: true,
						freeze_message: __('Creating drafts…'),
					})
					.then((res) => {
						const done = cst_apply(frm, res.message);
						cst_drafts_button(frm);
						const names = done.created_names;
						const link = names.length
							? `<p class="mt-3"><a href="#" class="cst-open-created">${frappe.utils.escape_html(
									names.length === 1 ? __('Open {0}', [names[0]]) : __('Open the {0} drafts', [names.length])
								)} →</a></p>`
							: '';
						const d = frappe.msgprint({
							title: __('Drafts created'),
							indicator: done.error ? 'orange' : 'green',
							message:
								__('Created {0} draft(s) · Skip {1} · Error {2}. Open the drafts to review and submit them.', [
									done.created,
									done.skip,
									done.error,
								]) + link,
						});
						// only the drafts of this run (1 -> its form)
						d.$wrapper.find('.cst-open-created').on('click', (e) => {
							e.preventDefault();
							d.hide();
							if (names.length === 1) {
								frappe.set_route('Form', CST_SSA, names[0]);
							} else {
								frappe.set_route('List', CST_SSA, { name: ['in', names] });
							}
						});
					})
			);
		});
}

function cst_created_names(frm) {
	return (frm.doc.employees || []).map((r) => r.salary_structure_assignment).filter(Boolean);
}

function cst_drafts_button(frm) {
	frm.remove_custom_button(__('Open Drafts'));
	const names = cst_created_names(frm);
	if (!names.length) return;
	frm.add_custom_button(__('Open Drafts'), () =>
		frappe.set_route('List', CST_SSA, { name: ['in', cst_created_names(frm)], docstatus: 0 })
	);
}

// "Choose from salary scale" link under a level field (shared dialog: salary_scale_dialog.js)
function cst_scale_link(field, open) {
	if (!field || !field.$wrapper) return;
	field.$wrapper.find('.tiqn-level-picker').remove();
	const $link = $(`<a class="tiqn-level-picker small" href="#">${__('Choose from salary scale')}</a>`);
	$link.on('click', (e) => {
		e.preventDefault();
		open();
	});
	field.$wrapper.append($link);
}
