app_name = "customize_erpnext"
app_title = "Customize Erpnext"
app_publisher = "IT Team - TIQN"
app_description = "Customize Erpnext"
app_email = "it@tiqn.com.vn"
app_license = "mit"



# Android browsers cannot print a PDF from a hidden iframe: fall back to /printview
# print_activity_log: Print / PDF clicks -> Activity of the document (user 09/12/2026)
page_js = {"print": ["public/js/print_android_fallback.js", "public/js/print_activity_log.js"]}

# Customize JS scripts for default ERPNext DocTypes
doctype_js = {
    "Stock Entry": [
        "public/js/custom_scripts/stock_entry.js",
        "public/js/custom_scripts/stock_entry_quick_import.js",
        "public/js/custom_scripts/serial_batch_selector_custom.js"
    ],
    "BOM": "public/js/custom_scripts/bom.js",
    "Item": [
        "public/js/custom_scripts/item.js",
        "public/js/custom_scripts/item_show_multiple_variants_dialog.js"
    ],
    "Material Request": "public/js/custom_scripts/material_request.js",
    "Purchase Order": "public/purchase_order.js",
    "Item Attribute": [
        "public/js/custom_scripts/item_attribute.js",
        "public/js/custom_scripts/item_attribute_import.js"
    ],
    "Item Attribute Value": "public/js/custom_scripts/item_attribute.js",
    "Sales Order": "public/js/custom_scripts/sales_order_sum_qty.js",
    "Production Plan": "public/js/custom_scripts/production_plan.js",
    "Stock Reconciliation": "public/js/custom_scripts/stock_reconciliation.js",
    "Employee": [
        "public/js/fingerprint_scanner_dialog.js",
        "public/js/shared_fingerprint_sync.js",
        # Phải đứng TRƯỚC employee.js — employee.js gọi customize_erpnext.vn_address.*
        "public/js/vn_address_autocomplete.js",
        "public/js/custom_scripts/employee.js"
    ],
    # Ô tỉnh/xã HR sửa trên bảng data_view (form JS gọi customize_erpnext.vn_address.* lúc chạy)
    "Employee Self Update Info": "public/js/vn_address_autocomplete.js",
    "Employee Checkin": "public/js/custom_scripts/employee_checkin.js",
    "Attendance": "public/js/custom_scripts/attendance.js",
    "Attendance Request": "public/js/custom_scripts/attendance_request.js",
    "Batch": "public/js/custom_scripts/batch.js",
    "Packing List": "public/js/packing_list_scale.js",
    "Salary Structure Assignment": [
        "public/js/custom_scripts/salary_structure_assignment.js",
        "public/js/custom_scripts/salary_structure_assignment_contract.js",
        "public/js/custom_scripts/salary_scale_dialog.js",
    ],
    # Bảng thang lương khi chọn bậc (dùng chung với form SSA)
    "Contract Salary Tool": "public/js/custom_scripts/salary_scale_dialog.js",
    # In hợp đồng: trang HTML sửa được -> Print / Download PDF (labor_contract_print.py)
    "Labor Contract": "public/js/custom_scripts/labor_contract_print.js",
    "Labor Contract Template": "public/js/custom_scripts/labor_contract_print.js",
    "Leave Control Panel": "public/js/custom_scripts/leave_control_panel.js",
    # Cùng 1 file cho 2 doctype: HRMS include chung hrms/hr/employee_property_update.js
    # (xem override_doctype_class "Employee Promotion" / "Employee Transfer")
    "Employee Promotion": "public/js/custom_scripts/employee_property_update_override.js",
    "Employee Transfer": "public/js/custom_scripts/employee_property_update_override.js",
    # Nút QR Login: Enable / Download card / Revoke / Disable (customize_erpnext/api/qr_login.py)
    "User": "public/js/custom_scripts/user_qr_login.js",
}

# List view customizations
doctype_list_js = {
    "CCTV Tracking": "network/doctype/cctv_tracking/cctv_tracking_list.js",
    "Item": "public/js/custom_scripts/item_list.js",
    "Stock Entry": "public/js/custom_scripts/stock_entry_list.js",
    "Employee": [
        "public/js/fingerprint_scanner_dialog.js",
        "public/js/shared_fingerprint_sync.js",
        "public/js/custom_scripts/employee_list.js"
    ],
    "Employee Checkin": "public/js/custom_scripts/employee_checkin_list.js",
    "Attendance": "public/js/custom_scripts/attendance_list.js",
    # Nút "Bulk Create from Missing Check-ins" + dialog đề xuất giờ + in form ký
    "Attendance Request": "public/js/custom_scripts/attendance_request_list.js",
    "Shift Assignment": "public/js/custom_scripts/shift_assignment_list.js",
    # Actions -> Print Contracts (labor_contract_print.py)
    "Labor Contract": "public/js/custom_scripts/labor_contract_print.js",
    # Nút Import / Download lương trên HĐLĐ (overrides/payroll/contract_salary.py)
    "Salary Structure Assignment": [
        "public/js/custom_scripts/salary_structure_assignment_list.js",
        "public/js/custom_scripts/salary_structure_assignment_contract.js",
    ],
}

