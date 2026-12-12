// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt
/**
 * Employee Promotion / Employee Transfer — restrict the "Add Employee Property" picker
 * and let past records be recorded for employees who are no longer Active.
 *
 * Stock hrms/hr/employee_property_update.js offers an EXCLUDE list, so the picker ends
 * up listing ~80 Employee fields (bank_ac_no, blood_group, shoe_size, ...). Here it is
 * turned into a short ALLOW list of the organisational fields a promotion/transfer is
 * actually about.
 *
 * How the override takes effect — this file is loaded through the `doctype_js` hook,
 * which frappe appends AFTER the doctype's own .js (frappe/desk/form/meta.py:111).
 * Both end up in one `__js` blob run as a single `new Function(...)` body
 * (script_manager.js:191), which means:
 *   - `cur_frm.events[handler] = <last one registered>` (script_manager.js:42), so the
 *     handlers below REPLACE the HRMS ones. The stock `refresh` keeps working untouched
 *     because it calls `frm.events.setup_employee_property_button(frm, table)` — which
 *     resolves to our version.
 *   - `show_dialog()` from the HRMS file is in scope here and is reused as-is, together
 *     with its `render_dynamic_field` / `add_to_details` / `validate_duplicate` helpers.
 *
 * Keep ALLOWED_PROPERTY_FIELDS in sync with ALLOWED_FIELDS in
 * customize_erpnext/overrides/employee_property/work_history.py (the server-side guard).
 */

// Order here is the order shown in the dropdown.
const ALLOWED_PROPERTY_FIELDS = [
	"department",
	"custom_section",
	"custom_group",
	"designation",
	"reports_to",
	"employment_type",
];

// Past promotions/transfers still have to be recordable for people on maternity leave
// (Inactive) or who have already left. "Left " with a trailing space is real data on
// this site — both spellings must be listed or those employees drop out of the picker.
const PROPERTY_EMPLOYEE_STATUSES = ["Active", "Inactive", "Left "];

frappe.ui.form.on(cur_frm.doctype, {
	setup: function (frm) {
		frm.set_query("employee", function () {
			return {
				filters: {
					status: ["in", PROPERTY_EMPLOYEE_STATUSES],
				},
			};
		});
	},

	setup_employee_property_button: function (frm, table) {
		frm.fields_dict[table].grid.add_custom_button(__("Add Employee Property"), () => {
			if (!frm.doc.employee) {
				frappe.msgprint(__("Please select Employee first."));
				return;
			}

			frappe.model.with_doctype("Employee", () => {
				const meta = frappe.get_meta("Employee");
				const allowed_fields = [];

				ALLOWED_PROPERTY_FIELDS.forEach((fieldname) => {
					const df = meta.fields.find((d) => d.fieldname === fieldname);
					if (!df) {
						// Field was renamed or removed on this site — skip it rather than
						// offering a property the server cannot apply.
						console.warn(`Employee has no field "${fieldname}", skipped`);
						return;
					}
					// Nhãn trần, không kèm "(custom_group)". HRMS gốc dán fieldname vào để
					// phân biệt các field trùng nhãn khi dropdown liệt kê cả ~80 field
					// Employee; allow-list 6 field ở đây không có nhãn nào trùng nên phần
					// đuôi đó chỉ làm rối người dùng.
					allowed_fields.push({
						label: __(df.label, null, df.parent),
						value: df.fieldname,
					});
				});

				show_dialog(frm, table, allowed_fields);
			});
		});
	},
});

// Contract appendix (Labor Contract, document type Appendix). Ticking "Create Contract
// Appendix" before submitting creates it on submit; this button covers a forgotten tick,
// and since 11/12/2026 also works on the saved DRAFT: the document itself can only be
// submitted from its date, the appendix is printed and signed before (C1).
// A separate frappe.ui.form.on block: refresh handlers are queued, so the HRMS one
// still runs.
frappe.ui.form.on(cur_frm.doctype, {
	refresh: function (frm) {
		if (frm.is_new() || frm.doc.docstatus === 2) {
			return;
		}
		frappe.call({
			method: "customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract.get_contract_appendix",
			args: { doctype: frm.doctype, name: frm.doc.name },
			callback: function (r) {
				const info = r.message || {};
				if (!info.allowed) {
					return;
				}
				if (info.appendix) {
					frm.add_custom_button(__("Contract Appendix"), () =>
						frappe.set_route("Form", "Labor Contract", info.appendix)
					, __("View"));
				} else if (info.can_create) {
					frm.add_custom_button(__("Create Contract Appendix"), async () => {
						if (frm.is_dirty()) {
							await frm.save();
						}
						frappe.call({
							method: "customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract.create_contract_appendix",
							args: { doctype: frm.doctype, name: frm.doc.name },
							freeze: true,
							callback: function (res) {
								if (res.message) {
									frappe.set_route("Form", "Labor Contract", res.message);
								}
							},
						});
					});
				}
			},
		});
	},
});

