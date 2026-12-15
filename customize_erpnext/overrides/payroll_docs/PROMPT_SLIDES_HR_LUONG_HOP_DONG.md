# Prompt Claude Design — Slide tổng quan "Lương & Hợp đồng lao động" cho HR (bản rút gọn 7 slide)

Tài liệu tham khảo kèm theo (tải lên cùng prompt):
- `overrides/payroll_docs/QUY_TRINH_LUONG_HOP_DONG.md` — quy trình đầy đủ (nguồn chuẩn).
- LMS: course **Module HRMS › Chương 8 — Lương & Hợp đồng lao động** (bài 8-1 … 8-8) — chi tiết từng thao tác.

---

```
NHIỆM VỤ
Thiết kế bộ SLIDE TRÌNH CHIẾU tiếng Việt, khổ NGANG 16:9 (1920 × 1080 px), gồm đúng 7 slide, để đào tạo phòng Nhân sự công ty may TIQN. Mục tiêu: HR hiểu BỨC TRANH TỔNG THỂ và KHÁI NIỆM của quy trình Lương hợp đồng & Hợp đồng lao động trên ERPNext. Đây là slide tổng quan — chi tiết thao tác đã có trên LMS.

QUY TẮC BẮT BUỘC
1. Chỉ dùng đúng chữ trong phần NỘI DUNG bên dưới. KHÔNG tự thêm, diễn giải, tóm tắt lại, dịch hay sửa chữ. Không thêm tiêu đề phụ, khẩu hiệu, số liệu, ví dụ hay chú thích ngoài nội dung.
2. Nếu thiếu chỗ: giảm cỡ chữ hoặc giãn bố cục — KHÔNG cắt bớt nội dung.
3. Mỗi đoạn chữ là MỘT text box riêng, sửa được (không gộp nhiều đoạn vào một box, không chuyển chữ thành ảnh). Tôi sẽ tự sửa chữ sau.
4. Giữ nguyên tên tiếng Anh của nút/màn hình, in đậm: Salary Structure Assignment, Create Labor Contract, Review Expiring Contracts, Print Contract, Check Data, Create Salary Assignment, Create Contract Appendix, Auto Submit on Effective Date, Download Contract Salary, Import Contract Salary, Print Contracts, Contract Compliance Check, Salary Change Report, Labor Contract Dashboard, In Insurance Salary, Override Insurance Salary, Submit, Signed, Upcoming, Overdue, Contract, Appendix.
5. Mỗi slide chia 2 khối (trái / phải hoặc trên / dưới) có tiêu đề khối riêng. Cỡ chữ tối thiểu 18 px cho nội dung, 36 px cho tiêu đề slide.
6. Không dùng ảnh người thật, không logo thương hiệu khác, không ảnh chụp màn hình giả.

PHONG CÁCH
Phẳng, sạch, nhiều khoảng trắng; sơ đồ luồng, mũi tên, số thứ tự, thẻ (card), bảng nhỏ. Màu: xanh dương = quy trình; cam = cảnh báo; xanh lá = đã ký / hoàn tất; xám = ghi chú. Chân trang nhỏ mỗi slide: "Phòng Nhân sự TIQN · Chi tiết: LMS › Module HRMS › Chương 8" và số trang ở góc phải.

NỘI DUNG

SLIDE 1 — TRANG BÌA
Tiêu đề: Lương & Hợp đồng lao động trên ERP
Phụ đề: Tổng quan quy trình cho phòng Nhân sự
Dòng nhỏ: Áp dụng từ kỳ lương 26/12/2026

SLIDE 2 — BỨC TRANH TỔNG THỂ & KHÁI NIỆM
Tiêu đề: Bức tranh tổng thể
Khối trên — sơ đồ luồng 5 khối nối mũi tên:
Thang lương → SSA (lương trên hợp đồng) → Hợp đồng / Phụ lục → In & ký → Theo dõi
Khối dưới — 4 thẻ khái niệm:
- SSA: Lương của 1 nhân viên kể từ một ngày. Đổi lương = 1 SSA mới.
- Thang lương: Salary Scale v1 – 17 bậc – chỉ áp cho Worker.
- Hợp đồng / Phụ lục: 1 bản ghi = 1 văn bản giấy. Phụ lục L = Lương · C = Chức vụ · LC = cả hai.
- Trạng thái: Upcoming → Overdue → Signed (đã ký, bị khoá).

SLIDE 3 — CHUỖI HỢP ĐỒNG & NGUYÊN TẮC
Tiêu đề: Chuỗi hợp đồng & nguyên tắc
Khối trên — dải thời gian 4 chặng:
Thử việc 30/60 ngày → 1 năm → 3 năm → Vô thời hạn
Ghi chú: Tính từ ngày vào làm · Kỳ lương: ngày 26 → ngày 25 tháng sau
Khối dưới — 4 nguyên tắc đánh số:
1. SSA luôn có trước hợp đồng và phụ lục.
2. Lương trên hợp đồng lấy từ SSA; đã ký thì không đổi.
3. Chỉ tạo hợp đồng mới trong 7 ngày trước khi hợp đồng cũ hết hạn.
4. Đổi lương = SSA mới + Lý do.

SLIDE 4 — NHÂN VIÊN MỚI & HỢP ĐỒNG SẮP HẾT HẠN
Tiêu đề: Nhân viên mới · Hợp đồng sắp hết hạn
Khối trái "Nhân viên mới" — 4 bước:
1. Hồ sơ nhân viên + Phiếu cập nhật thông tin
2. SSA từ ngày vào làm → Submit
3. Create Labor Contract → hợp đồng thử việc
4. Print Contract → Check Data → ký → Signed
Khối phải "Hợp đồng sắp hết hạn":
- Email thứ Hai + hệ thống tự tạo hợp đồng kế tiếp
- Review Expiring Contracts → in → ký
- Lương đổi: tạo SSA mới trước
Ghi chú (cam): Quá ngày bắt đầu chưa ký → Overdue

SLIDE 5 — KHI NÀO CẦN GÌ
Tiêu đề: Khi nào cần SSA mới, Labor Contract mới?
Khối trái "Quy tắc" — bảng 3 cột, 8 dòng (tiêu đề cột: Tình huống | SSA mới | Labor Contract cần tạo):
Nhân viên mới vào làm | ✔ | Contract · Thử việc
Ký lại hợp đồng, lương giữ nguyên | – | Contract · loại kế tiếp
Ký lại hợp đồng, có tăng lương | ✔ | Contract · loại kế tiếp
Tăng / giảm lương khi hợp đồng còn hạn | ✔ | Appendix · L
Đổi chức danh, lương giữ nguyên | – | Appendix · C
Đổi chức danh và đổi lương | ✔ | Appendix · LC
Chỉ đổi bộ phận | – | Không tạo
Chỉ đổi lương đóng BH | ✔ | Không tạo
Dòng dưới bảng (2 dòng):
Số tiền đổi → SSA mới.
Lương trên hợp đồng hoặc chức danh đổi → Labor Contract mới: còn hạn → Appendix · đến hạn → Contract.
Khối phải "Cách làm" — 4 thẻ:
1. Appendix C / LC: phiếu Promotion / Transfer → Create Salary Assignment → Create Contract Appendix → Auto Submit on Effective Date
2. Appendix L (1 người): SSA mới → Submit → Create Labor Contract
3. Tăng lương hàng loạt: Download Contract Salary → sửa → Import Contract Salary → Submit → Create Labor Contract
4. Contract kế tiếp: Review Expiring Contracts (SSA mới trước nếu tăng lương)
Ghi chú (xám, dưới khối phải): In tất cả bằng Print Contracts → ký → Signed

SLIDE 6 — IN & KÝ · LƯƠNG ĐÓNG BHXH
Tiêu đề: In & ký · Lương đóng BHXH
Khối trái "In & ký":
- 3 tài liệu: Hợp đồng/Phụ lục · Thỏa thuận dữ liệu cá nhân · Phiếu cập nhật thông tin
- Print Contract → Check Data → In → Ký → Signed
- Ghi chú (cam): Signed bị khoá – sửa thì chuyển Upcoming trước
Khối phải "Lương đóng BHXH":
- Đóng: Lương cơ bản, PC kỹ thuật, chức vụ, PCCC, ATVS, hỗ trợ công đoạn, thưởng chuyên cần, trách nhiệm
- Không đóng: PC nhà ở, xăng xe, điện thoại, thưởng hiệu suất
- Theo ô In Insurance Salary; ngoại lệ: Override Insurance Salary

SLIDE 7 — THEO DÕI & GIAI ĐOẠN ĐẦU
Tiêu đề: Theo dõi · Giai đoạn đầu
Khối trái "Theo dõi":
- Email thứ Hai: hợp đồng sắp hết hạn, văn bản chưa ký
- Contract Compliance Check: việc cần xử lý
- Salary Change Report: lịch sử tăng / giảm lương (chỉ người xem được lương)
- Labor Contract Dashboard: số liệu tổng quan
Khối phải "Giai đoạn đầu – từ 26/12/2026":
- Đã có sẵn: SSA nháp (số mẫu) + hợp đồng đầu kỳ
- HR: nhập lương thật → Submit SSA
- Ưu tiên hợp đồng sắp hết hạn
Dòng cuối, nổi bật: Chi tiết từng thao tác: LMS › Module HRMS › Chương 8 (bài 8-1 → 8-8)

KIỂM TRA TRƯỚC KHI XUẤT
Rà lại từng slide: mọi chữ phải có trong phần NỘI DUNG; chữ nào không có thì xoá. Đủ 7 slide, đúng thứ tự. Xuất được PDF và PPTX.
```
