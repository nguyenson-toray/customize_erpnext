"""Zalo Role Map identity (17/11/2026): name / phone from Zalo, employee matched from the
phone, blocking from Vehicle Management Settings, legal pages - and that the Mini App in
the field keeps working (old keys / old behaviour unchanged).

Run (after bench migrate):
    cd ~/frappe-bench/sites && ../env/bin/python -c "
    import frappe; frappe.init('erp.tiqn.local'); frappe.connect(); frappe.set_user('Administrator')
    exec(open('../apps/customize_erpnext/customize_erpnext/vehicle_management/test_zalo_role_map_identity.py').read())"

🔴 NOTHING here may commit: frappe.db.commit is a no-op for the run, teardown is a rollback.
Rows created here use zalo ids "unit-<run>-..." and are rolled back with everything else.
"""

import uuid
from types import SimpleNamespace
from unittest import mock

import frappe
from frappe.utils import add_to_date, now_datetime

import customize_erpnext.api.vehicle_management as vm
from customize_erpnext.employee_portal import legal_page
from customize_erpnext.employee_portal.utils import find_employees_by_phone, phone_key
from customize_erpnext.utils import zalo_graph
from customize_erpnext.vehicle_management import zalo_identity as zi

ok = fail = 0
RUN = uuid.uuid4().hex[:6]
_REAL_COMMIT = frappe.db.commit
frappe.db.commit = lambda *a, **k: None
_enqueued = []
_real_enqueue = frappe.enqueue
frappe.enqueue = lambda method, **kw: _enqueued.append((method, kw))
_real_secret = frappe.conf.get(zi.SECRET_CONF)


def check(label, got, want):
	global ok, fail
	if got == want:
		ok += 1
		print(f"  ok   {label}")
	else:
		fail += 1
		print(f"  FAIL {label}: got {got!r}, want {want!r}")


def throws(label, fn, *args, **kwargs):
	global ok, fail
	try:
		fn(*args, **kwargs)
	except Exception as e:  # noqa: BLE001
		ok += 1
		print(f"  ok   {label} (refused: {str(e)[:70]})")
		return
	fail += 1
	print(f"  FAIL {label}: expected a refusal, got none")


def settings(**values):
	for k, v in values.items():
		frappe.db.set_single_value(zi.SETTINGS, k, v)
	frappe.clear_document_cache(zi.SETTINGS, zi.SETTINGS)


def zid(tag):
	return f"unit-{RUN}-{tag}"


def new_row(tag, **fields):
	doc = frappe.get_doc({"doctype": zi.ROLE_MAP, "zalo_user_id": zid(tag), "role": "requester", **fields})
	return doc.insert(ignore_permissions=True)


def row(tag, *fields):
	return frappe.db.get_value(zi.ROLE_MAP, zid(tag), list(fields) or ["*"], as_dict=True)


def unique_employee(status, skip=()):
	for r in frappe.db.sql(
		"""SELECT name, cell_number FROM tabEmployee WHERE TRIM(status) = %s AND IFNULL(cell_number, '') != ''
		ORDER BY date_of_joining DESC LIMIT 300""",
		status,
		as_dict=True,
	):
		m = find_employees_by_phone(r.cell_number)
		if r.name not in skip and m and m[0].name == r.name and m[0].matched_field == "cell_number":
			return r
	raise Exception(f"no {status} employee with a unique cell_number")


def plus(phone):
	return f"+84-{phone_key(phone)}"


