// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Các khoản cấu thành căn cứ đóng BHXH/BHYT/BHTN — HR đã xác nhận.
// ⚠ Giữ ĐỒNG BỘ với SI_BASE_FIELDS trong
//    overrides/salary_structure_assignment/salary_structure_assignment.py
// (server mới là nguồn chuẩn — JS chỉ để người nhập thấy số ngay, không phải chờ save)
const TIQN_SI_BASE_FIELDS = [
	'base',                                 // Lương trên HĐLĐ
	'custom_technical_allowance',           // Phụ cấp kỹ thuật
	'custom_position_allowance',            // Phụ cấp chức vụ
	'custom_pccc_allowance',                // Phụ cấp PCCC
	'custom_atvs_allowance',                // Phụ cấp ATVS viên
	'custom_supporting_stages_allowance',   // Phụ cấp hỗ trợ công đoạn
	'custom_attendance_incentive',          // Thưởng chuyên cần
	'custom_responsibility_incentive',      // Thưởng trách nhiệm
];

// 12 khoản lương trên HĐLĐ — Gross HĐ = tổng.
// ⚠ Giữ ĐỒNG BỘ với CONTRACT_COMPONENTS trong overrides/payroll/contract_salary.py
const TIQN_CONTRACT_FIELDS = [
	'base',
	'custom_technical_allowance',
	'custom_position_allowance',
	'custom_accommodation_allowance',
	'custom_commuting_allowance',
	'custom_phone_allowance',
	'custom_pccc_allowance',
	'custom_atvs_allowance',
	'custom_supporting_stages_allowance',
	'custom_attendance_incentive',
	'custom_responsibility_incentive',
	'custom_work_efficiency_incentive',   // Thưởng hiệu suất công việc (02/12/2026, không tính BHXH)
];
const TIQN_CONTRACT_STRUCTURE = 'TIQN - Contract Salary';
const TIQN_SCALE_METHOD = 'customize_erpnext.overrides.payroll.contract_salary.get_scale_levels';

// Bậc lương (Salary Scale): chọn bậc → điền 4 khoản của bảng đang hiệu lực tại From Date.
// Server (hook) kiểm bậc có trong bảng + đánh dấu "On Salary Scale".
function tiqn_level_picker(frm) {
	const field = frm.fields_dict.custom_salary_level;
	if (!field) {
		return;
	}
	field.$wrapper.find('.tiqn-level-picker').remove();
	if (frm.doc.docstatus === 2) {
		return;
	}
	const $link = $(`<a class="tiqn-level-picker small" href="#">${__('Choose from salary scale')}</a>`);
	$link.on('click', (e) => {
		e.preventDefault();
		tiqn_open_level_dialog(frm);
	});
	field.$wrapper.append($link);
}

function tiqn_scale_levels(frm) {
	return frappe
		.call({ method: TIQN_SCALE_METHOD, args: { on_date: frm.doc.from_date || frappe.datetime.get_today() } })
		.then((r) => r.message || {});
}

// Shared dialog: salary_scale_dialog.js (also used by the Contract Salary Tool)
function tiqn_open_level_dialog(frm) {
	tiqn_salary_scale_dialog({
		on_date: frm.doc.from_date,
		current: frm.doc.custom_salary_level,
		on_pick: (level) => {
			if (cint(frm.doc.custom_salary_level) === level) {
				tiqn_fill_from_level(frm);
			} else {
				frm.set_value('custom_salary_level', level);
			}
		},
	});
}

function tiqn_fill_from_level(frm) {
	const level = cint(frm.doc.custom_salary_level);
	if (!level || frm.doc.docstatus !== 0) {
		return;    // đã submit: số không đổi được, chỉ ghi bậc
	}
	tiqn_scale_levels(frm).then((data) => {
		const row = (data.levels || []).find((l) => cint(l.level) === level);
		if (!row) {
			frappe.msgprint(
				data.scale
					? __('Level {0} is not in Salary Scale {1}.', [level, data.scale])
					: __('No Salary Scale is in force on {0}.', [frappe.datetime.str_to_user(frm.doc.from_date)])
			);
			return;
		}
		Object.entries(row.amounts).forEach(([field, amount]) => {
			if (flt(frm.doc[field]) !== flt(amount)) {
				frm.set_value(field, amount);
			}
		});
		frm.set_value('custom_salary_level_title', row.level_title);
		frm.set_value('custom_salary_scale', data.scale);
	});
}

function tiqn_recalc_si_base(frm) {
	if (frm.doc.docstatus !== 0 || frm.doc.custom_si_base_override) {
		return;    // đã submit / đang nhập tay -> không đụng vào
	}
	const total = TIQN_SI_BASE_FIELDS.reduce((sum, f) => sum + flt(frm.doc[f]), 0);
	if (flt(frm.doc.custom_si_base) !== total) {
		frm.set_value('custom_si_base', total);
	}
}

function tiqn_recalc_contract_gross(frm) {
	if (frm.doc.docstatus !== 0) {
		return;
	}
	const total = TIQN_CONTRACT_FIELDS.reduce((sum, f) => sum + flt(frm.doc[f]), 0);
	if (flt(frm.doc.custom_contract_gross) !== total) {
		frm.set_value('custom_contract_gross', total);
	}
}

frappe.ui.form.on('Salary Structure Assignment', {
	setup(frm) {
		['custom_proposed_by', 'custom_approved_by'].forEach((field) => {
			frm.set_query(field, () => ({
				query: 'customize_erpnext.overrides.payroll.contract_salary.hr_user_query',
			}));
		});
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.salary_structure) {
			frappe.db.exists('Salary Structure', TIQN_CONTRACT_STRUCTURE).then((exists) => {
				if (exists && !frm.doc.salary_structure) {
					frm.set_value('salary_structure', TIQN_CONTRACT_STRUCTURE);
				}
			});
		}
	},

	refresh(frm) {
		tiqn_recalc_si_base(frm);
		tiqn_recalc_contract_gross(frm);
		tiqn_level_picker(frm);
		// HĐ / phụ lục tạo từ SSA (28/11/2026) — hàm dùng chung ở salary_structure_assignment_contract.js
		if (frm.doc.docstatus === 1 && frappe.model.can_create('Labor Contract') && window.tiqn_create_contracts) {
			frm.add_custom_button(__('Create Labor Contract'), () =>
				tiqn_create_contracts([frm.doc.name], () => frm.reload_doc())
			);
		}
	},

	custom_salary_level(frm) {
		tiqn_fill_from_level(frm);
	},

	from_date(frm) {
		// Bảng bậc theo From Date: đổi ngày khi đã có bậc thì điền lại theo bảng của ngày mới
		if (cint(frm.doc.custom_salary_level)) {
			tiqn_fill_from_level(frm);
		}
	},

	custom_si_base_override(frm) {
		// Bỏ tick -> quay lại số tự tính
		tiqn_recalc_si_base(frm);
	},
});

// Mỗi khoản đều kích hoạt tính lại căn cứ BH (nếu thuộc diện) và Gross HĐ
TIQN_CONTRACT_FIELDS.forEach((fieldname) => {
	frappe.ui.form.on('Salary Structure Assignment', {
		[fieldname]: (frm) => {
			tiqn_recalc_si_base(frm);
			tiqn_recalc_contract_gross(frm);
		},
	});
});
