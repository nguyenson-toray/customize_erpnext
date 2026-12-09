"""
Shift Type Overrides - OPTIMIZED HYBRID VERSION
Performance improvements for bulk attendance processing

Key Optimizations:
1. Preload all reference data once
2. In-memory lookups instead of repeated DB queries
3. Bulk insert/update operations
4. Increased batch sizes
5. Strategic caching

Expected Performance (30 days × 800 employees = 24,000 records):
- Time: ~30s (vs ~120s)
- Queries: ~500 (vs ~150,000)
- Throughput: ~800 records/sec (vs ~200 records/sec)
"""

import frappe
from itertools import groupby
from datetime import timedelta, date, datetime, time as dt_time
from frappe.utils import create_batch, getdate, get_time, flt, cint
from collections import defaultdict
from typing import Dict, List, Set, Optional, Tuple
import time

from customize_erpnext.customize_erpnext.doctype.attendance_calculation_setting.attendance_calculation_setting import (
	get_attendance_settings,
	get_force_update_hours,
	get_excluded_employee_ids,
	is_peak_time,
	round_ot_hours,
	round_working_hours,
)

# Single source of truth for the async hand-off size, shared with attendance_list.js
from customize_erpnext.overrides.shift_type.attendance_config import BULK_ATTENDANCE_ASYNC_THRESHOLD
# Quy tac nghi phep dung chung voi luong Leave Application. Engine luon ghi sau cung nen hai
# ben BUOC phai dung cung mot ham quyet dinh, neu khong moi FULL run lai ghi de lan nhau.
# Xem overrides/leave_application/PLAN_LEAVE_OVERRIDE.md GD 1-3.
from customize_erpnext.overrides.shift_type.leave_hour_cap import apply_to_attendance as apply_leave_hour_cap
from customize_erpnext.overrides.leave_rules import (
	combined_abbreviation,
	dual_leave_note,
	order_leave_types,
	resolve_half_day_status,
)

# ============================================================================
# CONFIGURATION
# ============================================================================
# Business-rule values (min OT minutes, maternity hours, default shift,
# employee ID prefix, full-update hours, anomaly-note thresholds) live in the
# "Attendance Calculation Setting" Single DocType — read via
# get_attendance_settings() / get_force_update_hours().
# Only performance tuning stays hardcoded here:

# Optimized batch sizes
EMPLOYEE_CHUNK_SIZE_OPTIMIZED = 100
BULK_INSERT_BATCH_SIZE = 500  # For bulk_insert operations
CHECKIN_UPDATE_BATCH_SIZE = 1000  # For checkin updates (increased for faster processing)

# Ceiling for a backgrounded bulk update. A full-company month is minutes of
# work; this only exists so a wedged job cannot occupy a worker indefinitely.
BULK_ATTENDANCE_JOB_TIMEOUT = 7200  # seconds

# The "how long will this take" estimate is derived from what recent runs actually
# achieved, not a hardcoded divisor — a fixed constant goes stale the moment the
# code gets faster (it once advertised "620-1033 seconds" for a 36 second job).
# Unit: estimated_records (employees × days) processed per second.
BULK_ATTENDANCE_THROUGHPUT_KEY = "bulk_attendance_throughput_history"
BULK_ATTENDANCE_THROUGHPUT_SAMPLES = 5
BULK_ATTENDANCE_DEFAULT_THROUGHPUT = 700.0  # only until the first run is measured


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def _check_attendance_changes(old_att: Dict, new_att: Dict) -> bool:
	"""
	Check if attendance data has changed.
	Returns True if any relevant field is different, False if no changes.
	"""
	from frappe.utils import flt, get_datetime
	from datetime import datetime

	def normalize_datetime(val):
		"""Normalize datetime to string without microseconds for comparison"""
		if val is None:
			return None
		if isinstance(val, datetime):
			return val.replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
		if isinstance(val, str) and val:
			try:
				dt = get_datetime(val)
				return dt.replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
			except:
				return val
		return str(val) if val else None

	# Fields to compare (most important fields first for early exit)
	fields_to_compare = [
		('status', None, False),           # (field, default, is_datetime)
		('shift', None, False),
		('in_time', None, True),           # datetime field
		('out_time', None, True),          # datetime field
		('working_hours', 0, False),
		# Thiếu dòng này thì bản ghi chỉ lệch mỗi giờ thực tế bị coi là "không đổi" nên
		# _apply_attendance_updates() không bao giờ ghi xuống DB — dù field CÓ trong
		# _ATTENDANCE_UPDATE_FIELDS. Đo được 23.371/25.955 bản ghi tháng 8/2026 kẹt vì lý do này.
		('custom_actual_working_hours', 0, False),
		('late_entry', 0, False),
		('early_exit', 0, False),
		('leave_type', None, False),
		('leave_application', None, False),
		('custom_leave_application_abbreviation', None, False),  # Leave abbreviation
		('custom_leave_type_2', None, False),          # Dual leave support
		('custom_leave_application_2', None, False),   # Dual leave support
		('half_day_status', None, False),
		('modify_half_day_status', 0, False),
		('custom_note', None, False),
		('custom_hour_reduction', 0, False),
		('actual_overtime_duration', 0, False),
		('custom_approved_overtime_duration', 0, False),
		('custom_final_overtime_duration', 0, False),
		('overtime_type', None, False),
		('standard_working_hours', 0, False),
	]

	for field, default, is_datetime in fields_to_compare:
		old_val = old_att.get(field, default)
		new_val = new_att.get(field, default)

		# Handle numeric comparisons with tolerance
		if isinstance(old_val, (int, float)) or isinstance(new_val, (int, float)):
			if flt(old_val, 4) != flt(new_val, 4):
				return True
		# Handle datetime comparisons (normalize to ignore microseconds)
		elif is_datetime:
			old_norm = normalize_datetime(old_val)
			new_norm = normalize_datetime(new_val)
			if old_norm != new_norm:
				return True
		# Handle string/other comparisons
		elif old_val != new_val:
			old_str = str(old_val) if old_val else None
			new_str = str(new_val) if new_val else None
			if old_str != new_str:
				return True

	return False


def determine_attendance_status(
	working_hours: float,
	working_hours_threshold_for_absent: float,
	working_hours_threshold_for_half_day: float
) -> str:
	"""
	Determine attendance status based on working hours thresholds.

	This matches the original HRMS logic in ShiftType.get_attendance()
	(shift_type.py:251-260).

	Args:
		working_hours: Total working hours calculated from checkins
		working_hours_threshold_for_absent: Threshold below which status is "Absent"
		working_hours_threshold_for_half_day: Threshold below which status is "Half Day"

	Returns:
		str: "Absent", "Half Day", or "Present"
	"""
	from frappe.utils import flt

	# Match original HRMS logic exactly:
	# 1. Check absent threshold first
	if working_hours_threshold_for_absent and flt(working_hours) < flt(working_hours_threshold_for_absent):
		return "Absent"

	# 2. Check half day threshold
	if working_hours_threshold_for_half_day and flt(working_hours) < flt(working_hours_threshold_for_half_day):
		return "Half Day"

	# 3. Default to Present
	return "Present"


def is_late_entry(in_time, attendance_date, shift_data: Dict) -> bool:
	"""Vào trễ — chỉ phụ thuộc `in_time`, KHÔNG cần `out_time`.

	🔴 Trước 12/08/2026, `late_entry` chỉ được tính trong nhánh `if in_time and out_time`.
	Ai chưa/không quẹt ra thì **không bao giờ** bị đánh dấu vào trễ, dù muộn cả tiếng:

	    TIQN-2349  12/08  ca Day 08:00  vào 09:15  →  late_entry = 0

	Đo lúc phát hiện: 952 bản có `in_time` mà thiếu `out_time`, trong đó **9 bản vào trễ
	thật** nhưng cả 9 đều `late_entry = 0`.

	Việc này sẽ chạm tiền khi tính **thưởng chuyên cần** — quy chế trừ theo *số lần* đi trễ
	(`payroll_docs/PLAN_ATTENDANCE_VS_QUYCHE.md` mục A4), nên đếm thiếu là trả thừa thưởng.

	⚠ Phải **trong ca** mới tính đi trễ: `shift_start + grace < in_time < shift_end`.
	Người đến SAU khi ca đã tan không phải "đi làm muộn" mà là **làm ngoài ca** (OT, hoặc ca
	bị gán sai) — đánh dấu đi trễ sẽ trừ oan thưởng chuyên cần, vì quy chế trừ theo *số lần*
	đi trễ. Đã gặp: `TIQN-1613` vào **19:00** và `TIQN-2334` vào **19:02** trong khi ca `Day`
	tan 17:00. `custom_note` đã đánh dấu các ca đó để HR xử lý riêng.

	Chủ Nhật bỏ qua: §8 lấy ranh giới ca từ đăng ký OT, và làm ngày CN vốn không tính đi trễ.
	"""
	if not in_time or attendance_date.weekday() == 6:
		return False
	if not cint(shift_data.get('enable_late_entry_marking')):
		return False
	start, end = shift_data.get('start_time'), shift_data.get('end_time')
	if start is None or end is None:
		return False
	base = datetime.combine(attendance_date, datetime.min.time())
	shift_start, shift_end = base + start, base + end
	grace = timedelta(minutes=cint(shift_data.get('late_entry_grace_period')))
	return shift_start + grace < in_time < shift_end


def discard_pre_shift_checkout(in_time, out_time, attendance_date, shift_data: Dict):
	"""Bỏ `out_time` khi TOÀN BỘ log nằm trước giờ vào ca — đó không phải lần quẹt ra.

	Engine ghép `in_time` = log đầu, `out_time` = log cuối. Công nhân quẹt **đúp** ở cửa
	lúc vào (hoặc quẹt lại vài phút sau) tạo ra một `out_time` giả nằm trước cả giờ vào ca:

	    TIQN-1168  12/08  ca Day 08:00-17:00   in 07:52:44   out 07:52:46

	`working_hours` khi đó = 0. Trong lúc ca chưa tan thì `resolve_attendance_status()` vẫn
	cho `Present`, nhưng **sau khi tan ca** cái `out_time` giả đó đẩy bản ghi xuống ngưỡng
	vắng ⇒ `Absent`, cắt trọn ngày lương của người thực ra có đi làm.

	Một lần quẹt trước giờ vào ca **luôn** là quẹt vào. Bỏ `out_time` thì bản ghi rơi đúng
	nhánh "đã đến làm, chưa/quên quẹt ra" của `resolve_attendance_status()`.

	Đo 26/07-12/08 (13.155 bản có đủ in+out): **163 bản** dính, khoảng cách in→out từ 1 giây
	tới **630 giây** — nên quy tắc "gộp hai log cách nhau < 60 giây" bỏ sót 8 bản. Điều kiện
	`out_time <= shift_start` cũng hẹp hơn nhiều: chỉ cần quẹt ra lúc tan ca là không kích
	hoạt, nên **không gây churn** (quy tắc < 60s làm 2.119 bản bị ghi lại mỗi FULL run).

	⚠ Bỏ qua Chủ Nhật: §8 lấy ranh giới ca từ **đăng ký OT**, không phải `Shift Type`.
	⚠ Chỉ đụng `out_time`. `in_time` = log đầu vẫn luôn đúng.
	⚠ KHÔNG áp cho chiều ngược lại (toàn bộ log SAU giờ tan ca) — đến sau khi ca đã kết thúc
	   không phải là "quên quẹt ra"; `custom_note` đánh dấu để HR xử lý.
	"""
	if not (in_time and out_time) or attendance_date.weekday() == 6:
		return out_time

	start = shift_data.get('start_time')
	if start is None:
		return out_time

	shift_start = datetime.combine(attendance_date, (datetime.min + start).time())
	return None if out_time <= shift_start else out_time


def is_shift_in_progress(attendance_date, shift_data: Dict) -> bool:
	"""Ca của **người này** trong ngày này đã tan chưa?

	Mỗi ca tan một giờ khác nhau (Shift 1 14:00 · Canteen 6:30 15:30 · Canteen 16:00 ·
	Day 17:00 · Shift 2 22:00) nên không dùng được một mốc chung.

	Dùng `frappe.flags.current_datetime` nếu có, để test giả lập được thời điểm.
	"""
	end = shift_data.get('end_time')
	if end is None:
		return False
	shift_end = datetime.combine(attendance_date, (datetime.min + end).time())
	now = frappe.flags.current_datetime or frappe.utils.now_datetime()
	return now < shift_end


def is_shift_not_started(attendance_date, shift_data: Dict) -> bool:
	"""Ca của **người này** trong ngày này đã tới giờ vào chưa?

	Đối xứng với `is_shift_in_progress()`, nhưng cho nhánh KHÔNG có log nào. Ca 2 vào
	14:00 mà job chạy 08:00 thì cả ca bị chấm `Absent` — họ chưa vắng, chỉ là chưa tới giờ.

	Ngày đã qua luôn trả False (`shift_start` nằm trước `now`) nên kết quả của ngày cũ
	vẫn tất định. Ngày tương lai trả True — cũng đúng, không nên tạo chấm công trước.

	Dùng `frappe.flags.current_datetime` nếu có, để test giả lập được thời điểm.
	"""
	start = shift_data.get('start_time')
	if start is None:
		return False
	shift_start = datetime.combine(attendance_date, (datetime.min + start).time())
	now = frappe.flags.current_datetime or frappe.utils.now_datetime()
	return now < shift_start


def resolve_attendance_status(
	status_hours: float, in_time, out_time, attendance_date, shift_data: Dict
) -> str:
	"""Trạng thái chấm công cuối cùng cho một ngày.

	🔴 Ngưỡng `working_hours_threshold_for_absent` / `_for_half_day` **chỉ có nghĩa SAU KHI
	TAN CA**. Trong lúc ca còn đang diễn ra, người lao động chưa quẹt ra là chuyện bình
	thường — kết luận "vắng" lúc đó là sai.

	Ca thực tế gặp: công nhân quẹt **đúp** ở cửa lúc vào (hai log cách nhau 1-7 giây), engine
	ghép thành cặp IN/OUT ⇒ `working_hours = 0` ⇒ dưới ngưỡng 2,0 ⇒ `Absent`. Đo lúc 16:44
	ngày 11/08/2026: **264 bản Absent, trong đó 262 thuộc ca CHƯA TAN** (mức nền ngày thường
	chỉ 65-95).

	⚠ Khi ca chưa tan phải bỏ qua **CẢ HAI** ngưỡng. Chỉ bỏ ngưỡng vắng thì `0 < 4,01` rơi
	tiếp xuống `Half Day` — còn tệ hơn, vì kéo theo `half_day_status` và trừ nửa ngày lương.

	Hệ quả có chủ ý: kết quả của **ngày đang diễn ra** đổi theo giờ chạy (16h ra `Present`,
	20h ra `Absent`). Chấm công ngày chưa trọn vốn là số tạm; ngày đã qua thì
	`is_shift_in_progress()` luôn False nên kết quả **tất định**.
	"""
	if not in_time:
		# Không có log nào — lẽ ra đã bị lọc từ trước, giữ để chắc chắn
		return 'Absent'

	if is_shift_in_progress(attendance_date, shift_data):
		return 'Present'

	if not out_time:
		# Đã quẹt vào nhưng KHÔNG có log ra — quên quẹt, hoặc máy sót log.
		# Người lao động đã đến làm; để `Absent` là cắt trọn ngày lương của họ.
		# `custom_note` đã ghi "Only one check-in record" để HR rà lại.
		# 🔴 Đừng bỏ nhánh này. 2026-08-11 nó từng bị xoá vì đo nhầm: mẫu khảo sát
		# chỉ lấy bản ghi `status='Absent'`, mà mọi bản nhánh này xử lý đều đã thành
		# `Present` nên không nằm trong mẫu — đo ra 0 và kết luận "nhánh chết".
		# Đo đúng (không lọc status): 728 bản đang ở `Present` nhờ nhánh này.
		return 'Present'

	return determine_attendance_status(
		working_hours=status_hours,
		working_hours_threshold_for_absent=shift_data.get('working_hours_threshold_for_absent', 0),
		working_hours_threshold_for_half_day=shift_data.get('working_hours_threshold_for_half_day', 0),
	)


# ============================================================================
# OPTIMIZED DATA PRELOADING
# ============================================================================

def _holiday_ranges_by_employee(emp_company: Dict[str, str], from_date, to_date) -> Dict[str, list]:
	"""`{emp: [{holiday_list, from_date, to_date}]}` — Holiday List có hiệu lực ở từng ngày của kỳ.

	Gán Holiday List qua doctype Holiday List Assignment (HRMS v16.15+): ưu tiên assignment của
	nhân viên, ngày nào không có thì lấy của company. KHÔNG dùng field cũ Employee.holiday_list.

	HRMS v16.20 (commit c20e8deda) xoá `get_assigned_holiday_lists_to_employee_and_company`, thay
	bằng `get_holiday_list_ranges_for_employees`. Import đặt TRONG hàm: import lỗi ở đầu module
	từng làm sập cả module này ⇒ ShiftType không được patch ⇒ cron hàng giờ chạy logic chấm
	công GỐC của HRMS, và kéo theo mọi override nạp sau nó trong overrides/__init__.py.
	"""
	try:
		from hrms.utils.holiday_list import get_holiday_list_ranges_for_employees
	except ImportError:  # HRMS < v16.20 — giữ để rollback HRMS vẫn chạy được
		from hrms.utils.holiday_list import (
			fill_employee_holiday_list_date_gaps_with_company_holiday_list,
			get_assigned_holiday_lists_to_employee_and_company,
		)

		start, end = getdate(from_date), getdate(to_date)
		assigned = get_assigned_holiday_lists_to_employee_and_company(
			list(emp_company) + list({c for c in emp_company.values() if c}), start, end
		)
		return {
			emp: fill_employee_holiday_list_date_gaps_with_company_holiday_list(
				assigned.get(emp, []), assigned.get(company, []), start, end
			)
			for emp, company in emp_company.items()
		}

	return get_holiday_list_ranges_for_employees(emp_company, from_date, to_date)


