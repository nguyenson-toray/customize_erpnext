# -*- coding: utf-8 -*-
"""
ESP32 door sensors: doors that are only watched (open / closed), no lock, no F21.

Each board (ESP32-C6 Super Mini + magnetic sensor) posts its state over Wi-Fi to
`report` below: at once when the door changes (retried every 5 s, always the
latest state), a heartbeat every 60 s, and once at boot. ERPNext never calls the
board. Documentation: network/door/README.md, section "Door sensors (ESP32)".

Contract (the firmware is written against it)

    POST /api/method/customize_erpnext.network.door.sensor.report
    Authorization: token <api_key>:<api_secret>        (user with the Door Sensor role)
    {"door_id": "KHO-01", "state": "open|closed|fault", "event": "boot|change|heartbeat",
     "age_ms": 120, "rssi": -61, "ip": "10.0.1.80", "fw": "1.0.0"}
    -> 200 {"message": {"ok": true, "changed": <bool>}}

OTA (16/12/2026): on a heartbeat of an enabled sensor whose fw differs from
Door Settings > Firmware (OTA) > Target Firmware Version, the answer also carries
    "ota": {"version": "1.0.2", "size": <bytes>, "md5": "<hex>",
            "url": "https://.../api/method/customize_erpnext.network.door.sensor.firmware?version=1.0.2"}
The board downloads it with the same Authorization header (`firmware` below,
GET, answers the .bin + header x-MD5). The file is Private: the build holds the
Wi-Fi password and the token, and /files/ is public. A board that rolled back
from a version skips it (firmware side); the server offers it as long as the
target says so.

Buzzer (17/12/2026): every heartbeat and change answer of an enabled sensor
carries "alarm": true outside working hours (false while muted from /door_control,
Door Sensor.buzzer_muted_until) (Door Settings hours; Sundays and holidays of
the company Holiday List all day -- see hours.py), false inside. The board sounds
its buzzer only while the door is open and the last alarm was true; no field
(old server) = never sound. boot answers are unchanged. While the buzzer sounds the
board sends a heartbeat every 10 s (to pick up a mute sooner): nothing here
throttles reports (no rate limit in nginx / Frappe for this method).

Board identity by MAC + PIR (17/12/2026, firmware release 1.0.0+ -- the numbering restarted at the
first release; the 16/12 test builds sent door_id only -- one firmware for every board):
    {"mac": "AA:BB:CC:DD:EE:FF", "state": ..., "event": "boot|change|heartbeat|motion",
     "pir_slot": 1,                      (event motion: PIR input 1..3 that saw motion)
     "pir": {"1": false, "3": true},     (heartbeat, required: every enabled slot)
     ...}                                 door_id optional (old firmware sends only door_id)
The Door Sensor is found by board_mac; a report with door_id + mac binds the MAC to
that Door Sensor when it has none yet (the existing board moves over with its
history). An unknown MAC is added disabled as "c6-ddeeff" (last 3 bytes).
Every answer of a known board carries "door_id" (its Door Sensor name); boot and
heartbeat answers carry "pirs": [enabled slots] and "pir_buzzer": bool (Door
Settings > Motion Sounds the Buzzer); motion answers carry "alarm" like change.
Standard pin map of every board: BOARD_PINS / PIR_GPIO below.
Motion inside working hours only updates Door Sensor PIR.last_motion; outside it
also writes a Door Sensor Event (state "motion", at most one per PIR per minute)
that alerts.tick turns into a Telegram line.

Board health (19/12/2026, firmware 1.2.0+), optional, in boot and heartbeat:
    "health": {"temp_c": 47.5, "heap_free": 182340, "heap_min": 151200,   (bytes)
               "uptime_s": 86400, "reset": "power_on", "wifi_drops": 3}
Shown in Door Sensor > Board Health. A missing or odd value is skipped, never an error.

The board treats anything but HTTP 200 as a failure and sends again, so every
report that was handled -- duplicates, a disabled sensor, an unknown door_id --
answers 200. Errors only for: not authenticated, not permitted, invalid data.

Unknown door_id (decision 02/11/2026): the sensor is added as a Door Sensor with
enabled = 0 and logged once (Error Log "Door Sensor"); the board gets 200 with
ok = false. An admin only ticks Enabled (and types the Location) to accept it.
Throwing instead would make the board resend every 5 s forever and fill the
Error Log. At most MAX_PENDING disabled sensors are created this way; above that
the report is refused (protects against a leaked key inventing door_ids).

Alerts are NOT sent from here (the request must stay fast): alerts.tick reads
Door Sensor Event + Door Sensor (see alerts.py). This module imports nothing
from control.py / alerts.py, both import it.
"""

