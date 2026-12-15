# Salary Component > "In Insurance Salary" (user 14/12/2026): source of the insurance salary
# instead of a hard-coded list. Fixtures load AFTER post_model_sync patches, so the field is
# created here when missing (same definition as fixtures/custom_field.json), then the 8 components
# HR confirmed are ticked. Nothing changes when one is already ticked. Idempotent.
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_field

from customize_erpnext.overrides.salary_structure_assignment.salary_structure_assignment import (
	DEFAULT_SI_BASE_FIELDS,
	SI_COMPONENT_FIELD,
	clear_si_cache,
)


def execute():
	if not frappe.db.exists("DocType", "Salary Component"):
		return
	if not frappe.get_meta("Salary Component").has_field(SI_COMPONENT_FIELD):
		create_custom_field(
			"Salary Component",
			{
				"fieldname": SI_COMPONENT_FIELD,
				"fieldtype": "Check",
				"label": "In Insurance Salary",
				"insert_after": "custom_contract_order",
				"default": "0",
				"in_list_view": 1,
				"description": "Counted in the insurance salary (BHXH/BHYT/BHTN) of the Salary Structure Assignment. "
				"Only an HR Manager / System Manager can change it; it applies to the salaries saved from then on.",
			},
		)
		frappe.clear_cache(doctype="Salary Component")
	if frappe.db.count("Salary Component", {SI_COMPONENT_FIELD: 1}):
		return
	from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_COMPONENTS

	for component, _code, field, _label in CONTRACT_COMPONENTS:
		if field in DEFAULT_SI_BASE_FIELDS and frappe.db.exists("Salary Component", component):
			frappe.db.set_value("Salary Component", component, SI_COMPONENT_FIELD, 1, update_modified=False)
	clear_si_cache()
