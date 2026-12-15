# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Salary change on a promotion / transfer + previous salary on a new SSA
(plan .claude/plans/transfer_promotion_salary_change.md, user 11/12/2026).

Rule: the Salary Structure Assignment (SSA) always comes BEFORE the contract and before the
Employee Promotion / Employee Transfer that changes the salary.

- Promotion / Transfer: "Change Salary" + the SSA of that day (chosen, found by date, or made
  with "Create Salary Assignment", which opens a new SSA prefilled from the previous one).
  Submitting needs that SSA submitted; its appendix is then LC (salary + position) on it.
  Not ticked -> appendix C on the SSA in force (salary unchanged). A submitted SSA starting
  that very day with a previous one = a salary change: the tick is required (A2).
- SSA: `custom_previous_assignment` = the submitted SSA in force the day before From Date;
  the form compares with it; save tells what changed (same salary = orange, lower = red);
  a changed salary needs a reason + Approved By to submit (A4); an SSA behind a submitted
  promotion / transfer (or a draft one that has its appendix) cannot be cancelled (A3);
  an amended SSA takes the place of the one it replaces on draft promotions / transfers.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, fmt_money, get_link_to_form, getdate

from customize_erpnext.overrides.payroll.contract_salary import (
	CONTRACT_FIELDS,
	CONTRACT_STRUCTURE,
	SSA,
	contract_gross,
)

PROPERTY_DATE_FIELD = {"Employee Promotion": "promotion_date", "Employee Transfer": "transfer_date"}
LINK_FIELD = "custom_salary_structure_assignment"
CHANGE_FIELD = "custom_change_salary"
SOURCE_DT_FIELD, SOURCE_NAME_FIELD = "custom_source_doctype", "custom_source_name"

# Copied from the previous SSA into a new one (HR changes what changes). Not copied: dates,
# contract no., reason, proposer / approver, note, source.
COPY_FIELDS = (
	"salary_structure",
	"income_tax_slab",
	"payroll_payable_account",
	"currency",
	*CONTRACT_FIELDS,
	"custom_salary_level",
	"custom_si_base_override",
	"custom_si_base",
	"custom_children_support",
	"custom_shift_days",
	"custom_kpi_incentive",
	"variable",
	"leave_encashment_amount_per_day",
	"custom_ot_normal_hours",
	"custom_ot_weekend_hours",
	"custom_ot_holiday_hours",
)
# What "the salary changed" means: the contract amounts + the other monthly amounts
COMPARE_FIELDS = (*CONTRACT_FIELDS, "custom_children_support", "custom_kpi_incentive", "custom_shift_days", "variable")


def _fields(names):
	meta = frappe.get_meta(SSA)
	return [f for f in names if meta.has_field(f)]


def _labels(names):
	meta = frappe.get_meta(SSA)
	return [{"field": f, "label": _(meta.get_label(f))} for f in _fields(names)]


# ---------------------------------------------------------------------------
# Previous SSA
# ---------------------------------------------------------------------------
def previous_assignment(employee, from_date, exclude=None):
	"""Name of the submitted SSA in force the day before `from_date` (latest earlier From Date)."""
	if not (employee and from_date):
		return None
	filters = {"employee": employee, "docstatus": 1, "from_date": ("<", getdate(from_date))}
	if exclude:
		filters["name"] = ("!=", exclude)
	rows = frappe.get_all(SSA, filters=filters, pluck="name", order_by="from_date desc", limit=1)
	return rows[0] if rows else None


def _assignment_values(name):
	fields = ["name", "from_date", "docstatus", *_fields(set(COPY_FIELDS) | set(COMPARE_FIELDS))]
	return frappe.db.get_value(SSA, name, fields, as_dict=True) if name else None


@frappe.whitelist()
def get_previous_salary(employee=None, from_date=None, name=None, previous=None):
	"""SSA form: the previous SSA (stored `previous` on a saved one, else found by date) -
	its values to copy, the rows to compare and its gross / insurance salary / level."""
	frappe.has_permission(SSA, "read", throw=True)
	prev = previous or previous_assignment(employee, from_date, exclude=name)
	a = _assignment_values(prev)
	if not a:
		return {"previous": None, "rows": _labels(COMPARE_FIELDS)}
	frappe.has_permission(SSA, "read", doc=a.name, throw=True)
	return {
		"previous": a.name,
		"from_date": cstr(a.from_date),
		"values": {f: a.get(f) for f in _fields(COPY_FIELDS)},
		"compare": {f: flt(a.get(f)) for f in _fields(COMPARE_FIELDS)},
		"rows": _labels(COMPARE_FIELDS),
		"gross": contract_gross(a),
		"si_base": flt(a.get("custom_si_base")),
		"level": cint(a.get("custom_salary_level")),
	}


