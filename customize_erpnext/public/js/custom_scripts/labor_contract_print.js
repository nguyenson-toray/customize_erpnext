// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Print Contract — loaded with the Labor Contract form + list and the Labor Contract Template form
// (hooks.py doctype_js / doctype_list_js). Server: customize_erpnext/doctype/labor_contract/
// labor_contract_print.py. As the employee cards (employee_cards_preview.js): an EDITABLE page in
// a new tab, then Print (browser) or Download PDF (the edited HTML goes back to the server ->
// wkhtmltopdf -> 1 PDF, or a ZIP of one PDF per document). Edits apply to that print only.

window.tiqn_lc_print = (() => {
	const API = 'customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract_print.';

	// window.open() has to run in the click itself (before waiting for the server) or the
	// browser blocks the popup.
	function open_tab() {
		const tab = window.open('', '_blank');
		if (tab) {
			tab.document.write(
				`<title>${__('Labor Contract')}</title><p style="font:14px sans-serif;padding:24px;color:#555">${__('Preparing the documents…')}</p>`
			);
		}
		return tab;
	}

	function toolbar() {
		const t = (s) => frappe.utils.escape_html(s);
		return `
<style>
	#lc-toolbar { position: fixed; top: 0; left: 0; right: 0; z-index: 9999; background: #f8f9fa;
		border-bottom: 1px solid #dee2e6; padding: 8px 16px; display: flex; align-items: center; gap: 12px;
		font: 13px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; box-shadow: 0 1px 4px rgba(0,0,0,.08); }
	#lc-toolbar .lc-tb-title { font-weight: 600; color: #343a40; }
	#lc-toolbar .lc-tb-hint { color: #6c757d; font-size: 12px; flex: 1; }
	#lc-toolbar button { padding: 5px 16px; border: none; border-radius: 4px; cursor: pointer; font-size: 13px; color: #fff; }
	#lc-btn-print { background: #198754; } #lc-btn-pdf { background: #0d6efd; }
	#lc-toolbar button:disabled { opacity: .6; cursor: wait; }
	@media print { #lc-toolbar { display: none !important; } }
</style>
<div id="lc-toolbar" contenteditable="false">
	<span class="lc-tb-title">${t(__('Labor Contract'))}</span>
	<span class="lc-tb-hint">${t(__('Click on the text to edit it. Edits apply to this print only (the template does not change).'))}</span>
	<button id="lc-btn-print" type="button">${t(__('Print'))}</button>
	<button id="lc-btn-pdf" type="button">${t(__('Download PDF'))}</button>
</div>`;
	}

	// Runs inside the tab: posts the edited documents and saves the file it gets back.
	function tab_script() {
		const conf = {
			url: `${window.location.origin}/api/method/${API}download_pdf`,
			csrf: frappe.csrf_token,
			busy: __('Creating PDF…'),
			label: __('Download PDF'),
			failed: __('PDF failed'),
		};
		return `<script>
(function () {
	const CONF = ${JSON.stringify(conf)};
	document.getElementById('lc-btn-print').addEventListener('click', () => window.print());
	const btn = document.getElementById('lc-btn-pdf');
	btn.addEventListener('click', async () => {
		const els = Array.from(document.querySelectorAll('.lc-doc'));
		const docs = els.map((el) => ({
			name: el.dataset.name,
			kind: el.dataset.kind,
			header: (el.querySelector('.lc-ref') || {}).innerText || '',
			// Employee Self Update Info has no editable body: the server builds that PDF again
			body: (el.querySelector('.lc-body') || {}).innerHTML || '',
		}));
		btn.disabled = true;
		btn.textContent = CONF.busy;
		try {
			const res = await fetch(CONF.url, {
				method: 'POST',
				credentials: 'same-origin',
				headers: { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': CONF.csrf },
				body: JSON.stringify({ docs }),
			});
			if (!res.ok) {
				let msg = res.statusText;
				try {
					const j = await res.json();
					const m = j._server_messages ? JSON.parse(JSON.parse(j._server_messages)[0]).message : j.exception;
					msg = m || msg;
				} catch (e) {}
				alert(CONF.failed + ': ' + String(msg).replace(/<[^>]+>/g, ''));
				return;
			}
			const blob = await res.blob();
			const name = els.length === 1 ? els[0].dataset.file
				: 'Labor Contracts_' + els.length + '_' + new Date().toISOString().slice(0, 10) + '.zip';
			const a = document.createElement('a');
			a.href = URL.createObjectURL(blob);
			a.download = name;
			document.body.appendChild(a);
			a.click();
			a.remove();
			setTimeout(() => URL.revokeObjectURL(a.href), 10000);
		} finally {
			btn.disabled = false;
			btn.textContent = CONF.label;
		}
	});
})();
<\/script>`;
	}

	function write_tab(tab, html) {
		if (!tab) {
			frappe.msgprint(__('The browser blocked the new tab: allow pop-ups for this site and try again.'));
			return;
		}
		const page = html.replace(/<body([^>]*)>/, (_m, attrs) => `<body${attrs}>${toolbar()}`).replace('</body>', `${tab_script()}</body>`);
		tab.document.open();
		tab.document.write(page);
		tab.document.close();
	}

	function show_skipped(skipped, printed, title) {
		if (!skipped.length) return;
		const esc = frappe.utils.escape_html;
		const rows = skipped
			.map(
				(s) => `<tr><td>${esc(s.name)}<div class="text-muted small">${esc(s.employee_name || '')}</div></td>
					<td class="small">${esc(s.kind_label || '')}</td>
					<td class="small">${s.reasons.map(esc).join('<br>')}</td></tr>`
			)
			.join('');
		frappe.msgprint({
			title: title || __('{0} printed · {1} not printed', [printed, skipped.length]),
			indicator: printed ? 'orange' : 'red',
			message: `<table class="table table-bordered table-sm"><thead><tr><th>${__('Document')}</th><th>${__('Print')}</th><th>${__('Missing')}</th></tr></thead><tbody>${rows}</tbody></table>`,
			wide: true,
		});
	}

	// names: Labor Contract names. Asks the document date (printed under the national motto:
	// "Quảng Ngãi, Ngày …"; default today, also editable on the page) and what to print: the
	// contract, the Personal Data Agreement (signed once, with the probation contract) and/or the
	// Employee Self Update Info form - both ticked when a probation contract (new employee) is
	// selected. Each one is a separate file.
	function kinds_of(values) {
		const kinds = [];
		if (values.contract) kinds.push('Contract');
		if (values.agreement) kinds.push('Personal Data Agreement');
		if (values.self_update) kinds.push('Employee Self Update Info');
		if (!kinds.length) {
			frappe.msgprint(__('Choose at least one document to print.'));
			return null;
		}
		return kinds;
	}

	async function start(ticked) {
		// Nothing ticked on the list (user 14/12/2026): choose the documents in the dialog
		const picking = !(ticked && ticked.length);
		let names = picking ? [] : ticked;
		let agreement = 0;
		let self_update = 0;
		if (!picking) {
			const opts = await frappe.call({ method: `${API}print_options`, args: { names } });
			agreement = (opts.message || {}).agreement ? 1 : 0;
			self_update = (opts.message || {}).self_update ? 1 : 0;
		}
		const pick_field = picking
			? [
					{
						fieldname: 'documents',
						fieldtype: 'MultiSelectList',
						label: __('Documents'),
						reqd: 1,
						get_data: (txt) => frappe.db.get_link_options('Labor Contract', txt),
						onchange() {
							names = d.get_value('documents') || [];
							d.set_primary_action(__('Open {0} document(s)', [names.length]), open_documents);
							if (!names.length) return;
							frappe.call({ method: `${API}print_options`, args: { names } }).then((r) => {
								const o = r.message || {};
								d.set_value('agreement', o.agreement ? 1 : 0);
								d.set_value('self_update', o.self_update ? 1 : 0);
							});
						},
					},
			  ]
			: [];
		const has_names = () => {
			if (names.length) return true;
			frappe.msgprint(__('Choose the documents to print.'));
			return false;
		};
		const d = new frappe.ui.Dialog({
			title: __('Print Contract'),
			fields: [
				...pick_field,
				{
					fieldname: 'document_date',
					fieldtype: 'Date',
					label: __('Document Date'),
					default: frappe.datetime.get_today(),
					reqd: 1,
					description: __('Printed as "Quảng Ngãi, Ngày …" at the top. It can also be edited on the page.'),
				},
				{ fieldtype: 'Section Break', label: __('Print') },
				{ fieldname: 'contract', fieldtype: 'Check', label: __('Labor Contract'), default: 1 },
				{
					fieldname: 'agreement',
					fieldtype: 'Check',
					label: __('Personal Data Agreement'),
					default: agreement,
					description: __('Signed once, with the probation contract. Printed as a separate file.'),
				},
				{
					fieldname: 'self_update',
					fieldtype: 'Check',
					label: __('Employee Self Update Info'),
					default: self_update,
					description: __('The employee information form, as the "Generate PDF" button of Employee Self Update Info. Printed as a separate file; not editable on the page.'),
				},
			],
			primary_action_label: __('Open {0} document(s)', [names.length]),
			primary_action: open_documents,
			// Check Data: the same checks as Open (data, template, salary, Self Update Info), nothing
			// opened or printed - to fix the data first.
			secondary_action_label: __('Check Data'),
			secondary_action() {
				if (!has_names()) return;
				const values = d.get_values();
				const kinds = values && kinds_of(values);
				if (!kinds) return;
				frappe
					.call({
						method: `${API}check_print`,
						args: { names, document_date: values.document_date, kinds },
						freeze: true,
						freeze_message: __('Checking the data…'),
					})
					.then((r) => {
						const data = r.message || {};
						const skipped = data.skipped || [];
						if (!skipped.length) {
							frappe.msgprint({
								title: __('Data complete'),
								indicator: 'green',
								message: __('All {0} file(s) are ready to print.', [data.ready]),
							});
							return;
						}
						show_skipped(skipped, data.ready, __('{0} ready · {1} missing data', [data.ready, skipped.length]));
					});
			},
		});
		function open_documents(values) {
				if (!has_names()) return;
				const kinds = kinds_of(values);
				if (!kinds) return;
				d.hide();
				const tab = open_tab();
				frappe
					.call({
						method: `${API}prepare_print`,
						args: { names, document_date: values.document_date, kinds },
						freeze: true,
						freeze_message: __('Preparing the documents…'),
					})
					.then((r) => {
						const data = r.message || {};
						show_skipped(data.skipped || [], (data.printed || []).length);
						if (data.html) {
							write_tab(tab, data.html);
						} else if (tab) {
							tab.close();
						}
					})
					.catch(() => tab && tab.close());
		}
		d.show();
	}

	return { open_tab, write_tab, start };
})();
