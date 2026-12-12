// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

const LC_METHOD = 'customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract';
const CONTRACT_SALARY_METHOD = 'customize_erpnext.overrides.payroll.contract_salary';

frappe.ui.form.on('Labor Contract', {
	refresh(frm) {
		set_start_date_label(frm);
		if (frm.doc.is_opening) {
			frm.set_intro(
				__('Opening contract: signed on paper before salaries were tracked in the system. The salary shown is the opening salary assignment (Labor Contract Settings > Tracking Start Date).'),
				'blue'
			);
		}
		setup_scan_upload(frm);
		lock_signed(frm);
		if (frm.doc.scan) {
			frm.add_custom_button(__('Download Signed Scan'), () => download_scan(frm));
		}
		show_contract_salary(frm);
		// Opened with the employee already set (e.g. from the Employee's connections)
		if (frm.is_new() && frm.doc.employee && !frm.doc.contract_type && !frm.doc.start_date) {
			fill_contract_defaults(frm);
		}
		// Editable print page -> Print / Download PDF (public/js/custom_scripts/labor_contract_print.js)
		if (!frm.is_new() && window.tiqn_lc_print && frappe.model.can_read('Salary Structure Assignment')) {
			frm.add_custom_button(__('Print Contract'), () => tiqn_lc_print.start([frm.doc.name]));
		}
	},

	document_type(frm) {
		set_start_date_label(frm);
		if (frm.is_new() && frm.doc.document_type !== 'Appendix' && !frm.doc.contract_type) {
			fill_contract_defaults(frm);
		}
	},

	// An opening contract was signed on paper (Create Opening Contracts does the same)
	is_opening(frm) {
		if (frm.is_new()) {
			if (frm.doc.is_opening) {
				frm.set_value('status', 'Signed');
			}
			fill_contract_defaults(frm);
		}
	},

	employee(frm) {
		if (frm.is_new()) {
			fill_contract_defaults(frm);
		}
	},

	contract_type(frm) {
		preview_end_date(frm);
	},

	start_date(frm) {
		preview_end_date(frm);
	},
});

// A saved Signed document is the signed paper (user 12/12/2026): only Status, Signed On and
// the scan stay editable. To correct it: Status -> Upcoming, save, then edit (server: validate_signed_lock).
const SIGNED_LOCKED = ['start_date', 'change_type', 'section', 'group', 'date_of_joining', 'next_stage_created'];

function lock_signed(frm) {
	const locked = !frm.is_new() && frm.doc.status === 'Signed';
	SIGNED_LOCKED.forEach((f) => frm.set_df_property(f, 'read_only', locked ? 1 : 0));
	if (locked && !frm.doc.is_opening) {
		frm.set_intro(__('Signed: only Signed On and the scan can be changed. To correct this document, set Status back to Upcoming and save first.'), 'blue');
	}
}

// New Contract: the employee's previous contract gives the next stage, starting the day
// after it ends; no contract yet -> probation from the Date of Joining (server:
// new_contract_defaults). HR can still change Contract Type / Start Date.
function fill_contract_defaults(frm) {
	if (!frm.doc.employee || frm.doc.document_type === 'Appendix') {
		return;
	}
	frappe.call({
		method: `${LC_METHOD}.new_contract_defaults`,
		args: { employee: frm.doc.employee, is_opening: frm.doc.is_opening ? 1 : 0 },
	}).then((r) => {
		const d = r.message || {};
		if (!d.contract_type) {
			if (d.message) {
				frappe.show_alert({ message: d.message, indicator: 'orange' }, 8);
			}
			return;
		}
		frm.tiqn_filling_defaults = true;
		frm.set_value({ contract_type: d.contract_type, start_date: d.start_date }).then(() => {
			frm.tiqn_filling_defaults = false;
			frm.set_value('end_date', d.end_date || null);
		});
		frappe.show_alert(
			{
				message: d.opening
					? __('Opening contract: the contract in force today, counted from the Date of Joining')
					: d.based_on
						? __('Filled from the previous contract {0}', [d.based_on])
						: __('Probation contract from the Date of Joining'),
				indicator: 'blue',
			},
			5
		);
	});
}

// End Date is read-only and recomputed on save; show it as soon as the inputs change.
function preview_end_date(frm) {
	if (frm.tiqn_filling_defaults || frm.doc.document_type === 'Appendix' || frm.doc.docstatus) {
		return;
	}
	if (!(frm.doc.contract_type && frm.doc.start_date)) {
		frm.set_value('end_date', null);
		return;
	}
	frappe
		.call({
			method: `${LC_METHOD}.preview_end_date`,
			args: { contract_type: frm.doc.contract_type, start_date: frm.doc.start_date },
		})
		.then((r) => frm.set_value('end_date', r.message || null));
}

