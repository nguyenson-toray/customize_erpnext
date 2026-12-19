# Copyright (c) 2026, IT Team - TIQN and contributors
# For license information, please see license.txt

"""Payslip CORRECT (signature) / HAS A QUESTION - API_CONTRACT.md §10.4 (1.14.0).

Plan: .claude/plans/payslip_employee_response.md (bản 3, 14/12/2026).

- The employee taps CORRECT -> signs -> `confirm_payslip`: the TIQN Payslip keeps the
  signature (private File), the time and a hash of the numbers.
- HAS A QUESTION -> the app opens the OA chat at once and calls `ask_payslip_question`
  in the background. ERP has no reply step: C&B and the employee agree in the chat, the
  employee then taps CORRECT again.
- Times come from the phone (`viewed_at` / `signed_at` / `asked_at`, taken when it
  happened) and the app re-sends from a local queue until the server answers, so a lag at
  the wrong moment loses nothing. Re-sending is harmless: `client_request_id` already
  handled -> the current state comes back, nothing is written twice. The server time
  is kept next to it (`*_received_on`).

Released app builds never call these endpoints: `get_payslip` without `defer_view`
behaves exactly as before, and the only change to older payloads is the added
`response` key (null while the feature is off).

Pay Run payslips (1.15.0, 16/12/2026 - Tet bonus): every endpoint takes `run` (the run
id) besides `period`; without `run` it is the monthly payslip of `period`, as before.
The texts name the run's title instead of "MM/YYYY"; the run may set its own answer
deadline (TIQN Payslip Run > Response Deadline, a date AND time).
"""

import base64
import binascii
import hashlib
import io
import json
import re

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	add_to_date,
	cint,
	flt,
	get_datetime,
	get_url,
	getdate,
	now_datetime,
	time_diff_in_seconds,
	today,
)

from customize_erpnext.api.employee_portal.auth import chat_payload
from customize_erpnext.api.employee_portal.core import (
	PortalError,
	ctx,
	feature_enabled,
	fmt_date,
	fmt_datetime,
	hit_rate_limit,
	portal_api,
)
from customize_erpnext.employee_portal import payslip_structure as pss
from customize_erpnext.employee_portal.documents import DOWNLOAD_METHOD, sign
from customize_erpnext.employee_portal.utils import (
	history_from_month,
	payslip_response_text,
	period_label,
	render_chat_message,
	setting_int,
	validate_period,
)

STATUS_CODE = {"Confirmed": "CONFIRMED", "Questioned": "QUESTIONED"}
ROW_FIELDS = [
	"name", "employee", "period", "pay_run", "period_from", "period_to", "pay_date", "published_on", "net_pay",
	"lines_json", "first_viewed_on", "response_status", "confirmed_on", "confirmation_hash",
	"employee_signature", "confirmation_statement", "questioned_on", "question_count", "response_request_ids",
]
SIGNATURE_MAX_BYTES = 300 * 1024
SIGNATURE_MIN_SIZE = (100, 50)
SIGNATURE_MAX_PIXELS = 4_000_000
SIGNATURE_MIN_INK = 30  # dark pixels: an empty box (or a single dot) is not a signature
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
REQUEST_IDS_KEPT = 30
CLIENT_TIME_AHEAD_MINUTES = 5  # phone clock slightly ahead of the server
CLIENT_TIME_MAX_AGE_DAYS = 30  # queued on a phone that stayed offline
QUESTION_REPEAT_SECONDS = 600  # a second tap within 10 minutes is the same question


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def numbers_hash(row):
	"""What the employee signed for: the numbers only. Labels may still be renamed after
	publishing (Apply Labels changes content_version) without losing the confirmation."""
	parts = [row.period, str(row.period_from), str(row.period_to), str(row.pay_date), str(int(round(flt(row.net_pay))))]
	parts += [f"{line.code}:{flt(line.amount, 2)}:{flt(line.quantity, 2)}" for line in pss.snapshot_of(row)]
	return hashlib.sha256("|".join(parts).encode()).hexdigest()[:32]


