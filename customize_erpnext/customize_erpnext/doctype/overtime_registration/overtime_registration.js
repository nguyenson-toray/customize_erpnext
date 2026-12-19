// Copyright (c) 2025, IT Team - TIQN and contributors
// For license information, please see license.txt

frappe.ui.form.on("Overtime Registration", {
    refresh(frm) {
        // Hide Print button if document is not submitted
        frappe.call({
            method: 'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_hooks.get_include_draft_ot'
        })
            .then(r => {
                const val = r.message;
                if (val === 0 && frm.doc.docstatus != 1) {
                    $("button[data-original-title=Print]").hide();
                    frm.page.menu.find('[data-label="Print"]').parent().parent().remove();
                }
            });
        // if (frm.doc.docstatus != 1) {

        //     $("button[data-original-title=Print]").hide();
        //     frm.page.menu.find('[data-label="Print"]').parent().parent().remove();
        // }
        // Add custom styling for the form
        // frm.page.add_inner_button(__('Get Employees'), function () {
        //     show_ot_registration_dialog(frm);
        // }, __('Actions'));

        // Add button to remove empty rows
        // frm.page.add_inner_button(__('Remove Empty Rows'), function () {
        //     remove_empty_overtime_rows(frm);
        // }, __('Actions'));


        // Guided tour (Form Tour "Overtime Registration"): prominent banner at
        // the top of the form (inner buttons collapse into the "..." menu on
        // phones); auto-runs once per browser on the first new registration
        // render_ot_help_banner(frm);
        render_ot_unsaved_banner(frm);
        render_ot_hours_summary(frm);
        setup_ot_shift_choice(frm);
        if (!frm._ot_unsaved_bound) {
            // frm is reused for every registration opened: bind once, the banner reads frm.doc.
            // Every change of the rows (grid, dialog, Summary Table delete) marks the form dirty.
            frm._ot_unsaved_bound = true;
            frm.$wrapper.on('dirty', () => {
                render_ot_unsaved_banner(frm);
                render_ot_hours_summary(frm);
                update_ot_print_button(frm);
            });
        }
        if (!frm._ot_delete_warning) {
            // Delete (form menu, Ctrl+Shift+D): warn first when the registration was printed
            // (customize_erpnext.overtime.confirm_printed_delete is in the list script)
            frm._ot_delete_warning = true;
            const savetrash = frm.savetrash;
            frm.savetrash = function () {
                const warn = window.customize_erpnext && customize_erpnext.overtime
                    && customize_erpnext.overtime.confirm_printed_delete;
                if (!warn) return savetrash.call(this);
                warn([this.doc.name], () => savetrash.call(this));
            };
        }
        render_ot_inline_pivot_button(frm);
        if (!frm.doc.synced_to_mongodb) {
            add_sync_to_mongodb_button(frm);
        }
        apply_ot_synced_lock(frm);
        if (frm.is_new() && !ot_tour_seen()) {
            frappe.utils.sleep(600).then(() => start_ot_form_tour(frm));
        }

        // Reset validation flags when form refreshes
        frm.pre_save_check_done = false;
        frm._ot_print_ok = false;   // printed warning answered for this round of edits
        frm.ot_continuity_validated = false;

        // New registration: group + approver of the logged-in user's employee
        // (the server sets the same from the doc owner on save)
        if (frm.is_new()) {
            frappe.xcall('frappe.client.get_value', {
                doctype: 'Employee',
                filters: { user_id: frappe.session.user },
                fieldname: ['name', 'custom_group']
            }).then(emp => {
                if (!emp || !emp.name) return;
                frm.__ot_creator_group = emp.custom_group || '';
                if (!frm.doc.request_by_group && emp.custom_group) {
                    frm.set_value('request_by_group', emp.custom_group);
                }
                ot_sync_common_group(frm);
                set_approver_for_employee(frm, emp.name);
            }).catch(() => { /* no Employee read permission — server fills on save */ });
        }

    },
    get_employees_button(frm) {
        show_ot_registration_dialog(frm);
    },

    before_save(frm) {
        // Frappe runs before_save even when `validate` already failed (mandatory
        // field...): do not open the pre-save check on top of that error.
        if (frappe.validated === false) {
            frm.pre_save_check_done = false;
            return;
        }
        if (!frm.pre_save_check_done) {
            frappe.validated = false;
            check_all_before_save(frm);
            return false;
        }
        // One-shot: consume the flag so a save rejected by the server still
        // re-runs the pre-save check next time (it used to stay true until
        // refresh, so rows added after a failed save skipped the check).
        frm.pre_save_check_done = false;
    },

    validate(frm) {
        // Auto-remove empty rows before validation
        remove_empty_overtime_rows(frm, true);
        ot_sync_common_reason(frm);
        // Every data rule is checked by the server (overtime_registration_rules.py):
        // before_save asks it first (precheck_ot), validate() enforces it on save.
        // Totals / approver name are computed server-side.
    }
});

// ---------------------------------------------------------------------------
// Rules: written ONCE on the server (overtime_registration_rules.py). The form and
// the "Select Employees" dialog only send the rows and show the issues that come
// back ({code, level: block|warn, rows: [row name], label, message, fix}).
// Rows are matched by `name`, never by idx (Frappe renumbers idx on delete,
// OTR-261112-0002).
// ---------------------------------------------------------------------------
const OT_RULES_METHOD = 'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules.precheck_ot';
const OT_PREVIEW_PREFIX = 'ot-preview-';

// TEMP (MongoDB → ERP import, server: is_legacy_row / is_legacy_import): imported rows
// carry "Sync from MongoDB: Request number: …" in their reason.
const OT_LEGACY_MARKER = 'Request number:';

function ot_is_legacy_reason(reason) {
    return String(reason || '').includes(OT_LEGACY_MARKER);
}

function ot_is_legacy_import(frm) {
    return (frm.doc.ot_employees || []).some(row => ot_is_legacy_reason(row.reason));
}

function ot_row_payload(d) {
    return {
        name: d.name, idx: d.idx, employee: d.employee, employee_name: d.employee_name,
        group: d.group, date: d.date, begin_time: d.begin_time, end_time: d.end_time,
        shift_type: d.shift_type || '', reason: d.reason
    };
}

// Shift chosen in the form, for employees whose shift HR has not assigned yet (user
// 18/12/2026). Switched on in Attendance Calculation Setting, which registering users cannot
// read: the server says whether it is on and gives the shifts with their hours.
// Lunch break (minutes) taken off Sunday overtime; the server sends the one of the default shift
let ot_sunday_break = [720, 780];

function ot_shift_options(frm) {
    if (!frm._ot_shift_options) {
        frm._ot_shift_options = frappe.xcall('customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules.get_ot_shift_options')
            .then(r => {
                if (r && r.sunday_break && String(r.sunday_break) !== String(ot_sunday_break)) {
                    ot_sunday_break = r.sunday_break;
                    render_ot_hours_summary(frm);
                }
                return r && r.enabled ? r.options || [] : [];
            })
            .catch(() => {
                frm._ot_shift_options = null;   // asked again at the next refresh
                return [];
            });
    }
    return frm._ot_shift_options;
}

// Shift column of the table: hidden in the DocType, shown when the setting is on
function setup_ot_shift_choice(frm) {
    ot_shift_options(frm).then(options => {
        const grid = frm.fields_dict.ot_employees && frm.fields_dict.ot_employees.grid;
        const df = grid && grid.get_docfield('shift_type');
        const hidden = options.length ? 0 : 1;
        if (!df || cint(df.hidden) === hidden) return;
        if (!grid._ot_shift_column) {
            // Users who arranged the columns of this table themselves (saved in their user
            // settings) get the Shift column too, before Reason; their settings stay as they are
            grid._ot_shift_column = true;
            const setup = grid.setup_user_defined_columns;
            grid.setup_user_defined_columns = function () {
                setup.call(this);
                const columns = this.user_defined_columns;
                const shift = this.docfields.find(d => d.fieldname === 'shift_type');
                if (!columns.length || !shift || shift.hidden || columns.some(d => d.fieldname === 'shift_type')) return;
                const at = columns.findIndex(d => d.fieldname === 'reason');
                columns.splice(at < 0 ? columns.length : at, 0, shift);
            };
        }
        grid.update_docfield_property('shift_type', 'hidden', hidden);
        grid.reset_grid();
    });
}

// Shift field of the "Select Employees" dialog: "Shift 1 (06:00–14:00)"
function setup_ot_dialog_shift(frm, dialog) {
    ot_shift_options(frm).then(options => {
        if (!options.length || _get_dialog_state(frm).currentDialog !== dialog) return;
        dialog.set_df_property('shift_type', 'options', [{ value: '', label: __('As in the system') }]
            .concat(options.map(o => ({ value: o.shift, label: __(o.shift) + ' (' + o.start + '–' + o.end + ')' }))));
        dialog.set_df_property('shift_type', 'hidden', 0);
    });
}

// The form as it is on screen (unsaved), without the rows in `exclude` (Set of names)
function ot_doc_payload(frm, exclude) {
    return {
        name: frm.doc.name,
        __islocal: frm.doc.__islocal ? 1 : 0,
        reason: frm.doc.reason || '',
        request_by_group: frm.doc.request_by_group || '',
        workflow_state: frm.doc.workflow_state || '',
        ot_employees: (frm.doc.ot_employees || [])
            .filter(d => d.employee && !(exclude && exclude.has(d.name)))
            .map(ot_row_payload)
    };
}

// opts.exclude: row names left out; opts.preview: rows about to be added (unique `name`)
function ot_precheck(frm, opts) {
    opts = opts || {};
    return frappe.xcall(OT_RULES_METHOD, {
        doc: ot_doc_payload(frm, opts.exclude),
        preview_rows: opts.preview || []
    }).then(r => (r && r.issues) || []);
}

// Plain text of an issue message (server HTML, user data already escaped)
function ot_issue_text(issue) {
    return $('<div>').html(issue.message || '').text();
}

// ---------------------------------------------------------------------------
// "Get Employees" dialog — single-screen overtime planner.
// Left pane: plan (group, week, days, time, reason). Right pane: team roster.
// Batch mode: "Add Selected" writes rows and keeps the dialog open; the footer
// accumulates the session total (batches · rows · man-hours) with undo.
// ---------------------------------------------------------------------------

// Tuần mặc định khi mở "Select Employees for Overtime Registration": 1 = Tuần +1
// (user chốt 12/11/2026 — tăng ca thường đăng ký cho tuần sau)
const OT_DEFAULT_WEEK_OFFSET = 1;

function _get_dialog_state(frm) {
    if (!frm._ot_dialog_state) {
        frm._ot_dialog_state = {
            currentDialog: null,
            selectedEmployees: new Map(), // employee id -> {name, employee_name, custom_group}
            employeeList: [],             // employees of the currently loaded group
            selectedDays: new Set(),      // 'monday'..'saturday'
            weekOffset: OT_DEFAULT_WEEK_OFFSET,
            searchTerm: '',
            loadingEmployees: false,
            addedBatches: [],             // batches written this session (for ledger + undo)
            otBlocked: {},                // employee -> reason (maternity, no OT) — get_ot_blocked_employees
            otMaternityInfo: {},          // employee -> "Pregnant" | "Young Child": selectable, label only
            otExisting: {},               // employee -> date -> [{from, to, doc}] in OTHER forms
            otExistingKey: '',            // group|week the otExisting map was loaded for
            autoUnticked: new Map(),      // employee -> chip info, unticked only because registered elsewhere on every selected day
            selectedGroup: '',            // group the ticked employees were picked from (another group = fresh selection)
            lastReason: '',               // reason typed in the dialog (kept when it is reopened)
            activeTab: 'pick',            // 'pick' | 'list' ("Danh sách": employees × dates table)
            blockedCells: [],             // cells refused by the server at Add Selected (not in the form), with their issues
            cellIssues: {},               // row name -> warnings of the last check at Add Selected (orange cell)
            previewSeq: 0,                // counter for the temporary names of cells sent to precheck_ot
            noteCache: {},                // maternity notes of the List tab ({key, data})
            listTimer: null
        };
    }
    return frm._ot_dialog_state;
}

// Function to get current user's filter value based on filter_employee_by field
function get_user_filter_value(frm) {
    const filterBy = frm.doc.filter_employee_by;

    if (!filterBy) {
        return Promise.resolve({ filterBy: null, filterValue: null });
    }

    return frappe.xcall('frappe.client.get_list', {
        doctype: 'Employee',
        fields: ['department', 'custom_section', 'custom_group'],
        filters: { 'user_id': frappe.session.user },
        limit_page_length: 1
    }).then(result => {
        if (result && result.length > 0) {
            return { filterBy, filterValue: result[0][filterBy] };
        }
        return { filterBy, filterValue: null };
    });
}

function ot_day_fields() {
    return ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
}

function ot_day_labels() {
    return [__('Mon'), __('Tue'), __('Wed'), __('Thu'), __('Fri'), __('Sat')];
}

function ot_esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
}

function ot_monday_of_week(weekOffset) {
    const today = new Date();
    const monday = new Date(today);
    monday.setDate(today.getDate() - today.getDay() + 1 + (weekOffset * 7));
    return monday;
}

function ot_format_dm(date) {
    return date.toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit' });
}

// Local YYYY-MM-DD (toISOString would shift the date before 07:00 in UTC+7)
function ot_format_ymd(date) {
    return date.getFullYear() + '-'
        + String(date.getMonth() + 1).padStart(2, '0') + '-'
        + String(date.getDate()).padStart(2, '0');
}

// ── Thai sản: NV KHÔNG được tăng ca (user chốt 02/11/2026) ──────────────
// Nguồn: get_ot_blocked_employees — đọc đúng giá trị đang lưu trên hồ sơ thai sản:
// Status = Maternity Leave, hoặc Status = Pregnant và Overtime = Not Allowed.
function ot_hidden_reason(state, employee) {
    return state.otBlocked[employee] || null;
}

function ot_blocked_label(reason) {
    return reason === 'Maternity Leave' ? __('Maternity Leave') : __('Pregnant from 7th month');
}

// Pregnant (OT still allowed) / young child: selectable, label only so the user knows (user 09/12/2026)
function ot_maternity_info_label(info) {
    return info === 'Young Child' ? __('Young Child') : __('Pregnant');
}

function ot_time_to_minutes(time_str) {
    if (!time_str) return null;
    const parts = String(time_str).split(':');
    const h = parseInt(parts[0]);
    const m = parseInt(parts[1] || 0);
    if (isNaN(h) || isNaN(m)) return null;
    return h * 60 + m;
}

function ot_num(n) {
    return String(parseFloat(n.toFixed(2)));
}

function ot_highlight(text, term) {
    const safe = ot_esc(text);
    if (!term) return safe;
    const pattern = term.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    if (!pattern) return safe;
    return safe.replace(new RegExp('(' + ot_esc(pattern) + ')', 'gi'), '<mark>$1</mark>');
}

