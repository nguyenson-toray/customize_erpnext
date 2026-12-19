"""ERPNext -> MongoDB: push one Overtime Registration into the legacy OtRegister.

Form button and list button "Confirm Approved OT" (System Manager / HR Manager / HR User / CnB).
- One MongoDB document per row, requestNo = the registration name (OTR-...).
- Re-sync replaces: every document with that requestNo is deleted first.
- Registrations that came FROM MongoDB (row reason "Request number: ...") are
  refused, otherwise the legacy system would get the request twice.
- The reverse sync (network/biometric/mongodb_sync.py) skips requestNo "OTR-"
  so a pushed registration is never pulled back as a new one.
"""

import re
from datetime import datetime

import frappe
from frappe import _
from frappe.utils import flt, format_datetime, get_fullname, getdate

from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import row_ot_hours
from customize_erpnext.network.biometric.mongodb_sync import _get_mongo

# Admin / HR / CnB (CnB added 08/12/2026). Keep in step with CONFIRM_ROLES in overtime_registration_list.js
SYNC_ROLES = ("System Manager", "HR Manager", "HR User", "CnB")


def _hhmm(value):
    """Time / timedelta / 'H:MM:SS' -> 'HH:MM' (the legacy format)."""
    if hasattr(value, "total_seconds"):
        minutes = int(value.total_seconds()) // 60
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    parts = str(value).split(":")
    return f"{int(parts[0]):02d}:{int(parts[1]):02d}"


def _as_mongo_date(value):
    # The legacy MongoDB stores local midnight labeled as UTC (naive datetime)
    d = getdate(value)
    return datetime(d.year, d.month, d.day)


def _is_from_mongodb(doc):
    """Imported by the MongoDB -> ERPNext OT sync: every row's reason carries
    "Request number: ..." (registrations created in ERPNext never do)."""
    from customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules import (
        is_legacy_import,
    )
    return is_legacy_import(doc)


def _skip_reason(doc):
    """Why this registration cannot be pushed to MongoDB, or None."""
    if doc.docstatus == 2:
        return _("Cancelled registrations cannot be synced to MongoDB.")
    if _is_from_mongodb(doc):
        return _("This registration was imported from MongoDB and cannot be synced back.")
    if not _build_records(doc):
        return _("No complete rows (employee, date, begin and end time) to sync.")
    return None


def _build_records(doc):
    request_date = _as_mongo_date(doc.request_date or doc.creation)
    return [
        {
            "requestNo": doc.name,
            "requestDate": request_date,
            "otDate": _as_mongo_date(row.date),
            "otTimeBegin": _hhmm(row.begin_time),
            "otTimeEnd": _hhmm(row.end_time),
            "empId": row.employee,
            "name": row.employee_name or "",
        }
        for row in doc.ot_employees
        if row.employee and row.date and row.begin_time and row.end_time
    ]


# Timeline comment written by _push (translated in locale/vi.po)
CONFIRM_MSG = "Confirmed approved registration ({0} row(s))"
CONFIRM_MSG_AGAIN = "Confirmed approved registration again ({0} row(s))"


def _push(collection, doc):
    """Replace this registration's rows in MongoDB; returns (inserted, deleted)."""
    records = _build_records(doc)
    deleted = collection.delete_many({"requestNo": doc.name}).deleted_count
    collection.insert_many(records)
    # confirm_approved_by: who clicked "Confirm Approved OT" (form or list), user 08/12/2026
    frappe.db.set_value("Overtime Registration", doc.name,
                        {"synced_to_mongodb": 1, "confirm_approved_by": frappe.session.user}, update_modified=False)
    # Activity wording = what the user did, not the MongoDB mechanics (user 09/12/2026).
    # The comment is also the "pushed" marker read by _was_synced -> keep the two in step.
    msg = _(CONFIRM_MSG_AGAIN) if deleted else _(CONFIRM_MSG)
    doc.add_comment("Info", msg.format(len(records)))
    return len(records), deleted


def _collection(db):
    return db[frappe.conf.get("biometric_mongodb_ot_collection", "OtRegister")]