# Fixtures Configuration
# Usage:
#   Export: bench --site erp.tiqn.local export-fixtures --app customize_erpnext
#           (clear-cache trước — hooks bị cache trong redis; luôn kèm --app để không đụng lms)
#   Import: bench --site erp.tiqn.local migrate
#
# NGUYÊN TẮC (11/11/2026): migrate nạp lại mọi fixtures/*.json và GHI ĐÈ DB, nên chỉnh trên UI của
# những gì nằm ở đây sẽ bị lật lại. Chỉ đưa vào fixture những gì CODE/LOGIC phụ thuộc (Custom Field,
# Property Setter logic). Tuỳ chỉnh hiển thị (cột list, ẩn khi in, thứ tự field, nhãn, List View
# Settings, Custom Sidebar...) để ở DB, sửa trên UI. Bỏ một mục khỏi đây không xoá bản ghi trong DB,
# nhưng file .json trong fixtures/ vẫn được nạp tới khi XOÁ FILE (migrate quét thư mục, không đọc hooks).
fixtures = [
    # Custom fields starting with "custom%"
    {
        "doctype": "Custom Field",
        "filters": [
            ["dt", "in", [
                "Stock Entry",
                "Sales Order Item",
                "Sales Order",
                "BOM Item",
                "Production Plan",
                "Employee",
                "Employee Checkin",
                "Attendance Request",
                "Stock Entry Detail",
                "Stock Reconciliation",
                "Stock Reconciliation Item",
                "Stock Ledger Entry",
                "Customer",
                "Shift Type",
                "Attendance",
                "Leave Type",
                "Leave Application",
                "Job Applicant",
                "Designation",
                "Batch",
                "Employee Maternity",
                "Employment Type",
                "Salary Structure Assignment",
                "Salary Slip",
                # custom_contract_order: thứ tự khoản lương trên HĐLĐ (overrides/payroll/contract_salary.py)
                "Salary Component",
                # custom_section / custom_group: Employee Internal Work History gốc chỉ
                # có branch/department/designation nên timeline thiếu 2 cấp tổ chức này
                "Employee Internal Work History",
                # custom_create_contract_appendix: ĐÃ ẨN 15/12/2026 — phụ lục tạo bằng nút trên phiếu nháp, hoặc tự tạo khi Submit nếu cần
                "Employee Promotion",
                "Employee Transfer",
                # custom_qr_login_version: QR Login trên thiết bị dùng chung (api/qr_login.py)
                "User",
            ]],
            ["fieldname", "like", "custom%"]
        ]
    },
    # Property customizations
    {
        "doctype": "Property Setter",
        "filters": [
            ["doc_type", "in", [
                "Item",
                 "Stock Entry",
                "Stock Entry Detail",
                "Stock Reconciliation",
                "Stock Reconciliation Item",
                "Employee",
                "Employee Checkin",
                "Attendance",
                # reason.options được mở rộng thêm 4 lý do bổ sung giờ công
                # (xem override_doctype_class "Attendance Request")
                "Attendance Request",
                "Leave Type",
                # Leave Application có 7 Property Setter trong DB (half_day.depends_on,
                # field_order, naming_series HR-LAP-.YYYY.-, 4 × in_list_view) mà trước đây
                # không được export → mất trắng khi deploy sang site khác.
                "Leave Application",
                "Employee Education",
                # branch bỏ khỏi grid + chốt độ rộng cột để chỗ cho Section/Group
                "Employee Internal Work History",
                # default_print_format = "TIQN Payslip": DocType chuẩn không được đặt trong JSON
                # ("Standard DocType cannot have default print format") → Property Setter.
                "TIQN Payslip",
                # Ẩn field/khối chỉ dùng cho phiếu lương — form SSA hiện chỉ phục vụ lương trên HĐLĐ
                # (overrides/payroll/contract_salary.py)
                "Salary Structure Assignment",
                # Ẩn Current/Revised CTC: lương đổi = SSA mới (overrides/payroll/salary_change.py)
                "Employee Promotion",
            ]],
            # Chỉ property LOGIC. Property hiển thị (in_list_view, columns, print_hide, report_hide,
            # collapsible, field_order, label, placeholder, description, in_standard_filter,
            # search_fields, quick_entry...) chỉ ở DB.
            # 🔴 search_index phải ở đây: Employee Checkin.attendance.search_index=1 giữ index
            #    attendance_index (mất nó → migrate xoá index).
            ["property", "in", [
                "reqd", "read_only", "hidden", "depends_on", "mandatory_depends_on",
                "read_only_depends_on", "options", "fetch_from", "fetch_if_empty", "permlevel",
                "allow_on_submit", "unique", "default", "autoname", "naming_rule", "set_only_once",
                "fieldtype", "track_changes", "precision", "search_index", "default_print_format",
                "allow_import",
            ]],
        ]
    },
    # Đã bỏ (11/11/2026, chỉ ở DB): List View Settings, Custom Sidebar (lớp "Edit Sidebar → For
    # everyone" của 6 sidebar HRMS/ERPNext), Print Format standard=No (ra 0 bản ghi — print format
    # TIQN là standard=Yes, nằm trong customize_erpnext/print_format/).
    # Workflow configurations
    # {
    #     "doctype": "Workflow",
    #     "filters": []  # Export all workflows
    # },
    # {
    #     "doctype": "Workflow State",
    #     "filters": []  # Export all workflow states
    # },
    # {
    #     "doctype": "Workflow Action Master",
    #     "filters": []  # Export all workflow actions
    # },
    # {
    #     "doctype": "Workflow Transition",
    #     "filters": []  # Export all workflow transitions
    # },
    # {
    #     "doctype": "Assignment Rule",
    #     "filters": []
    # },
    # Sidebar của module TIQN là file `<module>/sidebar/`, sinh bằng scripts/build_navigation.py.
    # Hệ `Workspace Sidebar` cũ không còn được nạp (đã bỏ fixture).
    # Workspace GIỮ trong fixture: 2 workspace này là workspace chuẩn của hrms (file trong apps/hrms
    # có 0 link) — để ở DB thì hrms đổi file là migrate ghi đè mất card TIQN; site lại bật
    # developer_mode nên sửa trên UI sẽ ghi vào apps/hrms.
    {
        "doctype": "Workspace",
        "filters": [
            ["name", "in", [
                "HR Setup",
                "Shift & Attendance",  # HRMS workspace: Attendance Machine card + Shift Attendance Customize report link
            ]]
        ]
    },
    # ⚠ ĐÃ BỎ fixture "Report" (18/08/2026) — ĐỪNG THÊM LẠI.
    # Cả 4 report (Shift Attendance Customize, Overtime Registration, Stock Ledger/Balance
    # Customize) đều `is_standard = "Yes"` và đã có file .json trong thư mục module. Frappe
    # tự nạp chúng khi migrate vì "Report" nằm trong IMPORTABLE_DOCTYPES (frappe/model/sync.py).
    #
    # Fixture chỉ tạo NGUỒN THỨ HAI cho cùng một bản ghi, và nó chạy SAU bước đồng bộ file
    # module nên luôn thắng. Sự cố thật: sửa role trong file module của Shift Attendance
    # Customize xuống còn System Manager, migrate hai lần đều bị fixture lật lại đủ 5 role.
    #
    # Ghi chú cũ "Need BOTH for sidebar links to work properly" là SAI với report is_standard=Yes:
    # link sidebar trỏ theo TÊN report, tên đã có sẵn từ file module.
    #
    # Nay file .json trong thư mục module là nguồn DUY NHẤT.
    # Desktop Icons
    # Export custom desktop icons for apps/modules
    # {
    #     "doctype": "Desktop Icon",
    #     "filters": [
    #         ["name", "in", ["TIQN App", "Employee Photos", "QR Code Generator", "Job Portal", "Shoe Rack", "Sync Logs", "Health Check Up"]]
    #     ]
    # },
    # # Workspace Sidebars for custom External link icons
    # {
    #     "doctype": "Workspace Sidebar",
    #     "filters": [
    #         ["name", "in", ["Job Portal", "Employee Photos", "QR Code Generator", "Shoe Rack", "Sync Logs","Health Check Up"]]
    #     ]
    # }
]