def salary_changes(doc, prev):
	"""[(label, old, new)] of the compared amounts that differ."""
	meta = frappe.get_meta(SSA)
	return [
		(_(meta.get_label(f)), flt(prev.get(f)), flt(doc.get(f)))
		for f in _fields(COMPARE_FIELDS)
		if flt(prev.get(f)) != flt(doc.get(f))
	]


def _money(value):
	return fmt_money(value, precision=0, currency=None)


# ---------------------------------------------------------------------------
# SSA hooks (hooks.py)
# ---------------------------------------------------------------------------
def on_assignment_validate(doc, method=None):
	"""validate: keep the previous SSA; on save of a draft tell what changed."""
	prev_name = previous_assignment(doc.employee, doc.from_date, exclude=doc.name)
	doc.custom_previous_assignment = prev_name
	if doc.docstatus != 0 or not prev_name or doc.flags.ignore_salary_comparison or frappe.flags.in_import:
		return
	prev = _assignment_values(prev_name)
	changes = salary_changes(doc, prev)
	old_gross, new_gross = contract_gross(prev), contract_gross(doc)
	link = get_link_to_form(SSA, prev_name)
	if not changes:
		frappe.msgprint(
			_("Same salary as the previous assignment {0}.").format(link),
			title=_("No salary change"),
			indicator="orange",
		)
		return
	diff = new_gross - old_gross
	pct = f" ({diff / old_gross * 100:+.1f}%)" if old_gross else ""
	items = "".join(
		f"<li>{frappe.utils.escape_html(label)}: {_money(old)} → <b>{_money(new)}</b></li>" for label, old, new in changes
	)
	message = _("Compared with {0}: contract gross {1} → {2}{3}, {4} item(s) changed:").format(
		link, _money(old_gross), _money(new_gross), f" ({diff:+,.0f}{pct})" if diff else "", len(changes)
	) + f"<ul>{items}</ul>"
	if diff < 0 or any(new < old for _l, old, new in changes):
		frappe.msgprint(message, title=_("Salary decrease"), indicator="red")
	else:
		frappe.msgprint(message, title=_("Salary change"), indicator="blue", alert=True)


def on_assignment_before_submit(doc, method=None):
	"""A4: a salary different from the previous SSA needs its reason (user 14/12/2026: proposer /
	approver may be empty; was: reason + approver). Not for HR's salary file import with
	`from_salary_import` (its own columns, checked by the importer)."""
	if doc.flags.from_salary_import:
		return
	prev = _assignment_values(previous_assignment(doc.employee, doc.from_date, exclude=doc.name))
	if not prev or not salary_changes(doc, prev):
		return
	missing = [
		_(label) for field, label in (
			("custom_salary_change_reason", "Reason for Salary Change"),
		)
		if not cstr(doc.get(field)).strip()
	]
	if missing:
		frappe.throw(
			_("The salary changes compared with {0}: fill in {1} before submitting.").format(
				prev.name, ", ".join(missing)
			),
			title=_("Salary change"),
		)


def _linked_documents(ssa, docstatus=(0, 1)):
	out = []
	for dt in PROPERTY_DATE_FIELD:
		for row in frappe.get_all(
			dt, filters={LINK_FIELD: ssa, "docstatus": ("in", docstatus)}, fields=["name", "docstatus"]
		):
			out.append(frappe._dict(doctype=dt, name=row.name, docstatus=row.docstatus))
	return out


def on_assignment_before_cancel(doc, method=None):
	"""A3: an SSA behind a submitted promotion / transfer, or a draft one that already has its
	appendix, cannot be cancelled - its appendix (LC) stands on it."""
	from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import _appendix_of

	for d in _linked_documents(doc.name):
		if d.docstatus == 1 or _appendix_of(d.doctype, d.name):
			frappe.throw(
				_("{0} cannot be cancelled: {1} {2} changes the salary with it. Cancel {2} first (or delete its contract appendix).").format(
					doc.name, _(d.doctype), get_link_to_form(d.doctype, d.name)
				)
			)


def on_assignment_submit(doc, method=None):
	"""An amended SSA replaces the cancelled one on the draft promotions / transfers."""
	if doc.amended_from:
		for d in _linked_documents(doc.amended_from, docstatus=(0,)):
			frappe.db.set_value(d.doctype, d.name, LINK_FIELD, doc.name)
			_set_source(doc.name, d.doctype, d.name)