@frappe.whitelist()
def sync_to_mongodb(name):
    frappe.only_for(SYNC_ROLES)
    doc = frappe.get_doc("Overtime Registration", name)
    doc.check_permission("read")

    reason = _skip_reason(doc)
    if reason:
        frappe.throw(reason)

    client, db = _get_mongo()
    try:
        inserted, deleted = _push(_collection(db), doc)
    finally:
        client.close()
    return {"inserted": inserted, "deleted": deleted}


MAX_BULK = 200


@frappe.whitelist()
def sync_many_to_mongodb(names, dry_run=1):
    """List view "Sync to MongoDB" (selected registrations).

    dry_run=1: only classify -> {"ready": [{name, rows, synced_before, group, employees}], "skipped": [{name, reason, missing?}]}
    (missing: "deleted" / "unknown" ID)
    dry_run=0: push the ready ones -> adds "synced": [{name, inserted, deleted}], "failed": [{name, error}]
    Same rules as the form button: registrations imported from MongoDB, cancelled
    ones and ones without a complete row are skipped, never pushed.
    """
    frappe.only_for(SYNC_ROLES)
    names = frappe.parse_json(names) if isinstance(names, str) else (names or [])
    names = list(dict.fromkeys(names))
    if not names:
        frappe.throw(_("Select at least one registration."))
    if len(names) > MAX_BULK:
        frappe.throw(_("Select at most {0} registrations at a time.").format(MAX_BULK))

    ready, skipped = [], []
    for name in names:
        if not frappe.db.exists("Overtime Registration", name):
            skipped.append(_missing_entry(name))
            continue
        doc = frappe.get_doc("Overtime Registration", name)
        if not doc.has_permission("read"):
            skipped.append({"name": name, "reason": _("No permission")})
            continue
        reason = _skip_reason(doc)
        if reason:
            skipped.append({"name": name, "reason": reason})
        else:
            ready.append(doc)

    result = {
        "ready": [_ready_entry(d) for d in ready],
        "skipped": skipped,
    }
    if frappe.utils.cint(dry_run) or not ready:
        return result

    synced, failed = [], []
    client, db = _get_mongo()
    try:
        collection = _collection(db)
        for doc in ready:
            try:
                inserted, deleted = _push(collection, doc)
                frappe.db.commit()  # keep the "Synced" comment of every pushed registration
                synced.append({"name": doc.name, "inserted": inserted, "deleted": deleted})
            except Exception as e:
                frappe.db.rollback()
                failed.append({"name": doc.name, "error": str(e)})
    finally:
        client.close()
    result.update({"synced": synced, "failed": failed})
    return result


def _last_deletion(name):
    """Latest deletion (not restored) of an Overtime Registration with this ID."""
    return frappe.db.get_value(
        "Deleted Document",
        {"deleted_doctype": "Overtime Registration", "deleted_name": name, "restored": 0},
        ["owner", "creation"],
        as_dict=True,
        order_by="creation desc",
    )


def _when_who(deletion):
    return format_datetime(deletion.creation, "dd/MM/yyyy HH:mm"), get_fullname(deletion.owner)


def _missing_entry(name):
    """Skipped entry of an ID that is not in the system: deleted (e.g. after it was printed) or unknown."""
    deletion = _last_deletion(name)
    if deletion:
        return {"name": name, "missing": "deleted",
                "reason": _("Deleted on {0} by {1}").format(*_when_who(deletion))}
    return {"name": name, "missing": "unknown", "reason": _("Not found")}


def _ready_entry(doc):
    # No "this ID belonged to a deleted registration" note (user 08/12/2026: not needed)
    # Group + employee count shown in the Confirm Approved OT list (user 08/12/2026): the
    # registration's Group, else the rows' groups; employees counted from the rows (the doc's
    # total_employees field is no longer maintained)
    rows = doc.get("ot_employees") or []
    groups = list(dict.fromkeys(r.group for r in rows if r.group))
    return {
        "name": doc.name,
        "rows": len(_build_records(doc)),
        # total OT hours of the rows that are synced (user 10/12/2026: shown instead of the row count)
        "hours": flt(sum(
            row_ot_hours(r.date, r.begin_time, r.end_time)
            for r in rows if r.employee and r.date and r.begin_time and r.end_time
        ), 2),
        "synced_before": bool(_was_synced(doc.name)),
        "group": doc.get("request_by_group") or ", ".join(groups),
        "employees": len({r.employee for r in rows if r.employee}),
    }