function ensure_ot_dialog_styles() {
    if (document.getElementById('ot-reg-dialog-css')) return;
    const style = document.createElement('style');
    style.id = 'ot-reg-dialog-css';
    style.textContent = `
.ot-reg-modal {
    --ot-accent: #b45309;
    --ot-accent-text: #92400e;
    --ot-wash: #fdf3e0;
    --ot-wash-border: #ecd3a4;
    --ot-danger: #b91c1c;
    --ot-danger-wash: #fdecec;
    --ot-warn: #d97706;
}
html[data-theme="dark"] .ot-reg-modal,
html[data-theme-mode="dark"] .ot-reg-modal {
    --ot-accent: #f5b83d;
    --ot-accent-text: #f7c96b;
    --ot-wash: rgba(245, 184, 61, 0.12);
    --ot-wash-border: rgba(245, 184, 61, 0.4);
    --ot-danger: #f87171;
    --ot-danger-wash: rgba(248, 113, 113, 0.14);
    --ot-warn: #f5a524;
}
.ot-reg-modal .modal-dialog { max-width: min(1060px, calc(100vw - 24px)); }
.ot-reg-modal .modal-footer {
    display: flex; align-items: center; justify-content: space-between;
    gap: 12px; flex-wrap: wrap;
}
/* Controls regrouped into rows by arrange_ot_dialog_rows(): Group + Week,
   Begin + End time. Wraps only when the column is too narrow for both. */
.ot-reg-modal .ot-row { display: flex; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.ot-reg-modal .ot-row > * { min-width: 0; }
.ot-reg-modal .ot-row-group > [data-fieldname="selected_group"] { flex: 1 1 150px; }
.ot-reg-modal .ot-row-group > [data-fieldname="week_html"] { flex: 2 1 250px; }
.ot-reg-modal .ot-row-time > .frappe-control { flex: 1 1 120px; }
.ot-reg-modal .ot-row-time > [data-fieldname="shift_type"] { flex: 1 1 100%; }
.ot-reg-modal .ot-row-group .ot-seg { margin-bottom: 0; }
/* Tablet portrait (and phones): stack the plan pane above the roster so each
   row gets the full dialog width and stays on one line */
@media (max-width: 991px) {
    .ot-reg-modal .modal-body .form-column { flex: 0 0 100%; max-width: 100%; }
    .ot-reg-modal .form-column + .form-column { margin-top: 6px; }
}

.ot-step-no {
    display: inline-flex; align-items: center; justify-content: center;
    width: 18px; height: 18px; margin-right: 6px; border-radius: 50%;
    background: var(--ot-accent); color: #fff; font-size: 11px; font-weight: 600;
    line-height: 1; vertical-align: 1px;
}
html[data-theme="dark"] .ot-reg-modal .ot-step-no { color: #1c1c1c; }
.ot-reg-modal .btn-modal-primary .ot-step-no { background: rgba(255, 255, 255, 0.25); color: inherit; }
.ot-help-banner {
    display: flex; align-items: center; gap: 10px; margin: 0 0 12px;
    padding: 10px 12px; border-radius: 10px;
    background: #fdf3e0; border: 1px solid #ecd3a4; color: #92400e;
}
html[data-theme="dark"] .ot-help-banner {
    background: rgba(245, 184, 61, 0.12); border-color: rgba(245, 184, 61, 0.4); color: #f7c96b;
}
.ot-help-banner .ot-help-icon {
    flex: none; width: 26px; height: 26px; border-radius: 50%;
    display: inline-flex; align-items: center; justify-content: center;
    background: #b45309; color: #fff; font-weight: 700;
}
.ot-help-banner .ot-help-text { flex: 1; font-size: 13px; font-weight: 500; }
.ot-help-banner .ot-help-btn {
    flex: none; background: #b45309; border-color: #b45309; color: #fff;
    font-weight: 600; min-height: 36px; padding: 4px 16px;
}
.ot-help-banner .ot-help-btn:hover { background: #92400e; border-color: #92400e; color: #fff; }
.ot-unsaved-banner {
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; margin: 0 0 10px;
    padding: 4px 6px 4px 12px; border-radius: 8px; background: var(--bg-red); color: var(--text-on-red);
}
.ot-unsaved-banner .ot-unsaved-title { flex: 1 1 200px; min-width: 0; font-size: 13px; font-weight: 600; }
.ot-unsaved-banner .ot-unsaved-actions { flex: none; display: flex; gap: 6px; }
.ot-unsaved-banner .ot-unsaved-save,
.ot-unsaved-banner .ot-unsaved-save:hover {
    background: var(--text-on-red); border: 1px solid var(--text-on-red); color: var(--bg-red);
    font-weight: 600; min-height: 28px; padding: 2px 14px;
}
.ot-unsaved-banner .ot-unsaved-discard,
.ot-unsaved-banner .ot-unsaved-discard:hover {
    background: transparent; border: 1px solid var(--text-on-red); color: var(--text-on-red);
    font-weight: 600; min-height: 28px; padding: 2px 12px;
}
/* "Add Employees" + "View Summary Table" + "Print" on one row */
.frappe-control[data-fieldname="get_employees_button"] .control-input {
    display: flex; flex-wrap: nowrap; align-items: stretch; gap: 8px;
}
.frappe-control[data-fieldname="get_employees_button"] .control-input .btn { margin: 0; }
@media (max-width: 991px), (pointer: coarse) {
    .frappe-control[data-fieldname="get_employees_button"] .control-input .btn {
        flex: 1 1 0; min-width: 0; min-height: 44px; padding: 6px 10px; font-size: 14px;
        white-space: normal; line-height: 1.2;
    }
}
.ot-mini-head { display: flex; align-items: center; justify-content: space-between; margin: 4px 0 6px; }
.ot-mini-head > span { font-size: var(--text-sm, 12px); color: var(--text-muted); }
.ot-linkbtn {
    background: none; border: none; padding: 0; font-size: 12px;
    color: var(--text-muted); text-decoration: underline; cursor: pointer;
}
.ot-linkbtn:hover { color: var(--text-color); }

.ot-seg { display: flex; gap: 6px; margin-bottom: 10px; }
.ot-seg button {
    flex: 1; border: 1px solid var(--border-color); background: transparent;
    border-radius: 8px; padding: 5px 4px; cursor: pointer;
    color: var(--text-muted); line-height: 1.25;
}
.ot-seg button .ot-seg-label { display: block; font-size: 12px; font-weight: 600; }
.ot-seg button .ot-seg-range { display: block; font-size: 11px; margin-top: 1px; }
.ot-seg button.active { background: var(--ot-wash); border-color: var(--ot-wash-border); color: var(--ot-accent-text); }

.ot-days { display: grid; grid-template-columns: repeat(6, 1fr); gap: 6px; margin-bottom: 10px; }
.ot-day {
    border: 1px solid var(--border-color); background: transparent; border-radius: 8px;
    padding: 6px 2px 8px; text-align: center; cursor: pointer;
    color: var(--text-color); position: relative;
}
.ot-day .ot-day-name { display: block; font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-muted); }
.ot-day .ot-day-num { display: block; font-size: 17px; font-weight: 600; line-height: 1.3; }
.ot-day .ot-day-mon { display: block; font-size: 10px; color: var(--text-muted); }
.ot-day.selected { background: var(--ot-wash); border-color: var(--ot-accent); color: var(--ot-accent-text); }
.ot-day.selected .ot-day-name, .ot-day.selected .ot-day-mon { color: var(--ot-accent-text); }
.ot-day.today::after {
    content: ""; position: absolute; left: 50%; transform: translateX(-50%);
    bottom: 3px; width: 4px; height: 4px; border-radius: 50%; background: var(--ot-accent);
}

.ot-search {
    width: 100%; border: 1px solid var(--border-color);
    background: var(--control-bg, transparent); border-radius: 8px;
    padding: 6px 10px; font-size: 13px; color: var(--text-color); margin-bottom: 8px;
}
.ot-search:focus { outline: none; border-color: var(--ot-accent); }
.ot-roster { border: 1px solid var(--border-color); border-radius: 8px; max-height: 308px; overflow-y: auto; }
.ot-roster mark { background: var(--ot-wash); color: inherit; padding: 0; }
.ot-roster-head {
    position: sticky; top: 0; z-index: 1;
    background: var(--card-bg, var(--bg-color, #fff));
    border-bottom: 1px solid var(--border-color);
    display: flex; justify-content: space-between; align-items: center; padding: 6px 10px;
}
.ot-roster-head label {
    margin: 0; font-size: 12px; font-weight: 500;
    display: flex; gap: 6px; align-items: center; cursor: pointer;
}
.ot-roster-count { font-size: 11px; color: var(--text-muted); }
.ot-roster-row {
    display: flex; gap: 8px; align-items: center; padding: 5px 10px; margin: 0;
    cursor: pointer; font-weight: 400; border-bottom: 1px solid var(--border-color);
}
.ot-roster-row:last-child { border-bottom: none; }
.ot-roster-row:hover { background: var(--fg-hover-color, rgba(0, 0, 0, 0.03)); }
.ot-roster-row input { margin: 0; flex: none; }
.ot-emp-id { font-size: 12px; color: var(--text-muted); white-space: nowrap; }
.ot-roster-row.checked .ot-emp-id { color: var(--ot-accent-text); }
.ot-emp-name { font-size: 13px; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ot-roster-row.registered { cursor: not-allowed; }
.ot-roster-row.registered .ot-emp-id, .ot-roster-row.registered .ot-emp-name,
.ot-roster-row.registered input { opacity: 0.55; }
.ot-roster-row.registered:hover { background: transparent; }
.ot-reg-badge {
    flex: none; font-size: 11px; font-weight: 600; white-space: nowrap; cursor: help;
    color: var(--ot-accent-text); background: var(--ot-wash); border: 1px solid var(--ot-wash-border);
    border-radius: 999px; padding: 0 7px; line-height: 18px;
}
.ot-reg-badge.all { color: var(--text-muted); background: transparent; border-color: var(--border-color); }
.ot-reg-badge.mat { cursor: default; color: var(--pink-600, #db2777); background: var(--pink-50, #fdf2f8); border-color: var(--pink-200, #fbcfe8); }
.ot-reg-badge.form { color: var(--blue-600, #2563eb); background: var(--blue-50, #eff6ff); border-color: var(--blue-200, #bfdbfe); }
.ot-reg-badge .ot-reg-short { display: none; }
@media (max-width: 575px) {
    .ot-reg-badge .ot-reg-long { display: none; }
    .ot-reg-badge .ot-reg-short { display: inline; }
}
.ot-day .ot-day-reg {
    display: block; margin-top: 2px; font-size: 10px; font-weight: 600; line-height: 1.2;
    color: var(--ot-accent-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

.ot-roster-empty { padding: 18px 12px; text-align: center; color: var(--text-muted); font-size: 13px; }
.ot-roster-hidden {
    padding: 5px 10px; font-size: 12px; cursor: help;
    color: var(--text-muted); background: var(--subtle-fg, rgba(0, 0, 0, 0.03));
    border-bottom: 1px solid var(--border-color);
}

.ot-chips-head { display: flex; justify-content: space-between; align-items: center; margin: 10px 0 6px; }
.ot-chips-head > span { font-size: var(--text-sm, 12px); color: var(--text-muted); }
.ot-team-count { color: var(--ot-accent-text); font-weight: 600; }
.ot-chips { display: flex; flex-wrap: wrap; gap: 4px; max-height: 88px; overflow-y: auto; }
.ot-chips-empty { color: var(--text-muted); font-size: 12px; }
.ot-chip {
    display: inline-flex; align-items: center; gap: 4px;
    background: var(--ot-wash); border: 1px solid var(--ot-wash-border);
    color: var(--text-color); border-radius: 999px; padding: 1px 4px 1px 8px; font-size: 11.5px;
}
.ot-chip button {
    border: none; background: none; padding: 0 4px; cursor: pointer;
    color: var(--text-muted); font-size: 13px; line-height: 1;
}
.ot-chip button:hover { color: var(--ot-accent-text); }

.ot-footer-info { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.ot-session {
    font-size: 11.5px; color: var(--text-muted);
    display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap;
}
.ot-session b { color: var(--ot-accent-text); font-weight: 600; }

.ot-pivot-summary { font-size: 12px; color: var(--text-muted); margin-bottom: 8px; }
.ot-pivot-help { font-size: 12px; color: var(--text-muted); margin: -4px 0 8px; }
.ot-x-key {
    display: inline-block; min-width: 18px; padding: 0 4px; border: 1px solid var(--border-color); border-radius: 4px;
    color: var(--text-color); font-weight: 600; line-height: 16px; text-align: center;
}
.ot-pivot-unsaved {
    font-size: 12px; margin: 0 0 8px; padding: 6px 10px; border-radius: 6px;
    background: var(--bg-orange); color: var(--text-on-orange);
}
.ot-pivot { max-height: 65vh; overflow: auto; border: 1px solid var(--border-color); border-radius: 8px; }
.ot-pivot table { border-collapse: separate; border-spacing: 0; width: 100%; font-size: 12.5px; }
.ot-pivot th, .ot-pivot td {
    border-bottom: 1px solid var(--border-color); border-right: 1px solid var(--border-color);
    padding: 4px 8px; text-align: center; white-space: nowrap;
}
.ot-pivot th {
    position: sticky; top: 0; z-index: 2;
    background: var(--card-bg, var(--bg-color, #fff)); font-weight: 600;
}
.ot-pivot .ot-pivot-no {
    position: sticky; left: 0; z-index: 1;
    background: var(--card-bg, var(--bg-color, #fff));
    width: 40px; min-width: 40px; max-width: 40px; box-sizing: border-box;
}
.ot-pivot .ot-pivot-emp {
    position: sticky; left: 40px; z-index: 1;
    background: var(--card-bg, var(--bg-color, #fff)); text-align: left;
}
.ot-pivot thead .ot-pivot-no, .ot-pivot thead .ot-pivot-emp { z-index: 3; }
.ot-pivot-off { color: var(--text-muted); opacity: 0.5; }
.ot-pivot-total { font-weight: 600; }
.ot-pivot-footrow td {
    font-weight: 600; border-top: 2px solid var(--border-color);
    position: sticky; bottom: 0; background: var(--card-bg, var(--bg-color, #fff));
}

/* Tabs "Select" / "List" (Danh sách) of the employee dialog */
.ot-reg-modal .ot-tabs { display: flex; gap: 4px; margin: -4px 0 12px; border-bottom: 1px solid var(--border-color); }
.ot-reg-modal .ot-tab {
    border: none; background: none; padding: 8px 14px; margin-bottom: -1px; cursor: pointer;
    font-size: 13px; font-weight: 600; color: var(--text-muted); border-bottom: 2px solid transparent;
    display: inline-flex; align-items: center; gap: 6px;
}
.ot-reg-modal .ot-tab.active { color: var(--ot-accent-text); border-bottom-color: var(--ot-accent); }
.ot-reg-modal .ot-tab:focus-visible { outline: 2px solid var(--ot-accent); outline-offset: -2px; }
.ot-reg-modal .ot-tab-count, .ot-reg-modal .ot-tab-blocked {
    font-size: 11px; font-weight: 600; border-radius: 999px; padding: 0 7px; line-height: 18px;
}
.ot-reg-modal .ot-tab-count { background: var(--ot-wash); border: 1px solid var(--ot-wash-border); color: var(--ot-accent-text); }
.ot-reg-modal .ot-tab-blocked { background: var(--ot-danger); color: #fff; }
html[data-theme="dark"] .ot-reg-modal .ot-tab-blocked { color: #1c1c1c; }

.ot-list-head { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.ot-list-head .ot-pivot-summary { margin: 0; }
.ot-legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; color: var(--text-muted); }
.ot-legend i {
    display: inline-block; width: 14px; height: 12px; border-radius: 3px; margin-right: 4px;
    vertical-align: -1px; border: 1px solid var(--border-color);
}
.ot-legend .lg-preview { border: 1px dashed var(--ot-accent); background: var(--ot-wash); }
.ot-legend .lg-blocked { border-color: var(--ot-danger); background: var(--ot-danger-wash); }
.ot-legend .lg-warn { border: 2px solid var(--ot-warn); }
.ot-list-empty { padding: 28px 12px; text-align: center; color: var(--text-muted); font-size: 13px; }

.ot-pivot .ot-slot { border-radius: 6px; padding: 1px 4px; white-space: nowrap; }
.ot-pivot .ot-slot + .ot-slot { margin-top: 2px; }
.ot-pivot .ot-slot-preview { border: 1px dashed var(--ot-accent); background: var(--ot-wash); color: var(--text-muted); }
.ot-pivot .ot-slot-blocked { border: 1px solid var(--ot-danger); background: var(--ot-danger-wash); color: var(--ot-danger); cursor: pointer; }
.ot-pivot .ot-slot-warn { box-shadow: inset 0 0 0 2px var(--ot-warn); }
.ot-pivot .ot-slot-flag { font-weight: 700; margin-left: 3px; }
.ot-pivot .ot-slot-shift { display: block; font-size: 11px; line-height: 1.3; color: var(--text-muted); }
.ot-pivot .ot-slot-del, .ot-pivot .ot-emp-del {
    border: none; background: none; color: var(--text-muted); cursor: pointer;
    padding: 0 2px 0 4px; font-size: 14px; line-height: 1; vertical-align: baseline;
}
.ot-pivot .ot-slot-del:hover, .ot-pivot .ot-emp-del:hover { color: var(--ot-danger); }
.ot-pivot .ot-emp-del { margin-left: 4px; }

.ot-issues { margin-top: 12px; display: flex; flex-direction: column; gap: 8px; }
.ot-issues-title {
    font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em;
    color: var(--text-muted); margin-top: 4px;
}
.ot-issue {
    border: 1px solid var(--border-color); border-left: 3px solid var(--ot-warn);
    border-radius: 8px; padding: 8px 10px; font-size: 13px;
}
.ot-issue.blocked { border-left-color: var(--ot-danger); }
.ot-issue.flash { background: var(--ot-wash); }
.ot-issue-who { font-weight: 600; }
.ot-issue-who .ot-muted { font-weight: 400; color: var(--text-muted); }
.ot-issue-msg { margin: 2px 0 0; }
.ot-issue-actions { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 6px; }

.ot-day:focus-visible, .ot-seg button:focus-visible,
.ot-linkbtn:focus-visible, .ot-chip button:focus-visible {
    outline: 2px solid var(--ot-accent); outline-offset: 1px;
}
/* Touch devices (target: tablets) and phones: 44px+ touch targets, 16px
   inputs (no zoom-on-focus), action bar pinned to the bottom so "Add
   Selected" stays reachable while scrolling the roster */
@media (max-width: 767px), (pointer: coarse) {
    .ot-reg-modal .modal-footer {
        position: sticky; bottom: 0; z-index: 5; padding: 10px 14px;
        background: var(--modal-bg, var(--card-bg, #fff));
        border-top: 1px solid var(--border-color);
        box-shadow: 0 -4px 12px rgba(0, 0, 0, 0.06);
    }
    .ot-reg-modal .modal-footer .standard-actions { display: flex; gap: 8px; margin: 0; }
    .ot-reg-modal .modal-footer .standard-actions .btn { min-height: 44px; min-width: 110px; font-size: 15px; margin: 0; }
    .ot-reg-modal [data-fieldname="reason"] textarea { height: 64px; min-height: 64px; }
    .ot-reg-modal input.form-control, .ot-reg-modal textarea.form-control { font-size: 16px; min-height: 40px; }

    .ot-seg button { padding: 8px 4px; min-height: 48px; }
    .ot-days { gap: 8px; }
    .ot-day { padding: 10px 2px 12px; }
    .ot-day .ot-day-name { font-size: 11px; }
    .ot-day .ot-day-num { font-size: 19px; }
    .ot-linkbtn { font-size: 13px; padding: 8px 0; }

    .ot-search { font-size: 16px; padding: 10px 12px; }
    .ot-roster { max-height: 50vh; }
    .ot-roster-head { padding: 8px 12px; }
    .ot-roster-head label { font-size: 14px; }
    .ot-roster-row { padding: 10px 12px; min-height: 48px; gap: 10px; }
    .ot-roster-row input, .ot-roster-head input { width: 20px; height: 20px; }
    .ot-emp-id { font-size: 13px; }
    .ot-emp-name { font-size: 15px; }
    .ot-chips { max-height: 80px; }
    .ot-chip { font-size: 13px; padding: 4px 4px 4px 10px; }
    .ot-chip button { font-size: 18px; padding: 0 8px; min-height: 28px; }

    .ot-pivot { max-height: calc(100dvh - 170px); -webkit-overflow-scrolling: touch; }
    .ot-help-banner .ot-help-btn { min-height: 44px; padding: 6px 20px; font-size: 14px; }
    .ot-unsaved-banner .ot-unsaved-actions .btn { min-height: 40px; font-size: 14px; }

    .ot-reg-modal .ot-tab { min-height: 44px; padding: 10px 16px; font-size: 15px; }
    .ot-pivot .ot-slot-del, .ot-pivot .ot-emp-del { min-width: 28px; min-height: 28px; font-size: 18px; }
    .ot-issue-actions .btn { min-height: 40px; }
}

/* Narrow screens (phones, tablets in split view): full-screen sheet, stacked panes */
@media (max-width: 767px) {
    .ot-reg-modal .modal-dialog { margin: 0; max-width: 100%; width: 100%; min-height: 100%; }
    .ot-reg-modal .modal-content { border-radius: 0; border: none; min-height: 100vh; min-height: 100dvh; }
    .ot-reg-modal .modal-body { padding: 12px 14px; }
    .ot-reg-modal .ot-footer-info { width: 100%; }
    .ot-reg-modal .modal-footer .standard-actions { width: 100%; }
    .ot-reg-modal .modal-footer .standard-actions .btn { flex: 1; min-width: 0; }
    .ot-reg-modal .modal-footer .standard-actions .btn-modal-primary { flex: 2; }
    .ot-days { grid-template-columns: repeat(3, 1fr); }
    .ot-emp-name { white-space: normal; }
    .ot-roster-row.has-badge .ot-emp-name { white-space: nowrap; }   /* keep badge rows on one line */

    .ot-pivot table { font-size: 12px; }
    .ot-pivot th, .ot-pivot td { padding: 4px 5px; }
    .ot-pivot .ot-pivot-no, .ot-pivot .ot-pivot-grp { display: none; }
    .ot-pivot .ot-pivot-emp { left: 0; min-width: 104px; max-width: 128px; white-space: normal; }
    .ot-pivot .ot-pivot-id { display: block; font-size: 11px; }
    .ot-pivot .ot-pivot-name { display: block; line-height: 1.25; }
    .ot-pivot .ot-t { display: block; }
    .ot-pivot .ot-t-dash { display: none; }
    .ot-pivot .ot-slot + .ot-slot { border-top: 1px dashed var(--border-color); margin-top: 2px; padding-top: 2px; }
}
@media (prefers-reduced-motion: no-preference) {
    .ot-day, .ot-seg button, .ot-chip { transition: background-color 0.12s ease, border-color 0.12s ease, color 0.12s ease; }
}
`;
    document.head.appendChild(style);
}

function show_ot_registration_dialog(frm) {
    const state = _get_dialog_state(frm);
    ensure_ot_dialog_styles();

    // Close any existing dialog first and start a fresh selection session
    if (state.currentDialog) {
        state.currentDialog.hide();
        state.currentDialog = null;
    }
    state.selectedEmployees.clear();
    state.selectedDays.clear();
    if (state.autoUnticked) state.autoUnticked.clear(); else state.autoUnticked = new Map();
    state.selectedGroup = '';
    state.employeeList = [];
    state.weekOffset = OT_DEFAULT_WEEK_OFFSET;
    state.searchTerm = '';
    state.loadingEmployees = false;
    state.addedBatches = [];
    state.otExisting = {};
    state.otExistingKey = '';
    state.activeTab = 'pick';
    state.blockedCells = [];
    state.cellIssues = {};
    clearTimeout(state.listTimer);

    const locked_group = (frm.doc.filter_employee_by === 'custom_group' && frm.doc.request_by_group)
        ? frm.doc.request_by_group : null;

    const dialog = new frappe.ui.Dialog({
        title: __('Select Employees for Overtime Registration'),
        size: 'extra-large',
        // Frappe focuses the first input on open; on phones/tablets that pops
        // the on-screen keyboard over the dialog. Group is pre-filled anyway.
        no_focus: window.matchMedia('(max-width: 767px), (pointer: coarse)').matches,
        fields: [
            {
                fieldtype: 'Link',
                fieldname: 'selected_group',
                label: __('Group'),
                options: 'Group',
                reqd: 1,
                default: locked_group || undefined,
                get_query: function () {
                    if (locked_group) {
                        return { filters: { name: locked_group } };
                    }
                    return {};
                },
                onchange: function () {
                    on_dialog_group_changed(frm);
                }
            },
            { fieldtype: 'HTML', fieldname: 'week_html' },
            { fieldtype: 'HTML', fieldname: 'days_html' },
            {
                fieldtype: 'Time',
                fieldname: 'time_begin',
                label: __('Begin Time'),
                default: '17:00:00',
                onchange: () => refresh_ot_registered_marks(frm)
            },
            {
                fieldtype: 'Time',
                fieldname: 'time_end',
                label: __('End Time'),
                default: '19:00:00',
                onchange: () => refresh_ot_registered_marks(frm)
            },
            {
                fieldtype: 'Select',
                fieldname: 'shift_type',
                label: __('Shift'),
                options: [],
                hidden: 1,   // shown by setup_ot_dialog_shift when the setting is on
                description: __('Choose only when HR has not assigned the shift yet')
            },
            {
                fieldtype: 'Small Text',
                fieldname: 'reason',
                label: __('Reason'),
                reqd: 1,
                // Kept across group changes and when the dialog is reopened
                default: ot_default_dialog_reason(frm) || undefined,
                onchange: function () {
                    const v = (this.get_value && this.get_value()) || '';
                    _get_dialog_state(frm).lastReason = v;
                }
            },
            { fieldtype: 'Column Break' },
            { fieldtype: 'HTML', fieldname: 'team_html' }
        ],
        primary_action_label: __('Add Selected'),
        primary_action: function () {
            save_overtime_registration_native(frm);
        },
        secondary_action_label: __('Close'),
        secondary_action: function () {
            if (state.currentDialog) state.currentDialog.hide();
        }
    });

    state.currentDialog = dialog;
    dialog.show();
    dialog.$wrapper.addClass('ot-reg-modal');

    render_ot_week_segment(frm);
    render_ot_day_tiles(frm);
    render_ot_team_pane(frm);
    inject_ot_ledger(frm);
    arrange_ot_dialog_rows(dialog);
    add_ot_dialog_step_numbers(dialog);
    setup_ot_dialog_shift(frm, dialog);
    inject_ot_tabs(frm);
    update_ot_session(frm);

    // A locked group is pre-filled, so load its roster immediately
    if (locked_group) {
        on_dialog_group_changed(frm);
    } else {
        // Pre-select the logged-in user's own group; set_value fires the
        // field's onchange, which loads the roster
        get_current_user_group(frm).then(group => {
            if (group && state.currentDialog === dialog && !dialog.get_value('selected_group')) {
                dialog.set_value('selected_group', group);
            }
        });
    }
}