def run_of(row):
	"""The row's TIQN Payslip Run (title, deadline...), None for a monthly payslip."""
	if not row.get("pay_run"):
		return None
	return frappe.get_cached_value(
		pss.RUN_DT, row.pay_run, ["name", "title_vi", "title_en", "pay_date", "response_deadline", "note"], as_dict=True
	)


def subject(row):
	"""What the texts call the payslip: "MM/YYYY", or the Pay Run's title."""
	run = run_of(row)
	return run.title_vi if run else period_label(row.period)


def deadline_of(row):
	"""Settings > Response Days After Pay Date (0 = no limit) from the pay date: a date.
	A Pay Run with a Response Deadline: that moment (a datetime)."""
	run = run_of(row)
	if run and run.response_deadline:
		return get_datetime(run.response_deadline)
	days = setting_int("payslip_response_days", 0)
	base = row.pay_date or row.published_on
	if days <= 0 or not base:
		return None
	return getdate(add_days(getdate(base), days))


def _is_datetime(value):
	return hasattr(value, "hour")


def current_state(row):
	"""(status, deadline, open). A confirmation whose numbers no longer match is no
	confirmation (the payslip is withdrawn / published again in practice, which clears it)."""
	status = row.response_status or None
	if status == "Confirmed" and row.confirmation_hash != numbers_hash(row):
		status = None
	deadline = deadline_of(row)
	if not deadline:
		return status, deadline, True
	return status, deadline, (now_datetime() <= deadline) if _is_datetime(deadline) else getdate(today()) <= deadline


def list_response(row):
	"""`response` of get_payslip_periods.items[] / get_home.latest_payslip; None = off."""
	if not feature_enabled("payslip_response"):
		return None
	status, _deadline, is_open = current_state(row)
	needs_action = bool(row.first_viewed_on and not status and is_open)
	return {
		"status": STATUS_CODE.get(status),
		"can_confirm": bool(is_open and status != "Confirmed"),
		"needs_action": needs_action,
		"reminder": payslip_response_text("payslip_reminder_text", label=subject(row)) if needs_action else None,
	}


def question_chat(employee, row):
	"""The chat payload of the C&B button, with the question message of the payslip."""
	e = frappe.db.get_value("Employee", employee, ["employee_name", "custom_group"], as_dict=True) or {}
	chat = chat_payload(employee, e.get("employee_name"), e.get("custom_group"))
	if chat:
		chat["message"] = render_chat_message(
			payslip_response_text("payslip_question_message", label=subject(row)), employee, e.get("employee_name"), e.get("custom_group")
		)
	return chat


def signature_url(row, employee):
	if not row.employee_signature:
		return None
	file_name = frappe.db.get_value(
		"File",
		{"file_url": row.employee_signature, "attached_to_doctype": "TIQN Payslip", "attached_to_name": row.name},
		"name",
	)
	if not file_name:
		return None
	sig, _expires = sign(file_name, employee)
	return get_url(f"/api/method/{DOWNLOAD_METHOD}?sig={sig}")


