"""17/12/2026: "Door Alert Setting" + "Door Sensor Settings" -> one Single "Door Settings".

post_model_sync: Door Settings exists (synced from its JSON); the two old DocTypes are
still in the DB (migrate never deletes a DocType whose folder is gone). Moves every
stored value, child row, password, file, version and comment, then deletes the old
DocTypes. Idempotent: each part runs only while its old DocType exists.
"""

import frappe

NEW = "Door Settings"
OLD_ALERT = "Door Alert Setting"
OLD_OTA = "Door Sensor Settings"
CHILDREN = ("Door Alert Recipient", "Door Unlock Permission")


def execute():
    frappe.reload_doc("network", "doctype", "door_settings")
    for old in (OLD_ALERT, OLD_OTA):
        if frappe.db.exists("DocType", old):
            _move(old)
    frappe.clear_cache(doctype=NEW)


def _move(old):
    fields = [r[0] for r in frappe.db.sql("select field from tabSingles where doctype = %s", old)]
    # the old values win over anything the new doc already holds for the same field
    # (name/modified/... of the Single: the alert doc keeps its own, the OTA doc's are dropped)
    own = {"name", "owner", "creation", "modified", "modified_by", "docstatus", "idx"}
    keep = [f for f in fields if f not in own] if old == OLD_OTA else fields
    if keep:
        frappe.db.sql("delete from tabSingles where doctype = %s and field in %s", (NEW, keep))
        frappe.db.sql("update tabSingles set doctype = %s where doctype = %s and field in %s", (NEW, old, keep))
    frappe.db.sql("update tabSingles set value = %s where doctype = %s and field = 'name'", (NEW, NEW))
    frappe.db.delete("Singles", {"doctype": old})

    for child in CHILDREN:
        frappe.db.sql(f"update `tab{child}` set parenttype = %s, parent = %s where parenttype = %s", (NEW, NEW, old))
    frappe.db.sql("update `__Auth` set doctype = %s, name = %s where doctype = %s", (NEW, NEW, old))
    frappe.db.sql("update tabFile set attached_to_doctype = %s, attached_to_name = %s where attached_to_doctype = %s",
                  (NEW, NEW, old))
    frappe.db.sql("update tabVersion set ref_doctype = %s, docname = %s where ref_doctype = %s", (NEW, NEW, old))
    frappe.db.sql("update tabComment set reference_doctype = %s, reference_name = %s where reference_doctype = %s",
                  (NEW, NEW, old))

    frappe.delete_doc("DocType", old, force=True, ignore_permissions=True, ignore_missing=True)
