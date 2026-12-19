# Overtime Registration - Tài liệu

> **Mục đích:** Doctype đăng ký tăng ca: chọn nhân viên hàng loạt theo ngày, kiểm tra thai sản và trùng ca trước khi lưu.
> **Phạm vi:** DocType tự phát triển
> **Trạng thái:** Đang chạy · **Cập nhật:** 2026-11-07

> Cập nhật 2026-07-14: redesign dialog "Get Employees" (1 dialog 2 cột + ledger giờ công),
> đổi tên hàm entry để tránh xung đột global scope, fix bug lệch ngày `toISOString()`.

## ⚠ Tắt Submit từ 2026-11-07 (đọc trước khi bật lại Workflow)

Doctype đang **không submittable**: mọi phiếu ở `docstatus = 0`, không có Submit/Cancel/Amend, muốn hủy thì xóa phiếu.
Các phần nói về submit, duyệt và amend trong tài liệu này chỉ áp dụng khi bật lại.

**Hiện trạng**

- `is_submittable` đã bỏ; quyền `submit`/`cancel`/`amend` đã gỡ ở cả DocPerm (JSON) và Custom DocPerm (DB).
- Workflow `Overtime Registration` vẫn còn trong DB, `is_active = 0`. Không lưu được bản ghi này khi doctype chưa submittable, vì có state `doc_status` 1 và 2.
- Giữ nguyên field `amended_from`, `workflow_state` và các hook `on_submit`, `on_cancel` để bật lại.
- 🔴 `Attendance Calculation Setting.include_draft_ot = 1` và đặt `read_only`, vì **tắt cờ này thì phiếu Draft không được tính, toàn bộ OT = 0** ở lần tính công sau.
  `read_only` chỉ chặn trên form; code hoặc API vẫn đổi được.
- Tính công không đổi: engine dùng `get_ot_docstatus_condition`, không đọc `is_submittable`.

**Hệ quả khi đang tắt**

- `on_submit`/`on_cancel` không chạy. Xóa phiếu đi qua `on_trash`; `recalc_attendance_on_ot_change = 0` nên công chỉ cập nhật ở lần Full Update Hours hoặc Bulk Update.
- `recalculate` thủ công ở `overtime_registration_hooks.py:223` luôn báo lỗi vì đòi `docstatus = 1`.
- Kiểm trùng giữa các phiếu (R9/R10 trong `overtime_registration_rules.py`, từ 07/12/2026) xét mọi phiếu `docstatus < 2` không Rejected, **kể cả Draft** (bản cũ chỉ xét `docstatus = 1` nên không phát hiện trùng).

**Bật lại để dùng Workflow: làm đúng thứ tự**

1. Thêm `"is_submittable": 1` vào JSON và cấp lại quyền theo bảng dưới, rồi migrate.
2. Submit các phiếu cũ cần giữ OT, khi Workflow **chưa** kích hoạt.
   Submit hàng loạt sẽ chạy `on_submit` trên từng phiếu.
3. Bỏ `read_only` của `include_draft_ot` rồi đổi về `0`.
   Giữ `1` thì phiếu Draft/Pending chưa duyệt vẫn được tính OT. Đổi về `0` trước bước 2 thì phiếu cũ mất OT.
4. Kích hoạt Workflow. Khi lưu, Frappe gán `Draft` cho phiếu `docstatus = 0` còn trống `workflow_state`.
5. Tính lại công một ngày mẫu và đối chiếu số OT trước khi mở cho toàn công ty.

Quyền cần cấp lại (trước khi tắt; các quyền khác không đổi):

| Role | DocPerm (JSON) | Custom DocPerm (DB) |
|---|---|---|
| HR Manager | submit | submit |
| Employee | submit | submit |
| Department Manager | submit, cancel | — |
| TIQN Factory Manager | submit, cancel | — |
| TIQN Staff | submit, cancel, amend | submit, cancel, amend |

## Tổng quan