def response_payload(row, employee, chat=None):
	status, deadline, is_open = current_state(row)
	confirmed = status == "Confirmed"
	chat = chat if chat is not None else question_chat(employee, row)
	label = subject(row)
	return {
		"period": row.period,
		# 1.15.0: the Pay Run id of a Tet bonus... payslip; null = the monthly payslip.
		"run": row.get("pay_run") or None,
		"published_on": fmt_datetime(row.published_on),
		"status": STATUS_CODE.get(status),
		# Top of the payslip until it is confirmed; then the app shows "Đã xác nhận lúc ...".
		"prompt": None if confirmed else payslip_response_text("payslip_response_prompt", label=label),
		"can_confirm": bool(is_open and not confirmed),
		"can_question": bool(is_open and chat),
		"needs_action": bool(row.first_viewed_on and not status and is_open),
		"deadline": fmt_date(deadline),
		# 1.15.0: the exact moment when the Pay Run sets one (e.g. 17:00), else null.
		"deadline_at": fmt_datetime(deadline) if _is_datetime(deadline) else None,
		"confirmation": {
			"statement": (row.confirmation_statement if confirmed and row.confirmation_statement else None)
			or payslip_response_text("payslip_confirmation_statement", label=label),
			"confirmed_on": fmt_datetime(row.confirmed_on) if confirmed else None,
			"signature_url": signature_url(row, employee) if confirmed else None,
		},
		"questioned_on": fmt_datetime(row.questioned_on),
		"chat": chat,
	}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def published_name(employee, period=None, run=None):
	"""Name of the employee's Published payslip: the monthly one of `period`, or the one
	of Pay Run `run` (1.15.0). None when there is none / outside History (Months)."""
	if run:
		filters = {"employee": employee, "pay_run": str(run).strip().upper(), "status": "Published"}
	else:
		try:
			period = validate_period(period)
		except frappe.ValidationError:
			raise PortalError("VALIDATION", _("Period must look like YYYY-MM."), field="period")
		filters = {"employee": employee, "period": period, "pay_run": ("is", "not set"), "status": "Published"}
	row = frappe.db.get_value("TIQN Payslip", filters, ["name", "period"], as_dict=True)
	start = history_from_month()
	if not row or (start and row.period < start):
		return None
	return row.name


def _row(period, lock=False, run=None):
	"""The caller's own Published payslip of `period` (or of Pay Run `run`), inside History (Months)."""
	c = ctx()
	name = published_name(c.employee, period, run)
	if not name:
		raise PortalError("NOT_FOUND", _("This payslip is not available."))
	if lock:  # two taps / a re-send racing the first request: one at a time
		frappe.db.sql("SELECT name FROM `tabTIQN Payslip` WHERE name = %s FOR UPDATE", name)
	return frappe.db.get_value("TIQN Payslip", name, ROW_FIELDS, as_dict=True)


def _same_version(row, published_on):
	"""The app sends the published_on of the payslip it showed: an older version (HR
	withdrew and published again meanwhile) must not be viewed / signed in its place."""
	if not published_on:
		return True
	try:
		return fmt_datetime(get_datetime(published_on)) == fmt_datetime(row.published_on)
	except Exception:
		return False


def _updated_error():
	return PortalError(
		"VALIDATION",
		_("This payslip has been updated. Please open it again."),
		field="published_on",
		details={"reason": "PAYSLIP_UPDATED"},
	)


def client_time(value, floor=None):
	"""The phone's time of the event when plausible, else the server time: not in the
	future (beyond a small clock drift), not older than a month of offline queue, not
	before the payslip was published."""
	now = now_datetime()
	try:
		moment = get_datetime(value) if value else None
	except Exception:
		moment = None
	if moment is None:
		return now
	if moment.tzinfo:
		from zoneinfo import ZoneInfo

		from frappe.utils import get_system_timezone

		moment = moment.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
	moment = moment.replace(microsecond=0)
	if moment > add_to_date(now, minutes=CLIENT_TIME_AHEAD_MINUTES) or moment < add_to_date(now, days=-CLIENT_TIME_MAX_AGE_DAYS):
		return now
	if floor and moment < get_datetime(floor):
		return now
	return moment


def _request_id(value):
	value = (value or "").strip()
	if not value:
		return None
	if not REQUEST_ID_RE.match(value):
		raise PortalError("VALIDATION", _("client_request_id is not valid."), field="client_request_id")
	return value


def _request_ids(row):
	try:
		ids = json.loads(row.response_request_ids or "[]")
		return ids if isinstance(ids, list) else []
	except ValueError:
		return []


def _with_request_id(row, request_id):
	ids = _request_ids(row)
	if request_id:
		ids = (ids + [request_id])[-REQUEST_IDS_KEPT:]
	return json.dumps(ids)