def on_assignment_update(doc, method=None):
	"""SSA made with "Create Salary Assignment": the draft promotion / transfer gets the link."""
	dt, name = doc.get(SOURCE_DT_FIELD), doc.get(SOURCE_NAME_FIELD)
	if doc.docstatus == 2 or dt not in PROPERTY_DATE_FIELD or not name:
		return
	src = frappe.db.get_value(dt, name, ["docstatus", LINK_FIELD, CHANGE_FIELD, "employee"], as_dict=True)
	if not src or src.docstatus != 0 or src.employee != doc.employee:
		return
	current = src.get(LINK_FIELD)
	if current == doc.name:
		return
	if current and frappe.db.get_value(SSA, current, "docstatus") != 2:
		return  # it has its own SSA
	frappe.db.set_value(dt, name, {LINK_FIELD: doc.name, CHANGE_FIELD: 1})


def _set_source(ssa, dt=None, name=None):
	if ssa and frappe.db.exists(SSA, ssa):
		frappe.db.set_value(SSA, ssa, {SOURCE_DT_FIELD: dt, SOURCE_NAME_FIELD: name}, update_modified=False)


# ---------------------------------------------------------------------------
# Employee Promotion / Employee Transfer (override classes)
# ---------------------------------------------------------------------------
def _effective_date(doc):
	return doc.get(PROPERTY_DATE_FIELD[doc.doctype])


def _ssa_used_elsewhere(doc, ssa):
	return [d for d in _linked_documents(ssa) if not (d.doctype == doc.doctype and d.name == doc.name)]


def validate_salary_change(doc):
	"""validate: the SSA of the salary change - same employee, From Date = effective date, not
	cancelled, not used by another document. Ticked without one: take the SSA of that day."""
	_lock_when_appendix(doc)
	if not cint(doc.get(CHANGE_FIELD)):
		doc.set(LINK_FIELD, None)
		return
	date = _effective_date(doc)
	ssa = doc.get(LINK_FIELD)
	if not ssa and doc.employee and date:
		found = [
			r.name
			for r in frappe.get_all(
				SSA,
				filters={"employee": doc.employee, "from_date": getdate(date), "docstatus": ("<", 2)},
				fields=["name"],
				order_by="docstatus desc, creation desc",
			)
			if not _ssa_used_elsewhere(doc, r.name)
		]
		if found:
			doc.set(LINK_FIELD, found[0])
			ssa = found[0]
	if not ssa:
		return
	a = frappe.db.get_value(SSA, ssa, ["employee", "from_date", "docstatus"], as_dict=True)
	if not a:
		frappe.throw(_("Salary Structure Assignment {0} does not exist.").format(ssa))
	if a.employee != doc.employee:
		frappe.throw(_("Salary Structure Assignment {0} belongs to employee {1}, not {2}.").format(ssa, a.employee, doc.employee))
	if a.docstatus == 2:
		frappe.throw(_("Salary Structure Assignment {0} is cancelled: choose the amended one.").format(ssa))
	if date and getdate(a.from_date) != getdate(date):
		frappe.throw(
			_("Salary Structure Assignment {0} starts on {1}: the salary change starts on {2}, the date of this document.").format(
				ssa, frappe.format(a.from_date, "Date"), frappe.format(date, "Date")
			)
		)
	other = _ssa_used_elsewhere(doc, ssa)
	if other:
		frappe.throw(
			_("Salary Structure Assignment {0} is already used by {1} {2}.").format(ssa, _(other[0].doctype), other[0].name)
		)


def _lock_when_appendix(doc):
	"""C1: the appendix may be made from the draft - then employee, date and the salary change
	are fixed (its number, date and type depend on them) until the appendix is deleted."""
	from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import _appendix_of

	if doc.is_new() or doc.docstatus != 0:
		return
	appendix = _appendix_of(doc.doctype, doc.name)
	before = doc.get_doc_before_save()
	if not appendix or not before:
		return
	date_field = PROPERTY_DATE_FIELD[doc.doctype]
	changed = [
		f for f in ("employee", date_field, CHANGE_FIELD, LINK_FIELD)
		if cstr(before.get(f)) != cstr(doc.get(f)) and not (f == LINK_FIELD and not before.get(f))
	]
	if changed:
		meta = frappe.get_meta(doc.doctype)
		frappe.throw(
			_("Contract Appendix {0} was made from this document: delete it first to change {1}.").format(
				get_link_to_form("Labor Contract", appendix), ", ".join(_(meta.get_label(f)) for f in changed)
			)
		)


def sync_source(doc):
	"""on_update: the linked SSA shows where it comes from; an SSA unlinked loses it."""
	before = doc.get_doc_before_save()
	old = before.get(LINK_FIELD) if before else None
	new = doc.get(LINK_FIELD)
	if old and old != new and frappe.db.get_value(SSA, old, SOURCE_NAME_FIELD) == doc.name:
		_set_source(old)
	if new:
		_set_source(new, doc.doctype, doc.name)