import hashlib
import re
from datetime import timedelta
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, get_url, now_datetime
from frappe.utils.synchronization import filelock

ROLE = "Door Sensor"
STATES = ("open", "closed", "fault")
EVENTS = ("boot", "change", "heartbeat", "motion")
MAX_AGE_MS = 24 * 3600 * 1000        # a larger age_ms is treated as 0 (clock / firmware bug)
SENSOR_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
MAX_PENDING = 20                     # disabled Door Sensors before unknown door_ids are refused
LOCK_TIMEOUT_S = 10
DEFAULT_OFFLINE_MINUTES = 5
SETTINGS = "Door Settings"
FIRMWARE_PATH = "/api/method/customize_erpnext.network.door.sensor.firmware"
MAC_HEX_RE = re.compile(r"^[0-9A-F]{12}$")
# Standard pin map of every ESP32-C6 door board (one firmware for all; firmware HANDOFF.md)
# LEDs: 18 green = door closed, 19 red = door open, 20 blue = Wi-Fi / ERP status, 11 white = PIR motion (fw 1.2.0)
BOARD_PINS = {"door": 2, "led_closed": 18, "led_open": 19, "led_status": 20, "led_motion": 11, "buzzer": 10}
PIR_GPIO = {1: 21, 2: 22, 3: 23}
MOTION_EVENT_GAP_S = 50              # at most one Door Sensor Event per PIR per minute
MOTION_RECENT_S = 120                # safety net: "Motion" on the page needs a motion this recent


# ---------------------------------------------------------------------------
# endpoint
# ---------------------------------------------------------------------------

@frappe.whitelist(methods=["POST"])
def report(door_id=None, state=None, event=None, age_ms=0, rssi=None, ip=None, fw=None, mac=None, pir_slot=None,
           pir=None, health=None, **kwargs):
    """State report of one ESP32 door sensor. See the module docstring for the contract."""
    frappe.only_for(ROLE)

    door_id = str(door_id or "").strip()
    mac = _mac(mac)
    state = str(state or "").strip().lower()
    event = str(event or "").strip().lower()
    if door_id and not SENSOR_ID_RE.match(door_id):
        frappe.throw(_("Invalid door_id: letters, digits, '.', '_' and '-' only, at most 32"))
    if not door_id and not mac:
        frappe.throw(_("door_id or mac is required"))
    if state not in STATES:
        frappe.throw(_("Invalid state {0}: expected open, closed or fault").format(repr(state)[:40]))
    if event not in EVENTS:
        frappe.throw(_("Invalid event {0}: expected boot, change, heartbeat or motion").format(repr(event)[:40]))
    slot = cint(pir_slot) if event == "motion" else None
    if event == "motion" and slot not in PIR_GPIO:
        frappe.throw(_("Invalid pir_slot {0}: expected 1, 2 or 3").format(repr(str(pir_slot))[:40]))
    snapshot = _pir_snapshot(pir)
    age = _age_ms(age_ms)

    now = now_datetime()
    diag = {
        "last_seen": now,
        "sensor_ip": str(ip or "").strip()[:45] or None,
        "sensor_fw": str(fw or "").strip()[:32] or None,
    }
    if rssi not in (None, ""):
        diag["sensor_rssi"] = cint(rssi)       # Int column is NOT NULL: no value = keep the last one
    diag.update(_health(health, now))

    # two reports of one board may overlap (a retry while the next change goes out)
    with filelock(_lock_name(mac or door_id), timeout=LOCK_TIMEOUT_S):
        row = _find_sensor(door_id, mac)
        if not row:
            name = _add_unknown(door_id, mac, state, diag)
            return {"ok": False, "changed": False, "door_id": name,
                    "reason": "unknown board, added disabled for approval"}
        if mac and not row.board_mac:
            diag["board_mac"] = mac        # MAC firmware on a board known by door_id: bind it
        if not row.enabled:
            frappe.db.set_value("Door Sensor", row.name, diag, update_modified=False)
            return {"ok": False, "changed": False, "door_id": row.name, "reason": "disabled"}

        previous = row.last_state or "unknown"
        changed = state != previous
        if changed:
            at = now - timedelta(milliseconds=age)
            diag.update(last_state=state, last_state_change=at)
            frappe.get_doc({
                "doctype": "Door Sensor Event",
                "door_sensor": row.name,
                "state": state,
                "previous_state": previous,
                "event_time": at,
                "event": event,
                "received_at": now,
            }).insert(ignore_permissions=True)
        frappe.db.set_value("Door Sensor", row.name, diag, update_modified=False)

        pirs = _pir_rows(row.name)
        if slot or snapshot:
            outside = out_of_hours(now)
            if slot:
                _pir_seen(row.name, pirs.get(slot), True, now - timedelta(milliseconds=age), now, event, outside)
            for n, moving in snapshot.items():
                if n != slot:
                    _pir_seen(row.name, pirs.get(n), moving, now, now, event, outside)

    out = {"ok": True, "changed": changed, "door_id": row.name}
    if event in ("heartbeat", "change", "motion"):
        out["alarm"] = _alarm(now, row.buzzer_muted_until)
    if event in ("boot", "heartbeat"):
        out["pirs"] = sorted(pirs)
        out["pir_buzzer"] = bool(frappe.db.get_single_value(SETTINGS, "pir_motion_buzzer"))
    if event == "heartbeat" and (ota := _ota_offer(diag["sensor_fw"])):
        out["ota"] = ota
    return out