try:
	print("\n=== fixtures ===")
	settings(block_inactive_employees=0, block_unmatched=0, reviewer_phones="0831111111\n0768068594\n0768068930")
	ACTIVE = unique_employee("Active")
	ACTIVE_Z = unique_employee("Active", skip=(ACTIVE.name,))
	LEFT = unique_employee("Left")
	ZALO_ONLY = f"0399{str(uuid.uuid4().int)[:6]}"
	check("fake Zalo phone is nobody's", find_employees_by_phone(ZALO_ONLY), [])
	frappe.db.set_value("Employee", ACTIVE_Z.name, "custom_cell_phone_zalo", ZALO_ONLY, update_modified=False)
	VEHICLE = frappe.db.get_value("TIQN Vehicle", {}, "name")
	print(f"  using ACTIVE={ACTIVE.name} ACTIVE_Z={ACTIVE_Z.name} LEFT={LEFT.name} vehicle={VEHICLE}")

	print("\n=== form / REST: phone -> employee ===")
	new_row("a", phone="0" + phone_key(ACTIVE.cell_number))
	r = row("a")
	check("phone stored as +84-", r.phone, plus(ACTIVE.cell_number))
	check("phone_source Manual", r.phone_source, "Manual")
	check("employee matched by cell_number", (r.employee, r.employee_source), (ACTIVE.name, "Phone"))
	check("full_name from employee", r.full_name, frappe.db.get_value("Employee", ACTIVE.name, "employee_name"))
	check("employee_status / access", (r.employee_status, r.access), ("Active", "Allowed"))

	new_row("z", phone=ZALO_ONLY)
	check("matched by custom_cell_phone_zalo", row("z", "employee").employee, ACTIVE_Z.name)

	frappe.db.set_value("Employee", ACTIVE_Z.name, "custom_cell_phone_zalo", ACTIVE.cell_number, update_modified=False)
	new_row("prio", phone=ACTIVE.cell_number)
	check("cell_number wins over another employee's Zalo phone", row("prio", "employee").employee, ACTIVE.name)
	frappe.db.set_value("Employee", ACTIVE_Z.name, "custom_cell_phone_zalo", ZALO_ONLY, update_modified=False)

	doc = frappe.get_doc(zi.ROLE_MAP, zid("a"))
	doc.employee = LEFT.name
	doc.save(ignore_permissions=True)
	check("employee picked by hand -> Manual", row("a", "employee_source").employee_source, "Manual")
	check("status of the hand-picked employee", row("a", "employee_status").employee_status, "Left")
	doc.reload()
	doc.phone = ZALO_ONLY
	doc.save(ignore_permissions=True)
	check("Manual employee survives a phone change", row("a", "employee").employee, LEFT.name)
	doc.reload()
	doc.employee = None
	doc.save(ignore_permissions=True)
	check("employee cleared -> matched from phone again", (row("a", "employee").employee, row("a", "employee_source").employee_source), (ACTIVE_Z.name, "Phone"))
	doc.reload()
	doc.phone = "0399000001"
	doc.save(ignore_permissions=True)
	r = row("a")
	check("phone of nobody -> no employee, Not Matched", (r.employee, r.employee_status), (None, "Not Matched"))
	check("auto-matched full_name goes with the match", r.full_name, None)
	throws("invalid phone refused", new_row, "bad", phone="123")
	new_row("nophone")
	check("no phone -> No Phone", row("nophone", "employee_status").employee_status, "No Phone")
	new_row("legacy")
	frappe.db.set_value(zi.ROLE_MAP, zid("legacy"), {"employee": LEFT.name, "employee_source": None, "phone": plus(ACTIVE.cell_number)})
	zi.apply_changes(zi.refresh_rows([zid("legacy")], rematch=True))
	check("employee set before employee_source existed is kept", (row("legacy", "employee").employee, row("legacy", "employee_source").employee_source), (LEFT.name, "Manual"))

	print("\n=== blocking ===")
	new_row("left", phone="0399000002")
	frappe.db.set_value(zi.ROLE_MAP, zid("left"), {"employee": LEFT.name, "employee_source": "Manual"})
	new_row("disp", role="dispatcher")
	frappe.db.set_value(zi.ROLE_MAP, zid("disp"), {"employee": LEFT.name, "employee_source": "Manual"})
	new_row("drv", role="driver", vehicle=VEHICLE)
	frappe.db.set_value(zi.ROLE_MAP, zid("drv"), {"employee": LEFT.name, "employee_source": "Manual"})
	new_row("rev", phone="0831111111")
	frappe.db.set_value(zi.ROLE_MAP, zid("rev"), {"employee": LEFT.name, "employee_source": "Manual"})
	new_row("act", phone=ACTIVE.cell_number)
	new_row("none")

	check("both flags off -> Left employee still signs in", vm.get_user_by_zalo_id(zid("left"))["role"], "requester")
	settings(block_inactive_employees=1)
	check("Left requester -> null", vm.get_user_by_zalo_id(zid("left")), None)
	check("Left dispatcher -> null (no exemption)", vm.get_user_by_zalo_id(zid("disp")), None)
	check("driver with a Left employee -> allowed", vm.get_user_by_zalo_id(zid("drv"))["role"], "driver")
	check("reviewer phone -> allowed", vm.get_user_by_zalo_id(zid("rev"))["role"], "requester")
	check("Active employee -> allowed", vm.get_user_by_zalo_id(zid("act"))["employee"], ACTIVE.name)
	check("unmatched -> allowed while block_unmatched is off", vm.get_user_by_zalo_id(zid("none"))["role"], "requester")
	check("set_single_value alone leaves the column (no on_update)", row("left", "access").access, "Allowed")
	frappe.get_doc(zi.SETTINGS).save(ignore_permissions=True)
	check("Settings.save -> access column follows", row("left", "access").access, "Blocked")
	frappe.db.set_value("Employee", LEFT.name, "status", "Active", update_modified=False)
	check("decided live: rejoined employee is let in at once", vm.get_user_by_zalo_id(zid("left"))["role"], "requester")
	frappe.db.set_value("Employee", LEFT.name, "status", "Left", update_modified=False)
	throws("create_request refused for a blocked user", vm.create_request, "X", str(add_to_date(now_datetime(), hours=2)), "A", "B", zalo_user_id=zid("left"))
	throws("get_my_requests refused for a blocked user", vm.get_my_requests, zid("left"))
	check("get_my_requests still works for others", vm.get_my_requests(zid("act")), [])
	settings(block_unmatched=1)
	check("block_unmatched -> unmatched gets null", vm.get_user_by_zalo_id(zid("none")), None)
	new_row("rev2", phone="0768068594")
	check("block_unmatched -> unmatched reviewer still allowed", vm.get_user_by_zalo_id(zid("rev2"))["role"], "requester")
	frappe.db.set_value(zi.ROLE_MAP, zid("act"), "disabled", 1)
	check("disabled still -> null (old behaviour)", vm.get_user_by_zalo_id(zid("act")), None)
	frappe.db.set_value(zi.ROLE_MAP, zid("act"), "disabled", 0)
	settings(block_inactive_employees=0, block_unmatched=0)

	print("\n=== get_user_by_zalo_id: old keys kept, new keys added, login queued ===")
	_enqueued.clear()
	frappe.cache.delete_value(f"vehicle_zalo_login_touch:{zid('act')}")
	u = vm.get_user_by_zalo_id(zid("act"))
	old_keys = {"zalo_user_id", "id_by_oa", "display_name", "phone", "role", "employee_id"}
	check("every old requester key is there", old_keys <= set(u), True)
	check("employee_id untouched (not filled from the match)", u["employee_id"], None)
	check("new keys", {k: u[k] for k in ("employee", "employee_status")}, {"employee": ACTIVE.name, "employee_status": "Active"})
	check("last_login queued once", [m for m, _ in _enqueued], ["customize_erpnext.vehicle_management.zalo_identity.touch_login"])
	vm.get_user_by_zalo_id(zid("act"))
	check("not queued again inside 10 minutes", len(_enqueued), 1)
	zi.touch_login(zid("act"))
	r = row("act")
	check("touch_login sets first + last login", bool(r.first_login and r.last_login), True)
	u = vm.get_user_by_zalo_id(zid("drv"))
	check("driver keys still there", {"is_leader", "vehicle", "vehicle_name", "license_plate"} <= set(u), True)
	check("unknown id -> None", vm.get_user_by_zalo_id(zid("nobody")), None)

	print("\n=== decode_phone_token (app in the field) ===")
	import requests as _rq

	class _Resp:
		def __init__(self, p):
			self._p = p

		def json(self):
			return self._p

	graph = {"id": zid("dec"), "name": "Zalo Tên", "picture": {"data": {"url": "https://s.zalo/a.jpg"}}}

	def _fake_get(url, headers=None, timeout=None, params=None, **kw):
		if url == zalo_graph.ZALO_ME_URL:
			return _Resp(graph)
		return _Resp({"error": 0, "message": "Success", "data": {"number": "84" + phone_key(ACTIVE.cell_number)}})

	frappe.conf[zi.SECRET_CONF] = "test-secret"
	_real_get = _rq.get
	_rq.get = _fake_get
	try:
		new_row("dec")
		out = vm.decode_phone_token("tok", "acc", zid("dec"))
		check("response keys unchanged", sorted(out), ["phone", "phone_local", "raw", "saved_to"])
		r = row("dec")
		check("phone stored, source Zalo", (r.phone, r.phone_source), (plus(ACTIVE.cell_number), "Zalo"))
		check("employee matched from the Zalo phone", (r.employee, r.employee_source), (ACTIVE.name, "Phone"))
		check("Zalo name + avatar stored", (r.zalo_name, r.zalo_avatar), ("Zalo Tên", "https://s.zalo/a.jpg"))
		check("empty display_name filled from Zalo", r.display_name, "Zalo Tên")
		graph["name"] = "Tên Mới"
		vm.decode_phone_token("tok", "acc", zid("dec"))
		check("display_name not overwritten once set", row("dec", "display_name").display_name, "Zalo Tên")
		check("zalo_name follows Zalo", row("dec", "zalo_name").zalo_name, "Tên Mới")
		graph["id"] = "someone-else"
		graph["name"] = "Kẻ Khác"
		vm.decode_phone_token("tok", "acc", zid("dec"))
		check("token of another Zalo user -> name not written", row("dec", "zalo_name").zalo_name, "Tên Mới")
		check("...but the phone still is", row("dec", "phone_source").phone_source, "Zalo")
		graph.clear()
		graph.update({"error": -501, "message": "broken"})
		out = vm.decode_phone_token("tok", "acc", zid("dec"))
		check("Graph failure never fails the phone decode", out["saved_to"], zid("dec"))
		out = vm.decode_phone_token("tok", "acc")
		check("without zalo_user_id: nothing saved (as before)", out["saved_to"], None)
	finally:
		_rq.get = _real_get

	print("\n=== sync_zalo_profile (next Mini App) ===")
	info = {"id": zid("sync"), "name": "Người Mới", "picture": "https://s.zalo/b.jpg"}
	with mock.patch.object(zalo_graph, "get_user_info", lambda *a, **k: dict(info)), mock.patch.object(
		zalo_graph, "get_phone", lambda *a, **k: "84" + phone_key(LEFT.cell_number)
	):
		out = vm.sync_zalo_profile("acc", None, zid("sync"))
		check("creates a requester row", (out["role"], out["blocked"]), ("requester", False))
		r = row("sync")
		check("display_name / zalo_name / avatar from Zalo", (r.display_name, r.zalo_name, r.zalo_avatar), ("Người Mới", "Người Mới", "https://s.zalo/b.jpg"))
		check("first + last login", bool(r.first_login and r.last_login), True)
		check("no phone yet -> No Phone", out["employee_status"], "No Phone")
		throws("zalo_user_id that is not the token's -> refused", vm.sync_zalo_profile, "acc", None, zid("other"))
		out = vm.sync_zalo_profile("acc", "ptok", zid("sync"))
		check("phone_token -> phone + employee", (row("sync", "phone_source").phone_source, out["employee"]), ("Zalo", LEFT.name))
		settings(block_inactive_employees=1)
		out = vm.sync_zalo_profile("acc", None, zid("sync"))
		check("blocked -> blocked/reason/message", (out["blocked"], out["reason"], bool(out["message"])), (True, "EMPLOYEE_NOT_ACTIVE", True))
		check("blocked -> no role leaked", "role" in out, False)
		frappe.db.set_value(zi.ROLE_MAP, zid("sync"), "disabled", 1)
		check("disabled -> null", vm.sync_zalo_profile("acc", None, zid("sync")), None)
		settings(block_inactive_employees=0)
	throws("sync_zalo_profile without zalo_user_id -> refused", vm.sync_zalo_profile, "acc")
	check("sync_zalo_profile is POST only", frappe.allowed_http_methods_for_whitelisted_func.get(vm.sync_zalo_profile), ["POST"])
	frappe.conf[zi.SECRET_CONF] = _real_secret

	print("\n=== rate limit: per Zalo account, never per IP ===")
	_had_request = hasattr(frappe.local, "request")
	_old_request = getattr(frappe.local, "request", None)
	frappe.local.request = SimpleNamespace(method="POST")
	_rl_keys = [frappe.cache.make_key(f"rl:vehicle:t_rl:zalo:{u}:3600") for u in ("rl-a", "rl-b")]
	try:
		for _ in range(vm.RATE_ZALO_PER_USER):
			vm._rate_limit_zalo("t_rl", "rl-a")
		throws("call over RATE_ZALO_PER_USER for one account -> 429", vm._rate_limit_zalo, "t_rl", "rl-a")
		vm._rate_limit_zalo("t_rl", "rl-b")
		check("another account (same IP) is not affected", int(frappe.cache.get(_rl_keys[1])), 1)
		check("counter has a TTL (window resets)", 0 < frappe.cache.ttl(_rl_keys[1]) <= 3600, True)
		# Key that lost its TTL (the old GET/SETEX/INCR race): the next call must give it one back.
		frappe.cache.persist(_rl_keys[1])
		vm._rate_limit_zalo("t_rl", "rl-b")
		check("counter without TTL gets one back (no permanent lock-out)", 0 < frappe.cache.ttl(_rl_keys[1]) <= 3600, True)
		for _ in range(vm.RATE_ZALO_PER_USER + 5):
			vm._rate_limit_zalo("t_rl", None)
		check("no zalo_user_id -> not counted (no IP fallback)", True, True)
		import inspect
		check("limiter never reads the IP", "request_ip" in inspect.getsource(vm._rate_limit_zalo), False)
	finally:
		for k in _rl_keys:
			frappe.cache.delete(k)
		if _had_request:
			frappe.local.request = _old_request
		else:
			del frappe.local.request

	print("\n=== create_request fills the employee only where the client sent nothing ===")
	when = str(add_to_date(now_datetime(), hours=3))
	req = vm.create_request("", when, "A", "B", zalo_user_id=zid("act"))
	check("employee code + name filled", (req["employee_id_display"], req["employee_name"]), (ACTIVE.name, frappe.db.get_value("Employee", ACTIVE.name, "employee_name")))
	req = vm.create_request("Typed Name", when, "A", "B", employee_id_display="TIQN-9999", zalo_user_id=zid("act"))
	check("client values never replaced", (req["employee_id_display"], req["employee_name"]), ("TIQN-9999", "Typed Name"))

	print("\n=== Match Employees (list button) ===")
	frappe.db.set_value(zi.ROLE_MAP, zid("prio"), {"employee": None, "employee_source": None})
	res = zi.rematch_employees(dry_run=1)
	check("dry run lists the change", zid("prio") in [x["name"] for x in res["rows"]], True)
	check("dry run writes nothing", row("prio", "employee").employee, None)
	zi.rematch_employees(dry_run=0)
	check("apply writes", row("prio", "employee").employee, ACTIVE.name)

	print("\n=== Employee hook ===")
	frappe.db.set_value("Employee", LEFT.name, "status", "Active", update_modified=False)
	zi.on_employee_update(SimpleNamespace(name=LEFT.name, has_value_changed=lambda f: f == "status"))
	check("status change reaches the Role Map column", row("left", "employee_status").employee_status, "Active")
	zi.on_employee_update(SimpleNamespace(name=LEFT.name, has_value_changed=lambda f: 1 / 0))
	check("hook never raises", True, True)
	frappe.db.set_value("Employee", LEFT.name, "status", "Left", update_modified=False)

	print("\n=== avatar_url: employee photo, like the portal ===")
	_photo = frappe.db.get_value("Employee", {"image": ["like", "/files/employee_photos/%"]}, "image")
	_old_image = frappe.db.get_value("Employee", ACTIVE.name, "image")
	frappe.db.set_value("Employee", ACTIVE.name, "image", _photo, update_modified=False)
	p = vm.get_user_by_zalo_id(zid("act"))
	check("matched employee with a public photo -> absolute URL with ?v=",
	      bool(p["avatar_url"] and p["avatar_url"].startswith("http") and "?v=" in p["avatar_url"]), True)
	check("initials from the employee name", p["initials"], vm.initials(frappe.db.get_value("Employee", ACTIVE.name, "employee_name")))
	frappe.db.set_value("Employee", ACTIVE.name, "image", "/private/files/x.jpg", update_modified=False)
	check("private photo -> null (needs a session the app lacks)", vm.get_user_by_zalo_id(zid("act"))["avatar_url"], None)
	frappe.db.set_value("Employee", ACTIVE.name, "image", "/files/employee_photos/does-not-exist.jpg", update_modified=False)
	check("file missing on disk -> null", vm.get_user_by_zalo_id(zid("act"))["avatar_url"], None)
	frappe.db.set_value("Employee", ACTIVE.name, "image", _old_image, update_modified=False)
	new_row("noemp", display_name="Khách Ngoài")
	p = vm.get_user_by_zalo_id(zid("noemp"))
	check("no employee -> avatar_url null, initials from display_name", (p["avatar_url"], p["initials"]), (None, vm.initials("Khách Ngoài")))

	print("\n=== Zalo reviewer phones -> sample employee, never a real one ===")
	settings(reviewer_phones="0831111111")
	rv = new_row("rvw", phone="0831111111")
	check("reviewer row stores no employee", (row("rvw", "employee").employee, row("rvw", "employee_status").employee_status), (None, "Demo"))
	p = vm.get_user_by_zalo_id(zid("rvw"))
	check("payload = sample employee", (p["employee"], p["employee_name"], p["employee_status"], p["avatar_url"]),
	      (zi.DEMO_EMPLOYEE_ID, zi.DEMO_EMPLOYEE_NAME, "Active", None))
	check("initials of the sample employee", p["initials"], vm.initials(zi.DEMO_EMPLOYEE_NAME))
	req = vm.create_request("", str(add_to_date(now_datetime(), hours=3)), "A", "B", zalo_user_id=zid("rvw"))
	check("create_request fills the sample employee", (req["employee_id_display"], req["employee_name"]), (zi.DEMO_EMPLOYEE_ID, zi.DEMO_EMPLOYEE_NAME))
	# Number already matched to a real employee, THEN made a reviewer phone -> the match goes.
	m = new_row("rvwm", phone=ACTIVE.cell_number)
	check("matched first", row("rvwm", "employee").employee, ACTIVE.name)
	settings(reviewer_phones="0831111111\n" + ACTIVE.cell_number)
	zi.apply_changes(zi.refresh_rows([zid("rvwm")], rematch=False))
	check("made a reviewer phone later -> real employee dropped", (row("rvwm", "employee").employee, row("rvwm", "employee_status").employee_status), (None, "Demo"))
	check("never auto-matched again", vm.get_user_by_zalo_id(zid("rvwm"))["employee"], zi.DEMO_EMPLOYEE_ID)
	frappe.db.set_value(zi.ROLE_MAP, zid("rvwm"), {"employee": ACTIVE.name, "employee_source": "Manual"})
	check("a manager's hand-pick still wins", vm.get_user_by_zalo_id(zid("rvwm"))["employee"], ACTIVE.name)
	settings(reviewer_phones="0831111111\n0768068594\n0768068930")

	print("\n=== Allow Requests Without an Employee: data only ===")
	when = str(add_to_date(now_datetime(), hours=3))
	new_row("noreq", display_name="Chưa Gán")
	p = vm.get_user_by_zalo_id(zid("noreq"))
	check("default on -> payload flag true, employee null", (p["allow_unmatched_requests"], p["employee"]), (True, None))
	check("get_config carries the flag", vm.get_config()["allow_unmatched_requests"], True)
	settings(allow_unmatched_requests=0)
	check("off -> payload flag false", vm.get_user_by_zalo_id(zid("noreq"))["allow_unmatched_requests"], False)
	check("off -> get_config false", vm.get_config()["allow_unmatched_requests"], False)
	check("off -> server still accepts the request (Mini App decides)", bool(vm.create_request("Chưa Gán", when, "A", "B", zalo_user_id=zid("noreq"))["name"]), True)
	check("off -> reviewer still has an employee (sample) to keep the button", vm.get_user_by_zalo_id(zid("rvw"))["employee"], zi.DEMO_EMPLOYEE_ID)
	settings(allow_unmatched_requests=1)

	print("\n=== Primary Dispatcher (one chat target) ===")
	d1 = new_row("pd1", role="dispatcher", id_by_oa="4295057266797901201", display_name="Điều hành 1")
	d2 = new_row("pd2", role="dispatcher", id_by_oa="4295057266797901202", display_name="Điều hành 2")
	d1.is_primary_dispatcher = 1
	d1.save(ignore_permissions=True)
	check("primary wins over a newer dispatcher", vm.get_dispatcher(), ("4295057266797901201", "Điều hành 1"))
	d2.reload()
	d2.is_primary_dispatcher = 1
	d2.save(ignore_permissions=True)
	check("ticking another unticks the old one", row("pd1", "is_primary_dispatcher").is_primary_dispatcher, 0)
	check("...and the new one answers", vm.get_dispatcher_zalo_id(), "4295057266797901202")
	frappe.db.set_value(zi.ROLE_MAP, zid("pd2"), "disabled", 1)
	check("disabled primary -> falls back to another dispatcher", vm.get_dispatcher_zalo_id() != "4295057266797901202", True)
	frappe.db.set_value(zi.ROLE_MAP, zid("pd2"), {"disabled": 0, "employee": LEFT.name, "employee_source": "Manual"})
	settings(block_inactive_employees=1)
	check("blocked primary (employee Left) -> falls back", vm.get_dispatcher_zalo_id() != "4295057266797901202", True)
	settings(block_inactive_employees=0)
	check("unblocked -> primary again", vm.get_dispatcher_zalo_id(), "4295057266797901202")
	payload = vm.get_user_by_zalo_id(zid("act"))
	check("user payload carries dispatcher_zalo_id / dispatcher_name", (payload["dispatcher_zalo_id"], payload["dispatcher_name"]), ("4295057266797901202", "Điều hành 2"))
	r = new_row("pd3", role="dispatcher")
	r.is_primary_dispatcher = 1
	r.role = "requester"
	r.save(ignore_permissions=True)
	check("primary flag only on a dispatcher", row("pd3", "is_primary_dispatcher").is_primary_dispatcher, 0)

	print("\n=== Settings ===")
	s = frappe.get_doc(zi.SETTINGS)
	s.reviewer_phones = "+84 831 111 111, 0768068594\n0831111111"
	s.validate()
	check("reviewer phones normalised + deduplicated", s.reviewer_phones, "0831111111\n0768068594")
	s.reviewer_phones = "12345"
	throws("invalid reviewer phone refused", s.validate)

	print("\n=== Legal ===")
	settings(privacy_policy="<p>Chính sách</p><script>alert(1)</script>", legal_version="2026-11-17")
	ctx = frappe._dict()
	legal_page.build_context(ctx, "privacy_policy", "Privacy Policy", zi.SETTINGS)
	check("vehicle policy content", "Chính sách" in ctx.content, True)
	check("script stripped", "<script" in ctx.content, False)
	ctx2 = frappe._dict()
	legal_page.build_context(ctx2, "privacy_policy", "Privacy Policy")
	check("portal page still reads Employee Portal Settings", ctx2.content, frappe.utils.html_utils.sanitize_html(frappe.db.get_single_value("Employee Portal Settings", "privacy_policy") or ""))
	cfg = vm.get_config()
	check("get_config legal urls", (cfg["legal"]["privacy_policy_url"].endswith("/vehicle-policy"), cfg["legal"]["terms_url"].endswith("/vehicle-terms")), (True, True))
	check("get_config legal version", cfg["legal"]["version"], "2026-11-17")

finally:
	frappe.conf[zi.SECRET_CONF] = _real_secret
	frappe.enqueue = _real_enqueue
	frappe.db.commit = _REAL_COMMIT
	frappe.db.rollback()
	frappe.clear_document_cache(zi.SETTINGS, zi.SETTINGS)
	for tag in ("act", "left"):
		frappe.cache.delete_value(f"vehicle_zalo_login_touch:{zid(tag)}")

leaked = frappe.db.count(zi.ROLE_MAP, {"zalo_user_id": ["like", f"unit-{RUN}-%"]})
check("rollback verified: no unit rows left", leaked, 0)
print(f"\n{'=' * 46}\n{ok} passed, {fail} failed  (transaction rolled back)\n{'=' * 46}")