# After migrate hooks
# - Fix broken Desktop Icon link_to fields (Accounting, LMS)
# - Add custom links to HRMS workspaces (People, Shift & Attendance)
# - Drop orphan database tables
# after_migrate = [
#     "customize_erpnext.workspace_setup.setup_workspace_links",
#     # "customize_erpnext.workspace_setup.drop_orphan_tables",
# ]

# Data import hooks
data_import_before_import = [
    "customize_erpnext.override_methods.item_attribute_import.before_import"
]

# Cache keys that survive frappe.clear_cache() (bench clear-cache / migrate wipe every other key):
# last door-sensor reading per door, quoted in the Telegram "device offline" alert
persistent_cache_keys = ["door_control:last_sensor:", "biometric_device_log_sync:"]

# Log Settings (daily run_log_clean_up) adds these to its table on its own and deletes older rows
# through each DocType's clear_old_logs (user 17/12/2026): ESP32 sensor events 60 days; fingerprint
# punches + ERP door commands (who entered / who opened remotely) 365 days. The days that apply
# are the ones in Log Settings (a changed default here does not change an existing row).
default_log_clearing_doctypes = {"Door Sensor Event": [60], "Door Access Log": [365], "Door Control Action": [365]}

# Scheduler Events
scheduler_events = {
    "hourly": [
        # Delete attendance Excel export files older than 45 minutes
        "customize_erpnext.customize_erpnext.report.shift_attendance_customize.shift_attendance_customize.cleanup_export_files",
        # Same for the vehicle KM report exports (bao-cao-xe-*.xlsx)
        "customize_erpnext.api.vehicle_management.cleanup_trip_report_exports",
    ],
    "cron": {
         # Chạy mỗi phút - Giải phóng RAM rembg sau 30 phút không dùng rembg để edit ảnh thẻ
        "* * * * *": [
            "customize_erpnext.api.employee.employee_utils.cleanup_rembg_sessions",
            # Telegram door alerts — no-op while Door Settings is off; the
            # check interval itself is configured in the setting
            "customize_erpnext.network.door.alerts.tick",
        ],
        # The 08:15 Shift Attendance Report was retired on 2026-08-14: the 08:20 job
        # below sends the same workbook to the HR list, and its two body-only
        # anomaly lists became sheets 3 and 4 of that workbook. Sending both meant
        # HR got two mails carrying an identical attachment built twice.
        # Daily Attendance Report - Every day at 08:20 AM.
        # Recipients come from Attendance Calculation Setting (Manager / HR);
        # an empty list means that audience is simply not sent to.
        "20 8 * * *": [
            "customize_erpnext.api.daily_attendance_email.send_daily_attendance_email_scheduled"
        ],
        # Sunday overtime alert - Monday at 08:00 AM
        "0 8 * * 1": [
            # Disable Daily Timesheet
            # "customize_erpnext.customize_erpnext.doctype.daily_timesheet.scheduler.send_sunday_overtime_alert_scheduled"
            # Labor Contract weekly email — ending within Remind Days Before Expiry (default 7) + created but not signed.
            # Recipients / on-off: Labor Contract Settings (default son.nt@tiqn.com.vn)
            "customize_erpnext.customize_erpnext.doctype.labor_contract_settings.labor_contract_settings.send_weekly_contract_email",
        ],
        # Fixed vehicle trips (vehicle_management/API_CONTRACT.md mục 8) - the driver opens
        # the Mini App and the trip is already there.
        # Frappe evaluates cron with now_datetime(), i.e. the SITE timezone, not UTC:
        # System Settings.time_zone is Asia/Ho_Chi_Minh and the server clock matches,
        # so these really do fire at 06:30 and 17:00 Vietnam time. That setting is
        # known to revert to Asia/Kolkata on this site - if fixed trips start showing
        # up ~1.5 hours late, check it first.
        # Runs every 5 minutes and creates only the fixed trips departing within the
        # next SCHEDULE_LEAD_MINUTES (15). A trip shows up shortly before it leaves,
        # not at dawn for the whole day.
        #
        # 🔴 This used to be two fixed ticks, "30 6" and "0 17", matching the current
        # HH:MM exactly. The afternoon shuttles depart at 17:15, so they NEVER got
        # created - nothing in the log, because a schedule that does not match is
        # counted as "not due". Do not go back to fixed ticks: the cron time and the
        # depart_time then have to be kept in step by hand, forever, and nobody is
        # told when they drift apart.
        #
        # 5-minute ticks give each schedule three chances inside the 15-minute window,
        # and the job is idempotent on (vehicle, trip_date, depart_time, trip_type=fixed).
        "*/5 * * * *": [
            "customize_erpnext.api.vehicle_management.create_scheduled_trips"
        ],

        # Auto mark employees as Left - Every day at 00:00
        "0 0 * * *": [
            "customize_erpnext.overrides.employee.employee.auto_mark_employees_as_left",
            # Labor Contract - materialize next contract stage due soon + mark overdue Upcoming
            # Bật lại 21/10/2026 (user yêu cầu). NV sắp nghỉ đã được chặn theo
            # relieving_date nên không phụ thuộc thứ tự chạy với job ở trên.
            "customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract.process_labor_contracts_daily",
        ],
        # Recalculate maternity status - 00:10, tức là SAU auto_mark_employees_as_left.
        # Thứ tự này bắt buộc: người tới ngày nghỉ việc phải được chuyển sang `Left`
        # trước, rồi maternity mới đóng giai đoạn của họ trong cùng một đêm.
        "10 0 * * *": [
            "customize_erpnext.customize_erpnext.doctype.employee_maternity.employee_maternity.scheduled_calculate_all_maternity_statuses",
        ],
        # Employee Promotion / Transfer: submit the drafts ticked "Auto Submit on Effective Date"
        # whose date has come (HRMS blocks submitting before it) - 00:20, after Left / maternity.
        "20 0 * * *": [
            "customize_erpnext.overrides.employee_property.auto_submit.submit_due_property_updates",
        ],
        # Uniform Control - 00:30, after auto_mark_employees_as_left: create missing
        # profiles, refresh the Employee fields copied on them, re-sync Shirt/Cap with
        # the rules (no Manual Override) and the reissue due dates / status.
        "30 0 * * *": [
            "customize_erpnext.uniform_control.api.uniform_scheduler.daily_uniform_refresh",
        ],
        # Weekly attendance recalculation - polled hourly, gated by
        # Attendance Calculation Setting (enable + weekdays + run-time hour).
        # When it fires (and day-of-month >= 5): set process_attendance_after =
        # 26th of previous month for all shift types, then force bulk recalc.
        "0 * * * *": [
            "customize_erpnext.overrides.shift_type.shift_type_optimized.weekly_recalculate_attendance_scheduled"
        ],
        # NVR / CCTV Monitor - Every day at 07:30 (gap_days=1, min_gap=10)
        "30 7 * * *": [
            "customize_erpnext.network.utils.monitor_runner.run_all_nvr_daily"
        ],
        # Uniform Control - Weekly alert every Monday at 08:30 AM
        "30 8 * * 1": [
            "customize_erpnext.uniform_control.api.uniform_scheduler.send_weekly_uniform_alert"
        ],
        # Attendance machines - Sync clocks every Monday at 05:00 AM
        "0 5 * * 1": [
            "customize_erpnext.network.biometric.biometric_sync.sync_all_machine_times_scheduled"
        ],
        # MongoDB AttLog + OtRegister -> ERPNext - Every day at 18:00 (temporary, until OT is registered in ERPNext)
        "0 18 * * *": [
            "customize_erpnext.network.biometric.mongodb_sync.run_daily_mongodb_sync"
        ],
        # Attendance machines -> Employee Checkin - every 3 minutes, queue "biometric"
        # (replaces the biometric-attendance-sync-tool service; switch: Attendance Machine Setting)
        "*/3 * * * *": [
            "customize_erpnext.network.biometric.device_log_sync.enqueue_device_log_sync"
        ],
        # Alert when the automatic log pull has not read the machines for 15 min (peaks excluded)
        "*/15 * * * *": [
            "customize_erpnext.network.biometric.device_log_sync.check_heartbeat"
        ],
    }
}
 