def _confirm_comment_prefixes():
    """Start of the _push comment as stored: it is saved in the language of the user who
    confirmed (en / vi), so match every wording. Changing the vi.po text of CONFIRM_MSG*
    stops old Vietnamese comments from matching -> add the old prefix here."""
    prefixes = set()
    for msg in (CONFIRM_MSG, CONFIRM_MSG_AGAIN):
        for lang in ("en", "vi", frappe.local.lang):
            prefixes.add(_(msg, lang=lang).split("{0}")[0])
    return prefixes


def _was_synced(name):
    # Marker = the timeline comment written by _push ("Synced ... to MongoDB" before
    # 09/12/2026, "Confirmed approved registration ..." since). synced_to_mongodb cannot
    # be used: it is reset when rows change although MongoDB still holds the old rows.
    # Only pushed registrations touch MongoDB, so cancel/delete of the others still
    # works while MongoDB is down.
    patterns = ["%MongoDB%"] + [p.replace("%", "\\%").replace("_", "\\_") + "%"
                                for p in _confirm_comment_prefixes()]
    for pattern in patterns:
        if frappe.db.exists("Comment", {
            "reference_doctype": "Overtime Registration",
            "reference_name": name,
            "comment_type": "Info",
            "content": ["like", pattern],
        }):
            return True
    return False


def remove_from_mongodb(doc, method=None):
    """doc_events on_cancel / on_trash: drop the rows pushed by sync_to_mongodb.

    Raises when MongoDB is unreachable so the cancel/delete is rolled back
    instead of leaving OT the legacy system would still count.
    """
    if not _was_synced(doc.name):
        return
    try:
        client, db = _get_mongo()
    except Exception as e:
        frappe.throw(_("Cannot reach MongoDB to remove this registration's OT, so it was not cancelled/deleted. Please try again later. ({0})").format(e))
    try:
        deleted = _collection(db).delete_many({"requestNo": doc.name}).deleted_count
    finally:
        client.close()
    if method == "on_cancel":
        frappe.db.set_value("Overtime Registration", doc.name,
                            {"synced_to_mongodb": 0, "confirm_approved_by": None}, update_modified=False)
        doc.add_comment("Info", _("Removed {0} row(s) from MongoDB").format(deleted))


MAX_COMPARE_DAYS = 62


def _request_no_created(request_no):
    """Creation time of a MongoDB request: legacy numbers carry it
    (V4-20261205075944[-1] -> 2026-12-05 07:59:44); "OTR-..." were pushed from
    ERPNext -> that registration's creation."""
    m = re.search(r"(\d{14})", request_no or "")
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d%H%M%S").strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if (request_no or "").startswith("OTR-"):
        created = frappe.db.get_value("Overtime Registration", request_no, "creation")
        return str(created)[:19] if created else None
    return None


