"""ERPNext -> MongoDB: push one Overtime Registration into the legacy OtRegister.

Form button and List view button "Sync to MongoDB" (System Manager / HR Manager / HR User only).
- One MongoDB document per row, requestNo = the registration name (OTR-...).
- Re-sync replaces: every document with that requestNo is deleted first.
- Registrations that came FROM MongoDB (row reason "Request number: ...") are
  refused, otherwise the legacy system would get the request twice.
- The reverse sync (network/biometric/mongodb_sync.py) skips requestNo "OTR-"
  so a pushed registration is never pulled back as a new one.
"""

from datetime import datetime

import frappe
from frappe import _
from frappe.utils import getdate

from customize_erpnext.network.biometric.mongodb_sync import _get_mongo

SYNC_ROLES = ("System Manager", "HR Manager", "HR User")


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
    return any("Request number:" in (row.reason or "") for row in doc.ot_employees)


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


def _push(collection, doc):
    """Replace this registration's rows in MongoDB; returns (inserted, deleted)."""
    records = _build_records(doc)
    deleted = collection.delete_many({"requestNo": doc.name}).deleted_count
    collection.insert_many(records)
    frappe.db.set_value("Overtime Registration", doc.name, "synced_to_mongodb", 1, update_modified=False)
    doc.add_comment("Info", _("Synced {0} row(s) to MongoDB ({1} old row(s) replaced)").format(
        len(records), deleted))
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

    dry_run=1: only classify -> {"ready": [{name, rows, synced_before}], "skipped": [{name, reason}]}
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
            skipped.append({"name": name, "reason": _("Not found")})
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
        "ready": [{"name": d.name, "rows": len(_build_records(d)),
                   "synced_before": bool(_was_synced(d.name))} for d in ready],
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


def _was_synced(name):
    # Marker = the timeline comment above ("MongoDB" survives translation).
    # Only synced registrations touch MongoDB, so cancel/delete of the others
    # still works while MongoDB is down.
    return frappe.db.exists("Comment", {
        "reference_doctype": "Overtime Registration",
        "reference_name": name,
        "comment_type": "Info",
        "content": ["like", "%MongoDB%"],
    })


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
        frappe.db.set_value("Overtime Registration", doc.name, "synced_to_mongodb", 0, update_modified=False)
        doc.add_comment("Info", _("Removed {0} row(s) from MongoDB").format(deleted))