def preload_reference_data(employee_list: List[str], from_date: str, to_date: str) -> Dict:
	"""
	Preload ALL reference data needed for processing in a single pass.
	This eliminates thousands of individual queries.

	Returns:
		dict: {
			'employees': {emp_id: {...details}},
			'shifts': {shift_name: {...details}},
			'shift_assignments': {emp_id: [{...assignments}]},
			'holidays': {holiday_list: set(dates)},
			'employee_holidays': {emp_id: set(dates)},      # nguồn tra ngày nghỉ
			'existing_attendance': {(emp, date): attendance_name}
		}
	"""
	print(f"\n{'='*80}")
	print(f"📦 PRELOADING REFERENCE DATA")
	print(f"{'='*80}")
	start = time.time()

	data = {}

	# 1. Load employee details
	print(f"   Loading {len(employee_list)} employee details...")
	data['employees'] = {}
	emp_data = frappe.get_all(
		"Employee",
		filters={"name": ["in", employee_list]} if employee_list else {},
		fields=[
			"name", "employee_name", "status", "date_of_joining",
			# Bỏ "holiday_list": Holiday List nay lấy qua Holiday List Assignment (mục 4 bên dưới)
			"relieving_date", "default_shift",
			"department", "company", "gender",
			# Carried into the bulk INSERT below: that INSERT bypasses the ORM, so
			# fetch_from on Attendance.custom_section/custom_group never fires.
			"custom_section", "custom_group"
		]
	)
	for emp in emp_data:
		data['employees'][emp.name] = emp
	print(f"   ✓ Loaded {len(data['employees'])} employees")

	# 2. Load shift type details
	print(f"   Loading shift type details...")
	data['shifts'] = {}
	shifts = frappe.get_all(
		"Shift Type",
		filters={"enable_auto_attendance": 1},
		fields=[
			"name", "start_time", "end_time", "custom_begin_break_time",
			"custom_end_break_time", "custom_standard_working_hours",
			"overtime_type", "custom_overtime_minutes_threshold",
			"enable_late_entry_marking", "late_entry_grace_period",
			"enable_early_exit_marking", "early_exit_grace_period",
			"mark_auto_attendance_on_holidays", "process_attendance_after",
			"last_sync_of_checkin",
			# CRITICAL: Add threshold fields for status determination (matches original HRMS logic)
			"working_hours_threshold_for_half_day",
			"working_hours_threshold_for_absent"
		]
	)
	for shift in shifts:
		data['shifts'][shift.name] = shift
	print(f"   ✓ Loaded {len(data['shifts'])} shift types")

	# 2b. Load Leave Type abbreviations (for custom_leave_application_abbreviation)
	print(f"   Loading leave type abbreviations...")
	data['leave_type_abbreviations'] = {}
	leave_types = frappe.get_all(
		"Leave Type",
		fields=["name", "custom_abbreviation"]
	)
	for lt in leave_types:
		# Use custom_abbreviation if set, otherwise first 2 chars of name
		abbr = lt.custom_abbreviation if lt.custom_abbreviation else lt.name[:2].upper()
		data['leave_type_abbreviations'][lt.name] = abbr
	print(f"   ✓ Loaded {len(data['leave_type_abbreviations'])} leave type abbreviations")

	# 3. Load shift assignments (for date range)
	print(f"   Loading shift assignments...")
	data['shift_assignments'] = defaultdict(list)
	# NOTE: no status filter — HRMS's nightly job marks assignments whose
	# end_date has passed as "Inactive" (= expired, still historically valid).
	# Filtering on Active would silently resolve past dates to the default
	# shift on every recompute. To void an assignment, CANCEL it (docstatus 2).
	assignments = frappe.get_all(
		"Shift Assignment",
		filters={
			"employee": ["in", employee_list] if employee_list else ["is", "set"],
			"docstatus": 1,
			"start_date": ["<=", to_date]
		},
		fields=["employee", "shift_type", "start_date", "end_date"]
	)
	for assign in assignments:
		data['shift_assignments'][assign.employee].append(assign)
	# Pre-sort each employee's assignments by start_date desc (newest first) — done once here
	# so get_employee_shift_cached() can iterate without re-sorting on every call
	for emp_id in data['shift_assignments']:
		data['shift_assignments'][emp_id].sort(
			key=lambda x: getdate(x.start_date) if isinstance(x.start_date, str) else x.start_date,
			reverse=True
		)
	print(f"   ✓ Loaded {len(assignments)} shift assignments for {len(data['shift_assignments'])} employees")

	# 4. Load holidays — Holiday List Assignment, theo từng NHÂN VIÊN
	#
	# KHÔNG dùng field cũ Employee.holiday_list: chỉ 377/1036 NV có set, nên với
	# 659 NV còn lại is_holiday_cached() luôn trả False -> ngày lễ bị chấm Absent
	# (thực tế 30/04, 01/05, 02/05/2026 đã bị Absent cho 700 người).
	#
	# Lấy theo KHOẢNG hiệu lực trong kỳ, không lấy MỘT list theo ngày đầu kỳ: kỳ
	# 26/12/2025-25/01/2026 từng lấy list "2025", không thấy 01/01/2026 trong list "2026"
	# => 848 NV bị chấm Absent đúng ngày Tết Dương lịch.
	#
	# Theo nhân viên (không theo company) cho khớp với Salary Slip của HRMS: HR gán
	# Holiday List riêng cho một NV thì chấm công và lương vẫn cùng một danh sách ngày nghỉ.
	# Hiện chỉ có assignment cấp Company nên mọi NV ra cùng một dãy khoảng — set ngày được
	# dùng chung theo dãy khoảng, không nhân bản cho từng người.
	print(f"   Loading holiday lists (Holiday List Assignment)...")
	data['holidays'] = {}            # {holiday_list: set(dates)} — chỉ để log/chẩn đoán
	data['employee_holidays'] = {}   # {emp_id: set(dates)} — nguồn tra cứu chính

	emp_company = {emp.name: emp.company for emp in emp_data if emp.company}
	ranges_by_emp = _holiday_ranges_by_employee(emp_company, from_date, to_date) if emp_company else {}
	all_ranges = [rng for ranges in ranges_by_emp.values() for rng in ranges]

	dates_by_list = defaultdict(list)
	if all_ranges:
		# Một query cho cả kỳ thay vì một query cho mỗi khoảng; clip theo khoảng ở dưới.
		for holiday in frappe.get_all(
			"Holiday",
			filters={
				"parent": ["in", list({rng["holiday_list"] for rng in all_ranges})],
				"holiday_date": ["between", [
					min(getdate(rng["from_date"]) for rng in all_ranges),
					max(getdate(rng["to_date"]) for rng in all_ranges),
				]],
			},
			fields=["parent", "holiday_date"],
		):
			dates_by_list[holiday.parent].append(getdate(holiday.holiday_date))

	dates_by_ranges = {}  # {((list, from, to), ...): set(dates)}
	for emp_id, ranges in ranges_by_emp.items():
		key = tuple((rng["holiday_list"], getdate(rng["from_date"]), getdate(rng["to_date"])) for rng in ranges)
		if key not in dates_by_ranges:
			dates = set()
			for holiday_list, range_from, range_to in key:
				# clip theo đúng khoảng hiệu lực của assignment, không lấy cả list
				in_range = {d for d in dates_by_list[holiday_list] if range_from <= d <= range_to}
				data['holidays'].setdefault(holiday_list, set()).update(in_range)
				dates |= in_range
			dates_by_ranges[key] = dates
		data['employee_holidays'][emp_id] = dates_by_ranges[key]

	no_list = len(emp_data) - len(data['employee_holidays'])
	print(f"   ✓ Loaded holidays for {len(data['employee_holidays'])} employees: "
	      + ", ".join(
			f"{'+'.join(hl for hl, _, _ in key) or 'none'} ({len(dates)} days)"
			for key, dates in dates_by_ranges.items()
		)
	      + (f" — ⚠ {no_list} employee(s) without any Holiday List" if no_list else ""))

	# 5. Load existing attendance (to avoid duplicates)
	print(f"   Loading existing attendance...")
	data['existing_attendance'] = {}
	existing = frappe.get_all(
		"Attendance",
		filters={
			"employee": ["in", employee_list] if employee_list else ["is", "set"],
			"attendance_date": ["between", [from_date, to_date]],
			"docstatus": ["!=", 2]
		},
		# Load ALL fields needed for _check_attendance_changes() comparison
		fields=[
			"name", "employee", "attendance_date", "shift", "status",
			"leave_type", "leave_application", "custom_leave_application_abbreviation",
			"custom_leave_type_2", "custom_leave_application_2",  # Dual leave support
			"half_day_status", "modify_half_day_status", "custom_note",
			"in_time", "out_time", "working_hours", "custom_actual_working_hours",
			"late_entry", "early_exit",
			"custom_hour_reduction", "actual_overtime_duration",
			"custom_approved_overtime_duration", "custom_final_overtime_duration",
			"overtime_type", "standard_working_hours"
		]
	)
	for att in existing:
		key = (att.employee, att.attendance_date)
		data['existing_attendance'][key] = att
	print(f"   ✓ Loaded {len(data['existing_attendance'])} existing attendance records")

	# 6. Load maternity tracking (Employee Maternity - cấu trúc mới: 1 record/employee)
	print(f"   Loading maternity tracking...")
	data['maternity_tracking'] = {}

	try:
		# Query mới: 1 record/employee với 3 cặp ngày riêng biệt
		# Filter: record có ít nhất 1 giai đoạn overlap với [from_date, to_date]
		params = {"from_date": from_date, "to_date": to_date}
		date_overlap_filter = """
			(
			    (maternity_from_date IS NOT NULL AND maternity_from_date <= %(to_date)s
			     AND maternity_to_date IS NOT NULL AND maternity_to_date >= %(from_date)s)
			    OR
			    (pregnant_from_date IS NOT NULL AND pregnant_from_date <= %(to_date)s
			     AND COALESCE(pregnant_to_date, estimated_due_date) >= %(from_date)s)
			    OR
			    (youg_child_from_date IS NOT NULL AND youg_child_from_date <= %(to_date)s
			     AND youg_child_to_date IS NOT NULL AND youg_child_to_date >= %(from_date)s)
			)
		"""

		if employee_list:
			params["employees"] = employee_list
			where_clause = f"employee IN %(employees)s AND {date_overlap_filter}"
		else:
			where_clause = date_overlap_filter

		raw_records = frappe.db.sql(f"""
			SELECT employee,
			       pregnant_from_date, pregnant_to_date, estimated_due_date,
			       maternity_from_date, maternity_to_date,
			       youg_child_from_date, youg_child_to_date,
			       apply_hour_reduction
			FROM `tabEmployee Maternity`
			WHERE {where_clause}
		""", params, as_dict=True)

		# Chuyển mỗi record thành danh sách các "virtual periods" để
		# check_maternity_status_cached có thể xử lý theo logic cũ
		for rec in raw_records:
			emp = rec.employee
			if emp not in data['maternity_tracking']:
				data['maternity_tracking'][emp] = []

			# Pregnant period
			if rec.pregnant_from_date:
				eff_to = rec.pregnant_to_date or rec.estimated_due_date
				if eff_to:
					data['maternity_tracking'][emp].append({
						"type": "Pregnant",
						"from_date": getdate(rec.pregnant_from_date),
						"effective_to_date": getdate(eff_to),
						"estimated_due_date": rec.estimated_due_date,
						"apply_hour_reduction": rec.apply_hour_reduction,
					})

			# Maternity Leave period
			if rec.maternity_from_date and rec.maternity_to_date:
				data['maternity_tracking'][emp].append({
					"type": "Maternity Leave",
					"from_date": getdate(rec.maternity_from_date),
					"effective_to_date": getdate(rec.maternity_to_date),
					"apply_hour_reduction": 1,
				})

			# Young Child period
			if rec.youg_child_from_date and rec.youg_child_to_date:
				data['maternity_tracking'][emp].append({
					"type": "Young Child",
					"from_date": getdate(rec.youg_child_from_date),
					"effective_to_date": getdate(rec.youg_child_to_date),
					"apply_hour_reduction": 1,
				})

		total_periods = sum(len(v) for v in data['maternity_tracking'].values())
		print(f"   ✓ Loaded {len(raw_records)} maternity records → {total_periods} active periods")
	except Exception as e:
		print(f"   ⚠️  Error loading maternity tracking: {str(e)}")

	# 7. Load Leave Applications (Approved leaves)
	# Submitted only, or Draft + Submitted when include_draft_leave_application setting is ON
	# (nghỉ đã duyệt trên giấy nhưng HR chưa kịp submit trước kỳ chốt lương).
	from customize_erpnext.customize_erpnext.doctype.attendance_calculation_setting.attendance_calculation_setting import (
		get_leave_docstatus_condition,
	)
	leave_docstatus_cond = get_leave_docstatus_condition()

	print(f"   Loading approved leave applications ({leave_docstatus_cond})...")
	data['leave_applications'] = {}

	# Query approved leaves that overlap with date range
	# Based on HRMS attendance.py:check_leave_record() logic
	if employee_list:
		leave_records = frappe.db.sql(f"""
			SELECT
				employee,
				leave_type,
				from_date,
				to_date,
				half_day,
				half_day_date,
				name as leave_application
			FROM `tabLeave Application`
			WHERE employee IN %(employees)s
			  AND status = 'Approved'
			  AND {leave_docstatus_cond}
			  AND from_date <= %(to_date)s
			  AND to_date >= %(from_date)s
			ORDER BY name
		""", {
			"employees": employee_list,
			"from_date": from_date,
			"to_date": to_date
		}, as_dict=True)
	else:
		leave_records = frappe.db.sql(f"""
			SELECT
				employee,
				leave_type,
				from_date,
				to_date,
				half_day,
				half_day_date,
				name as leave_application
			FROM `tabLeave Application`
			WHERE status = 'Approved'
			  AND {leave_docstatus_cond}
			  AND from_date <= %(to_date)s
			  AND to_date >= %(from_date)s
			ORDER BY name
		""", {
			"from_date": from_date,
			"to_date": to_date
		}, as_dict=True)

	# Build index: (employee, date) -> list of leave details
	# Use list to support dual leave: 2 Half Day LAs on same date
	for record in leave_records:
		current_date = getdate(record.from_date)
		end_date = getdate(record.to_date)

		leave_abbr = data['leave_type_abbreviations'].get(record.leave_type, record.leave_type[:2].upper())

		while current_date <= end_date:
			key = (record.employee, current_date)
			if key not in data['leave_applications']:
				data['leave_applications'][key] = []
			data['leave_applications'][key].append({
				'leave_type': record.leave_type,
				'leave_application': record.leave_application,
				'is_half_day': record.half_day,
				'half_day_date': getdate(record.half_day_date) if record.half_day_date else None,
				'abbreviation': leave_abbr
			})
			current_date = frappe.utils.add_days(current_date, 1)

	total_leave_days = len(data['leave_applications'])
	print(f"   ✓ Loaded {len(leave_records)} leave applications ({total_leave_days} leave-days)")

	# ============================================================================
	# 8. Load Overtime Registrations (for Sunday attendance logic)
	# ============================================================================
	# Mục đích: Preload phiếu đăng ký OT đã submit (docstatus=1) để phục vụ
	# tính công ngày Chủ Nhật trong STEP 3.
	#
	# Cấu trúc dữ liệu: {(employee_id, date): [{begin_time, end_time}, ...]}
	# - Cho phép O(1) lookup theo (nhân viên, ngày)
	# - Nhiều OT entries cùng ngày → lấy min(begin_time), max(end_time)
	#
	# Sử dụng tại STEP 3 - Sunday Override:
	# - Có OT Registration → shift start/end = OT begin/end, tính working_hours
	#   theo logic morning+afternoon cũ, trừ giờ nghỉ trưa từ shift config
	# - Không có OT Registration → tính bình thường, OT = 0
	# ============================================================================
	print(f"   Loading overtime registrations...")
	data['overtime_registrations'] = {}  # {(employee, date): [{begin_time, end_time}]}

	try:
		ot_filters = {
			"from_date": from_date,
			"to_date": to_date
		}
		# Submitted only, or Draft + Submitted when include_draft_ot setting is ON
		from customize_erpnext.customize_erpnext.doctype.attendance_calculation_setting.attendance_calculation_setting import get_ot_docstatus_condition
		ot_docstatus_cond = get_ot_docstatus_condition("or_doc")

		if employee_list:
			ot_filters["employees"] = tuple(employee_list)
			ot_sql = f"""
				SELECT ord.employee, ord.date, ord.begin_time, ord.end_time
				FROM `tabOvertime Registration Detail` ord
				JOIN `tabOvertime Registration` or_doc ON ord.parent = or_doc.name
				WHERE {ot_docstatus_cond}
				  AND ord.date BETWEEN %(from_date)s AND %(to_date)s
				  AND ord.employee IN %(employees)s
			"""
		else:
			ot_sql = f"""
				SELECT ord.employee, ord.date, ord.begin_time, ord.end_time
				FROM `tabOvertime Registration Detail` ord
				JOIN `tabOvertime Registration` or_doc ON ord.parent = or_doc.name
				WHERE {ot_docstatus_cond}
				  AND ord.date BETWEEN %(from_date)s AND %(to_date)s
			"""

		ot_records = frappe.db.sql(ot_sql, ot_filters, as_dict=True)

		for record in ot_records:
			key = (record.employee, record.date)
			if key not in data['overtime_registrations']:
				data['overtime_registrations'][key] = []
			data['overtime_registrations'][key].append({
				'begin_time': record.begin_time,
				'end_time': record.end_time
			})

		print(f"   ✓ Loaded {len(ot_records)} overtime registration entries")
	except Exception as e:
		print(f"   ⚠️  Error loading overtime registrations: {str(e)}")

	elapsed = time.time() - start
	print(f"   ⏱️  Preload completed in {elapsed:.2f}s")
	print(f"{'='*80}\n")

	return data


def check_maternity_status_cached(employee: str, attendance_date: date, ref_data: Dict) -> Tuple[Optional[str], bool]:
	"""
	Check employee maternity status using preloaded data (no DB queries).

	Matches original logic from employee_utils.py:check_employee_maternity_status()

	Args:
		employee: Employee ID
		attendance_date: Date to check
		ref_data: Preloaded reference data

	Returns:
		tuple: (maternity_status, apply_pregnant_benefit)
			- maternity_status: 'Pregnant', 'Maternity Leave', 'Young Child', or None
			- apply_pregnant_benefit: True if should reduce working hours by 1 hour
	"""
	maternity_records = ref_data.get('maternity_tracking', {}).get(employee, [])

	for record in maternity_records:
		# Check if date is within the maternity period
		# effective_to_date = to_date if set, else estimated_due_date
		effective_to_date = record.get('effective_to_date') or record.get('to_date') or record.get('estimated_due_date')
		if not effective_to_date:
			continue
		if record['from_date'] <= attendance_date <= effective_to_date:
			maternity_status = record['type']
			apply_pregnant_benefit = False

			# Logic:
			# - Young Child: always apply benefit (reduce working hours)
			# - Maternity Leave: always apply benefit
			# - Pregnant: only if apply_hour_reduction checkbox is ticked
			if record['type'] in ('Young Child', 'Maternity Leave'):
				apply_pregnant_benefit = True
			elif record['type'] == 'Pregnant' and record.get('apply_hour_reduction'):
				apply_pregnant_benefit = True

			return (maternity_status, apply_pregnant_benefit)

	return (None, False)


