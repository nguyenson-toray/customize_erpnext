// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

frappe.listview_settings["TIQN Zalo Role Map"] = {
	add_fields: ["access", "disabled", "employee_status"],

	get_indicator(doc) {
		if (doc.disabled) return [__("Disabled"), "gray", "disabled,=,1"];
		if (doc.access === "Blocked") return [__("Blocked"), "red", "access,=,Blocked"];
	},

	onload(listview) {
		if (!frappe.model.can_write("TIQN Zalo Role Map")) return;
		listview.page.add_inner_button(__("Match Employees"), () => match_employees(listview));
	},
};

// Match every row's phone to an employee again. Shows the changes first; hand-picked
// employees (Employee Source = Manual) are never touched.
function match_employees(listview) {
	const method = "customize_erpnext.vehicle_management.zalo_identity.rematch_employees";
	frappe.call({ method, args: { dry_run: 1 }, freeze: true }).then(({ message }) => {
		if (!message.count) {
			frappe.msgprint(__("Every row already matches its phone. Nothing to change."));
			return;
		}
		const esc = frappe.utils.escape_html;
		const rows = message.rows
			.map((r) => {
				const changes = Object.entries(r.changes)
					.map(([field, [from, to]]) => `${esc(field)}: ${esc(from ?? "—")} → ${esc(to ?? "—")}`)
					.join("<br>");
				return `<tr><td>${esc(r.display_name || r.name)}</td><td>${changes}</td></tr>`;
			})
			.join("");
		frappe.confirm(
			`<p>${__("{0} rows will change:", [message.count])}</p>
			<div style="max-height: 50vh; overflow: auto">
			<table class="table table-bordered table-sm"><tbody>${rows}</tbody></table></div>
			<p>${__("Apply these changes?")}</p>`,
			() =>
				frappe.call({ method, args: { dry_run: 0 }, freeze: true }).then(({ message: done }) => {
					frappe.show_alert({ message: __("{0} rows updated", [done.count]), indicator: "green" });
					listview.refresh();
				})
		);
	});
}
