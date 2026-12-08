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
			header: (el.querySelector('.lc-ref') || {}).innerText || '',
			body: el.querySelector('.lc-body').innerHTML,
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

	function show_skipped(skipped, printed) {
		if (!skipped.length) return;
		const esc = frappe.utils.escape_html;
		const rows = skipped
			.map(
				(s) => `<tr><td>${esc(s.name)}<div class="text-muted small">${esc(s.employee_name || '')}</div></td>
					<td class="small">${s.reasons.map(esc).join('<br>')}</td></tr>`
			)
			.join('');
		frappe.msgprint({
			title: __('{0} printed · {1} not printed', [printed, skipped.length]),
			indicator: printed ? 'orange' : 'red',
			message: `<table class="table table-bordered table-sm"><thead><tr><th>${__('Document')}</th><th>${__('Missing')}</th></tr></thead><tbody>${rows}</tbody></table>`,
			wide: true,
		});
	}

	// names: Labor Contract names. Asks the document date (printed under the national motto:
	// "Quảng Ngãi, Ngày …"; default today, also editable on the page).
	function start(names) {
		if (!names || !names.length) {
			frappe.msgprint(__('Select the documents to print.'));
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __('Print Contract'),
			fields: [
				{
					fieldname: 'document_date',
					fieldtype: 'Date',
					label: __('Document Date'),
					default: frappe.datetime.get_today(),
					reqd: 1,
					description: __('Printed as "Quảng Ngãi, Ngày …" at the top. It can also be edited on the page.'),
				},
			],
			primary_action_label: __('Open {0} document(s)', [names.length]),
			primary_action(values) {
				d.hide();
				const tab = open_tab();
				frappe
					.call({
						method: `${API}prepare_print`,
						args: { names, document_date: values.document_date },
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
			},
		});
		d.show();
	}

	return { open_tab, write_tab, start };
})();
