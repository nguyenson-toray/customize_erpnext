// overtime_registration_list.js - List View customizations for Overtime Registration

frappe.listview_settings["Overtime Registration"] = {
	onload: function (listview) {
		ot_warn_before_bulk_delete(listview);
		listview.page.add_inner_button(__("Help"), function () {
			show_ot_help_dialog();
		});
		// "Confirm Approved OT" (08/12/2026, was "Scan Printed Registrations"; it replaces the old
		// list button "Sync to MongoDB"): scan the signed paper forms and push them to MongoDB.
		// Admin / HR / CnB, same roles as the form button; the server checks them again (SYNC_ROLES).
		if (customize_erpnext.overtime.can_confirm_approved()) {
			// Rows ticked in the list (user 08/12/2026) start in the dialog's list, checked
			// like scanned IDs; more can be scanned before confirming.
			listview.page.add_inner_button(__("Confirm Approved OT"), () => {
				ot_scan_printed_registrations(listview, listview.get_checked_items(true).map(String));
			});
		}
		// Administrator only; the server enforces it too
		if (frappe.session.user === "Administrator") {
			listview.page.add_inner_button(__("Compare with MongoDB"), () => {
				ot_compare_with_mongodb();
			});
			// Merge the ticked registrations into the one with the largest number (user 11/12/2026)
			listview.page.add_inner_button(__("Merge Registrations"), () => {
				ot_merge_registrations(listview);
			});
			// Shifts chosen in the registrations but not assigned yet; not rolled out to HR (user
			// 18/12/2026). Only when Allow Choosing Shift on OT Registration is on
			frappe.xcall("customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules.get_ot_shift_options")
				.then((r) => {
					if (r && r.enabled) listview.page.add_inner_button(__("Shifts to Assign"), () => ot_shifts_to_assign());
				});
		}
	}
};

frappe.provide("customize_erpnext.overtime");

// "Merge Registrations" (Administrator only; the server checks it too): copy the rows of the
// ticked registrations into the one with the largest number, skip identical rows, then delete
// the others (smaller numbers: deleting the last number would let Frappe reuse it). Printed ones are warned about first (same check as Delete).
function ot_merge_registrations(listview) {
	const esc = frappe.utils.escape_html;
	const names = [...new Set(listview.get_checked_items(true).map(String))].sort();
	if (names.length < 2) {
		frappe.msgprint(__("Tick at least two registrations in the list to merge."));
		return;
	}
	const target = names[names.length - 1];
	const sources = names.slice(0, -1);
	const run = () =>
		frappe
			.call({
				method: "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.merge_ot_registrations",
				args: { names },
				freeze: true,
				freeze_message: __("Merging..."),
			})
			.then((r) => {
				const res = r.message || {};
				listview.clear_checked_items();
				listview.refresh();
				frappe.msgprint({
					title: __("Registrations merged"),
					indicator: "green",
					message:
						`<p>${esc(__("Merged into {0}: {1} row(s) added, {2} identical row(s) skipped, {3} row(s) in total.", [res.target, res.added, res.skipped, res.rows]))}</p>`
						+ `<p>${esc(__("Deleted: {0}", [(res.deleted || []).join(", ")]))}</p>`
						+ `<p><a href="/app/overtime-registration/${encodeURIComponent(res.target)}">${esc(__("Open {0}", [res.target]))}</a></p>`,
				});
			});
	frappe.confirm(
		`<p>${esc(__("Merge {0} registrations into {1} (the largest number)?", [names.length, target]))}</p>`
			+ `<ul><li>${esc(__("The rows of {0} are copied into {1}; rows identical to one already there (same employee, date, begin and end time) are skipped.", [sources.join(", "), target]))}</li>`
			+ `<li>${esc(__("{0} will then be deleted.", [sources.join(", ")]))}</li></ul>`,
		() => customize_erpnext.overtime.confirm_printed_delete(sources, run)
	);
}


// Who may confirm approved OT (push to MongoDB): list "Confirm Approved OT" and the form button.
// Keep in step with SYNC_ROLES in overtime_registration_mongodb.py.
customize_erpnext.overtime.CONFIRM_ROLES = ["System Manager", "HR Manager", "HR User", "CnB"];
customize_erpnext.overtime.can_confirm_approved = function () {
	return frappe.session.user === "Administrator" || frappe.user.has_role(customize_erpnext.overtime.CONFIRM_ROLES);
};