// custom_group of the logged-in user's Employee (cached per form)
function get_current_user_group(frm) {
    if (frm._ot_user_group !== undefined) {
        return Promise.resolve(frm._ot_user_group);
    }
    return frappe.xcall('frappe.client.get_value', {
        doctype: 'Employee',
        filters: { user_id: frappe.session.user },
        fieldname: 'custom_group'
    }).then(r => {
        frm._ot_user_group = (r && r.custom_group) || null;
        return frm._ot_user_group;
    }).catch(() => null);
}

function render_ot_week_segment(frm) {
    const state = _get_dialog_state(frm);
    const $wrap = state.currentDialog.get_field('week_html').$wrapper;
    const labels = [__('Current Week'), __('Week +1'), __('Week +2')];

    let html = '<div class="ot-mini-head"><span>' + ot_step_badge(2) + ot_esc(__('Week')) + '</span></div><div class="ot-seg" role="group">';
    for (let i = 0; i < 3; i++) {
        const monday = ot_monday_of_week(i);
        const sunday = new Date(monday);
        sunday.setDate(monday.getDate() + 6);
        const active = state.weekOffset === i;
        html += `<button type="button" data-week="${i}" class="${active ? 'active' : ''}" aria-pressed="${active}">
            <span class="ot-seg-label">${ot_esc(labels[i])}</span>
            <span class="ot-seg-range">${ot_format_dm(monday)}–${ot_format_dm(sunday)}</span>
        </button>`;
    }
    html += '</div>';
    $wrap.html(html);

    $wrap.find('button[data-week]').on('click', function () {
        const newOffset = parseInt($(this).attr('data-week')) || 0;
        if (newOffset === state.weekOffset) return;
        state.weekOffset = newOffset;
        // Dates change meaning across weeks, so drop the day selection to avoid
        // registering the wrong week by accident
        state.selectedDays.clear();
        $wrap.find('button[data-week]').removeClass('active').attr('aria-pressed', 'false');
        $(this).addClass('active').attr('aria-pressed', 'true');
        render_ot_day_tiles(frm);
        load_ot_registered_elsewhere(frm);
    });
}

function render_ot_day_tiles(frm) {
    const state = _get_dialog_state(frm);
    const $wrap = state.currentDialog.get_field('days_html').$wrapper;
    const monday = ot_monday_of_week(state.weekOffset);
    const names = ot_day_labels();
    const todayStr = new Date().toDateString();
    const win = ot_dialog_window(state);
    const pickable = state.employeeList.filter(emp => !ot_hidden_reason(state, emp.name));

    let html = '<div class="ot-mini-head"><span>' + ot_step_badge(3) + ot_esc(__('Day Selection')) + '</span>'
        + '<button type="button" class="ot-linkbtn ot-days-all">' + ot_esc(__('Select All')) + '</button></div>';
    html += '<div class="ot-days">';
    ot_day_fields().forEach((dayField, index) => {
        const date = new Date(monday);
        date.setDate(monday.getDate() + index);
        const selected = state.selectedDays.has(dayField);
        const today = date.toDateString() === todayStr;
        const date_str = ot_format_ymd(date);
        const registered = win ? pickable.filter(emp => ot_registered_on(state, emp.name, date_str, win).length).length : 0;
        const reg_title = registered ? ' — ' + __('{0} employee(s) already registered', [registered]) : '';
        html += `<button type="button" class="ot-day${selected ? ' selected' : ''}${today ? ' today' : ''}"
                data-day="${dayField}" aria-pressed="${selected}"
                title="${ot_esc(names[index] + ' ' + ot_format_dm(date) + reg_title)}">

            <span class="ot-day-name">${ot_esc(names[index])}</span>
            <span class="ot-day-num">${String(date.getDate()).padStart(2, '0')}</span>
            <span class="ot-day-mon">/${String(date.getMonth() + 1).padStart(2, '0')}</span>
            ${registered ? `<span class="ot-day-reg">${ot_esc(__('{0} registered', [registered]))}</span>` : ''}
        </button>`;
    });
    html += '</div>';
    $wrap.html(html);

    $wrap.find('.ot-day').on('click', function () {
        const day = $(this).attr('data-day');
        if (state.selectedDays.has(day)) {
            state.selectedDays.delete(day);
        } else {
            state.selectedDays.add(day);
        }
        $(this).toggleClass('selected', state.selectedDays.has(day))
            .attr('aria-pressed', String(state.selectedDays.has(day)));
        update_ot_roster(frm);
        update_ot_chips(frm);
    });

    $wrap.find('.ot-days-all').on('click', function () {
        const all_selected = state.selectedDays.size === ot_day_fields().length;
        state.selectedDays.clear();
        if (!all_selected) {
            ot_day_fields().forEach(d => state.selectedDays.add(d));
        }
        render_ot_day_tiles(frm);
        update_ot_roster(frm);
        update_ot_chips(frm);
    });
}

function render_ot_team_pane(frm) {
    const state = _get_dialog_state(frm);
    const $wrap = state.currentDialog.get_field('team_html').$wrapper;

    $wrap.html(`
        <div class="ot-mini-head"><span>${ot_step_badge(6)}${ot_esc(__('Employee Selection'))}</span></div>
        <input type="search" class="ot-search"
            placeholder="${ot_esc(__('Type employee name or ID to filter...'))}"
            aria-label="${ot_esc(__('Search Employees'))}">
        <div class="ot-roster"></div>
        <div class="ot-chips-head">
            <span>${ot_esc(__('Selected Employees'))}: <span class="ot-team-count">0</span></span>
            <button type="button" class="ot-linkbtn ot-clear-all">${ot_esc(__('Clear All Selected'))}</button>
        </div>
        <div class="ot-chips"></div>
    `);

    $wrap.find('.ot-search').on('input', function () {
        state.searchTerm = this.value;
        update_ot_roster(frm);
    });
    $wrap.find('.ot-clear-all').on('click', function () {
        clear_selected_employees(frm);
    });

    update_ot_roster(frm);
    update_ot_chips(frm);
}

// ── Đã đăng ký ở phiếu khác (user chốt 13/11/2026, phương án a) ─────────────
// get_ot_registered_elsewhere nạp OT của NV trong nhóm, 6 ngày của tuần đang chọn, ở
// mọi phiếu khác chưa xoá. "Đã đăng ký" = giờ chồng với khung giờ đang chọn.
function ot_week_dates(state) {
    const monday = ot_monday_of_week(state.weekOffset);
    return ot_day_fields().map((d, i) => {
        const dt = new Date(monday);
        dt.setDate(monday.getDate() + i);
        return ot_format_ymd(dt);
    });
}

function ot_dialog_window(state) {
    const d = state.currentDialog;
    if (!d) return null;
    const b = ot_time_to_minutes(d.get_value('time_begin'));
    const e = ot_time_to_minutes(d.get_value('time_end'));
    return (b === null || e === null || b >= e) ? null : [b, e];
}

function ot_registered_on(state, employee, date, win) {
    if (!win) return [];
    return ((state.otExisting[employee] || {})[date] || []).filter(r =>
        ot_time_to_minutes(r.from) < win[1] && win[0] < ot_time_to_minutes(r.to));
}

// null | {all, count, total, hits: [[date, rows]]} for the selected days + time
function ot_registration_status(state, employee) {
    const week = ot_week_dates(state);
    const dates = ot_day_fields().map((d, i) => (state.selectedDays.has(d) ? week[i] : null)).filter(Boolean);
    const win = ot_dialog_window(state);
    if (!dates.length || !win) return null;
    const hits = dates.map(dt => [dt, ot_registered_on(state, employee, dt, win)]).filter(([, rows]) => rows.length);
    if (!hits.length) return null;
    return { all: hits.length === dates.length, count: hits.length, total: dates.length, hits: hits, docs: ot_status_docs(hits) };
}

// Form numbers of a status, in date order: ["OTR-261210-0006", ...]
function ot_status_docs(hits) {
    const docs = [];
    hits.forEach(([, rows]) => rows.forEach(x => { if (x.doc && !docs.includes(x.doc)) docs.push(x.doc); }));
    return docs;
}

// "OTR-261210-0006", or "OTR-261210-0006 +1" when several forms
function ot_status_docs_text(status) {
    return status.docs[0] + (status.docs.length > 1 ? ' +' + (status.docs.length - 1) : '');
}

// Rows already in THIS form (saved or not), by employee -> date -> [{from, to, idx}]
function ot_form_rows_map(frm) {
    const map = {};
    (frm.doc.ot_employees || []).forEach(d => {
        if (!d.employee || !d.date || !d.begin_time || !d.end_time) return;
        const by_date = map[d.employee] = map[d.employee] || {};
        (by_date[d.date] = by_date[d.date] || []).push({ from: d.begin_time, to: d.end_time, idx: d.idx });
    });
    return map;
}

// Same as ot_registration_status, for the rows of this form (user 10/12/2026: shown as
// "In this form", still selectable — Add Selected skips identical rows, asks for the rest)
function ot_in_form_status(state, form_rows, employee) {
    const week = ot_week_dates(state);
    const dates = ot_day_fields().map((d, i) => (state.selectedDays.has(d) ? week[i] : null)).filter(Boolean);
    const win = ot_dialog_window(state);
    if (!dates.length || !win || !form_rows[employee]) return null;
    const hits = dates.map(dt => [dt, (form_rows[employee][dt] || []).filter(r =>
        ot_time_to_minutes(r.from) < win[1] && win[0] < ot_time_to_minutes(r.to))]).filter(([, rows]) => rows.length);
    if (!hits.length) return null;
    return { all: hits.length === dates.length, count: hits.length, total: dates.length, hits: hits };
}

// Tooltip of the "In this form" badge: "17:00–19:00 · T2 16/11, T3 17/11 · #3, #4"
function ot_in_form_detail(state, status) {
    const week = ot_week_dates(state);
    const names = ot_day_labels();
    const groups = new Map();   // "from–to" -> {days, rows}
    status.hits.forEach(([dt, rows]) => {
        const i = week.indexOf(dt);
        const day = (i >= 0 ? names[i] + ' ' : '') + dt.slice(8, 10) + '/' + dt.slice(5, 7);
        rows.forEach(x => {
            const key = String(x.from).slice(0, 5) + '–' + String(x.to).slice(0, 5);
            if (!groups.has(key)) groups.set(key, { days: [], rows: [] });
            const g = groups.get(key);
            if (!g.days.includes(day)) g.days.push(day);
            g.rows.push('#' + x.idx);
        });
    });
    return __('In this form') + ': ' + Array.from(groups.entries())
        .map(([time, g]) => time + ' · ' + g.days.join(', ') + ' · ' + g.rows.join(', ')).join('; ');
}

// "17:00–19:00", or "17:00–19:00 +1" when the registered rows have several time ranges
function ot_registration_times(status) {
    const ranges = [];
    status.hits.forEach(([, rows]) => rows.forEach(x => {
        const t = String(x.from).slice(0, 5) + '–' + String(x.to).slice(0, 5);
        if (!ranges.includes(t)) ranges.push(t);
    }));
    return ranges[0] + (ranges.length > 1 ? ' +' + (ranges.length - 1) : '');
}

// "17:00–18:00 · T2 16/11, T3 17/11 · OTR-261112-0001; 18:00–20:00 · T4 18/11 · OTR-…"
function ot_registration_detail(state, status) {
    const week = ot_week_dates(state);
    const names = ot_day_labels();
    const groups = new Map();   // "from|to|doc" -> [day labels]
    status.hits.forEach(([dt, rows]) => {
        const i = week.indexOf(dt);
        const day = (i >= 0 ? names[i] + ' ' : '') + dt.slice(8, 10) + '/' + dt.slice(5, 7);
        rows.forEach(x => {
            const key = String(x.from).slice(0, 5) + '–' + String(x.to).slice(0, 5) + '|' + x.doc;
            if (!groups.has(key)) groups.set(key, []);
            if (!groups.get(key).includes(day)) groups.get(key).push(day);
        });
    });
    return Array.from(groups.entries()).map(([key, days]) => {
        const [time, doc] = key.split('|');
        return time + ' · ' + days.join(', ') + ' · ' + doc;
    }).join('; ');
}

function refresh_ot_registered_marks(frm) {
    const state = _get_dialog_state(frm);
    if (!state.currentDialog || !state.currentDialog.get_field('days_html')) return;
    render_ot_day_tiles(frm);
    update_ot_roster(frm);
    update_ot_chips(frm);
}

// opts.keep: keep the current map until the new one arrives (reload at Add Selected,
// to catch forms saved by other users while the dialog was open)
function load_ot_registered_elsewhere(frm, opts) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    if (!dialog) return Promise.resolve();
    const employees = state.employeeList.map(e => e.name);
    const key = (dialog.get_value('selected_group') || '') + '|' + state.weekOffset;
    state.otExistingKey = key;
    if (!(opts && opts.keep)) state.otExisting = {};
    if (!employees.length) {
        state.otExisting = {};
        refresh_ot_registered_marks(frm);
        return Promise.resolve();
    }
    return frappe.xcall(
        'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.get_ot_registered_elsewhere',
        { employees: employees, dates: ot_week_dates(state), current_doc_name: frm.doc.name || 'new' }
    ).then(rows => {
        if (state.currentDialog !== dialog || state.otExistingKey !== key) return;   // stale
        const map = {};
        (rows || []).forEach(r => {
            const by_date = map[r.employee] = map[r.employee] || {};
            (by_date[r.date] = by_date[r.date] || []).push(r);
        });
        state.otExisting = map;
        refresh_ot_registered_marks(frm);
    }).catch(() => {
        frappe.show_alert({ message: __('Could not check overtime already registered in other forms'), indicator: 'orange' }, 8);
    });
}

function update_ot_roster(frm) {
    const state = _get_dialog_state(frm);
    if (!state.currentDialog) return;
    const $roster = state.currentDialog.get_field('team_html').$wrapper.find('.ot-roster');
    if (!$roster.length) return;

    if (!state.currentDialog.get_value('selected_group')) {
        $roster.html('<div class="ot-roster-empty">' + ot_esc(__('Please select a group first')) + '</div>');
        return;
    }
    if (state.loadingEmployees) {
        $roster.html('<div class="ot-roster-empty">' + ot_esc(__('Loading employees...')) + '</div>');
        return;
    }
    if (!state.employeeList.length) {
        $roster.html('<div class="ot-roster-empty">' + ot_esc(__('No active employees found in this group.')) + '</div>');
        return;
    }

    // Maternity leave / pregnant from 7th month: still listed (so the leader sees why),
    // greyed out and not selectable (user chốt 13/11/2026; before: hidden + "N hidden").
    const term = (state.searchTerm || '').trim().toLowerCase();
    const employees = !term ? state.employeeList : state.employeeList.filter(emp => {
        const empName = (emp.employee_name || emp.name || '').toLowerCase();
        const empId = (emp.name || '').toLowerCase();
        return empName.includes(term) || empId.includes(term);
    });

    if (!employees.length) {
        $roster.html('<div class="ot-roster-empty">' + ot_esc(__('No employees match your search criteria.')) + '</div>');
        return;
    }

    // Already registered in another form (overlapping the chosen time): on EVERY
    // selected day → cannot be ticked (and is unticked); on SOME days → badge,
    // those days are skipped when adding (user chốt 13/11/2026, option a).
    const reg = {};
    employees.forEach(emp => { reg[emp.name] = ot_registration_status(state, emp.name); });
    const form_rows = ot_form_rows_map(frm);
    // Changing days/time must not lose the selection: remember who was unticked
    // only for that reason and tick them again once they can be registered.
    let unticked = false;
    employees.forEach(emp => {
        const all = !!(reg[emp.name] && reg[emp.name].all);
        if (all && state.selectedEmployees.has(emp.name)) {
            state.autoUnticked.set(emp.name, state.selectedEmployees.get(emp.name));
            state.selectedEmployees.delete(emp.name);
            unticked = true;
        } else if (!all && state.autoUnticked.has(emp.name) && !ot_hidden_reason(state, emp.name)) {
            state.selectedEmployees.set(emp.name, state.autoUnticked.get(emp.name));
            state.autoUnticked.delete(emp.name);
            unticked = true;
        }
    });
    if (unticked) update_ot_chips(frm);
    const blocked = {};
    employees.forEach(emp => { blocked[emp.name] = ot_hidden_reason(state, emp.name); });
    const selectable = employees.filter(e => !blocked[e.name] && !(reg[e.name] && reg[e.name].all));

    const all_visible_selected = selectable.length > 0 && selectable.every(e => state.selectedEmployees.has(e.name));
    let html = `<div class="ot-roster-head">
        <label><input type="checkbox" class="ot-roster-all" ${all_visible_selected ? 'checked' : ''}> ${ot_esc(__('Select All'))}</label>
        <span class="ot-roster-count">${ot_esc(__('Showing {0} employee(s)', [employees.length]))}</span>
    </div>`;

    employees.forEach(emp => {
        const checked = state.selectedEmployees.has(emp.name);
        const r = blocked[emp.name] ? null : reg[emp.name];
        const disabled = !!blocked[emp.name] || !!(r && r.all);
        let badge = '';
        const info = !blocked[emp.name] && state.otMaternityInfo[emp.name];
        if (blocked[emp.name]) {
            badge = `<span class="ot-reg-badge all">${ot_esc(ot_blocked_label(blocked[emp.name]))}</span>`;
        } else if (r) {
            // one line for tablets: time + form number, no "Registered" word (user 10/12/2026):
            // "17:00–19:00 · OTR-…" / "2/3 days · 17:00–19:00 · OTR-…"; phones keep only "OTR-…";
            // the tooltip lists every day, time and form
            const times = ot_registration_times(r);
            const docs = ot_status_docs_text(r);
            const long = r.all
                ? times + ' · ' + docs
                : __('{0}/{1} days · {2} · {3}', [r.count, r.total, times, docs]);
            // amber badge = some days, grey = every day
            const text = `<span class="ot-reg-long">${ot_esc(long)}</span>`
                + `<span class="ot-reg-short">${ot_esc(docs)}</span>`;
            badge = `<span class="ot-reg-badge${r.all ? ' all' : ''}" title="${ot_esc(ot_registration_detail(state, r))}">${text}</span>`;
        }
        // already in this form (saved or not): blue badge, still selectable
        const f = blocked[emp.name] ? null : ot_in_form_status(state, form_rows, emp.name);
        if (f) {
            const times = ot_registration_times(f);
            const long = f.all
                ? __('In this form {0}', [times])
                : __('In this form {0}/{1} days · {2}', [f.count, f.total, times]);
            badge += `<span class="ot-reg-badge form" title="${ot_esc(ot_in_form_detail(state, f))}">`
                + `<span class="ot-reg-long">${ot_esc(long)}</span>`
                + `<span class="ot-reg-short">${ot_esc(__('In this form'))}</span></span>`;
        }
        html += `<label class="ot-roster-row${checked ? ' checked' : ''}${disabled ? ' registered' : ''}${badge || info ? ' has-badge' : ''}" data-emp="${ot_esc(emp.name)}">
            <input type="checkbox" class="ot-roster-check" ${checked ? 'checked' : ''}${disabled ? ' disabled' : ''}>
            <span class="ot-emp-id">${ot_highlight(emp.name, state.searchTerm)}</span>
            <span class="ot-emp-name">${ot_highlight(emp.employee_name || emp.name, state.searchTerm)}</span>
            ${info ? `<span class="ot-reg-badge mat">${ot_esc(ot_maternity_info_label(info))}</span>` : ''}
            ${badge}
        </label>`;
    });
    $roster.html(html);

    $roster.find('.ot-roster-check').on('change', function () {
        const $row = $(this).closest('.ot-roster-row');
        const empId = $row.attr('data-emp');
        const emp = state.employeeList.find(e => e.name === empId);
        if (this.checked && emp) {
            state.selectedEmployees.set(emp.name, {
                name: emp.name,
                employee_name: emp.employee_name || emp.name,
                custom_group: emp.custom_group,
                status: 'Active'
            });
        } else {
            state.selectedEmployees.delete(empId);
        }
        state.autoUnticked.delete(empId);
        $row.toggleClass('checked', this.checked);
        $roster.find('.ot-roster-all').prop('checked', selectable.length > 0 && selectable.every(e => state.selectedEmployees.has(e.name)));
        update_ot_chips(frm);
    });

    $roster.find('.ot-roster-all').on('change', function () {
        const check = this.checked;
        selectable.forEach(emp => {
            if (check) {
                state.selectedEmployees.set(emp.name, {
                    name: emp.name,
                    employee_name: emp.employee_name || emp.name,
                    custom_group: emp.custom_group,
                    status: 'Active'
                });
            } else {
                state.selectedEmployees.delete(emp.name);
            }
            state.autoUnticked.delete(emp.name);
        });
        update_ot_roster(frm);
        update_ot_chips(frm);
    });
}

