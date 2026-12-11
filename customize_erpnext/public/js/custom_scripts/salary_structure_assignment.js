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

// ---------------------------------------------------------------------------
// SSA trước + so sánh (overrides/payroll/salary_change.py, user 11/12/2026)
// - SSA mới: chọn Employee / From Date → nạp lương của SSA hiệu lực ngày trước From Date
//   (chỉ khi chưa nhập khoản nào); nút "Reload Previous Salary" nạp lại.
// - Section "Compared with Previous Assignment": Khoản | SSA trước | Mới | Chênh lệch, tự cập nhật.
// ---------------------------------------------------------------------------
const TIQN_SALARY_CHANGE_API = 'customize_erpnext.overrides.payroll.salary_change.';

function tiqn_prev_key(frm) {
	return frm.doc.docstatus === 0
		? `${frm.doc.employee || ''}|${frm.doc.from_date || ''}|${frm.doc.name || ''}`
		: `prev|${frm.doc.custom_previous_assignment || ''}`;
}

// Previous SSA of the form (cached per employee + From Date)
function tiqn_prev_salary(frm) {
	const key = tiqn_prev_key(frm);
	if (frm.__tiqn_prev && frm.__tiqn_prev.key === key) {
		return frm.__tiqn_prev.promise;
	}
	let promise;
	if (frm.doc.docstatus > 0) {
		promise = frm.doc.custom_previous_assignment
			? frappe
					.call({ method: `${TIQN_SALARY_CHANGE_API}get_previous_salary`, args: { previous: frm.doc.custom_previous_assignment } })
					.then((r) => r.message || {})
			: Promise.resolve({});
	} else if (!frm.doc.employee || !frm.doc.from_date) {
		promise = Promise.resolve({});
	} else {
		promise = frappe
			.call({
				method: `${TIQN_SALARY_CHANGE_API}get_previous_salary`,
				args: { employee: frm.doc.employee, from_date: frm.doc.from_date, name: frm.is_new() ? null : frm.doc.name },
			})
			.then((r) => r.message || {});
	}
	frm.__tiqn_prev = { key, promise };
	return promise;
}

function tiqn_has_amounts(frm) {
	return TIQN_CONTRACT_FIELDS.some((f) => flt(frm.doc[f]));
}

// Copy the previous salary into the form without the field triggers (a level would refill
// the 4 scale amounts from the scale of the new date)
function tiqn_fill_previous(frm, data) {
	Object.assign(frm.doc, data.values || {});
	frm.doc.custom_previous_assignment = data.previous;
	tiqn_recalc_si_base(frm);
	tiqn_recalc_contract_gross(frm);
	frm.refresh_fields();
	frm.dirty();
	frappe.show_alert({
		message: __('Salary of {0} loaded: change what changes.', [data.previous]),
		indicator: 'blue',
	});
}

function tiqn_auto_load_previous(frm) {
	if (frm.doc.docstatus !== 0 || !frm.is_new() || tiqn_has_amounts(frm)) {
		tiqn_render_comparison(frm);
		return;
	}
	tiqn_prev_salary(frm).then((data) => {
		if (data.previous && !tiqn_has_amounts(frm)) {
			tiqn_fill_previous(frm, data);
		}
		tiqn_render_comparison(frm);
	});
}

