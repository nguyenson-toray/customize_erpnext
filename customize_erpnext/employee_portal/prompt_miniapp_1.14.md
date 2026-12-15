[TIQN Portal] Yêu cầu cập nhật Mini App theo API contract 1.14.0: xác nhận phiếu lương ĐÚNG / CÓ THẮC MẮC

Tài liệu: `customize_erpnext/employee_portal/API_CONTRACT.md`. Các mục cần đọc:
- §10.4 (toàn bộ), §10 `get_payslip_periods` (field `response`), §7 `get_home.latest_payslip.response`;
- §3.3 `client_request_id`, §3.6 thử lại;
- §13 dòng 1.14.0.

## 0. Nguyên tắc bắt buộc
- KHÔNG được làm hỏng bản Mini App đã phát hành. Server 1.14.0 chỉ THÊM field / endpoint / tham số tuỳ chọn.
- `get_config().features.payslip_response = false` (hoặc thiếu key — server cũ): app chạy **y như bản hiện tại**:
  không dòng nhắc, không 2 nút, không thẻ nhắc, gọi `get_payslip` như cũ (KHÔNG gửi `defer_view`).
- Review Mode (reviewer Zalo, NV "Nguyễn Văn Mẫu") phải làm được toàn bộ luồng mới với dữ liệu mẫu.

## 1. Màn phiếu lương (màn 20)
- Mỗi lần mở phiếu: gọi `get_payslip_response(period)` (nhẹ, không có số tiền). KHÔNG lưu kết quả này vào cache phiếu.
- Đầu phiếu: nếu `prompt` khác `null` → hiện nổi bật (khung màu nhấn, biểu tượng ℹ). Đã xác nhận (`status = "CONFIRMED"`):
  hiện "Đã xác nhận lúc {confirmation.confirmed_on}" + ảnh chữ ký nhỏ từ `confirmation.signature_url` (link hết hạn sau
  10 phút — lỗi tải ảnh thì gọi lại `get_payslip_response`).
- Cuối phiếu: 2 nút **tách rời**:
  - **ĐÚNG**: nền xanh lá, hiện khi `can_confirm`.
  - **CÓ THẮC MẮC**: nền đỏ, hiện khi `can_question`.
  - Cách nhau ≥ 16px (hoặc mỗi nút một hàng), cao ≥ 48px, chữ in hoa đậm — tránh bấm nhầm.
  - Cả hai ẩn và `deadline` khác `null` → dòng chữ "Đã hết hạn phản hồi ({deadline dd/mm/yyyy})".

## 2. ĐÚNG → màn ký
- Hiện `confirmation.statement`, ô tick "Tôi xác nhận", khung ký (canvas, nền trong suốt, nét đen ≥ 3px), nút "Ký lại", nút "Gửi".
- "Gửi" chỉ bấm được khi đã tick và khung ký có nét.
- Bấm "Gửi": tạo `client_request_id` (UUID) + `signed_at` = giờ máy (`YYYY-MM-DD HH:MM:SS`), xuất PNG (≤ 300 KB, ≥ 100×50),
  **đưa vào hàng đợi trước**, rồi gọi `confirm_payslip(period, published_on, agreed=1, signature, signed_at, client_request_id)`.
- Trong lúc gửi: "Đang gửi…". Chỉ hiện "Đã xác nhận" khi `ok: true`. Lỗi mạng: "Chưa gửi được, app sẽ tự gửi lại khi có mạng".
- Lỗi `VALIDATION`:
  - `field = "signature"` / `"agreed"`: hiện `message`, cho ký lại (bỏ yêu cầu khỏi hàng đợi).
  - `details.reason = "PAYSLIP_UPDATED"`: phiếu đã được phát hành lại → báo "Phiếu lương đã được cập nhật", xoá cache
    phiếu kỳ đó, tải lại, nhân viên xem và ký lại.
  - `details.reason = "RESPONSE_CLOSED"`: hiện `message`.

## 3. CÓ THẮC MẮC
- **Mở chat ngay**: `openChat({ type: chat.type, id: chat.id, message: chat.message })` với `chat` của `get_payslip_response`.
- Đồng thời (không chờ) đưa vào hàng đợi + gọi `ask_payslip_question(period, published_on, asked_at, client_request_id)`.
- Không có màn trả lời trong app. Sau khi trao đổi xong trong chat, nhân viên tự mở phiếu và bấm ĐÚNG.

## 4. Giờ xem — `defer_view` + `mark_payslip_viewed`
- Khi `features.payslip_response = true`: gọi `get_payslip(period, include_zero=1, defer_view=1)`.
- Phiếu **đã hiện trên màn hình** (kể cả mở từ cache) và kỳ đó chưa báo xem trên máy này → đưa vào hàng đợi
  `mark_payslip_viewed(period, published_on, viewed_at = giờ máy lúc hiện, client_request_id)`.
- `recorded: false, reason: "PAYSLIP_UPDATED"` → bỏ khỏi hàng đợi, tải lại phiếu.

## 5. Hàng đợi gửi lại (dùng chung cho 3 loại yêu cầu trên)
- Lưu trong Zalo storage, theo tài khoản; mỗi mục: endpoint + tham số + `client_request_id` + giờ máy đã ghi.
- Gửi lại khi: mở app, mở màn phiếu, có mạng trở lại. Gửi lại **giữ nguyên** `client_request_id` và giờ máy.
- Xoá mục khi `ok: true`, hoặc lỗi `NOT_FOUND` / `VALIDATION` / `FEATURE_DISABLED`. Giữ lại khi lỗi mạng, `RATE_LIMITED`, 5xx.
- Xoá cả hàng đợi khi `logout` / đổi tài khoản / `SESSION_INVALID` (như cache phiếu).

## 6. Nhắc nhân viên (chỉ khi mở app)
- Trang chủ: `get_home.latest_payslip.response.needs_action = true` → thẻ nhắc nổi bật (dưới thẻ nhân viên / thông báo chung)
  với chữ `response.reminder`; bấm → mở phiếu kỳ đó.
- Màn 19: `items[].response.needs_action = true` → chấm đỏ ở kỳ đó; `status = "CONFIRMED"` → dấu ✓ xanh; `"QUESTIONED"` → nhãn "Đang thắc mắc".
- `response = null` → không hiện gì.

## 7. Cần test
- Tính năng tắt: mọi màn như bản hiện tại; không gọi endpoint mới; không gửi `defer_view`.
- ĐÚNG: ký → "Đã xác nhận lúc …" + ảnh chữ ký; khung trống / chưa tick không gửi được.
- Tắt mạng rồi bấm Gửi: hiện "Chưa gửi được…"; bật mạng / mở lại app → tự gửi, giờ xác nhận = giờ lúc bấm Gửi (không phải lúc có mạng).
- CÓ THẮC MẮC: chat mở ngay kể cả khi mất mạng; lời nhắn có kỳ lương; sau đó ký ĐÚNG lại được.
- Phiếu được phát hành lại khi đang ký: báo "Phiếu lương đã được cập nhật", tải lại phiếu.
- Thẻ nhắc trang chủ: xem phiếu nhưng chưa bấm nút → mở lại app thấy thẻ; bấm ĐÚNG hoặc CÓ THẮC MẮC → thẻ mất.
- Review Mode: làm được cả luồng (ký, thắc mắc, thẻ nhắc), mọi màn khác vẫn mở được.