function update_ot_chips(frm) {
    const state = _get_dialog_state(frm);
    if (!state.currentDialog) return;
    const $wrap = state.currentDialog.get_field('team_html').$wrapper;

    // the List tab previews the current selection (light cells)
    refresh_ot_list_tab(frm);
    $wrap.find('.ot-team-count').text(state.selectedEmployees.size);

    const $chips = $wrap.find('.ot-chips');
    if (!state.selectedEmployees.size) {
        $chips.html('<span class="ot-chips-empty">' + ot_esc(__('No employees selected')) + '</span>');
        return;
    }

    let html = '';
    state.selectedEmployees.forEach(emp => {
        html += `<span class="ot-chip"><span class="ot-chip-id">${ot_esc(emp.name)}</span> ${ot_esc(emp.employee_name || '')}
            <button type="button" data-remove="${ot_esc(emp.name)}"
                title="${ot_esc(__('Remove'))}" aria-label="${ot_esc(__('Remove'))} ${ot_esc(emp.name)}">×</button></span>`;
    });
    $chips.html(html);

    $chips.find('button[data-remove]').on('click', function () {
        state.selectedEmployees.delete($(this).attr('data-remove'));
        state.autoUnticked.delete($(this).attr('data-remove'));
        update_ot_roster(frm);
        update_ot_chips(frm);
    });
}

function inject_ot_ledger(frm) {
    const state = _get_dialog_state(frm);
    const $footer = state.currentDialog.$wrapper.find('.modal-footer').first();
    if ($footer.length && !$footer.find('.ot-footer-info').length) {
        $footer.prepend(`<div class="ot-footer-info">
            <div class="ot-session" aria-live="polite" style="display: none;"></div>
        </div>`);
    }
}

function on_dialog_group_changed(frm) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    if (!dialog) return;

    const groupValue = dialog.get_value('selected_group');
    // Another group = a fresh selection: the employees ticked in the old group are dropped
    // (user báo lỗi 07/12/2026 — they used to stay selected and were added with the new
    // group). The same group again (a Link field also fires onchange on blur) keeps it.
    if ((groupValue || '') !== state.selectedGroup) {
        state.selectedGroup = groupValue || '';
        state.selectedEmployees.clear();
        state.autoUnticked.clear();
        update_ot_chips(frm);
    }
    state.employeeList = [];

    if (!groupValue) {
        state.loadingEmployees = false;
        update_ot_roster(frm);
        return;
    }

    state.loadingEmployees = true;
    update_ot_roster(frm);

    const load_with_filters = (filters) => {
        // Not frappe.client.get_list: Employee read permission would show an Employee-role user
        // only themselves (ERPNext 11/2026), while anyone may register OT for any employee
        frappe.call({
            method: 'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.get_ot_roster',
            args: { filters: filters },
            callback: function (r) {
                // Ignore stale responses if the group changed while loading
                if (dialog.get_value('selected_group') !== groupValue) return;
                const list = r.message || [];
                const done = (res) => {
                    if (dialog.get_value('selected_group') !== groupValue) return;
                    state.otBlocked = (res && res.blocked) || {};
                    state.otMaternityInfo = (res && res.info) || {};
                    state.loadingEmployees = false;
                    state.employeeList = list;
                    update_ot_roster(frm);
                    load_ot_registered_elsewhere(frm);
                };
                if (!list.length) return done({});
                frappe.xcall(
                    'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.get_ot_blocked_employees',
                    { employees: list.map(e => e.name), with_info: 1 }
                ).then(done).catch(() => {
                    done({});
                    frappe.show_alert({
                        message: __('Could not check maternity status — pregnant / maternity leave employees are not filtered'),
                        indicator: 'red'
                    }, 10);
                });
            },
            error: function () {
                state.loadingEmployees = false;
                state.employeeList = [];
                update_ot_roster(frm);
                frappe.show_alert({ message: __('Error loading employees'), indicator: 'red' });
            }
        });
    };

    const base_filters = { 'custom_group': groupValue, 'status': 'Active' };

    if (frm.doc.filter_employee_by) {
        get_user_filter_value(frm).then(({ filterBy, filterValue }) => {
            if (!filterValue) {
                state.loadingEmployees = false;
                update_ot_roster(frm);
                frappe.show_alert({
                    message: __('Current user does not have a valid {0} value', [filterBy]),
                    indicator: 'red'
                });
                return;
            }
            if (filterBy === 'custom_group' && groupValue !== filterValue) {
                state.loadingEmployees = false;
                update_ot_roster(frm);
                frappe.show_alert({
                    message: __('You can only select employees from your own group: {0}', [filterValue]),
                    indicator: 'red'
                });
                return;
            }
            const filters = Object.assign({}, base_filters);
            filters[filterBy] = filterValue;
            load_with_filters(filters);
        });
    } else {
        load_with_filters(base_filters);
    }
}

function clear_selected_employees(frm) {
    const state = _get_dialog_state(frm);
    if (state.selectedEmployees.size === 0) {
        frappe.show_alert({
            message: __('No employees selected to clear'),
            indicator: 'orange'
        });
        return;
    }

    frappe.confirm(__('Are you sure you want to clear all selected employees?'), () => {
        state.selectedEmployees.clear();
        state.autoUnticked.clear();
        update_ot_roster(frm);
        update_ot_chips(frm);
        frappe.show_alert({
            message: __('All selected employees cleared'),
            indicator: 'blue'
        });
    });
}

// reloaded: the "registered in another form" map was just reloaded (see below)
function save_overtime_registration_native(frm, reloaded) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    if (!dialog) return;

    if (state.selectedEmployees.size === 0) {
        frappe.show_alert({
            message: __('Please select at least one employee'),
            indicator: 'red'
        });
        return;
    }

    const selectedDays = ot_day_fields().filter(d => state.selectedDays.has(d));
    if (selectedDays.length === 0) {
        frappe.show_alert({
            message: __('Please select at least one day'),
            indicator: 'red'
        });
        return;
    }

    const reason = dialog.get_value('reason');
    if (!reason) {
        frappe.show_alert({
            message: __('Please enter a reason for overtime'),
            indicator: 'red'
        });
        return;
    }

    const begin_time = dialog.get_value('time_begin');
    const end_time = dialog.get_value('time_end');
    const shift_type = dialog.get_value('shift_type') || '';
    const begin_minutes = ot_time_to_minutes(begin_time);
    const end_minutes = ot_time_to_minutes(end_time);
    if (begin_minutes === null || end_minutes === null || begin_minutes >= end_minutes) {
        frappe.show_alert({
            message: __('Begin Time must be before End Time'),
            indicator: 'red'
        });
        return;
    }

    // Reload the forms registered elsewhere first: another user may have saved one
    // since the dialog was opened (the roster then unticks / marks those employees)
    if (!reloaded) {
        const $btn = dialog.get_primary_btn();
        $btn.prop('disabled', true);
        load_ot_registered_elsewhere(frm, { keep: true }).finally(() => {
            $btn.prop('disabled', false);
            if (state.currentDialog === dialog) save_overtime_registration_native(frm, true);
        });
        return;
    }

    const monday = ot_monday_of_week(state.weekOffset);
    const day_fields = ot_day_fields();
    const duration_hours = (end_minutes - begin_minutes) / 60;

    // Conflict = same employee + same date + identical/overlapping time vs an
    // existing row (earlier batch, manual entry, saved data): the user chooses
    // to replace the old rows or keep them. Adjacent times are not a conflict.
    const existing_rows = (frm.doc.ot_employees || [])
        .filter(d => d.employee && d.date && d.begin_time && d.end_time);
    const clean = [];
    const conflicts = [];
    let skipped_elsewhere = 0;   // already registered in ANOTHER form → never added (option a)
    // identical row (same employee, date, begin and end time; reason not compared) already
    // in THIS form → skipped, no question (user 10/12/2026)
    let skipped_same = 0;
    const same_time = (a, b) => String(a || '').slice(0, 5) === String(b || '').slice(0, 5);
    state.selectedEmployees.forEach(employee => {
        selectedDays.forEach(day => {
            const date = new Date(monday);
            date.setDate(monday.getDate() + day_fields.indexOf(day));
            const date_str = ot_format_ymd(date);
            if (ot_registered_on(state, employee.name, date_str, [begin_minutes, end_minutes]).length) {
                skipped_elsewhere++;
                return;
            }
            const matches = existing_rows.filter(d => d.employee === employee.name
                && d.date === date_str
                && times_overlap(begin_time, end_time, d.begin_time, d.end_time));
            // another shift chosen for the same time is a change: ask to replace the row
            if (matches.some(d => same_time(d.begin_time, begin_time) && same_time(d.end_time, end_time)
                && (d.shift_type || '') === shift_type)) {
                skipped_same++;
            } else if (matches.length) {
                conflicts.push({ employee: employee, date: date_str, matches: matches });
            } else {
                clean.push({ employee: employee, date: date_str });
            }
        });
    });

    if (skipped_elsewhere) {
        frappe.show_alert({
            message: (!clean.length && !conflicts.length)
                ? __('Every selected employee is already registered on the selected days in another form.')
                : __('Skipped {0} row(s) already registered in another form', [skipped_elsewhere]),
            indicator: 'orange'
        }, 8);
        if (!clean.length && !conflicts.length && !skipped_same) return;
    }
    if (skipped_same) {
        frappe.show_alert({
            message: __('Skipped {0} row(s) already in this form with the same time', [skipped_same]),
            indicator: 'blue'
        }, 6);
        if (!clean.length && !conflicts.length) return;
    }

    const as_cell = (c, replaces) => ({
        employee: c.employee.name,
        employee_name: c.employee.employee_name || c.employee.name,
        group: c.employee.custom_group || '',
        date: c.date,
        begin_time: begin_time,
        end_time: end_time,
        shift_type: shift_type,
        reason: reason,
        replaces: replaces || []
    });
    const kept_alert = (n) => frappe.show_alert({
        message: __('Kept existing rows — skipped {0} entry(ies)', [n]),
        indicator: 'orange'
    });

    // The server checks every cell first (precheck_ot): valid cells and cells with only
    // warnings are added, blocked cells stay in the List tab (red) with the reason.
    const add = (cells, kept_conflicts) => {
        if (!cells.length) {
            if (kept_conflicts) kept_alert(kept_conflicts);
            return;
        }
        ot_add_cells(frm, cells).then(res => {
            if (!res) return;
            if (res.row_names.length) {
                // Batch mode: stay open for the next batch without re-picking the group.
                // Days reset; employees, time and reason stay (pick other days for the
                // same people, or untick / change group for another batch).
                state.addedBatches.push({ rows: res.row_names, row_hours: duration_hours });
                state.selectedDays.clear();
                state.lastReason = reason;
                render_ot_day_tiles(frm);
                update_ot_roster(frm);
                update_ot_chips(frm);
                update_ot_session(frm);
                // On phones the day tiles are far above the roster — bring them back
                // into view for the next batch
                if (window.matchMedia('(max-width: 767px), (pointer: coarse)').matches && state.currentDialog) {
                    state.currentDialog.$wrapper.animate({ scrollTop: 0 }, 200);
                }
            }
            ot_report_added(res);
            if (kept_conflicts) kept_alert(kept_conflicts);
        });
    };

    if (!conflicts.length) {
        add(clean.map(c => as_cell(c)));
        return;
    }

    const new_time = String(begin_time).slice(0, 5) + '-' + String(end_time).slice(0, 5)
        + (shift_type ? ' · ' + __(shift_type) : '');
    const items = conflicts.map(c => c.matches.map(m =>
        '<li><b>' + ot_esc(c.employee.name) + '</b> ' + ot_esc(c.employee.employee_name || '')
        + ' — ' + frappe.datetime.str_to_user(c.date) + ': '
        + __('old row #{0} ({1}-{2}) → new {3}', [
            m.idx,
            String(m.begin_time || '').slice(0, 5),
            String(m.end_time || '').slice(0, 5) + (m.shift_type ? ' · ' + __(m.shift_type) : ''),
            new_time
        ])
        + '</li>').join('')).join('');

    frappe.confirm(
        '<p>' + __('{0} entry(ies) overlap existing rows (same employee, same date, same/overlapping time):', [conflicts.length]) + '</p>'
        + '<ul>' + items + '</ul>'
        + '<p><b>' + __('Replace the old row(s) with the new time?') + '</b></p>',
        function () {
            // an old row is removed only if the cell replacing it is accepted
            add(clean.map(c => as_cell(c)).concat(conflicts.map(c => as_cell(c, c.matches.map(m => m.name)))));
        },
        function () {
            add(clean.map(c => as_cell(c)), conflicts.length);
        }
    );
}

// Check `cells` with the server, then add the accepted ones to the form.
// cell = {employee, employee_name, group, date, begin_time, end_time, shift_type, reason, replaces: [row names]}
// Resolves {accepted, blocked, replaced, row_names, checked}. A network / server error adds
// every cell (checked = false): the save is checked again anyway.
function ot_add_cells(frm, cells) {
    const state = _get_dialog_state(frm);
    if (!cells.length) return Promise.resolve(null);
    const dialog = state.currentDialog;
    const $btn = dialog ? dialog.get_primary_btn() : null;
    if ($btn) $btn.prop('disabled', true);

    cells.forEach(c => { c.preview_name = OT_PREVIEW_PREFIX + (++state.previewSeq); });
    const replaced = new Set();
    cells.forEach(c => (c.replaces || []).forEach(n => replaced.add(n)));

    return ot_precheck(frm, {
        exclude: replaced,
        preview: cells.map(c => ({
            name: c.preview_name, employee: c.employee, employee_name: c.employee_name, group: c.group,
            date: c.date, begin_time: c.begin_time, end_time: c.end_time, shift_type: c.shift_type || '',
            reason: c.reason
        }))
    }).then(issues => ({ issues: issues, checked: true }), err => {
        console.error('precheck_ot failed — cells added without the check', err);
        return { issues: [], checked: false };
    }).then(({ issues, checked }) => {
        // issues naming a cell about to be added (rows[0] is the cell to blame)
        const by_cell = new Map();
        issues.forEach(i => (i.rows || []).forEach(n => {
            if (!String(n).startsWith(OT_PREVIEW_PREFIX)) return;
            if (!by_cell.has(n)) by_cell.set(n, []);
            by_cell.get(n).push(i);
        }));
        const accepted = [];
        const blocked = [];
        cells.forEach(c => {
            c.issues = by_cell.get(c.preview_name) || [];
            (c.issues.some(i => i.level === 'block') ? blocked : accepted).push(c);
        });

        const rows = frm.doc.ot_employees || [];
        const remove = new Set();
        accepted.forEach(c => (c.replaces || []).forEach(n => remove.add(n)));
        remove.forEach(n => {
            const d = rows.find(r => r.name === n);
            if (d) frappe.model.clear_doc(d.doctype, d.name);
            delete state.cellIssues[n];
        });

        const row_names = [];
        accepted.forEach(c => {
            const child = frm.add_child('ot_employees');
            child.employee = c.employee;
            child.employee_name = c.employee_name || c.employee;
            if (c.group) child.group = c.group;
            child.date = c.date;
            child.begin_time = c.begin_time;
            child.end_time = c.end_time;
            child.shift_type = c.shift_type || '';
            child.reason = c.reason;
            row_names.push(child.name);
            c.row_name = child.name;
        });
        // Orange cells: the warnings of this check, for every row of the form it names (a
        // monthly / yearly total covers older rows too) — rebuilt each time, so a total is
        // never listed twice with an old number. Blocked cells are not in the form.
        if (checked) {
            const new_name = new Map(accepted.map(c => [c.preview_name, c.row_name]));
            const fresh = {};
            issues.filter(i => i.level === 'warn').forEach(i => new Set(i.rows || []).forEach(n => {
                const row = new_name.get(n) || n;
                if (String(row).startsWith(OT_PREVIEW_PREFIX)) return;
                (fresh[row] = fresh[row] || []).push(i);
            }));
            state.cellIssues = fresh;
        }

        // a new attempt for the same employee + day (time corrected, or the same time again)
        // replaces the earlier blocked cell
        const day_key = c => c.employee + '|' + c.date;
        const checked_days = new Set(cells.map(day_key));
        state.blockedCells = state.blockedCells.filter(c => !checked_days.has(day_key(c))).concat(blocked.map(c => ({
            id: c.preview_name, employee: c.employee, employee_name: c.employee_name, group: c.group,
            date: c.date, begin_time: c.begin_time, end_time: c.end_time, shift_type: c.shift_type,
            reason: c.reason, issues: c.issues
        })));

        if (accepted.length || remove.size) {
            frm.dirty();
            frm.refresh_field('ot_employees');
            ot_sync_common_reason(frm);
        }
        refresh_ot_list_tab(frm);
        return { accepted: accepted, blocked: blocked, replaced: remove.size, row_names: row_names, checked: checked };
    }).finally(() => {
        if ($btn) $btn.prop('disabled', false);
    });
}

function ot_report_added(res) {
    const employees = new Set(res.accepted.map(c => c.employee)).size;
    const days = new Set(res.accepted.map(c => c.date)).size;
    if (res.blocked.length) {
        frappe.show_alert({
            message: res.accepted.length
                ? __('Added {0} row(s), {1} cell(s) blocked — see the List tab', [res.accepted.length, res.blocked.length])
                : __('{0} cell(s) blocked, nothing added — see the List tab', [res.blocked.length]),
            indicator: res.accepted.length ? 'orange' : 'red'
        }, 10);
    } else if (res.accepted.length) {
        frappe.show_alert({
            message: __('Successfully added {0} employee(s) for {1} day(s)', [employees, days]),
            indicator: 'green'
        });
    }
    if (res.replaced) {
        frappe.show_alert({ message: __('Replaced {0} existing row(s)', [res.replaced]), indicator: 'blue' });
    }
    if (!res.checked) {
        frappe.show_alert({
            message: __('Could not check the rules now — they will be checked when saving'),
            indicator: 'orange'
        }, 8);
    }
}

// Batches of this dialog session still (partly) in the form: rows deleted from the
// List tab or the grid no longer count.
function ot_live_batches(frm) {
    const state = _get_dialog_state(frm);
    const present = new Set((frm.doc.ot_employees || []).map(d => d.name));
    return state.addedBatches
        .map(b => ({ batch: b, rows: b.rows.filter(n => present.has(n)) }))
        .filter(x => x.rows.length);
}

function update_ot_session(frm) {
    const state = _get_dialog_state(frm);
    if (!state.currentDialog) return;
    const $session = state.currentDialog.$wrapper.find('.ot-session');
    if (!$session.length) return;

    const live = ot_live_batches(frm);
    if (!live.length) {
        $session.hide().empty();
        return;
    }

    const total_rows = live.reduce((sum, x) => sum + x.rows.length, 0);
    const total_hours = live.reduce((sum, x) => sum + x.rows.length * (x.batch.row_hours || 0), 0);
    $session.show().html(
        '<span>✓ ' + __('{0} batch(es) added · {1} row(s) · {2} man-hours', [
            '<b>' + live.length + '</b>',
            '<b>' + total_rows + '</b>',
            '<b>' + ot_num(total_hours) + '</b>'
        ]) + '</span>'
        + '<button type="button" class="ot-linkbtn ot-undo-batch">' + ot_esc(__('Undo last batch')) + '</button>'
    );
    $session.find('.ot-undo-batch').on('click', function () {
        undo_last_ot_batch(frm);
    });
}

function undo_last_ot_batch(frm) {
    const state = _get_dialog_state(frm);
    const live = ot_live_batches(frm);
    const last = live[live.length - 1];
    if (!last) return;
    state.addedBatches = state.addedBatches.slice(0, state.addedBatches.indexOf(last.batch));

    ot_delete_rows(frm, last.rows);
    frappe.show_alert({
        message: __('Removed last batch ({0} row(s))', [last.rows.length]),
        indicator: 'blue'
    });
}

// Delete rows of the form (List tab / Summary Table: one cell, or every row of one employee)
function ot_delete_rows(frm, names) {
    const state = _get_dialog_state(frm);
    const wanted = new Set(names);
    (frm.doc.ot_employees || []).filter(d => wanted.has(d.name)).forEach(d => {
        frappe.model.clear_doc(d.doctype, d.name);   // synchronous, renumbers idx
        delete state.cellIssues[d.name];
    });
    frm.dirty();
    frm.refresh_field('ot_employees');
    ot_sync_common_reason(frm);
    update_ot_session(frm);
    refresh_ot_list_tab(frm);
    update_ot_roster(frm);
}

