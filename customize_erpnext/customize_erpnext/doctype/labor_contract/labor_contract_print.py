# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Print a Labor Contract / appendix (plan .claude/plans/labor_contract_print.md, user 02/12/2026).

The wording of each kind of document is a `Labor Contract Template` (HTML + Jinja, IT maintains
it): the enabled template of the document's kind (contract types / appendix change type) with the
latest Valid From on or before the document's start date - an older contract printed again keeps
its wording; a document older than every template prints with the earliest one. Data shared by every template (employer representative, company, signing place)
is in Labor Contract Settings > Printing.

Flow (as the employee cards, public/js/employee_cards_preview.js): Print Contract (form) /
Print Contracts (list) -> `prepare_print` checks the data and renders the documents -> the browser
opens an EDITABLE page (contenteditable) -> HR fixes what is needed -> Print (browser) or
Download PDF: `download_pdf` gets the edited HTML of each document back, cleans it (nh3: text,
tables and formatting only - no script, image, link or url()), wraps it again with the
server's CSS + page header and runs wkhtmltopdf -> one PDF, or a ZIP of one PDF per document.
Nothing is stored as a File, nothing is emailed.

Personal Data Agreement (user 10/12/2026): printed NEXT TO a probation contract, as a separate
file - a template of document type "Personal Data Agreement" for the probation contract types. It
is signed once, with the probation contract: the later contracts have none (no template).

Employee Self Update Info (user 10/12/2026): the employee's "PHIẾU CẬP NHẬT THÔNG TIN NHÂN VIÊN", the very
PDF of the "Generate PDF" button of that DocType (api/self_update_info/receipt.py), as a separate file.
Any contract type; HR roles only. Shown in a frame in the tab (not editable), built again for the PDF.

