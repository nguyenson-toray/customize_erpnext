[TIQN Portal] Yêu cầu cập nhật Mini App theo API contract 1.13.0: thông báo nổi bật trên trang chủ

Làm **tiếp theo** `prompt_miniapp_1.11.md` và `prompt_miniapp_1.12.md` (cùng thư mục). Có thể gộp cả ba vào một bản phát hành.
Tài liệu: `customize_erpnext/employee_portal/API_CONTRACT.md`. Các mục cần đọc:
- §7 `get_home` (field `notice`);
- §13 dòng 1.13.0.

## 0. Nguyên tắc bắt buộc (giữ như 1.11, 1.12)
- KHÔNG được làm hỏng bản Mini App đã phát hành. Server 1.13.0 chỉ THÊM field, bản cũ vẫn chạy.
- Field mới thiếu hoặc `null` (server cũ) thì giữ đúng giao diện hiện tại.
- Review Mode (reviewer Zalo, NV "Nguyễn Văn Mẫu") phải mở được mọi màn như hiện nay.

## 1. `get_home().notice`
- Là văn bản thường do phòng Nhân sự soạn trên ERP, giống nhau cho mọi nhân viên.
  - Có thể có xuống dòng `\n`, tối đa 500 ký tự.
  - Ví dụ hiện tại:
    ```
    Số tiền trên phiếu lương chỉ là minh họa để kiểm tra chức năng. Dữ liệu lương chính thức sẽ được áp dụng cho kỳ lương 12/2026
    ```
- `notice = null` hoặc không có key: **không hiện gì**, không chừa khoảng trống.

## 2. Giao diện
- Đặt ở **đầu trang chủ**, ngay dưới thẻ nhân viên, trên các khối khác.
- Phải **nổi bật**:
  - khung màu nhấn, ví dụ nền vàng nhạt, viền hoặc vạch trái màu cam;
  - biểu tượng ⚠ hoặc ℹ bên trái;
  - chữ đủ tương phản trên nền.
- Hiện toàn bộ nội dung, giữ xuống dòng (`white-space: pre-line`).
  - Không cắt bớt, không cần bấm "Xem thêm".
  - Không render HTML.
- Không có nút đóng: phòng Nhân sự xoá chữ trên ERP thì thông báo tự mất.
- Mỗi lần tải lại trang chủ (`get_home`) thì cập nhật theo giá trị mới.

## 3. Cần test
- `notice` có nội dung: hiện nổi bật ở đầu trang chủ, xuống dòng đúng, văn bản dài 500 ký tự không vỡ layout.
- `notice = null` hoặc thiếu key: trang chủ như bản hiện tại.
- Review Mode: thông báo hiện giống nhân viên thật, mọi màn vẫn mở được.
- Đổi hoặc xoá chữ trên ERP rồi mở lại trang chủ: hiện theo giá trị mới.