def _ensure_open(row):
	_status, deadline, is_open = current_state(row)
	if not is_open:
		raise PortalError(
			"VALIDATION",
			_("The time to answer this payslip ended on {0}.").format(
				deadline.strftime("%H:%M %d/%m/%Y" if _is_datetime(deadline) else "%d/%m/%Y")
			),
			details={"reason": "RESPONSE_CLOSED"},
		)


def _comment(name, text):
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "TIQN Payslip",
			"reference_name": name,
			"content": text,
		}
	).insert(ignore_permissions=True)


def signature_png(data_url):
	"""PNG bytes of a drawn signature, or VALIDATION (field `signature`)."""

	def refuse(message):
		return PortalError("VALIDATION", message, field="signature")

	prefix = "data:image/png;base64,"
	if not isinstance(data_url, str) or not data_url.startswith(prefix):
		raise refuse(_("Please sign in the box."))
	try:
		raw = base64.b64decode(data_url[len(prefix):], validate=True)
	except (binascii.Error, ValueError):
		raise refuse(_("The signature could not be read. Please sign again."))
	if len(raw) > SIGNATURE_MAX_BYTES:
		raise refuse(_("The signature image is too large."))
	from PIL import Image

	try:
		image = Image.open(io.BytesIO(raw))
		if image.format != "PNG":
			raise ValueError
		width, height = image.size
		if width * height > SIGNATURE_MAX_PIXELS:
			raise refuse(_("The signature image is too large."))
		image.load()
	except PortalError:
		raise
	except Exception:
		raise refuse(_("The signature could not be read. Please sign again."))
	if width < SIGNATURE_MIN_SIZE[0] or height < SIGNATURE_MIN_SIZE[1]:
		raise refuse(_("The signature box is too small. Please sign again."))
	ink = sum(1 for r, g, b, a in image.convert("RGBA").getdata() if a > 32 and r + g + b < 600)
	if ink < SIGNATURE_MIN_INK:
		raise refuse(_("Please sign in the box."))
	return raw


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@portal_api(methods=("POST",), feature="payslip")
def mark_payslip_viewed(period=None, published_on=None, viewed_at=None, client_request_id=None, run=None):
	"""The app showed the payslip (sent after it rendered, re-sent until answered). The
	earliest time wins, so a late re-send never moves it. Works without
	payslip_response: it only replaces the mark get_payslip makes without `defer_view`."""
	row = _row(period, run=run)
	if not _same_version(row, published_on):
		return {"recorded": False, "reason": "PAYSLIP_UPDATED", "first_viewed_on": fmt_datetime(row.first_viewed_on)}
	moment = client_time(viewed_at, row.published_on)
	frappe.db.sql(
		"""UPDATE `tabTIQN Payslip` SET first_viewed_on = %(t)s, first_viewed_received_on = %(now)s
		WHERE name = %(name)s AND (first_viewed_on IS NULL OR first_viewed_on > %(t)s)""",
		{"t": moment, "now": now_datetime(), "name": row.name},
	)
	return {
		"recorded": True,
		"reason": None,
		"first_viewed_on": fmt_datetime(frappe.db.get_value("TIQN Payslip", row.name, "first_viewed_on")),
	}


@portal_api(methods=("GET",), feature="payslip_response")
def get_payslip_response(period=None, run=None):
	return response_payload(_row(period, run=run), ctx().employee)