# Connections tab: every Labor Contract whose salary snapshot uses the SSA (one SSA can
# cover several documents, e.g. a 3-year contract after a 1-year one, salary unchanged)
override_doctype_dashboards = {
    "Salary Structure Assignment": "customize_erpnext.overrides.payroll.contract_salary.get_ssa_dashboard",
}

# DocType Class
# ---------------
# Override standard doctype classes
# override_doctype_class = {
#     "Stock Reconciliation": "customize_erpnext.override_methods.stock_reconciliation.custom_stock_reconciliation.CustomStockReconciliation"
# }
override_doctype_class = {
    # Nghỉ thai sản = Employee.status Inactive, nhưng KHÔNG khoá tài khoản User.
    # Core disable User khi status != Active; nghỉ thai sản thì vẫn cần đăng nhập
    # xem phiếu lương / đơn nghỉ. Kế thừa EmployeeMaster của HRMS (HRMS cũng
    # override "Employee") để không mất phần autoname của HRMS.
    "Employee": "customize_erpnext.overrides.employee.employee_override.CustomEmployee",

    # Fix timeout khi cancel maternity leave (~6 tháng / ~180 ngày)
    # Skip HRMS cancel_attendance() loop đồng bộ, dùng background job thay thế
    "Leave Application": "customize_erpnext.overrides.leave_application.leave_application.CustomLeaveApplication",

    # Ngày công chuẩn = ngày trong kỳ - Chủ Nhật. Ngày lễ nhà nước VẪN tính công
    # (nghỉ có lương) nên không trừ. HRMS gốc trừ cả hai -> kỳ Tết ra 18 ngày
    # thay vì 27, sai đơn giá ngày. Xem overrides/payroll_docs/PAYROLL_SETUP.md mục 2.2.
    "Salary Slip": "customize_erpnext.overrides.salary_slip.salary_slip.CustomSalarySlip",

    # Attendance Request cũng dùng để YÊU CẦU BỔ SUNG giờ check in/out bị thiếu
    # (quên quét vân tay, máy lỗi, ngày làm việc đầu tiên). Chế độ suy từ `reason`:
    # 4 lý do lấy từ Employee Checkin.custom_reason_for_manual_check_in -> tạo
    # Employee Checkin + chạy lại engine tính công. Work From Home / On Duty giữ
    # nguyên hành vi HRMS gốc. Xem docs/attendance_request_supplement_plan.md
    "Attendance Request": "customize_erpnext.overrides.attendance_request.attendance_request.CustomAttendanceRequest",

    # Thuyên chuyển / thăng chức: chỉ cho đổi 6 field tổ chức, và dựng lại
    # Employee.internal_work_history từ TOÀN BỘ doc đã submit thay vì append.
    # HRMS append nên import dữ liệu quá khứ sẽ ghi đè giá trị hiện tại của
    # Employee bằng giá trị cũ. Xem overrides/employee_property/work_history.py
    "Employee Promotion": "customize_erpnext.overrides.employee_property.employee_promotion.CustomEmployeePromotion",
    "Employee Transfer": "customize_erpnext.overrides.employee_property.employee_transfer.CustomEmployeeTransfer",
}
# Khấu trừ theo pháp luật VN (BHXH/BHYT/BHTN, đoàn phí, thuế TNCN).
# Móc vào hook `apply_regional_deductions` có sẵn của HRMS — chạy sau khi gross_pay đã
# chốt, trước set_net_pay(). Khớp region qua Company.country = "Vietnam".
# Formula của Salary Structure không đọc được Settings/DB nên phần này phải là Python.
# Xem overrides/payroll_docs/PLAN_PAYROLL_SETTINGS.md mục 2.
regional_overrides = {
    "Vietnam": {
        "hrms.payroll.doctype.salary_slip.salary_slip.apply_regional_deductions":
            "customize_erpnext.overrides.payroll.vn_deductions.apply_regional_deductions",
    }
}