// "Shifts to Assign" (Administrator; the server checks it too): employees whose shift was chosen
// in an overtime registration while the system has no submitted Shift Assignment, or another
// one, for those days. "Create Drafts" makes a Draft Shift Assignment where none exists; a line
// disappears once its Shift Assignment is submitted.
function ot_shifts_to_assign() {
	const esc = frappe.utils.escape_html;
	const fmt = (d) => frappe.datetime.str_to_user(d);
	const METHOD = "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.";
	const link = (doctype, n) => `<a href="/app/${doctype}/${encodeURIComponent(n)}" target="_blank">${esc(n)}</a>`;
	const args = () => ({ from_date: dialog.get_value("from_date") || null, to_date: dialog.get_value("to_date") || null });
	let seq = 0;
	let missing = 0;
	const status = (x) => {
		if (x.assigned) return `<span class="text-danger">${esc(__("Assigned: {0}", [x.assigned]))}</span>`;
		if (x.draft) return `${esc(__("Draft: {0}", [x.draft_shift]))}<br>${link("shift-assignment", x.draft)}`;
		if (x.conflict) return `<span class="text-danger">${esc(__("Two shifts on one day"))}</span>`;
		return `<span class="text-muted">${esc(__("Not assigned"))}</span>`;
	};
	const load = () => {
		const $body = dialog.get_field("result").$wrapper;
		const mine = ++seq;   // an older answer never overwrites a newer one
		dialog.get_primary_btn().prop("disabled", true);
		$body.html(`<div class="text-muted">${esc(__("Loading..."))}</div>`);
		return frappe.xcall(METHOD + "get_ot_shifts_to_assign", args()).then((lines) => {
			if (mine !== seq) return;
			missing = lines.filter((x) => x.can_create).length;
			dialog.get_primary_btn().prop("disabled", !missing);
			if (!lines.length) {
				$body.html(`<div class="text-muted">${esc(__("Every chosen shift is already assigned."))}</div>`);
				return;
			}
			const rows = lines.map((x) => `<tr>
				<td><b>${esc(x.employee)}</b> ${esc(x.employee_name || "")}</td>
				<td>${esc(x.group || "")}</td>
				<td><b>${esc(x.shift_type)}</b></td>
				<td>${status(x)}</td>
				<td>${esc(fmt(x.from_date))}${x.to_date !== x.from_date ? " – " + esc(fmt(x.to_date)) : ""} <span class="text-muted">(${x.days})</span></td>
				<td>${x.registrations.map((n) => link("overtime-registration", n)).join("<br>")}</td>
			</tr>`).join("");
			$body.html(`<p>${esc(__("{0} line(s), {1} without a Shift Assignment. Drafts only count for attendance after they are submitted; then recalculate attendance for days already passed.", [lines.length, missing]))}</p>
				<div style="max-height: 55vh; overflow: auto;"><table class="table table-bordered table-sm" style="margin: 0;">
				<thead><tr><th>${esc(__("Employee"))}</th><th>${esc(__("Group"))}</th><th>${esc(__("Chosen shift"))}</th>
				<th>${esc(__("Shift Assignment"))}</th><th>${esc(__("Dates (days)"))}</th><th>${esc(__("Registrations"))}</th></tr></thead>
				<tbody>${rows}</tbody></table></div>`);
		}, () => { if (mine === seq) $body.html(""); });
	};
	const create = () => {
		frappe.confirm(__("Create {0} Draft Shift Assignment(s)?", [missing]), () => {
			frappe.call({ method: METHOD + "create_draft_shift_assignments", args: args(), type: "POST", freeze: true }).then((r) => {
				const res = r.message || { created: [], errors: [] };
				frappe.show_alert({ message: __("Created {0} Draft Shift Assignment(s)", [res.created.length]), indicator: res.created.length ? "green" : "orange" });
				if (res.errors.length) {
					frappe.msgprint({ title: __("Could not create"), indicator: "orange",
						message: "<ul>" + res.errors.map((e) => `<li><b>${esc(e.employee)}</b>: ${esc(e.error)}</li>`).join("") + "</ul>" });
				}
				load();
			});
		});
	};
	let ready = false;   // the default dates fire onchange while the dialog opens
	const reload = () => { if (ready) load(); };
	const dialog = new frappe.ui.Dialog({
		title: __("Shifts to Assign"),
		size: "extra-large",
		fields: [
			{ fieldname: "from_date", fieldtype: "Date", label: __("From Date"),
				default: frappe.datetime.add_days(frappe.datetime.get_today(), -30), onchange: reload },
			{ fieldtype: "Column Break" },
			{ fieldname: "to_date", fieldtype: "Date", label: __("To Date"), onchange: reload },
			{ fieldtype: "Section Break" },
			{ fieldname: "result", fieldtype: "HTML" },
		],
		primary_action_label: __("Create Drafts"),
		primary_action: create,
		secondary_action_label: __("Open Draft Shift Assignments"),
		secondary_action: () => {
			dialog.hide();
			frappe.set_route("List", "Shift Assignment", { docstatus: 0 });
		},
	});
	dialog.show();
	load().then(() => { ready = true; });
}

// Deleting a registration that was printed (Frappe writes an Access Log for each Print / PDF):
// warn first, then go on with Frappe's own delete. Only a warning: whether the paper was really
// signed is not known. Lives here because the list script runs whenever the doctype is loaded,
// so the form script (Delete in the form menu) uses it too.
// mode "edit" (form Save, user 08/12/2026): same check before saving changes to a printed registration.
customize_erpnext.overtime.confirm_printed_delete = function (names, proceed, mode) {
	const edit = mode === "edit";
	frappe
		.call({
			method: "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.get_ot_print_history",
			args: { names },
			freeze: true,
		})
		.then(
			(r) => {
				const history = r.message || {};
				const printed = names.filter((n) => history[n]);
				if (!printed.length) return proceed();
				const esc = frappe.utils.escape_html;
				const one = printed.length === 1;
				const lines = printed.slice(0, 10).map((n) => {
					const h = history[n];
					const line = __("{0}: printed {1} time(s), last on {2} by {3}", [n, h.count, h.last_on, h.last_by]);
					return `<li>${esc(line)}</li>`;
				});
				if (printed.length > 10) {
					lines.push(`<li>${esc(__("... and {0} more registration(s)", [printed.length - 10]))}</li>`);
				}
				const ask = edit
					? __("Has this registration been printed and signed by the manager? If it has been signed, please do not edit it.")
					: one
					? __("Has this registration been printed and signed by the manager? If it has been signed, please do not delete it.")
					: __("Have these registrations been printed and signed by the manager? If they have been signed, please do not delete them.");
				frappe.warn(
					one
						? __("This registration has been printed")
						: __("{0} registrations have been printed", [printed.length]),
					`<p><b>${esc(ask)}</b></p><ul>${lines.join("")}</ul>`,
					proceed,
					edit ? __("Save anyway") : __("Delete anyway"),
					false,
					edit ? __("Do not save") : __("Do not delete")
				);
			},
			() => proceed() // the check must never stop a delete / save
		);
};

