# Quy trình Lương hợp đồng – Hợp đồng lao động – Phụ lục – In tài liệu (TIQN · ERPNext)

Cập nhật: 12/12/2026 · Dành cho: phòng Nhân sự (HR, C&B)

---

## 1. Khái niệm cần biết

| Khái niệm | Là gì |
|---|---|
| **Thang lương** (Salary Scale) | Bảng bậc lương có ngày hiệu lực. Hiện dùng **Salary Scale v1** (hiệu lực từ 01/01/2022, **17 bậc**), áp cho NV có Employee Grade = **Worker**; các grade khác không cần bậc. Mỗi bậc gồm lương cơ bản, phụ cấp kỹ thuật, phụ cấp xăng xe, thưởng chuyên cần. Điều chỉnh thang lương = tạo thang lương mới với ngày hiệu lực mới. |
| **SSA** – Phiếu lương hợp đồng (Salary Structure Assignment) | Lương của 1 nhân viên **kể từ một ngày** (From Date). Mỗi lần đổi lương = **1 SSA mới**, SSA cũ giữ làm lịch sử. |
| Nội dung SSA | Bậc lương · 12 khoản in trên hợp đồng (lương cơ bản, PC kỹ thuật, chức vụ, nhà ở, xăng xe, điện thoại, PCCC, an toàn vệ sinh viên, hỗ trợ công đoạn, thưởng chuyên cần, trách nhiệm, hiệu suất) · **Gross HĐ** (tự cộng) · **Lương đóng BHXH** (tự tính, nhập tay được) · các khoản ngoài HĐ (KPI…) · Lý do thay đổi, Người đề xuất, **Người duyệt**. |
| **Hợp đồng lao động** (Labor Contract) | **1 bản ghi = 1 văn bản giấy.** Số văn bản: `Mã NV-HD` (thử việc), `-HD1` (1 năm), `-HD2` (3 năm), `-HD3` (vô thời hạn). |
| **Phụ lục** | Số `PL-Mã NV-YYMM` (tháng hiệu lực). Có 3 loại: **L** = đổi lương · **C** = đổi chức danh/bộ phận · **LC** = cả hai. |
| **Chuỗi hợp đồng** (cố định) | Thử việc **30 hoặc 60 ngày** (theo *Probation Days* của chức danh) → **1 năm** → **3 năm** → **Vô thời hạn**. Mọi ngày đều tính từ **ngày vào làm (DOJ)**. |
| **Trạng thái văn bản** | **Upcoming** (chưa ký) → **Overdue** (đã quá ngày bắt đầu mà chưa ký) → **Signed** (đã ký). |
| **Employment Type** trên hồ sơ NV | **Tự cập nhật** theo hợp đồng đã ký đang hiệu lực: khi lưu hợp đồng, và mỗi đêm khi hợp đồng ký trước tới ngày bắt đầu. |
| **Kỳ lương** | Từ ngày **26** đến ngày **25** tháng sau. |

## 2. Năm nguyên tắc vàng

1. **SSA luôn có trước.** Hợp đồng, phụ lục và phiếu Promotion/Transfer có đổi lương đều phải gắn **SSA đã Submit**.
2. **Lương in trên hợp đồng lấy từ SSA** gắn với hợp đồng. Hợp đồng đã ký thì lương trên đó **không đổi nữa**.
3. **Chỉ tạo hợp đồng mới trong vòng 30 ngày** trước khi hợp đồng cũ hết hạn. Hợp đồng đầu tiên không bị giới hạn.
4. **Đổi lương = SSA mới.** SSA mới tự nạp lương của SSA trước và hiện bảng so sánh *Trước | Mới | Chênh lệch*. Nếu khác SSA trước thì bắt buộc ghi **Lý do** và **Người duyệt** mới Submit được.
5. **Không huỷ SSA đang gắn hợp đồng đã ký.** Muốn đổi lương thì tạo SSA mới kèm phụ lục.

---

## 3. Quy trình A — Nhân viên mới nhận việc

| Bước | Việc cần làm | Ở đâu |
|---|---|---|
| 1 | Tạo hồ sơ nhân viên: **ngày vào làm**, **chức danh** (chức danh quyết định thử việc 30 hay 60 ngày). NV điền **Phiếu cập nhật thông tin nhân viên** trên trang *Employee Self Update Info* → HR xem, sửa rồi bấm **Sync** vào hồ sơ. | Employee, Employee Self Update Info |
| 2 | Tạo **SSA**: chọn NV, From Date = **ngày vào làm**, chọn **Bậc lương** (các khoản tự điền theo thang lương; sửa khác thang thì chỉ cảnh báo), kiểm tra lương đóng BHXH → **Save → Submit**. Nhiều NV cùng lúc: *Contract Salary Tool* hoặc *Import* file lương (cột Ngày hiệu lực bắt buộc). | Salary Structure Assignment |
| 3 | Trên SSA bấm **Create Labor Contract** → tạo **hợp đồng thử việc** (`-HD`) từ ngày vào làm, gắn sẵn SSA. Cách khác: tạo tay hợp đồng mới → chọn NV là form **tự điền** loại hợp đồng, ngày bắt đầu và ngày kết thúc. | SSA → Labor Contract |
| 4 | **In tài liệu**: Print Contract (trên hợp đồng) hoặc Print Contracts (tick nhiều ở danh sách). Tick ① **Hợp đồng** ② **Thỏa thuận xử lý dữ liệu cá nhân** ③ **Phiếu cập nhật thông tin NV** → bấm **Check Data** → sửa chỗ thiếu → in hoặc tải PDF. Chi tiết ở mục 7. | Labor Contract |
| 5 | NV ký → scan, **tên file bắt đầu bằng số văn bản** (vd `TIQN-2614-HD.pdf`) → **Upload Signed Scans** (đánh Signed luôn) hoặc **Mark as Signed** với ngày ký thực tế. | Labor Contract List |