// ---------------------------------------------------------------------------
// Employees × dates table, shared by "View Summary Table" and the List tab
// ("Danh sách") of the employee dialog.
// cell = {kind: 'added' | 'preview' | 'blocked', row (form row name), id (blocked
//         cell), employee, employee_name, group, date, begin_time, end_time,
//         reason, warn, tip}
// Totals only count rows of the form (kind 'added').
// ---------------------------------------------------------------------------
function ot_row_cell(d) {
    return {
        kind: 'added', row: d.name, employee: d.employee, employee_name: d.employee_name,
        group: d.group, date: d.date, begin_time: d.begin_time, end_time: d.end_time,
        shift_type: d.shift_type, reason: d.reason
    };
}

function ot_cell_key(c) {
    return [c.employee, c.date, String(c.begin_time || '').slice(0, 5), String(c.end_time || '').slice(0, 5)].join('|');
}

// Hours of a row / cell: same formula as row_ot_hours() on the server — on Sundays the lunch
// break is taken off (08:00–17:00 = 8h), as attendance does
function ot_cell_hours(c) {
    const b = ot_time_to_minutes(c.begin_time);
    const e = ot_time_to_minutes(c.end_time);
    if (b === null || e === null || e <= b) return 0;
    const sunday = c.date && new Date(c.date + 'T00:00:00').getDay() === 0;
    const lunch = sunday && ot_sunday_break.length
        ? Math.max(Math.min(e, ot_sunday_break[1]) - Math.max(b, ot_sunday_break[0]), 0) : 0;
    return (e - b - lunch) / 60;
}

function ot_cell_time(c) {
    return (c.begin_time && c.end_time)
        ? '<span class="ot-t">' + ot_esc(String(c.begin_time).slice(0, 5)) + '</span>'
        + '<span class="ot-t-dash">-</span>'
        + '<span class="ot-t">' + ot_esc(String(c.end_time).slice(0, 5)) + '</span>'
        : '';
}

function ot_slot_html(c, editable) {
    const kind = c.kind || 'added';
    const tip = c.tip || c.reason || '';
    let html = '<div class="ot-slot ot-slot-' + kind + (c.warn ? ' ot-slot-warn' : '') + '"'
        + (c.row ? ' data-row="' + ot_esc(c.row) + '"' : '')
        + (c.id ? ' data-cell="' + ot_esc(c.id) + '"' : '')
        + (tip ? ' title="' + ot_esc(tip) + '"' : '') + '>' + ot_cell_time(c);
    if (kind === 'blocked') html += '<span class="ot-slot-flag" aria-hidden="true">!</span>';
    else if (c.warn) html += '<span class="ot-slot-flag" aria-hidden="true">⚠</span>';
    if (c.shift_type) html += '<span class="ot-slot-shift">' + ot_esc(__(c.shift_type)) + '</span>';
    if (editable && kind === 'added' && c.row) {
        html += '<button type="button" class="ot-slot-del" data-row="' + ot_esc(c.row) + '" title="'
            + ot_esc(__('Delete this row')) + '" aria-label="' + ot_esc(__('Delete this row')) + '">×</button>';
    }
    return html + '</div>';
}

// opts.editable: delete buttons on rows of the form (List tab)
function build_ot_pivot_html(cells, opts) {
    opts = opts || {};
    const editable = !!opts.editable;
    const dates = Array.from(new Set(cells.map(c => c.date))).sort();
    const byEmployee = new Map();
    let added_rows = 0;
    cells.forEach(c => {
        if (!byEmployee.has(c.employee)) {
            byEmployee.set(c.employee, { employee_name: '', group: '', cells: {}, total: 0, rows: 0 });
        }
        const emp = byEmployee.get(c.employee);
        emp.employee_name = emp.employee_name || c.employee_name || '';
        emp.group = emp.group || c.group || '';
        (emp.cells[c.date] = emp.cells[c.date] || []).push(c);
        if ((c.kind || 'added') === 'added') {
            emp.total += ot_cell_hours(c);
            emp.rows++;
            added_rows++;
        }
    });

    const dayNames = [__('Sun'), __('Mon'), __('Tue'), __('Wed'), __('Thu'), __('Fri'), __('Sat')];
    const colTotals = {};
    let grand = 0;

    let head = '<tr><th class="ot-pivot-no">' + ot_esc(__('No.', null, 'OT summary row number')) + '</th>'
        + '<th class="ot-pivot-emp">' + ot_esc(__('Employee')) + '</th>'
        + '<th class="ot-pivot-grp">' + ot_esc(__('Group')) + '</th>'
        + '<th class="ot-pivot-note-h">' + ot_esc(__('Note', null, 'OT summary maternity note')) + '</th>';
    dates.forEach(dt => {
        const dobj = new Date(dt);
        head += '<th>' + ot_esc(dayNames[dobj.getDay()]) + '<br>' + ot_format_dm(dobj) + '</th>';
        colTotals[dt] = 0;
    });
    head += '<th>' + ot_esc(__('Total (h)')) + '</th></tr>';

    // no sorting: employees in the order they were added (first row of each employee)
    const employees = Array.from(byEmployee.keys());
    let body = '';
    employees.forEach((empId, idx) => {
        const emp = byEmployee.get(empId);
        const del = editable && emp.rows
            ? '<button type="button" class="ot-emp-del" data-emp="' + ot_esc(empId) + '" title="'
            + ot_esc(__('Delete every row of this employee')) + '" aria-label="'
            + ot_esc(__('Delete every row of this employee')) + '">×</button>'
            : '';
        body += '<tr><td class="ot-pivot-no">' + (idx + 1) + '</td>'
            + '<td class="ot-pivot-emp"><b class="ot-pivot-id">' + ot_esc(empId) + '</b> '
            + '<span class="ot-pivot-name">' + ot_esc(emp.employee_name) + '</span>' + del + '</td>'
            + '<td class="ot-pivot-grp">' + ot_esc(emp.group) + '</td>'
            + '<td class="ot-pivot-note" data-emp="' + ot_esc(empId) + '"></td>';
        dates.forEach(dt => {
            const list = (emp.cells[dt] || []).slice().sort((a, b) =>
                (ot_time_to_minutes(a.begin_time) || 0) - (ot_time_to_minutes(b.begin_time) || 0));
            if (!list.length) {
                body += '<td class="ot-pivot-off">–</td>';
                return;
            }
            body += '<td class="ot-pivot-on">' + list.map(c => ot_slot_html(c, editable)).join('') + '</td>';
            colTotals[dt] += list.reduce((sum, c) => sum + ((c.kind || 'added') === 'added' ? ot_cell_hours(c) : 0), 0);
        });
        grand += emp.total;
        body += '<td class="ot-pivot-total">' + ot_num(emp.total) + '</td></tr>';
    });

    // One cell per leading column (no colspan): columns hidden on phones
    // would otherwise shift the totals under the wrong dates
    let foot = '<tr class="ot-pivot-footrow"><td class="ot-pivot-no"></td>'
        + '<td class="ot-pivot-emp">' + ot_esc(__('Total (h)')) + '</td>'
        + '<td class="ot-pivot-grp"></td><td class="ot-pivot-note-h"></td>';
    dates.forEach(dt => {
        foot += '<td>' + ot_num(colTotals[dt]) + '</td>';
    });
    foot += '<td class="ot-pivot-total">' + ot_num(grand) + '</td></tr>';

    return {
        html: '<div class="ot-pivot"><table><thead>' + head + '</thead><tbody>' + body + foot + '</tbody></table></div>',
        employees: employees,
        dates: dates,
        rows: added_rows,
        total_hours: grand
    };
}

// Note column: employees who finish the shift early (pregnant / maternity leave /
// young child) on at least one of the dates — same rule as the pre-save check
// (server: get_ot_maternity_benefits). Filled asynchronously; `cache` ({}) keeps the
// last answer so re-drawing the List tab does not call the server again.
function fill_ot_pivot_notes($scope, employees, dates, cache) {
    if (!employees.length || !dates.length) return;
    const key = employees.join(',') + '|' + dates.join(',');
    const apply = res => {
        const by_emp = (res && res.employees) || {};
        const early = __('Shift ends {0} hour(s) early', [ot_num(flt((res && res.hours) || 1))]);
        const icons = {
            'Pregnant': ['\u{1F930}', __('Pregnant')],
            'Maternity Leave': ['\u{1F931}', __('Maternity Leave')],
            'Young Child': ['\u{1F476}', __('Young child under 12 months')]
        };
        $scope.find('.ot-pivot-note').each(function () {
            const phases = by_emp[$(this).attr('data-emp')];
            if (!phases) return;
            $(this).html(phases.filter(p => icons[p]).map(p =>
                '<span title="' + ot_esc(icons[p][1] + ' — ' + early) + '">' + icons[p][0] + '</span>'
            ).join(' '));
        });
    };
    if (cache && cache.key === key && cache.data) {
        apply(cache.data);
        return;
    }
    if (cache) cache.wanted = key;
    frappe.xcall(
        'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration.get_ot_maternity_benefits',
        { employees: employees, dates: dates }
    ).then(res => {
        if (cache) {
            if (cache.wanted !== key) return;   // the table changed meanwhile
            cache.key = key;
            cache.data = res;
        }
        apply(res);
    }).catch(() => { /* API error — leave the notes empty, the table still works */ });
}

// "View Summary Table": from the current (possibly unsaved) rows. While the form's rows
// can be deleted, × removes rows as in the List tab of the employee dialog.
function show_ot_pivot_dialog(frm) {
    ensure_ot_dialog_styles();

    const ot_rows = () => (frm.doc.ot_employees || []).filter(d => d.employee && d.date);
    if (!ot_rows().length) {
        frappe.show_alert({
            message: __('No overtime entries yet'),
            indicator: 'orange'
        });
        return;
    }
    const editable = ot_rows_deletable(frm);
    const start_rows = ot_rows().length;

    const dialog = new frappe.ui.Dialog({
        title: __('Summary Table') + (frm.doc.name ? ' — ' + frm.doc.name : ''),
        size: 'extra-large',
        fields: [{ fieldtype: 'HTML', fieldname: 'pivot_html' }]
    });
    dialog.show();
    dialog.$wrapper.addClass('ot-reg-modal');
    const $w = dialog.get_field('pivot_html').$wrapper;
    const notes = {};
    const render = () => {
        const entries = ot_rows();
        const deleted = start_rows - entries.length;
        // the deletion is in the form only: say so until the form is saved
        const unsaved = deleted > 0
            ? '<div class="ot-pivot-unsaved">' + ot_esc(__('{0} row(s) deleted. Save the form to keep the change.', [deleted])) + '</div>'
            : '';
        if (!entries.length) {
            $w.html(unsaved + '<div class="ot-list-empty">' + ot_esc(__('No overtime entries yet')) + '</div>');
            return;
        }
        const pivot = build_ot_pivot_html(entries.map(ot_row_cell), { editable });
        const summary = __('{0} employee(s) · {1} day(s) · {2} row(s)',
            [pivot.employees.length, pivot.dates.length, pivot.rows]);
        const x = '<span class="ot-x-key" aria-hidden="true">×</span>';
        const help = editable
            ? '<div class="ot-pivot-help">' + __('Delete: {0} in a cell removes that day · {0} next to a name removes every day of the employee (asks first)', [x]) + '</div>'
            : '';
        $w.html('<div class="ot-pivot-summary">' + ot_esc(summary) + '</div>' + help + unsaved + pivot.html);
        fill_ot_pivot_notes($w, pivot.employees, pivot.dates, notes);
    };
    render();
    if (editable) ot_bind_pivot_delete($w, frm, render);
}

// The form's own rule for deleting rows of the OT table: draft, write permission, the
// workflow and the "synced to MongoDB" lock (frm.set_read_only) all end up in the grid
function ot_rows_deletable(frm) {
    // Confirmed registration: frm.set_read_only() gives the form a new perm array, but the
    // grid keeps the old one and still reports "Write" -> check the lock itself
    if (ot_synced_locked(frm)) return false;
    const grid = frm.fields_dict.ot_employees && frm.fields_dict.ot_employees.grid;
    return !!grid && grid.is_editable() && !grid.df.cannot_delete_rows;
}

// × on a cell deletes that row; × next to a name deletes every row of the employee (asks first)
function ot_bind_pivot_delete($scope, frm, after) {
    const done = () => after && after();
    $scope.on('click.ot', '.ot-slot-del', function (e) {
        e.stopPropagation();
        const name = $(this).attr('data-row');
        const d = (frm.doc.ot_employees || []).find(r => r.name === name);
        if (!d) return;
        // Same Yes / No confirm as × next to the name (user 08/12/2026)
        // "Monday 14/12/2026" (vi: "Thứ 2 14/12/2026")
        const weekday = d.date ? [__('Sunday', null, 'OT weekday'), __('Monday', null, 'OT weekday'),
        __('Tuesday', null, 'OT weekday'), __('Wednesday', null, 'OT weekday'), __('Thursday', null, 'OT weekday'),
        __('Friday', null, 'OT weekday'), __('Saturday', null, 'OT weekday')][new Date(d.date + 'T00:00:00').getDay()] + ' ' : '';
        const what = '<b>' + ot_esc(d.employee) + (d.employee_name ? ' ' + ot_esc(d.employee_name) : '') + '</b>, '
            + ot_esc(weekday + (frappe.datetime.str_to_user(d.date) || '')) + ', '
            + ot_esc(String(d.begin_time || '').slice(0, 5)) + '–' + ot_esc(String(d.end_time || '').slice(0, 5));
        frappe.confirm(__('Delete this overtime row: {0}?', [what]), () => {
            ot_delete_rows(frm, [name]);
            done();
        });
    });
    $scope.on('click.ot', '.ot-emp-del', function () {
        const emp = $(this).attr('data-emp');
        const names = (frm.doc.ot_employees || []).filter(d => d.employee === emp).map(d => d.name);
        if (!names.length) return;
        frappe.confirm(__('Delete all {0} row(s) of {1}?', [names.length, '<b>' + ot_esc(emp) + '</b>']), () => {
            ot_delete_rows(frm, names);
            done();
        });
    });
}

// ── Tabs of the employee dialog: "Select" (plan + roster) / "List" (the table) ──
function inject_ot_tabs(frm) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    const $modal_body = dialog.$wrapper.find('.modal-body').first();
    if ($modal_body.find('.ot-tabs').length) return;
    const $tabs = $(`<div class="ot-tabs" role="tablist">
        <button type="button" role="tab" class="ot-tab active" data-tab="pick" aria-selected="true">${ot_esc(__('Select'))}</button>
        <button type="button" role="tab" class="ot-tab" data-tab="list" aria-selected="false">${ot_esc(__('List'))}
            <span class="ot-tab-count">0</span><span class="ot-tab-blocked" hidden></span>
        </button>
    </div>`);
    $modal_body.prepend($tabs);
    $('<div class="ot-list-pane" role="tabpanel" hidden></div>').insertAfter($(dialog.body));
    $tabs.on('click', '.ot-tab', function () {
        ot_switch_tab(frm, $(this).attr('data-tab'));
    });
    refresh_ot_list_tab(frm);
}

function ot_switch_tab(frm, tab) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    if (!dialog) return;
    state.activeTab = tab;
    dialog.$wrapper.find('.ot-tab').each(function () {
        const on = $(this).attr('data-tab') === tab;
        $(this).toggleClass('active', on).attr('aria-selected', String(on));
    });
    $(dialog.body).toggle(tab === 'pick');
    dialog.$wrapper.find('.ot-list-pane').prop('hidden', tab !== 'list');
    if (tab === 'list') render_ot_list_pane(frm);
}

// Badge (rows of the form, blocked cells) + redraw the List tab when it is open
function refresh_ot_list_tab(frm) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    if (!dialog) return;
    const rows = (frm.doc.ot_employees || []).filter(d => d.employee && d.date).length;
    dialog.$wrapper.find('.ot-tab-count').text(rows);
    const blocked = state.blockedCells.length;
    dialog.$wrapper.find('.ot-tab-blocked').prop('hidden', !blocked).text(blocked || '')
        .attr('title', blocked ? __('{0} cell(s) blocked, not added', [blocked]) : '');
    if (state.activeTab === 'list') {
        clearTimeout(state.listTimer);
        state.listTimer = setTimeout(() => render_ot_list_pane(frm), 60);
    }
}

// Cells "Add Selected" would add now (light cells): selected employees × days, minus
// the days already registered in another form (skipped when adding)
function ot_preview_cells(frm) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    const win = ot_dialog_window(state);
    if (!dialog || !win || !state.selectedEmployees.size) return [];
    const week = ot_week_dates(state);
    const dates = ot_day_fields().map((d, i) => (state.selectedDays.has(d) ? week[i] : null)).filter(Boolean);
    const begin = dialog.get_value('time_begin');
    const end = dialog.get_value('time_end');
    const cells = [];
    state.selectedEmployees.forEach(emp => dates.forEach(date => {
        if (ot_registered_on(state, emp.name, date, win).length) return;
        cells.push({
            kind: 'preview', employee: emp.name, employee_name: emp.employee_name, group: emp.custom_group,
            date: date, begin_time: begin, end_time: end, shift_type: dialog.get_value('shift_type') || ''
        });
    }));
    return cells;
}