// Actions > Delete: the printed warning before Frappe's own confirm. The menu (desktop and
// phone) reads the click stored on the item each time it opens.
function ot_warn_before_bulk_delete(listview) {
	const label = __("Delete", null, "Button in list view actions menu");
	const $li = listview.page.actions
		.find(`.menu-item-label[data-label="${encodeURIComponent(label)}"]`)
		.closest("li");
	const frappe_delete = $li.data("menu_click");
	if (!frappe_delete) return;
	$li.data("menu_click", () =>
		customize_erpnext.overtime.confirm_printed_delete(
			listview.get_checked_items(true).map(String),
			frappe_delete
		)
	);
}

const OT_MONGO_METHOD =
	"customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb.sync_many_to_mongodb";

// Result of a push to MongoDB (list button "Confirm Approved OT")
function ot_show_sync_result(out) {
	const esc = frappe.utils.escape_html;
	const synced = out.synced || [];
	const failed = (out.failed || []).concat(
		(out.skipped || []).map((d) => ({ name: d.name, error: d.reason }))
	);
	const rows = synced.reduce((s, d) => s + d.inserted, 0);
	let msg = `<p>${__("Confirmed {0} registration(s), {1} row(s) synced to MongoDB", [synced.length, rows])}</p>`;
	if (failed.length) {
		msg += `<p><b>${__("Not confirmed ({0})", [failed.length])}</b></p><ul>`
			+ failed.map((d) => `<li>${esc(d.name)}: ${esc(d.error)}</li>`).join("")
			+ "</ul>";
	}
	frappe.msgprint({
		title: __("Confirm Approved OT"),
		message: msg,
		indicator: failed.length ? "orange" : "green",
	});
}

// List button "Confirm Approved OT" (was "Scan Printed Registrations"): scan the 1 x 1 cm QR (= registration ID) printed
// at the top right of Overtime Registration V4 on the hand-signed paper forms, then push
// the scanned registrations to MongoDB. Same server rules as the form's "Confirm Approved OT"
// (imported-from-MongoDB / cancelled / empty registrations are skipped). An OTR-... ID that
// is not in the system (deleted after printing) or that a deleted registration had before
// is a warning. On a phone the dialog is a bottom sheet: camera, last scan, list, button.
const OT_ID_PATTERN = /^OTR-\d{6}-\d{4,}$/; // naming series OTR-.YY..MM..DD.-.####.

// A handheld scanner types the QR text as keystrokes: Caps Lock flips the case, and a
// Vietnamese keyboard (Unikey / EVKey, Telex) can take the "R" of "OTR" as a tone mark
// ("ỎT-261207-0002"). The QR holds only the ID, so keep its numbers and rebuild "OTR-".
// The Vietnamese keyboard of Windows (VIE) drops the dashes and may add characters in front
// (":00OTR2612170011" for OTR-261217-0011, user 19/12/2026): the text must then hold a real
// date + a serial as the naming series writes it (4 digits, more only above 9999), so a lost
// or doubled digit is refused instead of giving another registration.
function ot_normalize_scanned_id(text) {
	const plain = String(text || "")
		.normalize("NFD")
		.replace(/[\u0300-\u036f]/g, "")
		.replace(/[đĐ]/g, "D")
		.toUpperCase()
		.replace(/\s+/g, "");
	const m = plain.match(/^(?:.*OTR?|O?T?R?)[^0-9A-Z]?(\d{2})(\d{2})(\d{2})([^0-9A-Z]?)(\d{4,})$/);
	if (!m) return text;
	const [, yy, mm, dd, dash, serial] = m;
	if (!dash) {
		const date = new Date(2000 + Number(yy), Number(mm) - 1, Number(dd));
		const real_date = date.getMonth() === Number(mm) - 1 && date.getDate() === Number(dd);
		if (!real_date || (serial.length > 4 && serial[0] === "0")) return text;
	}
	return `OTR-${yy}${mm}${dd}-${serial}`;
}

