[TIQN Portal] Yêu cầu cập nhật Mini App theo API contract 1.15.0: phiếu thưởng Tết (phiếu đợt chi trả)

## Bối cảnh
Ngoài phiếu lương tháng, phòng Kế toán (C&B) sẽ phát hành **phiếu thưởng Tết** qua Mini App:
- Đợt 1 `TET-2027-1`: chuyển khoản 26/01/2027 (thưởng Tết + tạm ứng lương tháng 01).
- Đợt 2 `TET-2027-2`: chuyển khoản 26/03/2027.

Mỗi đợt là một phiếu riêng, **không thuộc tháng lương nào**. Phiếu có tên riêng, ngày chuyển khoản riêng và khoảng 10 dòng.
Nhân viên vẫn phải **ký xác nhận ĐÚNG / CÓ THẮC MẮC** như phiếu tháng. Server đã chạy 1.15.0 trên production từ 16/12/2026.

Tài liệu: `customize_erpnext/employee_portal/API_CONTRACT.md`. Cần đọc:
- §10.5 Phiếu đợt chi trả (toàn bộ);
- §7 `get_home.payslip_runs_pending` và bảng `type` của `get_notifications` (`PAYSLIP_RUN_PUBLISHED`);
- §10.4 xác nhận phiếu (dùng lại nguyên luồng hiện có);
- §13 dòng 1.15.0.

## 0. Nguyên tắc bắt buộc
- **KHÔNG được làm hỏng bản đang phát hành.** Server chỉ THÊM field, tham số tuỳ chọn và loại thông báo.
- `items` (màn 19) và `latest_payslip` (trang chủ) **vẫn chỉ là phiếu lương tháng**: giữ nguyên code hiện tại.
- Server cũ không trả `runs`, `payslip_runs_pending` hay `run` → coi như không có phiếu thưởng, app chạy y như bây giờ.
- Phiếu tháng và phiếu thưởng **cùng tháng** (01/2027 và `TET-2027-1`) là **hai phiếu riêng**: cache riêng, trạng thái
  "đã xem" riêng, xác nhận riêng, hàng đợi gửi lại riêng. Khoá phiếu thưởng là `run`, **không** phải `period`.
- Review Mode (người duyệt Zalo, nhân viên mẫu "Nguyễn Văn Mẫu") phải làm được toàn bộ luồng mới bằng dữ liệu mẫu.
  Server đã có sẵn phiếu mẫu `TET-<năm>-1`.

## 1. Màn 19: danh sách phiếu
- `get_payslip_periods(year)` trả thêm `runs[]`. Mỗi phần tử **không có số tiền**:
  ```json
  { "run": "TET-2027-1", "title": "Bảng tiền thưởng Tết năm 2027 + Tạm ứng tiền lương tháng 01.2027",
    "period": "2027-01", "pay_date": "2027-01-26", "published_on": "2027-01-21 16:00:00",
    "content_version": "38000af454f6", "is_new": true,
    "response": { "status": null, "can_confirm": true, "needs_action": false, "reminder": null } }
  ```
- `runs` khác rỗng → hiện nhóm **"Phiếu thưởng"** phía trên danh sách tháng. Mỗi thẻ gồm:
  - `title` (có thể dài, cho xuống 2 dòng);
  - "Chuyển khoản dd/mm/yyyy" lấy từ `pay_date`;
  - chấm "mới" khi `is_new`;
  - nhãn trạng thái từ `response`, như thẻ tháng (Đã xác nhận / Có thắc mắc / Cần xác nhận). `response = null` → không hiện nhãn.
- **Không** hiện "Tháng 01/2027" cho phiếu thưởng. `period` chỉ cho biết phiếu thuộc năm nào; server đã lọc theo `year`.
- Bấm thẻ hoặc "con mắt" → mở màn 20 với `run`.

## 2. Màn 20: chi tiết phiếu thưởng
- Gọi `get_payslip(run="TET-2027-1", defer_view=1)`. Gửi `run` thì không cần `period`.
- Cache theo `(run, published_on, content_version)`, tách khỏi cache phiếu tháng.
- Payload **cùng dạng** phiếu tháng (`rows`, `display_label`, `net_pay`, `note`, `response`…). Khác ở các điểm sau:
  ```json
  { "label": "Bảng tiền thưởng Tết năm 2027 + Tạm ứng tiền lương tháng 01.2027",
    "run": { "id": "TET-2027-1",
             "title": "Bảng tiền thưởng Tết năm 2027 + Tạm ứng tiền lương tháng 01.2027",
             "title_en": "TET BONUS 2027 + SALARY ADVANCE JAN 2027",
             "note": "- Thuế thu nhập cá nhân của khoản tiền thưởng này ...\n- Nếu có thắc mắc ..." },
    "period_from": null, "period_to": null, "pay_date": "2027-01-26",
    "employee": { "employee_id": "TIQN-0148", "full_name": "Nguyễn Thái Sơn", "group": "IT",
                  "date_of_joining": "2022-02-15", "...": "..." },
    "rows": [
      { "no": "1",  "display_label": "1 Lương làm cơ sở tính thưởng", "amount": 8000000, "quantity": null },
      { "no": "3",  "display_label": "3 Số ngày làm việc chuẩn", "quantity": 365, "quantity_unit": "DAY", "amount": null },
      { "no": "6",  "display_label": "6 Số ngày tính thưởng Tết (6 = 4 - 5)", "quantity": 365, "quantity_unit": "DAY" },
      { "no": "7",  "display_label": "7 Tiền thưởng (7 = 1 / 3 * 6)", "amount": 8000000 },
      { "no": "10", "display_label": "10 Tổng tiền (10 = 7 - 8 + 9)", "amount": 11000000, "is_header": true }
    ] }
  ```