# Document Events
doc_events = {
    # Batch Events
    # - Populate custom_color from the item's Color attribute
    # - Auto-generate batch_id (template|color|lot|roll) on Excel/Data Import when empty
    "Batch": {
        "before_insert": [
            "customize_erpnext.api.batch.batch_utils.set_batch_defaults"
        ]
    },

    # Employee Checkin Events
    # - Update checkin log_type (IN/OUT)
    # - Auto-update HRMS Attendance based on checkins
    # Attendance-recalc hooks are GATED by Attendance Calculation Setting →
    # "Recalc Attendance on Checkin Save/Delete" (default OFF = no-op)
    "Employee Checkin": {
        "on_update": [
            "customize_erpnext.overrides.employee_checkin.employee_checkin.update_employee_checkin",
            "customize_erpnext.overrides.employee_checkin.employee_checkin.update_attendance_on_checkin_update",
        ],
        "after_insert": [
            "customize_erpnext.overrides.employee_checkin.employee_checkin.update_employee_checkin",
            "customize_erpnext.overrides.employee_checkin.employee_checkin.update_attendance_on_checkin_insert",
        ],
        "after_delete": [
            "customize_erpnext.overrides.employee_checkin.employee_checkin.update_attendance_on_checkin_delete",
        ],
    },

    # Overtime Registration Events — gated by Attendance Calculation Setting
    # "Recalc Attendance on OT Submit/Cancel" (default OFF).
    # on_update/on_trash only act on DRAFTS and only when include_draft_ot is
    # ON (drafts count toward attendance → edits/deletes must recalc too).
    # (no on_update_after_submit: no field has allow_on_submit, the event
    #  never fires — re-add together with allow_on_submit if post-submit
    #  edits are ever enabled)
    "Overtime Registration": {
        "on_submit": [
            "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_hooks.update_attendance_on_overtime_change"
        ],
        "on_cancel": [
            # MongoDB first: it raises when MongoDB is down → nothing else runs
            "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb.remove_from_mongodb",
            "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_hooks.update_attendance_on_overtime_change"
        ],
        "on_update": [
            "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_hooks.update_attendance_on_overtime_draft_change"
        ],
        "on_trash": [
            "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb.remove_from_mongodb",
            "customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_hooks.update_attendance_on_overtime_draft_change"
        ]
    },

    # Employee Events
    # - Validate employee changes
    # - Sync to MongoDB
    # - Set default holiday list
    # - Prevent deletion
    # - Auto-create Uniform Profile on new employee
    "Employee": {
        "before_insert": [
            "customize_erpnext.api.employee.employee_validation.before_insert_employee"
        ],
        "validate": [
            "customize_erpnext.api.employee.employee_validation.validate_employee_changes",
            # Tỉnh/Xã phải có trong danh sách + xã thuộc tỉnh; chỉ kiểm khi địa chỉ đổi.
            # Hook riêng vì validate_employee_changes return sớm (hồ sơ mới, chưa chấm công…).
            "customize_erpnext.api.vn_address_search.vn_address_search_api.validate_employee_address",
            # Ngày hết hạn CCCD (read_only) luôn tính lại từ ngày sinh + ngày cấp.
            "customize_erpnext.api.employee.cccd_expiry.set_employee_cccd_expiry",
            # Ngày kết thúc HĐ thử việc = ngày vào làm + Probation Days - 1.
            "customize_erpnext.api.employee.probation_end.set_employee_probation_end",
        ],
        "on_update": [
            # Ảnh đổi từ form (sidebar / ô Image / Data Import) → chép vào
            # public/files/employee_photos/{mã} {tên}.ext như trang /employee-photos; xoá file nguồn
            # + ảnh cũ của chính NV sau commit (không xoá theo mã).
            "customize_erpnext.api.employee.employee_photo_relocate.relocate_employee_image",
            # Status/tên NV đổi → cột Employee Status / Access của TIQN Zalo Role Map (app xe).
            # Chỉ để hiển thị; việc chặn đọc Employee.status trực tiếp. Không bao giờ ném lỗi.
            "customize_erpnext.vehicle_management.zalo_identity.on_employee_update",
        ],
        "after_insert": [
            # "customize_erpnext.api.employee.erpnext_mongodb.sync_employee_to_mongodb",
            # ĐÃ BỎ set_default_holiday_list: nó ghi vào field cũ Employee.holiday_list
            # mà HRMS v16.15+ không còn dùng (đã chuyển sang doctype Holiday List
            # Assignment gán ở cấp Company). Module chấm công cũng đã đọc theo Company.
            # "customize_erpnext.uniform_control.api.onboarding.create_uniform_profile_on_employee_insert",
            # ĐÃ BỎ 28/11/2026 (user): không tự tạo HĐ thử việc khi tạo NV — HĐ/phụ lục luôn gắn
            # 1 SSA, tạo từ SSA (nút "Create Labor Contract" trên SSA).
            # "customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract.create_initial_contract_on_employee_insert",
        ],
        "on_trash": [
            "customize_erpnext.api.employee.employee_validation.prevent_employee_deletion",
            # "customize_erpnext.api.employee.erpnext_mongodb.delete_employee_from_mongodb"
        ]
    },

    # Employee Maternity Events
    # - Auto-update Attendance when maternity date ranges change (UI + Data Import)
    # - Gated by Attendance Calculation Setting "Recalc Attendance on Maternity Save/Delete" (default OFF)
    # - on_update fires after both insert and save — no separate after_insert hook needed
    "Employee Maternity": {
        "on_update": "customize_erpnext.customize_erpnext.doctype.employee_maternity.employee_maternity.on_maternity_update",
        "on_trash":  "customize_erpnext.customize_erpnext.doctype.employee_maternity.employee_maternity.on_maternity_delete",
    },

    # Stock Entry Events
    # - Chặn Submit nếu dòng items thiếu Invoice Number (chốt chặn server-side)
    # - Add custom_invoice_number and custom_receive_date to Stock Ledger Entry
    "Stock Entry": {
        "autoname": "customize_erpnext.api.stock_entry.naming.autoname",
        "before_submit": "customize_erpnext.api.stock_entry.stock_entry_validation.validate_invoice_numbers",
        "on_submit": "customize_erpnext.api.stock_ledger.update_stock_ledger_invoice_number_receive_date.update_stock_ledger_invoice_number_receive_date"
    },

    # Stock Reconciliation Events
    # - Add custom_invoice_number and custom_receive_date to Stock Ledger Entry
    "Stock Reconciliation": {
        "on_submit": "customize_erpnext.api.stock_ledger.update_stock_ledger_invoice_number_receive_date.update_stock_ledger_invoice_number_receive_date"
    },

    # Item Events
    # - Auto-add barcode when item is created or updated
    "Item": {
        "validate": "customize_erpnext.api.bulk_update_scripts.item_update_barcode.auto_add_barcode_on_item_save"
    },
     "Shoe Rack": {
        "validate": "customize_erpnext.customize_erpnext.doctype.shoe_rack.shoe_rack.validate",
        "on_update": [
            "customize_erpnext.customize_erpnext.doctype.shoe_rack.shoe_rack.on_update",
            # Sync shoe_rack_location on Employee Uniform Profile
            "customize_erpnext.uniform_control.api.shoe_rack_sync.sync_profiles_on_rack_update",
        ],
        # "before_insert": "customize_erpnext.customize_erpnext.doctype.shoe_rack.shoe_rack.before_insert"
    },

    # Leave Application Events
    # - Handle dual leave cancellation (update attendance when LA cancelled)
    # CRITICAL: must run BEFORE cancel — HRMS on_cancel calls cancel_attendance()
    # (controller method chạy trước doc_events hook), nếu để on_cancel thì swap
    # LA2→LA1 không bao giờ chạy vì attendance đã bị cancel (docstatus=2)
    # Salary Structure Assignment Events
    # - custom_si_base tự tính = lương HĐLĐ + phụ cấp thuộc diện đóng BH
    #   (cho phép tick custom_si_base_override để nhập tay theo mức đã đăng ký BHXH)
    # - Lương trên HĐLĐ (overrides/payroll/contract_salary.py): chặn số âm, tính Gross HĐ,
    #   kiểm Số HĐ/PL đúng NV (người đề xuất/duyệt: user bất kỳ từ 14/12/2026) (các field thông tin sửa được
    #   sau submit nên kiểm cả before_update_after_submit)
    # "In Insurance Salary" = source of the insurance salary (user 14/12/2026): HR Manager only,
    # basic salary always in; cache of si_base_fields() cleared on save / delete
    "Salary Component": {
        "validate": "customize_erpnext.overrides.salary_structure_assignment.salary_structure_assignment.validate_salary_component",
        "on_update": "customize_erpnext.overrides.salary_structure_assignment.salary_structure_assignment.clear_si_cache",
        "on_trash": "customize_erpnext.overrides.salary_structure_assignment.salary_structure_assignment.clear_si_cache",
    },
    "Salary Structure Assignment": {
        "validate": [
            "customize_erpnext.overrides.salary_structure_assignment.salary_structure_assignment.set_si_base",
            "customize_erpnext.overrides.payroll.contract_salary.validate_contract_salary",
            # SSA trước + báo thay đổi khi lưu (overrides/payroll/salary_change.py, 11/12/2026)
            "customize_erpnext.overrides.payroll.salary_change.on_assignment_validate",
        ],
        # Lương khác SSA trước → bắt buộc lý do + người duyệt
        "before_submit": "customize_erpnext.overrides.payroll.salary_change.on_assignment_before_submit",
        # SSA tạo từ Promotion/Transfer nháp → phiếu nhận link
        # + HĐ đầu kỳ gắn SSA nháp đi theo số tiền của bản nháp (contract_salary, 12/12/2026)
        "on_update": [
            "customize_erpnext.overrides.payroll.salary_change.on_assignment_update",
            "customize_erpnext.overrides.payroll.contract_salary.on_assignment_update",
        ],
        "before_update_after_submit": "customize_erpnext.overrides.payroll.contract_salary.validate_contract_info",
        # HĐ/PL luôn gắn 1 SSA (28/11/2026): submit → SSA amend nhận HĐ chưa ký của bản cũ, HĐ chưa
        # có SSA được gắn SSA hiệu lực ngày bắt đầu, HĐ chưa ký làm mới bảng lương; huỷ SSA đang
        # gắn HĐ đã ký → chặn
        "on_submit": [
            "customize_erpnext.overrides.payroll.contract_salary.on_assignment_submit",
            # SSA amend thay bản cũ trên Promotion/Transfer nháp
            "customize_erpnext.overrides.payroll.salary_change.on_assignment_submit",
        ],
        "before_cancel": [
            "customize_erpnext.overrides.payroll.contract_salary.block_cancel_if_signed",
            # SSA đang đổi lương cho Promotion/Transfer đã submit (hoặc nháp đã có phụ lục) → chặn
            "customize_erpnext.overrides.payroll.salary_change.on_assignment_before_cancel",
        ],
        # HĐ/PL chưa ký đang gắn SSA bị huỷ → chuyển sang SSA hiệu lực ngày bắt đầu (02/12/2026)
        "on_cancel": "customize_erpnext.overrides.payroll.contract_salary.on_assignment_cancel",
    },

    "Leave Application": {
        "before_cancel": [
            "customize_erpnext.overrides.leave_application.leave_application.on_leave_application_cancel",
        ],
    }

}

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# Cropper.js KHÔNG include toàn cục nữa — chỉ /employee-photos (www) tự
# lazy-load bản self-host tại /assets/customize_erpnext/cropperjs/ khi cần crop
app_include_js = [
    "/assets/customize_erpnext/js/fingerprint_scanner_dialog.js",
    # Ẩn field bị chặn theo perm_level khỏi dialog "Export Data" (UI only, server vẫn chặn thật)
    "/assets/customize_erpnext/js/hide_restricted_export_fields.js",
    "csv_bom_fix.bundle.js",
    # Tooltip icon (nút In ở sidebar form) bị __() 2 lần: "Print" → "In" → "Trong"
    "action_icon_tooltip_fix.bundle.js",
    # Phiên đăng nhập bằng QR (/qr-login): idle 5 phút → đăng xuất, nút Log out 1 chạm.
    # Tự tắt khi không có cookie qr_session (đăng nhập thường không bị ảnh hưởng)
    "/assets/customize_erpnext/js/qr_login_session.js",
]

