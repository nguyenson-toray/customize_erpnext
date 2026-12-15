// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// "Create Labor Contract" from Salary Structure Assignments — loaded with both the SSA form
// and the SSA list (hooks.py doctype_js / doctype_list_js). Every contract / appendix is bound
// to one SSA (user 28/11/2026); server: overrides/payroll/contract_salary.py
// propose_contracts (preview, writes nothing) → create_contracts.
//   New Contract    — employee without a contract: probation contract from the joining date
//   Next Contract   — renewal of the signed contract, salary unchanged (this SSA in force then)
//   Salary Appendix — SSA starting after the contract in force started (change type L)
//   Salary + Position Appendix — the promotion's appendix (C) of that day takes the salary (LC)
// names empty (nothing ticked on the list): the SSAs still waiting for their document.

window.tiqn_create_contracts = function (names, after) {
	const API = 'customize_erpnext.overrides.payroll.contract_salary.';
	const esc = frappe.utils.escape_html;
	const date = (d) => (d ? esc(frappe.datetime.str_to_user(d)) : '');
	const ACTION = {
		'New Contract': __('New Contract'),
		'Next Contract': __('Next Contract'),
		'Salary Appendix': __('Salary Appendix'),
		'Salary + Position Appendix': __('Salary + Position Appendix'),
	};
	const scan = !(names && names.length);
	// /desk route: opens in the desk without reloading the page (and closes this dialog)
	const link = (name) => frappe.utils.get_form_link('Labor Contract', name, true);
	// after creating: the new documents, one click each (user 15/12/2026)
	const created_banner = (names_created) =>
		names_created.length
			? `<div class="alert alert-success small" style="margin-bottom: 10px">
				${__('Created (Upcoming) - click to open and check:')}
				${names_created.map((n) => `<b>${link(n)}</b>`).join(' · ')}</div>`
			: '';

	const table = (rows, done) => {
		const body = rows
			.map((p) => {
				const created = p.labor_contract ? `<b>${link(p.labor_contract)}</b>` : '';
				const what = p.action
					? `<span class="indicator-pill ${done && !p.labor_contract ? 'red' : 'green'}">${esc(ACTION[p.action] || p.action)}</span>
					   <div class="small">${esc(p.contract_type ? __(p.contract_type) : '')} · ${date(p.start_date)}</div>`
					: `<span class="indicator-pill gray">${__('Nothing to create')}</span>`;
				return `<tr>
					<td>${esc(p.ssa)}<div class="text-muted small">${date(p.from_date)}</div></td>
					<td>${esc(p.employee || '')}<div class="text-muted small">${esc(p.employee_name || '')}</div></td>
					<td>${what}</td>
					<td>${created}<div class="small text-muted">${esc(p.reason || '')}</div></td>
				</tr>`;
			})
			.join('');
		return `<div style="max-height: 55vh; overflow: auto">
			<table class="table table-bordered table-sm small">
				<thead><tr>
					<th>${__('Salary Structure Assignment')}</th><th>${__('Employee')}</th>
					<th>${__('To Create')}</th><th>${done ? __('Result') : __('Note')}</th>
				</tr></thead>
				<tbody>${body}</tbody>
			</table></div>`;
	};

	frappe
		.call({
			method: `${API}propose_contracts`,
			args: scan ? {} : { assignments: names },
			freeze: true,
			freeze_message: scan ? __('Looking for salary assignments without a contract…') : undefined,
		})
		.then((r) => {
			const rows = (r.message || {}).rows || [];
			const more = (r.message || {}).more || 0;
			const ready = rows.filter((p) => p.action).length;
			if (scan && !rows.length) {
				frappe.msgprint({
					title: __('Create Labor Contract'),
					indicator: 'green',
					message: __('Every submitted salary assignment already has its contract or appendix. Renewals are created by the daily job and Review Expiring Contracts.'),
				});
				return;
			}
			// create exactly what was previewed
			const to_create = scan ? rows.map((p) => p.ssa) : names;
			const intro = scan
				? __('Submitted salary assignments (latest of each active employee) still without their contract or appendix.') +
				  (more ? ' ' + __('{0} more after these: create, then run again.', [more]) : '') + ' '
				: '';
			const d = new frappe.ui.Dialog({
				title: __('Create Labor Contract'),
				size: 'extra-large',
				fields: [
					{
						fieldtype: 'HTML',
						fieldname: 'intro',
						options: `<p class="text-muted small">${esc(intro)}${__(
							'The documents are created as Upcoming, bound to their salary assignment. Dates and numbers follow the usual contract rules; edit them on the contract before signing if needed.'
						)}</p>`,
					},
					{ fieldtype: 'HTML', fieldname: 'rows', options: table(rows, false) },
				],
				primary_action_label: __('Create {0}', [ready]),
				primary_action() {
					if (!ready) {
						d.hide();
						return;
					}
					frappe
						.call({
							method: `${API}create_contracts`,
							args: { assignments: to_create },
							freeze: true,
							freeze_message: __('Creating…'),
						})
						.then((res) => {
							const result = res.message || [];
							const created_names = result.filter((p) => p.labor_contract).map((p) => p.labor_contract);
							const created = created_names.length;
							d.fields_dict.rows.$wrapper.html(created_banner(created_names) + table(result, true));
							if (created === 1) {
								d.set_primary_action(__('Open {0}', [created_names[0]]), () => {
									d.hide();
									frappe.set_route('Form', 'Labor Contract', created_names[0]);
								});
							} else if (created > 1) {
								d.set_primary_action(__('Open in Labor Contract List'), () => {
									d.hide();
									frappe.route_options = { name: ['in', created_names] };
									frappe.set_route('List', 'Labor Contract');
								});
							} else {
								d.set_primary_action(__('Close'), () => d.hide());
							}
							frappe.show_alert({
								message: __('{0} document(s) created', [created]),
								indicator: created ? 'green' : 'orange',
							});
							if (after) after();
						});
				},
			});
			if (!ready) {
				d.set_primary_action(__('Close'), () => d.hide());
			}
			d.show();
		});
};
