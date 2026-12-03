// overtime_registration_list.js - List View customizations for Overtime Registration

frappe.listview_settings["Overtime Registration"] = {
	onload: function (listview) {
		listview.page.add_inner_button(__("Help"), function () {
			show_ot_help_dialog();
		});
		// Same roles as the form button; the server enforces them too
		if (frappe.user.has_role(["System Manager", "HR Manager", "HR User"])) {
			listview.page.add_inner_button(__("Sync to MongoDB"), () => {
				ot_sync_selected_to_mongodb(listview);
			});
		}
	}
};

const OT_MONGO_METHOD =
	"customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb.sync_many_to_mongodb";

// List button "Sync to MongoDB" (ticked rows): the server classifies the selection first
// (dry run). Registrations imported FROM MongoDB (rows "Request number: ..."),
// cancelled ones and ones without a complete row are listed as skipped and never pushed.
function ot_sync_selected_to_mongodb(listview) {
	const names = listview.get_checked_items(true);
	if (!names.length) {
		frappe.msgprint(__("Select at least one registration."));
		return;
	}
	frappe.call({
		method: OT_MONGO_METHOD,
		args: { names, dry_run: 1 },
		freeze: true,
		freeze_message: __("Checking..."),
	}).then((r) => {
		const res = r.message || {};
		const ready = res.ready || [];
		const skipped = res.skipped || [];
		const esc = frappe.utils.escape_html;

		let html = "";
		if (ready.length) {
			html += `<p><b>${__("Will be synced ({0})", [ready.length])}</b></p><ul>`;
			html += ready.map((d) => `<li>${esc(d.name)} · ${__("{0} row(s)", [d.rows])}${
				d.synced_before ? ` · <i>${__("synced before, rows will be replaced")}</i>` : ""
			}</li>`).join("");
			html += "</ul>";
		}
		if (skipped.length) {
			html += `<p><b>${__("Skipped ({0})", [skipped.length])}</b></p><ul>`;
			html += skipped.map((d) => `<li>${esc(d.name)}: ${esc(d.reason)}</li>`).join("");
			html += "</ul>";
		}

		if (!ready.length) {
			frappe.msgprint({ title: __("Nothing to sync"), message: html, indicator: "orange" });
			return;
		}

		const dialog = new frappe.ui.Dialog({
			title: __("Sync to MongoDB"),
			fields: [{ fieldtype: "HTML", options: `<div style="max-height:60vh;overflow:auto">${html}</div>` }],
			primary_action_label: __("Sync {0} registration(s)", [ready.length]),
			primary_action() {
				dialog.hide();
				frappe.call({
					method: OT_MONGO_METHOD,
					args: { names: ready.map((d) => d.name), dry_run: 0 },
					freeze: true,
					freeze_message: __("Syncing to MongoDB..."),
				}).then((r2) => {
					const out = r2.message || {};
					const synced = out.synced || [];
					const failed = (out.failed || []).concat(
						(out.skipped || []).map((d) => ({ name: d.name, error: d.reason }))
					);
					const rows = synced.reduce((s, d) => s + d.inserted, 0);
					let msg = `<p>${__("Synced {0} registration(s), {1} row(s) to MongoDB", [synced.length, rows])}</p>`;
					if (failed.length) {
						msg += `<p><b>${__("Not synced ({0})", [failed.length])}</b></p><ul>`
							+ failed.map((d) => `<li>${esc(d.name)}: ${esc(d.error)}</li>`).join("")
							+ "</ul>";
					}
					frappe.msgprint({
						title: __("Sync to MongoDB"),
						message: msg,
						indicator: failed.length ? "orange" : "green",
					});
					listview.clear_checked_items();
					listview.refresh();
				});
			},
		});
		dialog.show();
	});
}

function show_ot_help_dialog() {
	if (!document.getElementById("ot-help-dialog-css")) {
		const style = document.createElement("style");
		style.id = "ot-help-dialog-css";
		style.textContent = `
.ot-help { font-size: 15px; }
.ot-help ol { margin: 0; padding-left: 26px; }
.ot-help li { margin-bottom: 22px; line-height: 1.6; }
.ot-help li b { color: var(--text-color); }
.ot-help li > b:first-child { font-size: 16px; }
.ot-help .ot-help-sub {
    margin: 8px 0 0; padding-left: 20px; font-size: 13.5px; color: var(--text-muted);
}
.ot-help .ot-help-sub li { margin-bottom: 6px; }
.ot-help .ot-help-tip {
    margin-top: 20px; padding: 12px 16px; border-radius: 8px;
    background: var(--bg-light-gray, rgba(140, 140, 140, 0.1));
    font-size: 13.5px; color: var(--text-muted);
}
.ot-help .ot-help-tip a { color: var(--text-color); text-decoration: underline; }
`;
		document.head.appendChild(style);
	}

	const steps = [
		{
			title: __("Create the request"),
			html: __("Click <b>+ Overtime Registration (+ Thêm đăng ký tăng ca)</b> (top right of this list) to open a new form.")
		},
		{
			title: __("Get the employees"),
			html: __("Click <b>{0}</b>, then in the window that opens: pick a <b>Group</b>, a <b>Week</b>, one or more <b>days</b>, the <b>begin/end time</b> and the <b>reason</b>.", ["Get Employees By Group"]),
			sub: [__("On the right side, tick the employees to add (type a name or ID to search).")]
		},
		{
			title: __("Add and repeat"),
			html: __("Click <b>Add Selected</b> — the rows are written immediately and the window stays open."),
			sub: [
				__("Need another day, time or group? Just choose again and click Add Selected — no need to start over."),
				__("If an entry matches one already in the list (same employee, same date, same/overlapping time), the system asks whether to replace it or keep the existing one.")
			]
		},
		{
			title: __("Check and save"),
			html: __("Click <b>Close</b> when done. Review the list — use <b>View Summary Table</b> to see everyone at a glance — then click <b>Save</b>.")
		},
		{
			title: __("Correct or cancel"),
			html: __("Saving completes the registration. To correct it, open the request, edit it and click <b>Save</b>. To cancel it, open the request and click <b>…</b>, then <b>Delete</b> (if you have permission).")
		}
	];

	const items = steps.map(s => {
		const sub = s.sub
			? "<ul class=\"ot-help-sub\">" + s.sub.map(x => "<li>" + x + "</li>").join("") + "</ul>"
			: "";
		return "<li><b>" + frappe.utils.escape_html(s.title) + "</b><br>" + s.html + sub + "</li>";
	}).join("");

	const dialog = new frappe.ui.Dialog({
		title: __("How to register overtime"),
		size: "large",
		fields: [{
			fieldtype: "HTML",
			options: "<div class=\"ot-help\"><ol>" + items + "</ol>"
				+ "<div class=\"ot-help-tip\">"
				+ __("Want screenshots? See the {0} course.", [
					"<a href=\"https://erp.tiqn.local:8888/lms/courses/erpnext-registration\" target=\"_blank\">"
					+ __("Overtime Registration") + "</a>"
				])
				+ "</div></div>"
		}],
		primary_action_label: __("Got it"),
		primary_action: function () {
			dialog.hide();
		}
	});
	dialog.show();
}