# Đăng nhập thường (mật khẩu/SSO) trên cùng trình duyệt → xoá cookie qr_session của phiên QR trước
on_login = ["customize_erpnext.api.qr_login.on_login"]

# Điều hướng (frappe v16.50+): module "Customize Erpnext" chứa hầu hết DocType/report của TIQN nhưng
# KHÔNG có sidebar riêng — mỗi trang mở trong sidebar nào liệt kê nó (mẫu `{"HR": ["HR Setup"]}`
# của hrms). Thứ tự = ai thắng khi 2 sidebar cùng liệt kê; trang không ai liệt kê thì về cái đầu
# tiên user thấy được. Xem .claude/plans/customize_erpnext_navigation_reorg.md
code_only_modules = {
    "Customize Erpnext": [
        "Overtime Registration", "New Joiners", "Shoe Rack", "Network", "IT Tools",
        "HR Setup", "Shift and Attendance", "Tenure", "Payroll", "Stock", "Manufacturing",
    ],
}

# Include CSS and JS files in web pages (including web forms)
web_include_css = [
    "/assets/customize_erpnext/css/job_application_form.css"
]

web_include_js = [
    "/assets/customize_erpnext/js/job_application_form.js"
]


# Methods callable directly in Jinja templates (print formats, web pages).
# Dùng thay cho frappe.call() trong print format: frappe.call đi qua execute_cmd
# nên đòi hỏi HTTP request context (render từ console/scheduler sẽ lỗi).
jinja = {
    "methods": [
        "customize_erpnext.api.qr_label_print.generate_qr_code_base64",
        # Số tiền bằng chữ / định dạng VND cho print format.
        # money_in_words_vi và so_tien_bang_chu là cùng một hàm (alias).
        "customize_erpnext.api.vn_number_words.money_in_words_vi",
        "customize_erpnext.api.vn_number_words.so_tien_bang_chu",
        # TIQN Payslip printout (Print Format "TIQN Payslip" + Download PDF button).
        "customize_erpnext.employee_portal.payslip_print.payslip_print_html",
        # Print Format "Labor Contract" (form Print / Ctrl+P)
        "customize_erpnext.customize_erpnext.doctype.labor_contract.labor_contract_print.labor_contract_print_html",
        "customize_erpnext.api.vn_number_words.format_vnd",
    ],
}
