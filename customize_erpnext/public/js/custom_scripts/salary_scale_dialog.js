// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

// Salary Scale dialog shared by the Salary Structure Assignment form and the Contract Salary Tool
// (hooks.py doctype_js). Shows the scale in force on `on_date` (a scale applies until a newer one
// starts): level, tier, title, the scale components and the total. Server:
// overrides/payroll/contract_salary.py get_scale_levels.
//
//   tiqn_salary_scale_dialog({
//       on_date,     // date the scale must be in force on (default today)
//       data,        // optional: a get_scale_levels result already loaded for on_date
//       current,     // level to highlight
//       note,        // optional line under the title (e.g. "Applies to 3 selected rows")
//       on_pick,     // (level, level_row, data) => …; omitted = view only
//   })

window.tiqn_salary_scale_levels = function (on_date) {
	return frappe
		.call({
			method: 'customize_erpnext.overrides.payroll.contract_salary.get_scale_levels',
			args: { on_date: on_date || frappe.datetime.get_today() },
		})
		.then((r) => r.message || { levels: [] });
};

window.tiqn_salary_scale_dialog = function (opts) {
	const o = opts || {};
	const on_date = o.on_date || frappe.datetime.get_today();
	const load = o.data ? Promise.resolve(o.data) : tiqn_salary_scale_levels(on_date);
	return load.then((data) => {
		if (!data.scale) {
			frappe.msgprint(__('No Salary Scale is in force on {0}.', [frappe.datetime.str_to_user(on_date)]));
			return;
		}
		const esc = frappe.utils.escape_html;
		const money = (v) => format_currency(v || 0, 'VND', 0);
		const pick = typeof o.on_pick === 'function';
		const current = cint(o.current);
		const head = data.components.map((c) => `<th class="text-right">${esc(c.label)}</th>`).join('');
		const rows = data.levels
			.map((l) => {
				const style = [pick ? 'cursor: pointer' : '', cint(l.level) === current ? 'background: var(--highlight-color, #fff7d6)' : '']
					.filter(Boolean)
					.join('; ');
				return `<tr class="tiqn-level-row" data-level="${cint(l.level)}" style="${style}">
					<td><b>${cint(l.level)}</b></td>
					<td>${esc(l.tier || '')}</td>
					<td>${esc(l.level_title || '')}</td>
					${data.components.map((c) => `<td class="text-right">${money(l.amounts[c.field])}</td>`).join('')}
					<td class="text-right"><b>${money(l.total)}</b></td>
				</tr>`;
			})
			.join('');
		const d = new frappe.ui.Dialog({
			title: __('Salary Scale {0}', [data.scale]),
			size: 'extra-large',
			fields: [{ fieldname: 'body', fieldtype: 'HTML' }],
		});
		const hint = pick ? __('Click a level to choose it.') : '';
		d.fields_dict.body.$wrapper.html(`
			<p class="text-muted small">${__('Valid from {0}.', [esc(frappe.datetime.str_to_user(data.valid_from))])}
				${o.note ? esc(o.note) + ' ' : ''}${hint}</p>
			<div style="max-height: 65vh; overflow: auto">
				<table class="table table-bordered table-sm ${pick ? 'table-hover' : ''}">
					<thead><tr>
						<th>${__('Level')}</th><th>${__('Tier')}</th><th>${__('Level Name')}</th>${head}
						<th class="text-right">${__('Total Gross')}</th>
					</tr></thead>
					<tbody>${rows}</tbody>
				</table>
			</div>`);
		if (pick) {
			d.fields_dict.body.$wrapper.on('click', '.tiqn-level-row', function () {
				const level = cint($(this).attr('data-level'));
				d.hide();
				o.on_pick(level, data.levels.find((l) => cint(l.level) === level), data);
			});
		}
		d.show();
		return d;
	});
};