- Bố cục từ trên xuống, theo mẫu giấy của C&B:
  1. Tiêu đề = `label` (in đậm, cho xuống dòng). Nếu muốn hiện cả tiếng Anh thì đặt `run.title_en` dưới tiêu đề, chữ nhỏ hơn.
  2. Thẻ nhân viên như phiếu tháng, thêm dòng **"Ngày vào công ty: dd/mm/yyyy"** từ `employee.date_of_joining`
     (chỉ khi `run` khác `null` và có ngày).
  3. **Không** hiện dòng kỳ công, vì `period_from` / `period_to` là `null`.
  4. Bảng dòng: dùng nguyên component `rows` hiện có, gồm cả nút ẩn khoản 0đ. Dòng ngày có thể **lớn hơn 31**
     (365 ngày) → hiện đúng số server trả, không giới hạn. Số thứ tự có thể nhảy (không có dòng 2) → không tự đánh số lại.
  5. "Hạn chuyển khoản: dd/mm/yyyy" từ `pay_date`.
  6. Cuối phiếu: `note` riêng của phiếu (nếu có), rồi khung **"Lưu ý"** = `run.note` (giữ xuống dòng `\n`; `null` → không hiện).
- Phiếu tháng có `run = null` → màn 20 giữ nguyên như hiện tại.

## 3. Xác nhận phiếu thưởng
- Dùng lại toàn bộ luồng §10.4: dòng nhắc, nút ĐÚNG ký tay, nút CÓ THẮC MẮC mở chat, hàng đợi gửi lại. Chỉ khác là gửi
  **`run`** thay cho `period` ở `mark_payslip_viewed`, `get_payslip_response`, `confirm_payslip`, `ask_payslip_question`.
- Hàng đợi gửi lại phải lưu kèm `run`. Một bản ghi chờ gửi có `run` → gửi lại với `run`.
- `get_payslip_response` thêm 2 field:
  - `run`: mã đợt (`null` với phiếu tháng).
  - `deadline_at`: `YYYY-MM-DD HH:MM:SS` khi đợt có **giờ** hết hạn. Khác `null` → hiện "Hạn xác nhận: HH:MM dd/mm/yyyy"
    thay cho `deadline`. Hết hạn → ẩn 2 nút như cũ. Lỗi `RESPONSE_CLOSED` hiện nguyên `message`.
- `prompt`, `confirmation.statement`, `chat.message`, `reminder` đã có sẵn **tên đợt**. App chỉ hiện chữ server trả, không ghép.

## 4. Trang chủ
- `get_home.payslip_runs_pending` là mảng phần tử giống `runs[]`: phiếu thưởng **chưa mở**, hoặc đã mở mà còn chờ xác nhận.
  - Có phần tử → thẻ nổi bật **"Bạn có phiếu thưởng mới"**. Nếu phần tử đầu có `response.reminder` thì hiện câu đó.
  - Bấm thẻ: 1 phần tử → màn 20 với `run`; nhiều phần tử → màn 19.
  - `[]`, `null` hoặc thiếu key → không hiện thẻ, không chừa khoảng trống.
- Thẻ "Phiếu lương mới nhất" (`latest_payslip`) giữ nguyên.

## 5. Thông báo (màn 08)
- `type = "PAYSLIP_RUN_PUBLISHED"`, `target = { "screen": "PAYSLIP_RUN", "id": "TET-2027-1" }`, `title` = tên đợt.
  Bấm → màn 20 với `run = target.id`.
- `NOT_FOUND` (C&B đã thu hồi phiếu) → báo "Phiếu không còn", như phiếu tháng.

## 6. Kiểm thử
- **Review Mode:** phiếu mẫu hiện ở màn 19 (nhóm Phiếu thưởng), trang chủ (thẻ) và màn 08 (thông báo). Mở được, ký ĐÚNG
  được, CÓ THẮC MẮC được, mở lại thấy trạng thái đã lưu.
- **Tài khoản thật TIQN-0148:** đã có phiếu **nháp** `TET-2027-1` (số liệu mẫu). Phiếu nháp không hiện trên app; khi đội
  Mini App sẵn sàng test, báo C&B / IT phát hành riêng phiếu này. Chỉ TIQN-0148 nhận thông báo.
- **Bản app cũ trên cùng server:** màn 19, trang chủ, phiếu tháng y như trước. Thông báo phiếu thưởng chỉ hiện chữ, bấm không đi đâu.
- **Cùng tháng:** phiếu tháng 01/2027 và `TET-2027-1` mở, cache, xác nhận độc lập. Xác nhận phiếu này không làm đổi trạng thái phiếu kia.
- **Mất mạng khi ký phiếu thưởng:** hàng đợi gửi lại đúng phiếu thưởng (có `run`), không gửi nhầm sang phiếu tháng.
- **Thu hồi rồi phát hành lại:** `published_on` đổi → app tải lại phiếu và xác nhận lại từ đầu.