> Thỏa thuận xử lý dữ liệu cá nhân **chỉ ký 1 lần**, đi kèm hợp đồng thử việc.

## 4. Quy trình B — Hợp đồng sắp hết hạn (tái ký / lên giai đoạn kế tiếp)

| Bước | Việc cần làm |
|---|---|
| 1. Theo dõi | Email **thứ Hai 08:00** liệt kê hợp đồng hết hạn trong 7 ngày tới (đổi số ngày ở *Labor Contract Settings > Remind Days Before Expiry*) và văn bản chưa ký. Xem thêm ở *Labor Contract Report*. |
| 2. Hệ thống tự tạo | Job **00:00 mỗi đêm** tạo **hợp đồng kế tiếp** (Upcoming, bắt đầu ngày sau ngày hết hạn) khi đủ 4 điều kiện: hợp đồng hiện tại **đã ký**, NV **còn làm**, sắp hết hạn (7/14/30 ngày tuỳ loại, tối đa 30 ngày), và **có SSA hiệu lực vào ngày bắt đầu hợp đồng mới**. |
| 3. HR chủ động | Labor Contract List → **Review Expiring Contracts** → khoảng ngày mặc định là tuần hiện tại (đổi được) → **Create Drafts**. Dòng không tạo được có ghi lý do: chưa có SSA, chưa tới 30 ngày, NV nghỉ trước ngày bắt đầu… |
| 4a. Lương giữ nguyên | Hợp đồng mới dùng SSA đang hiệu lực, không phải làm gì thêm. |
| 4b. Lương thay đổi | Tạo **SSA mới**, From Date = ngày bắt đầu hợp đồng mới (tự nạp lương cũ, xem bảng so sánh, ghi Lý do + Người duyệt) → **Submit**. Hợp đồng chưa ký **tự chuyển** sang SSA mới. Hoặc từ SSA bấm **Create Labor Contract** → *Next Contract*. |
| 5. In – ký – scan | In hợp đồng (không cần Thỏa thuận) → ký → scan → **Signed**. Quá ngày bắt đầu mà chưa ký thì hợp đồng tự chuyển **Overdue**. |
| Nhân viên nghỉ việc | NV nghỉ trước ngày hợp đồng mới bắt đầu: hệ thống **không tạo** hợp đồng mới. Hợp đồng lỡ tạo trước đó thì HR tự xoá. |

## 5. Quy trình C — Promotion / Transfer (đổi chức danh, bộ phận; có thể kèm đổi lương)

Trên phiếu có 2 ô: **Create Contract Appendix** (tạo phụ lục) và **Change Salary** (đổi lương).

| Tạo phụ lục | Đổi lương | Kết quả |
|---|---|---|
| ✔ | ✔ | SSA mới + phụ lục **LC** (lương + chức danh) |
| ✔ | ✘ | Phụ lục **C** (chỉ chức danh/bộ phận, lương giữ nguyên) |
| ✘ | ✔ | Chỉ có SSA mới; phụ lục lương tạo sau nếu cần |
| ✘ | ✘ | Chỉ cập nhật hồ sơ và lịch sử công tác |

**Thứ tự thao tác:**
1. Tạo phiếu **nháp**, tick các ô cần thiết.
2. Nếu đổi lương: bấm **Create Salary Assignment**. SSA mới tự nạp lương cũ, From Date = ngày hiệu lực của phiếu, lý do điền sẵn (vd *"Designation: A → B"*). Sửa lương → xem bảng so sánh → **Save → Submit**.
3. Bấm **Create Contract Appendix ngay trên phiếu nháp** để in và ký phụ lục **trước** ngày hiệu lực.
4. Đến ngày hiệu lực: **Submit phiếu**.

**Các chốt chặn:**
- Đổi lương mà SSA chưa Submit → không Submit được phiếu.
- Không tick Change Salary nhưng đã có SSA đổi lương đúng ngày đó → hệ thống yêu cầu tick.
- Phiếu nháp đã có phụ lục → không đổi được NV, ngày hay SSA (phải xoá phụ lục trước).
- Huỷ phiếu: phụ lục chưa ký bị xoá theo; phụ lục **đã ký** thì chặn huỷ.