function ot_scan_printed_registrations(listview, preset = []) {
	const esc = frappe.utils.escape_html;
	// name -> { status: "checking" | "ready" | "skipped", rows, synced_before, group, employees, reason, missing }
	const checked = {};
	let scanner = null;
	let last = null; // latest scan or typed ID, shown under the camera
	let last_raw = { text: null, at: 0 };
	let question = null; // the confirm / message opened by the button, see keep_scans_in_box

	ot_scan_inject_css();

	const field = () => dialog.fields_dict.registrations;
	const selected = () => (field().get_value() || []).slice();
	const state = (name) => checked[name] || { status: "checking" };

	const sync_ready = () => {
		const names = selected();
		const ready = names.filter((n) => state(n).status === "ready");
		if (!ready.length) {
			question = frappe.msgprint(__("No registration in the list is ready to confirm."));
			return;
		}
		let msg = __("Confirm that {0} registration(s) have been printed and signed, and sync them to MongoDB?", [ready.length]);
		if (names.length > ready.length) {
			msg += "<br>" + __("{0} other registration(s) in the list will not be confirmed.", [names.length - ready.length]);
		}
		const confirm = frappe.confirm(msg, () => {
			frappe.call({
				method: OT_MONGO_METHOD,
				args: { names: ready, dry_run: 0 },
				freeze: true,
				freeze_message: __("Confirming and syncing to MongoDB..."),
			}).then((r) => {
				dialog.hide();
				ot_show_sync_result(r.message || {});
				listview.refresh();
			});
		});
		question = confirm;
		// phone: the sheet is lifted over the open dialogs, so the confirm would open under it
		const root = dialog.sheet && document.querySelector(".es-bottom-sheet-root");
		if (root) {
			const z = (parseInt(getComputedStyle(root).zIndex) || 0) + 2;
			confirm.$wrapper.css("z-index", z);
			$(confirm.$wrapper.data("bs.modal")._backdrop).css("z-index", z - 1);
		}
	};

	// Keys typed while the focus is not in the "Add manually" box: a scanned code must still land
	// there. Space is left alone (it presses a focused button; a code never starts with it).
	// - Focus elsewhere in this dialog or on the page (after a click in the list, or after a
	//   removed row took the focus with it): move the focus to the box first.
	// - The question opened by the button is shown and the next paper is scanned: Frappe would
	//   take the scanner's Enter as Yes. Close the question instead (nothing is pushed): the
	//   code goes to the box and the button then shows the new count.
	const keep_scans_in_box = (e) => {
		if (e.ctrlKey || e.metaKey || e.altKey || !e.key || e.key.length !== 1 || e.key === " ") return;
		if (question && question.display) {
			question.hide();
		} else if (window.cur_dialog === dialog) {
			const t = e.target;
			if (t !== document.body && !dialog.$wrapper[0].contains(t)) return;
			if ($(t).is("input, textarea, select, [contenteditable]")) return;
		} else {
			return;
		}
		question = null;
		field().$input.trigger("focus");
	};

	// "Open camera" ticked: start the camera (the dialog is shown by then: Html5Qrcode looks the
	// camera box up by id and silently gives up if it is not in the page); unticked: stop it
	let shown = false; // onchange may run while the dialog is being built
	const toggle_camera = () => {
		if (!shown) return;
		const on = !!dialog.get_value("open_camera");
		const $area = dialog.fields_dict.scan_area.$wrapper;
		$area.toggle(on);
		if (on) {
			if (!scanner) {
				scanner = new frappe.ui.Scanner({
					container: $area.addClass("barcode-scanner ot-scan-cam"),
					multiple: true, // camera stays on; add() turns the repeated frames of one QR into one scan
					on_scan: (result) => add(result && result.decodedText),
				});
			}
			scanner.scan();
		} else if (scanner) {
			scanner.stop_scan();
		}
		// the click left the focus on the check box: give it back for the handheld scanner
		field().$input.trigger("focus");
	};

	const dialog = new frappe.ui.Dialog({
		title: __("Confirm Approved OT"),
		size: "extra-large", // computer: 2 columns, see ot_scan_inject_css
		sheet_on_mobile: true,
		// Frappe turns Enter in a text input into the primary action (Sync). A handheld scanner
		// ends every code with Enter: the first would open the confirm, the next would answer Yes.
		no_submit_on_enter: true,
		fields: [
			// Camera off by default (user 08/12/2026): the handheld scanner / typed IDs need no camera
			{
				fieldtype: "Check", fieldname: "open_camera", label: __("Open camera"), default: 0,
				onchange: () => toggle_camera(),
			},
			{ fieldtype: "HTML", fieldname: "scan_area" },
			{ fieldtype: "HTML", fieldname: "last_scan" },
			{
				// manual entry only: the IDs are shown in the Selected list, the pills are hidden
				fieldtype: "MultiSelectPills", fieldname: "registrations", label: __("Add manually"),
				placeholder: __("Type or pick an ID"),
				// second line: computers only, a phone scans with its camera (user 19/12/2026)
				description: __("Handheld scanner: scan the forms one after another, each ID is added here. You can also type or pick an ID.")
					+ `<div class="ot-scan-keyboard d-none d-md-block">${esc(__("If the Windows keyboard is set to VIE, please switch it to ENG before scanning."))}</div>`,
				get_data: (txt) => frappe.db.get_link_options("Overtime Registration", txt, {}, 20),
				onchange: () => refresh_list(),
			},
			// computer: the Selected list is the right column; phone: it stacks below
			{ fieldtype: "Column Break", fieldname: "selected_column" },
			{ fieldtype: "HTML", fieldname: "list_area" },
		],
		primary_action_label: __("Confirm Approved OT"),
		primary_action: sync_ready,
		on_hide() {
			scanner && scanner.stop_scan();
			document.removeEventListener("keydown", keep_scans_in_box, true);
		},
	});
	dialog.modal_body.addClass("ot-scan");
	dialog.standard_actions.addClass("ot-scan-actions");

	const parse = (text) => {
		// a link to the form also works: .../app/overtime-registration/OTR-...
		const m = text.match(/\/overtime-registration\/([^/?#\s]+)/);
		return ot_normalize_scanned_id(m ? decodeURIComponent(m[1]) : text);
	};

	const warn = () => navigator.vibrate && navigator.vibrate([120, 80, 120, 80, 120]);

	// "ok" | "warn" | "error" | "info": colour of the last-scan bar and of a list row
	const kind_of = (d) => {
		if (d.status === "ready") return "ok";
		if (d.status === "skipped") return d.missing ? "error" : "warn";
		return "info";
	};

	// "Group: X · Total Employees: N · Total Hours: 24" of a ready registration
	// (total hours instead of the row count, user 10/12/2026)
	const ready_facts = (d) => [
		d.group ? __("Group: {0}", [d.group]) : null,
		d.employees != null ? __("Total Employees: {0}", [d.employees]) : null,
		d.hours != null ? __("Total Hours: {0}", [Number(d.hours)]) : null,
	].filter(Boolean);
	// same, as HTML with the values in bold (user 10/12/2026)
	const bold = (v) => `<b>${esc(v)}</b>`;
	const ready_facts_html = (d) => [
		d.group ? __("Group: {0}", [bold(d.group)]) : null,
		d.employees != null ? __("Total Employees: {0}", [bold(d.employees)]) : null,
		d.hours != null ? __("Total Hours: {0}", [bold(Number(d.hours))]) : null,
	].filter(Boolean);

	const status_text = (d) => {
		if (d.status === "ready") {
			return [__("Ready"), ...ready_facts(d)].join(" · ");
		}
		if (d.missing === "deleted") return d.reason + " · " + __("this printed form is no longer valid");
		if (d.missing) return __("Not in the system, the registration may have been deleted");
		return d.status === "skipped" ? d.reason || "" : __("Checking...");
	};
	// status_text as HTML (bold values of a ready registration), for the last-scan bar
	const status_line_html = (d) => d.status === "ready"
		? [esc(__("Ready")), ...ready_facts_html(d)].join(" · ")
		: esc(status_text(d));

	// html: already escaped by the caller
	const show_last = (name, kind, html) => {
		last = name ? { name } : null;
		const $bar = dialog.fields_dict.last_scan.$wrapper;
		const body = name
			? `<b class="ot-scan-last-id">${esc(name)}</b><span>${html}</span>`
			: esc(__("Scan the QR code at the top right of each printed form: hold it close to the camera, or use a handheld scanner."));
		$bar.html(`<div class="ot-scan-last" data-kind="${name ? kind : "hint"}" role="status" aria-live="polite">${body}</div>`);
	};

	const add = (raw) => {
		const text = (raw || "").trim();
		if (!text) return;
		// the camera reports every frame while a QR is in view: one QR held still is one scan
		const now = Date.now();
		const repeat = text === last_raw.text && now - last_raw.at < 2000;
		last_raw = { text, at: now };
		if (repeat) return;
		const name = parse(text);
		if (!OT_ID_PATTERN.test(name)) {
			warn();
			show_last(name.length > 40 ? name.slice(0, 40) + "…" : name, "error", esc(__("Not an overtime registration ID")));
			return;
		}
		if (selected().includes(name)) {
			const d = state(name);
			show_last(name, kind_of(d), esc(__("Already in the list")) + " · " + status_line_html(d));
			return;
		}
		field().set_value(selected().concat([name]));
		show_last(name, "info", esc(__("Checking...")));
		refresh_list();
	};

	const remove = (name) => {
		Promise.resolve(field().set_value(selected().filter((n) => n !== name))).then(() => {
			if (last && last.name === name) show_last(null);
			refresh_list();
		});
	};

	// a checked ID: warn about a missing registration, refresh the last-scan bar if it is the latest
	const report = (name) => {
		const d = state(name);
		if (d.missing) {
			warn();
			// phone: a toast would cover the Sync button; the red bar, row and vibration are enough
			if (!dialog.sheet) frappe.show_alert({ message: name + ": " + status_text(d), indicator: "red" }, 8);
		}
		if (last && last.name === name) show_last(name, kind_of(d), status_line_html(d));
	};

	// one dry-run call for every new ID (a scan = 1, the rows ticked in the list = many)
	const check = (names) => {
		names.forEach((name) => (checked[name] = { status: "checking" }));
		const done = () => {
			names.forEach(report);
			render();
		};
		frappe.call({ method: OT_MONGO_METHOD, args: { names, dry_run: 1 } }).then((r) => {
			const res = r.message || {};
			const ok = Object.fromEntries((res.ready || []).map((d) => [d.name, d]));
			const skip = Object.fromEntries((res.skipped || []).map((d) => [d.name, d]));
			names.forEach((name) => {
				const o = ok[name];
				const k = skip[name];
				checked[name] = o
					? { status: "ready", rows: o.rows, hours: o.hours, synced_before: o.synced_before, group: o.group, employees: o.employees }
					: { status: "skipped", reason: k ? k.reason : __("Not found"), missing: k && k.missing };
			});
			done();
		}, () => {
			names.forEach((name) => (checked[name] = { status: "skipped", reason: __("Check failed") }));
			done();
		});
	};

	// pills changed (scan, pick, type, remove): check the new ones, then redraw
	const refresh_list = () => {
		const fresh = selected().filter((n) => !checked[n]);
		// typed or picked from the suggestions (not through add()): show the newest in the bar too
		const newest = fresh[fresh.length - 1];
		if (newest && !(last && last.name === newest)) show_last(newest, "info", esc(__("Checking...")));
		if (fresh.length) check(fresh);
		render();
	};

	const status_html = (d) => {
		if (d.status === "checking") return esc(__("Checking..."));
		if (d.status === "ready") {
			let html = frappe.ui.badge.html({ label: __("Ready"), theme: "green", size: "sm" }) + " "
				+ ready_facts_html(d).join(" · ")
				+ (d.synced_before ? " · " + esc(__("confirmed before, its rows in MongoDB will be replaced")) : "");
			return html;
		}
		const label = d.missing === "deleted" ? __("Deleted") : d.missing ? __("Not found") : __("Skipped");
		const text = d.missing === "deleted" ? d.reason : d.missing ? status_text(d) : d.reason;
		return frappe.ui.badge.html({ label, theme: d.missing ? "red" : "orange", size: "sm" }) + " " + esc(text || "");
	};

	const row_html = (name, no) => {
		const d = state(name);
		const id = d.missing
			? `<span class="ot-scan-id">${esc(name)}</span>`
			: `<a class="ot-scan-id" href="${frappe.utils.get_form_link("Overtime Registration", name)}" target="_blank">${esc(name)}</a>`;
		return `<div class="ot-scan-item" data-kind="${kind_of(d)}">
			<span class="ot-scan-no">${no}</span>${id}
			<button type="button" class="ot-scan-remove" data-remove="${esc(name)}"
				title="${esc(__("Remove"))}" aria-label="${esc(__("Remove"))} ${esc(name)}">${frappe.utils.icon("x", "sm")}</button>
			<div class="ot-scan-status">${status_html(d)}</div>
		</div>`;
	};

	let drawn = null; // HTML of the list as last drawn
	const render = () => {
		const names = selected();
		const ready = names.filter((n) => state(n).status === "ready").length;
		dialog.set_primary_action(__("Confirm Approved OT ({0})", [ready]), sync_ready);
		const $list = dialog.fields_dict.list_area.$wrapper;
		$list.toggleClass("ot-scan-is-empty", !names.length); // hidden on a phone
		let html;
		if (!names.length) {
			html = `<div class="ot-scan-summary"><b>${esc(__("Selected: {0}", [0]))}</b></div>
				<div class="ot-scan-empty">${esc(__("Nothing yet: scan a QR code or add an ID manually."))}</div>`;
		} else {
			const missing = names.filter((n) => state(n).missing).length;
			const skipped = names.filter((n) => state(n).status === "skipped").length - missing;
			html = `
			<div class="ot-scan-summary">
				<b>${esc(__("Selected: {0}", [names.length]))}</b>
				<span>${esc(__("Ready: {0}", [ready]))}</span>
				${skipped ? `<span>${esc(__("Skipped: {0}", [skipped]))}</span>` : ""}
				${missing ? `<span class="text-danger">${esc(__("Deleted / not found: {0}", [missing]))}</span>` : ""}
			</div>
			<div class="ot-scan-list">${names.slice().reverse().map((n, i) => row_html(n, names.length - i)).join("")}</div>`;
		}
		// Redraw only when something changed. Pressing a button or link of the list takes the
		// focus from the box, and the box's change event (which comes here) runs before the
		// click: a redraw would replace the element under the pointer and lose the click.
		if (html === drawn) return;
		drawn = html;
		$list.html(html);
		$list.find("[data-remove]")
			// keep the focus in the box (no change event, the next scanned code lands there)
			.on("mousedown", (e) => e.preventDefault())
			.on("click", function () {
				remove($(this).attr("data-remove"));
			});
	};

	dialog.show();
	dialog.fields_dict.scan_area.$wrapper.hide(); // until "Open camera" is ticked
	shown = true;
	const ctl = field();
	// pill removal / picking from the list may not fire onchange (same array instance)
	ctl.$input_area.on("click", ".btn-remove", () => setTimeout(refresh_list, 0));
	ctl.$input.on("awesomplete-selectcomplete", () => setTimeout(refresh_list, 0));
	// Handheld scanner, batch of paper forms (user 08/12/2026): each scan = the QR text typed
	// as keystrokes + Enter. The Enter is handled here, before the suggestion list and Frappe
	// see it (Frappe would add any text as it is): the text goes through add() and the box is
	// emptied for the next code, so codes can follow each other fast and a QR code that is not
	// a registration is refused. Only a partial ID with a highlighted suggestion is left to
	// the list (picking a suggestion with the keyboard).
	ctl.$input_area[0].addEventListener(
		"keydown",
		(e) => {
			if (e.key !== "Enter" || e.target !== ctl.$input[0]) return;
			const typed = ctl.$input.val().trim();
			if (!typed) return;
			const list = ctl.awesomplete;
			if (!OT_ID_PATTERN.test(parse(typed)) && list && list.opened && list.index > -1) return;
			e.preventDefault();
			e.stopPropagation();
			ctl.$input.val("");
			list && list.close();
			add(typed);
		},
		true
	);
	document.addEventListener("keydown", keep_scans_in_box, true);
	show_last(null);
	render();
	if (preset.length) Promise.resolve(field().set_value(preset)).then(refresh_list);
}

function ot_scan_inject_css() {
	if (document.getElementById("ot-scan-css")) return;
	const style = document.createElement("style");
	style.id = "ot-scan-css";
	style.textContent = `
.ot-scan .ot-scan-keyboard { margin-top: 4px; font-weight: 600; color: var(--orange-700, #b54708); }
[data-theme="dark"] .ot-scan .ot-scan-keyboard { color: var(--orange-300, #fdba74); }
		/* small camera box: the printed QR is only 1 x 1 cm, hold the paper close */
		.ot-scan .ot-scan-cam { width: 300px; max-width: 100%; margin: 0 auto var(--margin-sm); }
		.ot-scan .ot-scan-last { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--margin-sm);
			min-height: 44px; padding: var(--padding-sm) var(--padding-md); margin-bottom: var(--margin-md);
			border-radius: var(--border-radius-md); background: var(--subtle-fg); color: var(--text-color); }
		.ot-scan .ot-scan-last[data-kind="hint"] { color: var(--text-muted); }
		.ot-scan .ot-scan-last[data-kind="ok"] { background: var(--bg-green); color: var(--text-on-green); }
		.ot-scan .ot-scan-last[data-kind="warn"] { background: var(--bg-orange); color: var(--text-on-orange); }
		.ot-scan .ot-scan-last[data-kind="error"] { background: var(--bg-red); color: var(--text-on-red); }
		.ot-scan .ot-scan-last-id { white-space: nowrap; }
		.ot-scan .ot-scan-summary { display: flex; flex-wrap: wrap; gap: var(--margin-xs) var(--margin-md); margin-bottom: var(--margin-sm); }
		.ot-scan .ot-scan-list { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); container-type: inline-size; }
		.ot-scan .ot-scan-empty { padding: var(--padding-xl) var(--padding-md); border: 1px dashed var(--border-color);
			border-radius: var(--border-radius-md); color: var(--text-muted); text-align: center; }
		.ot-scan .ot-scan-item { display: grid; grid-template-columns: 2em minmax(0, 1fr) auto; align-items: center;
			column-gap: var(--margin-sm); padding: var(--padding-xs) var(--padding-xs) var(--padding-xs) var(--padding-sm); }
		.ot-scan .ot-scan-item + .ot-scan-item { border-top: 1px solid var(--border-color); }
		.ot-scan .ot-scan-item[data-kind="error"] { background: var(--bg-red); }
		.ot-scan .ot-scan-no { color: var(--text-muted); font-size: var(--text-sm); }
		.ot-scan .ot-scan-id { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
		.ot-scan .ot-scan-remove { width: 32px; height: 32px; padding: 0; border: 0; border-radius: var(--border-radius-full);
			background: transparent; color: var(--text-muted); display: inline-flex; align-items: center; justify-content: center; }
		.ot-scan .ot-scan-remove:hover { background: var(--subtle-fg); color: var(--text-color); }
		.ot-scan .ot-scan-status { grid-column: 2 / 4; padding-bottom: var(--padding-xs); font-size: var(--text-sm); color: var(--text-muted); }
		.ot-scan [data-fieldname="registrations"] .tb-selected-value { display: none; }
		/* wide list: number, ID, status and x on one line */
		@container (min-width: 520px) {
			.ot-scan .ot-scan-item { grid-template-columns: 2em max-content minmax(0, 1fr) auto; align-items: start; }
			/* top-aligned (long notes wrap below), text lined up with the middle of the 32px x */
			.ot-scan .ot-scan-no, .ot-scan .ot-scan-id, .ot-scan .ot-scan-status { padding-top: 6px; }
			.ot-scan .ot-scan-status { grid-column: 3; grid-row: 1; padding-bottom: 6px; }
			.ot-scan .ot-scan-remove { grid-column: 4; grid-row: 1; }
		}
		@media (min-width: 768px) {
			.ot-scan .ot-scan-list { max-height: 30vh; overflow: auto; }
		}
		/* computer: camera, last scan and manual entry on the left, the Selected list on the right */
		@media (min-width: 992px) {
			.ot-scan .section-body > .form-column:first-child { flex: 0 0 340px; max-width: 340px; }
			.ot-scan .section-body > .form-column:last-child { flex: 1 1 0; max-width: none; min-width: 0; }
			.ot-scan .ot-scan-list { max-height: max(240px, calc(100vh - 320px)); }
		}
		/* phone sheet and small tablet dialog: one column */
		@media (max-width: 991px) {
			.ot-scan .section-body > .form-column { flex: 0 0 100%; max-width: 100%; }
		}
		/* phone: no help text, finger-sized targets, full-width button */
		@media (max-width: 767px) {
			.ot-scan [data-fieldname="registrations"] .help-box,
			.ot-scan .ot-scan-is-empty { display: none; }
			.ot-scan [data-fieldname="registrations"] input { min-height: 44px; font-size: 16px; }
			/* low camera strip: keep the 300px width (Frappe's 250px scan box must fit), show the middle */
			.ot-scan .ot-scan-cam .scanner-camera { height: 160px; display: flex; align-items: center; justify-content: center; }
			.ot-scan .ot-scan-cam #qr-shaded-region { display: none; }
			.ot-scan .ot-scan-remove { width: 44px; height: 44px; }
			.ot-scan-actions { flex: 1; }
			.ot-scan-actions .btn-modal-primary { width: 100%; }
		}`;
	document.head.appendChild(style);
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
.ot-help-tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border-color); margin-bottom: 16px; }
.ot-help-tabs button {
    border: 0; background: none; padding: 8px 14px; font-size: 15px; color: var(--text-muted);
    border-bottom: 2px solid transparent; margin-bottom: -1px; min-height: 40px;
}
.ot-help-tabs button.active { color: var(--text-color); font-weight: 600; border-bottom-color: var(--text-color); }
.ot-rules h5 { font-size: 16px; margin: 4px 0 10px; }
.ot-rules h5.warn { margin-top: 22px; }
.ot-rules ul { margin: 0; padding-left: 0; list-style: none; }
.ot-rules li { display: flex; gap: 10px; align-items: baseline; margin-bottom: 10px; line-height: 1.55; font-size: 15px; }
.ot-rules .ot-rule-code {
    flex: 0 0 auto; min-width: 36px; text-align: center; font-size: 11.5px; font-weight: 600;
    padding: 1px 6px; border-radius: 6px; background: var(--red-100, #fde8e8); color: var(--red-700, #b42318);
}
.ot-rules li.warn .ot-rule-code { background: var(--orange-100, #fff1e0); color: var(--orange-700, #b54708); }
.ot-rules .ot-help-tip { margin-top: 18px; }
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
			html: __("Click <b>{0}</b>, then in the window that opens: pick a <b>Group</b>, a <b>Week</b>, one or more <b>days</b>, the <b>begin/end time</b> and the <b>reason</b>.", [__("Add Employees")]),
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
		size: "extra-large",
		fields: [{
			fieldtype: "HTML",
			fieldname: "body",
			options: "<div class=\"ot-help\">"
				+ "<div class=\"ot-help-tabs\" role=\"tablist\">"
				+ "<button type=\"button\" class=\"active\" data-tab=\"steps\">" + __("How to register") + "</button>"
				+ "<button type=\"button\" data-tab=\"rules\">" + __("Overtime rules") + "</button></div>"
				+ "<div class=\"ot-help-pane\" data-pane=\"steps\"><ol>" + items + "</ol>"
				+ "<div class=\"ot-help-tip\">"
				+ __("Want screenshots? See the {0} course.", [
					"<a href=\"https://erp.tiqn.local:8888/lms/courses/erpnext-registration\" target=\"_blank\">"
					+ __("Overtime Registration") + "</a>"
				])
				+ "</div></div>"
				+ "<div class=\"ot-help-pane ot-rules\" data-pane=\"rules\" style=\"display:none\">"
				+ "<div class=\"text-muted\">" + __("Loading...") + "</div></div>"
				+ "</div>"
		}],
		primary_action_label: __("Got it"),
		primary_action: function () {
			dialog.hide();
		}
	});
	const $body = dialog.fields_dict.body.$wrapper;
	let rules_loaded = false;
	$body.find(".ot-help-tabs button").on("click", function () {
		const tab = $(this).attr("data-tab");
		$body.find(".ot-help-tabs button").removeClass("active");
		$(this).addClass("active");
		$body.find(".ot-help-pane").hide().filter("[data-pane=\"" + tab + "\"]").show();
		if (tab === "rules" && !rules_loaded) {
			rules_loaded = true;
			ot_load_rules_pane($body.find("[data-pane=\"rules\"]"), () => { rules_loaded = false; });
		}
	});
	dialog.show();
}

// Rules tab: plain-language summary of the checks run when a registration is saved
// (overtime_registration_rules.py). The server says which rules are on and their limits,
// so a rule switched off there (e.g. R15) disappears here too.
function ot_rule_texts(l) {
	return {
		R1: __("Every row needs an employee, a date, a begin time and an end time."),
		R2: __("The begin time must be before the end time."),
		R3: __("Employee not found: that row is dropped when saving."),
		R4: __("Rows of the same employee on the same day must not overlap."),
		R6: __("No overtime on a shift that does not allow it (Sundays and holidays excepted)."),
		R7: __("Overtime must be outside working hours: before the shift, within the lunch break or after the shift. Employees on pregnancy / young-child benefits finish their shift earlier. Sundays and holidays excepted."),
		R8: __("On one day: at most one block before the shift and one block after it, each without gaps."),
		R9: __("Must not overlap the same employee's overtime in another registration (drafts included; cancelled or rejected ones do not count)."),
		R10: __("Together with other registrations, overtime before / after the shift must stay one continuous block. Example: 17:00–19:00 already registered → 19:00–20:00 is fine, 20:00–21:00 is not."),
		R11: __("At most {0}h a day from Monday to Saturday, {1}h on Sundays and holidays, all registrations together.", [l.weekday, l.rest_day]),
		R13: __("No overtime before the employee's joining date, nor from the relieving date onwards."),
		R14: __("The employee has an approved full-day leave on that date."),
		R15: __("More than {0}h in a month or {1}h in a year, all registrations together.", [l.month, l.year]),
		R16: __("A reason is required."),
		R17: __("Pregnancy / young child: overtime starting at the normal end of the shift. The form offers to move it earlier."),
		R18: __("Dates more than {0} days in the past: only HR can register them.", [l.backdate_days]),
		R20: __("One employee can only have one chosen shift a day."),
		R21: __("The chosen shift differs from the one HR assigned: the assigned shift is used."),
		R22: __("The chosen shift is not assigned yet: HR must assign it, otherwise this overtime may not be counted."),
		R19: __("Sending for approval needs an approver (the department's Leave Approver, set by HR)."),
	};
}

function ot_load_rules_pane($pane, on_error) {
	frappe.call({
		method: "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules.get_ot_rule_summary",
		callback: function (r) {
			const data = r.message || {};
			const texts = ot_rule_texts(data.limits || {});
			// R19 is checked by the workflow step, not by RULES
			const rules = (data.rules || []).concat([{ code: "R19", level: "block" }]);
			const list = level => "<ul>" + rules.filter(x => x.level === level && texts[x.code]).map(x =>
				"<li class=\"" + level + "\"><span class=\"ot-rule-code\">" + x.code + "</span><span>"
				+ frappe.utils.escape_html(texts[x.code]) + "</span></li>").join("") + "</ul>";
			$pane.html(
				"<h5>" + frappe.utils.escape_html(__("Cannot be saved when")) + "</h5>" + list("block")
				+ "<h5 class=\"warn\">" + frappe.utils.escape_html(__("Warning only (can still be saved)")) + "</h5>" + list("warn")
				+ "<div class=\"ot-help-tip\">" + frappe.utils.escape_html(__("The rules are checked when you click Add Selected and again when you save. For most errors the form offers a fix (shorten the time or delete the row).")) + "</div>"
			);
		},
		error: function () {
			$pane.html("<div class=\"text-muted\">" + frappe.utils.escape_html(__("Could not load the rules. Please try again.")) + "</div>");
			on_error && on_error();
		}
	});
}
