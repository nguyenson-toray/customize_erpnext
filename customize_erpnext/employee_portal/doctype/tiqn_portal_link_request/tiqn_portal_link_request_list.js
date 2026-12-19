// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// TIQN Portal Link Request list: status colours + "Check Issues" (19/12/2026): shared phones,
// several requests for one employee... Server: employee_portal/link_review.py (read-only).

frappe.listview_settings['TIQN Portal Link Request'] = {
	add_fields: ['status'],
	get_indicator(doc) {
		const color = { Pending: 'orange', Approved: 'green', Rejected: 'red' }[doc.status] || 'gray';
		return [__(doc.status), color, `status,=,${doc.status}`];
	},
	onload(listview) {
		if (!frappe.perm.has_perm('TIQN Portal Link Request', 0, 'write')) return;
		listview.page.add_inner_button(__('Check Issues'), () => link_issues_dialog());
	},
};

function link_issues_dialog() {
	const d = new frappe.ui.Dialog({
		title: __('Check Issues'),
		size: 'extra-large',
		fields: [{ fieldname: 'result', fieldtype: 'HTML' }],
		primary_action_label: __('Refresh'),
		primary_action: () => load(),
	});
	const $body = d.fields_dict.result.$wrapper;
	const load = () => {
		$body.html(`<p class="text-muted">${__('Loading...')}</p>`);
		frappe
			.call({ method: 'customize_erpnext.employee_portal.link_review.get_issues', type: 'GET' })
			.then((r) => $body.html(link_issues_html(r.message || [])))
			.catch(() => $body.html(`<p class="text-danger">${__('Could not load. Please try again.')}</p>`));
	};
	d.show();
	load();
}

function link_issues_html(checks) {
	const esc = (v) => frappe.utils.escape_html(String(v ?? ''));
	// New tab: the dialog stays open while HR corrects the records one by one.
	const link = (doctype, name, text) =>
		name
			? `<a href="${frappe.utils.get_form_link(doctype, name)}" target="_blank" rel="noopener">${esc(text || name)}</a>`
			: '';
	const time = (v) => (v ? esc(frappe.datetime.str_to_user(v)) : '');
	const table = (heads, rows) => `<table class="table table-bordered table-sm" style="margin-bottom: 0;">
		<thead><tr>${heads.map((h) => `<th>${h}</th>`).join('')}</tr></thead>
		<tbody>${rows.map((cells) => `<tr>${cells.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

	const employee_table = (rows) =>
		table(
			[__('Employee'), __('Employee Name'), __('Department'), __('Status'), __('Phone'), __('Zalo Account')],
			rows.map((x) => [
				link('Employee', x.employee),
				esc(x.employee_name),
				esc(x.department),
				esc(__(x.status)),
				esc(x.phone),
				(x.accounts || [])
					.map(
						(a) =>
							`${link('TIQN Portal Account', a.name, a.zalo_name || a.name)} · ${esc(a.phone)}` +
							(a.last_login ? ` <span class="text-muted">(${__('Last Login')}: ${time(a.last_login)})</span>` : '')
					)
					.join('<br>') || '<span class="text-muted">–</span>',
			])
		);
	const request_table = (rows) =>
		table(
			[__('Request'), __('Employee'), __('Employee Name'), __('Zalo Name'), __('Status'), __('Last Requested On')],
			rows.map((x) => [
				link('TIQN Portal Link Request', x.request),
				link('Employee', x.employee),
				esc(x.employee_name),
				esc(x.zalo_name),
				esc(__(x.status)),
				time(x.last_requested_on),
			])
		);

	if (!checks.length) {
		return `<p class="text-success" style="margin: 0;">${__('No issues found.')}</p>`;
	}
	return checks
		.map(
			(c) => `<div style="margin-bottom: 28px;">
				<h5 style="margin: 0 0 4px;">${esc(c.title)} <span class="badge badge-warning">${c.groups.length}</span></h5>
				<p class="text-muted" style="margin-bottom: 10px;">${esc(c.hint)}</p>
				${c.groups
					.map(
						(g) => `<div style="margin-bottom: 14px;">
							<div style="margin-bottom: 4px;"><b>${esc(g.label)}</b> — ${esc(g.note)}</div>
							<div style="overflow-x: auto;">${(g.rows[0].request ? request_table : employee_table)(g.rows)}</div>
						</div>`
					)
					.join('')}
			</div>`
		)
		.join('');
}
