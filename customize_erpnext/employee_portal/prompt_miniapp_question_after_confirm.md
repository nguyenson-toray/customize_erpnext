[TIQN Portal] Mini App — phiếu lương: đã xác nhận ĐÚNG vẫn bấm CÓ THẮC MẮC được (chỉ sửa giao diện, API 1.14.0 không đổi)

Tài liệu: `customize_erpnext/employee_portal/API_CONTRACT.md` §10.4 (`get_payslip_response`, `ask_payslip_question`).
Nối tiếp prompt 1.14.0 (`prompt_miniapp_1.14.md`) — mọi quy tắc ở đó giữ nguyên.

## 0. Nguyên tắc
- KHÔNG đổi API, KHÔNG thêm endpoint. Server đã cho phép: sau khi xác nhận, `can_question` vẫn `true` (khi còn hạn và có chat).
- Hiện / ẩn nút **chỉ theo** `can_confirm` / `can_question` của server — không tự suy từ `status`.
- `features.payslip_response = false` hoặc `response = null`: không hiện gì mới (như bản hiện tại).

## 1. Server làm gì khi NV đã xác nhận rồi bấm CÓ THẮC MẮC
- `status` đổi `CONFIRMED` → `QUESTIONED`. Xác nhận cũ **hết hiệu lực**: `confirmation.confirmed_on` / `signature_url` = `null`,
  `prompt` hiện lại, `can_confirm = true`.
- Trao đổi xong trong chat → NV mở phiếu, bấm **ĐÚNG** và **ký lại**.

## 2. Màn phiếu lương khi `status = "CONFIRMED"`
- Đầu phiếu giữ như cũ: "Đã xác nhận lúc {confirmation.confirmed_on}" + ảnh chữ ký nhỏ.
- Cuối phiếu (thay cho 2 nút): khi `can_question = true` hiện
  - Dòng hướng dẫn (chữ nhỏ, màu xám đậm, biểu tượng ℹ), đúng chữ:
    **"Bạn đã xác nhận phiếu lương này. Nếu phát hiện chưa đúng, bạn vẫn có thể bấm CÓ THẮC MẮC để trao đổi với phòng Nhân sự."**
  - Nút **CÓ THẮC MẮC**: viền đỏ, chữ đỏ, nền trắng (nhẹ hơn nút đỏ đặc ở trạng thái chưa xác nhận), cao ≥ 48px, cả chiều ngang.
- `can_question = false` (hết hạn / chưa cấu hình chat): không hiện dòng hướng dẫn và nút; nếu `deadline` khác `null` → "Đã hết hạn phản hồi ({deadline dd/mm/yyyy})".

## 3. Bấm CÓ THẮC MẮC khi đã xác nhận → hộp xác nhận trước
- Hộp thoại (bottom sheet), đúng chữ:
  - Tiêu đề: **"Gửi thắc mắc về phiếu lương?"**
  - Nội dung: **"Xác nhận trước đây của bạn sẽ được huỷ. Sau khi trao đổi xong với phòng Nhân sự, bạn mở lại phiếu, bấm ĐÚNG và ký xác nhận lại."**
  - Nút: **"Huỷ"** (xám) · **"Gửi thắc mắc"** (đỏ).
- "Gửi thắc mắc" → làm y như §3 prompt 1.14.0: **mở chat ngay** (`openChat` với `chat` của `get_payslip_response`) + đưa vào hàng đợi
  `ask_payslip_question(...)` (không chờ). Khi quay lại phiếu: gọi lại `get_payslip_response` để hiện trạng thái mới.
- Chưa xác nhận (`status` null / `QUESTIONED`): bấm CÓ THẮC MẮC **không** hiện hộp này (như cũ, mở chat ngay).

## 4. Trạng thái `QUESTIONED` (sau khi thắc mắc)
- Đầu phiếu: nhãn **"Đang thắc mắc"** (đỏ nhạt) + `prompt` của server.
- Ngay trên 2 nút, dòng hướng dẫn đúng chữ:
  **"Bạn đã gửi thắc mắc. Sau khi được giải đáp, bấm ĐÚNG và ký để xác nhận phiếu lương."**
- 2 nút như prompt 1.14.0 (ĐÚNG xanh lá / CÓ THẮC MẮC đỏ) theo `can_confirm` / `can_question`.
- Màn 19 (danh sách kỳ): `QUESTIONED` → nhãn "Đang thắc mắc" (như cũ); `CONFIRMED` → ✓ xanh.

## 5. Cần test
- Đã xác nhận → thấy dòng hướng dẫn + nút CÓ THẮC MẮC viền đỏ; không thấy nút ĐÚNG.
- Bấm CÓ THẮC MẮC → hộp xác nhận; "Huỷ" không làm gì; "Gửi thắc mắc" → chat mở ngay (cả khi mất mạng), lời nhắn có kỳ lương.
- Quay lại phiếu → nhãn "Đang thắc mắc", mất "Đã xác nhận lúc…" và ảnh chữ ký, hiện 2 nút; bấm ĐÚNG → ký lại → "Đã xác nhận lúc …" giờ mới.
- Hết hạn phản hồi (server trả `can_question = false`) → không còn nút, hiện "Đã hết hạn phản hồi (…)".
- Tính năng tắt → như bản hiện tại. Review Mode làm được cả luồng.