@portal_api(methods=("POST",), feature="payslip_response")
def confirm_payslip(period=None, published_on=None, agreed=None, signature=None, signed_at=None, client_request_id=None, run=None):
	"""CORRECT: the signature + the time. Not `write=True`: a READ_ONLY account (left the
	company, still allowed to read) confirms too."""
	c = ctx()
	request_id = _request_id(client_request_id)
	row = _row(period, lock=True, run=run)
	if request_id and request_id in _request_ids(row):
		return response_payload(row, c.employee)  # a re-send of what is already saved
	if not _same_version(row, published_on):
		raise _updated_error()
	hit_rate_limit(f"payslip_response:{c.account}", 30, 3600)
	if not cint(agreed) and str(agreed).lower() != "true":
		raise PortalError("VALIDATION", _("Please tick the confirmation."), field="agreed")
	status, _deadline, _open = current_state(row)
	if status == "Confirmed":
		return response_payload(row, c.employee)
	_ensure_open(row)
	png = signature_png(signature)

	moment = client_time(signed_at, row.published_on)
	f = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"payslip-signature-{row.employee}-{row.pay_run or row.period}-{frappe.generate_hash(length=8)}.png",
			"attached_to_doctype": "TIQN Payslip",
			"attached_to_name": row.name,
			"attached_to_field": "employee_signature",
			"is_private": 1,
			"content": png,
		}
	)
	f.insert(ignore_permissions=True)  # a rollback of this request removes it from disk too
	statement = payslip_response_text("payslip_confirmation_statement", label=subject(row))
	values = {
		"response_status": "Confirmed",
		"confirmed_on": moment,
		"confirmed_received_on": now_datetime(),
		"confirmed_net_pay": row.net_pay,
		"confirmed_by_account": c.account,
		"confirmation_statement": statement,
		"confirmation_hash": numbers_hash(row),
		"employee_signature": f.file_url,
		"response_request_ids": _with_request_id(row, request_id),
	}
	frappe.db.set_value("TIQN Payslip", row.name, values, update_modified=False)
	_drop_old_signatures(row.name, f.name)
	_comment(
		row.name,
		_("Employee confirmed the payslip in the Mini App (signed {0}).", lang="en").format(fmt_datetime(moment)),
	)
	row.update(values)
	return response_payload(row, c.employee)


def _drop_old_signatures(payslip, keep):
	"""Only the last signature is kept (user 14/12/2026): earlier signature Files of the payslip
	(confirmed, then a question, then confirmed again) are deleted - from disk after the commit."""
	for name in frappe.get_all(
		"File",
		{"attached_to_doctype": "TIQN Payslip", "attached_to_name": payslip,
			"attached_to_field": "employee_signature", "name": ["!=", keep]},
		pluck="name",
	):
		frappe.delete_doc("File", name, ignore_permissions=True, force=True)


@portal_api(methods=("POST",), feature="payslip_response")
def ask_payslip_question(period=None, published_on=None, asked_at=None, client_request_id=None, run=None):
	"""HAS A QUESTION: the app has already opened the chat (it does not wait for this)."""
	c = ctx()
	request_id = _request_id(client_request_id)
	row = _row(period, lock=True, run=run)
	chat = question_chat(c.employee, row)
	if request_id and request_id in _request_ids(row):
		return response_payload(row, c.employee, chat)
	if not _same_version(row, published_on):
		raise _updated_error()
	hit_rate_limit(f"payslip_response:{c.account}", 30, 3600)
	_ensure_open(row)
	moment = client_time(asked_at, row.published_on)
	repeat = (
		row.response_status == "Questioned"
		and row.questioned_on
		and abs(time_diff_in_seconds(moment, row.questioned_on)) < QUESTION_REPEAT_SECONDS
	)
	values = {"response_request_ids": _with_request_id(row, request_id)}
	if not repeat:
		values.update(
			{"response_status": "Questioned", "questioned_on": moment, "question_count": cint(row.question_count) + 1}
		)
	frappe.db.set_value("TIQN Payslip", row.name, values, update_modified=False)
	if not repeat:
		_comment(
			row.name,
			_("Employee has a question about the payslip (Mini App, {0}): talk in the OA chat; the employee taps CORRECT again when it is settled.", lang="en").format(
				fmt_datetime(moment)
			),
		)
	row.update(values)
	return response_payload(row, c.employee, chat)
