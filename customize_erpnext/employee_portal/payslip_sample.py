# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Sample numbers for the first rows of a payslip template ("With sample data", 05/12/2026):
shows C&B what goes in each column. Invented but consistent figures, read from the meaning
of the structure's lines - never from fixed codes, the PIC may change the structure:

- Basic (report_key) = the salary of the designation's tier; Actual Days = days worked x
  basic / standard days; OT Hours lines = hours x hourly rate x 150 / 200 / 300 %.
- Other lines by their English label (allowances, incentives, insurance 8 / 1.5 / 1 %, union
  fee, personal income tax, 21.5 % paid to someone without insurance...); unknown ones 0.
- A line with children = the sum of its money children (except Basic: the children are
  days); a formula "c=a+b" is worked out with the letters of the other lines.

Every sample row is marked in Note ([SAMPLE] ...) and filled yellow; parse_upload refuses
those rows so a template with sample numbers can never be published by mistake."""

import hashlib
import random
import re
from datetime import timedelta

import frappe
from frappe.utils import flt, getdate

SAMPLE_PREFIX = "[SAMPLE]"
SAMPLE_ROWS = 10
PERSONAL_DEDUCTION, DEPENDANT_DEDUCTION = 15_500_000, 6_200_000
PIT_BRACKETS = [(10_000_000, 0.05), (30_000_000, 0.10), (60_000_000, 0.20), (100_000_000, 0.30), (None, 0.35)]
UNION_FEE = 38_948
# Designation tier -> (basic range, position allowance, phone, technical, responsibility)
TIERS = {
	"manager": ((28_000_000, 40_000_000), 3_000_000, 500_000, 0, 1_000_000),
	"leader": ((14_000_000, 20_000_000), 1_500_000, 300_000, 0, 500_000),
	"staff": ((10_000_000, 16_000_000), 0, 200_000, 500_000, 0),
	"worker": ((5_500_000, 8_000_000), 0, 0, 0, 0),
}
# One story per sample row, so the 10 rows look different.
SCENARIOS = [
	{"absent": 0, "ot": (8, 0, 0)},
	{"absent": 1, "ot": (4, 4, 0)},
	{"absent": 0, "ot": (24, 16, 8)},
	{"absent": 0.5, "ot": (0, 0, 0), "kpi": True},
	{"absent": 0, "ot": (12, 8, 0), "no_insurance": True},
	{"absent": 2, "ot": (2, 0, 0), "adjust": 250_000},
	{"absent": 0, "ot": (16, 4, 0), "marriage": 1_000_000},
	{"absent": 3, "ot": (0, 0, 0), "annual_leave": 2},
	{"absent": 0, "ot": (10, 8, 0), "adjust": -150_000, "pit_refund": 350_000},
	{"absent": 0, "ot": (6, 0, 0), "kpi": True, "accommodation": True},
]
OT_RATE_WORDS = (("holiday", 3.0), ("weekend", 2.0), ("sunday", 2.0), ("night", 2.0), ("normal", 1.5))


def _rng(*key):
	return random.Random(int(hashlib.md5("|".join(map(str, key)).encode()).hexdigest()[:12], 16))


def _tier(designation):
	d = (designation or "").lower()
	if re.search(r"manager|director|head|chief", d):
		return "manager"
	if re.search(r"leader|supervisor|subleader|foreman", d):
		return "leader"
	if re.search(r"engineer|executive|account|officer|specialist|staff|it\b|qa|qc|admin|nurse|planner|merchandis", d):
		return "staff"
	return "worker"


def _pit(taxable):
	tax, low = 0.0, 0
	for top, rate in PIT_BRACKETS:
		if taxable <= low:
			break
		tax += ((min(taxable, top) if top else taxable) - low) * rate
		low = top or low
	return round(tax)


def _days_between(d1, d2):
	"""Working days (Sunday off) from d1 to d2."""
	if not d1 or not d2:
		return None
	d, n = getdate(d1), 0
	while d <= getdate(d2):
		n += d.weekday() != 6
		d += timedelta(days=1)
	return n


def _has(label, *words):
	text = f" {label.lower()} "
	return any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text) for w in words)


def _ot_rates(ot_lines):
	rates = []
	for i, line in enumerate(ot_lines):
		label = (line.label_en or "").lower()
		rate = next((r for w, r in OT_RATE_WORDS if w in label), None)
		rates.append(rate or (1.5, 2.0, 3.0)[min(i, 2)])
	return rates


def sample_values(lines, employee, row_from, row_to, std_days, index):
	"""{code: (amount, quantity)} for one row. `employee` has designation, gender,
	relieving_date; `std_days` is the standard days the template already filled."""
	sc = SCENARIOS[index % len(SCENARIOS)]
	r = _rng(employee.name, index)
	tier = _tier(employee.designation)
	(low, high), position, phone, technical, responsibility = TIERS[tier]
	basic = round(r.uniform(low, high) / 50_000) * 50_000
	std = flt(std_days) or 26
	worked = _days_between(row_from, row_to)
	worked = min(worked, std) if worked is not None else std
	actual = max(worked - sc["absent"], 0)
	hourly = basic / std / 8
	children = r.choice([0, 0, 1, 1, 2])
	female = (employee.gender or "") == "Female"
	insured = actual >= 14 and not sc.get("no_insurance")
	full_month = actual >= std

	amount, qty = {}, {}
	by_code = {l.code: l for l in lines}
	kids = {}
	for l in lines:
		if l.parent_code in by_code:
			kids.setdefault(l.parent_code, []).append(l)
	ot_lines = [l for l in lines if l.report_key == "OT Hours"]
	ot_rates = dict(zip((l.code for l in ot_lines), _ot_rates(ot_lines)))
	# Fewer days worked (joined / left during the period) = proportionally fewer OT hours.
	scale = actual / std if std else 0
	ot_hours = {
		c: (0 if tier == "manager" else round(h * scale * 2) / 2)
		for c, h in zip((l.code for l in ot_lines), sc["ot"] + (0,) * len(ot_lines))
	}

	def leaf(l):
		label = l.label_en or ""
		if l.report_key == "Basic":
			return basic, None
		if l.report_key == "Standard Days":
			return None, std
		if l.report_key == "Actual Days":
			return (round(basic * actual / std) if l.unit == "VND" else None), actual
		if l.report_key == "OT Hours":
			h = ot_hours.get(l.code, 0)
			return (round(hourly * h * ot_rates[l.code]) if l.unit == "VND" else None), h
		if l.unit != "VND":
			return None, 0
		q = None
		if l.section == "Earnings":
			if _has(label, "technical"):
				return technical, q
			if _has(label, "position"):
				return position, q
			if _has(label, "accommodation", "housing"):
				return (500_000 if sc.get("accommodation") else 0), q
			if _has(label, "phone"):
				return phone, q
			if _has(label, "fire prevention"):
				return (150_000 if index % 3 == 0 else 0), q
			if _has(label, "safety", "hygiene"):
				return (150_000 if tier == "worker" and index % 2 == 0 else 0), q
			if _has(label, "supporting stage", "supporting stages"):
				return (200_000 if tier == "worker" and index % 4 == 1 else 0), q
			if _has(label, "training"):
				return (100_000 if index == 2 else 0), q
			if _has(label, "attendance incentive", "diligence"):
				return (300_000 if full_month and tier in ("worker", "staff") else 0), q
			if _has(label, "responsibility"):
				return responsibility, q
			if _has(label, "kpi"):
				return (r.choice([300_000, 500_000, 800_000]) if sc.get("kpi") else 0), q
			if _has(label, "shift"):
				return (round(20_000 * actual) if tier == "worker" and index % 2 == 1 else 0), q
			if _has(label, "children", "child"):
				return 200_000 * children, q
			if _has(label, "commuting allowance", "travel allowance", "petrol"):
				return (300_000 if tier != "manager" and index % 3 != 2 else 0), q
			return 0, q
		if l.section == "Others":
			if _has(label, "21.5%", "21,5%") or "21.5" in label:
				return (round((basic + position) * 0.215) if sc.get("no_insurance") and actual >= 14 else 0), q
			if _has(label, "annual leave"):
				days = sc.get("annual_leave") or (
					2.5 if employee.relieving_date and getdate(row_from) <= getdate(employee.relieving_date) <= getdate(row_to) + timedelta(days=1) else 0
				)
				return round(basic / std * days), (days if l.quantity_unit else None)
			if _has(label, "menstrual"):
				days = 3 if female and actual >= 10 else 0
				return round(hourly * 0.5 * days), (days if l.quantity_unit else None)
			if _has(label, "marriage", "wedding"):
				return sc.get("marriage", 0), q
			if _has(label, "pit finalization", "tax refund"):
				return sc.get("pit_refund", 0), q
			return 0, (0 if l.quantity_unit else None)
		return 0, (0 if l.quantity_unit else None)

	# Joined / left during the period: monthly allowances and incentives pro rata.
	part = min(actual / std, 1) if std else 1
	for l in lines:
		a, q = leaf(l) if l.code not in kids or l.report_key == "Basic" else (None, None)
		if a and part < 1 and l.section == "Earnings" and not l.report_key:
			a = round(a * part / 1000) * 1000
		amount[l.code], qty[l.code] = a, q

	base = basic + position if insured else 0
	deduction_rules = (
		(("si", "social insurance"), 0.08),
		(("hi", "health insurance"), 0.015),
		(("ui", "unemployment insurance"), 0.01),
	)

	def insurance_of(l):
		for words, rate in deduction_rules:
			if _has(l.label_en or "", *words):
				return round(base * rate)
		return None

	letters = {}
	for l in lines:
		m = re.match(r"\s*([a-z])\b", l.formula_display or "")
		if m:
			letters[m.group(1)] = l.code

	def compute_totals(pit):
		for l in sorted(lines, key=lambda x: -len(x.code.split("."))):
			if l.section == "Deductions" and l.code not in kids and l.unit == "VND":
				ins = insurance_of(l)
				if ins is not None:
					amount[l.code] = ins
				elif _has(l.label_en or "", "union"):
					amount[l.code] = UNION_FEE if base else 0
				elif _has(l.label_en or "", "pit", "income tax"):
					amount[l.code] = pit
				else:
					amount[l.code] = 0
			if l.code in kids and l.report_key != "Basic" and l.unit == "VND":
				amount[l.code] = sum(flt(amount.get(k.code)) for k in kids[l.code] if k.unit == "VND")
		if not kids.get(_adjustment_code()):
			code = _adjustment_code()
			if code:
				amount[code] = sc.get("adjust", 0)
		# formulas in code order: "c=a+b" - a Basic line counts its paid part (Actual Days)
		actual_line = next((l for l in lines if l.report_key == "Actual Days" and l.unit == "VND"), None)
		for l in lines:
			m = re.match(r"\s*([a-z])\s*=\s*(.+)$", l.formula_display or "")
			if not m:
				continue
			total, ok = 0.0, True
			for sign, letter in re.findall(r"([+-]?)\s*([a-z])", m.group(2)):
				code = letters.get(letter)
				if not code:
					ok = False
					break
				line = by_code[code]
				value = amount.get(actual_line.code) if line.report_key == "Basic" and actual_line else amount.get(code)
				total += -flt(value) if sign == "-" else flt(value)
			if ok:
				amount[l.code] = round(total)
		net = next((l for l in lines if l.report_key == "Net"), None)
		if net and "=" not in (net.formula_display or ""):
			signs = {"Earnings": 1, "Deductions": -1, "Others": 1, "Adjustment": 1}
			amount[net.code] = sum(
				signs[l.section] * flt(amount.get(l.code)) for l in lines if l.row_type == "Section Total" and l.section in signs
			)

	def _adjustment_code():
		return next((l.code for l in lines if l.section == "Adjustment" and l.row_type == "Section Total"), None)

	compute_totals(0)
	gross_line = next((l for l in lines if l.report_key == "Gross"), None)
	gross = flt(amount.get(gross_line.code)) if gross_line else 0
	insurance = sum(flt(amount.get(l.code)) for l in lines if l.section == "Deductions" and insurance_of(l) is not None)
	phone_paid = sum(flt(amount.get(l.code)) for l in lines if l.section == "Earnings" and _has(l.label_en or "", "phone"))
	ot_exempt = sum(
		flt(amount.get(c)) / ot_rates[c] * (ot_rates[c] - 1) for c in ot_rates if by_code[c].unit == "VND"
	)
	taxable_others = sum(
		flt(amount.get(l.code)) for l in lines if l.section == "Others" and _has(l.label_en or "", "annual leave", "21.5%")
	)
	taxable = gross - phone_paid - ot_exempt + taxable_others + sc.get("adjust", 0) - insurance
	taxable -= PERSONAL_DEDUCTION + DEPENDANT_DEDUCTION * children
	compute_totals(_pit(max(taxable, 0)))
	return {code: (amount.get(code), qty.get(code)) for code in by_code}, _note(locals())


def _note(v):
	"""What the row shows, in words - written from its own numbers, never a canned story."""
	lines, amount, qty, sc = v["lines"], v["amount"], v["qty"], v["sc"]

	def total(pred, field=amount):
		return sum(flt(field.get(l.code)) for l in lines if pred(l))

	def n(x):
		return f"{x:g}".replace(".", ",")

	parts = []
	if v["worked"] < v["std"]:
		parts.append(f"làm {n(v['worked'])}/{n(v['std'])} ngày trong kỳ")
	if sc["absent"]:
		parts.append(f"nghỉ {n(sc['absent'])} ngày")
	elif v["worked"] >= v["std"]:
		parts.append("đủ công")
	hours = total(lambda l: l.report_key == "OT Hours", qty)
	if hours:
		parts.append(f"tăng ca {n(hours)} giờ")
	if not v["insured"]:
		paid_215 = total(lambda l: l.section == "Others" and "21.5" in (l.label_en or ""))
		parts.append("chưa đóng BHXH, nhận 21,5% vào lương" if paid_215 else "không đóng BHXH (làm dưới 14 ngày)")
	for words, text in (
		(("kpi",), "thưởng KPI"),
		(("accommodation", "housing"), "phụ cấp nhà ở"),
		(("marriage", "wedding"), "quà cưới"),
		(("pit finalization", "tax refund"), "hoàn thuế quyết toán"),
	):
		if total(lambda l: l.code not in v["kids"] and _has(l.label_en or "", *words)):
			parts.append(text)
	leave = total(lambda l: _has(l.label_en or "", "annual leave"), qty)
	if leave:
		parts.append(f"trả {n(leave)} ngày phép năm")
	adjust = sc.get("adjust", 0)
	if adjust > 0:
		parts.append("truy lĩnh khoản thiếu tháng trước")
	elif adjust < 0:
		parts.append("thu hồi khoản trả thừa tháng trước")
	text = ", ".join(parts)
	return f"{SAMPLE_PREFIX} {text[:1].upper()}{text[1:]}"


def fill(ws, lines, employees, header, ident_count, amount_header, qty_header):
	"""Write sample numbers into the first SAMPLE_ROWS data rows of `ws` (row 2 on)."""
	from openpyxl.styles import PatternFill

	col = {h: i for i, h in enumerate(header)}
	note_col, std_col = col["Note"], None
	std_line = next((l for l in lines if l.report_key == "Standard Days"), None)
	if std_line:
		std_col = col.get(amount_header(std_line))
	info = {
		e.name: e
		for e in frappe.get_all(
			"Employee",
			filters={"name": ("in", [e.name for e in employees[:SAMPLE_ROWS]] or [""])},
			fields=["name", "designation", "gender", "relieving_date"],
		)
	}
	fill_yellow = PatternFill("solid", fgColor="FFF2CC")
	for index, row in enumerate(ws.iter_rows(min_row=2, max_row=1 + min(SAMPLE_ROWS, len(employees)))):
		emp = info.get(row[col["Employee"]].value)
		if not emp:
			continue
		std = row[std_col].value if std_col is not None else None
		values, note = sample_values(lines, emp, row[col["Period From"]].value, row[col["Period To"]].value, std, index)
		for line in lines:
			a, q = values.get(line.code, (None, None))
			if line.quantity_unit and line.unit == "VND":
				row[col[qty_header(line)]].value = q or None
				row[col[amount_header(line)]].value = a or None
			elif line.unit == "VND":
				row[col[amount_header(line)]].value = a or None
			elif line.report_key != "Standard Days" or row[col[amount_header(line)]].value is None:
				row[col[amount_header(line)]].value = q or None
		row[note_col].value = note
		for cell in row:
			cell.fill = fill_yellow


# ---------------------------------------------------------------------------
# Pay Run template (Tet bonus, 16/12/2026)
# ---------------------------------------------------------------------------
# Unpaid days (leave without pay + late / early) of the 10 sample rows, and their salary advance.
RUN_UNPAID = [0, 2, 0, 5.5, 0, 1, 0, 12, 0, 3]
RUN_ADVANCE = [3_000_000, 0, 2_000_000, 0, 3_000_000, 1_500_000, 0, 0, 2_000_000, 3_000_000]
RUN_FORMULA = re.compile(r"^\s*\(?\s*(\d+(?:\.\d+)*)\s*\)?\s*=\s*(.+)$")


def _run_formula(text, values):
	""""7 = 1 / 3 * 6" -> (code, value) from the other lines' values, or None. Only numbers
	(line codes), + - * / and brackets; a division by 0 gives 0."""
	m = RUN_FORMULA.match(text or "")
	if not m:
		return None
	expr = re.sub(r"\(\s*(\d+(?:\.\d+)*)\s*\)", r"\1", m.group(2))  # "(4)-(5)" -> "4-5"
	if not re.fullmatch(r"[\d.\s+\-*/()]+", expr):
		return None
	py = re.sub(r"\d+(?:\.\d+)*", lambda t: f"v({t.group(0)!r})", expr)
	try:
		return m.group(1), eval(py, {"__builtins__": {}}, {"v": lambda c: flt(values.get(c))})
	except ZeroDivisionError:
		return m.group(1), 0
	except Exception:
		return None


def run_sample_values(lines, employee, run, index):
	"""{code: number} for one Pay Run row: Basic = salary of the designation tier; Standard
	Days = days of the year before the pay date; the other Day line without a formula that
	comes first = days worked that year (from the joining date), the next one = unpaid days;
	advance / PIT by label; formula lines worked out from the codes."""
	r = _rng(employee.name, run.name, index)
	tier = _tier(employee.designation)
	(low, high) = TIERS[tier][0]
	basic = round(r.uniform(low, high) / 50_000) * 50_000
	year = getdate(run.pay_date).year - 1
	start, end = getdate(f"{year}-01-01"), getdate(f"{year}-12-31")
	std = (end - start).days + 1
	joined = getdate(employee.date_of_joining) if employee.date_of_joining else start
	worked = std if joined <= start else max((end - joined).days + 1, 0)
	unpaid = min(RUN_UNPAID[index % len(RUN_UNPAID)], worked)

	values, plain_days = {}, []
	for l in lines:
		if l.report_key == "Basic":
			values[l.code] = basic
		elif l.report_key == "Standard Days":
			values[l.code] = std
		elif l.unit != "VND" and not l.formula_display:
			plain_days.append(l.code)
		elif l.unit == "VND" and _has(l.label_en or "", "advance"):
			values[l.code] = RUN_ADVANCE[index % len(RUN_ADVANCE)]
	for code, value in zip(plain_days, (worked, unpaid)):
		values[code] = value
	for l in lines:  # code order: a formula uses the lines above it
		got = _run_formula(l.formula_display, values)
		if got and got[0] == l.code:
			values[l.code] = round(got[1]) if l.unit == "VND" else round(got[1], 2)
		if l.unit == "VND" and _has(l.label_en or "", "pit", "income tax"):
			# Usually 0 here: the PIT of the bonus is taken in the January payroll.
			bonus = next((values.get(x.code) for x in lines if x.report_key == "Gross"), 0) or 0
			values[l.code] = round(flt(bonus) * 0.1) if tier == "manager" else 0
	parts = ["làm đủ năm" if worked >= std else f"vào công ty {joined.strftime('%d/%m/%Y')}, làm {worked:g}/{std} ngày"]
	parts.append(f"nghỉ không lương {unpaid:g} ngày".replace(".", ",") if unpaid else "không nghỉ không lương")
	advance = RUN_ADVANCE[index % len(RUN_ADVANCE)]
	parts.append(f"tạm ứng {advance:,.0f}".replace(",", ".") if advance else "không tạm ứng")
	text = ", ".join(parts)
	return values, f"{SAMPLE_PREFIX} {text[:1].upper()}{text[1:]}"


def fill_run(ws, lines, employees, header, run, amount_header):
	"""Sample numbers in the first SAMPLE_ROWS rows of a Pay Run template (row 2 on)."""
	from openpyxl.styles import PatternFill

	col = {h: i for i, h in enumerate(header)}
	info = {
		e.name: e
		for e in frappe.get_all(
			"Employee",
			filters={"name": ("in", [e.name for e in employees[:SAMPLE_ROWS]] or [""])},
			fields=["name", "designation", "date_of_joining"],
		)
	}
	fill_yellow = PatternFill("solid", fgColor="FFF2CC")
	for index, row in enumerate(ws.iter_rows(min_row=2, max_row=1 + min(SAMPLE_ROWS, len(employees)))):
		emp = info.get(row[col["Employee"]].value)
		if not emp:
			continue
		values, note = run_sample_values(lines, emp, run, index)
		for line in lines:
			row[col[amount_header(line)]].value = values.get(line.code, 0)
		row[col["Note"]].value = note
		for cell in row:
			cell.fill = fill_yellow
