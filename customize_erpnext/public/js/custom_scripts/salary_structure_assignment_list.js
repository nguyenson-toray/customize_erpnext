// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Lương trên HĐLĐ — nút trên list Salary Structure Assignment
// (server: customize_erpnext/overrides/payroll/contract_salary.py)
//   • Import Contract Salary: upload file HR → xem trước (không ghi) → nạp nền, theo dõi tiến độ.
//     File upload bị xoá sau khi nạp hoặc khi đóng hộp thoại.
//   • Download Contract Salary: lương hiện hành của NV Active đúng layout file HR.
//   • Contract Salary Tool (SSA nháp cho đợt NV mới): mở từ sidebar Payroll — nút trên list bỏ 02/12/2026.
//   • Create Labor Contract: HĐ / phụ lục cho các SSA đã tick; không tick = mọi SSA còn thiếu
//     chứng từ (02/12/2026: đưa ra ngoài, trước nằm trong Actions).

(() => {
	const DT = 'Salary Structure Assignment';
	const API = 'customize_erpnext.overrides.payroll.contract_salary.';
	const ACTION_COLOR = { Create: 'green', 'Update Draft': 'blue', Skip: 'gray', Error: 'red' };

	const base = frappe.listview_settings[DT] || {};
	const base_onload = base.onload;

	frappe.listview_settings[DT] = Object.assign({}, base, {
		onload(listview) {
			if (base_onload) base_onload(listview);
			if (frappe.model.can_create(DT) && frappe.model.can_submit(DT)) {
				listview.page.add_inner_button(__('Import Contract Salary'), () => tiqn_contract_salary_upload(listview));
			}
			if (frappe.model.can_read(DT)) {
				listview.page.add_inner_button(__('Download Contract Salary'), () => tiqn_contract_salary_download());
			}
			// Ticked SSAs (or, none ticked, every SSA still waiting) → contract / appendix bound to
			// each (salary_structure_assignment_contract.js)
			if (frappe.model.can_create('Labor Contract') && window.tiqn_create_contracts) {
				listview.page.add_inner_button(__('Create Labor Contract'), () =>
					tiqn_create_contracts(listview.get_checked_items(true), () => listview.refresh())
				);
			}
		},
	});

	function tiqn_contract_salary_download() {
		const d = new frappe.ui.Dialog({
			title: __('Download Contract Salary'),
			size: 'large',
			fields: [
				{
					fieldtype: 'HTML',
					fieldname: 'intro',
					options: `<p class="text-muted small" style="margin-bottom: var(--margin-sm);">${__(
						'An Excel file in the layout of the HR salary file. To change a salary, edit the amounts AND the effective date, then import the file back: unchanged rows are skipped.'
					)}</p>`,
				},
				// --- What to download -------------------------------------------------
				{ fieldtype: 'Section Break', label: __('Salary') },
				{
					fieldname: 'mode',
					fieldtype: 'Select',
					label: __('Download'),
					options: [
						{ value: 'in_force', label: __('Current salary (to edit and import back)') },
						{ value: 'history', label: __('Every salary assignment (history, to look at only)') },
					],
					default: 'in_force',
					reqd: 1,
				},
				{ fieldtype: 'Column Break' },
				{
					fieldname: 'salary',
					fieldtype: 'Select',
					label: __('Employees'),
					options: [
						{ value: '', label: __('All') },
						{ value: 'With Salary', label: __('With Salary') },
						{ value: 'Without Salary', label: __('Without Salary') },
					],
					default: '',
					description: __('Without Salary: the employees to fill in (e.g. new hires).'),
				},
				{ fieldname: 'salary_level', fieldtype: 'Int', label: __('Salary Level'), description: __('Empty: every level.') },
				// --- Which employees -------------------------------------------------
				{ fieldtype: 'Section Break', label: __('Filter Employees'), collapsible: 1 },
				{
					fieldname: 'employee_status',
					fieldtype: 'Select',
					label: __('Employee Status'),
					options: [
						{ value: 'Active', label: __('Active') },
						{ value: 'Inactive', label: __('Inactive') },
						{ value: '', label: __('Active and Inactive') },
					],
					default: 'Active',
				},
				{ fieldname: 'employee', fieldtype: 'Link', options: 'Employee', label: __('Employee') },
				{
					fieldname: 'direct_indirect',
					fieldtype: 'Select',
					label: __('Direct / Indirect'),
					options: [
						{ value: '', label: '' },
						{ value: 'Direct', label: __('Direct') },
						{ value: 'Indirect', label: __('Indirect') },
						{ value: 'Management', label: __('Management') },
					],
				},
				{ fieldtype: 'Column Break' },
				{ fieldname: 'section', fieldtype: 'Link', options: 'Section', label: __('Section') },
				{ fieldname: 'group', fieldtype: 'Link', options: 'Group', label: __('Group') },
				{ fieldname: 'designation', fieldtype: 'Link', options: 'Designation', label: __('Designation') },
				{ fieldtype: 'Section Break', label: __('Date of Joining'), collapsible: 1 },
				{ fieldname: 'joined_from', fieldtype: 'Date', label: __('Joined From') },
				{ fieldtype: 'Column Break' },
				{ fieldname: 'joined_to', fieldtype: 'Date', label: __('Joined To') },
			],
			primary_action_label: __('Download'),
			primary_action(values) {
				const { mode, ...rest } = values;
				if (values.joined_from && values.joined_to && values.joined_from > values.joined_to) {
					frappe.msgprint(__('Joined From cannot be after Joined To.'));
					return;
				}
				const filters = {};
				Object.entries(rest).forEach(([k, v]) => {
					if (v !== undefined && v !== null && v !== '') filters[k] = v;
				});
				// Select "Active and Inactive" is the empty value: send it explicitly
				filters.employee_status = values.employee_status || '';
				const date = mode === 'in_force' ? frappe.datetime.get_today() : null;
				const url =
					`/api/method/${API}download_contract_salary?filters=${encodeURIComponent(JSON.stringify(filters))}` +
					(date ? `&as_of=${encodeURIComponent(date)}` : '');
				window.open(url);
				d.hide();
			},
		});
		d.show();
	}

	function tiqn_contract_salary_upload(listview) {
		new frappe.ui.FileUploader({
			dialog_title: __('Import Contract Salary'),
			allow_multiple: false,
			restrictions: { allowed_file_types: ['.xlsx'] },
			disable_file_browser: true,
			allow_web_link: false,
			allow_take_photo: false,
			allow_toggle_private: false,
			allow_google_drive: false,
			on_success(file_doc) {
				tiqn_contract_salary_preview(listview, file_doc.name);
			},
		});
	}

	function tiqn_contract_salary_preview(listview, file_name) {
		frappe.call({
			method: API + 'preview_import',
			args: { file_name },
			freeze: true,
			freeze_message: __('Reading the file...'),
			error() {
				frappe.call({ method: API + 'discard_upload', args: { file_name } });
			},
		}).then((r) => {
			if (r.message) tiqn_contract_salary_dialog(listview, file_name, r.message);
		});
	}

	function tiqn_contract_salary_dialog(listview, file_name, data) {
		let started = false;
		const counts = data.counts || {};
		const todo = (counts.Create || 0) + (counts['Update Draft'] || 0);
		const d = new frappe.ui.Dialog({
			title: __('Import Contract Salary'),
			size: 'extra-large',
			fields: [{ fieldname: 'body', fieldtype: 'HTML' }],
			primary_action_label: __('Import {0} rows', [todo]),
			primary_action() {
				if (!todo) return;
				started = true;
				d.get_primary_btn().prop('disabled', true);
				frappe.call({ method: API + 'start_import', args: { file_name } }).then((r) => {
					if (r.message) tiqn_contract_salary_poll(listview, d, r.message);
				});
			},
		});
		d.fields_dict.body.$wrapper.html(tiqn_contract_salary_table(data));
		if (!todo) d.get_primary_btn().prop('disabled', true);
		d.onhide = () => {
			if (!started) {
				frappe.call({ method: API + 'discard_upload', args: { file_name } });
			}
		};
		d.show();
	}

	function tiqn_contract_salary_table(data) {
		const esc = frappe.utils.escape_html;
		const counts = data.counts || {};
		const money = (v) => format_currency(v || 0, 'VND', 0);
		const rows = (data.rows || [])
			.map((r) => {
				const color = ACTION_COLOR[r.action] || 'gray';
				return `<tr>
					<td>${esc(String(r.row))}</td>
					<td>${esc(r.employee)}<div class="text-muted small">${esc(r.employee_name || '')}</div></td>
					<td><span class="indicator-pill ${color}">${esc(__(r.action))}</span></td>
					<td>${r.level ? `${esc(String(r.level))}<div class="text-muted small">${esc(r.level_title || '')}</div>` : ''}</td>
					<td>${r.from_date ? esc(frappe.datetime.str_to_user(r.from_date)) : ''}</td>
					<td class="text-right">${r.old_gross ? money(r.old_gross) : ''}</td>
					<td class="text-right">${r.gross ? money(r.gross) : ''}</td>
					<td class="text-right ${r.difference < 0 ? 'text-danger' : ''}">${r.difference ? (r.difference > 0 ? '+' : '') + money(r.difference) : ''}</td>
					<td class="text-right">${r.insurance ? money(r.insurance) : ''}</td>
					<td class="small">${esc(r.changes || '')}</td>
					<td class="small">${(r.messages || []).map((m) => esc(m)).join('<br>')}</td>
				</tr>`;
			})
			.join('');
		return `
			<p>${__('Salary in force on {0}', [esc(frappe.datetime.str_to_user(data.as_of))])} ·
				<b>${__('Create')}: ${counts.Create || 0}</b> ·
				<b>${__('Update Draft')}: ${counts['Update Draft'] || 0}</b> ·
				${__('Skip')}: ${counts.Skip || 0} ·
				<span class="${counts.Error ? 'text-danger' : ''}">${__('Error')}: ${counts.Error || 0}</span></p>
			<p class="text-muted small">${__(
				'Nothing is written until you click Import. Import creates DRAFT salary assignments (or overwrites the drafts): check and submit them by hand. Rows with errors are not imported; fix the file and import it again (unchanged rows are skipped).'
			)}</p>
			<div style="max-height: 60vh; overflow: auto;">
				<table class="table table-bordered table-sm">
					<thead><tr>
						<th>${__('Row')}</th><th>${__('Employee')}</th><th>${__('Action')}</th><th>${__('Level')}</th>
						<th>${__('From Date')}</th>
						<th>${__('Old Gross')}</th><th>${__('New Gross')}</th><th>${__('Difference')}</th>
						<th>${__('Insurance Salary')}</th><th>${__('Changed Amounts')}</th>
						<th>${__('Messages')}</th>
					</tr></thead>
					<tbody>${rows}</tbody>
				</table>
			</div>`;
	}

	function tiqn_contract_salary_poll(listview, d, key) {
		const esc = frappe.utils.escape_html;
		const show = (html) => d.fields_dict.body.$wrapper.html(html);
		const tick = () => {
			frappe.call({ method: API + 'import_status', args: { key } }).then((r) => {
				const s = r.message || {};
				if (s.status === 'Queued' || s.status === 'Running') {
					show(`<p>${__('Importing... {0} / {1}', [s.done || 0, s.total || 0])}</p>`);
					setTimeout(tick, 2000);
					return;
				}
				if (s.status === 'Done') {
					const failed = (s.failed || [])
						.map((f) => `<li>${esc(f.employee)}: ${esc(f.message)}</li>`)
						.join('');
					const names = [...(s.created || []), ...(s.updated || [])].map((x) => x.name);
					show(`<p><b>${__('Created {0} draft salary structure assignments.', [(s.created || []).length])}</b></p>
						${(s.updated || []).length ? `<p><b>${__('Overwrote {0} drafts.', [s.updated.length])}</b></p>` : ''}
						<p class="text-muted">${__('They are drafts: open them, check and submit (list: tick, Actions > Submit). Then Create Labor Contract for the appendices.')}</p>
						${failed ? `<p class="text-danger">${__('Failed')}:</p><ul>${failed}</ul>` : ''}`);
					if (names.length) {
						d.set_primary_action(__('Open Imported Drafts'), () => {
							d.hide();
							frappe.set_route('List', 'Salary Structure Assignment', { name: ['in', names], docstatus: 0 });
						});
					} else {
						d.set_primary_action(__('Close'), () => d.hide());
					}
					d.get_primary_btn().prop('disabled', false);
					listview.refresh();
					return;
				}
				show(`<p class="text-danger">${__('The import failed. See the Error Log.')}</p>
					<pre class="small">${esc(s.error || s.status || '')}</pre>`);
				d.set_primary_action(__('Close'), () => d.hide());
				d.get_primary_btn().prop('disabled', false);
			});
		};
		tick();
	}
})();