def check_leave_status_cached(employee: str, attendance_date: date, ref_data: Dict) -> Optional[Dict]:
	"""
	Check if employee has approved leave on this date using preloaded data (no DB queries).

	Based on HRMS attendance.py:check_leave_record() logic.
	Supports dual leave: 2 Half Day LAs on the same date.

	Returns:
		dict: {
			'status': 'On Leave' or 'Half Day',
			'leave_type': leave type name (LA1),
			'leave_application': leave application ID (LA1),
			'abbreviation': combined abbreviation,
			'leave_type_2': second leave type (only for dual leave),
			'leave_application_2': second leave application ID (only for dual leave),
		}
		or None if no leave found
	"""
	key = (employee, attendance_date)
	leave_list = ref_data.get('leave_applications', {}).get(key)

	if not leave_list:
		return None

	# Filter to leaves active on this specific date
	# (half-day LAs only count on their half_day_date)
	active = []
	for ld in leave_list:
		if ld['is_half_day']:
			if ld['half_day_date'] == attendance_date:
				active.append(ld)
		else:
			active.append(ld)

	if not active:
		return None

	# Tat dinh: hai query preload khong co ORDER BY nen thu tu do MySQL quyet dinh.
	# Sap theo ten don de ket qua khong doi giua cac lan chay.
	active.sort(key=lambda x: x['leave_application'] or '')

	if len(active) == 1:
		ld = active[0]
		if ld['is_half_day']:
			status = 'Half Day'
			abbreviation = combined_abbreviation(ld['leave_type'], None)
		else:
			status = 'On Leave'
			abbreviation = ld.get('abbreviation', '')
		return {
			'status': status,
			'leave_type': ld['leave_type'],
			'leave_application': ld['leave_application'],
			'abbreviation': abbreviation,
			'leave_type_2': None,
			'leave_application_2': None,
		}

	# Dual leave: 2 don nua ngay cung ngay.
	#
	# 🔴 Trang thai la 'Half Day', KHONG phai 'On Leave'. Hai nua ngay cong lai dung bang mot
	# ngay vang mat, nhung 'On Leave' lam HRMS tru TRON ngay (salary_slip.py:800 dat
	# equivalent_lwp = 1), con quy dinh cho OP/2 = 0,5 ngay cong.
	#
	# leave_type phai la nua is_lwp=1: HRMS chi tru luong theo loai nam o field do. Dat nguoc
	# lai (vd Phep nam) thi HRMS bo qua ca ngay -> tra du luong cho ngay chi lam nua buoi.
	# Xem overrides/leave_application/QUY_DINH_NGHI_PHEP_2025.md muc 5.2.
	la_by_type = {ld['leave_type']: ld for ld in active[:2]}
	primary_type, other_type = order_leave_types(active[0]['leave_type'], active[1]['leave_type'])
	la1 = la_by_type[primary_type]
	la2 = la_by_type[other_type] if other_type != primary_type else active[1]
	return {
		'status': 'Half Day',
		'leave_type': primary_type,
		'leave_application': la1['leave_application'],
		'abbreviation': combined_abbreviation(primary_type, other_type),
		'leave_type_2': other_type,
		'leave_application_2': la2['leave_application'],
	}


def apply_leave_to_attendance(att_data: Dict, ref_data: Dict) -> None:
	"""Ghi 5 field nghỉ phép + `status`/`half_day_status` cho MỘT ngày CÓ checkin.

	Nguồn sự thật DUY NHẤT là index đơn nghỉ đã preload (`check_leave_status_cached`),
	**không** phải bản ghi Attendance cũ.

	Trước đây nhánh update giữ nguyên (preserve) leave_type/leave_application từ bản ghi
	cũ và chỉ chỉnh `status` khi status CŨ là 'Half Day'/'On Leave'. Hai hệ quả đã đo được:

	  1. Ngày trước đó đã là 'Absent' thì giữ nguyên 'Absent' kèm link đơn nghỉ
	     → 61 bản ghi `Absent` mang đơn nghỉ đã duyệt (27 dòng Phép năm = trừ lương oan),
	       rải từ 12/2025 đến 08/2026.
	  2. Đơn bị cancel/xoá thì link cũ sống mãi, vì không có gì tra lại đơn còn hiệu lực.

	Giờ mọi ngày đều được tra lại từ đầu, nên engine tự lành cho MỌI nguồn lệch:
	cancel đơn, xoá đơn, amend, sửa ngày, import sai.

	Không có đơn phủ ngày này ⇒ XOÁ sạch 5 field (ghi None → `_update_attendance_rows`
	ghi xuống NULL), và giữ nguyên `status`/`half_day_status` đã tính từ giờ công.
	"""
	leave_status = check_leave_status_cached(
		att_data['employee'], att_data['attendance_date'], ref_data
	)

	if not leave_status:
		att_data['leave_type'] = None
		att_data['leave_application'] = None
		att_data['custom_leave_application_abbreviation'] = None
		att_data['custom_leave_type_2'] = None
		att_data['custom_leave_application_2'] = None
		return

	att_data['leave_type'] = leave_status['leave_type']
	att_data['leave_application'] = leave_status['leave_application']
	att_data['custom_leave_application_abbreviation'] = leave_status.get('abbreviation')
	att_data['custom_leave_type_2'] = leave_status.get('leave_type_2')
	att_data['custom_leave_application_2'] = leave_status.get('leave_application_2')

	# has_checkin = ĐÃ LÀM THẬT, không phải "có dấu vết quét". Một lần quét trơ buổi sáng
	# rồi về (không quét ra) làm 0 giờ ⇒ không phải Present.
	# Cùng luật với overrides/leave_application/leave_application.py.
	has_checkin = flt(att_data.get('working_hours')) > 0

	if leave_status['status'] == 'Half Day':
		att_data['status'] = 'Half Day'
		# 'Present' <=> nửa CÒN LẠI được công ty trả lương: đi làm (có checkin) HOẶC
		# đơn nghỉ thứ hai có is_lwp = 0. Gán 'Absent' sai sẽ trừ HAI lần
		# (salary_slip.py:790 + :588) = mất trọn một ngày lương. Quy định mục 5.2.
		att_data['half_day_status'] = resolve_half_day_status(
			has_checkin, leave_status.get('leave_type_2')
		)
	else:
		# Nghỉ nguyên ngày: có đi làm ⇒ Present (vẫn giữ link đơn), không ⇒ On Leave.
		att_data['status'] = 'Present' if has_checkin else 'On Leave'
		att_data['half_day_status'] = None


def get_employee_shift_cached(
	employee: str,
	attendance_date,
	ref_data: Dict
) -> Optional[str]:
	"""
	Get employee's shift for a date using preloaded data (no DB queries).

	Args:
		employee: Employee ID
		attendance_date: Date to check (date or string)
		ref_data: Preloaded reference data

	Returns:
		str: Shift name or None
	"""
	# Ensure attendance_date is a date object
	if isinstance(attendance_date, str):
		attendance_date = getdate(attendance_date)
	elif hasattr(attendance_date, 'date'):
		# datetime object
		attendance_date = attendance_date.date()

	# Assignments are pre-sorted by start_date desc in preload_reference_data()
	assignments = ref_data['shift_assignments'].get(employee, [])

	for assign in assignments:
		# Ensure dates are comparable
		start_date = getdate(assign.start_date) if isinstance(assign.start_date, str) else assign.start_date
		end_date = getdate(assign.end_date) if assign.end_date and isinstance(assign.end_date, str) else assign.end_date

		if start_date <= attendance_date:
			if not end_date or end_date >= attendance_date:
				return assign.shift_type

	# Priority: Shift Assignment (above) -> employee default_shift -> configured
	# default shift (all null => default so a shift is always resolved)
	default_shift = get_attendance_settings().default_shift
	emp_data = ref_data['employees'].get(employee)
	return (emp_data.default_shift or default_shift) if emp_data else default_shift


def is_holiday_cached(
	employee: str,
	attendance_date: date,
	ref_data: Dict
) -> bool:
	"""
	Check if date is a holiday using preloaded data (no DB queries).

	Args:
		employee: Employee ID
		attendance_date: Date to check
		ref_data: Preloaded reference data

	Returns:
		bool: True if holiday, False otherwise
	"""
	# Ngày nghỉ tra theo Holiday List Assignment của nhân viên (thiếu thì của company),
	# không theo field cũ trên Employee. Set này đã gộp mọi Holiday List có hiệu lực
	# trong kỳ, mỗi list clip đúng khoảng của nó — nên kỳ vắt qua năm vẫn đúng.
	return attendance_date in ref_data.get('employee_holidays', {}).get(employee, ())


def should_mark_attendance_cached(
	employee: str,
	attendance_date: date,
	shift_name: str,
	ref_data: Dict
) -> bool:
	"""
	Determine if attendance should be marked for days WITHOUT check-ins.

	IMPORTANT: This function is ONLY used for "no check-in" paths.
	When employee HAS check-ins, attendance is always created (even on holidays/Sundays)
	— that logic is handled separately in STEP 3 checkin processing.

	Default behavior: Do NOT create attendance on Holiday & Sunday
	unless employee has check-ins, or the shift has "Mark Auto Attendance on
	Holidays" enabled (see below).

	Args:
		employee: Employee ID
		attendance_date: Date to check
		shift_name: Shift type name
		ref_data: Preloaded reference data

	Returns:
		bool: True if should mark, False otherwise
	"""
	# Check employee status
	emp_data = ref_data['employees'].get(employee)
	if not emp_data:
		return False

	# Check if employee has joined
	if emp_data.date_of_joining and emp_data.date_of_joining > attendance_date:
		return False

	# Check if employee has left — don't mark Absent on or after relieving_date
	if emp_data.status == "Left" and emp_data.relieving_date:
		if emp_data.relieving_date <= attendance_date:
			return False

	# NOTE: Shift Type."Mark Auto Attendance on Holidays" is deliberately NOT
	# consulted here. Its field description is "auto attendance will be marked on
	# holidays IF EMPLOYEE CHECKINS EXIST", and upstream HRMS calls
	# should_mark_attendance() from inside the checkin groupby loop only
	# (hrms shift_type.py:145) — the no-checkin path
	# (mark_absent_for_dates_with_no_attendance → get_dates_for_attendance)
	# skips holidays unconditionally, flag or not.
	# Honouring the flag on THIS path (2026-08-06) created 28,798 bogus Sunday
	# Absent records in one afternoon, because all 5 shifts have it ticked.
	# Days WITH checkins are already always counted — see STEP 3.

	# Check holiday (from Holiday List) — no check-in means no attendance on holidays
	if is_holiday_cached(employee, attendance_date, ref_data):
		return False

	# Check Sunday (weekday 6 = Sunday) — no check-in means no attendance on Sundays
	if attendance_date.weekday() == 6:
		return False

	return True


def resolve_no_checkin_attendance(employee: str, att_date: date, ref_data: Dict) -> Optional[Dict]:
	"""
	Determine attendance data for a day WITHOUT check-ins.
	Shared by the post-shift-loop ABSENCE PASS and STEP 4 (mark absent).

	Priority: Maternity Leave (no attendance) → Leave Application → Absent.

	Returns:
		dict with status/leave/shift fields, or None when no attendance should
		exist — employee in Maternity Leave phase, or the shift has not started
		yet (see is_shift_not_started).
	"""
	maternity_status, custom_hour_reduction = check_maternity_status_cached(employee, att_date, ref_data)

	# Employee Maternity is the source of truth — no attendance during Maternity Leave
	if maternity_status == "Maternity Leave":
		return None

	shift = get_employee_shift_cached(employee, att_date, ref_data)
	shift_data = ref_data['shifts'].get(shift, {})

	# Based on HRMS attendance.py:check_leave_record() logic
	leave_status = check_leave_status_cached(employee, att_date, ref_data)
	if leave_status:
		status = leave_status['status']
		leave_type = leave_status['leave_type']
		leave_application = leave_status['leave_application']
		leave_abbreviation = leave_status.get('abbreviation')
		leave_type_2 = leave_status.get('leave_type_2')
		leave_application_2 = leave_status.get('leave_application_2')
	else:
		# 🔴 Ca chưa tới giờ vào ⇒ KHÔNG tạo chấm công. Không có log là đương nhiên khi
		# ca chưa bắt đầu; gán `Absent` lúc đó là chấm vắng cả ca 2 mỗi sáng.
		# Chỉ chặn đúng nhánh này: nghỉ phép đã duyệt vẫn phải ra `On Leave` bình thường
		# vì đơn nghỉ biết trước, không phụ thuộc giờ vào ca.
		if is_shift_not_started(att_date, shift_data):
			return None

		status = 'Absent'
		leave_type = leave_application = leave_abbreviation = None
		leave_type_2 = leave_application_2 = None

	# half_day_status phu thuoc nua CON LAI duoc tra luong hay khong, khong phai chi "co checkin".
	# Ca OP/2 (Om 1/2 + Phep nam 1/2) khong co checkin nao ma van la 'Present'.
	half_day_status = (
		resolve_half_day_status(False, leave_type_2) if status == 'Half Day' else None
	)

	# §7.9: approved OT from registrations is shown even with no checkins
	# (actual/final stay 0)
	approved_ot = 0
	ot_entries = ref_data.get('overtime_registrations', {}).get((employee, att_date), [])
	if ot_entries and shift_data:
		from customize_erpnext.overrides.employee_checkin.employee_checkin import calculate_overtime_segments
		seg_shift = frappe._dict(shift_data)
		# Maternity: registrations start at the reduced shift end — zone
		# classification needs the adjusted end_time
		if custom_hour_reduction and seg_shift.get('end_time') is not None:
			seg_shift.end_time = seg_shift.end_time - timedelta(
				hours=flt(get_attendance_settings().hour_reduction_hours)
			)
		approved_ot = calculate_overtime_segments(
			employee, att_date, None, None, seg_shift, ot_entries=ot_entries
		).approved

	return {
		'status': status,
		'custom_approved_overtime_duration': round_ot_hours(approved_ot),
		'leave_type': leave_type,
		'leave_application': leave_application,
		'custom_leave_application_abbreviation': leave_abbreviation,
		'custom_leave_type_2': leave_type_2,
		'custom_leave_application_2': leave_application_2,
		'half_day_status': half_day_status,
		'modify_half_day_status': 0,
		'custom_hour_reduction': custom_hour_reduction,
		'shift': shift,
		'standard_working_hours': shift_data.get('custom_standard_working_hours', 0),
		# Không có checkin thì mọi ghi chú bất thường cũ phải bị xoá; riêng ngày nghỉ HAI
		# nửa thì ghi câu giải thích `half_day_status` — xem `dual_leave_note()`.
		'custom_note': dual_leave_note(leave_type, leave_type_2, half_day_status),
	}


def _left_employee_note(relieving_date) -> str:
	"""
	custom_note sentence for a punch recorded on/after the relieving date.

	Defined once and shared by build_attendance_note() (STEP 3) and the left-employee
	cleanup (STEP 4b) so the two can never drift apart — STEP 4b matches on this
	text to decide whether the note is already there.
	"""
	return (
		f"Left employee (relieving {relieving_date}) but has check-ins"
		f" - attendance still counted, verify relieving date (HR to verify)"
	)