Doctype đăng ký tăng ca theo lô: tổ trưởng chọn nhóm → tuần → ngày → khung giờ → danh sách
nhân viên, hệ thống sinh các dòng chi tiết vào bảng con `ot_employees`
(Overtime Registration Detail). **Mọi luật kiểm tra nằm 1 chỗ ở server**
(`overtime_registration_rules.py`, gom về 1 mối 07/12/2026): dialog kiểm tra từng ô khi Add
Selected, form kiểm tra cả phiếu trước khi lưu, `validate()` chặn mọi đường lưu khác (Data
Import, API, Bulk Edit, workflow, job). Xem mục [Luật kiểm tra](#luật-kiểm-tra-server-overtime_registration_rulespy--07122026).

## Dialog "Get Employees" (redesign 2026-07-14)

Nút field **Get Employees** trong form mở **một** dialog duy nhất (trước đây là 2 dialog
lồng nhau; các nút trong menu Actions đã bỏ — chỉ còn inner button **View Summary Table (Xem bảng tổng hợp)**).
Entry point: `show_ot_registration_dialog(frm)` trong `overtime_registration.js`.

### Bố cục 2 cột

```
┌───────────────────────────────────────────────────────────────┐
│  Select Employees for Overtime Registration                   │
├──────────────────────────┬────────────────────────────────────┤
│ Group    [Link, reqd]    │ Employee Selection                 │
│ Week     [3 nút tuần]    │ [🔍 tìm theo tên / mã NV]          │
│ Days     [6 ô lịch T2-T7]│ ┌────────────────────────────────┐ │
│ Begin | End Time         │ │ ☐ Select All   Showing N       │ │
│ Reason   [Small Text]    │ │ ☑ TIQN-0148  Nguyễn Văn A      │ │
│                          │ └────────────────────────────────┘ │
│                          │ Selected: 12   [chip ×][chip ×]…   │
├──────────────────────────┴────────────────────────────────────┤
│ 12 employees × 3 days × 2 h/day = 72 man-hours  [Add Selected]│
└───────────────────────────────────────────────────────────────┘
```

- **Đã đăng ký ở phiếu khác** (user chốt 13/11/2026, phương án a): chọn Nhóm/đổi Tuần → API
  `get_ot_registered_elsewhere` nạp OT của NV trong nhóm, 6 ngày của tuần, ở mọi phiếu khác chưa xoá
  (Draft + phiếu Mongo). "Đã đăng ký" = giờ chồng với khung Giờ bắt đầu–kết thúc đang chọn (giờ nối
  tiếp không tính). Ô ngày: dòng chữ "N đã ĐK" ngay trong ô (không dùng tooltip — tablet không rê
  chuột được). Danh sách NV theo các ngày đang chọn: trùng MỌI ngày → mờ + "Đã đăng ký", không tick
  được (đang tick thì tự bỏ); trùng MỘT SỐ ngày → vẫn chọn được. Mỗi NV đúng **1 dòng** (UI tablet):
  giờ đã đăng ký nằm trong nhãn — xám "Đã ĐK 17:00–19:00" (mọi ngày) / cam "Đã ĐK 2/3 ngày ·
  17:00–19:00" (một số ngày; < 576px bỏ phần "2/3 ngày"); nhiều khung giờ → "17:00–19:00 +1". Ngày +
  số phiếu chỉ ở tooltip của nhãn (chuột). **Thêm** bỏ qua mọi (NV, ngày) đã đăng ký ở phiếu khác,
  báo "Bỏ qua N dòng…". Trùng một phần cũng bỏ qua (không tự cắt giờ). Đổi ngày/giờ → tính lại ngay.
  Bước kiểm tra trước khi lưu vẫn là lưới an toàn cho nhập tay/import.
- **NV thai sản** (Maternity Leave / Pregnant + Not Allowed, `get_ot_blocked_employees`): từ 13/11/2026
  vẫn hiện trong danh sách nhưng mờ, nhãn lý do, không tick được ("Chọn tất cả" bỏ qua) — trước đó
  bị ẩn kèm dòng "Đã ẩn N nhân viên".
- **Cột trái (kế hoạch)**: Group (Link) → Week (segmented 3 tuần, kèm khoảng ngày; mặc định **Tuần +1** — `OT_DEFAULT_WEEK_OFFSET`, user chốt 12/11/2026) →
  Day tiles (ô kiểu tờ lịch: thứ + số ngày, chấm đánh dấu hôm nay, nút "Select All") →
  Begin/End Time (nằm cạnh nhau) → Reason (bắt buộc).
- **Cột phải (nhân viên)**: chọn Group là roster **tự tải ngay** (không cần dialog thứ 2);
  ô tìm kiếm lọc realtime có highlight; "Select All" áp dụng theo kết quả đang lọc;
  nhân viên đã chọn hiển thị thành chip có nút × và bộ đếm. **Đổi Group** → roster tải lại và
  **bỏ chọn hết** NV của nhóm cũ (user báo lỗi 07/12/2026; trước đó danh sách đã chọn được giữ và bị
  thêm cùng nhóm mới). Chọn lại đúng nhóm đang chọn thì giữ nguyên. Đăng ký nhiều nhóm: Add Selected
  từng nhóm (dialog không đóng).
- **Ledger footer** (điểm nhấn): dòng tổng sống
  `{người} × {ngày} × {giờ/ngày} = {tổng giờ công}` cập nhật theo từng click;
  giờ sai (begin ≥ end) báo đỏ ngay tại footer.

### Tab Chọn / Danh sách (07/12/2026)

Đầu dialog có 2 tab (`inject_ot_tabs`, `ot_switch_tab`): **Chọn** = bố cục 2 cột ở trên;
**Danh sách** = bảng NV × ngày giống View Summary Table (cùng hàm `build_ot_pivot_html`, có cột
Ghi chú thai sản), vẽ lại sau mỗi thao tác (`refresh_ot_list_tab`). Badge trên tab: số dòng trong
phiếu + số ô bị chặn (đỏ).

| Ô | Ý nghĩa |
|---|---|
| Viền nét đứt, nền nhạt | Đang chọn, chưa thêm: NV đang tick × ngày đang chọn × giờ (bỏ qua NV + ngày đã đăng ký ở phiếu khác, như lúc Add) |
| Viền đỏ + "!" | Server chặn lúc Add Selected → **không** vào phiếu; bấm ô để cuộn tới lý do |
| Viền cam + "⚠" | Đã thêm nhưng có cảnh báo (rê chuột xem nội dung) |
| Ô thường + × | Dòng trong phiếu; × xoá dòng đó |

- × cạnh tên NV: xoá mọi dòng của NV (có hỏi xác nhận). Đổi giờ = chọn lại rồi Add Selected
  (confirm thay thế như cũ).
- Dưới bảng: **Bị chặn, chưa thêm** — mỗi ô 1 thẻ: lý do của server, nút **Sửa thành HH:MM–HH:MM**
  (khi server gợi ý cắt giờ; kiểm tra lại rồi mới thêm) và **Loại bỏ**. **Cảnh báo** — 1 mục/NV/luật,
  dựng lại sau mỗi lần Add từ kết quả mới nhất (không lặp con số cũ).
- Tổng giờ (cột, dòng, footer phiên) chỉ tính dòng đã trong phiếu, không tính ô đang chọn / bị chặn.
- Add Selected lần sau cho cùng NV + ngày (vd đã sửa giờ) thay ô đỏ cũ.

### Hành vi quan trọng

| Hành vi | Chi tiết |
|---|---|
| Batch mode | "Add Selected" gửi các ô cho server (`precheck_ot`; nút khoá khi đang kiểm tra): ô hợp lệ + ô chỉ có cảnh báo được thêm, ô bị chặn ở lại tab Danh sách; alert "Đã thêm X dòng, Y ô bị chặn". Lỗi mạng → thêm hết, báo "sẽ kiểm tra khi lưu". Dialog **không đóng**: giữ group + NV + giờ + lý do, reset ngày khi có dòng được thêm; footer `N lô · M dòng · X giờ công` (chỉ đếm dòng còn trong phiếu) + nút "Undo last batch" (gỡ lô cuối còn dòng, **không** khôi phục dòng bị thay thế); nút "Close" để đóng |
| Trùng khi Add | Trùng **NV + ngày + giờ trùng/giao nhau** với dòng đã có → confirm Yes/No: Yes = thay dòng cũ bằng dòng mới (dòng cũ chỉ bị xoá nếu ô mới được server chấp nhận), No = giữ dòng cũ bỏ qua dòng mới; giờ kề nhau không tính trùng; dòng sạch luôn được gửi kiểm tra |
| Đổi tuần | **Xóa toàn bộ ngày đã chọn** (quyết định 2026-07-14, tránh đăng ký nhầm tuần); bấm lại tuần đang chọn thì không làm gì |
| Group bị khóa | `filter_employee_by = 'custom_group'` + `request_by_group` → Group pre-fill, khóa query, tự tải roster |
| Phân quyền | `get_user_filter_value()` đọc `filter_employee_by` (custom field, không nằm trong JSON doctype); sai nhóm → chặn kèm alert |
| Ngày của dòng con | Format local `ot_format_ymd()` — **không dùng** `toISOString()` (UTC làm lệch ngày trước 07:00 giờ VN) |
| Dòng con | Set đủ `employee`, `employee_name`, `group` (từ `custom_group`), `date`, `begin_time`, `end_time`, `reason` |
| State | `frm._ot_dialog_state` (Map nhân viên, Set ngày, weekOffset…); reset mỗi lần mở dialog |
| Giới hạn | Roster tải tối đa 500 nhân viên/nhóm (limit_page_length) |

### Kỹ thuật UI

- CSS inject 1 lần qua `<style id="ot-reg-dialog-css">`, scope class `.ot-reg-modal`.
- Màu lấy từ theme vars của desk (tự động light/dark qua `html[data-theme="dark"]`);
  1 màu nhấn hổ phách `#b45309` (light) / `#f5b83d` (dark) cho trạng thái chọn + số tổng.
- Số liệu (ngày, giờ, đếm, ledger) dùng font mono (`--ot-mono`).
- A11y: day tiles là `<button>` có `aria-pressed`, ledger `aria-live="polite"`,
  focus-visible outline, transition tôn trọng `prefers-reduced-motion`.
- **UI English-first** + dịch qua `customize_erpnext/locale/vi.po` (mục `#. source: tiqn`);
  sửa xong: `bench compile-po-to-mo --app customize_erpnext --locale vi --force` + `clear-cache`.

### ⚠ Global scope của doctype JS

Doctype JS được eval vào **global scope** của desk. `overtime_request.js` có hàm
`show_employee_selection_dialog` riêng, nên hàm của Overtime Registration được đổi tên thành
`show_ot_registration_dialog` (2026-07-14) để 2 form không ghi đè lẫn nhau khi mở trong cùng
phiên. **Quy tắc**: hàm global mới trong file này phải có prefix `ot_` hoặc tên riêng biệt.

## Print formats V2 / V4 / V5

- **V2** (mặc định, Property Setter `default_print_format`): danh sách theo nhân viên, có cột Nhóm; ngày + giờ chung 1 ô.
- **V4**: bảng pivot, 1 dòng / NV, 1 cột / ngày (giờ bắt đầu-kết thúc), Tổng giờ, Chữ ký; nhóm ghi sau tên NV;
  QR 1×1 cm (= ID phiếu) góc trên phải cho "Quét phiếu đã in". 07/12/2026: bỏ "Số giờ / Total Hours" ở đầu trang;
  dưới dòng Total thêm các dòng **"Số người tăng ca Xh"**: mỗi mức giờ (1h, 2h, 3h…) 1 dòng, mỗi ngày đếm số NV
  có đúng số giờ đó (giờ của 1 NV trong 1 ngày = tổng các dòng của NV ngày đó; 0h không đếm); cột Total = tổng
  các ngày (số lượt người).
- **V5** (07/12/2026) = V4 + **cột Nhóm** như V2 (tên NV không kèm nhóm nữa). Cột ngày = 40% / số ngày, trong
  khoảng 8% (ô "17:00-20:00" không xuống dòng) đến 12%; Nhóm 10%; phần còn lại cho Nhân viên.
- Ô Chữ ký co giãn để ≤ 30 NV vừa 1 trang A4; phiếu 30 NV vẫn 1 trang sau khi thêm các dòng tổng hợp.
- Sửa mẫu: `format_data` (khối HTML trong layout cũ), lưu trong developer mode → JSON trong `print_format/`.

## View Summary Table (Xem bảng tổng hợp)

Nút **In phiếu** (`.ot-inline-print`, ngay sau "Xem bảng tổng hợp", user thêm 12/11/2026): `frm.print_doc()` →
trang in chuẩn với mẫu mặc định (Overtime Registration V2). Ẩn khi phiếu mới chưa lưu; phiếu có sửa
chưa lưu → báo "Vui lòng lưu phiếu trước khi in."

Inner button **View Summary Table (Xem bảng tổng hợp)** mở bảng từ bảng con hiện tại (kể cả dòng chưa lưu).
Bảng dựng bằng `build_ot_pivot_html` + `fill_ot_pivot_notes`, dùng chung với tab Danh sách của dialog:

- Cột: `No.` (sticky, 40px) | `Employee` (sticky) | `Group` | `Note` | các ngày (thứ + dd/MM) | `Total (h)`.
- Ô = khung giờ `HH:MM-HH:MM` (nhiều dòng cùng ngày thì xếp chồng, hover hiện lý do); ô trống = "–".
- Tổng 3 chiều: theo NV (cột cuối), theo ngày (dòng cuối, sticky bottom), tổng cả phiếu.
- **Note**: icon NV được **hết ca sớm** (giảm giờ) vào ít nhất 1 ngày OT trong bảng — 🤰 Mang thai,
  🤱 Nghỉ thai sản, 👶 Con nhỏ; tooltip "… — Hết ca sớm N giờ". API `get_ot_maternity_benefits`
  (cùng quy tắc `pick_maternity_phase` với hộp thoại kiểm tra trước khi lưu; mang thai không tick
  giảm giờ → không icon). Tải async; lỗi → cột trống, không báo lỗi.
- **Xoá** (07/12/2026, giống tab Danh sách: cùng `ot_bind_pivot_delete` + `ot_delete_rows`): × trong ô xoá dòng
  ngày đó, × cạnh tên xoá mọi dòng của NV (hỏi xác nhận). Dòng hướng dẫn ngay dưới dòng tổng. Chỉ xoá trong form
  (form thành Not Saved), dialog báo "Đã xóa N dòng. Bấm Lưu để giữ thay đổi.". Chỉ có × khi bảng con cho xoá dòng
  (`ot_rows_deletable`: `grid.is_editable()` và không `cannot_delete_rows` = draft, có quyền ghi, workflow cho sửa,
  không bị khoá "đã đồng bộ MongoDB"); không thì bảng chỉ xem như trước.

## List: dialog Help "How to register overtime" — 2 tab (08/12/2026)

`show_ot_help_dialog` (list script, nút **Help**; điện thoại trong menu "⋯"): tab **How to register** (các bước
như cũ; bước 2 tên nút đúng là **Add Employees** / "Thêm Nhân viên", trước 08/12/2026 ghi nhầm "Get Employees By
Group") và tab **Overtime rules** (VI "Luật tăng ca") — tóm tắt luật bằng lời thường, chia "Không lưu được khi" (đỏ) / "Chỉ cảnh báo"
(cam), mỗi luật có mã R1… để đối chiếu thông báo lỗi. Danh sách luật đang bật + các con số (4h / 12h, 40h / 300h,
42 ngày) lấy từ server `overtime_registration_rules.get_ot_rule_summary` (đọc `RULES` và hằng số), nên tắt / bật
luật trong `RULES` (vd R15) thì tab tự đổi theo. Lời giải thích từng luật ở `ot_rule_texts` (JS, dịch trong vi.po):
**sửa luật thì sửa cả câu ở đây**. R19 (người duyệt) không nằm trong `RULES` nên JS tự thêm.

## Field "OT Headcount by Hours" — Tổng hợp số người tăng ca theo giờ (08/12/2026)

Field HTML `ot_hours_summary` ngay dưới bảng con (không lưu DB). `render_ot_hours_summary` vẽ lại ở `refresh`
và mỗi khi form `dirty` (sửa / thêm / xoá dòng, kể cả chưa lưu); ẩn khi chưa có dòng nào. Cùng cách tính
với cuối mẫu in V4 / V5: mỗi ngày 1 cột, dòng **Total (h)**, rồi mỗi mức giờ 1 dòng **Số người tăng ca Xh**
(giờ của 1 NV trong 1 ngày = tổng các dòng của NV ngày đó; 0h không đếm); cột Total = tổng các ngày (số lượt
người). Điện thoại: bảng cuộn ngang, cột nhãn đứng yên.

## Banner "Phiếu có thay đổi chưa lưu" (07/12/2026)

`render_ot_unsaved_banner` (gọi ở `refresh` + event `dirty` của `frm.$wrapper`, bind 1 lần/frm): banner đỏ trên cùng
form khi `frm.is_dirty()` (sửa field, thêm/xoá dòng, kể cả xoá trong Summary Table). Form mới chỉ hiện khi đã có dòng.
- Tiêu đề + 1 dòng hướng dẫn ("Lưu: giữ các thay đổi · Bỏ thay đổi: quay về bản đã lưu lần trước, không lưu gì";
  form mới: "… làm lại từ form trống").
- **Lưu** = `frm.save_or_update()` (như Ctrl+S). **Bỏ thay đổi** = `ot_discard_changes`: hỏi lại (`frappe.warn`,
  "Tiếp tục sửa" / "Bỏ thay đổi"), rồi phiếu đã lưu → `frm.reload_doc()` (như menu Reload); phiếu mới → reload trang
  (gỡ `frm.beforeUnloadListener` trước, nếu không ngoài developer mode trình duyệt hỏi "Leave site?").
- KHÔNG dùng `frm.discard()` của Frappe: hàm đó huỷ bản nháp trên server, không phải bỏ thay đổi chưa lưu.

## Cảnh báo xoá phiếu đã in (07/12/2026)

Frappe ghi 1 Access Log (method "Print", page "Print Format: …") mỗi lần bấm In / tải PDF (printview, PDF, in hàng
loạt); xem trước trong form thì không. Trước khi xoá phiếu đã in → hộp cảnh báo "Phiếu này đã được in & quản lý
ký duyệt chưa? Nếu đã ký duyệt rồi, vui lòng không xóa." (đổi 08/12/2026, bỏ dòng ghi chú "Hệ thống chỉ biết…") + từng phiếu "đã in N lần, lần cuối … bởi …" → "Không xóa" / "Vẫn xóa" (→ hộp xác nhận
xoá của chính Frappe). **Chỉ cảnh báo, không chặn**: không biết giấy có thật sự in & ký chưa (bấm Huỷ trong hộp in
vẫn bị tính).
- Server: `get_ot_print_history(names)` → `{name: {count, last_on, last_by}}`, chỉ phiếu user đọc được (`get_list`).
  Cộng cả log còn trong hàng đợi deferred insert (Redis `insert_queue_for_Access Log`, scheduler ghi 15 phút/lần,
  nên `creation` của log = lúc ghi, lệch tối đa 15 phút so với lúc in).
- Client: helper chung `customize_erpnext.overtime.confirm_printed_delete(names, proceed)` đặt ở **list script** (chạy
  mỗi khi doctype được load, kể cả chỉ mở form). Form: bọc `frm.savetrash` (menu Delete, Ctrl+Shift+D). List: thay
  `$li.data("menu_click")` của mục Actions > Delete (menu máy tính và sheet điện thoại đều đọc click từ đó mỗi lần mở).
  Lỗi khi kiểm tra → vẫn cho xoá như thường.
- ⚠ Frappe 17: các doctype log (Access Log, Error Log, Route History…) nằm trong SQLite
  `sites/<site>/private/files/sqlite.db`, không còn ở MariaDB (`frappe.utils.logging`). `frappe.get_all` tự đọc đúng
  kho, nhưng `limit_page_length=0` ở đó thành 20 dòng → luôn truyền giới hạn dương (đang dùng 100000). Bảng
  `tabAccess Log` cũ trong MariaDB (bản snapshot đến 20/10) Frappe 17 không đọc nữa.
- Phiếu đã đồng bộ MongoDB: user không thuộc HR vẫn bị `on_trash` chặn xoá như cũ.
- **Sửa phiếu đã in** (08/12/2026): bấm Lưu (nút, Ctrl+S, nút Lưu của banner) trên phiếu đã in → cùng hộp cảnh báo
  ("…chưa? Nếu đã ký duyệt rồi, vui lòng không sửa.", "Không lưu" / "Vẫn lưu"), trước kiểm tra luật
  (`check_all_before_save`, helper chung `confirm_printed_delete(names, proceed, "edit")`). "Không lưu": không gửi gì,
  thay đổi vẫn ở form. "Vẫn lưu" giữ đến khi form refresh (`frm._ot_print_ok`), nên kiểm tra lại sau khi sửa lỗi luật
  không hỏi lại. Không áp cho nút workflow (duyệt / từ chối) vì duyệt sau khi in là bình thường.

## Field "Confirm Approved By" (08/12/2026)

`confirm_approved_by` (Link User, chỉ đọc, no_copy; chỉ hiện khi có giá trị, cạnh checkbox **Confirmed**): user đã bấm
**Confirm Approved OT** (nút form hoặc list). `_push` (`overtime_registration_mongodb.py`) ghi cùng lúc với
`synced_to_mongodb = 1`; lần xác nhận sau ghi đè. Bị xoá khi dòng đã đẩy thay đổi (`set_synced_to_mongodb` bỏ tick).
`remove_from_mongodb` cũng xoá khi `on_cancel`, nhưng DocType không submittable nên hiện không huỷ được (xoá phiếu thì
mất luôn bản ghi). Phiếu nhập từ MongoDB: để trống (không ai xác nhận trong ERP). Phiếu đã sync trước ngày này: trống
(chưa điền ngược).

Checkbox `synced_to_mongodb`: label đổi "Synced to MongoDB" → **Confirmed** (VI "Đã xác nhận") 08/12/2026, fieldname giữ
nguyên. Nghĩa: phiếu đã in, đã ký duyệt và đã đồng bộ sang MongoDB cho bộ phận tính lương. Câu chữ các nút / hộp hỏi /
thông báo theo nghĩa đó: "Xác nhận phiếu … đã in & ký duyệt, đồng thời đồng bộ sang MongoDB?", intro "Phiếu này đã được
xác nhận", khoá sửa / xoá "Phiếu này đã được xác nhận nên không thể …".

## List: Confirm Approved OT (trước 08/12/2026: "Scan Printed Registrations" / Quét phiếu đã in) — mobile 07/12/2026

Nút list view **Confirm Approved OT** (VI "Xác nhận OT đã duyệt"; trên điện thoại nằm trong menu "⋯"). Hiện cho
Administrator, System Manager, HR Manager, HR User, **CnB** (08/12/2026) — cùng role với nút của form
(`customize_erpnext.overtime.CONFIRM_ROLES` ở list script = `SYNC_ROLES` ở `overtime_registration_mongodb.py`;
server kiểm tra lại). User cần thêm quyền **đọc** Overtime Registration, nếu không mọi phiếu quét được báo "No permission". Quét mã QR 1×1 cm
(= ID phiếu) in ở góc trên phải mẫu V4 trên tờ đã ký, rồi đồng bộ các phiếu quét được lên MongoDB.
Kiểm tra từng mã bằng `sync_many_to_mongodb(names, dry_run=1)` (chỉ đọc), cùng luật với nút **Confirm Approved OT** của form (tên cũ "Sync to MongoDB", đổi 08/12/2026). (Nút "Sync to MongoDB" ở list đã bỏ 08/12/2026: thay bằng nút quét này.)

- **Điện thoại** (`sheet_on_mobile`, < 768px): bottom sheet, từ trên xuống: camera dạng dải thấp
  (rộng 300px vì ô quét 250px của `frappe.ui.Scanner` phải lọt; cao 160px, cắt lấy phần giữa) → dòng
  **kết quả lần quét gần nhất** (xanh / cam / đỏ) → ô **Thêm thủ công** (gõ / chọn mã, máy quét cầm tay;
  cao 44px, chữ 16px để iOS không tự zoom) → danh sách. Nút **Confirm Approved OT (N)** (VI: "Xác nhận OT đã duyệt (N)"; trước 08/12/2026 là "Đồng bộ N phiếu") dính đáy, rộng hết màn hình.
  Không tự focus ô nhập (bàn phím không che camera).
- **Máy tính** (≥ 992px, dialog `extra-large`, Column Break `selected_column`): 2 cột — trái 340px: camera,
  dòng kết quả, ô Thêm thủ công; phải: danh sách **Đã chọn** (dòng tổng ở đầu, danh sách cuộn riêng; cột đủ
  rộng (container query ≥ 520px) thì mỗi phiếu 1 dòng: số, ID, trạng thái, ×). Chưa có phiếu: ô trống hướng dẫn
  (ẩn trên điện thoại). 768–991px (tablet): dialog hẹp, 1 cột.
- Danh sách là nơi **duy nhất** hiện các mã đã chọn (pill của ô Thêm thủ công bị ẩn): mỗi dòng ID (1 dòng),
  trạng thái, nút × 44px. Tổng: Đã chọn / Sẵn sàng / Bỏ qua / Đã xóa – không có.
- **Cảnh báo** (dòng đỏ + rung; máy tính thêm toast, điện thoại không vì toast che nút Đồng bộ): mã đúng dạng `OTR-YYMMDD-####` nhưng phiếu **đã bị xóa** (đọc
  `Deleted Document`: xóa lúc nào, ai xóa → "tờ phiếu in này không còn hiệu lực") hoặc **không có**
  trên hệ thống. QR không đúng dạng (vd mã NV) → "Không phải mã phiếu tăng ca", không thêm vào danh sách.
- **ID bị dùng lại**: xóa phiếu cuối của một ngày thì Frappe trả lại số (`revert_series_if_last`), phiếu
  tạo sau mang lại ID đó → vẫn Sẵn sàng nhưng có ghi chú cam: so tờ giấy với phiếu hiện tại (ngày tạo).
- Camera trên điện thoại chỉ mở được qua **HTTPS** (hoặc localhost); qua `http://` Frappe báo không mở được camera.
- Camera giữ mở (`multiple: true`); các khung hình lặp của cùng 1 mã trong 2 giây tính là 1 lần quét.
- **Thêm thủ công**: gõ mã + Enter, chọn từ gợi ý, hoặc máy quét cầm tay (gõ mã + Enter) — đi cùng đường
  với mã quét bằng camera (dòng kết quả, kiểm tra, cảnh báo). Dialog đặt `no_submit_on_enter`: mặc định
  Frappe biến Enter trong ô nhập thành nút chính (Đồng bộ), và khi hộp xác nhận đang mở thì Enter = Yes →
  2 lần quét liên tiếp bằng máy cầm tay sẽ tự đồng bộ. Đừng bỏ cờ này.

### Máy quét cầm tay — quét hàng loạt phiếu giấy (08/12/2026)

Cần máy quét **2D** (đọc được QR; máy 1D chỉ đọc mã vạch thẳng thì không), chế độ **bàn phím (USB HID / keyboard
wedge)**, cuối mã gửi **Enter** (mặc định của đa số máy). Cách dùng: mở dialog → quét lần lượt từng tờ → bấm
**Confirm Approved OT (N)**. Không cần camera; máy tính không có camera hoặc mở qua `http://` chỉ hiện dòng báo lỗi
camera ở khung camera, máy quét vẫn chạy.

- Enter của ô **Thêm thủ công** xử lý ở listener capture trên `$input_area` (chạy trước Awesomplete và Frappe): cả chuỗi
  đi qua `add()`, ô được xoá ngay cho mã kế tiếp (2 mã liền nhau không cần nghỉ). QR không phải phiếu bị từ chối (dòng
  đỏ), không thêm. Chỉ khi chuỗi chưa phải mã đủ dạng **và** danh sách gợi ý đang mở có mục được chọn thì Enter để cho
  gợi ý (người gõ tay chọn bằng bàn phím).
- `ot_normalize_scanned_id`: máy quét gõ phím như bàn phím nên Caps Lock đảo hoa / thường, và Unikey / EVKey (Telex)
  đang bật kiểu Việt biến "R" của "OTR" thành dấu hỏi ("ỎT-261207-0002"). QR chỉ chứa mã phiếu → giữ phần số, dựng lại
  "OTR-". Bàn phím VIE có sẵn của Windows làm mất dấu "-" và chèn ký tự ở đầu (":00OTR2612170011", 19/12/2026) →
  vẫn dựng lại được; khi thiếu "-" thì phần ngày phải là ngày thật và số thứ tự đúng 4 chữ số, sai thì từ chối.
- `keep_scans_in_box` (listener capture trên `document`, gỡ ở `on_hide`): phím ký tự gõ khi focus không ở ô (bấm vào
  danh sách, hoặc phần tử đang giữ focus bị vẽ lại → focus về `body`) → đưa focus về ô trước, mã rơi đúng vào ô. Khi hộp
  hỏi do nút mở (`frappe.confirm` "Xác nhận N phiếu…" hoặc msgprint "Không có phiếu nào… sẵn sàng") đang hiện mà quét
  thêm tờ → đóng hộp (không đẩy gì), mã được thêm, nút tăng số; nếu không Frappe lấy Enter của máy quét làm **Yes**.
  Phím Space bỏ qua (để bấm nút đang focus).
- Danh sách **Đã chọn** chỉ vẽ lại khi HTML đổi (`drawn`), nút × chặn `mousedown` (giữ focus ở ô). Trước đó: ô đang
  focus (luôn vậy sau khi quét / gõ) mất focus lúc nhấn chuột → `onchange` → vẽ lại danh sách trước khi nhả chuột → cú
  click vào × hoặc link ID bị mất, phải bấm 2 lần.
- Giới hạn còn lại: quét trong lúc đang "Đang xác nhận & đồng bộ sang MongoDB…" (freeze 1–3 giây) hoặc ~0,3 giây hộp
  hỏi đang hiện ra thì mã đó không vào lần đẩy này (dialog đóng sau khi đẩy) → quét hết rồi mới bấm, chờ kết quả. Cùng
  một mã quét lại trong 2 giây bị bỏ qua (chống lặp khung hình camera, áp cho cả máy quét).
- Đã thử bằng Chrome headless (gõ phím như máy quét, chặn mọi request đẩy / lưu / xoá): 3 mã liền nhau (có 2 mã không
  nghỉ), chữ thường, "ỎT-…", QR lạ, focus ở danh sách / `body`, xoá dòng rồi quét, quét khi hộp hỏi đang mở, quét lại
  cùng phiếu ("Đã có trong danh sách"), chọn gợi ý bằng Enter.

## Dịch (vi.po) — quy ước (rà soát 08/12/2026)

Chuỗi OT nằm trong `customize_erpnext/locale/vi.po` (`#. source: tiqn`); sửa xong: `bench compile-po-to-mo --app
customize_erpnext --locale vi --force` → `clear-cache` → reload web. Cách dùng từ:
- "đồng bộ **sang** MongoDB" (không "lên"); "Xác nhận OT đã duyệt" / "Đã xác nhận" cho Confirm Approved OT / Confirmed.
- "xóa", "hủy", "minh họa" (dấu kiểu mới, không "xoá"); "dòng" cho row (không "hàng").
- Giữ từ của user: "**lùi** giờ" (dời giờ tăng ca thai sản sớm hơn; "lùi ngày" = đăng ký ngày quá khứ) và "**luật**"
  (tab "Luật tăng ca").
- Comment Info "Confirmed approved registration (…)" (từ 09/12/2026; trước đó "Synced {0} row(s) to MongoDB (…)")
  là dấu "phiếu đã đẩy" của `_was_synced`, lưu theo ngôn ngữ người bấm. Đổi bản dịch vi của
  `CONFIRM_MSG*` → thêm tiền tố cũ vào `_confirm_comment_prefixes`, nếu không phiếu cũ huỷ/xoá sẽ không gỡ dòng MongoDB.
- Chuỗi chung (vd "Employee not found" → "Không tìm thấy NV", dùng ở 9 file khác) sửa là đổi cả app; chuỗi riêng
  của OT nên dùng context nếu cần nghĩa khác.

## Luồng lưu (before_save) — gom về 1 mối 07/12/2026

1. `before_save`: nếu `validate` đã báo lỗi (`frappe.validated === false`) → dừng. Nếu chưa check →
   chặn save, gọi `check_all_before_save(frm)`. Cờ `pre_save_check_done` dùng 1 lần (server báo lỗi
   thì lần lưu sau vẫn kiểm tra lại). Bấm Lưu lần nữa khi đang kiểm tra → bỏ qua (`frm._ot_checking`).
2. Gọi **1 API** `precheck_ot(doc)` với phiếu đang hiển thị (chưa lưu): cùng luật với `validate()`,
   có cả cảnh báo. Kết quả gắn về dòng theo **`name`** của dòng con, không theo idx (Frappe đánh số
   lại idx khi xoá dòng — lỗi lệch dòng OTR-261112-0002).
3. Có lỗi chặn → hộp thoại **Chưa lưu được** (`show_ot_block_dialog`): mỗi lỗi 1 thẻ (nhãn dòng, tên
   luật, lý do). Lỗi có gợi ý: **Sửa thành HH:MM – HH:MM** (giữ phần giờ còn trống) / **Xóa dòng này** /
   **Tôi tự sửa**; mỗi dòng nhận tối đa 1 gợi ý mỗi lượt. Nút **Sửa & kiểm tra lại** áp dụng rồi kiểm tra
   **lại cả phiếu**. Không lỗi nào có gợi ý → chỉ còn **Quay lại sửa**. Không còn "Giữ nguyên".
   **Hơn 10 lỗi** (`OT_CONFLICT_LIST_MAX`, user chốt 13/11/2026) → bản tóm tắt (`show_ot_block_summary`):
   số lỗi theo luật, bảng "Trùng với" phiếu nào / số dòng, danh sách cuộn mọi lỗi, nút **Áp dụng N gợi ý
   & kiểm tra lại**, và **Xóa hết bảng (N dòng)** (đỏ, hỏi xác nhận, không lưu) khi có trùng phiếu khác.
4. Chỉ còn cảnh báo → hộp thoại **Kiểm tra trước khi lưu** (`show_ot_warnings_dialog`):
   - **Thai sản / con nhỏ (R17)**: 2 thẻ có dải thời gian minh hoạ — **Chỉ lùi giờ bắt đầu** (mặc định,
     17:00–19:00 → 16:00–19:00) / **Lùi cả giờ bắt đầu và giờ kết thúc** (→ 16:00–18:00). Không có
     "giữ nguyên" (user chốt 12/11/2026). Bảng Dòng | Nhân viên | "Đang nhập" → "Sau khi lưu".
   - **Cảnh báo khác** (nghỉ phép cả ngày R14, NV không tồn tại R3; R15 đang tắt):
     danh sách; nút chính đổi thành **Vẫn lưu**.
   Có lùi giờ thai sản → kiểm tra lại cả phiếu (chỉ lỗi chặn mới dừng, cảnh báo đã xem) rồi lưu.
5. Không có gì → lưu thẳng. Lỗi mạng / server → vẫn lưu (`validate()` của server vẫn kiểm tra).
6. Dòng trống được xoá **đồng bộ** trong `validate` (`frappe.model.clear_doc`), không dùng
   `grid_row.remove()` (chạy trễ, đánh số lại idx).

## Event `validate` của form (client)

Chỉ còn `remove_empty_overtime_rows` (xoá dòng không có NV, silent) và `ot_sync_common_reason`.
4 hàm kiểm tra cũ (`validate_required_fields`, `validate_time_order`, `validate_duplicate_rows`,
`validate_single_post_shift_entry`) và 3 API cũ (`check_overtime_conflicts`,
`check_employees_with_maternity_benefits`, `validate_ot_entries_continuity`) **đã bỏ** 07/12/2026:
JS không viết lại luật nào. Tổng giờ / số NV / người duyệt do server tính
(`calculate_totals_and_apply_reason`). `times_overlap` còn lại cho confirm "thay dòng cũ" khi Add Selected.

### times_overlap(from1, to1, from2, to2)

```javascript
// Chồng chéo khi: start1 < end2 && start2 < end1
// Khoảng kề nhau (16:00-18:00 và 18:00-20:00) KHÔNG tính là chồng chéo
```

| Khoảng 1 | Khoảng 2 | Chồng chéo |
|----------|----------|------------|
| 16:00-18:00 | 18:00-20:00 | ❌ kề nhau |
| 16:00-18:00 | 17:00-19:00 | ✔ |
| 16:00-18:00 | 14:00-16:00 | ❌ kề nhau |
| 16:00-18:00 | 17:00-17:30 | ✔ chứa nhau |

## Cấu trúc dữ liệu

### Overtime Registration (parent)
> Tối giản cho mobile (2026-09-24): form chỉ còn hiện **Group**, **Approver**, **Remarks of
> Approver** (ẩn khi tạo mới), nút **Add Employees** và bảng `ot_employees`.

- **ĐÃ XOÁ (2026-09-24):** `requested_by`, `requested_by_full_name`, `reason_general`, `registered_groups`
  (cột DB vẫn còn, Frappe không drop). Người đăng ký = Employee của `owner`
  (`get_requester_employee()`); bản in "Prepared by" và email cũng đọc theo `owner`.
  🔴 Khoá chống trùng của đồng bộ MongoDB giờ là `Overtime Registration Detail.reason`
  ("Sync from MongoDB: Request number: …") — sửa ở `api/biometric_resync.py`, tool
  `apps/biometric-attendance-sync-tool/05.*` (REST filter bảng con) và `bulk_import_overtime.py`.
  4.455/4.455 phiếu sync cũ đã có request number ở dòng con.
- `approver`: read-only, server tự điền ở mỗi lần save khi còn draft =
  `get_employee_leave_approver()` của HRMS (Employee.leave_approver, không có thì Leave
  Approver đầu tiên của Department).
- `approver_full_name`, `total_employees`, `total_hours`, `request_date`: ẩn, server tự tính
  (dùng trong email duyệt). Print format V2 tự tính SL NV / Số giờ từ bảng con.
- `request_by_group`: server điền từ custom_group của Employee người tạo (không còn fetch_from).
- ⚠ Jinja (print format / notification): dùng `frappe.get_fullname`, KHÔNG có `frappe.utils.get_fullname`
  (= None → "NoneType is not callable", mail không gửi, chỉ có Error Log).
- `request_by_group`, `filter_employee_by` (custom field): khóa/lọc phạm vi chọn nhân viên

### Workflow "Overtime Registration" — 1 cấp duyệt (2026-09-24)
Workflow chỉ nằm trong DB (không có trong fixtures/repo). 4 transition:

| Từ | Action | Tới | Allowed | Condition |
|---|---|---|---|---|
| Draft (0) | Submit | Pending (0) | All | — |
| Pending | Approve | Approved (1) | All | `doc.approver == frappe.session.user` |
| Pending | Reject | Rejected (1) | All | `doc.approver == frappe.session.user` |
| Approved | Cancel | Cancelled (2) | Department Manager | — (cần quyền cancel theo role; share không cấp cancel) |

- Cấp 2 sẽ thêm sau: chèn state giữa Pending → Approved.
- `validate_approver_for_workflow()`: chặn chuyển sang Pending khi `approver` rỗng.
- `share_with_approver()` (on_update): khi Pending thì share read/write/submit cho người duyệt, vì người duyệt
  có thể chỉ có role Employee (if_owner), không share thì không thấy phiếu và không duyệt được.
- 🔴 **Rejected = docstatus 1** → mọi truy vấn "OT được tính" phải loại `workflow_state = 'Rejected'`:
  `get_ot_docstatus_condition()` (engine chấm công), `overrides/attendance/attendance.py`,
  `api/daily_attendance_metrics.py`, 2 query kiểm tra trùng trong `overtime_registration.py`, 3 report OT.
  Query mới đọc OT thì dùng `get_ot_docstatus_condition()`, đừng viết `docstatus = 1` trần.
- Email của chính Workflow: vì allowed = `All` (role ảo, không có dòng Has Role) và điều kiện được tính
  theo user đang thao tác, nên workflow của Frappe **không gửi mail cho ai**.
- Mail cho người duyệt đi qua Notification **"Overtime Registration Pending Approval"** (standard, thư mục
  `customize_erpnext/notification/`): Value Change `workflow_state` → Pending, gửi cho field `approver`.
  Draft/Reject/Approve không gửi. Test 2026-09-24: 1 mail đến son.nt (Leave Approver của Office + Production).
  ⚠ Khai thêm Leave Approver cho phòng nào là người đó bắt đầu nhận mail thật.

### Phân quyền xem (2026-09-28)
- Quyền thật nằm ở **Custom DocPerm** (DB, không có trong fixtures) — file JSON của DocType KHÔNG có hiệu lực.
- `TIQN Staff` và `Employee`: `if_owner = 1` → chỉ thấy phiếu mình tạo + phiếu được share (người duyệt).
  Các role khác (HR Manager, TIQN Manager, Department Manager, TIQN Factory Manager…) thấy tất cả.
  Frappe **cộng dồn** role: user có TIQN Staff + HR/TIQN Manager vẫn thấy tất cả (user chọn "role quản lý thắng").
- Report SQL thô không đi qua phân quyền → report "Overtime Registration" (chi tiết từng dòng) dùng
  `get_owner_only_condition()` trong `overtime_registration.py`. 2 report tổng hợp (Quantity, By Time Slot)
  chỉ ra số theo nhóm/khung giờ, không lọc. Report chi tiết mới nào cũng phải gọi hàm này.

### Hướng dẫn (Form Tour) — 2026-09-24
- Form Tour **"Overtime Registration"** (standard, file `customize_erpnext/form_tour/overtime_registration/`),
  7 bước tiếng Việt cho công nhân: Thêm người tăng ca (dialog) → Kiểm tra lại → Thêm 1 người lẻ (nút
  **Thêm hàng** của bảng, chọn được người nhóm khác) → Người duyệt → Xem bảng tổng hợp → Lưu phiếu → Gửi duyệt.
  Nội dung tiếng Việt nằm trong dữ liệu tour, không nằm trong JS.
- Workflow **tắt** (`frappe.model.has_workflow` = false) → `drop_ot_tour_approval_steps()` bỏ bước Người duyệt
  và Gửi duyệt, đánh số lại "Bước N:" ⇒ còn 5 bước. File JSON luôn giữ đủ 7 bước.
- Sửa file JSON xong phải nạp vào DB (tour đọc từ DB): đổi `modified` rồi
  `bench --site <site> execute frappe.modules.import_file.import_file_by_path --kwargs '{"path":"<đường dẫn tuyệt đối>","force":1}'`
  (hoặc `bench migrate`).
- Thanh **Help** màu cam ở đầu form (chỉ khi phiếu Draft/mới). Không dùng inner button vì trên mobile
  Frappe dồn inner button vào menu "⋯". Tour tự chạy 1 lần/trình duyệt ở phiếu mới đầu tiên
  (localStorage `ot_registration_tour_seen`).
- Các bước Thêm 1 người lẻ, Xem bảng tổng hợp, Lưu, Gửi đơn trỏ vào nút ngoài field: step có
  `element_selector` (`.grid-add-row`, `.ot-inline-pivot`, toolbar; fieldname giả vì Form Tour không phải
  UI tour thì bắt buộc có fieldname); `apply_ot_tour_element_selectors()` đổi element, `a || b` = phần
  tử đầu tiên đang hiện.
- Dialog đánh số ①–⑦ (Nhóm, Tuần, Ngày, Giờ, Lý do, Nhân viên, nút Add Selected) khớp danh sách ở bước 1
  của tour — đổi thứ tự trong dialog thì sửa cả tour.
- View Summary Table (Xem bảng tổng hợp) mobile: ẩn cột No./Group, mã + tên xuống 2 dòng, giờ bắt đầu/kết thúc xếp chồng; hàng tổng
  không dùng colspan (cột bị ẩn sẽ làm lệch).
- **Thiết bị mục tiêu = TABLET** (2026-09-28). CSS chia 2 lớp: `(max-width:767px), (pointer:coarse)` = vùng chạm
  ≥44px, input 16px, footer dialog dính đáy (áp cả tablet); `(max-width:767px)` = full màn hình, xếp 1 cột, pivot ẩn cột.
  Dialog mở với `no_focus` trên màn cảm ứng, nếu không bàn phím ảo sẽ bật lên che dialog.
  ⚠ Frappe ẩn inner toolbar ở màn md (768–991, tablet dọc) và xs (`page.html`: `custom-actions hidden-xs hidden-md`)
  → nút View Summary Table (Xem bảng tổng hợp) CHỈ nằm cạnh "Add Employees" (`.ot-inline-pivot`, mọi màn hình); đã bỏ inner button trên toolbar.
- Hàng gộp (2026-09-28): `arrange_ot_dialog_rows()` gom DOM thành hàng flex: Nhóm + Tuần, Giờ bắt đầu + Giờ kết thúc
  (không dùng Section Break lồng vì sẽ phá bố cục 2 cột). ≤991px (tablet dọc) xếp 2 cột chồng lên nhau để mỗi hàng
  đủ rộng; ≥992px giữ 2 cột. CSS `inline-block 50%` cũ bị rớt dòng do khoảng trắng giữa phần tử → đã bỏ.
- Mobile (≤767px): dialog full màn hình, footer dính đáy, vùng bấm ≥44px, font input 16px (tránh iOS zoom).

### Overtime Registration Detail (child `ot_employees`)
- `employee`, `employee_name`, `group`, `date`, `begin_time`, `end_time`, `reason`

## Luật kiểm tra (server, `overtime_registration_rules.py`) — 07/12/2026

- `collect_ot_issues(doc, action)` chạy mọi luật, trả danh sách issue
  `{code, level: block|warn, title, rows: [name dòng], row_keys, employee, date, label, message, fix}`;
  `rows[0]` là dòng nhận gợi ý; `fix` ∈ `delete` / `trim` (begin, end) / `maternity_shift`. Dữ liệu
  (ca, ngày lễ, thai sản, phiếu khác, nghỉ phép) nạp theo lô 1 lần (`OTData`).
- `validate()`: giữ khoá phiếu đã sync + phần tự điền (nhóm, người duyệt, lý do chung), rồi
  `throw_blocking_issues` — **1 thông báo** gộp mọi lỗi chặn (tối đa 20 + "... và N lỗi khác").
  Cảnh báo không hiện ở server. Áp dụng cho MỌI đường lưu: form, Data Import, API, Bulk Edit, workflow, job.
- `precheck_ot(doc, preview_rows)` (whitelist): kiểm tra phiếu chưa lưu + các ô dialog sắp thêm
  (name `ot-preview-N`, luôn bị coi là dòng gây lỗi); cần quyền write (phiếu đã có) / create (phiếu mới).
- "HR" = HR Manager, HR User, System Manager, Administrator (`can_edit_synced`).

| Mã | Luật | Mức | Phiếu Mongo | Khi submit |
|---|---|---|---|---|
| R1 | Bắt buộc NV, ngày, giờ bắt đầu, giờ kết thúc | chặn | áp dụng | có |
| R2 | Giờ bắt đầu < giờ kết thúc | chặn | áp dụng | có |
| R3 | NV không tồn tại → dòng bị bỏ khi lưu (`drop_unknown_employees`) | cảnh báo | áp dụng | — |
| R4 | Chồng giờ với dòng khác trong phiếu (gợi ý xoá / cắt) | chặn | áp dụng | có |
| R6 | Ca không cho tăng ca (`allow_overtime = 0`), trừ CN / lễ | chặn | áp dụng | có |
| R7 | Trong giờ làm của ca (chỉ được trước ca / gọn trong nghỉ trưa / sau ca; thai sản hết ca sớm), trừ CN / lễ | chặn | bỏ qua | có |
| R8 | Cùng ngày: tối đa 1 khối trước ca + 1 khối sau ca, mỗi khối liền | chặn | áp dụng | có |
| R9 | Trùng giờ với phiếu khác chưa huỷ, không Rejected (gợi ý xoá / cắt) | chặn | bỏ qua | không |
| R10 | Không liền với tăng ca cùng phía (trước / sau ca) ở phiếu khác | chặn | bỏ qua | không |
| R11 | Giới hạn ngày: 4h T2–T7, 12h CN / lễ, cộng mọi phiếu | chặn | bỏ qua | có |
| R13 | Đã nghỉ việc (ngày ≥ `relieving_date` = ngày bắt đầu nghỉ) / chưa vào làm | chặn | bỏ qua | có |
| R14 | Có đơn nghỉ cả ngày đã duyệt | cảnh báo | bỏ qua | — |
| R15 | **Tạm tắt 07/12/2026** (user yêu cầu; dòng `_Rule("R15", …)` trong `RULES` bị comment — bỏ `# ` để bật lại). Khi bật: > 40h/tháng hoặc > 300h/năm (mọi phiếu, giờ chồng nhau tính 1 lần) | cảnh báo | bỏ qua | — |
| R16 | Lý do chung bắt buộc | chặn | bỏ qua | có |
| R17 | Thai sản: tăng ca bắt đầu đúng giờ hết ca thường → gợi ý lùi giờ (trừ CN / lễ) | cảnh báo | bỏ qua | — |
| R18 | Lùi quá 42 ngày — chỉ HR | chặn | bỏ qua | có |
| R19 | Chuyển Pending cần người duyệt (`validate_approver_for_workflow`) | chặn | — | có |
| R20 | 1 NV chọn 2 ca khác nhau trong cùng ngày | chặn | bỏ qua | có |
| R21 | Ca chọn trong phiếu khác ca HR đã gán → dùng ca HR gán | cảnh báo | bỏ qua | — |
| R22 | Ca chọn chưa có Shift Assignment → HR cần gán, nếu không công tính theo ca mặc định | cảnh báo | bỏ qua | — |

- **R20–R22 và cột `shift_type`** chỉ hoạt động khi bật Attendance Calculation Setting → *Allow Choosing Shift on OT
  Registration* (18/12/2026). Thứ tự lấy ca: Shift Assignment → ca chọn trong phiếu → default_shift → Day; CN luôn là ca
  mặc định. Engine tính công **không** đọc `shift_type`. List → *Shifts to Assign*
  (chỉ Administrator, chưa mở cho HR): xem ca cần gán và tạo Shift Assignment **Draft** cho ngày chưa có.

- Ngày lễ = Holiday List của NV (HRMS `get_holiday_list_assignments` / `resolve_holiday_list_assignment`,
  không có HRMS thì Company.default_holiday_list): lễ được 12h như CN.
- **TEMP — phiếu import từ MongoDB**: `is_legacy_import(doc)` = có dòng chứa "Request number:". Chỉ được
  miễn khi lưu bởi job (`insert/save(ignore_permissions=True)`) hoặc bản đã lưu vốn là phiếu import — gõ
  tay chuỗi này không lách được luật. Bỏ job Mongo → ERP thì xoá các chỗ đánh dấu TEMP.
- Bỏ 2 luật của bản cũ: "dòng đầu phải bắt đầu đúng giờ tan ca" và "1 dòng/ngày" (thay bằng R8 + R10).
- ⚠ Job xoá OT theo khoảng ngày (`network/biometric/resync.py`) cắt dòng phiếu ERP Draft bằng `save()`
  → phần dòng còn lại cũng bị kiểm tra; phiếu nào vi phạm luật mới sẽ báo lỗi trong kết quả job.
- Test: `test_overtime_rules.py` (1 khối/luật, dữ liệu giả, không ghi DB).
- Soát dữ liệu thật (chỉ đọc; chạy trên server sau khi deploy) — số phiếu ERP Draft sẽ bị chặn nếu lưu lại:
  `bench --site <site> execute customize_erpnext.customize_erpnext.doctype.overtime_registration.overtime_registration_rules.audit_saved_registrations`

Cấu hình ca tham chiếu:

| Ca | Giờ | Nghỉ trưa | Cho phép OT |
|----|-----|-----------|-------------|
| Day | 08:00–17:00 | 12:00–13:00 | Có |
| Canteen | 07:00–16:00 | 11:00–12:00 | Có |
| Shift 1 | 06:00–14:00 | – | Không |
| Shift 2 | 14:00–22:00 | – | Không |

Ví dụ R10 (sau ca) khi phiếu khác đã có `17:00–19:00`: thêm `19:00–20:00` ✓; `20:00–21:00` ✗
(hở 19:00–20:00); `19:00–20:00` + `20:00–21:00` trong cùng phiếu ✓ (nối liền qua dòng của phiếu này).

## Kiến trúc: luật 1 mối

- **Server** (`overtime_registration_rules.py`): toàn bộ luật, viết 1 lần.
- **JS** chỉ gửi dòng (`ot_precheck` → `precheck_ot`) và hiển thị issue: dialog (Add Selected, tab
  Danh sách) và form (trước khi lưu). Không luật nào được viết lại ở JS.
- Thông báo đa ngôn ngữ (`_()` / `__()`), kèm nhãn dòng và link tới phiếu liên quan.
