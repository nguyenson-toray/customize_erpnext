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
		// Administrator only. Scan: the QR is printed by V4 only, not rolled out yet.
		// Compare: the server enforces it too.
		if (frappe.session.user === "Administrator") {
			listview.page.add_inner_button(__("Scan Printed Registrations"), () => {
				ot_scan_printed_registrations(listview);
			});
			listview.page.add_inner_button(__("Compare with MongoDB"), () => {
				ot_compare_with_mongodb();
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
					ot_show_sync_result(r2.message || {});
					listview.clear_checked_items();
					listview.refresh();
				});
			},
		});
		dialog.show();
	});
}

function ot_show_sync_result(out) {
	const esc = frappe.utils.escape_html;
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
}

// List button "Scan Printed Registrations": scan the 1 x 1 cm QR (= registration ID) printed
// at the top right of Overtime Registration V4 on the hand-signed paper forms, then push
// the scanned registrations to MongoDB. Same server rules as "Sync to MongoDB"
// (imported-from-MongoDB / cancelled / empty registrations are skipped).
function ot_scan_printed_registrations(listview) {
	const esc = frappe.utils.escape_html;
	// name -> { status: "checking" | "ready" | "skipped", rows, synced_before, reason }
	const checked = {};
	let scanner = null;

	if (!document.getElementById("ot-scan-css")) {
		const style = document.createElement("style");
		style.id = "ot-scan-css";
		// small camera box: the printed QR is only 1 x 1 cm, hold the paper close
		style.textContent = `.ot-scan-cam { width: 300px; max-width: 100%; margin: 0 auto 8px; }`;
		document.head.appendChild(style);
	}

	const field = () => dialog.fields_dict.registrations;
	const selected = () => (field().get_value() || []).slice();

	const sync_ready = () => {
		const ready = selected().filter((n) => (checked[n] || {}).status === "ready");
		if (!ready.length) {
			frappe.msgprint(__("No selected registration is ready to sync."));
			return;
		}
		frappe.confirm(__("Sync {0} registration(s) to MongoDB?", [ready.length]), () => {
			frappe.call({
				method: OT_MONGO_METHOD,
				args: { names: ready, dry_run: 0 },
				freeze: true,
				freeze_message: __("Syncing to MongoDB..."),
			}).then((r) => {
				dialog.hide();
				ot_show_sync_result(r.message || {});
				listview.refresh();
			});
		});
	};

	const dialog = new frappe.ui.Dialog({
		title: __("Scan Printed Registrations"),
		size: "large",
		fields: [
			{ fieldtype: "HTML", fieldname: "scan_area" },
			{
				fieldtype: "MultiSelectPills", fieldname: "registrations", label: __("Registration ID"),
				description: __("Scanned QR codes are added here. You can also pick or type IDs (or use a handheld scanner)."),
				get_data: (txt) => frappe.db.get_link_options("Overtime Registration", txt, {}, 20),
				onchange: () => refresh_list(),
			},
			{ fieldtype: "HTML", fieldname: "list_area" },
		],
		primary_action_label: __("Sync to MongoDB"),
		primary_action: sync_ready,
		// Start the camera only once the dialog is in the page: Html5Qrcode looks the
		// camera box up by id and silently gives up if it is not attached yet
		on_page_show() {
			if (scanner) return;
			scanner = new frappe.ui.Scanner({
				container: dialog.fields_dict.scan_area.$wrapper.addClass("barcode-scanner ot-scan-cam"),
				multiple: true, // camera stays on; repeated frames of the same QR are ignored by add()
				on_scan: (result) => add(result && result.decodedText),
			});
			scanner.scan();
		},
		on_hide() {
			scanner && scanner.stop_scan();
		},
	});

	const parse = (text) => {
		text = (text || "").trim();
		// a link to the form also works: .../app/overtime-registration/OTR-...
		const m = text.match(/\/overtime-registration\/([^/?#\s]+)/);
		return m ? decodeURIComponent(m[1]) : text;
	};

	const add = (raw) => {
		const name = parse(raw);
		if (!name || selected().includes(name)) return;
		field().set_value(selected().concat([name]));
		refresh_list();
	};

	const check = (name) => {
		checked[name] = { status: "checking" };
		frappe.call({ method: OT_MONGO_METHOD, args: { names: [name], dry_run: 1 } }).then((r) => {
			const res = r.message || {};
			const ok = (res.ready || [])[0];
			const skip = (res.skipped || [])[0];
			checked[name] = ok
				? { status: "ready", rows: ok.rows, synced_before: ok.synced_before }
				: { status: "skipped", reason: skip ? skip.reason : __("Not found") };
			render();
		}, () => {
			checked[name] = { status: "skipped", reason: __("Check failed") };
			render();
		});
	};

	// pills changed (scan, pick, type, remove): check the new ones, then redraw
	const refresh_list = () => {
		selected().forEach((n) => { if (!checked[n]) check(n); });
		render();
	};

	const status_html = (d) => {
		if (!d || d.status === "checking") return `<span class="text-muted">${__("Checking...")}</span>`;
		if (d.status === "ready") {
			return `<span class="indicator-pill green">${__("Ready")}</span> <small class="text-muted">`
				+ __("{0} row(s)", [d.rows])
				+ (d.synced_before ? " · " + __("synced before, rows will be replaced") : "")
				+ `</small>`;
		}
		return `<span class="indicator-pill red">${__("Skipped")}</span> <small>${esc(d.reason || "")}</small>`;
	};

	const render = () => {
		const names = selected();
		const ready = names.filter((n) => (checked[n] || {}).status === "ready").length;
		dialog.set_primary_action(__("Sync {0} to MongoDB", [ready]), sync_ready);
		const $list = dialog.fields_dict.list_area.$wrapper;
		if (!names.length) {
			$list.html(`<p class="text-muted">${__("Hold the QR code at the top right of each printed form close to the camera.")}</p>`);
			return;
		}
		$list.html(`
			<p><b>${__("Selected: {0}", [names.length])}</b> · ${__("Ready: {0}", [ready])}</p>
			<div style="max-height:30vh;overflow:auto"><table class="table table-bordered table-sm" style="margin:0">
				<tbody>${names.slice().reverse().map((n, i) => `<tr>
					<td style="width:6%">${names.length - i}</td>
					<td style="width:30%"><a href="/app/overtime-registration/${encodeURIComponent(n)}" target="_blank">${esc(n)}</a></td>
					<td>${status_html(checked[n])}</td>
				</tr>`).join("")}</tbody>
			</table></div>`);
	};

	dialog.show();
	const ctl = field();
	// pill removal / picking from the list may not fire onchange (same array instance)
	ctl.$input_area.on("click", ".btn-remove", () => setTimeout(refresh_list, 0));
	ctl.$input.on("awesomplete-selectcomplete", () => setTimeout(refresh_list, 0));
	// typed ID or handheld scanner + Enter: add it even when it is not in the suggestions
	ctl.$input.on("keydown", (e) => {
		if (e.key !== "Enter") return;
		const typed = ctl.$input.val().trim();
		setTimeout(() => {
			if (typed && ctl.$input.val().trim() === typed) {
				ctl.$input.val("");
				add(typed);
			}
		}, 50);
	});
	render();
}

// List button "Compare with MongoDB": OT rows of ERPNext vs the legacy OtRegister for a
// date range, compared per employee + date on the time slots. Read-only, changes nothing.
function ot_compare_with_mongodb() {
	const dialog = new frappe.ui.Dialog({
		title: __("Compare with MongoDB"),
		fields: [
			{ fieldname: "from_date", fieldtype: "Date", label: __("From Date"), reqd: 1,
				default: frappe.datetime.week_start() },
			{ fieldtype: "Column Break" },
			{ fieldname: "to_date", fieldtype: "Date", label: __("To Date"), reqd: 1,
				default: frappe.datetime.week_end() },
		],
		primary_action_label: __("Compare"),
		primary_action(values) {
			frappe.call({
				method: "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb.compare_with_mongodb",
				args: values,
				freeze: true,
				freeze_message: __("Comparing with MongoDB..."),
			}).then((r) => {
				dialog.hide();
				ot_show_compare_result(r.message || {});
			});
		},
	});
	dialog.show();
}

function ot_show_compare_result(res) {
	const esc = frappe.utils.escape_html;
	const diffs = res.diffs || [];
	const kinds = {
		time_diff: { label: __("Different time"), color: "orange" },
		erp_only: { label: __("Only in ERPNext"), color: "blue" },
		mongo_only: { label: __("Only in MongoDB"), color: "red" },
	};
	const fmt_date = (d) => frappe.datetime.str_to_user(d);
	const side_html = (slots, is_erp) => {
		if (!slots.length) return `<span class="text-muted">—</span>`;
		return slots.map((s) => {
			const created = (src) => src.created
				? ` <span class="text-muted">· ${__("created")} ${esc(frappe.datetime.str_to_user(src.created))}</span>`
				: "";
			const refs = s.sources.map((src) => {
				if (!is_erp) return esc(src.ref || "?") + created(src);
				let ref = `<a href="/app/overtime-registration/${encodeURIComponent(src.ref)}" target="_blank">${esc(src.ref)}</a>`;
				if (src.request_no) ref += ` <span class="text-muted">(${esc(src.request_no)})</span>`;
				else if (!src.synced) ref += ` <span class="text-muted">· ${__("not synced")}</span>`;
				return ref + created(src);
			}).join("<br>");
			return `<div><b>${esc(s.begin)}–${esc(s.end)}</b> <small>${refs}</small></div>`;
		}).join("");
	};

	const counts = {};
	diffs.forEach((d) => { counts[d.kind] = (counts[d.kind] || 0) + 1; });
	let html = `<p>${__("{0} to {1}", [fmt_date(res.from_date), fmt_date(res.to_date)])} · `
		+ __("Employee-days: ERPNext {0}, MongoDB {1}, identical {2}", [res.erp_pairs, res.mongo_pairs, res.matched])
		+ `</p>`;
	if (res.zero_hour) {
		html += `<p class="text-muted">${__("{0} 0-hour row(s) in MongoDB (begin = end) were not compared.", [res.zero_hour])}</p>`;
	}

	if (!diffs.length) {
		html += `<div class="alert alert-success" style="margin:0">${__("No differences: ERPNext and MongoDB have the same OT for this period.")}</div>`;
	} else {
		html += `<p>` + Object.keys(kinds).filter((k) => counts[k]).map((k) =>
			`<span class="indicator-pill ${kinds[k].color}" style="margin-right:6px">${kinds[k].label}: ${counts[k]}</span>`
		).join("") + `</p>`;
		html += `<div style="max-height:62vh;overflow:auto"><table class="table table-bordered table-sm" style="font-size:13px;margin:0">
			<thead style="position:sticky;top:0;background:var(--card-bg)"><tr>
				<th style="width:9%">${__("Date")}</th>
				<th style="width:22%">${__("Employee")}</th>
				<th style="width:13%">${__("Difference")}</th>
				<th>${__("ERPNext")}</th>
				<th>${__("MongoDB")}</th>
			</tr></thead><tbody>`;
		html += diffs.map((d) => `<tr>
			<td>${esc(fmt_date(d.date))}</td>
			<td><b>${esc(d.employee)}</b> - ${esc(d.employee_name || "")}</td>
			<td><span class="indicator-pill ${kinds[d.kind].color}">${kinds[d.kind].label}</span></td>
			<td>${side_html(d.erp, true)}</td>
			<td>${side_html(d.mongo, false)}</td>
		</tr>`).join("");
		html += `</tbody></table></div>`;
	}

	const dialog = new frappe.ui.Dialog({
		title: __("ERPNext vs MongoDB"),
		size: "extra-large",
		fields: [{ fieldtype: "HTML", options: html }],
		primary_action_label: __("Compare again"),
		primary_action() {
			dialog.hide();
			ot_compare_with_mongodb();
		},
	});
	dialog.show();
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