Salaries are printed: only users who can read salaries (`can_read_salary`: HR Manager, CnB,
System Manager) can print, whatever their right on Labor Contract.
"""

import base64
import io
import json
import re
import zipfile

import frappe
from frappe import _
from dateutil.relativedelta import relativedelta
from frappe.utils import add_days, cint, cstr, escape_html, flt, getdate, now_datetime, strip_html, today

from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import APPENDIX
from customize_erpnext.api.vn_number_words import money_in_words_vi
from customize_erpnext.customize_erpnext.report.labor_contract_report.labor_contract_report import PLACE_OF_ISSUE_EN
from customize_erpnext.overrides.employee.employee_address import no_diacritics
from customize_erpnext.overrides.payroll.contract_salary import CONTRACT_FIELDS, can_read_salary, component_rows

LABOR_CONTRACT = "Labor Contract"
TEMPLATE_DT = "Labor Contract Template"
TEMPLATE_TYPE_DT = "Labor Contract Template Type"
SETTINGS_DT = "Labor Contract Settings"
# What is printed for a document: the contract / appendix itself, the Personal Data Agreement, or
# the employee's "PHIẾU CẬP NHẬT THÔNG TIN NHÂN VIÊN" (Employee Self Update Info, user 10/12/2026)
CONTRACT = "Contract"
AGREEMENT = "Personal Data Agreement"
SELF_UPDATE = "Employee Self Update Info"
KINDS = (CONTRACT, AGREEMENT, SELF_UPDATE)
HR_ROLES = ("HR Manager", "HR User", "System Manager")  # as the "Generate PDF" button of Self Update Info
PRINT_LIMIT = 100  # documents per request (~1 s of wkhtmltopdf each)
LOGO_PARTS = ("customize_erpnext", "employee_portal", "logo_blue.png")  # the TORAY logo of the paper contract
MONTHS_EN = (
	"January", "February", "March", "April", "May", "June",
	"July", "August", "September", "October", "November", "December",
)
FILENAME_BAD = re.compile(r'[\\/:*?"<>|\r\n\t]+')

EMPLOYER_FIELDS = (
	"representative_name", "representative_salutation_vi", "representative_salutation_en",
	"representative_title_vi", "representative_title_en",
	"representative_nationality_vi", "representative_nationality_en",
	"company_name_vi", "company_name_en", "company_phone", "company_email",
	"company_address_vi", "company_address_en", "workplace_vi", "workplace_en",
	"sign_place_vi", "sign_place_en", "employee_nationality_vi", "employee_nationality_en",
	"business_registration_vi",
)
EMPLOYEE_FIELDS = (
	"name", "employee_name", "gender", "date_of_birth", "designation", "custom_designation_vietnamese",
	"custom_id_card_no", "custom_id_card_date_of_issue", "custom_id_card_place_of_issue",
	"permanent_address", "custom_permanent_address_full", "custom_current_address_full",
	"date_of_joining", "cell_number", "personal_email",
)
GENDER_VI = {"Male": "Nam", "Female": "Nữ"}
SALUTATION_VI = {"Male": "Ông", "Female": "Bà"}
SALUTATION_EN = {"Male": "Mr", "Female": "Ms"}
# Appendix (samples PL-TIQN-0351-2611 position, PL-TIQN-2139-2611 salary, user 12/12/2026)
PROPERTY_DETAILS = {"Employee Promotion": "promotion_details", "Employee Transfer": "transfer_details"}
# (Employee field, label) that every template prints
REQUIRED_EMPLOYEE = (
	("date_of_birth", "Date of Birth"),
	("custom_id_card_no", "ID Card No"),
	("custom_id_card_date_of_issue", "ID Card - Date of Issue"),
	("custom_id_card_place_of_issue", "ID Card - Place of Issue"),
	("custom_permanent_address_full", "Permanent Address (Vietnamese)"),
	("permanent_address", "Permanent Address (English)"),
)
# The Personal Data Agreement is in Vietnamese only and prints no salary
REQUIRED_EMPLOYEE_AGREEMENT = (
	("custom_id_card_no", "ID Card No"),
	("custom_id_card_date_of_issue", "ID Card - Date of Issue"),
	("custom_permanent_address_full", "Permanent Address (Vietnamese)"),
)

# Edited HTML coming back from the browser: text, tables and formatting only.
ALLOWED_TAGS = {
	"div", "p", "span", "b", "strong", "i", "em", "u", "br", "hr", "sup", "sub",
	"table", "thead", "tbody", "tfoot", "tr", "td", "th", "colgroup", "col",
	"ul", "ol", "li", "h1", "h2", "h3", "h4", "h5",
}
ALLOWED_ATTRIBUTES = {"*": {"class", "style", "colspan", "rowspan", "align", "valign", "width"}}
ALLOWED_CSS = {
	"font-weight", "font-style", "font-size", "text-decoration", "text-align", "text-indent", "color",
	"line-height", "vertical-align", "white-space", "width", "min-width", "height", "min-height",
	"margin", "margin-top", "margin-bottom", "margin-left", "margin-right",
	"padding", "padding-top", "padding-bottom", "padding-left", "padding-right",
	"border", "border-top", "border-bottom", "border-left", "border-right", "border-collapse",
	"list-style-type", "page-break-before", "page-break-after", "page-break-inside",
}

# Page: A4, Arial (user 02/12/2026). The same CSS for the browser page and the PDF.
MARGINS = {"top": "12mm", "right": "18mm", "bottom": "14mm", "left": "20mm"}
CSS = """
body { font-family: Arial, Helvetica, sans-serif; font-size: 11.5pt; line-height: 1.32; color: #000; }
.lc-page-no { text-align: center; font-size: 9pt; margin-top: -9mm; }
.lc-logo { height: 11mm; display: block; margin-bottom: 4mm; }
.lc-ref { text-align: right; font-size: 9pt; }
.lc-body p { margin: 0; }
.lc-body table { border-collapse: collapse; }
.lc-body td { vertical-align: top; padding: 0 6px 0 0; }
.c { text-align: center; } .r { text-align: right; } .j { text-align: justify; }
.b { font-weight: bold; } .i { font-style: italic; } .u { text-decoration: underline; }
.lc-title { font-size: 14pt; font-weight: bold; text-align: center; }
.lc-gap { height: 9pt; } .lc-gap-s { height: 4pt; }
.lc-full { width: 100%; }
.amt { text-align: right; white-space: nowrap; }
.lc-body .lc-ind { padding-left: 18pt; } .lc-body .lc-ind2 { padding-left: 36pt; } .lc-body .lc-ind3 { padding-left: 54pt; }
.lc-body .lc-ind4 { padding-left: 72pt; } .lc-body .lc-ind5 { padding-left: 90pt; } .lc-body .lc-ind6 { padding-left: 108pt; }
.lc-body .lc-hang { text-indent: -18pt; }
.lc-sign td { text-align: center; width: 50%; }
.lc-body .lc-pl-salary td { border-bottom: 1px dotted #7f9db9; padding: 2pt 0; }
.lc-nobreak { page-break-inside: avoid; } .lc-body tr { page-break-inside: avoid; }
"""


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def _check_permission():
	if not can_read_salary():
		frappe.throw(_("Only users who can see salaries can print contracts."), frappe.PermissionError)


def _logo_data_uri():
	try:
		with open(frappe.get_app_path(*LOGO_PARTS), "rb") as f:
			return "data:image/png;base64," + base64.b64encode(f.read()).decode()
	except OSError:
		return ""


def template_for(doc, kind=CONTRACT):
	"""Name of the template a document prints with (kind: the contract itself or the Personal Data
	Agreement printed with it), or None."""
	on_date = getdate(doc.start_date or today())
	if kind == AGREEMENT and doc.document_type == APPENDIX:
		return None
	# A document older than every template (opening contracts started years ago, user 12/12/2026)
	# prints with the oldest one: the latest valid on its start date, else the earliest.
	if kind == CONTRACT and doc.document_type == APPENDIX:
		filters = {"enabled": 1, "document_type": APPENDIX, "change_type": doc.change_type or ""}
		rows = frappe.get_all(
			TEMPLATE_DT, filters={**filters, "valid_from": ("<=", on_date)}, pluck="name", order_by="valid_from desc", limit=1
		) or frappe.get_all(TEMPLATE_DT, filters=filters, pluck="name", order_by="valid_from asc", limit=1)
		return rows[0] if rows else None
	values = {"dt": TEMPLATE_DT, "kind": AGREEMENT if kind == AGREEMENT else CONTRACT, "type": doc.contract_type, "on": on_date}
	base = f"""
		SELECT t.name FROM `tab{TEMPLATE_DT}` t
		JOIN `tab{TEMPLATE_TYPE_DT}` c ON c.parent = t.name AND c.parenttype = %(dt)s
		WHERE t.enabled = 1 AND t.document_type = %(kind)s AND c.contract_type = %(type)s"""
	rows = frappe.db.sql(
		base + " AND t.valid_from <= %(on)s ORDER BY t.valid_from DESC, t.modified DESC LIMIT 1", values
	) or frappe.db.sql(base + " ORDER BY t.valid_from ASC, t.modified DESC LIMIT 1", values)
	return rows[0][0] if rows else None


def employer():
	s = frappe.get_single(SETTINGS_DT)
	e = frappe._dict({f: cstr(s.get(f)).strip() for f in EMPLOYER_FIELDS})
	e.workplace_vi = e.workplace_vi or e.company_address_vi
	e.workplace_en = e.workplace_en or e.company_address_en
	# company name on one line: templates need no replace("\n", ...) (a backslash pasted
	# through a rich-text editor breaks Jinja, user 14/12/2026)
	e.company_name_en_line = " ".join(e.company_name_en.split())
	e.company_name_vi_line = " ".join(e.company_name_vi.split())
	return e


def _employee(employee):
	emp = frappe.db.get_value("Employee", employee, list(EMPLOYEE_FIELDS), as_dict=True) or frappe._dict()
	if emp and not emp.custom_designation_vietnamese and emp.designation:
		emp.custom_designation_vietnamese = frappe.db.get_value("Designation", emp.designation, "custom_designation_vn")
	emp.designation_vi = emp.get("custom_designation_vietnamese") or emp.get("designation") or ""
	emp.designation_en = emp.get("designation") or ""
	emp.address_vi = emp.get("custom_permanent_address_full") or ""
	emp.address_en = emp.get("permanent_address") or ""
	emp.name_en = no_diacritics(emp.get("employee_name"))  # Tran Thi Hoai Tram
	emp.gender_en = emp.get("gender") or ""
	emp.gender_vi = GENDER_VI.get(emp.gender_en, emp.gender_en)
	emp.salutation_vi = SALUTATION_VI.get(emp.gender_en, "Ông/Bà")
	place = cstr(emp.get("custom_id_card_place_of_issue")).strip()
	emp.id_place_vi = place
	emp.id_place_en = PLACE_OF_ISSUE_EN.get(place.lower(), place)
	emp.phone = emp.get("cell_number") or ""
	emp.email = emp.get("personal_email") or ""
	return emp


def _salary(doc):
	"""Amounts of the salary frozen on the document (snapshot of its SSA), by SSA field."""
	field_of = {c["component"]: c["field"] for c in component_rows()}
	label_of = {c["field"]: c["label_en"] for c in component_rows()}
	s = frappe._dict({f: 0.0 for f in CONTRACT_FIELDS})
	for row in doc.get("salary_details") or []:
		field = field_of.get(row.salary_component)
		if field:
			s[field] = flt(row.amount)
	s.gross = flt(doc.get("salary_gross"))
	s.insurance = flt(doc.get("insurance_salary"))
	s.lines = [{"field": f, "label": label_of[f], "amount": s[f]} for f in label_of if s[f]]
	return s


def _designation_names(designation):
	vi = frappe.db.get_value("Designation", designation, "custom_designation_vn") if designation else None
	return frappe._dict(en=designation or "", vi=vi or designation or "")


def _position_change(doc):
	"""(before, after) designation of an appendix: the Promotion / Transfer it was made from
	(current -> new), else Internal Work History the day before / on its effective date."""
	before = after = None
	table = PROPERTY_DETAILS.get(doc.get("reference_doctype"))
	if table and doc.get("reference_name"):
		row = frappe.db.get_value(
			"Employee Property History",
			{"parenttype": doc.reference_doctype, "parent": doc.reference_name, "parentfield": table, "fieldname": "designation"},
			["current", "new"],
			as_dict=True,
		)
		if row:
			before, after = row.current, row.new
	if not after and doc.start_date:
		from customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract import positions_at

		old, new = positions_at([(doc.employee, add_days(doc.start_date, -1)), (doc.employee, doc.start_date)])
		before, after = before or old.get("designation"), new.get("designation")
	return _designation_names(before), _designation_names(after)


def _appendix(doc, emp):
	"""What an appendix prints besides the salary: the contract it belongs to, the position change."""
	if doc.document_type != APPENDIX:
		return None
	parent = (
		frappe.db.get_value(
			LABOR_CONTRACT, doc.parent_contract, ["name", "contract_type", "start_date", "signed_on"], as_dict=True
		)
		if doc.parent_contract
		else None
	) or frappe._dict()
	before, after = _position_change(doc)
	change = doc.change_type or ""
	return frappe._dict(
		number=doc.name,
		start=doc.start_date,
		change_type=change,
		salary=change in ("L", "LC"),
		position=change in ("C", "LC"),
		contract_number=parent.get("name") or "",
		# "signed on" of the contract: its signing date, else its start
		contract_signed=parent.get("signed_on") or parent.get("start_date"),
		contract_probation="probation" in cstr(parent.get("contract_type")).lower(),
		position_before=before,
		position_after=after,
		salutation_en=SALUTATION_EN.get(emp.get("gender"), "Mr/Ms"),
	)


def build_context(doc, document_date=None):
	emp = _employee(doc.employee)
	contract_days = cint(frappe.db.get_value("Employment Type", doc.contract_type, "custom_period")) if doc.contract_type else 0
	return {
		"doc": doc,
		"emp": emp,
		"employer": employer(),
		"salary": _salary(doc),
		"appendix": _appendix(doc, emp),
		"contract": frappe._dict(
			number=doc.name,
			days=contract_days,
			start=doc.start_date,
			end=doc.end_date,
			months=contract_months(doc.start_date, doc.end_date),
			indefinite=not doc.end_date,
			contract_type=doc.contract_type,
		),
		"document_date": getdate(document_date or today()),
		"d": fmt_date,
		"date_vi": date_vi,
		"date_en": date_en,
		"money": money,
		"words_vi": money_in_words_vi,
		"words_en": words_en,
		"lines": lines,
	}


# ---- helpers available in the templates ----
def fmt_date(value):
	"""27/11/2026"""
	return getdate(value).strftime("%d/%m/%Y") if value else ""


def date_vi(value):
	"""Ngày 27 tháng 11 năm 2026"""
	if not value:
		return ""
	v = getdate(value)
	return f"Ngày {v.day:02d} tháng {v.month:02d} năm {v.year}"


def date_en(value):
	"""27 November 2026 (month names written out: strftime("%B") follows the locale)"""
	if not value:
		return ""
	v = getdate(value)
	return f"{v.day:02d} {MONTHS_EN[v.month - 1]} {v.year}"


def money(value, zero=""):
	"""5,400,000 as on the paper contract; 0 / empty -> `zero` ("" = the line stays, the amount
	is blank, as on the probation agreement; money(x, "0") prints 0 as the labour contract)."""
	value = flt(value)
	return f"{value:,.0f}" if value else zero


def words_en(value):
	"""13047920 -> "Thirteen million forty seven thousand nine hundred and twenty" (as the contract)."""
	from num2words import num2words

	text = num2words(int(flt(value))).replace(",", "").replace("-", " ")
	return text[:1].upper() + text[1:]


def contract_months(start, end):
	"""15/11/2026 -> 14/11/2027 = 12 (the end day is worked); 0 without an end date."""
	if not start or not end:
		return 0
	delta = relativedelta(add_days(getdate(end), 1), getdate(start))
	return delta.years * 12 + delta.months


def lines(text):
	"""Multi-line Settings text -> escaped HTML with <br>."""
	from markupsafe import Markup

	return Markup("<br>").join(line for line in cstr(text).splitlines() if line.strip())


# ---------------------------------------------------------------------------
# Checks + render
# ---------------------------------------------------------------------------
def missing_data(doc, template=None, settings=None, emp=None, kind=CONTRACT):
	"""What stops a document from printing (list of messages, empty = can print)."""
	reasons = []
	template = template if template is not None else template_for(doc, kind)
	if kind == AGREEMENT:
		return _missing_agreement(doc, template, settings, emp)
	if not template:
		kind = doc.contract_type if doc.document_type != APPENDIX else _("Appendix {0}").format(doc.change_type or "")
		reasons.append(_("No enabled Labor Contract Template for {0} on {1}.").format(kind, fmt_date(doc.start_date)))
	settings = settings or employer()
	if not settings.representative_name or not settings.company_name_vi:
		reasons.append(_("Labor Contract Settings > Printing: set the representative and the company."))
	if not doc.salary_structure_assignment or not doc.get("salary_details"):
		reasons.append(_("Not bound to a Salary Structure Assignment (no salary to print)."))
	elif (
		not doc.get("is_opening")
		and not (doc.document_type == APPENDIX and doc.change_type == "C")
		and frappe.db.get_value("Salary Structure Assignment", doc.salary_structure_assignment, "docstatus") == 0
	):
		# the opening draft SSA holds sample salaries (user 15/12/2026)
		reasons.append(
			_("{0} is still a draft: enter the real salary and submit it before printing.").format(doc.salary_structure_assignment)
		)
	if not doc.start_date:
		reasons.append(_("Start Date is empty."))
	if doc.document_type == APPENDIX:
		if not doc.parent_contract:
			reasons.append(_("The appendix is not linked to a contract (Parent Contract is empty)."))
		if doc.change_type in ("C", "LC") and not _position_change(doc)[1].en:
			reasons.append(_("No new designation found for the appendix (Promotion / Transfer or Internal Work History)."))
	emp = emp or _employee(doc.employee)
	empty = [_(label) for field, label in REQUIRED_EMPLOYEE if not emp.get(field)]
	if empty:
		reasons.append(_("Employee {0} has no {1}.").format(doc.employee, ", ".join(empty)))
	return reasons


def _missing_agreement(doc, template, settings, emp):
	reasons = []
	if not template:
		reasons.append(
			_("No Personal Data Agreement for {0}: it is signed once, with the probation contract.").format(
				doc.contract_type or _("Appendix")
			)
		)
		return reasons
	settings = settings or employer()
	if not settings.representative_name or not settings.company_name_vi:
		reasons.append(_("Labor Contract Settings > Printing: set the representative and the company."))
	emp = emp or _employee(doc.employee)
	empty = [_(label) for field, label in REQUIRED_EMPLOYEE_AGREEMENT if not emp.get(field)]
	if empty:
		reasons.append(_("Employee {0} has no {1}.").format(doc.employee, ", ".join(empty)))
	return reasons


def render_body(doc, document_date=None, body=None, kind=CONTRACT):
	"""HTML of the document body (the template rendered with the document's data)."""
	if body is None:
		template = template_for(doc, kind)
		if not template:
			frappe.throw(_("No enabled Labor Contract Template for {0}.").format(doc.name))
		body = frappe.db.get_value(TEMPLATE_DT, template, "body")
	# autoescape: employee data (addresses the employee updates in the portal...) goes into a
	# same-origin page - it must not be able to add markup / script to it.
	return frappe.get_jenv().overlay(autoescape=True).from_string(body or "").render(build_context(doc, document_date))


def _kind(value):
	return value if value in KINDS else CONTRACT


def header_text(doc, kind=CONTRACT):
	"""Top of every page (user 02/12/2026): document number + employee name.
	Personal Data Agreement (user 10/12/2026): employee code + employee name."""
	first = doc.employee if kind == AGREEMENT else doc.name
	return f"{first or ''} {doc.employee_name or ''}".strip()


def file_name(doc, kind=CONTRACT):
	parts = [doc.name, doc.employee_name] + ([kind] if kind != CONTRACT else [])
	return "_".join(" ".join(FILENAME_BAD.sub(" ", cstr(p)).split()) for p in parts if p) + ".pdf"


def _head_html(text):
	"""Top right of EVERY page: document number + employee name (as the paper contract)."""
	return f'<div class="lc-ref">{escape_html(text)}</div>'


def _logo_html(logo):
	"""Logo: top left of the FIRST page only (user 02/12/2026) - so it is part of the body, not
	of the page header. Not editable, added again by the server for the PDF."""
	return f'<img class="lc-logo" src="{logo}">' if logo else ""


# ---- the editable page in the browser ----
SCREEN_CSS = """
@page { size: A4; margin: %(top)s %(right)s %(bottom)s %(left)s; }
.lc-sheet { width: 100%%; border-collapse: collapse; }
.lc-sheet > thead { display: table-header-group; }
.lc-sheet > thead td { padding-bottom: 5mm; }
.lc-doc { page-break-after: always; }
.lc-doc:last-child { page-break-after: auto; }
[contenteditable]:focus { outline: 1px dashed #4a90e2; }
.lc-frame iframe { display: block; width: 100%%; border: 0; }
@media screen { .lc-doc.lc-frame { padding: 0; } }
@media screen {
	body { background: #e9ecef; margin: 0; padding: 56px 0 24px; }
	.lc-doc { background: #fff; width: 210mm; box-sizing: border-box; margin: 0 auto 16px;
		padding: %(top)s %(right)s %(bottom)s %(left)s; box-shadow: 0 1px 4px rgba(0,0,0,.15); }
}
@media print { body { margin: 0; } }
""" % MARGINS


def browser_page(items, title):
	"""Full HTML page: one .lc-doc per document (header row repeated on every printed page)."""
	logo = _logo_data_uri()
	docs = []
	for it in items:
		if it.kind == SELF_UPDATE:
			docs.append(_self_update_page(it))
			continue
		docs.append(
			f'<div class="lc-doc" data-name="{escape_html(it.name)}" data-kind="{escape_html(it.kind)}" data-file="{escape_html(it.file)}">'
			'<table class="lc-sheet"><thead><tr><td>'
			f"{_head_html(it.header)}"
			"</td></tr></thead><tbody><tr><td>"
			f"{_logo_html(logo)}"
			f'<div class="lc-body" contenteditable="true">{it.body}</div>'
			"</td></tr></tbody></table></div>"
		)
	return (
		f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{escape_html(title)}</title>'
		f"<style>{CSS}{SCREEN_CSS}</style></head><body>{''.join(docs)}</body></html>"
	)


def _self_update_page(it):
	"""Self Update Info in the tab: the very form of its "Generate PDF" button, shown in a frame (its own
	CSS), not editable - Download PDF builds it again on the server (fitted to 1 A4 page)."""
	return (
		f'<div class="lc-doc lc-frame" data-name="{escape_html(it.name)}" data-kind="{SELF_UPDATE}" data-file="{escape_html(it.file)}">'
		f'<iframe sandbox="allow-same-origin" srcdoc="{escape_html(it.body)}" scrolling="no" '
		"""onload="this.style.height=this.contentDocument.documentElement.scrollHeight+'px'"></iframe></div>"""
	)


def _self_update_info():
	"""(Self Update Info DocType, its "Info for Sign" config) - imported here: the module is large."""
	from customize_erpnext.api.self_update_info.config import _build_config, _info_for_sign_config
	from customize_erpnext.api.self_update_info.rules import INFO_DT

	return INFO_DT, _info_for_sign_config(_build_config())


def _missing_self_update(doc, info_dt):
	if not any(r in frappe.get_roles() for r in HR_ROLES):
		return [_("Only HR can print the Employee Self Update Info.")]
	if not frappe.db.exists(info_dt, doc.employee):
		return [_("{0} has no Employee Self Update Info.").format(doc.employee)]
	if not frappe.has_permission(info_dt, "read", doc.employee):
		return [_("No permission to read the Employee Self Update Info of {0}.").format(doc.employee)]
	return []


def _kinds(kinds):
	kinds = json.loads(kinds) if isinstance(kinds, str) else kinds
	kinds = [k for k in KINDS if k in (kinds if kinds is not None else [CONTRACT])]
	if not kinds:
		frappe.throw(_("Choose at least one document to print."))
	return kinds


def _items(names, document_date, kinds=(CONTRACT,)):
	"""(rendered items, skipped) for the documents `names`: per document, its contract and/or its
	Personal Data Agreement - each one a separate item (= a separate PDF)."""
	settings = employer()
	info_dt, info_config = _self_update_info() if SELF_UPDATE in kinds else (None, None)
	items, skipped = [], []
	for name in names:
		doc = frappe.get_doc(LABOR_CONTRACT, name)
		doc.check_permission("read")
		emp = _employee(doc.employee)
		for kind in kinds:
			template = None
			if kind == SELF_UPDATE:
				reasons = _missing_self_update(doc, info_dt)
				if not reasons:
					from customize_erpnext.api.self_update_info.receipt import _hr_receipt_html

					body = _hr_receipt_html(frappe.get_doc(info_dt, doc.employee), info_config)
			else:
				template = template_for(doc, kind)
				reasons = missing_data(doc, template=template, settings=settings, emp=emp, kind=kind)
			if not reasons and kind != SELF_UPDATE:
				try:
					body = render_body(doc, document_date, frappe.db.get_value(TEMPLATE_DT, template, "body"), kind)
				except Exception as e:
					reasons = [_("Template {0}: {1}").format(template, cstr(e))]
			if reasons:
				skipped.append({
					"name": doc.name, "employee_name": doc.employee_name, "kind": kind, "kind_label": _(kind), "reasons": reasons,
				})
				continue
			items.append(frappe._dict(name=doc.name, kind=kind, header=header_text(doc, kind), body=body, file=file_name(doc, kind)))
	return items, skipped


def _names(names):
	names = json.loads(names) if isinstance(names, str) else names
	names = list(dict.fromkeys(n for n in (names or []) if n))
	if not names:
		frappe.throw(_("Select the documents to print."))
	if len(names) > PRINT_LIMIT:
		frappe.throw(_("At most {0} documents at a time.").format(PRINT_LIMIT))
	return names


@frappe.whitelist()
def print_options(names):
	"""Print Contract dialog: tick Personal Data Agreement and Employee Self Update Info by default when
	one of the documents has an agreement (= a probation contract = a new employee)."""
	_check_permission()
	names = _names(names)
	docs = frappe.get_all(LABOR_CONTRACT, filters={"name": ("in", names)}, fields=["name", "document_type", "contract_type", "start_date"])
	probation = any(template_for(frappe._dict(d), AGREEMENT) for d in docs)
	return {"agreement": probation, "self_update": probation and any(r in frappe.get_roles() for r in HR_ROLES)}


@frappe.whitelist()
def prepare_print(names, document_date=None, kinds=None):
	"""Editable page of the documents that can print + those that cannot (and why). Writes nothing.
	kinds: Contract / Personal Data Agreement / Employee Self Update Info (default: the contract)."""
	_check_permission()
	names = _names(names)
	items, skipped = _items(names, document_date, _kinds(kinds))
	title = items[0].header if len(items) == 1 else _("{0} labor contracts").format(len(items))
	return {
		"html": browser_page(items, title) if items else "",
		"printed": [it.name for it in items],
		"files": len(items),
		"skipped": skipped,
	}


@frappe.whitelist()
def check_print(names, document_date=None, kinds=None):
	"""Print Contract dialog > Check Data: the checks of prepare_print (data, template, rendering,
	Self Update Info) without the page. Writes nothing."""
	_check_permission()
	names = _names(names)
	items, skipped = _items(names, document_date, _kinds(kinds))
	return {"ready": len(items), "skipped": skipped}


@frappe.whitelist()
def preview_template(body, contract=None, document_date=None, kind=None):
	"""Template form > Preview: the body being edited (saved or not), rendered with one document."""
	frappe.only_for("System Manager")
	_check_permission()
	if not contract:
		frappe.throw(_("Set the Preview Contract first."))
	doc = frappe.get_doc(LABOR_CONTRACT, contract)
	doc.check_permission("read")
	kind = AGREEMENT if kind == AGREEMENT else CONTRACT
	item = frappe._dict(
		name=doc.name, kind=kind, header=header_text(doc, kind), body=render_body(doc, document_date, body, kind), file=file_name(doc, kind)
	)
	return {"html": browser_page([item], _("Preview {0}").format(doc.name)), "missing": missing_data(doc, template=True, kind=kind)}


# ---- PDF from the edited page ----
def clean_body(html):
	import nh3

	return nh3.clean(
		cstr(html),
		tags=ALLOWED_TAGS,
		attributes=ALLOWED_ATTRIBUTES,
		filter_style_properties=ALLOWED_CSS,
		url_schemes=set(),
		strip_comments=True,
		link_rel=None,
	)


# PDF: the number line is wkhtmltopdf's page header (every page), in the top margin.
# With a header, get_pdf keeps the margin-top of the options; margin-bottom is forced to
# 15 mm (no footer) unless a `.print-format` CSS rule says otherwise - and NO such rule here:
# frappe wraps the header in a `.print-format` div too, the rule would push the header down
# (02/12/2026: the first version did, the page looked off-margin).
PDF_MARGIN_TOP = "20mm"
# wkhtmltopdf anchors the header to the BOTTOM of the top margin: frappe's header page
# (pdf_header_footer.html, padding-bottom 5 mm) puts the number line ~14 mm from the top.
PDF_CSS = "body { margin: 0; }"  # no browser default 8px around the body
# Page number "Trang 1/8" (user 11/12/2026): wkhtmltopdf page footer, counted per PDF (= per document).
# frappe fills the .page / .topage spans (pdf_header_footer.html, subst()).
# The footer page starts at the top of the bottom margin with frappe's 15 mm padding-top (!important),
# which would print the number below the paper: margin-top -9 mm pulls it back (~9 mm from the bottom).
PDF_MARGIN_BOTTOM = "15mm"
PDF_FOOTER = '<div class="lc-page-no">Trang <span class="page"></span>/<span class="topage"></span></div>'


def pdf_options():
	return {
		"page-size": "A4",
		"margin-top": PDF_MARGIN_TOP,
		"margin-bottom": PDF_MARGIN_BOTTOM,
		"margin-left": MARGINS["left"],
		"margin-right": MARGINS["right"],
		"encoding": "UTF-8",
	}


def _pdf(header, body):
	from frappe.utils.pdf import get_pdf

	html = (
		'<!DOCTYPE html><html><head><meta charset="utf-8">'
		f"<style>{CSS}{PDF_CSS}</style></head><body>"
		f'<div id="header-html">{_head_html(header)}</div>'
		f"{_logo_html(_logo_data_uri())}"
		f'<div class="lc-body">{body}</div>'
		f'<div id="footer-html">{PDF_FOOTER}</div>'
		"</body></html>"
	)
	return get_pdf(html, pdf_options())


@frappe.whitelist(methods=["POST"])
def download_pdf(docs):
	"""`docs` = [{name, header, body}] edited in the browser -> 1 PDF, or a ZIP of one PDF each."""
	_check_permission()
	docs = json.loads(docs) if isinstance(docs, str) else docs
	if not docs:
		frappe.throw(_("Nothing to download."))
	if len(docs) > PRINT_LIMIT:
		frappe.throw(_("At most {0} documents at a time.").format(PRINT_LIMIT))
	files = []
	info_dt = info_config = None
	for d in docs:
		doc = frappe.get_doc(LABOR_CONTRACT, cstr(d.get("name")))
		doc.check_permission("read")
		kind = _kind(d.get("kind"))
		if kind == SELF_UPDATE:
			# not edited in the tab: the same PDF as its "Generate PDF" button (fitted to 1 page)
			from customize_erpnext.api.self_update_info.receipt import _hr_receipt_pdf

			if not info_dt:
				info_dt, info_config = _self_update_info()
			reasons = _missing_self_update(doc, info_dt)
			if reasons:
				frappe.throw(f"{doc.name}: {reasons[0]}")
			files.append((doc, kind, file_name(doc, kind), _hr_receipt_pdf(frappe.get_doc(info_dt, doc.employee), info_config)))
			continue
		header = " ".join(strip_html(cstr(d.get("header"))).split()) or header_text(doc, kind)
		files.append((doc, kind, file_name(doc, kind), _pdf(header, clean_body(d.get("body")))))
	printed = {
		AGREEMENT: _("Personal Data Agreement printed to PDF"),
		SELF_UPDATE: _("Employee Self Update Info printed to PDF"),
	}
	for doc, kind, _f, _p in files:
		doc.add_comment("Info", printed.get(kind) or _("Printed to PDF"))
	files = [(doc, name, content) for doc, _k, name, content in files]
	if len(files) == 1:
		_doc, filename, content = files[0]
	else:
		filename = f"Labor Contracts_{len(files)}_{now_datetime().strftime('%y%m%d %H%M%S')}.zip"
		buffer = io.BytesIO()
		with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
			for _doc, name, content in files:
				z.writestr(name, content)
		content = buffer.getvalue()
	frappe.response["filename"] = filename
	frappe.response["filecontent"] = content
	frappe.response["type"] = "binary"


# ---- Print Format "Labor Contract" (form Print / Ctrl+P): quick look, today's date ----
def labor_contract_print_html(doc):
	"""Jinja method (hooks.py): the same page as Print Contract, not editable."""
	if not can_read_salary():
		return f"<p>{escape_html(_('Only users who can see salaries can print contracts.'))}</p>"
	reasons = missing_data(doc)
	if reasons:
		items = "".join(f"<li>{escape_html(r)}</li>" for r in reasons)
		return f"<p><b>{escape_html(_('This document cannot be printed yet:'))}</b></p><ul>{items}</ul>"
	body = render_body(doc)
	logo = _logo_data_uri()
	return f"<style>{CSS}</style>{_head_html(header_text(doc))}{_logo_html(logo)}<div class='lc-body'>{body}</div>"