def _mac(value):
    """'aa:bb:cc:dd:ee:ff' / 'AA-BB-…' / 'aabbcc…' -> 'AA:BB:CC:DD:EE:FF'; None when empty."""
    raw = re.sub(r"[:\-\s]", "", str(value or "")).upper()
    if not raw:
        return None
    if not MAC_HEX_RE.match(raw):
        frappe.throw(_("Invalid mac: expected 6 bytes like AA:BB:CC:DD:EE:FF"))
    return ":".join(raw[i:i + 2] for i in range(0, 12, 2))


def _find_sensor(door_id, mac):
    fields = ["name", "enabled", "last_state", "buzzer_muted_until", "board_mac"]
    if mac:
        row = frappe.db.get_value("Door Sensor", {"board_mac": mac}, fields, as_dict=True)
        if row:
            return row
    if door_id:
        row = frappe.db.get_value("Door Sensor", door_id, fields, as_dict=True)
        # a Door Sensor already bound to ANOTHER board: this one is new (two boards
        # flashed with the same door_id must not share one record)
        if row and not (mac and row.board_mac):
            return row
    return None


RESET_REASONS = {"power_on": "Power on", "brownout": "Brownout (supply voltage dropped)", "watchdog": "Watchdog (board hung)",
                 "panic": "Crash (firmware error)", "software": "Software restart (OTA or firmware)", "other": "Other"}