def before_submit_salary_change(doc):
	"""Ticked: its SSA must be submitted (the SSA comes first). Not ticked: a submitted SSA
	starting that day, with a previous one, is a salary change - tick it (A2)."""
	date = _effective_date(doc)
	if cint(doc.get(CHANGE_FIELD)):
		ssa = doc.get(LINK_FIELD)
		if not ssa:
			frappe.throw(
				_("Change Salary: create or choose the Salary Structure Assignment starting on {0} first.").format(
					frappe.format(date, "Date")
				)
			)
		if frappe.db.get_value(SSA, ssa, "docstatus") != 1:
			frappe.throw(_("Submit Salary Structure Assignment {0} first.").format(get_link_to_form(SSA, ssa)))
		return
	for row in frappe.get_all(
		SSA, filters={"employee": doc.employee, "from_date": getdate(date), "docstatus": 1}, pluck="name"
	):
		if previous_assignment(doc.employee, date, exclude=row):
			frappe.throw(
				_("The salary changes on {0} ({1}): tick Change Salary so the appendix records it.").format(
					frappe.format(date, "Date"), get_link_to_form(SSA, row)
				)
			)


def clear_source(doc):
	"""on_cancel / on_trash: the SSA no longer comes from this document."""
	ssa = doc.get(LINK_FIELD)
	if ssa and frappe.db.get_value(SSA, ssa, SOURCE_NAME_FIELD) == doc.name:
		_set_source(ssa)


# ---------------------------------------------------------------------------
# Promotion / Transfer form
# ---------------------------------------------------------------------------
def _check_source(doctype, name, perm="read"):
	if doctype not in PROPERTY_DATE_FIELD:
		frappe.throw(_("Not supported"))
	doc = frappe.get_doc(doctype, name)
	doc.check_permission(perm)
	return doc


@frappe.whitelist()
def salary_change_summary(doctype, name):
	"""B1: "Gross 5,400,000 → 5,900,000 (+9.3%) · Draft" of the linked SSA - for users who can
	read SSAs (salaries), else allowed = False."""
	doc = _check_source(doctype, name)
	ssa = doc.get(LINK_FIELD)
	if not frappe.has_permission(SSA, "read"):
		return {"allowed": False}
	out = {"allowed": True, "can_create": bool(frappe.has_permission(SSA, "create")), "ssa": ssa}
	if not ssa:
		return out
	a = _assignment_values(ssa)
	if not a:
		return out
	prev = _assignment_values(previous_assignment(doc.employee, a.from_date, exclude=a.name))
	out.update(
		docstatus=a.docstatus,
		new_gross=contract_gross(a),
		previous=prev.name if prev else None,
		old_gross=contract_gross(prev) if prev else None,
		changes=len(salary_changes(a, prev)) if prev else None,
	)
	return out


def _reason_text(doc):
	"""Reason prefilled on the SSA: "Employee Promotion HR-EMP-PRO-…: Designation Worker → Leader"."""
	details = doc.get("promotion_details") or doc.get("transfer_details") or []
	moves = "; ".join(f"{d.property}: {d.current or ''} → {d.new or ''}" for d in details if d.get("property"))
	return f"{_(doc.doctype)} {doc.name}" + (f": {moves}" if moves else "")


@frappe.whitelist()
def new_salary_assignment(doctype, name):
	"""Values of the new SSA of this promotion / transfer: the previous SSA copied (HR changes
	what changes), From Date = effective date, reason prefilled, source = this document."""
	doc = _check_source(doctype, name)
	frappe.has_permission(SSA, "create", throw=True)
	if doc.docstatus != 0:
		frappe.throw(_("The salary assignment is made while the {0} is a draft.").format(_(doctype)))
	date = _effective_date(doc)
	if not (doc.employee and date):
		frappe.throw(_("Set the employee and the date first."))
	if doc.get(LINK_FIELD) and frappe.db.get_value(SSA, doc.get(LINK_FIELD), "docstatus") != 2:
		frappe.throw(_("Salary Structure Assignment {0} is already linked.").format(doc.get(LINK_FIELD)))
	company = frappe.db.get_value("Employee", doc.employee, "company")
	values = {
		"employee": doc.employee,
		"from_date": cstr(date),
		"company": company,
		"currency": frappe.get_cached_value("Company", company, "default_currency"),
		"salary_structure": CONTRACT_STRUCTURE if frappe.db.exists("Salary Structure", {"name": CONTRACT_STRUCTURE, "docstatus": 1}) else None,
		"custom_salary_change_reason": _reason_text(doc),
		SOURCE_DT_FIELD: doctype,
		SOURCE_NAME_FIELD: name,
	}
	prev = _assignment_values(previous_assignment(doc.employee, date))
	if prev:
		values.update({f: prev.get(f) for f in _fields(COPY_FIELDS) if prev.get(f) not in (None, "")})
		values["custom_previous_assignment"] = prev.name
	return values