// ---------------------------------------------------------------------------
// Change Salary (overrides/payroll/salary_change.py, user 11/12/2026). The salary
// structure assignment (SSA) comes first: tick Change Salary, then "Create Salary
// Assignment" (new SSA prefilled from the previous one, From Date = this date) or choose
// the SSA of that day. Submitting needs it submitted; the appendix is then LC.
// ---------------------------------------------------------------------------
const TIQN_PROPERTY_DATE_FIELD = { "Employee Promotion": "promotion_date", "Employee Transfer": "transfer_date" };
const TIQN_SALARY_CHANGE_API = "customize_erpnext.overrides.payroll.salary_change.";

function tiqn_salary_summary(frm) {
	const field = frm.fields_dict.custom_salary_summary;
	if (field) field.$wrapper.html("");
	if (frm.is_new() || !frm.doc.custom_change_salary) {
		return;
	}
	frappe
		.call({ method: `${TIQN_SALARY_CHANGE_API}salary_change_summary`, args: { doctype: frm.doctype, name: frm.doc.name } })
		.then((r) => {
			const s = r.message || {};
			if (!s.allowed) return;
			const ssa_ok = s.ssa && s.docstatus !== 2;
			if (frm.doc.docstatus === 0 && !ssa_ok && s.can_create) {
				frm.add_custom_button(__("Create Salary Assignment"), () => tiqn_new_salary_assignment(frm));
			}
			if (!field || !s.ssa) return;
			const num = (v) => format_number(flt(v), null, 0);
			const status = { 0: __("Draft"), 1: __("Submitted"), 2: __("Cancelled") }[s.docstatus];
			const color = { 0: "orange", 1: "green", 2: "red" }[s.docstatus];
			let change = "";
			if (s.previous) {
				const diff = flt(s.new_gross) - flt(s.old_gross);
				const pct = flt(s.old_gross) ? ` (${diff >= 0 ? "+" : ""}${((diff / s.old_gross) * 100).toFixed(1)}%)` : "";
				change = `${__("Contract Gross")}: ${num(s.old_gross)} → <b>${num(s.new_gross)}</b>${pct}`;
				if (!s.changes) change += ` · <span class="text-warning">${__("same salary")}</span>`;
				else if (diff < 0) change += ` · <span class="text-danger">${__("salary decrease")}</span>`;
			} else {
				change = `${__("Contract Gross")}: <b>${num(s.new_gross)}</b> (${__("first salary assignment")})`;
			}
			field.$wrapper.html(`<div class="small" style="padding-top: 22px">
				<span class="indicator-pill ${color}">${frappe.utils.escape_html(status || "")}</span> ${change}</div>`);
		});
}

async function tiqn_new_salary_assignment(frm) {
	if (frm.is_dirty()) {
		await frm.save();
	}
	const r = await frappe.call({
		method: `${TIQN_SALARY_CHANGE_API}new_salary_assignment`,
		args: { doctype: frm.doctype, name: frm.doc.name },
		freeze: true,
	});
	const values = r.message;
	if (!values) return;
	frappe.model.with_doctype("Salary Structure Assignment", () => {
		const doc = frappe.model.get_new_doc("Salary Structure Assignment");
		Object.assign(doc, values);
		frappe.set_route("Form", "Salary Structure Assignment", doc.name);
	});
}

frappe.ui.form.on(cur_frm.doctype, {
	setup: function (frm) {
		frm.set_query("custom_salary_structure_assignment", () => ({
			filters: {
				employee: frm.doc.employee || "",
				from_date: frm.doc[TIQN_PROPERTY_DATE_FIELD[frm.doctype]] || "",
				docstatus: ["<", 2],
			},
		}));
	},
	refresh: function (frm) {
		tiqn_salary_summary(frm);
		tiqn_auto_submit_intro(frm);
	},
	custom_auto_submit_on_effective_date: function (frm) {
		tiqn_auto_submit_intro(frm);
	},
	custom_change_salary: function (frm) {
		if (!frm.doc.custom_change_salary) {
			frm.set_value("custom_salary_structure_assignment", null);
		}
	},
	employee: function (frm) {
		frm.set_value("custom_salary_structure_assignment", null);
	},
	promotion_date: function (frm) {
		if (frm.doctype === "Employee Promotion") frm.set_value("custom_salary_structure_assignment", null);
	},
	transfer_date: function (frm) {
		if (frm.doctype === "Employee Transfer") frm.set_value("custom_salary_structure_assignment", null);
	},
});

// Auto Submit on Effective Date (overrides/employee_property/auto_submit.py, job 00:20 daily)
function tiqn_auto_submit_intro(frm) {
	const date = frm.doc[TIQN_PROPERTY_DATE_FIELD[frm.doctype]];
	if (frm.doc.docstatus !== 0 || !frm.doc.custom_auto_submit_on_effective_date || !date) {
		if (frm._tiqn_auto_intro) frm.set_intro("");
		frm._tiqn_auto_intro = false;
		return;
	}
	frm._tiqn_auto_intro = true;
	frm.set_intro(
		__("Will be submitted automatically at 00:20 on {0}. Prepare everything before then (Salary Structure Assignment submitted, contract appendix).", [frappe.datetime.str_to_user(date)]),
		"blue"
	);
}