def _health(value, now):
    """"health" of a boot / heartbeat -> Door Sensor fields; odd or missing values are left out
    (an error would make the board resend its report forever)."""
    if isinstance(value, str):
        try:
            value = frappe.parse_json(value)
        except Exception:
            return {}
    if not isinstance(value, dict):
        return {}

    def number(key, low, high):
        raw = value.get(key)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not low <= raw <= high:
            return None         # also NaN: every comparison with it is False
        return raw

    out = {}
    if (temp := number("temp_c", -40, 150)) is not None:
        out["board_temp"] = round(temp, 1)
    for key, field in (("heap_free", "heap_free_kb"), ("heap_min", "heap_min_kb")):
        if (size := number(key, 0, 2**30)) is not None:
            out[field] = int(size // 1024)
    if (uptime := number("uptime_s", 0, 10 * 365 * 86400)) is not None:
        out["board_started_at"] = (now - timedelta(seconds=int(uptime))).replace(microsecond=0)
    if (drops := number("wifi_drops", 0, 2**31 - 1)) is not None:
        out["wifi_drops"] = int(drops)
    reason = value.get("reset")
    if isinstance(reason, str) and reason.strip():
        reason = reason.strip().lower()[:40]
        out["reset_reason"] = RESET_REASONS.get(reason, reason)
    if out:
        out["health_at"] = now
    return out


def _pir_snapshot(value):
    """heartbeat "pir": {"1": false, "3": true} -> {1: False, 3: True}; anything odd is ignored
    (an error would make the board resend its heartbeat forever)."""
    if value in (None, ""):
        return {}
    if isinstance(value, str):
        try:
            value = frappe.parse_json(value)
        except Exception:
            return {}
    if not isinstance(value, dict):
        return {}
    out = {}
    for key, moving in value.items():
        n = cint(key) if str(key).strip().isdigit() else 0
        if n in PIR_GPIO:
            out[n] = moving is True or str(moving).strip().lower() in ("1", "true", "motion")
    return out


def _pir_rows(sensor):
    """Enabled PIRs of a sensor: {slot: row}."""
    rows = frappe.db.sql(
        """select name, slot, location, last_state, last_motion from `tabDoor Sensor PIR`
        where parenttype = 'Door Sensor' and parentfield = 'pirs' and parent = %s and enabled = 1""",
        sensor, as_dict=True,
    )
    return {cint(r.slot): r for r in rows if cint(r.slot) in PIR_GPIO}


def _pir_seen(sensor, pir, moving, at, now, event, outside):
    """One reading of one PIR (None = slot not configured / disabled: ignored)."""
    if not pir:
        return
    if not moving:
        if pir.last_state != "idle":
            frappe.db.set_value("Door Sensor PIR", pir.name, "last_state", "idle", update_modified=False)
        return
    frappe.db.set_value("Door Sensor PIR", pir.name, {"last_state": "motion", "last_motion": at},
                        update_modified=False)
    if not outside:
        return              # working hours: people move around, nothing is logged
    slot = cint(pir.slot)
    recent = frappe.db.sql(
        """select 1 from `tabDoor Sensor Event` where door_sensor = %s and state = 'motion' and pir_slot = %s
        and event_time > %s limit 1""",
        (sensor, slot, at - timedelta(seconds=MOTION_EVENT_GAP_S)),
    )
    if recent:
        return
    frappe.get_doc({
        "doctype": "Door Sensor Event",
        "door_sensor": sensor,
        "state": "motion",
        "event_time": at,
        "event": "motion" if event == "motion" else event,
        "received_at": now,
        "pir_slot": slot,
        "pir_location": pir.location,
    }).insert(ignore_permissions=True)


def out_of_hours(now):
    """Outside working hours (Door Settings hours; Sundays / holidays nobody checked in
    on). Hours never set: False (nothing sounds, nothing is logged)."""
    from customize_erpnext.network.door import hours

    start, end = (frappe.db.get_single_value(SETTINGS, f) for f in ("work_start_time", "work_end_time"))
    if not (start and end):
        return False
    return not hours.in_work_hours(now, start, end)


def _alarm(now, muted_until=None):
    """Buzzer flag: True outside working hours (Door Settings hours, Sundays and holidays
    all day), the same rule as the Telegram "after hours" alerts. False while the buzzer
    of this board is muted from /door_control (Door Sensor.buzzer_muted_until), and always
    False with Door Settings > Buzzer Enabled off."""
    if not buzzer_enabled():
        return False
    if is_muted(muted_until, now) and frappe.db.get_single_value(SETTINGS, "allow_buzzer_mute"):
        return False
    return out_of_hours(now)


@frappe.whitelist(methods=["GET"])
def firmware(version=None):
    """The .bin offered in report()'s "ota" -- only the current target version."""
    frappe.only_for(ROLE)
    target = _ota_settings()
    if not target.target_firmware_version or not target.firmware_file \
            or str(version or "").strip() != target.target_firmware_version:
        raise frappe.DoesNotExistError(_("Firmware {0} is not offered").format(repr(str(version or ""))[:40]))

    from customize_erpnext.network.doctype.door_settings.door_settings import firmware_bytes

    data = firmware_bytes(target.firmware_file)
    frappe.local.response.update(type="binary", filename=f"door-sensor-{target.target_firmware_version}.bin",
                                 filecontent=data)
    frappe.local.response_headers["x-MD5"] = hashlib.md5(data).hexdigest()
    frappe.local.response_headers["Cache-Control"] = "no-store"


def _ota_settings():
    rows = frappe.db.get_values_from_single(
        ["target_firmware_version", "firmware_file", "firmware_size", "firmware_md5"], None, SETTINGS, as_dict=True
    )
    return rows[0] if rows else frappe._dict()     # never saved: no row in tabSingles


def _ota_offer(fw):
    """{"version", "url", "size", "md5"} when the board should update, else None."""
    if not fw:
        return None
    target = _ota_settings()
    version = target.target_firmware_version
    if not version or not target.firmware_file or version == fw:
        return None
    return {
        "version": version,
        "url": get_url(f"{FIRMWARE_PATH}?version={quote(version)}"),
        "size": cint(target.firmware_size),
        "md5": target.firmware_md5,
    }


def _age_ms(value):
    try:
        age = int(float(value or 0))
    except (TypeError, ValueError):
        frappe.throw(_("Invalid age_ms: expected a whole number of milliseconds"))
    return age if 0 <= age <= MAX_AGE_MS else 0


def _lock_name(door_id):
    return "door_sensor_" + hashlib.md5(door_id.lower().encode()).hexdigest()[:12]


def _add_unknown(door_id, mac, state, diag):
    who = f"MAC {mac}" if mac else f"door_id {door_id!r}"
    if frappe.db.count("Door Sensor", {"enabled": 0}) >= MAX_PENDING:
        frappe.log_error(title="Door Sensor", message=f"Report from unknown {who} refused: "
                         f"{MAX_PENDING} disabled Door Sensors already wait for approval")
        frappe.throw(_("Unknown board {0}: too many sensors are waiting for approval").format(who))
    sensor_id = door_id
    if mac:
        raw = mac.replace(":", "").lower()
        sensor_id = f"c6-{raw[-6:]}"
        if frappe.db.exists("Door Sensor", sensor_id):
            sensor_id = f"c6-{raw}"
    doc = frappe.get_doc({
        "doctype": "Door Sensor",
        "sensor_id": sensor_id,
        "board_mac": mac,
        "enabled": 0,
        "send_door_alerts": 1,
        "note": _("Added automatically on {0}: a new board reported ({1}). Type the Location and tick Enabled to "
                  "accept it.").format(frappe.utils.format_datetime(diag["last_seen"]), who),
    })
    try:
        doc.insert(ignore_permissions=True)
    except frappe.ValidationError as e:
        # e.g. the id is the Device Name of an F21 door: refuse, the board config is wrong
        frappe.log_error(title="Door Sensor", message=f"Report from {who} refused: {e}")
        raise
    frappe.db.set_value("Door Sensor", doc.name, diag, update_modified=False)
    frappe.log_error(title="Door Sensor", message=f"Unknown {who} (state {state}, IP {diag['sensor_ip']}, "
                     f"fw {diag['sensor_fw']}): added as disabled Door Sensor {doc.name}. Tick Enabled to accept it.")
    return doc.name


# ---------------------------------------------------------------------------
# reading (shared by control.py and alerts.py; no permission check here)
# ---------------------------------------------------------------------------

def offline_after_minutes():
    """A sensor is offline once nothing was received for this long (Door Settings)."""
    value = cint(frappe.db.get_single_value("Door Settings", "offline_after_minutes"))
    return value if value > 0 else DEFAULT_OFFLINE_MINUTES


def is_muted(muted_until, now=None):
    return bool(muted_until and get_datetime(muted_until) > (now or now_datetime()))


def buzzer_enabled():
    """Door Settings > Buzzer Enabled (user 19/12/2026): off = no board ever sounds."""
    return bool(frappe.db.get_single_value(SETTINGS, "buzzer_enabled"))


def buzzer_mute_available(now=None):
    """Mute buttons of /door_control: Door Settings > Allow Muting Buzzers, and only outside
    working hours (inside them alarm is false anyway: doors may be opened, nothing sounds)."""
    from customize_erpnext.network.door import hours

    if not buzzer_enabled() or not frappe.db.get_single_value(SETTINGS, "allow_buzzer_mute"):
        return False
    start, end = (frappe.db.get_single_value(SETTINGS, f) for f in ("work_start_time", "work_end_time"))
    if not (start and end):
        return False
    return not hours.in_work_hours(now or now_datetime(), start, end)


def get_sensors(enabled_only=True):
    filters = {"enabled": 1} if enabled_only else {}
    return frappe.get_all(
        "Door Sensor",
        filters=filters,
        fields=["name", "location", "enabled", "send_door_alerts", "last_state", "last_state_change",
                "last_seen", "sensor_ip", "sensor_rssi", "sensor_fw", "buzzer_muted_until", "buzzer_muted_by",
                "board_temp", "health_at"],
        order_by="location asc, name asc",
    )


def is_online(sensor, now=None, minutes=None):
    if not sensor.last_seen:
        return False
    now = now or now_datetime()
    minutes = minutes or offline_after_minutes()
    return now - get_datetime(sensor.last_seen) <= timedelta(minutes=minutes)


def label(sensor):
    return sensor.location or sensor.name


def mark_unknown(name, last_seen):
    """Offline: the last state is no longer known. Conditional on last_seen so a report
    that arrived meanwhile is never overwritten."""
    frappe.db.sql(
        """update `tabDoor Sensor` set last_state = 'unknown'
        where name = %s and last_state != 'unknown' and (last_seen <=> %s)""",
        (name, last_seen),
    )


def page_cards(show_ip=False):
    """Enabled sensors as /door_control cards (kind "sensor"), shaped like the door payload."""
    now = now_datetime()
    minutes = offline_after_minutes()
    cards = []
    sensors = get_sensors()
    pirs = _page_pirs([s.name for s in sensors], now)
    for s in sensors:
        online = is_online(s, now, minutes)
        state = s.last_state if online else None
        cards.append({
            "kind": "sensor",
            "device_name": s.name,
            "location": s.location or "",
            "ip_address": (s.sensor_ip or "") if show_ip else "",
            "online": online,
            "sensor": state if state in ("open", "closed") else None,
            "fault": state == "fault",
            "has_door_sensor": True,
            "last_seen": str(s.last_seen) if s.last_seen else None,
            "last_state_change": str(s.last_state_change) if s.last_state_change else None,
            "rssi": s.sensor_rssi,
            "buzzer_muted_until": str(s.buzzer_muted_until) if is_muted(s.buzzer_muted_until, now) else None,
            "buzzer_muted_by": (frappe.utils.get_fullname(s.buzzer_muted_by) if s.buzzer_muted_by else "")
            if is_muted(s.buzzer_muted_until, now) else "",
            "pirs": pirs.get(s.name, []),
            "can_unlock": False,
            "allow_hold_close": False,
            "unlock_seconds": 0,
            "open_remaining": 0,
            "hold": False,
            "last": None,
        })
    return cards


def _page_pirs(names, now):
    """Enabled PIRs per sensor for the page. motion = the board's last word was "motion"
    (an idle heartbeat ends it at once, user 17/12/2026) and, as a safety net for a board
    that stopped sending "pir", the last motion is at most MOTION_RECENT_S old."""
    if not names:
        return {}
    rows = frappe.db.sql(
        """select parent, slot, location, last_state, last_motion from `tabDoor Sensor PIR`
        where parenttype = 'Door Sensor' and parentfield = 'pirs' and parent in %(names)s and enabled = 1
        order by parent, slot""",
        {"names": list(names)}, as_dict=True,
    )
    out = {}
    for r in rows:
        recent = bool(r.last_state == "motion" and r.last_motion
                      and (now - get_datetime(r.last_motion)).total_seconds() <= MOTION_RECENT_S)
        out.setdefault(r.parent, []).append({
            "slot": cint(r.slot), "location": r.location or "", "motion": recent,
            "last_motion": str(r.last_motion) if r.last_motion else None,
        })
    return out


def timeline_events(names, limit):
    """Newest door state changes and newest motion events, each up to `limit`: a night of
    motion (up to one event per PIR per minute) must not push the door events out of the log."""
    if not names:
        return []
    rows = []
    for where in ("state <> 'motion'", "state = 'motion'"):
        rows += frappe.db.sql(
            f"""select door_sensor, state, previous_state, event_time, pir_location
            from `tabDoor Sensor Event` where door_sensor in %(names)s and {where}
            order by event_time desc limit %(limit)s""",
            {"names": list(names), "limit": limit},
            as_dict=True,
        )
    return [
        {
            "kind": "sensor",
            "timestamp": r.event_time,
            "device_name": r.door_sensor,
            "state": r.state,
            "previous_state": r.previous_state,
            "pir_location": r.pir_location or "",
            "who": r.state,
        }
        for r in rows
    ]