@frappe.whitelist()
def compare_with_mongodb(from_date, to_date):
    """List view "Compare with MongoDB": OT rows of ERPNext vs OtRegister for a date range.

    Compared per (employee, date) on the set of time slots (begin-end); cancelled
    registrations are left out. Returns the (employee, date) pairs that differ:
    kind = "erp_only" | "mongo_only" | "time_diff", each side listing its slots
    with the ERPNext registration / MongoDB requestNo. Identical duplicate rows in
    MongoDB count once, and legacy 0-hour rows (begin >= end, never imported) are
    only counted, not compared.
    Administrator only.
    """
    if frappe.session.user != "Administrator":
        frappe.throw(_("Only Administrator can compare with MongoDB."), frappe.PermissionError)
    d_from, d_to = getdate(from_date), getdate(to_date)
    if d_from > d_to:
        frappe.throw(_("From Date must be before To Date."))
    if (d_to - d_from).days + 1 > MAX_COMPARE_DAYS:
        frappe.throw(_("Choose at most {0} days.").format(MAX_COMPARE_DAYS))

    marker = "Request number:"
    erp_rows = frappe.db.sql("""
        SELECT d.employee, d.employee_name, d.date, d.begin_time, d.end_time, d.reason,
            p.name AS registration, p.synced_to_mongodb, p.creation
        FROM `tabOvertime Registration Detail` d
        JOIN `tabOvertime Registration` p ON p.name = d.parent
        WHERE p.docstatus < 2 AND d.date BETWEEN %(from)s AND %(to)s
            AND d.employee IS NOT NULL AND d.begin_time IS NOT NULL AND d.end_time IS NOT NULL
    """, {"from": d_from, "to": d_to}, as_dict=1)

    client, db = _get_mongo()
    try:
        mongo_rows = list(_collection(db).find(
            {"otDate": {"$gte": _as_mongo_date(d_from),
                        "$lt": _as_mongo_date(frappe.utils.add_days(d_to, 1))}},
            {"_id": 0, "requestNo": 1, "otDate": 1, "otTimeBegin": 1, "otTimeEnd": 1,
             "empId": 1, "name": 1},
        ))
    finally:
        client.close()

    names = {}
    # (employee, date) -> {(begin, end): [source, ...]}
    erp, mongo = {}, {}
    for r in erp_rows:
        key = (r.employee, str(r.date))
        names.setdefault(r.employee, r.employee_name or "")
        imported = marker in (r.reason or "")
        source = {
            "ref": r.registration,
            "request_no": r.reason.split(marker, 1)[1].strip() if imported else None,
            "synced": bool(r.synced_to_mongodb),
            "created": str(r.creation)[:19],
        }
        erp.setdefault(key, {}).setdefault((_hhmm(r.begin_time), _hhmm(r.end_time)), []).append(source)

    zero_hour = 0
    for r in mongo_rows:
        ot_date, emp = r.get("otDate"), r.get("empId")
        if not isinstance(ot_date, datetime) or not emp:
            continue
        try:
            slot = (_hhmm(r.get("otTimeBegin")), _hhmm(r.get("otTimeEnd")))
        except (ValueError, IndexError):
            continue
        if slot[0] >= slot[1]:
            zero_hour += 1
            continue
        key = (str(emp), ot_date.strftime("%Y-%m-%d"))
        names.setdefault(key[0], r.get("name") or "")
        refs = mongo.setdefault(key, {}).setdefault(slot, [])
        request_no = str(r.get("requestNo") or "")
        if request_no not in [s["ref"] for s in refs]:
            refs.append({"ref": request_no, "created": _request_no_created(request_no)})

    def slots(side, key):
        return [{"begin": b, "end": e, "sources": src}
                for (b, e), src in sorted(side.get(key, {}).items())]

    diffs = []
    for key in erp.keys() | mongo.keys():
        e_slots, m_slots = set(erp.get(key, {})), set(mongo.get(key, {}))
        if e_slots == m_slots:
            continue
        kind = "time_diff" if e_slots and m_slots else ("erp_only" if e_slots else "mongo_only")
        diffs.append({
            "kind": kind,
            "employee": key[0],
            "employee_name": names.get(key[0], ""),
            "date": key[1],
            "erp": slots(erp, key),
            "mongo": slots(mongo, key),
        })
    order = {"time_diff": 0, "erp_only": 1, "mongo_only": 2}
    diffs.sort(key=lambda d: (d["date"], order[d["kind"]], d["employee"]))

    return {
        "from_date": str(d_from),
        "to_date": str(d_to),
        "erp_pairs": len(erp),
        "mongo_pairs": len(mongo),
        "matched": len(erp.keys() & mongo.keys()) - sum(d["kind"] == "time_diff" for d in diffs),
        "zero_hour": zero_hour,
        "diffs": diffs,
    }
