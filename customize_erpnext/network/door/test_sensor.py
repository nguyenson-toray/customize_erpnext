"""Hồi quy cảm biến cửa ESP32 (network/door/sensor.py) — chạy tay, KHÔNG phải unittest.

    cd ~/frappe-bench/sites
    ../env/bin/python -c "import frappe; frappe.init(site='erp.tiqn.local'); frappe.connect(); \
        exec(open('../apps/customize_erpnext/customize_erpnext/network/door/test_sensor.py').read())"

KHÔNG kết nối máy cửa nào (probe / _run bị thay), KHÔNG gửi Telegram thật
(`requests.post` bị mock). User + Door Sensor + Door Sensor Event của test đều
rollback ở cuối; khoá alert_state của test được xoá.
"""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import get_datetime, getdate, now_datetime

import customize_erpnext.network.door.alerts as da
import customize_erpnext.network.door.control as dc
import customize_erpnext.network.door.hours as dh
import customize_erpnext.network.door.sensor as ds

ok = fail = 0


def check(label, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  PASS  {label} {extra}")
    else:
        fail += 1
        print(f"  FAIL  {label} {extra}")


def raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    except Exception as e:
        print(f"        (raised {type(e).__name__}: {e})")
        return False
    return False


ON, OFF, NEW, LOST = "ZZ-TEST-ON", "ZZ-TEST-OFF", "ZZ-TEST-NEW", "ZZ-TEST-LOST"
BOARD = "zz-door-sensor-test@example.invalid"
STATE_KEYS = [f"door_alerts:{k}:{n}" for k in ("sensor_offline", "sensor_open", "board_temp") for n in (ON, OFF, NEW, LOST)]


def sensor_row(name):
    return frappe.db.get_value("Door Sensor", name, ["last_state", "last_state_change", "last_seen", "sensor_ip",
                                                     "sensor_rssi", "sensor_fw", "modified", "enabled"], as_dict=True)


def events(name):
    return frappe.get_all("Door Sensor Event", filters={"door_sensor": name},
                          fields=["state", "previous_state", "event", "event_time"], order_by="creation asc")


def post(**kw):
    body = {"door_id": ON, "state": "closed", "event": "heartbeat", "age_ms": 0, "rssi": -61, "ip": "192.0.2.80", "fw": "1.0.0"}
    body.update(kw)
    return ds.report(**body)


ota_paths = []
_orig_log_error = frappe.log_error
logged = []
frappe.log_error = lambda *a, **k: logged.append(k.get("message") or (a[0] if a else ""))
tg = patch("requests.post", return_value=MagicMock(content=b"x", status_code=200, json=lambda: {"ok": True}))
tg_post = tg.start()
day_off = patch.object(dh, "is_day_off", return_value=False)   # không phụ thuộc hôm chạy test là ngày nghỉ
day_off.start()

try:
    frappe.set_user("Administrator")
    check("role Door Sensor tồn tại, không vào desk", frappe.db.get_value("Role", "Door Sensor", "desk_access") == 0)
    for name, enabled in ((ON, 1), (OFF, 0), (LOST, 1)):
        frappe.get_doc({"doctype": "Door Sensor", "sensor_id": name, "location": f"Test {name[-3:]}",
                        "enabled": enabled}).insert(ignore_permissions=True)
    frappe.get_doc({"doctype": "User", "email": BOARD, "first_name": "ZZ Door Sensor", "send_welcome_email": 0,
                    "roles": [{"role": "Door Sensor"}]}).insert(ignore_permissions=True)
    check("user chỉ có role Door Sensor = Website User", frappe.db.get_value("User", BOARD, "user_type") == "Website User")
    # OTA tắt trong lúc test 1–5 (response phải đúng hợp đồng cũ); rollback trả lại
    frappe.db.delete("Singles", {"doctype": ds.SETTINGS, "field": ("in", ["target_firmware_version", "firmware_file",
                                                                          "firmware_size", "firmware_md5"])})

    # site có thể đang tắt buzzer: test cần bật (rollback trả lại)
    frappe.db.set_single_value(ds.SETTINGS, "buzzer_enabled", 1)

    # ── 1. quyền ────────────────────────────────────────────────────────────
    print("1. quyền")
    door_control_user = frappe.db.sql(
        """select hr.parent from `tabHas Role` hr join tabUser u on u.name = hr.parent
        where hr.role = 'Door Control' and u.enabled = 1 and hr.parent not in
        (select parent from `tabHas Role` where role in ('System Manager','Door Sensor')) limit 1""")
    if door_control_user:
        frappe.set_user(door_control_user[0][0])
        check("user Door Control KHÔNG gọi được report", raises(post, frappe.PermissionError))
    frappe.set_user("Guest")
    check("Guest KHÔNG gọi được report", raises(post, frappe.PermissionError))
    frappe.set_user(BOARD)
    check("user Door Sensor KHÔNG vào được /door_control API", raises(dc.get_doors, frappe.PermissionError))

    # ── 2. report ───────────────────────────────────────────────────────────
    print("2. report")
    modified0 = sensor_row(ON).modified
    r = post(event="boot", state="closed")
    check("boot closed (unknown -> closed): changed", r.get("ok") is True and r.get("changed") is True
          and "alarm" not in r and r.get("door_id") == ON, str(r))
    ev = events(ON)
    check("1 Event boot, previous unknown", len(ev) == 1 and ev[0].event == "boot" and ev[0].previous_state == "unknown")
    r = post(state="closed")
    check("heartbeat cùng trạng thái: changed false (+ alarm)", r.get("ok") is True and r.get("changed") is False
          and set(r) == {"ok", "changed", "alarm", "door_id", "pirs", "pir_buzzer"}, str(r))
    check("heartbeat KHÔNG tạo Event", len(events(ON)) == 1)
    row = sensor_row(ON)
    check("diag cập nhật (ip / rssi / fw / last_seen)", row.sensor_ip == "192.0.2.80" and row.sensor_rssi == -61
          and row.sensor_fw == "1.0.0" and now_datetime() - get_datetime(row.last_seen) < timedelta(seconds=10))
    check("modified KHÔNG đổi (update_modified=False)", row.modified == modified0)
    check("không sinh Version", not frappe.db.exists("Version", {"ref_doctype": "Door Sensor", "docname": ON}))

    before = now_datetime()
    r = post(state="open", event="change", age_ms=5000)
    row = sensor_row(ON)
    lag = (before - get_datetime(row.last_state_change)).total_seconds()
    check("change open: changed + last_state", r["changed"] and row.last_state == "open")
    check("last_state_change = lúc nhận − age_ms (≈5 s)", 4 <= lag <= 6, f"{lag:.2f}s")
    r = post(state="open", event="change", age_ms=1000)
    check("gửi lại trùng (retry) -> 200 ok, changed false", r.get("ok") is True and r.get("changed") is False and "alarm" in r, str(r))
    r = post(state="closed", event="change", age_ms=25 * 3600 * 1000)
    lag = (now_datetime() - get_datetime(sensor_row(ON).last_state_change)).total_seconds()
    check("age_ms > 24 h coi như 0", r["changed"] and lag < 5, f"{lag:.2f}s")
    r = post(state="closed", event="change", age_ms=-50)
    check("age_ms âm coi như 0, không lỗi", r.get("ok") is True and r.get("changed") is False and "alarm" in r, str(r))
    check("state sai -> lỗi", raises(lambda: post(state="ajar"), frappe.ValidationError))
    check("event sai -> lỗi", raises(lambda: post(event="ping"), frappe.ValidationError))
    check("door_id sai ký tự -> lỗi", raises(lambda: post(door_id="KHO 01"), frappe.ValidationError))
    check("door_id > 32 ký tự -> lỗi", raises(lambda: post(door_id="X" * 33), frappe.ValidationError))
    check("age_ms không phải số -> lỗi", raises(lambda: post(age_ms="abc"), frappe.ValidationError))
    check("trường lạ từ firmware mới không làm lỗi", post(state="closed", extra_field=1)["ok"])
    r = post(state="fault", event="change")
    check("fault ghi Event", r["changed"] and events(ON)[-1].state == "fault")
    post(state="closed", event="change")

    # disabled / unknown
    r = post(door_id=OFF, state="open", event="change")
    check("sensor tắt -> 200, ok false", r["ok"] is False and r["reason"] == "disabled", str(r))
    check("sensor tắt: KHÔNG Event, chỉ cập nhật last_seen",
          not events(OFF) and sensor_row(OFF).last_seen and sensor_row(OFF).last_state == "unknown")
    logged.clear()
    r = post(door_id=NEW, state="open", event="boot", ip="192.0.2.81")
    row = sensor_row(NEW)
    check("door_id lạ -> 200 ok false + tạo Door Sensor TẮT", r["ok"] is False and row and row.enabled == 0, str(r))
    check("door_id lạ -> ghi Error Log 1 lần", len(logged) == 1 and NEW in logged[0])
    post(door_id=NEW, state="open")
    check("lần sau KHÔNG ghi log nữa", len(logged) == 1)
    frappe.set_user("Administrator")
    with patch("customize_erpnext.network.biometric.machines.get_machines", lambda **k: [{"device_name": "ZZ-MACHINE"}]):
        check("Sensor ID trùng Device Name máy (không phân biệt hoa thường) bị chặn", raises(
            lambda: frappe.get_doc({"doctype": "Door Sensor", "sensor_id": "zz-machine"}).insert(ignore_permissions=True),
            frappe.ValidationError))
    frappe.set_user(BOARD)
    check("report KHÔNG gọi Telegram", not tg_post.called)

    # ── 3. /door_control ────────────────────────────────────────────────────
    print("3. /door_control")
    post(state="open", event="change")
    frappe.set_user("Administrator")
    with patch.object(dc, "_probe_all", lambda doors, force=False: {}):
        payload = dc.get_doors()["doors"]
    by = {d["device_name"]: d for d in payload}
    # real Door Sensors of the site (e.g. production_canteen) are in the payload too: kind from the DocType
    check("cửa F21 có kind lock, cảm biến kind sensor",
          all(d["kind"] == ("sensor" if frappe.db.exists("Door Sensor", d["device_name"]) else "lock") for d in payload))
    s = by.get(ON) or {}
    check("cảm biến bật có trong get_doors, kind sensor", s.get("kind") == "sensor")
    check("payload: open, online, can_unlock false", s.get("sensor") == "open" and s.get("online") and s.get("can_unlock") is False)
    check("Administrator thấy IP cảm biến", s.get("ip_address") == "192.0.2.80")
    check("cảm biến tắt KHÔNG có trong get_doors", OFF not in by and NEW not in by)
    check("cảm biến chưa từng báo = offline", by.get(LOST, {}).get("online") is False)
    tl = dc.get_timeline()["events"]
    check("timeline có sự kiện kind sensor", any(e["kind"] == "sensor" and e["device_name"] == ON for e in tl))
    check("timeline lọc theo cảm biến", {e["device_name"] for e in dc.get_timeline(device_name=ON)["events"]} == {ON})
    sent = []
    with patch.object(dc, "_run", lambda cfg, action: sent.append(cfg["ip"])), \
         patch.object(dc, "_set_open", lambda *a, **k: None):
        r = dc.unlock_all()
    names = [x["device_name"] for x in r["results"]] + r["skipped"]
    check("unlock_all không đụng cảm biến", ON not in names and LOST not in names and len(sent) == len(r["results"]))

    # ── 4. cảnh báo ────────────────────────────────────────────────────────
    print("4. cảnh báo")
    frappe.set_user(BOARD)

    def hm(dt):
        return dt.strftime("%H:%M:%S")

    def settings_for(now, after_hours=True):
        st = frappe.new_doc("Door Settings")
        st.enabled, st.bot_token = 1, "123456:TEST-TOKEN"
        st.append("recipients", {"label": "Door", "chat_id": "-1", "enabled": 1, "door_alerts": 1, "device_alerts": 0})
        st.append("recipients", {"label": "Device", "chat_id": "-2", "enabled": 1, "door_alerts": 0, "device_alerts": 1})
        if after_hours:
            st.work_start_time, st.work_end_time = hm(now + timedelta(hours=1)), hm(now + timedelta(hours=2))
        else:
            st.work_start_time, st.work_end_time = hm(now - timedelta(hours=1)), hm(now + timedelta(hours=1))
        st.erp_open_alert = st.fingerprint_alert = "Off"
        st.sensor_open_alert = "After Hours"
        st.alert_sensor_fault = st.alert_device_offline = st.alert_not_locked_after_hours = 1
        st.use_lock_sensor = 0
        st.offline_after_minutes, st.not_locked_repeat_minutes, st.check_interval_minutes = 5, 30, 1
        return st

    real_set_status = da._set_status

    def run(st, now, since):
        """One run_checks pass at `now` over the rows created after `since` (real clock)."""
        st.last_check_at = since

        def set_status(**values):
            if "alert_state" in values:
                real_set_status(alert_state=values.pop("alert_state"))
            for k, v in values.items():
                st.set(k, v)
        tg_post.reset_mock()
        with patch.object(da, "_settings", lambda: st), \
             patch.object(da, "_set_status", set_status), \
             patch.object(da.dc, "_doors", lambda: []):
            da.run_checks(now=now, probe=lambda d: {}, read_punches=lambda d: None, force=True)
        return {c.kwargs["json"]["chat_id"]: c.kwargs["json"]["text"] for c in tg_post.call_args_list}

    def soon(seconds=1):
        return now_datetime() + timedelta(seconds=seconds)

    for k in STATE_KEYS:
        da._state_put(k, None)
    with patch.object(ds, "offline_after_minutes", lambda: 5):
        mark = now_datetime()
        # LOST: silent for 10 minutes, door was open
        frappe.db.set_value("Door Sensor", LOST, {"last_seen": mark - timedelta(minutes=10), "last_state": "open"},
                            update_modified=False)
        post(state="fault", event="change")
        post(state="open", event="change")
        t = soon()
        msgs = run(settings_for(t), t, mark)
        door_msg, dev_msg = msgs.get("-1", ""), msgs.get("-2", "")
        check("ngoài giờ: Door opened after hours (kênh cửa)", "🟠 <b>Test -ON Door</b>: Opened" in door_msg, door_msg[:200])
        check("fault + hết fault (kênh thiết bị)", "Sensor fault" in dev_msg and "Sensor OK" in dev_msg, dev_msg[:300])
        check("mất kết nối -> Door sensor offline + trạng thái cuối", "Offline since" in dev_msg and "DOOR OPEN" in dev_msg)
        check("mất kết nối -> last_state unknown", sensor_row(LOST).last_state == "unknown")
        check("tin cửa KHÔNG sang kênh thiết bị", "Opened" not in dev_msg)
        t2 = soon(30)
        msgs = run(settings_for(t2), t2, soon(0))
        check("offline KHÔNG báo lặp", "offline" not in msgs.get("-2", ""))

        # left open after hours, dated from last_state_change
        mark = now_datetime()
        da._state_put(f"door_alerts:sensor_open:{ON}", None)   # the first run already saw it open "just now"
        frappe.db.set_value("Door Sensor", ON, "last_state_change", mark - timedelta(minutes=3), update_modified=False)
        t = soon(2)
        msgs = run(settings_for(t), t, mark)
        def heat(temp, limit=50, age=0):
            at = now_datetime()
            frappe.db.set_value("Door Sensor", ON, {"board_temp": temp, "health_at": at - timedelta(minutes=age)},
                                update_modified=False)
            stt = settings_for(soon())
            stt.board_temp_limit = limit
            m = run(stt, soon(), at)
            return "emperature" in m.get("-2", "") or "Board is hot" in m.get("-2", ""), m
        left_open = msgs
        check("50.0 độ (bằng ngưỡng): không báo", not heat(50)[0])
        hot, m = heat(50.5)
        check("50.5 độ: báo kênh thiết bị", hot and "Board is hot 50.5°C · limit 50°C" in m["-2"], m.get("-2", "")[:120])
        check("nhiệt độ KHÔNG lên nhóm cửa", "Board is hot" not in m.get("-1", ""))
        check("vẫn nóng: không báo lặp", not heat(58)[0])
        check("49 độ (chưa dưới 47): chưa báo hết", not heat(49)[0])
        cool, m = heat(46.9)
        check("46.9 độ: báo bình thường lại", cool and "temperature normal 46.9°C" in m["-2"], m.get("-2", "")[:120])
        check("số liệu cũ 10 phút: không báo", not heat(70, age=10)[0])
        check("ngưỡng 0 = tắt", not heat(70, limit=0)[0])
        msgs = left_open
        check("mở 3 phút ngoài giờ -> Door left open after hours", "<b>Test -ON Door</b>: Open since" in msgs.get("-1", ""), msgs.get("-1", "")[:200])
        t = soon(60)
        msgs = run(settings_for(t), t, soon(0))
        check("chưa tới chu kỳ nhắc -> không nhắc lại", "Still open" not in msgs.get("-1", ""))
        mark = now_datetime()
        post(state="closed", event="change")
        t = soon(120)
        msgs = run(settings_for(t), t, mark)
        check("đóng lại -> Door closed", "<b>Test -ON Door</b>: Closed · open" in msgs.get("-1", ""), msgs.get("-1", "")[:200])
        check("đóng sau 'left open': chỉ 1 dòng Door closed (không thêm 'after hours')",
              msgs.get("-1", "").count("<b>Test -ON Door</b>: Closed") == 1, msgs.get("-1", "")[:300])

        # back online
        mark = now_datetime()
        post(door_id=LOST, state="closed", event="heartbeat")
        t = soon(180)
        msgs = run(settings_for(t), t, mark)
        check("có lại -> Door sensor back online", "<b>Test OST Door</b>: Back online" in msgs.get("-2", ""), msgs.get("-2", "")[:200])
        last = events(LOST)[-1]
        check("unknown -> closed khi có lại: Event heartbeat", last.previous_state == "unknown" and last.event == "heartbeat")

        # working hours + After Hours: no open alert
        mark = now_datetime()
        post(state="open", event="change")
        t = soon()
        msgs = run(settings_for(t, after_hours=False), t, mark)
        check("trong giờ + After Hours: không báo mở", "Opened" not in msgs.get("-1", ""), str(msgs)[:200])
        # Always: open alert inside working hours too
        st = settings_for(t, after_hours=False)
        st.sensor_open_alert = "Always"
        msgs = run(st, t, mark)
        check("trong giờ + Always: báo Door opened", "🚪 <b>Test -ON Door</b>: Opened" in msgs.get("-1", ""), str(msgs)[:200])
        # Off
        st = settings_for(t)
        st.sensor_open_alert = "Off"
        msgs = run(st, t, mark)
        check("Off: không báo mở", "Opened" not in msgs.get("-1", ""))

        # 16/12/2026: opened + closed after hours = a pair of lines; never inside working hours
        mark = now_datetime()
        post(state="closed", event="change")
        da._state_put(f"door_alerts:sensor_open:{ON}", None)
        mark = now_datetime()
        post(state="open", event="change")
        post(state="closed", event="change", age_ms=0)
        t = soon()
        door_msg = run(settings_for(t), t, mark).get("-1", "")
        check("ngoài giờ: mở + đóng -> Door opened after hours + Door closed after hours",
              "🟠 <b>Test -ON Door</b>: Opened" in door_msg and "🟢 <b>Test -ON Door</b>: Closed" in door_msg, door_msg[:300])
        check("Door closed after hours có thời gian mở", "· open " in door_msg, door_msg[:300])
        check("dòng mở đứng trước dòng đóng", door_msg.find("Opened") < door_msg.find("Closed"))
        st = settings_for(t, after_hours=False)
        st.sensor_open_alert = "Always"
        door_msg = run(st, t, mark).get("-1", "")
        check("trong giờ + Always: báo mở, KHÔNG báo đóng", "Opened" in door_msg and "Closed" not in door_msg, door_msg[:300])
        st = settings_for(t)
        st.sensor_open_alert = "Off"
        check("Off: không báo đóng", "Closed" not in run(st, t, mark).get("-1", ""))

        # Send Door Alerts off: nothing about that sensor
        frappe.db.set_value("Door Sensor", ON, "send_door_alerts", 0, update_modified=False)
        mark = now_datetime()
        post(state="closed", event="change")
        post(state="open", event="change")
        t = soon()
        msgs = run(settings_for(t), t, mark)
        check("Send Door Alerts tắt: không báo", "Test -ON" not in " ".join(msgs.values()), str(msgs)[:200])

    # ── 5. nhật ký tất cả cửa: giới hạn sự kiện cảm biến; tự xoá Event cũ ───
    print("5. timeline cap + clear_old_logs")
    frappe.set_user("Administrator")
    base = now_datetime()
    for i in range(dc.SENSOR_TIMELINE_CAP + 10):
        frappe.get_doc({"doctype": "Door Sensor Event", "door_sensor": ON, "state": "open" if i % 2 else "closed",
                        "previous_state": "closed" if i % 2 else "open", "event": "change",
                        "event_time": base + timedelta(seconds=i), "received_at": base}).insert(ignore_permissions=True)
    all_tl = dc.get_timeline()["events"]
    check("tất cả cửa: sự kiện cửa <= SENSOR_TIMELINE_CAP (chuyển động có cap riêng)",
          sum(1 for e in all_tl if e["kind"] == "sensor" and e["state"] != "motion") <= dc.SENSOR_TIMELINE_CAP
          and sum(1 for e in all_tl if e["kind"] == "sensor" and e["state"] == "motion") <= dc.SENSOR_TIMELINE_CAP)
    check("lọc 1 cảm biến: đủ hơn cap", len(dc.get_timeline(device_name=ON)["events"]) > dc.SENSOR_TIMELINE_CAP)
    from customize_erpnext.network.doctype.door_sensor_event.door_sensor_event import DoorSensorEvent
    old_ev = frappe.get_doc({"doctype": "Door Sensor Event", "door_sensor": ON, "state": "open", "previous_state": "closed",
                             "event": "change", "event_time": base - timedelta(days=100), "received_at": base}).insert(ignore_permissions=True)
    frappe.db.set_value("Door Sensor Event", old_ev.name, "creation", base - timedelta(days=100), update_modified=False)
    keep = frappe.db.count("Door Sensor Event", {"door_sensor": ON}) - 1
    DoorSensorEvent.clear_old_logs(days=90)
    check("clear_old_logs(90): xoá Event 100 ngày, giữ Event mới",
          not frappe.db.exists("Door Sensor Event", old_ev.name) and frappe.db.count("Door Sensor Event", {"door_sensor": ON}) == keep)
    hook = frappe.get_hooks("default_log_clearing_doctypes", {})
    check("Log Settings: hook 60 / 365 / 365 ngày + clear_old_logs",
          hook.get("Door Sensor Event") == [60] and hook.get("Door Access Log") == [365]
          and hook.get("Door Control Action") == [365] and hasattr(DoorSensorEvent, "clear_old_logs"))
    from customize_erpnext.network.doctype.door_access_log.door_access_log import DoorAccessLog
    from customize_erpnext.network.doctype.door_control_action.door_control_action import DoorControlAction
    check("Door Access Log / Door Control Action có clear_old_logs",
          hasattr(DoorAccessLog, "clear_old_logs") and hasattr(DoorControlAction, "clear_old_logs"))

    status = da.get_status()
    check("get_status có danh sách cảm biến", any(x["sensor_id"] == ON for x in status["sensors"]))

    # ── 5b. alarm (buzzer) trong heartbeat ──────────────────────────────────
    print("5b. alarm")
    frappe.set_user("Administrator")
    n = now_datetime()
    def hours_around(start_h, end_h):
        frappe.db.set_single_value(ds.SETTINGS, {
            "work_start_time": (n + timedelta(hours=start_h)).strftime("%H:%M:%S"),
            "work_end_time": (n + timedelta(hours=end_h)).strftime("%H:%M:%S")})
    hours_around(-1, 1)
    check("trong giờ: alarm false", post().get("alarm") is False)
    hours_around(1, 2)
    check("ngoài giờ: alarm true", post().get("alarm") is True)
    hours_around(-1, 1)
    with patch.object(dh, "is_day_off", return_value=True):
        check("ngày nghỉ (CN / lễ), giờ hành chính: alarm true", post().get("alarm") is True)
    check("boot: không có alarm", "alarm" not in post(event="boot"))
    check("change: có alarm (giống heartbeat)", post(event="change", state="open").get("alarm") is False)
    hours_around(1, 2)
    check("change ngoài giờ: alarm true", post(event="change", state="closed").get("alarm") is True)
    seen0 = sensor_row(ON).last_seen
    burst = [post() for _ in range(5)]                 # heartbeat 10 s khi buzzer kêu: không bị chặn
    check("heartbeat dồn dập: mọi lần ok + alarm", all(r.get("ok") is True and r.get("alarm") is True for r in burst))
    check("heartbeat dồn dập: last_seen vẫn cập nhật", get_datetime(sensor_row(ON).last_seen) >= get_datetime(seen0))
    hours_around(-1, 1)
    check("sensor tắt: không có alarm", "alarm" not in post(door_id=OFF))
    frappe.db.set_single_value(ds.SETTINGS, {"work_start_time": None, "work_end_time": None})
    check("chưa đặt giờ làm: alarm false", post().get("alarm") is False)
    hours_around(-1, 1)

    # ── 5c. tắt buzzer từ /door_control ─────────────────────────────────────
    print("5c. mute buzzer")
    frappe.db.set_single_value(ds.SETTINGS, "allow_buzzer_mute", 1)
    hours_around(-1, 1)
    check("trong giờ: KHÔNG hiện nút tắt buzzer", ds.buzzer_mute_available() is False)
    check("trong giờ: gọi API tắt -> lỗi", raises(lambda: dc.mute_buzzer(ON, "1h"), frappe.ValidationError))
    hours_around(1, 2)                                   # đang ngoài giờ: alarm true
    check("ngoài giờ + cho phép: hiện nút tắt", ds.buzzer_mute_available() is True)
    check("trước khi tắt: alarm true", post().get("alarm") is True)
    r = dc.mute_buzzer(ON, "1h")
    until = get_datetime(r["muted_until"])
    check("mute 1h: muted_until ≈ now + 1h", abs((until - now_datetime()).total_seconds() - 3600) < 10, str(until))
    check("đang tắt: heartbeat alarm false", post().get("alarm") is False)
    card = next(c for c in ds.page_cards() if c["device_name"] == ON)
    check("thẻ trang có giờ tắt + người tắt", card["buzzer_muted_until"] and card["buzzer_muted_by"], str(card)[:200])
    check("ghi lịch sử (Comment) trên Door Sensor",
          frappe.db.exists("Comment", {"reference_doctype": "Door Sensor", "reference_name": ON, "content": ("like", "Buzzer muted until%")}))
    dc.unmute_buzzer(ON)
    check("bật lại: alarm true", post().get("alarm") is True)
    check("bật lại: thẻ không còn giờ tắt", not next(c for c in ds.page_cards() if c["device_name"] == ON)["buzzer_muted_until"])
    frappe.db.set_value("Door Sensor", ON, "buzzer_muted_until", now_datetime() - timedelta(minutes=1), update_modified=False)
    check("hết hạn tắt: alarm true", post().get("alarm") is True)
    dc.mute_buzzer(ON, "1h")
    frappe.db.set_single_value(ds.SETTINGS, "allow_buzzer_mute", 0)
    check("tắt setting: ẩn nút", ds.buzzer_mute_available() is False)
    check("tắt setting: lệnh tắt đang chạy bị bỏ qua (alarm true)", post().get("alarm") is True)
    check("tắt setting: gọi API tắt -> lỗi", raises(lambda: dc.mute_all_buzzers("1h"), frappe.ValidationError))
    frappe.db.set_single_value(ds.SETTINGS, "allow_buzzer_mute", 1)
    dc.unmute_buzzer(ON)
    r = dc.mute_all_buzzers("30m")
    check("mute all: mọi sensor đang bật", r["count"] == len(ds.get_sensors()) and post().get("alarm") is False
          and post(door_id=LOST).get("alarm") is False, str(r))
    r = dc.unmute_all_buzzers()
    check("unmute all", r["count"] >= 2 and post().get("alarm") is True, str(r))
    check("thời gian sai -> lỗi", raises(lambda: dc.mute_buzzer(ON, "5h"), frappe.ValidationError))
    check("sensor tắt -> không tìm thấy", raises(lambda: dc.mute_buzzer(OFF, "1h"), frappe.DoesNotExistError))
    from datetime import date as _date
    frappe.db.set_single_value(ds.SETTINGS, "work_start_time", "07:00:00")
    with patch.object(dh, "is_day_off", side_effect=lambda d: d == _date(2026, 12, 20)):
        check("tới đầu giờ làm: tối T7 -> 07:00 T2 (bỏ CN nghỉ)",
              str(dc.next_work_start(get_datetime("2026-12-19 23:00:00"))) == "2026-12-21 07:00:00")
        check("tới đầu giờ làm: 05:00 -> 07:00 cùng ngày",
              str(dc.next_work_start(get_datetime("2026-12-18 05:00:00"))) == "2026-12-18 07:00:00")
    hours_around(-1, 1)
    frappe.set_user(BOARD)
    check("user Door Sensor KHÔNG tắt được buzzer", raises(lambda: dc.mute_buzzer(ON, "1h"), frappe.PermissionError))
    frappe.set_user("Guest")
    check("Guest KHÔNG tắt được buzzer", raises(lambda: dc.mute_all_buzzers("1h"), frappe.PermissionError))
    frappe.set_user("Administrator")

    # ── 6. OTA: Door Settings tab Firmware + ota trong report + endpoint firmware ──
    print("6. OTA")
    frappe.set_user("Administrator")

    def test_file(name, data, private=1):
        f = frappe.get_doc({"doctype": "File", "file_name": name, "is_private": private, "content": data}).insert(
            ignore_permissions=True)
        ota_paths.append(f.get_full_path())
        return f.file_url

    image = bytes([0xE9]) + bytes(range(256)) * 8
    good_url = test_file("zz-door-ota-test.bin", image)
    def save_settings(version, file_url):
        # a fresh doc each time: a failed save leaves `modified` set -> TimestampMismatch on the next one
        doc = frappe.get_doc(ds.SETTINGS)
        doc.update({"target_firmware_version": version, "firmware_file": file_url})
        doc.save()
        return doc

    check("có version mà thiếu file -> lỗi", raises(lambda: save_settings("9.9.9", None), frappe.ValidationError))
    check("version sai dạng -> lỗi", raises(lambda: save_settings("1.0", good_url), frappe.ValidationError))
    public_url = test_file("zz-door-ota-public.bin", image, private=0)
    check("file Public -> lỗi (lộ mật khẩu Wi-Fi + token)", raises(lambda: save_settings("9.9.9", public_url), frappe.ValidationError))
    notesp_url = test_file("zz-door-ota-notesp.bin", b"MZ" + image)
    check("không phải ảnh ESP32 (byte đầu != 0xE9) -> lỗi", raises(lambda: save_settings("9.9.9", notesp_url), frappe.ValidationError))
    st = save_settings("9.9.9", good_url)
    import hashlib
    md5 = hashlib.md5(image).hexdigest()
    check("Save tính size + md5", st.firmware_size == len(image) and st.firmware_md5 == md5)

    r = post(fw="1.0.0")
    ota = r.get("ota") or {}
    check("heartbeat fw khác target -> có ota", ota.get("version") == "9.9.9" and ota.get("md5") == md5
          and ota.get("size") == len(image), str(r))
    check("url = endpoint có token, KHÔNG phải /files/",
          ota.get("url", "").startswith(frappe.utils.get_url(ds.FIRMWARE_PATH)) and "version=9.9.9" in ota.get("url", "")
          and "/files/" not in ota.get("url", ""), ota.get("url", ""))
    check("ok/changed vẫn như cũ", r["ok"] is True and "changed" in r)
    check("fw = target -> không ota", "ota" not in post(fw="9.9.9"))
    check("fw rỗng -> không ota", "ota" not in post(fw=""))
    check("event change -> không ota", "ota" not in post(fw="1.0.0", event="change"))
    check("event boot -> không ota", "ota" not in post(fw="1.0.0", event="boot"))
    check("sensor tắt -> không ota", "ota" not in post(door_id=OFF, fw="1.0.0"))

    frappe.set_user(BOARD)
    frappe.local.response = frappe._dict()
    ds.firmware(version="9.9.9")
    resp = frappe.local.response
    check("firmware(): board tải được đúng file", resp.get("type") == "binary" and resp.get("filecontent") == image)
    check("firmware(): header x-MD5", frappe.local.response_headers.get("x-MD5") == md5)
    check("firmware(): version khác target -> 404", raises(lambda: ds.firmware(version="1.0.0"), frappe.DoesNotExistError))
    check("board KHÔNG đọc được Door Settings", not frappe.has_permission(ds.SETTINGS, "read", user=BOARD))
    frappe.set_user("Guest")
    check("Guest KHÔNG tải được firmware", raises(lambda: ds.firmware(version="9.9.9"), frappe.PermissionError))
    if door_control_user:
        frappe.set_user(door_control_user[0][0])
        check("user Door Control KHÔNG tải được firmware", raises(lambda: ds.firmware(version="9.9.9"), frappe.PermissionError))
        doc = frappe.get_doc(ds.SETTINGS)
        check("Door Control KHÔNG có quyền tab Firmware (permlevel 2)", not doc.has_permlevel_access_to("firmware_file"))
        doc.target_firmware_version = "1.2.3"
        doc.save()
        check("Door Control lưu được Door Settings, KHÔNG đổi được target firmware",
              frappe.db.get_single_value(ds.SETTINGS, "target_firmware_version") == "9.9.9")
    frappe.set_user("Administrator")
    save_settings(None, good_url)
    check("target trống -> tắt OTA", "ota" not in post(fw="1.0.0"))
    check("target trống -> firmware() 404", raises(lambda: ds.firmware(version="9.9.9"), frappe.DoesNotExistError))
    # ── 7. MAC (1 firmware cho mọi board) + PIR ──────────────────────────────
    print("7. MAC + PIR")
    MAC, MAC2 = "02:00:5E:10:00:01", "02-00-5e-10-00-02"
    frappe.db.set_single_value(ds.SETTINGS, {"motion_alert": "After Hours", "pir_motion_buzzer": 1})
    frappe.db.set_value("Door Sensor", ON, "send_door_alerts", 1)
    hours_around(-1, 1)
    r = post(mac=MAC)
    check("door_id + mac: gắn MAC vào Door Sensor sẵn có", frappe.db.get_value("Door Sensor", ON, "board_mac") == MAC
          and r["door_id"] == ON, str(r))
    r = post(door_id=None, mac=MAC.lower())
    check("chỉ mac (firmware MAC): tìm theo MAC", r["ok"] is True and r["door_id"] == ON, str(r))
    check("heartbeat: pirs [] + pir_buzzer", r["pirs"] == [] and r["pir_buzzer"] is True, str(r))
    logged.clear()
    r = post(door_id=None, mac=MAC2, event="boot")
    new = frappe.db.get_value("Door Sensor", {"board_mac": "02:00:5E:10:00:02"}, ["name", "enabled"], as_dict=True)
    check("MAC lạ -> Door Sensor TẮT c6-100002", new and new.name == "c6-100002" and new.enabled == 0
          and r["ok"] is False and r["door_id"] == "c6-100002", str(r))
    check("MAC lạ -> Error Log 1 lần", len(logged) == 1 and "02:00:5E:10:00:02" in logged[0])
    r = post(door_id=ON, mac=MAC2)
    check("board khác gửi door_id đã gắn MAC -> KHÔNG dùng chung bản ghi", r["door_id"] == "c6-100002"
          and r["reason"] == "disabled", str(r))
    check("mac sai -> lỗi", raises(lambda: post(mac="12:34"), frappe.ValidationError))
    check("không door_id, không mac -> lỗi", raises(lambda: post(door_id=None), frappe.ValidationError))

    doc = frappe.get_doc("Door Sensor", ON)
    doc.append("pirs", {"slot": "1", "location": "Kitchen"})
    doc.append("pirs", {"slot": "3", "location": "Store", "enabled": 0})
    doc.save(ignore_permissions=True)
    check("GPIO theo khe (bảng chân chuẩn 21 / 23)", [p.gpio for p in doc.pirs] == [21, 23])
    dup = frappe.get_doc("Door Sensor", ON)
    dup.append("pirs", {"slot": "1", "location": "X"})
    check("trùng khe -> lỗi", raises(lambda: dup.save(ignore_permissions=True), frappe.ValidationError))
    r = post(door_id=None, mac=MAC)
    check("heartbeat: pirs = khe đang bật", r["pirs"] == [1], str(r))
    check("change: không có pirs", "pirs" not in post(door_id=None, mac=MAC, event="change"))

    def pir(slot):
        return frappe.db.get_value("Door Sensor PIR", {"parent": ON, "slot": str(slot)}, ["last_state", "last_motion"],
                                   as_dict=True)

    def motions():
        return frappe.db.count("Door Sensor Event", {"door_sensor": ON, "state": "motion"})

    r = post(door_id=None, mac=MAC, event="motion", pir_slot=1)
    check("motion trong giờ: alarm false, KHÔNG ghi Event", r["alarm"] is False and motions() == 0, str(r))
    check("motion trong giờ: last_motion cập nhật", pir(1).last_state == "motion" and pir(1).last_motion)
    card = next(c for c in ds.page_cards() if c["device_name"] == ON)
    check("thẻ trang: 1 PIR đang bật, đang Motion", [(p["location"], p["motion"]) for p in card["pirs"]]
          == [("Kitchen", True)], str(card["pirs"]))
    hours_around(1, 2)
    t0 = now_datetime() - timedelta(seconds=1)
    r = post(door_id=None, mac=MAC, event="motion", pir_slot=1)
    check("motion ngoài giờ: alarm true + 1 Event", r["alarm"] is True and motions() == 1, str(r))
    post(door_id=None, mac=MAC, event="motion", pir_slot=1)
    check("motion lặp trong 1 phút: không thêm Event", motions() == 1)
    post(door_id=None, mac=MAC, event="motion", pir_slot=3)
    check("PIR tắt: bỏ qua", motions() == 1 and not pir(3).last_motion)
    card = next(c for c in ds.page_cards() if c["device_name"] == ON)
    check("PIR tắt: không có trên trang", [p["slot"] for p in card["pirs"]] == [1], str(card["pirs"]))
    base = now_datetime() - timedelta(hours=1)
    for i in range(5):       # a busy night: more motion than the cap must not hide the door events
        frappe.get_doc({"doctype": "Door Sensor Event", "door_sensor": ON, "state": "motion", "event": "motion",
                        "event_time": base + timedelta(minutes=50 + i), "received_at": base, "pir_slot": 1,
                        "pir_location": "Kitchen"}).insert(ignore_permissions=True)
    tl = ds.timeline_events([ON], 3)
    check("log: chuyển động không đẩy mất sự kiện cửa", any(e["state"] != "motion" for e in tl)
          and sum(e["state"] == "motion" for e in tl) == 3, str([(e["state"], str(e["timestamp"])) for e in tl]))
    frappe.db.delete("Door Sensor Event", {"door_sensor": ON, "state": "motion", "event_time": ("<", base + timedelta(minutes=56))})
    check("pir_slot sai -> lỗi", raises(lambda: post(door_id=None, mac=MAC, event="motion", pir_slot=4),
                                         frappe.ValidationError))
    post(door_id=None, mac=MAC, pir={"1": False})
    check("snapshot heartbeat idle", pir(1).last_state == "idle")
    card = next(c for c in ds.page_cards() if c["device_name"] == ON)
    check("thẻ trang: board báo idle -> Idle ngay (không chờ 2 phút)", card["pirs"][0]["motion"] is False, str(card["pirs"]))
    post(door_id=None, mac=MAC, pir='{"1": true, "x": 1}')
    check("snapshot dạng chuỗi JSON: motion, vẫn 1 Event", pir(1).last_state == "motion" and motions() == 1)
    check("snapshot rác không làm lỗi", post(door_id=None, mac=MAC, pir="[oops")["ok"] is True)
    tl = [e for e in ds.timeline_events([ON], 50) if e["state"] == "motion"]
    check("nhật ký: sự kiện motion có vị trí", tl and tl[0]["pir_location"] == "Kitchen")

    watched = [x for x in ds.get_sensors() if x.name == ON]
    lines = da._sensor_motion_events(frappe._dict(motion_alert="After Hours"), watched, t0, now_datetime())
    check("Telegram theo vùng: 📍 Kitchen: Motion … (board …)", len(lines) == 1
          and lines[0][1].startswith("📍 <b>Kitchen</b>: Motion ") and "(board Test -ON)" in lines[0][1], str(lines))
    first = frappe.db.get_value("Door Sensor Event", {"door_sensor": ON, "state": "motion"}, "event_time")
    for minutes in (5, 25):            # cùng đợt (yên < 15 phút) / đợt mới
        frappe.get_doc({"doctype": "Door Sensor Event", "door_sensor": ON, "state": "motion", "event": "motion",
                        "event_time": get_datetime(first) + timedelta(minutes=minutes), "pir_slot": 1,
                        "pir_location": "Kitchen"}).insert(ignore_permissions=True)
    lines = da._sensor_motion_events(frappe._dict(motion_alert="After Hours"), watched, t0, now_datetime())
    check("1 tin / đợt: +5 phút bỏ qua, +25 phút báo lại", len(lines) == 2, str(lines))
    check("Motion Alert Off -> không báo",
          da._sensor_motion_events(frappe._dict(motion_alert="Off"), watched, t0, now_datetime()) == [])
    summary = da.build_daily_summary(frappe._dict(), [], getdate(first))
    check("tổng hợp ngày: motion ngoài giờ theo vùng", "📍 <b>Kitchen</b>: 3 motion after working hours" in summary,
          summary[-120:])
    frappe.db.set_single_value(ds.SETTINGS, "pir_motion_buzzer", 0)
    check("tắt Motion Sounds the Buzzer -> pir_buzzer false", post(door_id=None, mac=MAC)["pir_buzzer"] is False)
    hours_around(-1, 1)

    # ── 8. thanh giờ làm trên /door_control ─────────────────────────────────
    print("8. hours banner")
    from datetime import date as _d
    frappe.db.set_single_value(ds.SETTINGS, {"work_start_time": "07:30:00", "work_end_time": "22:20:00"})
    b = dc.hours_banner(get_datetime("2026-12-18 10:00:00"))
    check("trong giờ: until = 22:20 hôm nay", b == {"after_hours": False, "until": "2026-12-18 22:20:00"}, str(b))
    with patch.object(dh, "is_day_off", side_effect=lambda d: d == _d(2026, 12, 20)):
        b = dc.hours_banner(get_datetime("2026-12-19 23:00:00"))
        check("ngoài giờ tối T7: until = 07:30 T2 (bỏ CN)", b == {"after_hours": True, "until": "2026-12-21 07:30:00"}, str(b))
    frappe.db.set_single_value(ds.SETTINGS, {"work_start_time": "22:00:00", "work_end_time": "06:00:00"})
    b = dc.hours_banner(get_datetime("2026-12-18 23:00:00"))
    check("ca đêm 22–06, 23:00: until = 06:00 hôm sau", b == {"after_hours": False, "until": "2026-12-19 06:00:00"}, str(b))
    frappe.db.set_single_value(ds.SETTINGS, {"work_start_time": None, "work_end_time": None})
    check("chưa đặt giờ: không có thanh", dc.hours_banner(now_datetime()) is None)
    r = dc.get_doors()
    with patch.object(ds, "out_of_hours", lambda *a: True), patch.object(dh, "in_work_hours", lambda *a: False):
        frappe.db.set_single_value(ds.SETTINGS, {"buzzer_enabled": 1, "allow_buzzer_mute": 1,
                                                 "work_start_time": "07:30:00", "work_end_time": "22:20:00"})
        check("Buzzer Enabled bật: ngoài giờ alarm true, có nút mute", ds._alarm(now_datetime()) is True
              and ds.buzzer_mute_available() and dc.get_doors()["buzzer_on"] is True)
        frappe.db.set_single_value(ds.SETTINGS, "buzzer_enabled", 0)
        off = dc.get_doors()
        check("Buzzer Enabled tắt: alarm false, không nút mute", ds._alarm(now_datetime()) is False
              and off["buzzer_on"] is False and off["buzzer_mute"] is False)
        check("Buzzer Enabled tắt: mute bị từ chối", raises(dc._require_mute_available, frappe.ValidationError))
        check("Buzzer Enabled tắt: heartbeat trả alarm false",
              ds.report(door_id=ON, state="open", event="heartbeat")["alarm"] is False)
        frappe.db.set_single_value(ds.SETTINGS, {"buzzer_enabled": 1, "work_start_time": None, "work_end_time": None})
    H = ["board_temp", "heap_free_kb", "heap_min_kb", "board_started_at", "reset_reason", "wifi_drops", "health_at"]
    health = lambda: frappe.db.get_value("Door Sensor", ON, H, as_dict=True)
    frappe.db.set_value("Door Sensor", ON, "health_at", None, update_modified=False)
    base = {"door_id": ON, "state": "closed", "event": "heartbeat"}
    check("heartbeat không có health (fw cũ): không đụng gì", ds.report(**base)["ok"] and not health().health_at)
    check("health đúng: 200 ok", ds.report(**base, health={"temp_c": 47.46, "heap_free": 182340, "heap_min": 151200,
                                                          "uptime_s": 3600, "reset": "watchdog", "wifi_drops": 3})["ok"])
    h = health()
    check("health lưu đủ", (h.board_temp, h.heap_free_kb, h.heap_min_kb, h.wifi_drops) == (47.5, 178, 147, 3)
          and h.reset_reason.startswith("Watchdog") and bool(h.health_at), str(dict(h)))
    check("Running Since = now − uptime", abs((now_datetime() - get_datetime(h.board_started_at)).total_seconds() - 3600) < 10)
    for bad in ("x{", [], 5, {"temp_c": "nóng", "heap_free": -1, "uptime_s": True, "reset": 7, "wifi_drops": float("nan")}):
        check(f"health hỏng {str(bad)[:20]}: vẫn ok, giữ số cũ", ds.report(**base, health=bad)["ok"] and health() == h)
    check("health dạng chuỗi JSON + reset lạ", ds.report(**base, health='{"temp_c": 50, "reset": "zz"}')["ok"]
          and health().board_temp == 50 and health().reset_reason == "zz" and health().heap_free_kb == 178)
    check("get_doors có hours + after_hours + pir_buzzer", "hours" in r and r["after_hours"] is False
          and isinstance(r.get("pir_buzzer"), bool))

finally:
    tg.stop()
    day_off.stop()
    frappe.log_error = _orig_log_error
    frappe.set_user("Administrator")
    frappe.db.rollback()
    import os
    for path in ota_paths:          # File rows are rolled back, the files on disk are not
        if os.path.exists(path):
            os.remove(path)
    for k in STATE_KEYS:
        da._state_put(k, None)
    frappe.db.commit()

print(f"\n{ok} PASS / {fail} FAIL")