def build_attendance_note(
	employee: str,
	attendance_date: date,
	in_time,
	out_time,
	shift_data: Dict,
	emp_data: Dict,
	ref_data: Dict,
	working_hours: float = 0,
	raw_out_time=None
) -> Optional[str]:
	"""
	Build anomaly note (custom_note) for an attendance WITH check-ins.

	Flags (per LEGACY_APP_TIMESHEET_ALGORITHM.md §9-10):
	1. Left employee still has check-ins on/after relieving_date
	2. Early check-in / late check-out >= threshold WITHOUT an OT Registration
	   in the SAME zone (pre-shift registration excuses early-in only,
	   post-shift registration excuses late-out only)
	3. Sunday work — with & without OT Registration; + meal allowance when
	   worked > 4h spanning the shift's lunch break
	4. Female checkout in the configured window but no Employee Maternity info
	   — only for shifts ending at the window end (e.g. Day 17:00; Canteen ends
	   16:00 so its normal checkout must NOT be flagged), never on Sunday
	5. Only one check-in / all logs before shift start / all logs after shift end

	working_hours: real worked hours (pre-Sunday-reset value) for the Sunday
	meal-allowance check.

	Returns "; "-joined note string, or None when nothing abnormal.
	"""
	notes = []
	settings = get_attendance_settings()
	ot_entries = ref_data.get('overtime_registrations', {}).get((employee, attendance_date), [])

	# 1. Left employee still checking in
	if emp_data.get('status') == 'Left' and emp_data.get('relieving_date') \
			and attendance_date >= emp_data.get('relieving_date'):
		notes.append(_left_employee_note(emp_data.get('relieving_date')))

	# Raw shift boundaries from config — do NOT use the maternity-reduced end_time
	# (leaving 1h early with maternity benefit is expected, not an anomaly)
	shift_start = shift_end = None
	if shift_data.get('start_time') is not None and shift_data.get('end_time') is not None:
		shift_start = datetime.combine(attendance_date, (datetime.min + shift_data['start_time']).time())
		shift_end = datetime.combine(attendance_date, (datetime.min + shift_data['end_time']).time())

	is_sunday = attendance_date.weekday() == 6

	# 5. Check-in log anomalies (§9)
	#
	# ⚠ Dùng `raw_out_time` — giá trị TRƯỚC khi `discard_pre_shift_checkout()` bỏ đi.
	# `out_time` đã bị bỏ khi mọi log nằm trước giờ vào ca, nên nếu đọc nó thì ngày có
	# HAI log (quẹt đúp lúc vào) sẽ bị ghi nhầm là "Only one check-in record", và nhánh
	# "all logs before shift start" chính xác hơn thì không bao giờ chạy được.
	# Các mục khác trong hàm vẫn dùng `out_time` đã lọc — đúng, vì một lần quẹt trước ca
	# không phải giờ tan làm.
	effective_out = raw_out_time if raw_out_time is not None else out_time
	logs_outside_shift = False
	if in_time and not effective_out:
		notes.append("Only one check-in record")
	if in_time and effective_out and shift_start and shift_end and not is_sunday:
		if effective_out <= shift_start:
			notes.append("No check-OUT (all logs before shift start)")
			logs_outside_shift = True
		elif in_time >= shift_end:
			notes.append("No check-IN (all logs after shift end)")
			logs_outside_shift = True

	# 3. Sunday work — with & without OT Registration (+ meal allowance)
	if is_sunday and (in_time or out_time):
		if ot_entries:
			notes.append("Sunday work (OT registered)")
		else:
			notes.append("Sunday work (NO OT Registration)")

		# Meal allowance: worked > 4h and checkins span the shift's lunch break (§8)
		break_start_td = shift_data.get('custom_begin_break_time')
		break_end_td = shift_data.get('custom_end_break_time')
		if (flt(working_hours) > 4 and in_time and out_time
				and break_start_td and break_end_td and break_start_td != break_end_td):
			break_start_dt = datetime.combine(attendance_date, (datetime.min + break_start_td).time())
			break_end_dt = datetime.combine(attendance_date, (datetime.min + break_end_td).time())
			if in_time < break_start_dt and out_time > break_end_dt:
				notes.append("Sunday OT > 4h spanning lunch break - meal allowance")

	# 2. Early/late >= threshold (setting) without an OT Registration in the
	#    SAME zone (§9): pre-shift registration (end <= shift start) excuses
	#    early check-in; post-shift registration (end > shift end) excuses
	#    late check-out. Skip Sunday — covered by the Sunday note above.
	threshold = timedelta(minutes=cint(settings.note_early_late_threshold_minutes))
	if not is_sunday and not logs_outside_shift and shift_start and shift_end:
		shift_start_td = shift_data.get('start_time')
		shift_end_td = shift_data.get('end_time')
		pre_registered = any(
			e.get('end_time') is not None and e['end_time'] <= shift_start_td
			for e in ot_entries
		)
		post_registered = any(
			e.get('end_time') is not None and e['end_time'] > shift_end_td
			for e in ot_entries
		)
		if in_time and out_time and not pre_registered and (shift_start - in_time) >= threshold:
			early_min = int((shift_start - in_time).total_seconds() // 60)
			notes.append(f"Check-in {early_min} min before shift without OT Registration")
		if out_time and not post_registered and (out_time - shift_end) >= threshold:
			late_min = int((out_time - shift_end).total_seconds() // 60)
			notes.append(f"Check-out {late_min} min after shift without OT Registration")

	# 4. Female checkout within the configured window but no Employee Maternity
	#    record — only for shifts ending at the window end (Day 17:00); shifts
	#    that normally end inside the window (Canteen 16:00) are not flagged.
	#    Never on Sunday.
	if emp_data.get('gender') == 'Female' and out_time and not is_sunday and shift_end:
		out_t = out_time.time() if hasattr(out_time, 'time') else None
		window_from = get_time(settings.female_checkout_check_from)
		window_to = get_time(settings.female_checkout_check_to)
		if (out_t and window_from <= out_t < window_to
				and shift_end.time() == window_to):
			maternity_status, _ = check_maternity_status_cached(employee, attendance_date, ref_data)
			if not maternity_status:
				notes.append(
					f"Female checkout {window_from.strftime('%H:%M')}-{window_to.strftime('%H:%M')}"
					f" but no Employee Maternity info (HR to verify)"
				)

	return "; ".join(notes) if notes else None


# Attendance columns written back by _apply_attendance_updates, as
# (column, key in att_data, value used when the key is missing or None).
# The NOT NULL columns (working_hours, the flags, the OT durations) are why a
# None falls back to the default instead of being written through.
_ATTENDANCE_UPDATE_FIELDS = (
	("shift", "shift", None),
	("status", "status", "Present"),
	("leave_type", "leave_type", None),
	("leave_application", "leave_application", None),
	("custom_leave_application_abbreviation", "custom_leave_application_abbreviation", None),
	("custom_leave_type_2", "custom_leave_type_2", None),
	("custom_leave_application_2", "custom_leave_application_2", None),
	("half_day_status", "half_day_status", None),
	("modify_half_day_status", "modify_half_day_status", 0),
	("in_time", "in_time", None),
	("out_time", "out_time", None),
	("working_hours", "working_hours", 0),
	("late_entry", "late_entry", 0),
	("early_exit", "early_exit", 0),
	("custom_hour_reduction", "custom_hour_reduction", 0),
	("actual_overtime_duration", "actual_overtime_duration", 0),
	("custom_approved_overtime_duration", "custom_approved_overtime_duration", 0),
	("custom_final_overtime_duration", "custom_final_overtime_duration", 0),
	("overtime_type", "overtime_type", None),
	("standard_working_hours", "standard_working_hours", 0),
	("custom_actual_working_hours", "custom_actual_working_hours", 0),
	("custom_note", "custom_note", None),
)


def _run_temp_table_ddl(query: str) -> None:
	"""
	Run TEMPORARY table DDL straight on the cursor.

	frappe.db.sql() refuses CREATE/DROP once the transaction has pending writes
	("This statement can cause implicit commit"), but MariaDB exempts TEMPORARY
	tables from implicit commits, so that guard is a false positive here. The
	bulk INSERTs already go through frappe.db._cursor for the same reason.
	"""
	frappe.db._cursor.execute(query)


def _update_attendance_rows(rows: List[Dict]) -> None:
	"""
	Apply one batch of attendance updates with a single JOIN UPDATE.

	Rows are staged in a TEMPORARY table created with LIKE `tabAttendance`, which
	keeps the staging column types in sync with the real table for free (empty
	copy, so it is cheap). `tabAttendance` has no unique key beyond the primary
	key on `name`, so staging a subset of columns cannot collide.
	"""
	values = []
	for row in rows:
		record = [row['attendance_name']]
		for _column, key, default in _ATTENDANCE_UPDATE_FIELDS:
			value = row.get(key, default)
			record.append(default if value is None else value)
		values.append(tuple(record))

	columns = ", ".join(f"`{column}`" for column, _key, _default in _ATTENDANCE_UPDATE_FIELDS)
	placeholders = ", ".join(["%s"] * (len(_ATTENDANCE_UPDATE_FIELDS) + 1))
	assignments = ",\n\t\t\t\t".join(
		f"a.`{column}` = t.`{column}`" for column, _key, _default in _ATTENDANCE_UPDATE_FIELDS
	)

	_run_temp_table_ddl("DROP TEMPORARY TABLE IF EXISTS `__attendance_update`")
	_run_temp_table_ddl("CREATE TEMPORARY TABLE `__attendance_update` LIKE `tabAttendance`")
	try:
		frappe.db._cursor.executemany(
			f"INSERT INTO `__attendance_update` (`name`, {columns}) VALUES ({placeholders})",
			values
		)

		frappe.db.sql(f"""
			UPDATE `tabAttendance` a
			JOIN `__attendance_update` t ON t.`name` = a.`name`
			SET a.docstatus = 1,
				{assignments},
				a.modified = NOW(),
				a.modified_by = %s
		""", (frappe.session.user,))
	finally:
		_run_temp_table_ddl("DROP TEMPORARY TABLE IF EXISTS `__attendance_update`")


def _apply_attendance_update_batch(rows: List[Dict]) -> List[Dict]:
	"""
	Apply one batch and return the rows that made it in.

	A batch that fails as a whole is retried row by row, so a single bad record
	only costs itself — the resilience the old per-record loop provided.
	"""
	try:
		_update_attendance_rows(rows)
		return rows
	except Exception as e:
		if len(rows) == 1:
			print(f"         ⚠️  Failed to update {rows[0].get('attendance_name', 'unknown')}: {str(e)}")
			return []

		print(f"      ⚠️  Batch of {len(rows)} failed ({str(e)}) — retrying row by row")
		applied = []
		for row in rows:
			applied.extend(_apply_attendance_update_batch([row]))
		return applied


def _apply_checkin_links(link_pairs: List[Tuple[str, str]], unlink_names: List[str]) -> None:
	"""
	Point checkins at their attendance record, and clear the link on records that
	no longer have any — batched instead of one query per attendance record.
	"""
	if link_pairs:
		_run_temp_table_ddl("DROP TEMPORARY TABLE IF EXISTS `__checkin_link`")
		_run_temp_table_ddl("""
			CREATE TEMPORARY TABLE `__checkin_link` (
				`name` varchar(140) NOT NULL,
				`attendance` varchar(140) NOT NULL,
				PRIMARY KEY (`name`)
			)
		""")
		try:
			for batch in create_batch(link_pairs, CHECKIN_UPDATE_BATCH_SIZE):
				# INSERT IGNORE: a checkin belongs to exactly one attendance, so a
				# repeated name would mean contradictory input — keep the first.
				frappe.db._cursor.executemany(
					"INSERT IGNORE INTO `__checkin_link` (`name`, `attendance`) VALUES (%s, %s)",
					batch
				)

			frappe.db.sql("""
				UPDATE `tabEmployee Checkin` c
				JOIN `__checkin_link` l ON l.`name` = c.`name`
				SET c.attendance = l.attendance
			""")
		finally:
			_run_temp_table_ddl("DROP TEMPORARY TABLE IF EXISTS `__checkin_link`")

	for batch in create_batch(unlink_names, CHECKIN_UPDATE_BATCH_SIZE):
		placeholders = ", ".join(["%s"] * len(batch))
		frappe.db.sql(
			f"UPDATE `tabEmployee Checkin` SET attendance = NULL WHERE attendance IN ({placeholders})",
			batch
		)


def _apply_attendance_updates(attendance_to_update: List[Dict]) -> None:
	"""
	Apply prepared attendance updates via direct SQL (bypass ORM for speed,
	avoids "Cannot edit cancelled document" issues). Links checkins when
	log_names is set, otherwise unlinks any previously linked checkins.

	Updates are applied in batches through a staging table rather than one
	UPDATE per record: a full-company month is tens of thousands of rows, and
	those per-row round trips are what pushed the request past the gunicorn
	timeout (120s) and got the worker killed mid-write.

	NOTE: All items are pre-filtered by _check_attendance_changes(), so every
	item here has actual changes. Commits once at the end.
	"""
	if not attendance_to_update:
		return

	start = time.time()
	updated = 0
	link_pairs = []    # (checkin name, attendance name) to link
	unlink_names = []  # attendance names whose checkins must be unlinked

	for batch in create_batch(attendance_to_update, BULK_INSERT_BATCH_SIZE):
		for att_data in _apply_attendance_update_batch(batch):
			updated += 1
			log_names = att_data.get('log_names')
			if log_names:
				att_name = att_data['attendance_name']
				link_pairs.extend((log_name, att_name) for log_name in log_names)
			else:
				# No checkins backing this record → unlink any previously linked ones
				unlink_names.append(att_data['attendance_name'])

	_apply_checkin_links(link_pairs, unlink_names)

	frappe.db.commit()
	print(f"      💾 Committed {updated} attendance updates to database in {time.time() - start:.2f}s")


# ============================================================================
# OPTIMIZED BULK OPERATIONS
# ============================================================================

def bulk_insert_attendance_records(attendance_list: List[Dict], ref_data: Dict) -> int:
	"""
	Bulk insert attendance records using frappe.db.bulk_insert.
	Much faster than individual insert() + submit() calls.

	Args:
		attendance_list: List of attendance dicts to insert
		ref_data: Reference data for validation

	Returns:
		int: Number of records inserted
	"""
	if not attendance_list:
		return 0

	print(f"   📝 Bulk inserting {len(attendance_list)} attendance records...")
	start = time.time()

	default_shift = get_attendance_settings().default_shift
	inserted = 0
	for batch in create_batch(attendance_list, BULK_INSERT_BATCH_SIZE):
		# Prepare values for bulk insert AND track attendance -> log_names mapping
		values = []
		attendance_to_logs_mapping = []  # Track (att_name, log_names) for linking

		# CRITICAL FIX: Double-check database for existing attendance before insert
		# This prevents race conditions when multiple processes run simultaneously
		batch_employees = list(set(att['employee'] for att in batch))
		batch_dates = list(set(str(att['attendance_date']) for att in batch))

		if batch_employees and batch_dates:
			existing_in_db = frappe.db.sql("""
				SELECT name, employee, attendance_date, shift
				FROM `tabAttendance`
				WHERE employee IN %(employees)s
				AND attendance_date IN %(dates)s
				AND docstatus < 2
			""", {'employees': batch_employees, 'dates': batch_dates}, as_dict=1)

			# Add to cache to prevent duplicate inserts (real name so a later
			# update path can actually target the record)
			for existing in existing_in_db:
				key = (existing['employee'], existing['attendance_date'])
				if key not in ref_data['existing_attendance']:
					ref_data['existing_attendance'][key] = {'name': existing['name'], 'shift': existing['shift']}

		for att in batch:
			# Skip if already exists (in cache OR just found in DB)
			key = (att['employee'], att['attendance_date'])
			if key in ref_data['existing_attendance']:
				continue

			# Generate name
			att_name = frappe.generate_hash(length=10)

			values.append((
				att_name,  # name
				att['employee'],  # employee
				att.get('employee_name'),  # employee_name
				str(att['attendance_date']),  # attendance_date (convert date to string)
				att.get('shift') or default_shift,  # shift
				att.get('status', 'Present'),  # status
				att.get('leave_type'),  # leave_type
				att.get('leave_application'),  # leave_application
				att.get('custom_leave_application_abbreviation'),  # custom_leave_application_abbreviation
				att.get('custom_leave_type_2'),  # custom_leave_type_2 (dual leave)
				att.get('custom_leave_application_2'),  # custom_leave_application_2 (dual leave)
				att.get('half_day_status'),  # half_day_status
				1 if att.get('modify_half_day_status', 0) else 0,  # modify_half_day_status
				att.get('company'),  # company
				att.get('department'),  # department
				att.get('custom_section'),  # custom_section
				att.get('custom_group'),  # custom_group
				att.get('working_hours', 0),  # working_hours
				# Giờ THỰC TẾ theo check in/out, do apply_leave_hour_cap() tính trước khi cap
				# `working_hours`. Thiếu cột này ở INSERT thì mọi bản ghi MỚI ra actual = 0 trong
				# khi nhánh UPDATE (_ATTENDANCE_UPDATE_FIELDS) vẫn ghi đúng — đo được 23.371/25.955
				# bản ghi tháng 8/2026 sai vì lý do này.
				att.get('custom_actual_working_hours', 0),  # custom_actual_working_hours
				str(att.get('in_time')) if att.get('in_time') else None,  # in_time
				str(att.get('out_time')) if att.get('out_time') else None,  # out_time
				1 if att.get('late_entry', 0) else 0,  # late_entry
				1 if att.get('early_exit', 0) else 0,  # early_exit
				1 if att.get('custom_hour_reduction', 0) else 0,  # custom_hour_reduction
				att.get('actual_overtime_duration', 0),  # actual_overtime_duration
				att.get('custom_approved_overtime_duration', 0),  # custom_approved_overtime_duration
				att.get('custom_final_overtime_duration', 0),  # custom_final_overtime_duration
				att.get('overtime_type'),  # overtime_type
				att.get('standard_working_hours', 0),  # standard_working_hours
				att.get('custom_note'),  # custom_note (anomaly note)
				1,  # docstatus (submitted)
				frappe.utils.now(),  # creation
				frappe.utils.now(),  # modified
				frappe.session.user,  # owner
				frappe.session.user  # modified_by
			))

			# CRITICAL: Track mapping for linking checkins to attendance (matches original logic!)
			log_names = att.get('log_names', [])
			if log_names:
				attendance_to_logs_mapping.append((att_name, log_names))

			# Add to cache to prevent duplicates in same run (with shift info for stats)
			ref_data['existing_attendance'][key] = {
				'name': att_name,
				'shift': att.get('shift') or default_shift
			}

		# Bulk insert using executemany
		if values:
			try:
				# Use cursor.executemany for true bulk insert
				sql = """
					INSERT INTO `tabAttendance`
					(name, employee, employee_name, attendance_date, shift, status, leave_type, leave_application,
					 custom_leave_application_abbreviation, custom_leave_type_2, custom_leave_application_2,
					 half_day_status, modify_half_day_status,
					 company, department, custom_section, custom_group, working_hours,
					 custom_actual_working_hours, in_time, out_time,
					 late_entry, early_exit, custom_hour_reduction, actual_overtime_duration,
					 custom_approved_overtime_duration, custom_final_overtime_duration,
					 overtime_type, standard_working_hours, custom_note, docstatus, creation, modified, owner, modified_by)
					VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
				"""

				# Get cursor and use executemany
				cursor = frappe.db._cursor
				cursor.executemany(sql, values)
				inserted += len(values)

				frappe.db.commit()

				# CRITICAL: Link checkins to attendance records (matches original logic!)
				# This updates the 'attendance' field in Employee Checkin records
				if attendance_to_logs_mapping:
					from hrms.hr.doctype.employee_checkin.employee_checkin import update_attendance_in_checkins
					for att_name, log_names in attendance_to_logs_mapping:
						try:
							update_attendance_in_checkins(log_names, att_name)
						except Exception as link_error:
							frappe.log_error(
								message=f"Error linking checkins to attendance {att_name}: {str(link_error)}",
								title="Checkin Linking Error"
							)

			except Exception as e:
				frappe.log_error(
					message=f"Bulk insert error: {str(e)}\nSample value: {values[0] if values else 'N/A'}",
					title="Bulk Attendance Insert Error"
				)
				print(f"   ❌ Bulk insert failed: {str(e)}")

	elapsed = time.time() - start
	print(f"   ✓ Inserted {inserted} records in {elapsed:.2f}s ({inserted/elapsed:.0f} rec/s)")

	return inserted


# ============================================================================
# OPTIMIZED CORE PROCESSING LOGIC
# ============================================================================

def _core_process_attendance_logic_optimized(
	employees: List[str],
	days: List[date],
	from_date: str,
	to_date: str,
	fore_get_logs: bool = None
) -> Dict:
	"""
	OPTIMIZED core attendance processing logic using hybrid approach.

	Key Optimizations:
	1. Preload all reference data once (employees, shifts, holidays, etc.)
	2. Use in-memory lookups instead of DB queries in loops
	3. Bulk insert/update operations
	4. Larger batch sizes
	5. Strategic caching

	Args:
		employees: List of employee IDs
		days: List of dates to process
		from_date: Start date string
		to_date: End date string
		fore_get_logs: Force full day processing (like UI or hook 8h/23h)
						None = auto-detect, True = full day, False = incremental

	Expected Performance:
	- Time: ~30s (vs ~120s)
	- Queries: ~500 (vs ~150,000)
	- Throughput: ~800 rec/s (vs ~200 rec/s)

	Returns:
		dict: Processing statistics
	"""
	prefix = get_attendance_settings().employee_id_prefix
	print(f"\n{'='*80}")
	print(f"🚀 OPTIMIZED ATTENDANCE PROCESSING")
	print(f"{'='*80}")
	overall_start = time.time()

	# Ensure to_date is a date object (not string)
	if isinstance(to_date, str):
		to_date = frappe.utils.getdate(to_date)

	# Khoảng ngày NGƯỜI DÙNG CHỌN, giữ lại trước khi kẹp. Việc TÍNH công phải kẹp về hôm
	# nay (không tính trước tương lai), nhưng việc DỌN thì phải bám đúng khoảng đã chọn —
	# nếu không, phần tương lai của khoảng HR chọn không bao giờ với tới được.
	selected_to_date = to_date

	# if to_date > today(): to_date
	if to_date > date.today():
		to_date = date.today()

	# Auto-detect fore_get_logs if not specified
	# Similar logic to custom_get_employee_checkins
	if fore_get_logs is None:
		# Check if this is a web request (UI) or background job at specific hours (8h or 23h)
		current_datetime = frappe.flags.current_datetime or frappe.utils.now_datetime()
		current_hour = current_datetime.hour
		is_web_request = hasattr(frappe.local, 'request') and frappe.local.request
		is_special_hour = current_hour in get_force_update_hours()  # from setting, default 8AM/11PM

		fore_get_logs = is_web_request or is_special_hour

		if fore_get_logs:
			print(f"   🔍 Mode: FULL DAY (fore_get_logs=True)")
			if is_web_request:
				print(f"      Reason: Web request (UI)")
			else:
				print(f"      Reason: Special hour ({current_hour}:00)")
		else:
			print(f"   🔍 Mode: INCREMENTAL (fore_get_logs=False)")
			print(f"      Reason: Background job at hour {current_hour}")

	stats = {
		"shifts_processed": 0,
		"per_shift": {},
		"total_employees": len(employees) if employees else 0,
		"total_days": len(days) if days else 0,
		"errors": 0
	}

	# Convert dates
	from_date_str = str(from_date) if not isinstance(from_date, str) else from_date
	to_date_str = str(to_date) if not isinstance(to_date, str) else to_date

	# Get employee list if not provided
	if not employees:
		employees = frappe.db.sql("""
			SELECT name
			FROM `tabEmployee` e
			WHERE (date_of_joining IS NULL OR date_of_joining <= %(to_date)s)
			  AND (
				  status = 'Active'
				  OR (status = 'Left' AND (relieving_date IS NULL OR relieving_date >= %(from_date)s))
				  -- Left before the range but still punching: relieving_date may
				  -- simply be wrong. Days WITH checkins must still be calculated
				  -- (STEP 3 creates them, STEP 4b tags them); days without stay
				  -- untouched, so this cannot manufacture Absent records.
				  OR (status = 'Left' AND EXISTS (
						SELECT 1 FROM `tabEmployee Checkin` c
						WHERE c.employee = e.name
						  AND c.time >= %(from_date)s
						  AND c.time < DATE_ADD(%(to_date)s, INTERVAL 1 DAY)
				  ))
			  )
			  AND employee LIKE %(prefix)s
			ORDER BY name
		""", {"from_date": from_date, "to_date": to_date, "prefix": f"{prefix}%"}, pluck=True)
		stats["total_employees"] = len(employees)

	# Enforce employee_id_prefix as a hard, universal gate — not just the
	# default when no employee list is given. Callers that pass an explicit
	# list (e.g. the "All Active Employees" bulk-update UI button, which
	# enumerates ALL active employees with no prefix awareness) would
	# otherwise silently bypass the setting and create attendance for
	# out-of-scope employees (e.g. test records outside the TIQN range).
	if prefix and employees:
		before_count = len(employees)
		employees = [e for e in employees if e.startswith(prefix)]
		stats["total_employees"] = len(employees)
		if len(employees) < before_count:
			print(f"   ⛔ Excluded {before_count - len(employees)} employees not matching prefix '{prefix}'")
		if not employees:
			print(f"   ⛔ No employees match prefix '{prefix}' — nothing to do")
			return stats

	# Exclude configured employee IDs (setting: exclude_employee_ids)
	excluded_ids = get_excluded_employee_ids()
	if excluded_ids and employees:
		before_count = len(employees)
		employees = [e for e in employees if e not in excluded_ids]
		stats["total_employees"] = len(employees)
		if len(employees) < before_count:
			print(f"   ⛔ Excluded {before_count - len(employees)} employees (exclude_employee_ids setting)")
		if not employees:
			# CRITICAL: empty list would fall through to the ["is", "set"] /
			# no-employee-filter fallbacks below and process EVERYONE
			print(f"   ⛔ All requested employees are excluded — nothing to do")
			return stats

	print(f"   Processing {stats['total_employees']} employees × {stats['total_days']} days")
	
	# ========================================================================
	# STEP 1: PRELOAD ALL REFERENCE DATA
	# ========================================================================
	ref_data = preload_reference_data(employees, from_date_str, to_date_str)

	# Count records before processing (exclude cancelled docstatus=2)
	count_before = _count_attendance_by_shift(list(ref_data['shifts']), from_date, to_date)

	# ========================================================================
	# STEP 2: FIX NULL SHIFTS IN CHECKINS (Bulk Operation)
	# ========================================================================
	# Update all checkins with null shift, offshift=1, or null log_type
	from customize_erpnext.overrides.employee_checkin.employee_checkin import bulk_update_employee_checkin
	# Pass employee filter when processing specific employees (e.g. hook for 1 employee)
	# This avoids scanning all employees' checkins when only 1 is needed
	# Chế độ incremental (mỗi giờ): STEP 3 chỉ đọc checkin chưa link Attendance,
	# nên chỉ cần làm mới các ngày còn checkin chưa link
	bulk_update_employee_checkin(
		from_date_str, to_date_str,
		employees=employees if employees else None,
		only_unlinked_days=not fore_get_logs,
	)

	# ========================================================================
	# STEP 2b: CANCEL EXISTING ATTENDANCE FOR MATERNITY LEAVE EMPLOYEES
	# Only runs in fore_get_logs mode (Bulk Update UI).
	# Employee Maternity is the source of truth — no attendance should exist
	# for employees in the "Maternity Leave" phase.
	#
	# 🔴 XOÁ VÔ ĐIỀU KIỆN, KỂ CẢ NGÀY CÓ CHECK-IN — CỐ Ý, ĐỪNG "SỬA CHO NHẤT QUÁN".
	# Nhánh nghỉ việc ở STEP 4b làm ngược lại (giữ bản ghi có check-in, gắn cảnh báo),
	# nhìn qua tưởng hai chỗ bất nhất. Không phải: đây là chính sách hai đầu, khớp với
	# STEP 3 ("no attendance created, even with checkins"). Hồ sơ Employee Maternity là
	# nguồn sự thật, quẹt thẻ trong kỳ nghỉ thai sản KHÔNG tự động thành công.
	#
	# Sửa nửa vời (giữ ở đây mà STEP 3 vẫn bỏ qua) còn tệ hơn: bản ghi cũ nằm lại mà
	# không bao giờ được tính lại. Sửa cả hai đầu = ĐỔI CHÍNH SÁCH LƯƠNG — chốt
	# 04/09/2026: KHÔNG đổi.
	#
	# Ca "HR ghi sai ngày, nhân viên đi làm thật" (đo 04/09/2026: 4 người / 66 lần quẹt)
	# được phát hiện bằng nhãn [Thai sản + Att] trên sheet Important Note, xem
	# `standard_export.load_maternity_checkin_conflicts()`. HR sửa `maternity_to_date`
	# rồi chạy lại Bulk Update là công dựng lại — check-in không bao giờ bị xoá, đoạn
	# dưới chỉ gỡ link `Employee Checkin.attendance` rồi xoá Attendance.
	# ========================================================================
	if fore_get_logs:
		maternity_to_cancel = []
		maternity_cancel_keys = []
		for (emp, att_date), old_att in ref_data['existing_attendance'].items():
			maternity_status, _ = check_maternity_status_cached(emp, att_date, ref_data)
			if maternity_status == "Maternity Leave":
				maternity_to_cancel.append(old_att['name'])
				maternity_cancel_keys.append((emp, att_date))
		if maternity_to_cancel:
			for key in maternity_cancel_keys:
				del ref_data['existing_attendance'][key]
			placeholders = ', '.join(['%s'] * len(maternity_to_cancel))
			# Unlink checkins first, then delete attendance records
			frappe.db.sql(
				f"UPDATE `tabEmployee Checkin` SET attendance = NULL"
				f" WHERE attendance IN ({placeholders})",
				tuple(maternity_to_cancel)
			)
			frappe.db.sql(
				f"DELETE FROM `tabAttendance` WHERE name IN ({placeholders})",
				tuple(maternity_to_cancel)
			)
			frappe.db.commit()
			print(f"   🗑️ Deleted {len(maternity_to_cancel)} attendance records for Maternity Leave employees")

	# ========================================================================
	# STEP 3: PROCESS AUTO-ENABLED SHIFTS (Optimized with Preloaded Data)
	# ========================================================================
	print(f"\n{'='*80}")
	print(f"📊 PROCESSING AUTO-ENABLED SHIFTS")
	print(f"{'='*80}")

	# GLOBAL across all shift iterations: every (employee, date) that had checkins
	# processed in STEP 3 (updated OR inserted, by ANY shift). Used by the ABSENCE
	# PASS below so a shift processed later can never overwrite a record another
	# shift already updated (stored attendance shift can be stale after a
	# Shift Assignment change).
	processed_keys = set()

	for shift_name, shift_data in ref_data['shifts'].items():
		try:
			print(f"\n   Processing shift: {shift_name}")
			shift_start = time.time()

			# Get all checkins for this shift (single query)
			# Note: shift_actual_end can be None for some checkins, so we filter those separately
			# CRITICAL: Match custom_get_employee_checkins logic:
			# - fore_get_logs=True (UI/special hour): NO attendance filter (get all checkins)
			# - fore_get_logs=False (normal hook): Filter attendance="not set" (only unlinked checkins)
			#
			# CRITICAL FIX: Use from_date parameter instead of shift_data.process_attendance_after
			# When called from hook (single employee, single date), we should only process that date
			# Using process_attendance_after would process ALL dates from that config date
			checkin_filters = {
				"skip_auto_attendance": 0,
				"time": ["between", [f"{from_date_str} 00:00:00", f"{to_date_str} 23:59:59"]],
				"shift": shift_name,
				"offshift": 0,
				"shift_start": ["is", "set"],  # exclude checkins with no shift_start (ungroupable)
				"employee": ["in", employees] if employees else ["is", "set"]
			}

			# Add attendance filter for incremental mode only
			if not fore_get_logs:
				checkin_filters["attendance"] = ("is", "not set")

			# For fore_get_logs mode, push shift_actual_end filter to SQL to reduce Python-side filtering
			# NOTE: this REQUIRES shift_actual_end set and before end of to_date —
			# checkins with NULL shift_actual_end or overnight shifts ending after
			# midnight of to_date are excluded (site only uses day shifts)
			if fore_get_logs:
				# `datetime` is already imported at module level (line 20). A local
				# `from datetime import datetime` here previously shadowed it for
				# the WHOLE function (Python scoping — any assignment anywhere in a
				# function makes the name local throughout), so when fore_get_logs
				# was False this branch never ran and the Sunday-OT block further
				# down (datetime.combine, ~line 1571) raised UnboundLocalError.
				to_date_obj = frappe.utils.getdate(to_date)
				end_of_to_date = datetime.combine(to_date_obj, datetime.max.time()).replace(microsecond=999999)
				checkin_filters["shift_actual_end"] = ["<", end_of_to_date]

			checkins = frappe.get_all(
				"Employee Checkin",
				filters=checkin_filters,
				fields=[
					"name", "employee", "time", "shift", "shift_start",
					"shift_end", "shift_actual_start", "shift_actual_end"
				],
				order_by="employee, time"
			)

			# Incremental mode: filter by last_sync (cannot push OR condition to frappe.get_all filters)
			if not fore_get_logs and shift_data.last_sync_of_checkin:
				checkins = [
					c for c in checkins
					if c.shift_actual_end is None or c.shift_actual_end < shift_data.last_sync_of_checkin
				]

			print(f"      Found {len(checkins)} checkins")

			if not checkins:
				# No checkins for this shift in the range. Existing attendance that
				# lost its checkins is handled ONCE for all shifts after this loop
				# (STEP 3b ABSENCE PASS) — nothing shift-specific to do here.
				stats["per_shift"][shift_name] = {
					"before": count_before.get(shift_name, 0),
					"after": count_before.get(shift_name, 0),
					"new_or_updated": 0
				}
				continue

			# Group checkins by (employee, shift_start) - same as original
			attendance_to_create = []
			group_key = lambda x: (x["employee"], x["shift_start"])

			for key, group in groupby(sorted(checkins, key=group_key), key=group_key):
				single_shift_logs = list(group)
				attendance_date = key[1].date() if hasattr(key[1], 'date') else getdate(key[1])
				employee = key[0]

				# Employee HAS check-ins → do NOT apply the holiday/Sunday rules here;
				# those belong to the "no check-in" paths (STEP 4 & the absence pass).
				#
				# relieving_date is deliberately NOT a gate on this path: a punch
				# after it means either the person really worked or the relieving
				# date is wrong, and both are cases where the day must be counted.
				# STEP 4b keeps such records and tags them with custom_note; it only
				# deletes post-relieving attendance that has NO checkins behind it.
				emp_data = ref_data['employees'].get(employee)
				if not emp_data:
					continue
				if emp_data.date_of_joining and emp_data.date_of_joining > attendance_date:
					continue

				# Check maternity status using cached data (MUST match original logic!)
				maternity_status, custom_hour_reduction = check_maternity_status_cached(employee, attendance_date, ref_data)

				# Skip: employee on maternity leave — no attendance created, even with checkins.
				# Đầu kia của chính sách ở STEP 2b (xoá bản ghi cũ). Quẹt thẻ trong kỳ nghỉ
				# thai sản được BÁO chứ không được tính công: nhãn [Thai sản + Att] trên sheet
				# Important Note. Chốt 04/09/2026, đừng nới ra mà không đổi cả STEP 2b.
				if maternity_status == "Maternity Leave":
					continue

				# Get checkin names for linking to attendance (CRITICAL - matches original logic!)
				log_names = [log.name for log in single_shift_logs]

				# Get shift details for overtime calculation
				shift_data = ref_data['shifts'].get(shift_name, {})

				# Get unique log times
				log_times = sorted(list({log.time for log in single_shift_logs}))
				in_time = log_times[0] if log_times else None
				out_time = log_times[-1] if len(log_times) > 1 else None
				# Quẹt đúp ở cửa lúc vào sinh ra out_time giả nằm trước giờ vào ca.
				# Giữ giá trị gốc cho `build_attendance_note()` — nó cần biết thực sự có
				# mấy log để không ghi nhầm "Only one check-in record".
				raw_out_time = out_time
				out_time = discard_pre_shift_checkout(
					in_time, out_time, attendance_date, shift_data
				)

				# Preloaded OT entries for this (employee, date) — used by the Sunday
				# override, custom_calculate_working_hours_overtime (in-memory OT
				# lookups) and the approved-only fallback for 1-log days
				ot_entries = ref_data.get('overtime_registrations', {}).get((employee, attendance_date), [])

				# Sunday: all worked hours are moved to OT and working_hours is reset
				# to 0 (LEGACY_APP_TIMESHEET_ALGORITHM.md §8) — keep the pre-reset value here so
				# attendance status is still determined from the real worked hours
				hours_for_status = None

				# Calculate working hours and overtime (FULL LOGIC from original)
				if in_time and out_time:
					from customize_erpnext.overrides.employee_checkin.employee_checkin import custom_calculate_working_hours_overtime

					# Get shift type details for calculation
					shift_type_details = frappe._dict({
						'start_time': shift_data.get('start_time'),
						'end_time': shift_data.get('end_time'),
						'custom_begin_break_time': shift_data.get('custom_begin_break_time'),
						'custom_end_break_time': shift_data.get('custom_end_break_time'),
						'custom_standard_working_hours': shift_data.get('custom_standard_working_hours'),
						'overtime_type': shift_data.get('overtime_type'),
						'custom_overtime_minutes_threshold': shift_data.get('custom_overtime_minutes_threshold'),
						'enable_late_entry_marking': shift_data.get('enable_late_entry_marking'),
						'late_entry_grace_period': shift_data.get('late_entry_grace_period'),
						'enable_early_exit_marking': shift_data.get('enable_early_exit_marking'),
						'early_exit_grace_period': shift_data.get('early_exit_grace_period')
					})

					# ============================================================
					# SUNDAY ATTENDANCE LOGIC (Chủ Nhật)
					# ============================================================
					# Thuật toán 2 giai đoạn:
					#
					# GIAI ĐOẠN 1 (TRƯỚC tính toán):
					#   Nếu CN + có OT Registration → thay shift start/end
					#   bằng OT begin_time/end_time (min/max nếu nhiều entries).
					#   Ví dụ: OT 07:00-17:00 → shift = 07:00-17:00
					#   → Hàm custom_calculate_working_hours_overtime sẽ tính
					#     morning + afternoon theo shift mới (trừ giờ nghỉ trưa)
					#   → VD: morning 07:00-11:30 = 4.5h + afternoon 12:30-17:00 = 4.5h = 9h
					#
					# GIAI ĐOẠN 2 (SAU tính toán):
					#   Trường hợp B (có OT): Override in/out và overtime
					#     - in_time/out_time = OT begin/end (thời gian đăng ký)
					#     - actual_overtime = working_hours (toàn bộ CN là OT)
					#     - approved_overtime = OT span - giờ nghỉ trưa
					#     - final_overtime = min(actual, approved)
					#   Trường hợp A (không có OT): OT = 0
					#   Cả 2 trường hợp: late_entry = False, early_exit = False
					# ============================================================

					# --- GIAI ĐOẠN 1: Override shift boundaries nếu CN + có OT ---
					is_sunday = attendance_date.weekday() == 6
					sunday_ot_entries = None
					if is_sunday:
						sunday_ot_entries = ot_entries
						if sunday_ot_entries:
							# Lấy khoảng thời gian OT: min(begin) → max(end)
							sunday_start = min(entry['begin_time'] for entry in sunday_ot_entries)
							sunday_end = max(entry['end_time'] for entry in sunday_ot_entries)
							# Thay shift start/end = OT begin/end
							shift_type_details.start_time = sunday_start
							shift_type_details.end_time = sunday_end

					# CRITICAL: Maternity benefit reduces shift end_time by hour_reduction_hours
					# (setting; MUST match custom_create_or_update_attendance logic!)
					if custom_hour_reduction:
						shift_type_details.end_time = shift_type_details.end_time - timedelta(
							hours=flt(get_attendance_settings().hour_reduction_hours)
						)

					# Gọi hàm tính working_hours theo logic cũ (morning + afternoon - break)
					working_hours, late_entry, early_exit, actual_overtime, approved_overtime, final_overtime, overtime_type = custom_calculate_working_hours_overtime(
						employee,
						attendance_date,
						in_time,
						out_time,
						shift_type_details,
						custom_hour_reduction,
						ot_entries=ot_entries
					)

					# --- GIAI ĐOẠN 2: Override overtime và in/out nếu Chủ Nhật ---
					if is_sunday:
						if sunday_ot_entries:
							# Trường hợp B: Chủ Nhật CÓ OT Registration

							# Override in_time/out_time = thời gian đăng ký OT
							# timedelta trick: datetime.min + timedelta -> .time() để convert timedelta -> time object
							in_time = datetime.combine(attendance_date, (datetime.min + sunday_start).time())
							out_time = datetime.combine(attendance_date, (datetime.min + sunday_end).time())

							# Tính approved_overtime = tổng OT span - giờ nghỉ trưa (nếu trùng)
							total_span_hours = (sunday_end - sunday_start).total_seconds() / 3600
							break_start_td = shift_data.get('custom_begin_break_time')
							break_end_td = shift_data.get('custom_end_break_time')
							lunch_deduction = 0

							if break_start_td and break_end_td and break_start_td != break_end_td:
								# Kiểm tra OT span có trùng giờ nghỉ trưa không
								if sunday_start < break_end_td and sunday_end > break_start_td:
									overlap_start = max(sunday_start, break_start_td)
									overlap_end = min(sunday_end, break_end_td)
									if overlap_end > overlap_start:
										lunch_deduction = (overlap_end - overlap_start).total_seconds() / 3600

							# Toàn bộ giờ làm việc CN = actual overtime
							actual_overtime = working_hours
							# OT approved = tổng span trừ nghỉ trưa
							approved_overtime = total_span_hours - lunch_deduction
							final_overtime = min(approved_overtime, actual_overtime)
							overtime_type = shift_data.get('overtime_type')
						else:
							# Trường hợp A: Chủ Nhật KHÔNG CÓ OT Registration
							# actual vẫn = giờ làm (hiển thị), approved/final = 0 (§8)
							actual_overtime = working_hours
							approved_overtime = 0
							final_overtime = 0
							overtime_type = None

						# Sunday: hours are OT, not công (§8) — status still uses the
						# real worked hours via hours_for_status
						hours_for_status = working_hours
						working_hours = 0

						# Chủ Nhật: không check late_entry / early_exit
						late_entry = False
						early_exit = False

				else:
					# Only 1 log or no logs - set defaults
					working_hours = 0
					# `late_entry` chỉ cần in_time — đừng để chung với các giá trị cần cả
					# cặp in/out. `early_exit` thì đúng là cần out_time nên vẫn False.
					late_entry = is_late_entry(in_time, attendance_date, shift_data)
					early_exit = False
					actual_overtime = 0
					approved_overtime = 0
					final_overtime = 0
					overtime_type = None

					# §7.9: with 0/1 checkin, approved OT from registrations is still
					# shown (actual/final stay 0 — no real hours to clamp against)
					if ot_entries:
						from customize_erpnext.overrides.employee_checkin.employee_checkin import calculate_overtime_segments
						seg_shift = frappe._dict(shift_data)
						# Maternity: registrations start at the reduced shift end —
						# zone classification needs the adjusted end_time
						if custom_hour_reduction and seg_shift.get('end_time') is not None:
							seg_shift.end_time = seg_shift.end_time - timedelta(
								hours=flt(get_attendance_settings().hour_reduction_hours)
							)
						approved_overtime = calculate_overtime_segments(
							employee, attendance_date, in_time, None,
							seg_shift, ot_entries=ot_entries
						).approved

				# CRITICAL: Determine correct shift from Shift Assignment (priority 1) or default shift (priority 2)
				# Do NOT use shift from checkin, as it may be outdated or incorrect
				correct_shift = get_employee_shift_cached(employee, attendance_date, ref_data)
				if not correct_shift:
					correct_shift = shift_name  # Fallback to checkin shift if no assignment/default

				# CRITICAL: Determine attendance status based on working hours thresholds
				# This matches original HRMS logic in ShiftType.get_attendance()
				# Sunday: working_hours was reset to 0 (all hours moved to OT) —
				# status is determined from the pre-reset value (hours_for_status)
				status_hours = hours_for_status if hours_for_status is not None else working_hours
				attendance_status = resolve_attendance_status(
					status_hours, in_time, out_time, attendance_date, shift_data
				)

				# Anomaly note (Left w/ checkins, ±60min no OT theo zone, Sunday + meal
				# allowance, female checkout window, single-checkin/no-IN/no-OUT)
				custom_note = build_attendance_note(
					employee, attendance_date, in_time, out_time,
					ref_data['shifts'].get(shift_name, {}), emp_data, ref_data,
					working_hours=status_hours, raw_out_time=raw_out_time
				)

				# Prepare attendance record with FULL fields (matches original)
				att_data = {
					'employee': employee,
					'employee_name': emp_data.get('employee_name'),
					'attendance_date': attendance_date,
					'custom_note': custom_note,
					'shift': correct_shift,  # Use correct shift from Shift Assignment
					'status': attendance_status,  # Use calculated status based on thresholds
					# Half Day derived from the hour thresholds means the other half was
					# simply not worked and no leave covers it → "Absent", which is what
					# payroll counts (salary_slip.get_half_absent_days needs status
					# "Half Day" AND half_day_status "Absent"; NULL is read as a full paid
					# day). Same rule as HRMS attendance.py:199 "no leave record found".
					# A Half Day that comes from a Leave Application overrides this to
					# "Present" further below — see the leave blocks.
					'half_day_status': 'Absent' if attendance_status == 'Half Day' else None,
					'company': emp_data.get('company'),
					'department': emp_data.get('department'),
					'custom_section': emp_data.get('custom_section'),
					'custom_group': emp_data.get('custom_group'),
					# Decimal rounding per reference §12 — places from Attendance Calculation Setting
					'working_hours': round_working_hours(working_hours),
					'in_time': in_time,
					'out_time': out_time,
					'late_entry': late_entry,
					'early_exit': early_exit,
					'custom_hour_reduction': custom_hour_reduction,
					'actual_overtime_duration': round_ot_hours(actual_overtime),
					'custom_approved_overtime_duration': round_ot_hours(approved_overtime),
					'custom_final_overtime_duration': round_ot_hours(final_overtime),
					'overtime_type': overtime_type,
					'standard_working_hours': shift_data.get('custom_standard_working_hours', 0),
					'log_names': log_names  # CRITICAL: For linking checkins to attendance
				}

				attendance_to_create.append(att_data)

			# CRITICAL: When fore_get_logs=True, UPDATE existing attendance instead of cancel
			# This preserves document names, references, and audit trail (matches custom_create_or_update_attendance)
			# Separate into new records (insert) and existing records (update)
			attendance_to_insert = []
			attendance_to_update = []

			for att_data in attendance_to_create:
				key = (att_data['employee'], att_data['attendance_date'])
				processed_keys.add(key)  # Global: this (employee, date) has checkins

				if key in ref_data['existing_attendance']:
					if fore_get_logs:
						# Full day mode: UPDATE existing attendance with new data
						old_att = ref_data['existing_attendance'][key]
						att_data['attendance_name'] = old_att['name']  # Add name for update

						# Đơn nghỉ luôn được tra lại từ index preload (xem apply_leave_to_attendance):
						# KHÔNG kế thừa từ bản ghi cũ, để link của đơn đã cancel/xoá không sống sót.
						apply_leave_to_attendance(att_data, ref_data)

						# Chặn working_hours theo đơn nghỉ phép + ghi custom_note.
						# PHẢI đứng trước _check_attendance_changes: gọi sau thì bản ghi bị coi
						# là "không đổi" nên cap không bao giờ được ghi xuống DB.
						apply_leave_hour_cap(att_data)

						# CHECK IF DATA HAS CHANGED before adding to update list
						# (key already in processed_keys — added at top of loop)
						if _check_attendance_changes(old_att, att_data):
							attendance_to_update.append(att_data)
					# else: Incremental mode already filtered by attendance="not set", shouldn't reach here
				else:
					# Bản ghi mới — cùng một hàm với nhánh update ở trên, nên hai nhánh
					# không thể lệch nhau nữa.
					apply_leave_to_attendance(att_data, ref_data)

					apply_leave_hour_cap(att_data)
					attendance_to_insert.append(att_data)

			# NOTE: existing attendance WITHOUT checkins is handled once for ALL
			# shifts in STEP 3b (ABSENCE PASS) after this loop — see below.

			# Update existing attendance records (fore_get_logs=True only)
			# CRITICAL: Must RECALCULATE from ALL checkins (matches custom_create_or_update_attendance)
			if attendance_to_update:
				print(f"      🔄 Updating {len(attendance_to_update)} existing attendance records")
				_apply_attendance_updates(attendance_to_update)

			# Bulk insert new attendance records
			created = bulk_insert_attendance_records(attendance_to_insert, ref_data)

			stats["shifts_processed"] += 1
			shift_elapsed = time.time() - shift_start
			print(f"      ✓ Completed {shift_name} in {shift_elapsed:.2f}s ({created} records)")

		except Exception as e:
			stats["errors"] += 1
			frappe.log_error(message=str(e), title=f"Process Auto Attendance Error - {shift_name}")
			print(f"      ❌ Error processing {shift_name}: {str(e)}")

	# ========================================================================
	# STEP 3b: ABSENCE PASS (fore_get_logs only) — runs ONCE after all shifts
	# ========================================================================
	# Existing attendance whose (employee, date) had NO checkins processed in
	# STEP 3 by ANY shift is re-resolved: Leave → On Leave/Half Day, else Absent.
	# Running this AFTER the loop with the global processed_keys prevents a
	# shift processed later from overwriting a record another shift already
	# updated (the stored attendance shift can be stale after a Shift
	# Assignment change).
	if fore_get_logs:
		try:
			absence_updates = []
			stale_not_started = []   # (key, attendance name) — ca chưa tới giờ, phải xoá
			for (employee, att_date), old_att in ref_data['existing_attendance'].items():
				if (employee, att_date) in processed_keys:
					continue

				# Same scope as before the refactor: only records whose stored shift
				# is an auto-enabled shift (or blank → resolved to an auto-enabled one)
				stored_shift = old_att.get('shift') or ''
				if stored_shift and stored_shift not in ref_data['shifts']:
					continue

				# Employment status + holiday/Sunday rules for no-checkin days
				if not should_mark_attendance_cached(employee, att_date, stored_shift, ref_data):
					continue

				resolved = resolve_no_checkin_attendance(employee, att_date, ref_data)
				if resolved is None:
					# 🔴 `resolve_no_checkin_attendance` trả None vì HAI lý do khác nhau, phải
					# tách ra — bản cũ gộp làm một và bỏ sót hẳn lý do thứ hai:
					#
					# 1. Nghỉ thai sản  -> STEP 2b đã xoá bản ghi rồi, `continue` là đủ.
					# 2. Ca CHƯA TỚI GIỜ VÀO -> không ai dọn. Bản ghi cũ (sinh ra khi ca cũ
					#    đã qua giờ vào nên bị chấm Absent) nằm lại nguyên với ca CŨ.
					#
					# Ca gặp 05/09/2026: gán Shift 2 (vào 14:00) lúc 08:28 cho người sáng đó
					# đã có bản ghi Absent/Day tạo lúc 08:20 -> bulk calculate không đụng gì,
					# 11 người kẹt. Nghịch lý: sau 14:00 thì lại chạy đúng, vì `resolved`
					# có `shift` mới và `_check_attendance_changes` bắt được.
					#
					# Đúng theo thiết kế thì lúc này KHÔNG được phép có chấm công -> xoá.
					# Ca bắt đầu thì job kế tiếp tự tạo lại.
					maternity_status, _ = check_maternity_status_cached(employee, att_date, ref_data)
					if maternity_status == "Maternity Leave":
						continue
					stale_not_started.append(((employee, att_date), old_att['name']))
					continue

				if not stored_shift and resolved['shift'] not in ref_data['shifts']:
					# Blank-shift record resolving to a non-auto shift — out of scope
					continue

				absence_data = {
					'employee': employee,
					'attendance_date': att_date,
					'attendance_name': old_att['name'],
					'in_time': None,
					'out_time': None,
					'working_hours': 0,
					'late_entry': 0,
					'early_exit': 0,
					'actual_overtime_duration': 0,
					'custom_approved_overtime_duration': 0,
					'custom_final_overtime_duration': 0,
					'overtime_type': None,
					'log_names': [],
					**resolved,
				}
				if _check_attendance_changes(old_att, absence_data):
					absence_updates.append(absence_data)

			if absence_updates:
				print(f"\n   🔄 ABSENCE PASS: updating {len(absence_updates)} attendance records without checkins")
				_apply_attendance_updates(absence_updates)

			if stale_not_started:
				# Chỉ xoá bản ghi KHÔNG có check-in nào link. Nhánh này theo định nghĩa đã
				# loại hết ngày có log (`processed_keys`), nhưng vẫn kiểm lại ở DB — xoá
				# nhầm ngày có công thật là mất dữ liệu không lấy lại được.
				names = [n for _key, n in stale_not_started]
				placeholders = ', '.join(['%s'] * len(names))
				safe = frappe.db.sql(
					f"""SELECT a.name FROM `tabAttendance` a
					    WHERE a.name IN ({placeholders})
					      AND NOT EXISTS (SELECT 1 FROM `tabEmployee Checkin` c
					                      WHERE c.attendance = a.name)""",
					tuple(names), pluck=True)
				if safe:
					safe_set = set(safe)
					ph = ', '.join(['%s'] * len(safe))
					frappe.db.sql(f"DELETE FROM `tabAttendance` WHERE name IN ({ph})", tuple(safe))
					frappe.db.commit()
					for key, name in stale_not_started:
						if name in safe_set:
							ref_data['existing_attendance'].pop(key, None)
					print(f"   🗑️ ABSENCE PASS: deleted {len(safe)} stale records whose shift has not started yet")
		except Exception as e:
			stats["errors"] += 1
			frappe.log_error(message=str(e), title="Absence Pass Error (Optimized)")
			print(f"   ❌ Error in absence pass: {str(e)}")

	# ========================================================================
	# STEP 4: MARK ABSENT/MATERNITY (Optimized Batching)
	# ========================================================================
	print(f"\n{'='*80}")
	print(f"📋 MARKING ABSENT/MATERNITY LEAVE")
	print(f"{'='*80}")

	try:
		absent_to_create = []

		# Process in larger batches
		for batch in create_batch(employees, EMPLOYEE_CHUNK_SIZE_OPTIMIZED):
			for employee in batch:
				emp_data = ref_data['employees'].get(employee)
				if not emp_data:
					continue

				for day in days:
					# Skip if already has attendance
					key = (employee, day)
					if key in ref_data['existing_attendance']:
						continue

					# Check if employee was active on this date
					if emp_data.date_of_joining and emp_data.date_of_joining > day:
						continue

					if emp_data.status == "Left" and emp_data.relieving_date:
						if emp_data.relieving_date <= day:
							continue

					# Skip holidays and Sundays — no check-in means no attendance on these days.
					# Attendance on holidays/Sundays is only created when the employee has
					# actual check-ins (STEP 3). "Mark Auto Attendance on Holidays" does NOT
					# apply here — see the note in should_mark_attendance_cached().
					if is_holiday_cached(employee, day, ref_data) or day.weekday() == 6:
						continue

					# Shared no-checkin resolution: Maternity Leave → skip,
					# Leave Application → On Leave/Half Day, else Absent
					resolved = resolve_no_checkin_attendance(employee, day, ref_data)
					if resolved is None:
						continue

					absent_to_create.append({
						'employee': employee,
						'employee_name': emp_data.get('employee_name'),
						'attendance_date': day,
						'company': emp_data.get('company'),
						'department': emp_data.get('department'),
						'custom_section': emp_data.get('custom_section'),
						'custom_group': emp_data.get('custom_group'),
						'working_hours': 0,
						**resolved,
					})

		# Bulk insert absent records
		absent_created = bulk_insert_attendance_records(absent_to_create, ref_data)
		print(f"   ✓ Marked {absent_created} absent/maternity records")

	except Exception as e:
		stats["errors"] += 1
		frappe.log_error(message=str(e), title="Mark Absent Error (Optimized)")
		print(f"   ❌ Error marking absent: {str(e)}")

	# ========================================================================
	# STEP 4b: CLEANUP ATTENDANCE FOR LEFT EMPLOYEES
	# ========================================================================
	# Delete attendance records created after employee's relieving_date (if no checkins).
	# This handles race condition: hook runs before Data Import updates employee status.
	print(f"\n{'='*80}")
	print(f"🧹 CLEANUP ATTENDANCE FOR LEFT EMPLOYEES")
	print(f"{'='*80}")
	try:
		# Find attendance on or after relieving_date that have NO linked checkins.
		# relieving_date is the FIRST day the employee is no longer at work, not their last
		# working day — which is why the cut is `>= relieving_date` and why an Absent record
		# dated exactly on relieving_date is wrong and gets removed.
		invalid_attendance = frappe.db.sql("""
			SELECT a.name, a.employee, a.employee_name, a.attendance_date, e.relieving_date
			FROM `tabAttendance` a
			JOIN `tabEmployee` e ON a.employee = e.name
			WHERE e.status = 'Left'
			  AND e.relieving_date IS NOT NULL
			  AND a.attendance_date >= e.relieving_date
			  AND a.docstatus = 1
			  AND a.attendance_date BETWEEN %(from_date)s AND %(to_date)s
			  AND NOT EXISTS (
				SELECT 1 FROM `tabEmployee Checkin` ec
				WHERE ec.attendance = a.name
			  )
		""", {"from_date": from_date_str, "to_date": to_date_str}, as_dict=True)

		if invalid_attendance:
			att_names = [a.name for a in invalid_attendance]
			# Delete attendance records (no checkins linked, safe to remove)
			frappe.db.sql("""
				DELETE FROM `tabAttendance`
				WHERE name IN %(names)s
			""", {"names": att_names})
			print(f"   ✓ Deleted {len(att_names)} attendance records for left employees (no checkins)")
			for a in invalid_attendance:
				print(f"      - {a.employee} ({a.employee_name}): {a.attendance_date} (relieving: {a.relieving_date})")

		# Find attendance on or after relieving_date that HAVE linked checkins → tag with warning (keep)
		has_checkin_attendance = frappe.db.sql("""
			SELECT a.name, a.employee, a.employee_name, a.attendance_date, e.relieving_date
			FROM `tabAttendance` a
			JOIN `tabEmployee` e ON a.employee = e.name
			WHERE e.status = 'Left'
			  AND e.relieving_date IS NOT NULL
			  AND a.attendance_date >= e.relieving_date
			  AND a.docstatus = 1
			  AND a.attendance_date BETWEEN %(from_date)s AND %(to_date)s
			  AND EXISTS (
				SELECT 1 FROM `tabEmployee Checkin` ec
				WHERE ec.attendance = a.name
			  )
		""", {"from_date": from_date_str, "to_date": to_date_str}, as_dict=True)

		if has_checkin_attendance:
			print(f"   ⚠️ {len(has_checkin_attendance)} attendance records for left employees WITH checkins (tagging)")
			for a in has_checkin_attendance:
				# Safety net only: STEP 3 already writes this sentence through
				# build_attendance_note(). PREPEND rather than replace — overwriting
				# used to wipe the other anomalies on the same day ("Only one
				# check-in record", Sunday work, early/late without OT...).
				frappe.db.sql("""
					UPDATE `tabAttendance`
					SET custom_note = CASE
							WHEN custom_note IS NULL OR custom_note = '' THEN %(note)s
							ELSE CONCAT(%(note)s, '; ', custom_note)
						END,
						modified = NOW(),
						modified_by = %(user)s
					WHERE name = %(name)s
					  AND (custom_note IS NULL OR custom_note NOT LIKE 'Left employee%%')
				""", {
					"note": _left_employee_note(a.relieving_date),
					"user": frappe.session.user,
					"name": a.name
				})
				print(f"      - {a.employee} ({a.employee_name}): {a.attendance_date} (relieving: {a.relieving_date})")

		if not invalid_attendance and not has_checkin_attendance:
			print(f"   ✓ No cleanup needed")

		frappe.db.commit()
	except Exception as e:
		frappe.log_error(message=str(e), title="Cleanup Left Employee Attendance Error")
		print(f"   ❌ Error during cleanup: {str(e)}")

	# ========================================================================
	# STEP 4c: CLEANUP CANCELLED ATTENDANCE SUPERSEDED BY A VALID RECORD
	# ========================================================================
	# Huỷ một Leave Application làm HRMS huỷ theo MỌI Attendance mà đơn đó sinh ra
	# (`docstatus = 2`). Engine sau đó dựng lại đúng những ngày có check-in, nhưng trên
	# một bản ghi MỚI — `docstatus = 2` trong Frappe là trạng thái cuối, không hồi lại
	# được. Kết quả: bản đã huỷ nằm chung danh sách với bản hợp lệ của cùng ngày, HR mở
	# list thấy dòng gạch ngang "Cancelled" cho đúng ngày CÓ tính công và tưởng chưa
	# được tính lại.
	#
	# Ca gặp 05/09/2026: LA-2026-08-01686 (TIQN-2380, KL 26/08→14/09) bị huỷ lúc
	# 10:14:05, engine dựng lại 10:14:06 — ngày 04/09 vẫn đủ 8 giờ trên bản ghi mới,
	# nhưng bản cũ HR-ATT-2026-19860 vẫn nằm đó ở trạng thái Cancelled.
	#
	# Xoá bản đã huỷ trong HAI trường hợp:
	#
	#   (a) Đã có bản `docstatus = 1` cho cùng (nhân viên, ngày) — ngày đó đã được dựng
	#       lại đúng, bản huỷ chỉ còn là rác gây hiểu nhầm.
	#   (b) Ngày TƯƠNG LAI. Đơn nghỉ đã huỷ thì không còn lý do gì để tồn tại một dòng
	#       `On Leave` cho ngày chưa tới, và không thể có check-in để dựng lại bản mới.
	#
	# 🔴 Biên trên là `selected_to_date` — khoảng NGƯỜI DÙNG CHỌN, KHÔNG phải `to_date` đã
	# bị kẹp về hôm nay ở đầu hàm. Việc tính công phải kẹp (không tính trước tương lai),
	# nhưng việc dọn thì không: kẹp rồi thì phần tương lai của khoảng HR chọn không bao
	# giờ với tới được. Đo 05/09/2026: 7 bản ghi 07→14/09 của LA-2026-08-01686 kẹt đúng
	# vì lý do này. Vẫn KHÔNG vượt ra ngoài khoảng đã chọn — HR không hỏi thì không đụng.
	#
	# ⚠ An toàn với đơn nghỉ CÒN HIỆU LỰC: bước này chỉ đụng `docstatus = 2`. Attendance
	# tương lai sinh từ đơn đã submit mang `docstatus = 1` nên không bị chạm (đo cùng
	# ngày: 26 bản ghi 03→14/09 từ các đơn còn hiệu lực).
	#
	# Bản đã huỷ ở ngày QUÁ KHỨ mà không có bản thay thế thì giữ — đó là ngày engine cố ý
	# không tạo chấm công (lễ/CN/ngoài thời gian làm việc), bản huỷ là vết duy nhất còn lại.
	#
	# Đánh đổi đã chấp nhận: mất vết audit của lần huỷ đơn trên những bản bị xoá.
	if fore_get_logs and employees:
		print(f"\n{'='*80}")
		print(f"🧹 CLEANUP CANCELLED ATTENDANCE SUPERSEDED BY A VALID RECORD")
		print(f"{'='*80}")
		try:
			superseded = frappe.db.sql("""
				SELECT a.name
				FROM `tabAttendance` a
				WHERE a.docstatus = 2
				  AND a.employee IN %(employees)s
				  AND a.attendance_date BETWEEN %(from_date)s AND %(selected_to_date)s
				  AND (
					EXISTS (
					  SELECT 1 FROM `tabAttendance` b
					  WHERE b.employee = a.employee
						AND b.attendance_date = a.attendance_date
						AND b.docstatus = 1
					)
					OR a.attendance_date > %(today)s
				  )
			""", {
				"employees": tuple(employees),
				"from_date": from_date_str,
				"selected_to_date": selected_to_date,
				"today": date.today(),
			}, pluck=True)

			if superseded:
				placeholders = ', '.join(['%s'] * len(superseded))
				# Check-in lẽ ra đã trỏ sang bản mới rồi (đo 05/09: 0 cái còn trỏ vào bản
				# huỷ), nhưng gỡ trước cho chắc — xoá Attendance mà để link treo thì lần
				# chạy incremental sau coi checkin đó là "đã xử lý" và bỏ qua vĩnh viễn.
				frappe.db.sql(
					f"UPDATE `tabEmployee Checkin` SET attendance = NULL"
					f" WHERE attendance IN ({placeholders})",
					tuple(superseded))
				frappe.db.sql(
					f"DELETE FROM `tabAttendance` WHERE name IN ({placeholders})",
					tuple(superseded))
				frappe.db.commit()
				print(f"   ✓ Deleted {len(superseded)} cancelled records (superseded, or dated in the future)")
			else:
				print(f"   ✓ No cleanup needed")
		except Exception as e:
			stats["errors"] += 1
			frappe.log_error(message=str(e), title="Cleanup Superseded Cancelled Attendance Error")
			print(f"   ❌ Error during cleanup: {str(e)}")

	# ========================================================================
	# STEP 5: CALCULATE STATISTICS FROM DATABASE (Accurate count after processing)
	# ========================================================================
	print(f"\n{'='*80}")
	print(f"📊 CALCULATING FINAL STATISTICS (OPTIMIZED)")
	print(f"{'='*80}")

	# Query actual counts from database after processing (more accurate than cache)
	count_after = _count_attendance_by_shift(list(ref_data['shifts']), from_date, to_date)

	# Get employees with attendance from database
	# CRITICAL: Filter by employee list to get accurate count for the specific batch
	# Without this filter, it counts ALL employees with attendance in the date range,
	# causing incorrect counts when triggered by OT Registration hook (e.g., showing 37 instead of 2)
	att_filters = {
		"attendance_date": ["between", [from_date, to_date]],
		"docstatus": ["!=", 2]
	}
	if employees:
		att_filters["employee"] = ["in", employees]
	employees_with_attendance_set = set(frappe.get_all(
		"Attendance",
		filters=att_filters,
		pluck="employee",
		distinct=True
	))

	# Build per_shift statistics
	for shift_name in ref_data['shifts'].keys():
		before_count = count_before.get(shift_name, 0)
		after_count = count_after.get(shift_name, 0)
		stats["per_shift"][shift_name] = {
			"before": before_count,
			"after": after_count,
			"new_or_updated": after_count - before_count
		}

	# Add shifts that existed before but not in shifts list
	for shift_name in count_before:
		if shift_name not in stats["per_shift"]:
			stats["per_shift"][shift_name] = {
				"before": count_before[shift_name],
				"after": count_before[shift_name],
				"new_or_updated": 0
			}

	# ========================================================================
	# STEP 6: CALCULATE FINAL METRICS (From cached data)
	# ========================================================================
	processing_time = round(time.time() - overall_start, 2)

	total_new_or_updated = sum(s["new_or_updated"] for s in stats["per_shift"].values())
	total_after = sum(s["after"] for s in stats["per_shift"].values())

	# Use cached employee count instead of expensive DISTINCT query
	employees_with_attendance = len(employees_with_attendance_set)
	employees_processed = stats["total_employees"]
	employees_skipped = employees_processed - employees_with_attendance

	# -----------------------------------------------------------------------
	# Classify skipped employees by reason (for UI display)
	# -----------------------------------------------------------------------
	skipped_details = []
	if employees_skipped > 0:
		all_employees_set = set(employees)
		skipped_set = all_employees_set - employees_with_attendance_set
		maternity_tracking = ref_data.get('maternity_tracking', {})
		from_date_d = getdate(from_date)
		to_date_d = getdate(to_date)

		for emp_id in sorted(skipped_set):
			emp_data = ref_data['employees'].get(emp_id)
			emp_name = emp_data.employee_name if emp_data else emp_id

			# Reason 1: Maternity Leave phase overlaps date range
			is_maternity = False
			for period in maternity_tracking.get(emp_id, []):
				if period.get('type') == 'Maternity Leave':
					p_from = period.get('from_date')
					p_to = period.get('effective_to_date')
					if p_from and p_to and p_from <= to_date_d and p_to >= from_date_d:
						is_maternity = True
						break
			if is_maternity:
				skipped_details.append({"employee": emp_id, "employee_name": emp_name, "reason": "Maternity Leave"})
				continue

			# Reason 2: No shift assignment and no default shift
			has_shift = bool(ref_data.get('shift_assignments', {}).get(emp_id)) or \
			            bool(emp_data and emp_data.get('default_shift'))
			if not has_shift:
				skipped_details.append({"employee": emp_id, "employee_name": emp_name, "reason": "No shift assigned"})
				continue

			# Reason 3: Employee left / not yet joined for all days in range
			if emp_data:
				doj = emp_data.get('date_of_joining')
				rel = emp_data.get('relieving_date')
				if doj and getdate(doj) > to_date_d:
					skipped_details.append({"employee": emp_id, "employee_name": emp_name, "reason": "Not yet joined"})
					continue
				# <= not <: attendance is not marked ON the relieving date either
				# (should_mark_attendance_cached skips when relieving_date <=
				# attendance_date), so someone relieved exactly on from_date has no
				# attendance for the whole range — they belong here, not in the
				# "No checkins / Holiday" catch-all below.
				if rel and getdate(rel) <= from_date_d:
					skipped_details.append({"employee": emp_id, "employee_name": emp_name, "reason": "Already left"})
					continue

			# Reason 4: All days in range are holidays / weekends (no checkins)
			skipped_details.append({"employee": emp_id, "employee_name": emp_name, "reason": "No checkins / Holiday"})

	stats.update({
		"processing_time": processing_time,
		"actual_records": total_new_or_updated,
		"total_records_in_db": total_after,
		"employees_with_attendance": employees_with_attendance,
		"employees_skipped": employees_skipped,
		"skipped_details": skipped_details,
		"records_per_second": round(total_new_or_updated / processing_time, 2) if processing_time > 0 else 0
	})

	print(f"\n{'='*80}")
	print(f"✅ OPTIMIZED PROCESSING COMPLETE")
	print(f"{'='*80}")
	print(f"   📊 Records created/updated: {total_new_or_updated}")
	print(f"   👥 Employees processed: {employees_with_attendance}/{employees_processed}")
	print(f"   ⏱️  Total time: {processing_time}s")
	print(f"   🚀 Throughput: {stats['records_per_second']:.0f} records/sec")
	print(f"{'='*80}\n")

	return stats


# ============================================================================
# OPTIMIZED ENTRY POINT
# ============================================================================

def _count_attendance_by_shift(shift_names, from_date, to_date) -> Dict[str, int]:
	"""{shift: số Attendance chưa huỷ trong khoảng} — 1 query thay vì 1 query/ca."""
	if not shift_names:
		return {}
	rows = frappe.db.sql("""
		SELECT shift, COUNT(*) FROM `tabAttendance`
		WHERE shift IN %(shifts)s
			AND attendance_date BETWEEN %(from_date)s AND %(to_date)s
			AND docstatus != 2
		GROUP BY shift
	""", {"shifts": tuple(shift_names), "from_date": from_date, "to_date": to_date})
	counts = dict(rows)
	return {s: counts.get(s, 0) for s in shift_names}


def _record_bulk_throughput(estimated_records, run_time) -> None:
	"""Remember what this run actually achieved, for the next run's estimate."""
	if not estimated_records or not run_time or run_time <= 0:
		return
	try:
		history = frappe.cache.get_value(BULK_ATTENDANCE_THROUGHPUT_KEY) or []
		history.append(round(estimated_records / run_time, 1))
		frappe.cache.set_value(
			BULK_ATTENDANCE_THROUGHPUT_KEY, history[-BULK_ATTENDANCE_THROUGHPUT_SAMPLES:]
		)
	except Exception:
		# An estimate is never worth failing a completed run over
		pass


def _estimate_bulk_seconds(estimated_records) -> Tuple[int, int]:
	"""
	(fastest, slowest) seconds this run is likely to take, from measured history.

	Range comes from the best and worst of the recent samples, so it widens on its
	own when runs are inconsistent instead of pretending to a precision we lack.
	Excludes queue wait — that depends on what else is on the long queue.
	"""
	history = frappe.cache.get_value(BULK_ATTENDANCE_THROUGHPUT_KEY) or []
	rates = [r for r in history if r and r > 0] or [BULK_ATTENDANCE_DEFAULT_THROUGHPUT]
	return (
		max(1, int(estimated_records / max(rates))),
		max(1, int(estimated_records / min(rates))),
	)


def _build_days(from_date, to_date) -> List[date]:
	"""Every date in the inclusive range, as date objects."""
	days = []
	current = getdate(from_date)
	to_date = getdate(to_date)
	while current <= to_date:
		days.append(current)
		current += timedelta(days=1)
	return days


def _execute_bulk_update(
	employee_list, days, from_date, to_date, estimated_records, queued_at=None
) -> Dict:
	"""
	Run the optimized recalculation and shape its stats into the UI result.
	Shared by the synchronous path and the background job.

	``queued_at`` is the epoch timestamp taken when the job was put on the queue
	(background runs only). It lets the result report how long the job waited for
	a worker on top of how long it actually ran — with a single long worker the
	wait can dominate, and without it "why did that take 12 minutes?" is
	unanswerable from the dialog alone.

	NOTE: this deliberately does NOT back up / overwrite / restore each Shift
	Type's `process_attendance_after` and `last_sync_of_checkin` the way it used
	to. Those writes were dead weight on this path — the core logic uses the
	from_date/to_date arguments instead of process_attendance_after, and only
	reads last_sync_of_checkin in incremental mode (fore_get_logs=False), while
	this path always runs full-day. They were also actively harmful: when the
	request was killed mid-run the `finally` never restored the originals, so
	shifts were left pinned to the temporary values, and any hourly incremental
	run landing in that window saw the wrong sync watermark.
	"""
	run_started = time.time()
	stats = _core_process_attendance_logic_optimized(
		employee_list, days, from_date, to_date, fore_get_logs=True
	)
	run_time = round(time.time() - run_started, 1)

	# Wall clock the user actually experienced: queue wait + run
	queue_wait = round(run_started - queued_at, 1) if queued_at else 0
	total_elapsed = round(queue_wait + run_time, 1)

	# Feed the next run's estimate with what this one actually managed
	_record_bulk_throughput(estimated_records, run_time)

	return {
		"success": True,
		"total_operations": estimated_records,
		"run_time": run_time,
		"queue_wait": queue_wait,
		"total_elapsed": total_elapsed,
		"finished_at": frappe.utils.now(),
		"actual_records": stats["actual_records"],
		"total_records_in_db": stats["total_records_in_db"],
		"errors": stats["errors"],
		"shifts_processed": stats["shifts_processed"],
		"total_employees": stats["total_employees"],
		"employees_with_attendance": stats["employees_with_attendance"],
		"employees_skipped": stats["employees_skipped"],
		"skipped_details": stats.get("skipped_details", []),
		"total_days": stats["total_days"],
		"processing_time": stats["processing_time"],
		"records_per_second": stats["records_per_second"],
		"per_shift": stats["per_shift"]
	}


@frappe.whitelist()
def bulk_update_attendance_optimized(from_date, to_date, employees=None, batch_size=100, force_sync=0):
	"""
	OPTIMIZED bulk update attendance with hybrid approach.

	This is a drop-in replacement for bulk_update_attendance with ~75% better performance.

	Args:
		from_date: Start date (string)
		to_date: End date (string)
		employees: Optional employee list as JSON string
		batch_size: Batch size (default 100, increased from 20)
		force_sync: Force synchronous processing even for a large range (default 0).
			Callers already running in a worker (the weekly job, the config
			benchmark) pass 1; without it, runs above
			BULK_ATTENDANCE_ASYNC_THRESHOLD are handed to a background job.

	Returns:
		Same format as original bulk_update_attendance. Backgrounded runs return
		{"background_job": True, ...} and deliver the result over realtime.
	"""
	import json

	# ========================================================================
	# LOCK MECHANISM - Prevent concurrent bulk updates
	# ========================================================================
	lock_name = "bulk_update_attendance_lock"

	# Check if another bulk update is already running
	existing_lock = frappe.cache.get_value(lock_name)
	if existing_lock:
		lock_info = f"Started by {existing_lock.get('user', 'unknown')} at {existing_lock.get('started_at', 'unknown')}"
		frappe.throw(
			f"Another bulk update is already in progress. {lock_info}. Please wait for it to complete.",
			title="Bulk Update In Progress"
		)

	# Set lock with 30 minute expiry (in case of crash)
	frappe.cache.set_value(lock_name, {
		"user": frappe.session.user,
		"started_at": frappe.utils.now(),
		"from_date": str(from_date),
		"to_date": str(to_date)
	}, expires_in_sec=1800)

	# Parse employees
	employee_list = None
	if employees:
		if isinstance(employees, str):
			employee_list = json.loads(employees)
		elif isinstance(employees, list):
			employee_list = employees

	# Convert dates
	from_date = getdate(from_date)
	to_date = getdate(to_date)

	# Validate
	if from_date > to_date:
		# Release lock before throwing
		frappe.cache.delete_value(lock_name)
		frappe.throw("From Date cannot be greater than To Date")

	# Estimate workload
	days_count = (to_date - from_date).days + 1

	if employee_list:
		employees_count = len(employee_list)
	else:
		from customize_erpnext.api.employee.employee_utils import get_employees_active_in_date_range
		active_employees = get_employees_active_in_date_range(
			from_date=str(from_date),
			to_date=str(to_date)
		)
		employees_count = len(active_employees) if active_employees else 0

	estimated_records = employees_count * days_count

	print(f"📊 Workload estimation: {employees_count} employees × {days_count} days = {estimated_records} records")

	# Build days list
	days = _build_days(from_date, to_date)

	# Big runs go to a worker instead of blocking the HTTP request: a
	# full-company month is tens of thousands of records and gunicorn kills the
	# request at 120s, mid-write. attendance_list.js already registers a
	# `bulk_update_attendance_complete` listener before calling, so the result
	# still lands in the same dialog when the job finishes.
	if not cint(force_sync) and estimated_records > BULK_ATTENDANCE_ASYNC_THRESHOLD:
		try:
			frappe.enqueue(
				"customize_erpnext.overrides.shift_type.shift_type_optimized.run_bulk_update_attendance_background",
				queue="long",
				timeout=BULK_ATTENDANCE_JOB_TIMEOUT,
				from_date=str(from_date),
				to_date=str(to_date),
				employee_list=employee_list,
				estimated_records=estimated_records,
				user=frappe.session.user,
				lock_name=lock_name,
				queued_at=time.time()
			)
		except Exception:
			frappe.cache.delete_value(lock_name)
			raise

		est_min, est_max = _estimate_bulk_seconds(estimated_records)
		print(f"🚀 Queued OPTIMIZED processing for {estimated_records} records "
		      f"(background, est. {est_min}-{est_max}s)")

		return {
			"success": True,
			"background_job": True,
			"estimated_records": estimated_records,
			"estimated_seconds_min": est_min,
			"estimated_seconds_max": est_max,
			"message": frappe._("Processing {0} records in the background.").format(estimated_records),
			"optimized": True
		}

	print(f"⚡ Running OPTIMIZED processing for {estimated_records} records...")

	try:
		result = _execute_bulk_update(employee_list, days, from_date, to_date, estimated_records)
	except Exception as e:
		frappe.log_error(f"Bulk update attendance error: {str(e)}", "Bulk Update Error")
		raise
	finally:
		# Release the lock on success and on error alike; if the process is
		# killed outright, the 30 minute cache expiry set above is the backstop.
		frappe.cache.delete_value(lock_name)

	return {
		"success": True,
		"background_job": False,
		"result": result,
		"optimized": True  # Flag to indicate this used optimized version
	}


def run_bulk_update_attendance_background(
	from_date, to_date, employee_list, estimated_records, user, lock_name, queued_at=None
):
	"""
	Background entry point for large recalculations — see the async hand-off in
	bulk_update_attendance_optimized().

	Publishes `bulk_update_attendance_complete` to the user who started the run;
	attendance_list.js is already listening for it and renders the same results
	dialog the synchronous path shows.
	"""
	try:
		days = _build_days(from_date, to_date)
		result = _execute_bulk_update(
			employee_list, days, getdate(from_date), getdate(to_date), estimated_records
		)
		frappe.publish_realtime(
			"bulk_update_attendance_complete",
			{"success": True, "result": result},
			user=user
		)
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error(f"Bulk update attendance error: {str(e)}", "Bulk Update Error")
		frappe.publish_realtime(
			"bulk_update_attendance_complete",
			{"success": False, "message": str(e)},
			user=user
		)
	finally:
		frappe.cache.delete_value(lock_name)


# ============================================================================
# TODAY CATCH-UP (late arrivals during the day)
# ============================================================================

def get_today_unmarked_employees(day) -> List[str]:
	"""Employees who punched on `day` but whose punch is not linked to any
	attendance AND who have no attendance with an in_time for that day.

	That is exactly the late arrival: the 08:20 email job built today's records
	before they punched in, so they sit as Absent (or have no record at all),
	and the incremental hourly run cannot see their punch until the shift ends
	(`shift_actual_end < last_sync_of_checkin`, i.e. ~21:01 for the Day shift).

	Checkout punches of people already Present are NOT picked: their in_time is
	set. Prefix / excluded IDs are filtered later by the core logic.
	"""
	day = getdate(day)
	# Danh sách literal TẤT CẢ Employee (kể cả Left) để MariaDB dùng index (employee, time).
	# 🔴 KHÔNG đổi thành subquery `IN (SELECT name FROM tabEmployee)` (đo được 66s) và không FORCE INDEX.
	all_employees = frappe.get_all("Employee", pluck="name")
	if not all_employees:
		return []
	return frappe.db.sql("""
		SELECT DISTINCT c.employee
		FROM `tabEmployee Checkin` c
		LEFT JOIN `tabAttendance` a
			ON a.employee = c.employee
			AND a.attendance_date = %(day)s
			AND a.docstatus < 2
		WHERE c.employee IN %(employees)s
		  AND c.time >= %(day)s AND c.time < %(next_day)s
		  AND c.skip_auto_attendance = 0
		  AND c.attendance IS NULL
		  AND (a.name IS NULL OR a.in_time IS NULL)
		ORDER BY c.employee
	""", {"day": day, "next_day": day + timedelta(days=1), "employees": tuple(all_employees)}, pluck=True)


def _catch_up_today_unmarked(today) -> Dict:
	"""Recalculate `today` in FULL-DAY mode for get_today_unmarked_employees().

	Same call as the per-checkin hook (_recalculate_attendance_background), batched
	once per hourly run: a handful of employees instead of one queue job per punch.
	"""
	employees = get_today_unmarked_employees(today)
	print(f"\n🕘 Today catch-up ({today}): {len(employees)} employees with unlinked checkins and no in_time")
	if not employees:
		return {"employees": 0}

	stats = _core_process_attendance_logic_optimized(
		employees=employees,
		days=[today],
		from_date=today,
		to_date=today,
		fore_get_logs=True
	)
	return {"employees": len(employees), "processing_time": stats.get("processing_time")}


# ============================================================================
# WRAPPER FOR HRMS HOURLY HOOK (Monkey Patch Replacement)
# ============================================================================

def custom_process_auto_attendance_for_all_shifts(employees=None, days=None):
	"""
	OPTIMIZED wrapper for HRMS hourly hook.

	This function replaces the original HRMS process_auto_attendance_for_all_shifts
	via monkey patching in __init__.py.

	When called by HRMS hourly_long hook without parameters:
	- employees = all active employees
	- days = derived from each shift's Process Attendance After & Last Sync of Checkin

	Args:
		employees: Optional list of employee IDs
		days: Optional list of date objects to process

	Returns:
		Same format as original function for compatibility
	"""
	from datetime import timedelta

	# Skip during configured check-in/out peak windows (peak_times setting) —
	# the next hourly/full run catches up. Manual UI Bulk Update is NOT gated.
	if is_peak_time():
		print("⏸️  Peak time window — skipping scheduled attendance processing")
		return {"success": True, "skipped": "peak_time"}

	# Incremental (daytime) scheduled runs only — see _catch_up_today_unmarked
	run_today_catchup = False

	# Determine date range from shift type settings
	# HRMS uses each shift's process_attendance_after and last_sync_of_checkin
	# We get the earliest process_attendance_after and latest last_sync_of_checkin
	if days is None:
		# Get all shifts with auto attendance enabled
		shifts = frappe.get_all(
			"Shift Type",
			filters={"enable_auto_attendance": 1},
			fields=["process_attendance_after", "last_sync_of_checkin"]
		)

		if shifts:
			# Get min process_attendance_after and max last_sync_of_checkin
			process_after_dates = [s.process_attendance_after for s in shifts if s.process_attendance_after]
			last_sync_dates = [s.last_sync_of_checkin for s in shifts if s.last_sync_of_checkin]

			if process_after_dates:
				from_date = min(getdate(d) for d in process_after_dates)
			else:
				from_date = getdate(frappe.utils.add_days(frappe.utils.nowdate(), -30))

			if last_sync_dates:
				# last_sync_of_checkin is datetime, get date part
				to_date = max(getdate(d) for d in last_sync_dates)
			else:
				to_date = getdate(frappe.utils.nowdate())
		else:
			# No auto-enabled shifts, use default range
			from_date = getdate(frappe.utils.add_days(frappe.utils.nowdate(), -30))
			to_date = getdate(frappe.utils.nowdate())

		# CRITICAL FIX: Extend to_date to current day when running at special hours
		# When hook runs at 8AM before shift ends, last_sync is still previous day
		# but we need to process current day's partial attendance
		current_datetime_check = frappe.flags.current_datetime or frappe.utils.now_datetime()
		current_hour = current_datetime_check.hour
		is_web_request = hasattr(frappe.local, 'request') and frappe.local.request
		is_special_hour = current_hour in get_force_update_hours()

		if (is_web_request or is_special_hour):
			current_date = getdate(current_datetime_check)
			if to_date < current_date:
				print(f"   ⚠️  Extending to_date from {to_date} to {current_date} (special hour {current_hour} or UI)")
				to_date = current_date
		else:
			# Full-day runs (UI / special hour) already cover today; an explicit
			# employees list is a targeted call that must not grow.
			run_today_catchup = not employees

		# Build days list
		days_list = []
		current = from_date
		while current <= to_date:
			days_list.append(current)
			current += timedelta(days=1)

		print(f"📅 Auto date range: {from_date} to {to_date} ({len(days_list)} days)")
	else:
		# Normalize provided days to date objects
		normalized_days = []
		for day in days:
			if isinstance(day, str):
				normalized_days.append(getdate(day))
			elif isinstance(day, date):
				normalized_days.append(day)
			else:
				# datetime object
				normalized_days.append(day.date() if hasattr(day, 'date') else day)

		# Get min and max dates
		from_date = min(normalized_days)
		to_date = max(normalized_days)
		days_list = normalized_days

		print(f"📅 Provided date range: {from_date} to {to_date} ({len(days_list)} days)")

	# Get employee list
	employee_list = employees
	if not employee_list:
		# Get all active employees for the date range
		from customize_erpnext.api.employee.employee_utils import get_employees_active_in_date_range
		active_employees = get_employees_active_in_date_range(
			from_date=str(from_date),
			to_date=str(to_date)
		)
		# get_employees_active_in_date_range returns list of strings (employee IDs)
		employee_list = active_employees if active_employees else []

		print(f"👥 Active employees: {len(employee_list)}")
	else:
		print(f"👥 Filtered employees: {len(employee_list)}")

	# Call optimized core logic
	print(f"\n🔄 HRMS Hourly Hook → Using OPTIMIZED CODE")

	stats = _core_process_attendance_logic_optimized(
		employees=employee_list,
		days=days_list,
		from_date=from_date,
		to_date=to_date
	)

	# Người vào trễ (sau job 08:20) nằm Absent tới ~22h vì incremental chỉ thấy
	# check-in của ca ĐÃ KẾT THÚC. Bù riêng ngày hôm nay cho đúng nhóm đó.
	today_catchup = None
	if run_today_catchup:
		today_catchup = _catch_up_today_unmarked(
			getdate(frappe.flags.current_datetime or frappe.utils.now_datetime())
		)

	# NOTE: KHÔNG GỌI update_last_sync_of_checkin ở đây
	# Lý do: HRMS hooks đã gọi update_last_sync_of_checkin TRƯỚC process_auto_attendance_for_all_shifts
	# Thứ tự trong hooks.py:
	#   1. update_last_sync_of_checkin
	#   2. process_auto_attendance_for_all_shifts
	# Nên không cần gọi lại để tránh update 2 lần

	# Return in original format
	return {
		"success": True,
		"shifts_processed": stats["shifts_processed"],
		"total_employees": stats["total_employees"],
		"employees_with_attendance": stats["employees_with_attendance"],
		"employees_skipped": stats["employees_skipped"],
		"total_days": stats["total_days"],
		"actual_records": stats["actual_records"],
		"total_records_in_db": stats["total_records_in_db"],
		"per_shift": stats["per_shift"],
		"processing_time": stats["processing_time"],
		"records_per_second": stats["records_per_second"],
		"errors": stats["errors"],
		"today_catchup": today_catchup
	}


# ============================================================================
# WEEKLY SCHEDULED RECALCULATION (Sunday 00:00)
# ============================================================================

_WEEKDAY_FIELDS = {
	0: "auto_recalc_mon",
	1: "auto_recalc_tue",
	2: "auto_recalc_wed",
	3: "auto_recalc_thu",
	4: "auto_recalc_fri",
	5: "auto_recalc_sat",
	6: "auto_recalc_sun",
}


def weekly_recalculate_attendance_scheduled():
	"""Weekly attendance recalculation driven by Attendance Calculation Setting.

	Scheduled hourly; runs the actual recalc only when ALL of these hold:
	- ``auto_recalc_enabled`` is ON
	- today's weekday is one of the selected ``auto_recalc_*`` days
	- the current hour equals the hour of ``auto_recalc_time`` (minutes ignored)
	- today's day-of-month is >= 5 (payroll cycle guard, closed period is not
	  disturbed too early)

	When it runs it sets ``process_attendance_after`` = the 26th of the PREVIOUS
	month for every auto-attendance Shift Type (a permanent change), then force-
	recalculates all attendance from that date through today.

	Ordering no longer matters the way it used to: bulk_update_attendance_optimized()
	used to overwrite and restore each shift's process_attendance_after around its
	run, so the permanent value had to be written first to survive the restore.
	That temp-write/restore is gone (the recalc takes its range from the
	from_date/to_date arguments), so the value written here simply stays put.

	force_sync=1 keeps the recalc inline: this already runs inside a scheduler
	worker, so there is no request timeout to escape and no UI listening for the
	realtime completion event.
	"""
	settings = frappe.get_cached_doc("Attendance Calculation Setting")

	if not cint(settings.auto_recalc_enabled):
		return

	now = datetime.now()
	today = getdate(now)

	# Weekday gate
	weekday_field = _WEEKDAY_FIELDS[today.weekday()]
	if not cint(settings.get(weekday_field)):
		return

	# Hour gate (poll is hourly; only the hour of Run Time matters)
	run_time = settings.auto_recalc_time
	run_hour = get_time(run_time).hour if run_time else 0
	if now.hour != run_hour:
		return

	if today.day < 5:
		print(f"⏭ weekly_recalculate_attendance_scheduled: day {today.day} < 5, skipping")
		return

	# 26th of the previous month
	last_day_prev_month = today.replace(day=1) - timedelta(days=1)
	process_after = last_day_prev_month.replace(day=26)

	print(
		f"🗓 weekly_recalculate_attendance_scheduled: setting process_attendance_after="
		f"{process_after} and recalculating up to {today}"
	)

	# 1) Permanently update process_attendance_after for all auto-attendance shifts
	shift_names = frappe.get_all(
		"Shift Type", filters={"enable_auto_attendance": 1}, pluck="name"
	)
	if not shift_names:
		print("⚠ No auto-attendance Shift Types found; nothing to do")
		return

	for shift_name in shift_names:
		frappe.db.set_value(
			"Shift Type", shift_name, "process_attendance_after", process_after,
			update_modified=False,
		)
	frappe.db.commit()

	# 2) Force full recalculation from process_after -> today (Bulk Update Attendance)
	try:
		result = bulk_update_attendance_optimized(
			from_date=str(process_after), to_date=str(today), force_sync=1
		)
		stats = (result or {}).get("result", {})
		print(
			f"✅ weekly_recalculate_attendance_scheduled done: "
			f"{stats.get('actual_records')} records, "
			f"{stats.get('shifts_processed')} shifts, "
			f"{stats.get('processing_time')}s"
		)
	except Exception as e:
		frappe.log_error(
			f"weekly_recalculate_attendance_scheduled failed: {e}",
			"Weekly Attendance Recalc",
		)
		raise


print("✅ Shift Type Optimized (Hybrid) loaded successfully")
