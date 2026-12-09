// Print page: who clicked Print / PDF goes to the document's Activity (user 09/12/2026).
// Frappe only writes an Access Log (batched, not shown on the form). Doctypes are listed in
// customize_erpnext/api/print_log.py (PRINT_LOG_DOCTYPES); the server ignores the others.
// Wraps printit (Print button, Ctrl+P, also the Android /printview fallback) and render_pdf
// (PDF button, Shift+Ctrl+P). Logging never blocks or delays printing.
(() => {
	const proto = frappe.ui.form.PrintView.prototype;
	if (proto.__tiqn_print_log) return;
	proto.__tiqn_print_log = true;

	const DOCTYPES = ["Overtime Registration"];
	const log = (view, action) => {
		const doc = view.frm && view.frm.doc;
		if (!doc || doc.__islocal || !DOCTYPES.includes(doc.doctype)) return;
		frappe
			.xcall("customize_erpnext.api.print_log.log_print", {
				doctype: doc.doctype,
				name: doc.name,
				print_format: view.selected_format(),
				action: action,
			})
			.catch(() => {});
	};

	for (const [method, action] of [
		["printit", "Print"],
		["render_pdf", "PDF"],
	]) {
		const original = proto[method];
		proto[method] = function (...args) {
			try {
				log(this, action);
			} catch (e) {
				console.error(e);
			}
			return original.apply(this, args);
		};
	}
})();
