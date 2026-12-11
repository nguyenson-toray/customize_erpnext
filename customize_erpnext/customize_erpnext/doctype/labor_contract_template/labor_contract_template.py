# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Wording of one kind of contract / appendix for Print Contract (labor_contract_print.py).
HTML + Jinja maintained by IT (user 02/12/2026); checked by rendering it on Save."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr

APPENDIX = "Appendix"
# Printed next to a contract (same Contract Types mechanism), not a document of its own: the
# Personal Data Agreement is signed once, with the probation contract (user 10/12/2026)
AGREEMENT = "Personal Data Agreement"


class LaborContractTemplate(Document):
	def validate(self):
		if self.document_type == APPENDIX:
			self.set("contract_types", [])
			if not self.change_type:
				frappe.throw(_("Set the Change Type of the appendix."))
		else:
			self.change_type = None
			if not self.contract_types:
				frappe.throw(_("Choose at least one Contract Type."))
		if self.enabled:
			self.check_overlap()
		self.check_render()

	def print_kind(self):
		"""Kind of print (labor_contract_print.CONTRACT / AGREEMENT): an appendix prints as a contract."""
		return AGREEMENT if self.document_type == AGREEMENT else "Contract"

	def kinds(self):
		if self.document_type == APPENDIX:
			return {self.change_type}
		return {r.contract_type for r in self.contract_types}

	def check_overlap(self):
		"""Two enabled templates of the same kind and Valid From: which one prints is unclear."""
		others = frappe.get_all(
			"Labor Contract Template",
			filters={"enabled": 1, "document_type": self.document_type, "valid_from": self.valid_from, "name": ("!=", self.name or "")},
			pluck="name",
		)
		for name in others:
			other = frappe.get_doc("Labor Contract Template", name)
			common = self.kinds() & other.kinds()
			if common:
				frappe.throw(
					_("{0} already covers {1} from {2}: change the Valid From or disable one of them.").format(
						name, ", ".join(sorted(common)), frappe.format(self.valid_from, "Date")
					)
				)

	def preview_document(self):
		if self.preview_contract:
			return self.preview_contract
		if self.document_type == APPENDIX:
			filters = {"document_type": APPENDIX, "change_type": self.change_type}
		else:
			filters = {"document_type": "Contract", "contract_type": ("in", list(self.kinds()))}
		rows = frappe.get_all("Labor Contract", filters=filters, pluck="name", order_by="creation desc", limit=1)
		return rows[0] if rows else None

	def check_render(self):
		"""Render with one document so a Jinja error shows on Save, not when HR prints."""
		from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract_print import render_body

		name = self.preview_document()
		if not name:
			return
		try:
			render_body(frappe.get_doc("Labor Contract", name), body=self.body, kind=self.print_kind())
		except Exception as e:
			frappe.throw(_("The template does not render with {0}: {1}").format(name, cstr(e)))
