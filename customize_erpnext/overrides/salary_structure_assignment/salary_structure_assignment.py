# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

# Các khoản cấu thành căn cứ đóng BHXH/BHYT/BHTN (user 14/12/2026): NGUỒN = ô
# Salary Component > "In Insurance Salary" (custom_in_insurance_salary), đọc qua si_base_fields().
# DEFAULT_SI_BASE_FIELDS = danh sách HR đã xác nhận (PAYROLL_SETUP.md mục 2.1, khớp 7/8 phiếu lương
# thật) — chỉ dùng khi chưa có component nào được tick (trước migrate / patch) và cho patch tick sẵn.
# KHÔNG gồm: xăng xe, điện thoại, nhà ở, thưởng hiệu suất.
SI_COMPONENT_FIELD = "custom_in_insurance_salary"
SI_CACHE_KEY = "tiqn_si_base_fields"
SI_EDITOR_ROLES = ("HR Manager", "System Manager")
DEFAULT_SI_BASE_FIELDS = (
	"base",                                # Lương trên HĐLĐ
	"custom_technical_allowance",          # Phụ cấp kỹ thuật
	"custom_position_allowance",           # Phụ cấp chức vụ
	"custom_pccc_allowance",               # Phụ cấp PCCC
	"custom_atvs_allowance",               # Phụ cấp ATVS viên
	"custom_supporting_stages_allowance",  # Phụ cấp hỗ trợ công đoạn
	"custom_attendance_incentive",         # Thưởng chuyên cần
	"custom_responsibility_incentive",     # Thưởng trách nhiệm
)

def si_base_fields():
	"""SSA fields counted in the insurance salary: the Salary Components ticked "In Insurance
	Salary", mapped by CONTRACT_COMPONENTS (component -> SSA field). Cached; cleared when a
	Salary Component is saved or deleted."""
	cached = frappe.cache.get_value(SI_CACHE_KEY)
	if cached:
		return tuple(cached)
	from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_COMPONENTS

	fields = DEFAULT_SI_BASE_FIELDS
	if frappe.get_meta("Salary Component").has_field(SI_COMPONENT_FIELD):
		ticked = set(frappe.get_all("Salary Component", filters={SI_COMPONENT_FIELD: 1}, pluck="name"))
		if ticked:
			fields = tuple(field for component, _code, field, _label in CONTRACT_COMPONENTS if component in ticked)
	frappe.cache.set_value(SI_CACHE_KEY, list(fields))
	return fields


@frappe.whitelist()
def get_si_base_fields():
	"""For the SSA form (instant total before saving)."""
	return list(si_base_fields())


def validate_salary_component(doc, method=None):
	"""hooks.py doc_events["Salary Component"]["validate"]: "In Insurance Salary" changes the
	insurance of every salary saved from now on - HR Manager / System Manager only; the basic
	salary always stays in it."""
	if not doc.meta.has_field(SI_COMPONENT_FIELD) or not doc.has_value_changed(SI_COMPONENT_FIELD):
		return
	if doc.is_new() and not doc.get(SI_COMPONENT_FIELD):
		return
	if not set(frappe.get_roles()) & set(SI_EDITOR_ROLES):
		frappe.throw(_("Only an HR Manager can change \"In Insurance Salary\"."), frappe.PermissionError)
	from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_COMPONENTS

	if not doc.get(SI_COMPONENT_FIELD) and any(c == doc.name and f == "base" for c, _code, f, _l in CONTRACT_COMPONENTS):
		frappe.throw(_("The basic salary is always in the insurance salary."))


def clear_si_cache(doc=None, method=None):
	"""hooks.py doc_events["Salary Component"]["on_update" / "on_trash"]."""
	frappe.cache.delete_value(SI_CACHE_KEY)


def compute_si_base(doc):
	"""Tổng các khoản cấu thành căn cứ đóng bảo hiểm."""
	return flt(sum(flt(doc.get(f)) for f in si_base_fields()))


def set_si_base(doc, method=None):
	"""hooks.py doc_events["Salary Structure Assignment"]["validate"]

	`custom_si_base` mặc định TỰ TÍNH từ lương HĐLĐ + các phụ cấp thuộc diện đóng BH.
	Khi cần khai khác mức đã đăng ký với cơ quan BHXH thì tick `custom_si_base_override`
	rồi nhập tay — lúc đó hệ thống không ghi đè nữa, chỉ cảnh báo mức lệch.

	Vì sao cần cho phép ghi đè: mức đăng ký với cơ quan BHXH có thể lệch khỏi tổng
	lương thực tế (đăng ký chậm sau khi tăng lương, hoặc thoả thuận riêng). Ca thật:
	TIQN-0006 có căn cứ BH lệch +773,965 so với tổng các khoản trên phiếu.
	"""
	computed = compute_si_base(doc)

	if not doc.custom_si_base_override:
		doc.custom_si_base = computed
		return

	# Ghi đè thủ công: giữ nguyên số HR nhập, nhưng nói rõ đang lệch bao nhiêu.
	# Cảnh báo với MỌI mức lệch — 8 khoản cấu thành đều là Currency số nguyên đồng nên
	# phép cộng không sinh sai số làm tròn. Đặt ngưỡng bỏ qua là âm thầm chấp nhận
	# dữ liệu sai.
	diff = flt(doc.custom_si_base) - computed
	if diff:
		frappe.msgprint(
			_("SI Base đang nhập tay: {0}, lệch {1} so với tổng lương HĐLĐ + phụ cấp ({2}).").format(
				frappe.format_value(doc.custom_si_base, {"fieldtype": "Currency"}),
				frappe.format_value(diff, {"fieldtype": "Currency"}),
				frappe.format_value(computed, {"fieldtype": "Currency"}),
			),
			title=_("Kiểm tra mức đóng bảo hiểm"),
			indicator="orange",
			alert=True,
		)
