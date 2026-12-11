// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Preview: the Body being edited (saved or not) rendered with the Preview Contract, opened in
// the same editable page as Print Contract (labor_contract_print.js).
frappe.ui.form.on('Labor Contract Template', {
	refresh(frm) {
		frm.add_custom_button(__('Preview'), () => {
			if (!frm.doc.preview_contract) {
				frappe.msgprint(__('Set the Preview Contract first.'));
				return;
			}
			const tab = window.tiqn_lc_print ? tiqn_lc_print.open_tab() : null;
			frappe
				.call({
					method: 'customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract_print.preview_template',
					args: { body: frm.doc.body, contract: frm.doc.preview_contract, kind: frm.doc.document_type },
					freeze: true,
				})
				.then((r) => {
					const data = r.message || {};
					if ((data.missing || []).length) {
						frappe.show_alert({ message: data.missing.join('<br>'), indicator: 'orange' }, 10);
					}
					tiqn_lc_print.write_tab(tab, data.html);
				})
				.catch(() => tab && tab.close());
		});
	},
});