function render_ot_list_pane(frm) {
    const state = _get_dialog_state(frm);
    const dialog = state.currentDialog;
    if (!dialog) return;
    const $pane = dialog.$wrapper.find('.ot-list-pane');
    if (!$pane.length) return;

    const cells = (frm.doc.ot_employees || []).filter(d => d.employee && d.date).map(d => {
        const c = ot_row_cell(d);
        const warnings = state.cellIssues[d.name] || [];
        if (warnings.length) {
            c.warn = true;
            c.tip = warnings.map(ot_issue_text).join('\n');
        }
        return c;
    });
    state.blockedCells.forEach(b => cells.push(Object.assign({}, b, {
        kind: 'blocked',
        tip: b.issues.filter(i => i.level === 'block').map(ot_issue_text).join('\n')
    })));
    // a cell refused at Add Selected is drawn once (red), not again as "selected"
    const blocked_keys = new Set(state.blockedCells.map(ot_cell_key));
    const preview = ot_preview_cells(frm).filter(c => !blocked_keys.has(ot_cell_key(c)));
    preview.forEach(c => cells.push(c));

    if (!cells.length) {
        $pane.html('<div class="ot-list-empty">'
            + ot_esc(__('No rows yet. Choose employees and days in the Select tab, then press Add Selected.')) + '</div>');
        return;
    }

    const pivot = build_ot_pivot_html(cells, { editable: true });
    const summary = [__('{0} employee(s) · {1} day(s) · {2} row(s) · {3} man-hours',
        [pivot.employees.length, pivot.dates.length, pivot.rows, ot_num(pivot.total_hours)])];
    if (preview.length) summary.push(__('{0} cell(s) selected, not added yet', [preview.length]));
    const legend = '<div class="ot-legend">'
        + '<span><i class="lg-preview"></i>' + ot_esc(__('Selected, not added yet')) + '</span>'
        + '<span><i class="lg-blocked"></i>' + ot_esc(__('Blocked, not added')) + '</span>'
        + '<span><i class="lg-warn"></i>' + ot_esc(__('Added, with a warning')) + '</span></div>';
    $pane.html('<div class="ot-list-head"><div class="ot-pivot-summary">' + ot_esc(summary.join(' · ')) + '</div>'
        + legend + '</div>' + pivot.html + ot_list_issues_html(frm));
    fill_ot_pivot_notes($pane, pivot.employees, pivot.dates, state.noteCache);

    $pane.off('click.ot');
    ot_bind_pivot_delete($pane, frm);   // ot_delete_rows redraws this tab
    $pane.on('click.ot', '.ot-slot-blocked', function () {
        const $item = $pane.find('.ot-issue[data-cell="' + $(this).attr('data-cell') + '"]');
        if (!$item.length) return;
        $item[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
        $item.addClass('flash');
        setTimeout(() => $item.removeClass('flash'), 900);
    });
    $pane.on('click.ot', '[data-discard]', function () {
        const id = $(this).attr('data-discard');
        state.blockedCells = state.blockedCells.filter(c => c.id !== id);
        refresh_ot_list_tab(frm);
    });
    $pane.on('click.ot', '[data-fix]', function () {
        ot_fix_blocked_cell(frm, $(this).attr('data-fix'));
    });
    $pane.on('click.ot', '[data-del-row]', function () {
        ot_delete_rows(frm, [$(this).attr('data-del-row')]);
    });
}

// Under the table: blocked cells (reason + fix / discard) and the warnings of added rows
function ot_list_issues_html(frm) {
    const state = _get_dialog_state(frm);
    const who = c => '<b>' + ot_esc(c.employee) + '</b> <span class="ot-muted">'
        + ot_esc(c.employee_name || '') + ' · ' + ot_esc(frappe.datetime.str_to_user(c.date))
        + ' · ' + ot_esc(String(c.begin_time || '').slice(0, 5)) + '–' + ot_esc(String(c.end_time || '').slice(0, 5))
        + '</span>';
    let html = '';

    if (state.blockedCells.length) {
        html += '<div class="ot-issues-title">' + ot_esc(__('Blocked, not added ({0})', [state.blockedCells.length])) + '</div>';
        state.blockedCells.forEach(c => {
            const blocks = c.issues.filter(i => i.level === 'block');
            const trim = blocks.find(i => i.fix && i.fix.type === 'trim' && (i.rows || [])[0] === c.id);
            html += '<div class="ot-issue blocked" data-cell="' + ot_esc(c.id) + '">'
                + '<div class="ot-issue-who">' + who(c) + '</div>'
                + blocks.map(i => '<div class="ot-issue-msg">' + i.message + '</div>').join('')
                + '<div class="ot-issue-actions">'
                + (trim ? '<button type="button" class="btn btn-xs btn-default" data-fix="' + ot_esc(c.id) + '">'
                    + __('Change to {0}', [ot_esc(trim.fix.begin.slice(0, 5) + '–' + trim.fix.end.slice(0, 5))]) + '</button>' : '')
                + '<button type="button" class="btn btn-xs btn-default" data-discard="' + ot_esc(c.id) + '">'
                + ot_esc(__('Discard')) + '</button></div></div>';
        });
    }

    // warnings: one entry per issue (a monthly-limit warning covers several cells)
    const seen = new Map();
    (frm.doc.ot_employees || []).forEach(d => (state.cellIssues[d.name] || []).forEach(i => {
        const key = i.code + '|' + i.employee + '|' + i.message;
        if (!seen.has(key)) seen.set(key, { issue: i, rows: [] });
        seen.get(key).rows.push(d);
    }));
    if (seen.size) {
        html += '<div class="ot-issues-title">' + ot_esc(__('Warnings ({0})', [seen.size])) + '</div>';
        seen.forEach(({ issue, rows }) => {
            const single = rows.length === 1 ? rows[0] : null;
            // a shift warning covers several employees: its own label ("12 employees · 60 rows")
            const many = new Set(rows.map(d => d.employee)).size > 1;
            html += '<div class="ot-issue">'
                + '<div class="ot-issue-who">' + (single ? who(single)
                    : many ? '<b>' + issue.label + '</b>'
                    : '<b>' + ot_esc(issue.employee) + '</b> <span class="ot-muted">' + ot_esc(issue.employee_name || '')
                    + ' · ' + ot_esc(__('{0} row(s)', [rows.length])) + '</span>') + '</div>'
                + '<div class="ot-issue-msg">' + issue.message + '</div>'
                + (single && issue.fix && issue.fix.type === 'delete'
                    ? '<div class="ot-issue-actions"><button type="button" class="btn btn-xs btn-default" data-del-row="'
                    + ot_esc(single.name) + '">' + ot_esc(__('Delete this row')) + '</button></div>' : '')
                + '</div>';
        });
    }
    return html ? '<div class="ot-issues">' + html + '</div>' : '';
}

// Blocked cell → its suggested time (server fix "trim"), checked again before adding
function ot_fix_blocked_cell(frm, id) {
    const state = _get_dialog_state(frm);
    const c = state.blockedCells.find(x => x.id === id);
    if (!c) return;
    const trim = c.issues.find(i => i.level === 'block' && i.fix && i.fix.type === 'trim' && (i.rows || [])[0] === id);
    if (!trim) return;
    const cell = {
        employee: c.employee, employee_name: c.employee_name, group: c.group, date: c.date,
        begin_time: trim.fix.begin, end_time: trim.fix.end, shift_type: c.shift_type, reason: c.reason, replaces: []
    };
    state.blockedCells = state.blockedCells.filter(x => x.id !== id);
    ot_add_cells(frm, [cell]).then(res => {
        if (!res) return;
        if (res.row_names.length) {
            state.addedBatches.push({ rows: res.row_names, row_hours: ot_cell_hours(cell) });
            update_ot_session(frm);
        }
        ot_report_added(res);
    });
}

// ── Pre-save check (gom về 1 mối 07/12/2026) ────────────────────────────────
// The rules live on the server: precheck_ot runs the same check as validate() on the
// form as it is on screen.
//   blocking issues → show_ot_block_dialog: suggested fixes, "Apply fixes & check again"
//   only warnings   → show_ot_warnings_dialog: maternity cards (2 ways, as before) + the
//                      other warnings, "Save anyway"
//   network / server error → save: validate() still checks everything on the server
// Rows are matched by `name` (Frappe renumbers idx on delete, OTR-261112-0002).
// opts.warnings_ok: the warnings were already accepted, only blocking issues stop the save.
function check_all_before_save(frm, opts) {
    opts = opts || {};
    const save = () => {
        frm.pre_save_check_done = true;
        frm.save();
    };
    // Printed registration (Access Log "Print"): ask first, like Delete (user 08/12/2026).
    // Asked once per round of edits: "Save anyway" is kept until the form refreshes (after
    // the save or a reload), so re-checks after fixing rule errors do not ask again.
    // Not asked when nothing changed: Frappe then saves nothing ("No changes in document").
    const ot_ns = window.customize_erpnext && customize_erpnext.overtime;
    if (!frm.is_new() && frm.is_dirty() && !frm._ot_print_ok && ot_ns && ot_ns.confirm_printed_delete) {
        // The lookup freezes the page; "Do not save" / closing the dialog: nothing is saved,
        // the changes stay in the form
        ot_ns.confirm_printed_delete([frm.doc.name], () => {
            frm._ot_print_ok = true;
            check_all_before_save(frm, opts);
        }, 'edit');
        return;
    }
    // empty table: Frappe reports the missing mandatory table itself
    if (!(frm.doc.ot_employees || []).some(d => d.employee)) return save();
    // Consecutive slots of one employee on one day (17:00–19:00 + 19:00–20:00): merge /
    // keep the earliest / delete them all (user 11/12/2026). Asked before the rules check,
    // so the server checks the rows as they will be saved.
    const chains = ot_contiguous_chains(frm);
    if (chains.length) return show_ot_contiguous_dialog(frm, chains, () => check_all_before_save(frm, opts));
    if (frm._ot_checking) return;   // Save pressed again while checking
    frm._ot_checking = true;

    ot_precheck(frm).then(issues => {
        frm._ot_checking = false;
        const blocks = issues.filter(i => i.level === 'block');
        const warnings = issues.filter(i => i.level !== 'block');
        if (blocks.length) return show_ot_block_dialog(frm, blocks);
        if (!warnings.length || opts.warnings_ok) return save();
        show_ot_warnings_dialog(frm, warnings, save);
    }, e => {
        frm._ot_checking = false;
        console.error('Pre-save check failed — saving without it (the server checks again)', e);
        save();
    });
}

// Consecutive slots: same employee + same date, a row beginning exactly when another ends
// (17:00–19:00 + 19:00–20:00; a 1-minute gap is not consecutive). Returns chains of 2+
// rows, each sorted by begin time, chains in form order. Overlaps are the server's R4.
function ot_contiguous_chains(frm) {
    const groups = new Map();
    (frm.doc.ot_employees || []).forEach(row => {
        const b = ot_time_to_minutes(row.begin_time);
        const e = ot_time_to_minutes(row.end_time);
        if (!row.employee || !row.date || b === null || e === null || e <= b) return;
        const key = row.employee + '|' + row.date;
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push({ row, b, e });
    });
    const chains = [];
    groups.forEach(items => {
        items.sort((x, y) => x.b - y.b || x.e - y.e);
        let chain = [items[0]];
        items.slice(1).forEach(it => {
            // two different shifts chosen: not merged, the server refuses them (R20)
            const shift = (chain.find(c => c.row.shift_type) || { row: {} }).row.shift_type;
            const same_shift = !shift || !it.row.shift_type || shift === it.row.shift_type;
            if (it.b === chain[chain.length - 1].e && same_shift) {
                chain.push(it);
            } else {
                if (chain.length > 1) chains.push(chain);
                chain = [it];
            }
        });
        if (chain.length > 1) chains.push(chain);
    });
    return chains.sort((x, y) => Math.min(...x.map(c => c.row.idx)) - Math.min(...y.map(c => c.row.idx)));
}

// Merge: one row from the earliest begin to the latest end (the earliest row is kept, at its
// place); reasons = the distinct non-empty ones, "; ". Keep the earliest: the later rows are
// deleted. Delete all: every row of the chains, nothing saved (the user adds them again).
// Closing the dialog: nothing changed, nothing saved.
function show_ot_contiguous_dialog(frm, chains, go_on) {
    const fmt = t => String(t || '').slice(0, 5);
    const rows_html = chains.map(chain => {
        const first = chain[0].row;
        const last = chain[chain.length - 1].row;
        return '<tr><td>' + ot_esc(first.employee) + ' · ' + ot_esc(first.employee_name || '') + '</td>'
            + '<td>' + ot_esc(frappe.datetime.str_to_user(first.date)) + '</td>'
            + '<td>' + chain.map(c => ot_esc(fmt(c.row.begin_time) + '–' + fmt(c.row.end_time))).join(' + ') + '</td>'
            + '<td><b>' + ot_esc(fmt(first.begin_time) + '–' + fmt(last.end_time)) + '</b></td></tr>';
    }).join('');
    const row_count = chains.reduce((n, chain) => n + chain.length, 0);
    const html = '<p>' + ot_esc(__('{0} employee-day(s) have consecutive time slots (one slot begins when the previous one ends). What do you want to do?', [chains.length])) + '</p>'
        + '<div style="max-height: 50vh; overflow: auto;"><table class="table table-bordered table-sm" style="margin: 0;">'
        + '<thead><tr><th>' + ot_esc(__('Employee')) + '</th><th>' + ot_esc(__('Date')) + '</th>'
        + '<th>' + ot_esc(__('Time slots')) + '</th><th>' + ot_esc(__('After merging')) + '</th></tr></thead>'
        + '<tbody>' + rows_html + '</tbody></table></div>'
        + '<ul style="margin: 12px 0 0; padding-left: 18px;">'
        + '<li><b>' + ot_esc(__('Merge')) + '</b>: ' + ot_esc(__('one row per employee-day, from the first begin time to the last end time, then save')) + '</li>'
        + '<li><b>' + ot_esc(__('Keep the earliest slot')) + '</b>: ' + ot_esc(__('delete the later slots, then save')) + '</li>'
        + '<li><b>' + ot_esc(__('Delete all to re-add')) + '</b>: ' + ot_esc(__('delete these {0} row(s) without saving, then add them again with the right time', [row_count])) + '</li>'
        + '</ul>';

    const apply = (mode) => {
        dialog.hide();
        const remove = [];
        chains.forEach(chain => {
            const first = chain[0].row;
            if (mode === 'merge') {
                first.end_time = chain[chain.length - 1].row.end_time;
                first.shift_type = (chain.find(c => c.row.shift_type) || chain[0]).row.shift_type || '';
                const keys = new Set();
                first.reason = chain.map(c => (c.row.reason || '').trim()).filter(text => {
                    const key = ot_reason_key(text);
                    if (!key || keys.has(key)) return false;
                    keys.add(key);
                    return true;
                }).join('; ');
            }
            if (mode === 'delete') remove.push(first.name);
            chain.slice(1).forEach(c => remove.push(c.row.name));
        });
        ot_delete_rows(frm, remove);   // marks dirty, refreshes the grid and the common reason
        if (mode === 'merge') {
            frappe.show_alert({ message: __('Merged {0} consecutive time slot(s)', [row_count]), indicator: 'blue' });
        } else if (mode === 'keep') {
            frappe.show_alert({ message: __('Deleted {0} later time slot(s)', [row_count - chains.length]), indicator: 'blue' });
        } else {
            frappe.show_alert({ message: __('Deleted {0} row(s): add them again, then save', [row_count]), indicator: 'orange' }, 8);
            return;
        }
        go_on();
    };

    const dialog = new frappe.ui.Dialog({
        title: __('Consecutive time slots'),
        size: 'large',
        fields: [{ fieldtype: 'HTML', fieldname: 'body_html' }],
        primary_action_label: __('Merge'),
        primary_action: () => apply('merge'),
        secondary_action_label: __('Keep the earliest slot'),
        secondary_action: () => apply('keep'),
    });
    dialog.add_custom_action(__('Delete all to re-add'), () => apply('delete'), 'btn-danger');
    dialog.get_field('body_html').$wrapper.html(html);
    dialog.show();
}

// More blocking issues than this → one summary instead of a card each (user chốt 13/11/2026)
const OT_CONFLICT_LIST_MAX = 10;

function ot_hm(minutes) {
    const m = ((Math.round(minutes) % 1440) + 1440) % 1440;
    return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
}

function ot_precheck_dialog(title, html, primary_label, on_primary) {
    const opts = {
        title: title,
        size: 'large',
        fields: [{ fieldtype: 'HTML', fieldname: 'body_html' }],
        secondary_action_label: __('Back to edit'),
        secondary_action: function () {
            dialog.hide();   // user edits the form, nothing saved
        }
    };
    if (primary_label) {
        opts.primary_action_label = primary_label;
        opts.primary_action = function () {
            dialog.hide();
            on_primary();
        };
    }
    const dialog = new frappe.ui.Dialog(opts);
    dialog.$wrapper.addClass('otp-modal');
    const $body = dialog.get_field('body_html').$wrapper;
    $body.html(html);
    dialog.show();
    return { dialog, $body };
}

function show_ot_block_dialog(frm, blocks) {
    ensure_ot_precheck_styles();
    const by_name = new Map((frm.doc.ot_employees || []).map(d => [d.name, d]));
    // one suggested fix per row per round: the whole form is checked again after applying
    const has_fix = new Set();
    const items = blocks.map((issue, i) => {
        const row = (issue.rows || []).length ? by_name.get(issue.rows[0]) : null;
        let fix = null;
        if (row && issue.fix && (issue.fix.type === 'delete' || issue.fix.type === 'trim') && !has_fix.has(row.name)) {
            has_fix.add(row.name);
            fix = issue.fix;
        }
        return { key: 'b' + i, issue: issue, row: row, fix: fix, action: fix ? (fix.type === 'trim' ? 'change' : 'delete') : null };
    });
    if (items.length > OT_CONFLICT_LIST_MAX) return show_ot_block_summary(frm, items);

    const span = f => ot_esc(String(f.begin).slice(0, 5) + ' – ' + String(f.end).slice(0, 5));
    const choice = (it, value, label) => `<label class="otp-choice${it.action === value ? ' selected' : ''}">
        <input type="radio" name="otp-${it.key}" value="${value}" data-key="${it.key}"${it.action === value ? ' checked' : ''}>${label}</label>`;
    const choices = it => !it.fix ? '' : `<div class="otp-choices">
        ${it.fix.type === 'trim' ? choice(it, 'change', __('Change to {0}', ['<b class="otp-num">' + span(it.fix) + '</b>'])) : ''}
        ${choice(it, 'delete', __('Delete this row'))}
        ${choice(it, 'manual', __('I will fix it myself'))}
    </div>`;
    const fixable = items.filter(it => it.fix).length;

    const html = `<div class="otp"><div class="otp-section">
        <p class="otp-title otp-conflict-title">${__('{0} problem(s) must be fixed before saving', [items.length])}</p>
        <p class="otp-lead">${fixable
            ? __('Choose a fix for each row, or fix it yourself in the form. The form is checked again before saving.')
            : __('Fix these in the form, then save again.')}</p>
        <div class="otp-conflicts">${items.map(it => ot_block_card_html(it, choices(it))).join('')}</div>
    </div></div>`;

    const { $body } = ot_precheck_dialog(__('Cannot save yet'), html,
        fixable ? __('Apply fixes & check again') : null,
        () => ot_apply_block_fixes(frm, items));

    $body.on('change', '.otp-choices input', function () {
        const it = items.find(x => x.key === $(this).attr('data-key'));
        it.action = this.value;
        $(this).closest('.otp-choices').find('.otp-choice').each(function () {
            $(this).toggleClass('selected', $(this).find('input').val() === it.action);
        });
    });
}

// label and message come from the server (HTML, user data already escaped)
function ot_block_card_html(it, extra) {
    return `<div class="otp-conflict">
        <div class="otp-conflict-head">
            <span>${it.issue.label ? '<b>' + it.issue.label + '</b>' : ''}</span>
            <span class="otp-tag otp-tag-block">${ot_esc(it.issue.title || '')}</span>
        </div>
        <div class="otp-conflict-times">${it.issue.message}</div>
        ${extra || ''}
    </div>`;
}

// Too many to list one by one (usually the whole group registered twice): counts per
// rule + the other registrations involved + every problem in a scrolling list.
function show_ot_block_summary(frm, items) {
    const total = (frm.doc.ot_employees || []).filter(d => d.employee).length;
    const fixable = items.filter(it => it.fix).length;
    const by_title = new Map();
    items.forEach(it => {
        const t = it.issue.title || it.issue.code;
        by_title.set(t, (by_title.get(t) || 0) + 1);
    });
    // rows of this form per other registration involved (a row counts once per registration)
    const by_doc = new Map();
    items.forEach(it => new Set((it.issue.others || []).map(o => o.doc)).forEach(doc => {
        by_doc.set(doc, (by_doc.get(doc) || 0) + 1);
    }));
    const docs = Array.from(by_doc.entries()).sort((a, b) => b[1] - a[1]);

    const html = `<div class="otp"><div class="otp-section">
        <p class="otp-title otp-conflict-title">${__('{0} problem(s) must be fixed before saving', [items.length])}</p>
        <p class="otp-lead">${Array.from(by_title.entries()).map(([t, c]) => `${ot_esc(t)}: <b>${c}</b>`).join(' · ')}</p>
        ${docs.length ? `<div class="otp-table-wrap"><table class="otp-table">
            <thead><tr><th>${__('Conflicts with')}</th><th>${__('Rows', null, 'OT conflict row count')}</th></tr></thead>
            <tbody>${docs.map(([doc, c]) => `<tr>
                <td><a href="/app/overtime-registration/${encodeURIComponent(doc)}" target="_blank">${ot_esc(doc)}</a></td>
                <td class="otp-num">${c}</td>
            </tr>`).join('')}</tbody>
        </table></div>` : ''}
        <div class="otp-issue-list">${items.map(it => `<div>${it.issue.label ? '<b>' + it.issue.label + '</b>: ' : ''}${it.issue.message}</div>`).join('')}</div>
        <p class="otp-lead otp-summary-note">${fixable
            ? __('{0} of them have a suggested fix: delete the row, or keep only the part that is still free.', [fixable])
            : __('Fix these in the form, then save again.')}</p>
    </div></div>`;

    const ui = ot_precheck_dialog(__('Cannot save yet'), html,
        fixable ? __('Apply {0} suggested fix(es) & check again', [fixable]) : null,
        () => ot_apply_block_fixes(frm, items));
    if (docs.length) {
        ui.dialog.add_custom_action(__('Delete the whole table ({0} rows)', [total]), () => {
            ui.dialog.hide();
            frappe.confirm(__('Delete all {0} rows of this form? Nothing has been saved yet.', [total]), () => {
                (frm.doc.ot_employees || []).slice().forEach(r => frappe.model.clear_doc(r.doctype, r.name));
                frm.dirty();
                frm.refresh_field('ot_employees');
                frappe.show_alert({ message: __('Table cleared — the form has not been saved.'), indicator: 'orange' });
            });
        }, 'btn-danger btn-sm');
    }
}

// Apply the chosen fixes (delete / keep the free part), then check the whole form again
function ot_apply_block_fixes(frm, items) {
    let changed = 0;
    items.forEach(it => {
        if (!it.fix || !it.row || !(frm.doc.ot_employees || []).includes(it.row)) return;
        if (it.action === 'delete') {
            frappe.model.clear_doc(it.row.doctype, it.row.name);   // renumbers idx synchronously
            changed++;
        } else if (it.action === 'change' && it.fix.type === 'trim') {
            it.row.begin_time = it.fix.begin;
            it.row.end_time = it.fix.end;
            changed++;
        }
    });
    if (!changed) return;   // nothing chosen: the user fixes the rows in the form
    frm.dirty();
    frm.refresh_field('ot_employees');
    ot_sync_common_reason(frm);
    frappe.show_alert({ message: __('Applied {0} fix(es), checking again', [changed]), indicator: 'blue' });
    check_all_before_save(frm);
}

// Only warnings left: maternity cards (choose 1 of the 2 ways, user 12/11/2026) + the other
// warnings (full-day leave, unknown employee; monthly / yearly hours while R15 is on) → "Save anyway"
function show_ot_warnings_dialog(frm, warnings, save) {
    ensure_ot_precheck_styles();
    const by_name = new Map((frm.doc.ot_employees || []).map(d => [d.name, d]));
    const maternity = [];
    warnings.filter(w => w.code === 'R17' && w.fix).forEach(w => {
        const row = by_name.get((w.rows || [])[0]);
        if (!row || maternity.some(m => m._row === row)) return;
        maternity.push(Object.assign({}, w.fix, {
            _row: row, idx: row.idx, employee: row.employee,
            employee_name: row.employee_name || w.employee_name,
            date: row.date, begin_time: row.begin_time, end_time: row.end_time
        }));
    });
    const others = warnings.filter(w => w.code !== 'R17');
    if (!maternity.length && !others.length) return save();
    const state = { mode: 'start' };

    const html = '<div class="otp">'
        + (maternity.length ? ot_maternity_section_html(maternity, state) : '')
        + (others.length ? ot_warning_list_html(others) : '')
        + '</div>';
    const { $body } = ot_precheck_dialog(__('Pre-save check'), html,
        others.length ? __('Save anyway') : __('Save'),
        () => {
            if (!maternity.length) return save();
            // always one of the 2 ways — no "keep as entered" (user 12/11/2026)
            adjust_maternity_employee_times(frm, maternity, state.mode);
            // the moved rows are checked again; the warnings were accepted
            check_all_before_save(frm, { warnings_ok: true });
        });
    if (maternity.length) bind_ot_maternity_section($body, maternity, state);
}

function ot_warning_list_html(warnings) {
    return `<div class="otp-section">
        <p class="otp-title">${__('Warnings ({0})', [warnings.length])}</p>
        <p class="otp-lead">${__('These do not stop the save. Check them, then save anyway or go back to edit.')}</p>
        <div class="otp-warnings">${warnings.map(w => `<div class="otp-warning">
            <div class="otp-conflict-head">
                <span>${w.label ? '<b>' + w.label + '</b>' : ''}</span>
                <span class="otp-tag">${ot_esc(w.title || '')}</span>
            </div>
            <div class="otp-warning-msg">${w.message}</div>
        </div>`).join('')}</div>
    </div>`;
}

// ── Thai sản / con nhỏ: chọn cách lùi giờ tăng ca bằng 2 thẻ (thiết kế 12/11/2026) ──
// Each card has a timeline (first row as the example); the table below shows every row
// after the chosen way. Default 'start' = move the start time only (user 12/11/2026).

// OT of one flagged row after `mode` — minutes since midnight
function ot_precheck_result(row, mode) {
    const begin = ot_time_to_minutes(row.begin_time);
    const end = ot_time_to_minutes(row.end_time);
    const move = Math.round((row.adjust_hours || 1) * 60);
    // Chỉ 2 cách (user chốt 12/11/2026): tăng ca PHẢI liền ngay giờ hết ca đã giảm
    if (mode === 'both') return { begin: begin - move, end: end - move };
    return { begin: begin - move, end: end };   // 'start'
}

// Dải thời gian: [giờ làm][tăng ca] với mốc giờ bên dưới
function ot_precheck_timeline(row, mode) {
    const r = ot_precheck_result(row, mode);
    const work_end = ot_time_to_minutes(row.adjusted_shift_end);
    const from = work_end - 60;
    const to = Math.max(ot_time_to_minutes(row.end_time), r.end) + 30;
    const pos = m => ((m - from) / (to - from) * 100).toFixed(2);
    const seg = (a, b, cls) =>
        `<span class="otp-seg ${cls}" style="left:${pos(a)}%;width:${(pos(b) - pos(a)).toFixed(2)}%"></span>`;
    const tick = m => `<span class="otp-tick" style="left:${pos(m)}%">${ot_hm(m)}</span>`;

    const bar = seg(from, work_end, 'otp-work') + seg(r.begin, r.end, 'otp-ot');
    const ticks = [work_end, r.end];
    return `<div class="otp-tl" aria-hidden="true"><div class="otp-bar">${bar}</div>
        <div class="otp-ticks">${ticks.map(tick).join('')}</div></div>`;
}

function ot_maternity_section_html(maternity_rows, state) {
    const benefit_label = {
        'Pregnant': '\u{1F930} ' + __('Pregnant'),
        'Young Child': '\u{1F476} ' + __('Young Child'),
        'Maternity Leave': '\u{1F931} ' + __('Maternity Leave')
    };
    const fmt_date = d => frappe.datetime.str_to_user(d);
    const span = (a, b) => ot_hm(a) + ' – ' + ot_hm(b);
    const hours = (a, b) => ot_num((b - a) / 60);

    const ex = maternity_rows[0];
    const move_h = ot_num(ex.adjust_hours || 1);
    const same_shift = maternity_rows.every(r => r.shift_end === ex.shift_end);
    const reduced_end_b = '<b>' + ot_esc(ex.adjusted_shift_end) + '</b>';
    const shift_end_b = '<b>' + ot_esc(ex.shift_end) + '</b>';
    const lead = same_shift
        ? __('Their shift ends at {0} instead of {1}, so their overtime must start at {0}.', [reduced_end_b, shift_end_b])
        : __('Their shift ends {0} hour(s) earlier, so their overtime must start right after it.', [move_h]);

    const card = (mode, title, note, tag) => {
        const r = ot_precheck_result(ex, mode);
        return `<label class="otp-card${mode === state.mode ? ' selected' : ''}" data-mode="${mode}">
            <input type="radio" name="otp-mode" value="${mode}"${mode === state.mode ? ' checked' : ''}>
            <div class="otp-card-head"><span class="otp-dot"></span><span>${title}</span>${tag ? `<span class="otp-tag">${tag}</span>` : ''}</div>
            ${ot_precheck_timeline(ex, mode)}
            <div class="otp-result">${__('Overtime')} ${span(r.begin, r.end)} · ${__('{0} h', [hours(r.begin, r.end)])}</div>
            <div class="otp-note">${note}</div>
        </label>`;
    };

    return `<div class="otp-section">
        <p class="otp-title">${__('{0} employee(s) finish their shift {1} hour(s) early', [new Set(maternity_rows.map(r => r.employee)).size, move_h])}</p>
        <p class="otp-lead">${__('Pregnant / young child')}: ${lead}</p>

        <div class="otp-step"><span class="otp-step-no">1</span>${__('Choose how to move their overtime')}</div>
        <div class="otp-example">${__('Illustration: row {0} — {1}, overtime entered {2}', [ex.idx, ot_esc(ex.employee_name || ex.employee), span(ot_time_to_minutes(ex.begin_time), ot_time_to_minutes(ex.end_time))])}</div>
        <div class="otp-legend">
            <span><i style="background:var(--otp-work)"></i>${__('Working hours')}</span>
            <span><i style="background:var(--otp-ot)"></i>${__('Overtime')}</span>
        </div>
        <div class="otp-cards">
            ${card('start', __('Move start time only'),
        __('Goes home with the team. Overtime is {0} hour(s) longer.', [move_h]), __('Default'))}
            ${card('both', __('Move start and end time'),
            __('Same overtime hours. Goes home {0} hour(s) earlier.', [move_h]))}
        </div>

        <div class="otp-step"><span class="otp-step-no">2</span>${__('Check the result')}</div>
        <div class="otp-table-wrap"><table class="otp-table">
            <thead><tr>
                <th>${__('Row', null, 'OT row number')}</th><th>${__('Employee')}</th><th>${__('Overtime')}</th>
            </tr></thead>
            <tbody>${maternity_rows.map((r, i) => {
                const b = ot_time_to_minutes(r.begin_time), e = ot_time_to_minutes(r.end_time);
                return `<tr>
                    <td class="otp-num">${r.idx}</td>
                    <td><b>${ot_esc(r.employee_name || '')}</b>
                        <span class="otp-badge">${ot_esc(r.employee)} · ${benefit_label[r.benefit_status] || ot_esc(r.benefit_status || '')} · ${fmt_date(r.date)}</span></td>
                    <td class="otp-num">
                        <span class="otp-badge">${__('Entered')}: ${span(b, e)}</span>
                        <span class="otp-after" data-i="${i}"></span>
                    </td>
                </tr>`;
            }).join('')}</tbody>
        </table></div>
    </div>`;
}

function bind_ot_maternity_section($body, maternity_rows, state) {
    const span = (a, b) => ot_hm(a) + ' – ' + ot_hm(b);
    const hours = (a, b) => ot_num((b - a) / 60);
    const render_after = () => {
        $body.find('.otp-card').each(function () {
            $(this).toggleClass('selected', $(this).attr('data-mode') === state.mode);
        });
        maternity_rows.forEach((r, i) => {
            const res = ot_precheck_result(r, state.mode);
            $body.find(`.otp-after[data-i="${i}"]`)
                .addClass('otp-changed')
                .text(__('After saving') + ': ' + span(res.begin, res.end) + ' (' + __('{0} h', [hours(res.begin, res.end)]) + ')');
        });
    };
    $body.on('change', 'input[name="otp-mode"]', function () {
        state.mode = this.value;
        render_after();
    });
    render_after();
}

function ensure_ot_precheck_styles() {
    if (document.getElementById('ot-precheck-css')) return;
    const style = document.createElement('style');
    style.id = 'ot-precheck-css';
    style.textContent = `
.otp-modal {
    --otp-accent: #b45309;
    --otp-accent-text: #92400e;
    --otp-wash: #fdf3e0;
    --otp-wash-border: #ecd3a4;
    --otp-work: #cbd5e1;
    --otp-ot: #d97706;
    --otp-danger: #dc2626;
}
html[data-theme="dark"] .otp-modal,
html[data-theme-mode="dark"] .otp-modal {
    --otp-accent: #f5b83d;
    --otp-accent-text: #f7c96b;
    --otp-wash: rgba(245, 184, 61, 0.12);
    --otp-wash-border: rgba(245, 184, 61, 0.45);
    --otp-work: rgba(255, 255, 255, 0.22);
    --otp-ot: #f5a524;
    --otp-danger: #f87171;
}
.otp-modal .modal-dialog { max-width: min(860px, calc(100vw - 24px)); }
.otp { color: var(--text-color); font-size: 14px; }
.otp-section + .otp-section { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--border-color); }
.otp-title { font-size: 16px; font-weight: 600; margin: 0 0 4px; display: flex; gap: 8px; align-items: baseline; }
.otp-lead { color: var(--text-muted); margin: 0 0 14px; line-height: 1.45; }
.otp-lead b { color: var(--text-color); }
.otp-step { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em;
    color: var(--text-muted); margin: 14px 0 8px; display: flex; gap: 8px; align-items: center; }
.otp-step-no { display: inline-flex; width: 20px; height: 20px; border-radius: 50%; align-items: center;
    justify-content: center; background: var(--otp-accent); color: #fff; font-size: 11px; }
html[data-theme="dark"] .otp-step-no, html[data-theme-mode="dark"] .otp-step-no { color: #1c1c1c; }
.otp-example { font-size: 12px; color: var(--text-muted); margin: -2px 0 10px; }
.otp-legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--text-muted); margin-bottom: 10px; }
.otp-legend i { display: inline-block; width: 14px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.otp-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }
.otp-card { position: relative; display: block; margin: 0; cursor: pointer; border: 1.5px solid var(--border-color);
    border-radius: 10px; padding: 12px 12px 10px; background: var(--card-bg, transparent); }
.otp-card:hover { border-color: var(--otp-wash-border); }
.otp-card input { position: absolute; opacity: 0; pointer-events: none; }
.otp-card.selected { border-color: var(--otp-accent); background: var(--otp-wash); }
.otp-card:focus-within { outline: 2px solid var(--otp-accent); outline-offset: 2px; }
.otp-card-head { display: flex; gap: 8px; align-items: flex-start; font-weight: 600; line-height: 1.3; }
.otp-dot { flex: 0 0 auto; width: 16px; height: 16px; border-radius: 50%; border: 2px solid var(--text-muted); margin-top: 1px; }
.otp-card.selected .otp-dot { border-color: var(--otp-accent); box-shadow: inset 0 0 0 3px var(--card-bg, #fff); background: var(--otp-accent); }
.otp-tag { font-size: 11px; font-weight: 600; color: var(--otp-accent-text); background: var(--otp-wash);
    border: 1px solid var(--otp-wash-border); border-radius: 999px; padding: 0 7px; margin-left: auto; white-space: nowrap; }
.otp-tl { margin: 12px 2px 4px; }
.otp-bar { position: relative; height: 16px; border-radius: 4px; background: transparent; }
.otp-seg { position: absolute; top: 0; bottom: 0; }
.otp-seg.otp-work { background: var(--otp-work); border-radius: 4px 0 0 4px; }
.otp-seg.otp-ot { background: var(--otp-ot); border-radius: 0 4px 4px 0; }
.otp-ticks { position: relative; height: 18px; font-size: 11px; color: var(--text-muted); font-variant-numeric: tabular-nums; }
.otp-tick { position: absolute; top: 3px; transform: translateX(-50%); white-space: nowrap; }
.otp-result { margin-top: 6px; font-weight: 600; font-variant-numeric: tabular-nums; }
.otp-note { font-size: 12px; color: var(--text-muted); margin-top: 2px; line-height: 1.35; }
.otp-table-wrap { overflow-x: auto; border: 1px solid var(--border-color); border-radius: 8px; }
.otp-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.otp-table th { text-align: left; font-weight: 600; font-size: 12px; color: var(--text-muted);
    background: var(--subtle-fg, transparent); padding: 6px 10px; border-bottom: 1px solid var(--border-color); white-space: nowrap; }
.otp-table td { padding: 7px 10px; border-bottom: 1px solid var(--border-color); vertical-align: top; }
.otp-table tr:last-child td { border-bottom: 0; }
.otp-table .otp-num { font-variant-numeric: tabular-nums; white-space: nowrap; }
.otp-table .otp-changed { font-weight: 600; color: var(--otp-accent-text); }
.otp-badge { display: block; font-size: 12px; color: var(--text-muted); margin-top: 2px; white-space: normal; }
.otp-table td.otp-num { white-space: normal; }
.otp-after { display: block; margin-top: 2px; }
.otp-conflict-title { color: var(--otp-danger); }
.otp-summary-note { margin: 12px 0 0; }
.otp-muted { color: var(--text-muted); font-size: 12px; }
.otp-conflicts { display: flex; flex-direction: column; gap: 10px; }
.otp-conflict { border: 1px solid var(--border-color); border-radius: 10px; padding: 10px 12px; }
.otp-conflict-head { display: flex; gap: 8px; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; }
.otp-conflict-head .otp-muted { margin-left: 4px; }
.otp-conflict-times { margin: 6px 0 8px; line-height: 1.5; }
.otp-tag-duplicate, .otp-tag-covered { color: var(--otp-danger); border-color: currentColor; background: transparent; }
.otp-choices { display: flex; flex-wrap: wrap; gap: 6px; }
.otp-choice { position: relative; margin: 0; cursor: pointer; border: 1.5px solid var(--border-color);
    border-radius: 999px; padding: 4px 12px; font-size: 13px; font-weight: 500; }
.otp-choice input { position: absolute; opacity: 0; pointer-events: none; }
.otp-choice.selected { border-color: var(--otp-accent); background: var(--otp-wash); color: var(--otp-accent-text); }
.otp-choice:focus-within { outline: 2px solid var(--otp-accent); outline-offset: 2px; }
.otp-conflict { border-left: 3px solid var(--otp-danger); }
.otp-tag-block { color: var(--otp-danger); border-color: currentColor; background: transparent; }
.otp-issue-list { max-height: 260px; overflow-y: auto; margin-top: 12px; padding: 8px 12px; font-size: 13px;
    line-height: 1.45; border: 1px solid var(--border-color); border-radius: 8px; }
.otp-issue-list > div + div { margin-top: 5px; padding-top: 5px; border-top: 1px dashed var(--border-color); }
.otp-warnings { display: flex; flex-direction: column; gap: 8px; max-height: 340px; overflow-y: auto; }
.otp-warning { border: 1px solid var(--border-color); border-left: 3px solid var(--otp-ot); border-radius: 10px; padding: 8px 12px; }
.otp-warning-msg { margin-top: 4px; line-height: 1.45; }
@media (pointer: coarse) {
    .otp-choice { padding: 9px 14px; font-size: 14px; }
}
@media (max-width: 575px) {
    .otp-cards { grid-template-columns: 1fr; }
}
@media (prefers-reduced-motion: no-preference) {
    .otp-card { transition: border-color 0.12s ease, background-color 0.12s ease; }
}
`;
    document.head.appendChild(style);
}

// Adjust begin_time and end_time for employees with maternity benefits
// (offset comes from server: Attendance Calculation Setting → hour_reduction_hours)
// mode: 'both' = dời cả begin_time và end_time; 'start' = chỉ dời begin_time
// employees_to_adjust: results bound to their form row (`_row`) by check_all_before_save
function adjust_maternity_employee_times(frm, employees_to_adjust, mode) {
    const rows = frm.doc.ot_employees || [];
    const shifted = new Set();   // row names already moved — never move a row twice

    employees_to_adjust.forEach(emp => {
        const d = emp._row;
        if (!d || !rows.includes(d) || shifted.has(d.name)) return;
        const hours = emp.adjust_hours || 1;

        if (mode === 'start') {
            // Start only: the row now begins at the reduced shift end and still
            // ends where it did, so a following row stays continuous with it.
            d.begin_time = subtract_hours(d.begin_time, hours);
            shifted.add(d.name);
            return;
        }

        // Both: move the row, then every row of the same employee/date that
        // chains on from it (begin = previous row's original end) — otherwise
        // 17:00-18:00 + 18:00-19:00 became 16:00-17:00 + 18:00-19:00 and the
        // server rejected the 1-hour gap.
        let current = d;
        while (current) {
            const original_end = ot_time_to_minutes(current.end_time);
            current.begin_time = subtract_hours(current.begin_time, hours);
            current.end_time = subtract_hours(current.end_time, hours);
            shifted.add(current.name);
            current = rows.find(x => !shifted.has(x.name)
                && x.employee === d.employee && x.date === d.date
                && ot_time_to_minutes(x.begin_time) === original_end);
        }
    });

    // Refresh the child table; mark the form changed, or a form with no other change would
    // not save the moved times ("No changes in document")
    frm.dirty();
    frm.refresh_field('ot_employees');

    frappe.show_alert({
        // distinct employees, not rows (1 employee × 6 days used to read "6 employees")
        message: __('Adjusted OT time for {0} employee(s) with maternity benefits',
            [new Set(employees_to_adjust.map(e => e.employee)).size]),
        indicator: 'green'
    });
}

// Helper function to subtract N hours (can be fractional, e.g. 0.5) from time string
function subtract_hours(time_str, hours_to_subtract) {
    if (!time_str) return time_str;

    // Parse time string (format: HH:MM:SS or HH:MM)
    const parts = time_str.split(':');
    let hours = parseInt(parts[0]);
    let minutes = parseInt(parts[1]);
    let seconds = parts.length > 2 ? parseInt(parts[2]) : 0;

    let total_minutes = hours * 60 + minutes - Math.round((hours_to_subtract || 1) * 60);
    if (total_minutes < 0) {
        total_minutes += 24 * 60; // Wrap around to previous day
    }

    // Format back to string
    return String(Math.floor(total_minutes / 60)).padStart(2, '0') + ':' +
        String(total_minutes % 60).padStart(2, '0') + ':' +
        String(seconds).padStart(2, '0');
}

// Helper function to check if two time ranges overlap (the dialog's replace confirm)
function times_overlap(from1, to1, from2, to2) {
    // Convert time strings to Date objects for comparison
    const time1Start = new Date(`2000-01-01T${from1}`);
    const time1End = new Date(`2000-01-01T${to1}`);
    const time2Start = new Date(`2000-01-01T${from2}`);
    const time2End = new Date(`2000-01-01T${to2}`);

    // Check for overlap: start1 < end2 && start2 < end1
    // Adjacent periods (where one ends exactly when another begins) are NOT overlapping
    const condition1 = time1Start < time2End;
    const condition2 = time2Start < time1End;
    const overlap = condition1 && condition2;

    return overlap;
}

// Function to remove rows with empty employee
function remove_empty_overtime_rows(frm, silent = false) {
    var rows_to_remove = [];

    if (frm.doc.ot_employees) {
        frm.doc.ot_employees.forEach(function (row, index) {
            if (!row.employee) {
                rows_to_remove.push(row.name);
            }
        });
    }

    // Synchronous removal: grid_row.remove() runs clear_doc later (run_serially),
    // so idx was renumbered AFTER the pre-save check had read it (OTR-261112-0002).
    rows_to_remove.forEach(function (row_name) {
        frappe.model.clear_doc('Overtime Registration Detail', row_name);
    });

    if (rows_to_remove.length > 0) {
        frm.dirty();
        frm.refresh_field('ot_employees');

        if (!silent) {
            frappe.show_alert({
                message: __('Removed {0} empty rows', [rows_to_remove.length]),
                indicator: 'blue'
            });
        }
    } else if (!silent) {
        frappe.show_alert({
            message: __('No empty rows found'),
            indicator: 'orange'
        });
    }
}

// Approver = Leave Approver of the requester (Employee.leave_approver, else the
// department's first Leave Approver) — same rule the server applies on save.
function set_approver_for_employee(frm, employee) {
    if (!employee) {
        return;
    }
    frappe.call({
        method: 'hrms.hr.doctype.leave_application.leave_application.get_leave_approver',
        args: { employee: employee },
        callback: function (r) {
            frm.set_value('approver', (r && r.message) || '');
        },
        error: function () {
            frm.set_value('approver', '');
        }
    });
}

// ---------------------------------------------------------------------------
// Guided tour — steps live in the Form Tour doc "Overtime Registration"
// (customize_erpnext/form_tour/overtime_registration). The dialog sections are
// numbered ①–⑦ so the tour's step list maps 1:1 onto the dialog.
// ---------------------------------------------------------------------------

const OT_TOUR_SEEN_KEY = 'ot_registration_tour_seen';

function ot_tour_seen() {
    try {
        return localStorage.getItem(OT_TOUR_SEEN_KEY) === '1';
    } catch (e) {
        return true; // storage blocked: don't pop the tour on every new form
    }
}

function start_ot_form_tour(frm) {
    try {
        localStorage.setItem(OT_TOUR_SEEN_KEY, '1');
    } catch (e) { /* ignore */ }
    if (!frm.tour) return;
    frm.tour.init({ tour_name: 'Overtime Registration' }).then(() => {
        if (!frm.tour.tour || !frm.tour.tour.steps) return;
        drop_ot_tour_approval_steps(frm);
        apply_ot_tour_element_selectors(frm);
        frm.tour.start();
    });
}

// Workflow "Overtime Registration" inactive → no approver / "Actions → Submit"
// guidance (the form then shows the plain Submit button, nobody approves).
// Drops the approver step and the workflow-Actions step, then renumbers the
// "Bước N:" titles so the remaining steps stay 1..n.
function drop_ot_tour_approval_steps(frm) {
    if (frappe.model.has_workflow(frm.doctype)) return;
    const tour = frm.tour.tour;
    const is_approval_step = s =>
        (s.fieldname === 'approver' && !s.ui_tour)
        || (s.element_selector || '').includes('.actions-btn-group');
    tour.steps = tour.steps.filter(s => !is_approval_step(s));
    tour.steps.forEach((s, i) => {
        s.idx = i + 1;
        s.title = (s.title || '').replace(/^(\D*?)\d+(?=\s*:)/, `$1${i + 1}`);
    });
    frm.tour.build_steps();
    frm.tour.update_driver_steps();
}

// Frappe's FormTour only targets form fields. Steps flagged "UI Tour" in the
// Form Tour doc carry an element_selector instead (toolbar Save / workflow
// Actions); "a || b" = first visible match, else the toolbar itself.
function apply_ot_tour_element_selectors(frm) {
    const steps = (frm.tour.tour && frm.tour.tour.steps) || [];
    let changed = false;
    frm.tour.driver_steps.forEach(ds => {
        const step = steps.find(s => s.name === ds.name);
        if (!step || !step.element_selector) return;
        const candidates = step.element_selector.split('||').map(x => x.trim()).filter(Boolean);
        const found = candidates.map(sel => $(sel).filter(':visible').get(0)).find(Boolean);
        ds.element = found || $('.page-head:visible .page-actions').get(0) || ds.element;
        changed = true;
    });
    if (changed) frm.tour.update_driver_steps();
}

// Push this registration to the legacy MongoDB OtRegister (admin / HR only;
// the server checks the roles again). Re-sync replaces the previous push.
function add_sync_to_mongodb_button(frm) {
    if (frm.is_new() || frm.doc.docstatus === 2) return;
    const ns = (window.customize_erpnext && customize_erpnext.overtime) || {};
    const allowed = ns.can_confirm_approved ? ns.can_confirm_approved()
        : frappe.user.has_role(['System Manager', 'HR Manager', 'HR User', 'CnB']);
    if (!allowed) return;
    // Imported from MongoDB: same check as sync_to_mongodb, which refuses these on the server
    if (ot_is_legacy_import(frm)) return;

    frm.add_custom_button(__('Confirm Approved OT'), () => {  // was "Sync to MongoDB" (renamed 08/12/2026)
        if (frm.is_dirty()) {
            frappe.msgprint(__('Please save the registration before confirming.'));
            return;
        }
        // Wording 08/12/2026 (user): confirming = the paper form is printed & signed, and it goes to MongoDB
        frappe.confirm(__('Confirm that {0} has been printed and signed, and sync it to MongoDB?', ['<b>' + frappe.utils.escape_html(frm.doc.name) + '</b>']), () => {
            frappe.call({
                method: 'customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_mongodb.sync_to_mongodb',
                args: { name: frm.doc.name },
                freeze: true,
                freeze_message: __('Confirming and syncing to MongoDB...'),
            }).then(r => {
                if (!r.message) return;
                frappe.show_alert({
                    message: __('Confirmed {0}: {1} row(s) synced to MongoDB', [frm.doc.name, r.message.inserted]),
                    indicator: 'green',
                });
                frm.reload_doc();
            });
        });

    });

}

// Pivot view of the OT list (employees × dates): button next to "Add Employees"
// (not a toolbar inner button — Frappe hides those on tablet portrait / phones)
function render_ot_inline_pivot_button(frm) {
    const field = frm.fields_dict.get_employees_button;
    if (!field || !field.$wrapper) return;
    ensure_ot_dialog_styles();
    const $w = field.$wrapper;
    if (!$w.find('.ot-inline-pivot').length) {
        $('<button type="button" class="btn btn-default btn-sm ot-inline-pivot"></button>')
            .text(__('View Summary Table'))
            .on('click', () => show_ot_pivot_dialog(frm))
            .insertAfter($w.find('button').first());
    }
    // "Print" right after "View Summary Table" (user 12/11/2026): opens the standard
    // print view with the default format (Overtime Registration V2). Hidden on a new,
    // never-saved form — there is nothing to print yet.
    if (!$w.find('.ot-inline-print').length) {
        $('<button type="button" class="btn btn-default btn-sm ot-inline-print"></button>')
            .text(__('Print', null, 'OT print form button'))
            .on('click', () => {
                if (frm.is_new() || frm.is_dirty()) {
                    frappe.msgprint(__('Please save the form before printing.'));
                    return;
                }
                frm.print_doc();
            })
            .insertAfter($w.find('.ot-inline-pivot'));
    }
    $w.find('.ot-inline-print').toggle(!frm.is_new());
    update_ot_print_button(frm);
}

// Unsaved changes → "Print" greyed out and relabelled (user 11/12/2026): the printout
// must match the saved registration. Called on refresh and on every 'dirty' event.
function update_ot_print_button(frm) {
    const field = frm.fields_dict.get_employees_button;
    const $btn = field && field.$wrapper ? field.$wrapper.find('.ot-inline-print') : $();
    if (!$btn.length) return;
    const unsaved = frm.is_dirty();
    $btn.prop('disabled', unsaved)
        .text(unsaved ? __('Please save before printing') : __('Print', null, 'OT print form button'));
}

// Help banner at the top of the form — only while the requester is composing
function render_ot_help_banner(frm) {
    const $wrapper = $(frm.layout.wrapper);
    let $banner = $wrapper.find('.ot-help-banner');
    const show = frm.doc.docstatus === 0 && (frm.is_new() || !frm.doc.workflow_state || frm.doc.workflow_state === 'Draft');
    if (!show) {
        $banner.remove();
        return;
    }
    if ($banner.length) return;
    ensure_ot_dialog_styles();
    $banner = $(`<div class="ot-help-banner" role="note">
        <span class="ot-help-icon" aria-hidden="true">?</span>
        <span class="ot-help-text">${ot_esc(__('First time? Follow the step-by-step guide.'))}</span>
        <button type="button" class="btn btn-sm ot-help-btn">${ot_esc(__('Help'))}</button>
    </div>`);
    $banner.find('.ot-help-btn').on('click', () => start_ot_form_tour(frm));
    $wrapper.prepend($banner);
}

// Field "OT Headcount by Hours" (HTML, not stored): same summary as the bottom of print
// formats V4 / V5, from the rows on screen (saved or not). Per date: total hours, then one
// line per hour level — how many employees work exactly that many hours that day (an
// employee's hours on a date = the sum of their rows that day; 0h not counted).
// Total column = sum over the dates (employee-days).
function render_ot_hours_summary(frm) {
    const field = frm.fields_dict.ot_hours_summary;
    if (!field) return;
    const dayHours = {};   // employee -> date -> hours
    (frm.doc.ot_employees || []).forEach(r => {
        if (!r.employee || !r.date) return;
        const hours = ot_cell_hours(r);
        if (hours <= 0) return;
        const emp = dayHours[r.employee] = dayHours[r.employee] || {};
        emp[r.date] = (emp[r.date] || 0) + hours;
    });
    const dateTotals = {};
    const byHours = {};    // hours (2 decimals) -> date -> employees
    Object.values(dayHours).forEach(emp => Object.entries(emp).forEach(([d, h]) => {
        dateTotals[d] = (dateTotals[d] || 0) + h;
        const hk = Math.round(h * 100) / 100;
        if (hk <= 0) return;
        (byHours[hk] = byHours[hk] || {})[d] = (byHours[hk][d] || 0) + 1;
    }));
    const dates = Object.keys(dateTotals).sort();
    frm.toggle_display('ot_hours_summary', dates.length > 0);
    if (!dates.length) {
        field.$wrapper.empty();
        return;
    }
    if (!document.getElementById('ot-hsum-style')) {
        $('<style id="ot-hsum-style">'
            + '.ot-hsum{overflow-x:auto;margin:4px 0 12px}'
            + '.ot-hsum-title{font-weight:600;margin-bottom:6px;color:var(--heading-color)}'
            + '.ot-hsum table{border-collapse:collapse;font-size:var(--text-sm);white-space:nowrap}'
            + '.ot-hsum th,.ot-hsum td{border:1px solid var(--border-color);padding:3px 8px;text-align:center}'
            + '.ot-hsum th{background:var(--subtle-fg);font-weight:600}'
            + '.ot-hsum td.lb,.ot-hsum th.lb{text-align:left;position:sticky;left:0;background:var(--card-bg)}'
            + '.ot-hsum th.lb{background:var(--subtle-fg)}'
            + '.ot-hsum tr.tot td{background:var(--subtle-fg);font-weight:600}'
            + '.ot-hsum td.sum{font-weight:600}'
            + '.ot-hsum td.zero{color:var(--text-light)}'
            + '</style>').appendTo('head');
    }
    const dayNames = [__('Sun'), __('Mon'), __('Tue'), __('Wed'), __('Thu'), __('Fri'), __('Sat')];
    let html = '<div class="ot-hsum"><div class="ot-hsum-title">' + ot_esc(__('OT Headcount by Hours')) + '</div>'
        + '<table><thead><tr><th class="lb"></th>';
    dates.forEach(d => {
        const dobj = new Date(d + 'T00:00:00');
        html += '<th>' + ot_esc(dayNames[dobj.getDay()]) + '<br>' + ot_esc(ot_format_dm(dobj)) + '</th>';
    });
    html += '<th>' + ot_esc(__('Total')) + '</th></tr></thead><tbody>';
    const grand = dates.reduce((s, d) => s + dateTotals[d], 0);
    html += '<tr class="tot"><td class="lb">' + ot_esc(__('Total (h)')) + '</td>'
        + dates.map(d => '<td>' + ot_num(dateTotals[d]) + '</td>').join('')
        + '<td>' + ot_num(grand) + '</td></tr>';
    Object.keys(byHours).map(Number).sort((a, b) => a - b).forEach(hk => {
        const counts = byHours[hk];
        const total = dates.reduce((s, d) => s + (counts[d] || 0), 0);
        html += '<tr><td class="lb">' + ot_esc(__('Employees with {0}h OT', [ot_num(hk)])) + '</td>'
            + dates.map(d => counts[d] ? '<td>' + counts[d] + '</td>' : '<td class="zero">–</td>').join('')
            + '<td class="sum">' + total + '</td></tr>';
    });
    field.$wrapper.html(html + '</tbody></table></div>');
}

// Unsaved changes (rows added / deleted, fields edited): warning at the top of the form
// until it is saved or reloaded (both refresh the form). A new form only once it has rows.
function render_ot_unsaved_banner(frm) {
    const $wrapper = $(frm.layout.wrapper);
    let $banner = $wrapper.find('.ot-unsaved-banner');
    const has_rows = (frm.doc.ot_employees || []).some(d => d.employee);
    const show = frm.is_dirty() && !frm.save_disabled && (!frm.is_new() || has_rows);
    if (!show) {
        $banner.remove();
        return;
    }
    if ($banner.length) return;
    ensure_ot_dialog_styles();
    // Slim one-line bar (user 12/12/2026): title + Discard / Save, no explanation line
    // (Discard explains itself in its confirm, ot_discard_changes)
    $banner = $(`<div class="ot-unsaved-banner" role="alert">
        <div class="ot-unsaved-title">${ot_esc(__('This registration has unsaved changes.'))}</div>
        <div class="ot-unsaved-actions">
            <button type="button" class="btn btn-sm ot-unsaved-discard">${ot_esc(__('Discard changes'))}</button>
            <button type="button" class="btn btn-sm ot-unsaved-save">${ot_esc(__('Save'))}</button>
        </div>
    </div>`);
    $banner.find('.ot-unsaved-save').on('click', () => frm.save_or_update());
    $banner.find('.ot-unsaved-discard').on('click', () => ot_discard_changes(frm));
    $wrapper.prepend($banner);
}

// Nothing is saved: a saved registration goes back to its last saved version (Frappe's
// Reload), a new one starts again empty (reload the page).
function ot_discard_changes(frm) {
    const is_new = frm.is_new();
    frappe.warn(
        __('Discard changes?'),
        ot_esc(is_new
            ? __('This new registration has not been saved: everything in it will be lost.')
            : __('The unsaved changes will be lost and the registration goes back to the last saved version.')),
        () => {
            if (!is_new) {
                frm.reload_doc();
                return;
            }
            // else the browser asks "Leave site?" (Frappe sets it on a dirty form outside developer mode)
            removeEventListener('beforeunload', frm.beforeUnloadListener, { capture: true });
            window.location.reload();
        },
        __('Discard changes'),
        false,
        __('Keep editing')
    );
}

function ot_step_badge(n) {
    return '<span class="ot-step-no">' + n + '</span>';
}

// Put Group + Week, and Begin + End time, side by side (a nested Section Break
// would break the dialog's 2-pane column layout, so regroup the DOM instead)
function arrange_ot_dialog_rows(dialog) {
    const wrap = (fieldnames, cls) => {
        const $controls = fieldnames.map(f => dialog.get_field(f).$wrapper);
        const $row = $('<div class="ot-row"></div>').addClass(cls).insertBefore($controls[0]);
        $controls.forEach($c => $row.append($c));
    };
    wrap(['selected_group', 'week_html'], 'ot-row-group');
    wrap(['time_begin', 'time_end', 'shift_type'], 'ot-row-time');
}

function add_ot_dialog_step_numbers(dialog) {
    const label = (fieldname) => dialog.get_field(fieldname).$wrapper.find('.control-label').first();
    label('selected_group').prepend(ot_step_badge(1));
    label('time_begin').prepend(ot_step_badge(4));
    label('reason').prepend(ot_step_badge(5));
    dialog.get_primary_btn().prepend(ot_step_badge(7));
}


// Common reason (parent field "reason", printed by V3): follows the rows'
// reasons while the user has not edited it; once edited it is left alone
// (clear it to make it follow the rows again). The server fills it when empty.
// Same key as reason_key() on the server: case, punctuation, spacing and
// Vietnamese accents ignored, so "SX hàng Mammut." and "sx hang mammut" count once
function ot_reason_key(text) {
    return (text || '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
        .normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
        .replace(/[^\p{L}\p{N}\s]|_/gu, ' ').split(/\s+/).filter(Boolean).join(' ');
}

function ot_reason_summary(frm) {
    const seen = [];
    const keys = new Set();
    (frm.doc.ot_employees || []).forEach(row => {
        const text = (row.reason || '').trim();
        const key = ot_reason_key(text);
        if (key && !ot_is_legacy_reason(text) && !keys.has(key)) {
            keys.add(key);
            seen.push(text);
        }
    });
    return seen.join('; ');
}

function ot_sync_common_reason(frm) {
    const summary = ot_reason_summary(frm);
    const current = (frm.doc.reason || '').trim();
    if (!current || ot_reason_key(current) === ot_reason_key(frm.__ot_auto_reason)) {
        if (summary !== current) {
            frm.doc.reason = summary;
            frm.refresh_field('reason');
            frm.dirty();
        }
    }
    frm.__ot_auto_reason = summary;
    ot_sync_common_group(frm);
}

// Group (parent field "request_by_group", printed by V3): the distinct groups of
// the rows, joined by ", ". Follows the rows while it is empty, the creator's own
// group (the default) or the last automatic value; a typed value is left alone.
// Most employees first; ties keep row order (same as summarize_row_groups)
function ot_group_summary(frm) {
    const order = [];
    const members = {};
    (frm.doc.ot_employees || []).forEach(row => {
        const g = (row.group || '').trim();
        if (!g) return;
        if (!members[g]) { order.push(g); members[g] = new Set(); }
        members[g].add(row.employee || row.name);
    });
    return order
        .map((g, i) => [g, i])
        .sort((a, b) => members[b[0]].size - members[a[0]].size || a[1] - b[1])
        .map(x => x[0])
        .join(', ');
}

function ot_sync_common_group(frm) {
    // Imported from MongoDB: Group stays as imported (empty), same rule as the server
    if (ot_is_legacy_import(frm)) return;
    const summary = ot_group_summary(frm);
    if (!summary) return;
    const current = (frm.doc.request_by_group || '').trim();
    // Order-insensitive: a value that only differs in group order is still automatic
    const set_key = (text) => [...new Set((text || '').split(',').map(ot_reason_key).filter(Boolean))].sort().join('|');
    const auto = [frm.__ot_auto_group, frm.__ot_creator_group, summary].map(set_key);
    if (!current || auto.includes(set_key(current))) {
        if (summary !== current) {
            frm.doc.request_by_group = summary;
            frm.refresh_field('request_by_group');
            frm.dirty();
        }
    }
    frm.__ot_auto_group = summary;
}

frappe.ui.form.on('Overtime Registration', {
    onload_post_render(frm) {
        // A saved reason / group equal to the rows' summary keeps following the rows
        frm.__ot_auto_reason = ot_reason_summary(frm);
        frm.__ot_auto_group = ot_group_summary(frm);
    },
    ot_employees_add(frm) { ot_sync_common_reason(frm); },
    ot_employees_remove(frm) { ot_sync_common_reason(frm); },
});

frappe.ui.form.on('Overtime Registration Detail', {
    reason(frm) { ot_sync_common_reason(frm); },
    group(frm) { ot_sync_common_group(frm); },
});


// Reason pre-filled in "Select Employees for Overtime Registration": the last one
// typed in this form's dialog, else the reason of the last row added from ERP.
function ot_default_dialog_reason(frm) {
    const state = _get_dialog_state(frm);
    if (state.lastReason) return state.lastReason;
    const rows = (frm.doc.ot_employees || []).filter(r =>
        (r.reason || '').trim() && !ot_is_legacy_reason(r.reason));
    return rows.length ? rows[rows.length - 1].reason : '';
}


// Confirmed (synced_to_mongodb) = printed, signed and sent to the payroll team: read-only
// for everyone but HR / administrators (the server enforces it on save and delete).
const OT_SYNCED_EDIT_ROLES = ['HR Manager', 'HR User', 'System Manager'];

function ot_can_edit_synced() {
    return frappe.session.user === 'Administrator' || frappe.user.has_role(OT_SYNCED_EDIT_ROLES);
}

function ot_synced_locked(frm) {
    return !frm.is_new() && !!frm.doc.synced_to_mongodb && !ot_can_edit_synced();
}

function apply_ot_synced_lock(frm) {
    // Frappe adds "Delete" to the "…" menu from the role permission alone (read-only
    // does not remove it): skip it while this registration is locked. frm/toolbar are
    // reused for every registration opened, so the check runs on each rebuild.
    if (frm.toolbar && !frm.toolbar._ot_delete_guard) {
        const add_delete = frm.toolbar.add_delete.bind(frm.toolbar);
        frm.toolbar.add_delete = () => (ot_synced_locked(frm) ? null : add_delete());
        frm.toolbar._ot_delete_guard = true;
    }
    if (frm.is_new() || !frm.doc.synced_to_mongodb) return;
    if (ot_can_edit_synced()) {
        frm.set_intro(__('This registration has been confirmed'), 'blue');
        return;
    }
    frm.set_intro(__('This registration has been confirmed'), 'orange');
    frm.set_read_only();
    frm.disable_save();
    // "Add Employees" only; "View Summary Table" / print next to it stay
    const field = frm.fields_dict.get_employees_button;
    if (field && field.$wrapper) field.$wrapper.find('button').first().hide();
    // Rebuild the "…" menu without Delete / Duplicate-style write actions
    if (frm.toolbar) frm.toolbar.refresh();
}