function tiqn_render_comparison(frm) {
	const field = frm.fields_dict.custom_salary_comparison;
	if (!field) {
		return;
	}
	tiqn_prev_salary(frm).then((data) => {
		if (!data.previous) {
			field.$wrapper.html('');
			if (frm.doc.docstatus === 0 && frm.doc.custom_previous_assignment) {
				frm.doc.custom_previous_assignment = null;
				frm.refresh_field('custom_previous_assignment');
			}
			return;
		}
		if (frm.doc.docstatus === 0 && frm.doc.custom_previous_assignment !== data.previous) {
			frm.doc.custom_previous_assignment = data.previous;
			frm.refresh_field('custom_previous_assignment');
			frm.toggle_display('custom_salary_comparison_section', true);
		}
		const esc = frappe.utils.escape_html;
		const num = (v) => format_number(flt(v), null, 0);
		const cell = (diff) => {
			if (!diff) return '<td class="text-right text-muted">—</td>';
			const color = diff > 0 ? 'var(--green-600, #2f9e44)' : 'var(--red-600, #e03131)';
			return `<td class="text-right" style="color:${color};font-weight:600">${diff > 0 ? '+' : ''}${num(diff)}</td>`;
		};
		const line = (label, old, now, strong) => {
			const diff = flt(now) - flt(old);
			const tag = strong ? 'b' : 'span';
			return `<tr${diff ? ' style="background: var(--yellow-highlight-color, #fff9db)"' : ''}>
				<td><${tag}>${esc(label)}</${tag}></td>
				<td class="text-right">${num(old)}</td>
				<td class="text-right"><${tag}>${num(now)}</${tag}></td>${cell(diff)}</tr>`;
		};
		const rows = (data.rows || [])
			.filter((r) => flt((data.compare || {})[r.field]) || flt(frm.doc[r.field]))
			.map((r) => line(r.label, (data.compare || {})[r.field], frm.doc[r.field]))
			.join('');
		const gross_old = flt(data.gross);
		const gross_new = TIQN_CONTRACT_FIELDS.reduce((sum, f) => sum + flt(frm.doc[f]), 0);
		const pct = gross_old ? ` (${gross_new - gross_old >= 0 ? '+' : ''}${(((gross_new - gross_old) / gross_old) * 100).toFixed(1)}%)` : '';
		const level_old = cint(data.level);
		const level_new = cint(frm.doc.custom_salary_level);
		const level =
			level_old || level_new
				? `<tr${level_old !== level_new ? ' style="background: var(--yellow-highlight-color, #fff9db)"' : ''}>
					<td>${__('Salary Level')}</td><td class="text-right">${level_old || '—'}</td>
					<td class="text-right">${level_new || '—'}${frm.doc.custom_salary_level && !frm.doc.custom_on_scale ? ` <span class="text-warning small">${__('not on scale')}</span>` : ''}</td>
					<td></td></tr>`
				: '';
		field.$wrapper.html(`
			<div class="small text-muted" style="margin-bottom:6px">
				${__('Previous assignment')}: <a href="/app/salary-structure-assignment/${encodeURIComponent(data.previous)}">${esc(data.previous)}</a>
				· ${__('From Date')} ${esc(frappe.datetime.str_to_user(data.from_date))}
			</div>
			<table class="table table-bordered table-sm small" style="max-width: 720px">
				<thead><tr><th>${__('Item')}</th><th class="text-right">${__('Previous')}</th>
					<th class="text-right">${__('New')}</th><th class="text-right">${__('Difference')}</th></tr></thead>
				<tbody>${rows}
					${line(__('Contract Gross'), gross_old, gross_new, true)}
					${line(__('Insurance Salary'), data.si_base, frm.doc.custom_si_base)}
					${level}
				</tbody>
			</table>
			${gross_new !== gross_old ? `<div class="small"><b>${__('Contract Gross')}:</b> ${num(gross_old)} → ${num(gross_new)}${pct}</div>` : `<div class="small text-warning">${__('Same contract gross as the previous assignment.')}</div>`}`);
	});
}

frappe.ui.form.on('Salary Structure Assignment', {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.employee && frm.doc.from_date) {
			frm.add_custom_button(__('Reload Previous Salary'), () => {
				frm.__tiqn_prev = null;
				tiqn_prev_salary(frm).then((data) => {
					if (!data.previous) {
						frappe.msgprint(__('No submitted assignment before {0} for this employee.', [frappe.datetime.str_to_user(frm.doc.from_date)]));
						return;
					}
					frappe.confirm(
						__('Replace the amounts on this form with the salary of {0}?', [data.previous]),
						() => {
							tiqn_fill_previous(frm, data);
							tiqn_render_comparison(frm);
						}
					);
				});
			});
		}
		tiqn_render_comparison(frm);
	},
	employee(frm) {
		tiqn_auto_load_previous(frm);
	},
	from_date(frm) {
		tiqn_auto_load_previous(frm);
	},
	custom_salary_level(frm) {
		// after tiqn_fill_from_level (set_value is async)
		setTimeout(() => tiqn_render_comparison(frm), 300);
	},
	custom_si_base(frm) {
		tiqn_render_comparison(frm);
	},
});

['custom_children_support', 'custom_kpi_incentive', 'custom_shift_days', 'variable', ...TIQN_CONTRACT_FIELDS].forEach((fieldname) => {
	frappe.ui.form.on('Salary Structure Assignment', {
		[fieldname]: (frm) => tiqn_render_comparison(frm),
	});
});