// One DocType holds both kinds of document; for an appendix the start date is
// its effective date.
function set_start_date_label(frm) {
	const is_appendix = frm.doc.document_type === 'Appendix';
	frm.set_df_property('start_date', 'label', is_appendix ? __('Effective Date') : __('Start Date'));
	frm.set_df_property('start_date', 'description', is_appendix ? __('The appendix number uses the month of this date.') : '');
}

// The Scan field uploads through upload_scan, which checks the file name before
// any File is created; the server saves the record itself, so reload instead of
// letting the Attach control save a stale copy.
function setup_scan_upload(frm) {
	frm.set_df_property('scan', 'read_only', frm.is_new() ? 1 : 0);
	frm.fields_dict.scan.df.options = {
		method: `${LC_METHOD}.upload_scan`,
		restrictions: { allowed_file_types: ['.pdf', '.jpg', '.jpeg', '.png'] },
		disable_file_browser: true,
		allow_web_link: false,
		allow_take_photo: false,
		allow_google_drive: false,
		allow_toggle_private: false,
		make_attachments_public: 0,
		upload_notes: __('The file name must start with {0}, e.g. {0}.pdf', [frm.doc.name]),
		on_success: () => frm.reload_doc().then(() => offer_mark_signed(frm)),
	};
}

// Saved under the document number, whatever the uploaded file was called
function download_scan(frm) {
	const ext = (frm.doc.scan.match(/\.[^./]+$/) || [''])[0].toLowerCase();
	const link = document.createElement('a');
	link.href = frm.doc.scan;
	link.download = frm.doc.name + ext;
	document.body.appendChild(link);
	link.click();
	link.remove();
}

function offer_mark_signed(frm) {
	if (frm.doc.status === 'Signed') {
		return;
	}
	frappe.prompt(
		[
			{
				fieldtype: 'Date',
				fieldname: 'signed_on',
				label: __('Signed On'),
				default: frappe.datetime.get_today(),
				reqd: 1,
				description: __('Actual signing date'),
			},
		],
		(values) => {
			frappe.call({
				method: `${LC_METHOD}.bulk_mark_signed`,
				args: { contracts: JSON.stringify([frm.doc.name]), signed_on: values.signed_on },
				freeze: true,
				callback: (r) => {
					const error = r.message && (r.message.errors || [])[0];
					if (error) {
						frappe.msgprint(error.error);
					}
					frm.reload_doc();
				},
			});
		},
		__('Scan attached — mark {0} as Signed?', [frm.doc.name]),
		__('Mark as Signed')
	);
}

// Salary (section "Salary", permlevel 1 — only users who can see salaries): every contract /
// appendix is bound to one Salary Structure Assignment (user 28/11/2026); its components > 0
// are stored on the document by the server (overrides/payroll/contract_salary.py): refreshed
// while not signed, frozen once Signed. Without a submitted SSA it cannot be marked Signed.
// Usual way in: "Create Labor Contract" on the SSA.
function show_contract_salary(frm) {
	const ssa = 'Salary Structure Assignment';
	frm.set_query('salary_structure_assignment', () => ({
		filters: { employee: frm.doc.employee || '', docstatus: 1 },
	}));
	if (frm.is_new() || !frm.doc.employee || !frappe.model.can_read(ssa)) {
		return;
	}
	if (!frm.doc.salary_structure_assignment) {
		frm.dashboard.set_headline_alert(
			__('Not bound to a Salary Structure Assignment yet: choose it in the Salary section (or create it) before printing or signing this document.'),
			'orange'
		);
		if (frm.doc.status !== 'Signed' && frappe.model.can_create(ssa)) {
			frm.add_custom_button(__('Create Salary Assignment'), () => create_salary_assignment(frm));
		}
		return;
	}
	if (frm.doc.status !== 'Signed') {
		frappe.db.get_value(ssa, frm.doc.salary_structure_assignment, 'docstatus').then((r) => {
			if (r.message && cint(r.message.docstatus) === 2) {
				frm.dashboard.set_headline_alert(
					__('Salary Structure Assignment {0} is cancelled: choose the submitted one (an amended assignment takes over automatically when submitted).', [
						frm.doc.salary_structure_assignment,
					]),
					'red'
				);
			}
		});
	}
}

function create_salary_assignment(frm) {
	frappe
		.call({ method: `${CONTRACT_SALARY_METHOD}.new_assignment_values`, args: { labor_contract: frm.doc.name } })
		.then((r) => {
			const values = r.message || {};
			frappe.model.with_doctype('Salary Structure Assignment', () => {
				const doc = frappe.model.get_new_doc('Salary Structure Assignment');
				Object.assign(doc, values);
				frappe.set_route('Form', 'Salary Structure Assignment', doc.name);
			});
		});
}