## 6. Quy trình D — Tăng lương giữa chừng (không đổi chức danh)

1. Tạo **SSA mới**, From Date = ngày hiệu lực (tự nạp lương cũ, ghi Lý do + Người duyệt) → **Submit**.
2. Trên SSA bấm **Create Labor Contract** → hệ thống đề xuất **Phụ lục lương (L)**, ngày hiệu lực = From Date của SSA.
3. In → ký → scan → Signed.

## 7. In tài liệu — Print Contract / Print Contracts

- **Mở:** nút **Print Contract** trên hợp đồng, hoặc tick nhiều văn bản ở danh sách → **Print Contracts**. Chỉ người xem được lương mới in được.
- **Chọn:** *Ngày văn bản* và 3 loại tài liệu:
  - **Hợp đồng / Phụ lục**: mẫu theo loại hợp đồng và ngày hiệu lực.
  - **Thỏa thuận xử lý dữ liệu cá nhân**: chỉ với hợp đồng thử việc. Góc trên ghi **mã NV + họ tên**. *Phụ lục 1 – Danh sách dữ liệu cá nhân* nằm ở trang riêng.
  - **Phiếu cập nhật thông tin nhân viên**: chỉ HR in được, NV phải có phiếu Self Update.
- **Check Data:** kiểm tra trước, không tạo file. Hiện *"Đủ dữ liệu"* hoặc bảng **văn bản nào thiếu gì** (vd chưa gắn SSA, thiếu CCCD, chưa có phiếu Self Update).
- **Trang in sửa được:** HR sửa chữ ngay trên trang rồi bấm **Print** (máy in) hoặc **Download PDF**. In nhiều văn bản thì tải về file ZIP, mỗi văn bản 1 PDF. Chân trang có **"Trang x/y"**.
- **Văn bản thiếu dữ liệu** vẫn để lại trong bảng *Missing* kèm lý do; các văn bản đủ dữ liệu vẫn in bình thường.

## 8. Thang lương — cách dùng

- Mỗi thang lương có **ngày hiệu lực**. SSA tự lấy thang lương đang hiệu lực vào From Date của nó. Thang lương dùng cho NV **Worker**; NV grade khác để trống bậc và nhập thẳng số tiền.
- Chọn **Bậc lương** trên SSA thì các khoản theo thang tự điền. Sửa khác thang **chỉ cảnh báo**, không chặn. SSA được đánh dấu *On Salary Scale* đúng hoặc sai theo đó.
- Báo cáo, lọc và tải Excel lương đều lọc được theo bậc.

## 9. Giai đoạn đầu — số dư đầu kỳ (từ 26/12/2026)

- Công ty chỉ có lương **hiện tại**, không có lịch sử. Hệ thống theo dõi lương và hợp đồng **từ kỳ lương 26/12/2026 trở đi**.
- Mỗi nhân viên đang làm có:
  - **1 SSA đầu kỳ**: hiện là **bản nháp, số liệu mẫu**, ngày hiệu lực = **ngày bắt đầu hợp đồng hiện tại**. HR **sửa lương thật** rồi **Submit**.
  - **1 Hợp đồng đầu kỳ** (*Opening Contract*): hợp đồng đang hiệu lực **hôm nay**, tính theo ngày vào làm, trạng thái **Signed**. Lương trên hợp đồng này **đi theo SSA nháp** cho tới khi SSA được Submit.
- **Cách sửa:** mở từng SSA nháp trên form → nhập lương thật → **Submit**. *Download Contract Salary* (lựa chọn *Current salary*) lấy cả số liệu nháp để HR đối chiếu; *Import* **không** ghi đè SSA nháp (báo lỗi dòng đó).
- **Ưu tiên ngay:** những hợp đồng hết hạn trong 30 ngày tới. HR sửa và Submit SSA trước để gia hạn được. Thông báo lỗi có **link** tới SSA nháp cần Submit.

## 10. Lỗi thường gặp và cách xử lý

| Thông báo | Cách xử lý |
|---|---|
| "No Salary Structure Assignment in force on …" | Chưa có SSA (đã Submit) hiệu lực vào ngày đó → tạo hoặc Submit SSA trước. |
| "A new contract can only be created within 30 days…" | Chưa tới 30 ngày trước khi hợp đồng cũ hết hạn → chờ tới ngày được ghi trong thông báo. |
| "Submit Salary Structure Assignment … first" | SSA đang nháp → Submit SSA. |
| "Draft … already exists for this employee: submit or delete it first." (khi Import) | NV đang có SSA nháp → sửa và Submit SSA đó trên form, không Import. |
| "The salary changes compared with … fill in … before submitting." | Lương khác SSA trước → điền Lý do và Người duyệt. |
| "… cannot be cancelled: signed document(s) …" | SSA đang gắn hợp đồng đã ký → không huỷ; tạo SSA mới kèm phụ lục. |
| "The file name must start with …" | Đổi tên file scan cho bắt đầu bằng số văn bản. |
