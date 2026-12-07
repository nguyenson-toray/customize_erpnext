# Hướng dẫn sử dụng Cổng thông tin nhân viên — dành cho HR, C&B

> Bản đọc trên ERP (có ảnh minh hoạ): course LMS **Employee Portal** — `/lms/courses/employee-portal`.
> File này cùng nội dung và cùng thứ tự bài với course đó. Khi sửa thì sửa cả hai cho khớp.
>
> Zalo Mini App **Cổng thông tin nhân viên TIQN** là app chạy trên Zalo để nhân viên xem **phiếu lương** và
> **thông báo** trên điện thoại. Module **Employee Portal** trên ERP là nơi C&B nhập phiếu lương, phát hành, gửi thông
> báo, duyệt nhân viên vào app.
> Tên nút ghi theo giao diện tiếng Anh của ERP, nghĩa tiếng Việt trong ngoặc.

---

## 1. Bắt đầu

### 1.1 Tổng quan & truy cập

**Mở ở đâu:** trang chủ ERP (Desk) → icon **Employee Portal**. Không thấy icon nghĩa là tài khoản chưa có role **CnB**:
báo IT gán role, rồi tải lại trang (**Shift+Ctrl+R**).

**Menu bên trái**

| Menu | Dùng để |
|---|---|
| **Payslip Upload** (Tải phiếu lương) | Tải file mẫu, nhập file lương, phát hành / thu hồi **cả kỳ**. Dùng hằng tháng |
| **Payslip** (Phiếu lương) | Danh sách TIQN Payslip: xem từng phiếu, phát hành / thu hồi **từng phiếu**, in PDF |
| **Payslip Period Summary** (Tổng hợp phiếu lương theo kỳ) | Bao nhiêu phiếu đã phát hành, ai đã xem, ai chưa xem |
| **Payslip Detail** (Chi tiết phiếu lương) | Mọi khoản của mọi phiếu trong kỳ, xuất Excel để đối chiếu |
| **Payslip Structure** (Cấu trúc phiếu lương) | Các khoản lương trên phiếu. Chỉ sửa khi tháng có đổi khoản lương |
| Mini App ▸ **Notification** (Thông báo) | Gửi thông báo cho cả công ty hoặc một số nhân viên |
| Mini App ▸ **Link Request** (Yêu cầu liên kết) | Duyệt nhân viên chưa vào được app |
| Mini App ▸ **Zalo Account** (Tài khoản Zalo) | Xem tài khoản Zalo của nhân viên (C&B chỉ xem) |
| Mini App ▸ **Employee Portal Settings** (Cài đặt Cổng nhân viên) | Cài đặt chung (C&B chỉ xem) |

**Thuật ngữ**
- **Pay Period** (Kỳ lương): kỳ tháng M tính từ **ngày 26 tháng M−1** đến **ngày 25 tháng M**. Ví dụ kỳ 11/2026 =
  26/10 → 25/11/2026.
- **Pay Date** (Ngày trả lương): mặc định **ngày 5** tháng sau kỳ.
- **Draft** (Nháp): phiếu đã nhập vào ERP nhưng chưa phát hành chính thức, nhân viên không thấy.
- **Published** (Đã phát hành): nhân viên thấy trên Mini App.
- **Withdrawn** (Thu hồi): đã phát hành rồi rút lại để sửa; nhân viên không thấy nữa.
- **Final Settlement** (Thanh toán nghỉ việc): phiếu của nhân viên nghỉ việc trong kỳ, trả riêng.

**Việc hằng tháng — tóm tắt**
1. Tháng có đổi khoản lương? Sửa **Payslip Structure** trước (mục 2.1). Không đổi thì bỏ qua.
2. Tải file mẫu, điền số (mục 2.2).
3. Tải file lên, kiểm tra, nhập dạng nháp (mục 2.3).
4. Phát hành, theo dõi ai đã xem (mục 2.4).

Người nghỉ việc trong kỳ: mục 3. Phiếu bị sai: mục 4.1. Nhân viên chưa vào được app: mục 5.2.

---

## 2. Phiếu lương hằng tháng

### 2.1 Payslip Structure — Kiểm tra trước khi tải file mẫu

**Payslip Structure** (Cấu trúc phiếu lương) là danh sách khoản lương trên phiếu: mã, tên tiếng Anh, tên tiếng Việt,
công thức in. File mẫu, Mini App và phiếu in đều theo cấu trúc của kỳ.

**Làm trước khi tải file mẫu** mỗi tháng: tháng có thêm / bớt / đổi khoản lương thì tạo cấu trúc mới (bước 3) rồi mới
tải file mẫu. Kỳ chưa có cấu trúc thì ERP không cho tải file mẫu và không cho tải phiếu lên. Tháng không đổi khoản lương:
bản đang áp dụng tự dùng cho kỳ mới, chuyển sang mục 2.2.

**Mở ở đâu:** icon **Employee Portal** → **Payslip Structure**.

**1. Cách đọc**
- Mỗi bản (tên **PSS-01**, **PSS-02**…) áp dụng từ kỳ ở ô **Valid From Period** cho tới khi có bản kế tiếp.
- Ô **Valid To Period** do ERP tự điền khi có bản mới. Trống = bản đang áp dụng.

**2. Các cột của bảng Lines ảnh hưởng gì**

Mỗi dòng của bảng **Lines** là một dòng trên phiếu lương.

| Cột trong Lines | File Excel (tải mẫu / tải lên) | Mini App Zalo |
|---|---|---|
| **No.** — số thứ tự (1, 1.2, 7.4) | Tiêu đề cột bắt đầu bằng số này; ERP nhận cột theo số, không theo chữ. Thứ tự cột trong file theo No. | Hiện ở đầu dòng. Thứ tự dòng theo No. |
| **English Label** — tên tiếng Anh | Phần chữ sau số trên tiêu đề cột, ví dụ **1.2 Actual Working Days**. Sửa chữ trên file không ảnh hưởng. | Không hiện (chỉ có trên phiếu in, cạnh tên tiếng Việt). |
| **Vietnamese Label** — tên tiếng Việt | Không có trong file. | Tên của dòng, ví dụ **1.2 Số ngày công thực tế làm việc**. |
| **Formula** — chữ công thức | Không có trong file. ERP **không tính** theo công thức: số nào trong file thì hiện số đó. | In trong ngoặc sau tên, ví dụ **3 Lương tháng (c=a+b)**. Trống = không in. |
| **Unit** — VND / Day / Hour | **VND**: cột là số tiền. **Day** / **Hour**: cột là số ngày / số giờ (ví dụ 1.1 Số ngày công chuẩn). | VND: hiện số tiền. Day / Hour: hiện ở cột ĐVT, ví dụ "26 ngày", không có số tiền. |
| **Unit/ĐVT Column** — Day / Hour / trống | Có chọn: file có thêm cột **&lt;No.&gt; Days** / **&lt;No.&gt; Hours** ngay trước cột số tiền, ví dụ **1.2 Days** + **1.2 Actual Working Days**. Chỉ dùng cho dòng Unit = VND. | Dòng hiện cả ĐVT lẫn số tiền, ví dụ "24 ngày" và 6.000.000. |
| **Under Line** — nằm dưới dòng nào | Không ảnh hưởng. | Dòng con thụt vào dưới dòng nhóm. Dòng có dòng con là dòng nhóm: in đậm, luôn hiện kể cả khi 0đ. |
| **Row Type** — Line / Subtotal / Section Total | Không ảnh hưởng: dòng tổng vẫn là 1 cột, C&B tự điền số tổng (ERP không tự cộng). | Subtotal / Section Total in đậm, luôn hiện kể cả khi 0đ (nút "Ẩn khoản 0đ" không ẩn). |
| **Block** — Earnings / Deductions / Attendance… | Dòng **Attendance** (công, giờ tăng ca): khi tải lên, ERP báo lỗi nếu số ngày lớn hơn số ngày của kỳ, số giờ lớn hơn 24 giờ × số ngày. | Chỉ app bản cũ dùng để chia nhóm. App hiện tại hiện một bảng liền theo No. → giữ như bản Duplicate. |
| **Report Column** — dòng này là Basic / Net / OT Hours… | Dòng **Standard Days**: ERP điền sẵn số ngày công chuẩn. | Số **thực lĩnh** lấy từ dòng **Net**. Các giá trị khác chỉ dùng cho report. |

- Phiếu đã nhập giữ **bản sao** các dòng lúc nhập. Sửa Payslip Structure sau đó không đổi phiếu đã có, trừ khi bấm
  **Apply Labels to Payslips** (chỉ đổi tên và chữ công thức, bước 4).
- Thêm / bớt / đổi số một dòng = file mẫu đổi cột: phải tải lại file mẫu của kỳ.
- Trên app, nhân viên bật được nút "Ẩn khoản 0đ": dòng thường bằng 0 bị ẩn, dòng nhóm / dòng tổng vẫn hiện.

**3. Đổi khoản lương từ một kỳ** (ví dụ từ kỳ 12/2026)
1. Mở bản đang áp dụng (ô **Valid To Period** trống) → menu **⋯** → **Duplicate**.
2. Điền **Valid From Period** = **2026-12** (ô này trống sau khi Duplicate, bắt buộc điền).
3. Sửa bảng **Lines**:
   - **Thêm khoản**: thêm dòng, điền **No.** (mã, ví dụ 3.11), **English Label**, **Vietnamese Label**; **Under Line** =
     mã dòng nhóm (ví dụ 3.1). Khoản có số ngày / giờ thì chọn **Unit/ĐVT Column**.
   - **Bỏ khoản**: xoá dòng.
   - **Đổi tên**: sửa **English Label** / **Vietnamese Label**.
   - **Đổi công thức in**: sửa **Formula**. Chữ này chỉ để in, ERP không tính.
4. **Save** → tải file mẫu của kỳ đó sẽ có đúng các cột mới.

Phiếu các kỳ trước giữ nguyên khoản và tên cũ, cả trên app lẫn khi in lại.

**4. Chỉ đổi tên khoản**
- File Excel đã điền vẫn nhập được, không cần tải lại file mẫu: ERP nhận cột theo mã ở đầu tiêu đề.
- Sửa lỗi chính tả tên khoản của phiếu đã phát hành: sửa tên → **Save** → bấm **Apply Labels to Payslips** → xem danh
  sách thay đổi → **Yes**. Số tiền không đổi, không gửi thông báo.

⚠ Lưu ý:
- Bản **đã có phiếu** thì chỉ sửa được tên, công thức in và mô tả. Thêm / xoá dòng hay đổi mã sẽ bị báo lỗi khi
  **Save**: hãy Duplicate thành bản mới cho kỳ sau.
- **Report Column**: cho ERP biết dòng nào là lương cơ bản, tăng ca, tổng, khấu trừ, thực lĩnh, ngày công, giờ tăng ca,
  để đưa số vào report **Payslip Period Summary** và danh sách phiếu. Bắt buộc đúng 1 dòng **Net**; **OT Hours** gắn được
  nhiều dòng (cộng dồn). Duplicate đã giữ sẵn, chỉ gắn lại khi dòng mới thay dòng đang có Report Column.
- Cần đổi khoản ngay ở kỳ đã có phiếu: báo IT hỗ trợ.

### 2.2 Download & Fill — Tải file mẫu & điền số

Mỗi tháng tải file mẫu của đúng kỳ, sau khi đã kiểm tra Payslip Structure (mục 2.1). ERP điền sẵn danh sách nhân viên,
C&B chỉ điền số.

**Mở ở đâu:** icon **Employee Portal** → **Payslip Upload**.

**1. Tải file mẫu**
1. Bấm **Download Template** (Tải xuống mẫu).
2. Để **trống** ô **Resigned Employees Only** (Chỉ nhân viên nghỉ việc).
3. Chọn **Pay Period** (Kỳ lương) → **Download**.

Luôn tải file mẫu **của đúng kỳ**: mỗi kỳ có thể có khoản lương khác nhau.

**2. Trong file có gì**
- Mỗi nhân viên một dòng, có sẵn: STT, kỳ, từ ngày – đến ngày, mã nhân viên, họ tên, chức danh, bộ phận.
- Cột **1.1** (Số ngày công chuẩn) điền sẵn = số ngày của kỳ trừ Chủ nhật (ngày lễ vẫn tính). C&B chỉ cần kiểm tra lại.
- Nhân viên vào làm giữa kỳ: cột **Period From** (Từ ngày) là ngày vào làm.
- File **tự bỏ** những người sau:
  - nghỉ việc trước kỳ hoặc trong kỳ — người nghỉ trong kỳ được tính riêng, xem mục 3;
  - nghỉ thai sản trọn kỳ;
  - có tên trong **Exclude Employees** của Attendance Calculation Setting.

**3. Điền số**
- Mỗi khoản lương là **một cột**. Tiêu đề bắt đầu bằng **mã khoản** giống phiếu giấy (**1.2 …**, **3.2 …**).
- Cột có chữ **Days** / **Hours** là **số ngày / số giờ** (công thực tế, giờ tăng ca…). Cột liền sau là **số tiền**.
- Ô trống = 0. Số tiền ghi số nguyên, không ghi "đ".
- **Không** đổi mã ở đầu tiêu đề. Phần chữ phía sau, thứ tự cột, độ rộng cột sửa thoải mái.
- Cột **Pay Date** để trống = ngày 5 tháng sau.
- Cột **Note** (Ghi chú): ghi chú cho cả phiếu, ví dụ lý do điều chỉnh lương tháng trước. Nhân viên thấy ở cuối phiếu
  trên app và trên phiếu in. Tối đa 1.000 ký tự.
- Cột **No.** (STT) và **Designation** (Chức danh) chỉ để dễ nhìn, ERP không đọc lại.

⚠ Lưu ý:
- Tải file lên lại mà ô **Note** để trống thì ghi chú cũ của phiếu bị xoá.
- Lỡ dùng file mẫu của kỳ khác: ERP sẽ báo lỗi khi tải lên, vì cột không khớp với kỳ.

### 2.3 Upload & Check — Tải lên, kiểm tra & nhập nháp

ERP kiểm tra file trước khi nhập. Phiếu được nhập ở dạng **Draft** (Nháp), nhân viên chưa thấy cho tới khi phát hành.

**Mở ở đâu:** **Payslip Upload** → bảng **1. Upload the salary Excel file**.

**1. Tải file lên**
- Bấm **Upload Excel** → chọn file đã điền.
- ERP hiện kết quả: số dòng, số lỗi, số cảnh báo, kèm danh sách từng dòng có vấn đề.
- Xem ô **… rows**: phải đúng bằng số nhân viên. Lỡ chọn file mẫu **chưa điền số** vẫn nhập được, nhưng mọi phiếu sẽ = 0.

**2. Lỗi (màu đỏ) — phải sửa.** Có lỗi thì không nhập được. Sửa trong Excel rồi tải lên lại. Lỗi hay gặp:
- Mã nhân viên không có trên ERP, hoặc một người có 2 dòng.
- Ô không phải số; ngày nằm ngoài kỳ.
- Phiếu của người đó đã **Published**: thu hồi phiếu đó trước (mục 4.1).
- Cột có mã khoản không thuộc kỳ — thường do dùng nhầm file tháng khác.
- Số vô lý: số ngày / số giờ âm; công hoặc giờ tăng ca lớn hơn số ngày của kỳ.

**3. Cảnh báo (màu cam) — đọc rồi quyết định.** Vẫn nhập được sau khi tick **I have checked the warnings above** (Tôi
đã kiểm tra các cảnh báo ở trên). Cảnh báo hay gặp:
- Tên trong file khác tên trên ERP.
- Thực lĩnh âm.
- Nhân viên đã nghỉ trước kỳ, hoặc nghỉ giữa kỳ — xem mục 3.
- **Overwrites the existing … payslip** (Sẽ ghi đè phiếu đang có): người đó đã có phiếu nháp / đã thu hồi của kỳ. Đọc
  kỹ để không nhập nhầm file đè lên file khác.

ERP **không kiểm công thức** và **không tự sửa số**. Số liệu do C&B quyết, ERP chỉ chặn những số vô lý.

**4. Nhập dạng nháp**
- Bấm **Import … payslips as Draft** (Nhập dạng nháp). Phiếu nháp **chưa** hiện cho nhân viên.
- File Excel tải lên được ERP xoá; ERP không lưu dữ liệu dạng Excel.

**5. Kiểm tra trước khi phát hành**
- Mở vài phiếu trong danh sách **Payslip**: tab **General** (thực lĩnh, công, giờ tăng ca), tab **Detail** (toàn bộ
  khoản, giống phiếu giấy).
- Hoặc mở báo cáo **Payslip Detail** → chọn kỳ → menu **⋯** → **Export** để đối chiếu cả kỳ trên Excel. File này chỉ để
  kiểm tra, không tải lên lại được.

⚠ Lưu ý:
- Luôn nhập qua **Payslip Upload**. **Không** dùng Data Import chung của ERP (đã tắt cho phiếu lương).
- Đầu trang có khung đỏ **Payslip setup**: kỳ đó chưa có Payslip Structure — làm theo mục 2.1.

### 2.4 Publish & Track — Phát hành & theo dõi đã xem

Kiểm tra xong thì phát hành để nhân viên xem phiếu trên Mini App, sau đó theo dõi ai đã xem.

**Mở ở đâu:** **Payslip Upload** → bảng **2. Publish to the Mini App** (Phát hành lên Mini App).

**1. Phát hành cả kỳ**
- Ở dòng của kỳ → bấm **Publish** (Phát hành).
- Nhân viên **thấy phiếu ngay** trên Mini App.
- ERP tự tạo **1 thông báo** "Phiếu lương MM/YYYY đã được phát hành" cho những người có phiếu kỳ đó. Không cần tạo tay.
- Bảng đếm riêng số phiếu **Draft** / **Published** / **Withdrawn** / **Final Settlement** của từng kỳ.

**2. Phiếu bổ sung muộn.** Kỳ đã phát hành, sau đó nhập thêm vài phiếu còn thiếu: bấm **Publish** kỳ đó lần nữa. Chỉ
phiếu mới lên app. Người mới nhận thông báo riêng, người đã có phiếu không nhận lại.

Chỉ muốn phát hành **vài phiếu**, chưa phát hành cả kỳ: xem mục 4.1, bước 2.

**3. Theo dõi nhân viên đã xem**
- Mở báo cáo **Payslip Period Summary** → chọn **Pay Period**. Ô này chỉ có các kỳ đã có phiếu, mở report là tự chọn kỳ
  mới nhất.
- Thẻ tổng phía trên: **Published** · **Viewed** (đã xem) · **Not Viewed** (chưa xem) · **% Viewed** · **Draft** ·
  **Final Settlement** · **Total Net Pay** (tổng thực lĩnh).
- Bộ lọc **Viewed** → chọn **Not Viewed** để có danh sách người **chưa mở** phiếu.
- Trên từng phiếu, ô **First Viewed On** (Xem lần đầu lúc) cho biết lúc nhân viên mở phiếu lần đầu; trống = chưa xem.

**4. Nhân viên báo không thấy phiếu**
1. Phiếu đã **Published** chưa? Phiếu nháp nhân viên không thấy.
2. Đúng kỳ chưa?
3. Nhân viên đã vào được app chưa? Xem mục 5.2.

⚠ Lưu ý: nút **Publish** ở trang này đưa lên app **mọi** phiếu Draft / Withdrawn của kỳ, kể cả phiếu đang thu hồi riêng
để sửa. Sửa xong hết rồi mới bấm.

---

## 3. Nhân viên nghỉ việc — Final Settlement

Người nghỉ việc được thanh toán riêng, không chờ đợt lương tháng. C&B tính và nhập file riêng cho họ.

**Mở ở đâu:** icon **Employee Portal** → **Payslip Upload**.

**1. Trước khi làm: hồ sơ nhân viên**
- **Relieving Date** (Ngày nghỉ việc) là **ngày đầu tiên không đi làm**. Ví dụ ngày nghỉ việc 10/11 thì nhân viên làm tới
  hết 09/11.
- Thông tin nhân viên nghỉ được lấy trong hồ sơ Employee.
- ERP tự đánh dấu phiếu là **Final Settlement** khi ngày nghỉ việc nằm trong kỳ. C&B không cần tick.

**2. Tải file mẫu người nghỉ việc**
1. Bấm **Download Template** → tick **Resigned Employees Only**.
2. Chọn **Pay Period** chứa ngày nghỉ việc. Hai ô **Relieving Date From** / **Relieving Date To** tự điền cả kỳ; thu hẹp
   lại nếu làm theo từng đợt (ví dụ mỗi tuần một file).
3. Bấm **Download**.

Trong file:
- Mỗi người một dòng, xếp theo ngày nghỉ việc. **Period To** (Đến ngày) = ngày làm việc cuối.
- **Pay Date** điền sẵn = ngày nghỉ việc + 14 ngày, sửa được.
- Mỗi file chỉ chứa người nghỉ của **một kỳ**. Ví dụ A nghỉ 20/11 (kỳ 11), B nghỉ 28/11 (kỳ 12): tải 2 file, mỗi lần
  chọn đúng **Pay Period**.

**3. Người nghỉ cuối kỳ được gom vào file tháng**
- Người có ngày nghỉ việc **từ một ngày nhất định đến ngày 25** của kỳ được tính chung trong **file tháng**, trả cùng
  đợt lương tháng. Phiếu vẫn là **Final Settlement**.
- Ngày bắt đầu gom ghi ở dòng mô tả của ô **Resigned Employees Only** trong hộp thoại **Download Template**.
- File người nghỉ việc không có những người này, nên không ai bị tính 2 lần.

**4. Nhập và phát hành**
1. Điền số như file tháng → **Upload Excel** → **Import … payslips as Draft** (mục 2.3).
2. Phát hành:
   - giữa kỳ thường chỉ có phiếu nghỉ việc → bấm **Publish** kỳ đó ở bảng **2. Publish to the Mini App**;
   - nếu đã nhập nháp file tháng của cùng kỳ mà chưa kiểm tra xong → **chỉ phát hành phiếu nghỉ việc**: danh sách
     **Payslip** → tick các phiếu đó → **Actions** → **Publish** (mục 4.1).
3. Phát hành phiếu nghỉ việc **không** tạo thông báo. C&B tự báo cho người nghỉ, ví dụ mở **Zalo Account** của họ → nút
   **Chat on Zalo PC**.

**5. Người nghỉ việc trên Mini App**
- App chuyển sang **chỉ xem** kể từ ngày nghỉ việc, trong số ngày cài ở **Employee Portal Settings** → **Read-only Days
  After Leaving** (hiện là 30 ngày): vẫn xem phiếu lương và thông báo, không tạo đơn, không chat được.
- Hết hạn thì không vào app được nữa. Phiếu phát hành sau hạn này người nghỉ không xem được: in giấy cho họ (mục 4.2).

⚠ Lưu ý: **Resigned on Monthly Template From Day** (trong **Employee Portal Settings**, hiện là **15**): người có ngày
nghỉ việc từ ngày này đến ngày 25 của kỳ nằm trong **file tháng**, trả cùng lương tháng (ngày 5 tháng sau), không có
trong file người nghỉ việc. Ví dụ kỳ 11/2026: nghỉ 10/11 → file người nghỉ, Pay Date 24/11; nghỉ 18/11 → file tháng,
Pay Date 05/12. 0 = tắt: mọi người nghỉ đều làm file riêng. Cần đổi thì báo IT.

---

## 4. Sửa & in phiếu

### 4.1 Corrections — Sửa phiếu sai

Phiếu đã phát hành không sửa trực tiếp được: phải thu hồi trước.

**Mở ở đâu:** **Payslip Upload** (cả kỳ) hoặc danh sách **Payslip** (từng phiếu).

**1. Chọn cách sửa**

| Tình huống | Làm gì |
|---|---|
| Phiếu nháp sai vài số | Mở phiếu → tab **Detail** → sửa số → **Save** |
| Phiếu nháp sai nhiều | Sửa Excel → tải lên lại. Phiếu nháp cùng nhân viên + kỳ được **ghi đè** (ERP cảnh báo từng dòng, tick xác nhận rồi mới nhập) |
| Nhập nhầm cả kỳ | Bấm **Delete Payslips** (Xoá phiếu) ở dòng kỳ đó, rồi nhập lại. Nút này xoá mọi phiếu Draft và Withdrawn của kỳ; phiếu đang Published không bị xoá |
| Vài phiếu đã phát hành bị sai | Thu hồi riêng phiếu đó (bước 2) → sửa → phát hành lại phiếu đó. Người khác vẫn xem bình thường |
| Cả kỳ đã phát hành bị sai | Bấm **Withdraw** (Thu hồi) ở dòng kỳ → sửa Excel, tải lên lại → **Publish** lại |
| Chỉ sai chính tả tên khoản | Không cần thu hồi, dùng **Apply Labels to Payslips** (mục 2.1) |

**2. Phát hành / thu hồi từng phiếu**

**Một phiếu:** mở phiếu → nút **Actions** ở góc trên:
- phiếu **Draft** hoặc **Withdrawn** → **Publish**;
- phiếu **Published** → **Withdraw**.

ERP hỏi lại trước khi làm. Phiếu đang sửa dở thì phải **Save** trước.

**Nhiều phiếu:** danh sách **Payslip** → tick các phiếu → **Actions** → **Publish** hoặc **Withdraw**. Xong, ERP báo đã
làm bao nhiêu phiếu và các phiếu bị bỏ qua (**Skipped**) kèm lý do.

Nhân viên thấy gì:
- Phát hành từng phiếu: người đó thấy phiếu ngay và nhận thông báo riêng (phiếu nghỉ việc thì không có thông báo).
- Thu hồi từng phiếu: chỉ người đó không thấy phiếu nữa. Cuối phiếu ghi lại ai đã thu hồi.
- Mỗi người chỉ thấy **1** thông báo cho mỗi kỳ, không bị trùng.

⚠ Lưu ý:
- Thu hồi **cả kỳ** xoá luôn thông báo của kỳ. Phát hành lại sẽ tạo thông báo mới.
- Nút **Publish** và **Delete Payslips** ở **Payslip Upload** tác động tới **mọi** phiếu Draft / Withdrawn của kỳ, kể cả
  phiếu đang thu hồi riêng để sửa.
- Nhân viên đã xem phiếu trước khi thu hồi thì ô **First Viewed On** vẫn giữ.

### 4.2 Print Payslips — In phiếu lương

In phiếu ra giấy khi cần đưa cho người lao động, ví dụ người nghỉ việc đã hết hạn xem trên app.

**Mở ở đâu:** danh sách **Payslip**, hoặc mở một phiếu.

**1. In một phiếu:** mở phiếu → nút **Download PDF** → tải về file PDF khổ A4.

**2. In nhiều phiếu / cả kỳ**
1. Danh sách **Payslip** → nút **Download PDF**.
2. Ô **Payslips**:
   - **Ticked payslips**: các phiếu đã tick (mặc định khi có tick);
   - **By pay period / employee**: chọn **Pay Period** và lọc theo **một trong ba**: **Employees**, **Sections** hoặc
     **Group**. Bỏ trống cả ba = mọi người. Bỏ trống Pay Period = mọi kỳ của các nhân viên đã chọn.
3. **Status**: mặc định **Published**.
4. **Output**:
   - **ZIP - one PDF per payslip**: mỗi người một file PDF;
   - **One combined PDF**: tất cả trong một file, mỗi người một trang — mở ra bấm in một lần.
5. Bấm **Download**. Cả kỳ khoảng 1.000 phiếu mất khoảng 2 phút; trong lúc chờ đừng đóng trang.

- Phiếu được xếp theo Section → Group → mã nhân viên để phát theo bộ phận cho tiện.
- Tên file: `Kỳ_Section_Group_Mã NV_Họ tên.pdf`.
- Muốn in khổ A5: chọn khổ A5 trong hộp thoại in của máy in.

⚠ Lưu ý:
- Phiếu chưa phát hành (Draft / Withdrawn) in ra có chữ chìm **BẢN NHÁP / DRAFT**: chỉ để kiểm tra.
- Mỗi lần in được ghi lại ở phần lịch sử cuối phiếu.

---

## 5. Mini App — Thông báo, tài khoản & cài đặt

### 5.1 Notification — Thông báo trên Mini App

Ngoài thông báo phiếu lương (ERP tự tạo khi phát hành), C&B có thể gửi thông báo khác cho cả công ty hoặc cho một số
nhân viên. Thông báo chỉ hiện trong Mini App, **không** gửi qua Zalo hay email.

**Mở ở đâu:** icon **Employee Portal** → Mini App → **Notification**.

**1. Tạo thông báo**
1. Bấm **Add TIQN Portal Notification** (thêm mới).
2. Chọn **Audience** (Đối tượng): **All** (Tất cả) = mọi nhân viên; **Employees** (Nhân viên) = chỉ những người chọn ở ô
   **Employees** bên dưới.
3. **Type** (Loại): chọn **GENERAL**.
4. Nhập **Title** (Tiêu đề) và **Body** (Nội dung) → **Save**.

Nhân viên thấy thông báo ngay trên Mini App.

**2. Sửa / xoá**
- Sửa tiêu đề hoặc nội dung rồi **Save**: nhân viên thấy bản mới.
- Xoá thông báo: nhân viên không thấy nữa.

⚠ Lưu ý:
- Thông báo phiếu lương (**PAYSLIP_PUBLISHED**) do ERP tự tạo khi phát hành — không tạo tay, không sửa.
- ERP không lưu từng người đã đọc hay chưa.

### 5.2 Mini App Accounts — Tài khoản nhân viên trên Mini App

Nhân viên đăng nhập Mini App bằng Zalo. App đọc số điện thoại Zalo, rồi tìm hồ sơ Employee có số đó ở ô **Mobile**
(không có thì tìm ở ô **Mobile Zalo**). Tìm thấy thì nhân viên vào được app. Mục này hướng dẫn xử lý khi nhân viên chưa
vào được.

**Mở ở đâu:** icon **Employee Portal** → Mini App → **Link Request** hoặc **Zalo Account**.

- ERP chỉ so **9 số cuối**, nên 0962…, 84962… hay +84 962… đều là một số.
- Một số điện thoại có ở nhiều hồ sơ (ví dụ người nghỉ rồi vào làm lại với mã mới): ERP lấy hồ sơ mới nhất.

**1. Zalo Account — Tài khoản Zalo**

Mỗi người mở app, ERP tự tạo một tài khoản Zalo, kể cả người chưa tìm được hồ sơ. C&B chỉ xem, không sửa. Các ô cần biết:
- **Zalo Name**: tên Zalo. Trống nếu nhân viên chưa cho app xem tên Zalo.
- **Employee**: nhân viên tìm được theo số điện thoại.
- **Phone**: số điện thoại Zalo.
- **Last Sign-in Result** (Kết quả lần đăng nhập gần nhất): xem bảng dưới.
- **First Sign-in** / **Last Sign-in (New Session)**: lần đầu đăng nhập và lần gần nhất phải đăng nhập lại. Mở app khi
  vẫn còn đăng nhập thì ô này không đổi, nên đây **không phải** lần dùng app gần nhất.
- **Followed OA** / **ID by OA**: nhân viên đã quan tâm OA của công ty chưa. App tự ghi.
- Nút **Chat on Zalo PC**: mở Zalo trên máy tính để nhắn tin hoặc gọi cho số này. Máy tính phải cài sẵn Zalo PC.

| Last Sign-in Result | Nghĩa là |
|---|---|
| **ACTIVE** | Vào app bình thường |
| **READ_ONLY** | Đã nghỉ việc, còn được xem app thêm một thời gian. Không tạo đơn được |
| **NOT_FOUND** | Không tìm thấy hồ sơ có số điện thoại này. Nhân viên cần gửi yêu cầu liên kết (bước 2) |
| **NO_PHONE** | Nhân viên chưa cho app đọc số điện thoại (bước 3) |
| **EXPIRED** | Không còn được vào app — đã nghỉ việc quá thời gian được xem, hoặc hồ sơ không còn Active |
| **DISABLED** | Tài khoản đã bị khoá (bước 4) |
| **REVIEW** | Người của Zalo kiểm duyệt app, chỉ thấy dữ liệu mẫu. Bỏ qua |

**2. Link Request — Yêu cầu liên kết**

Nhân viên dùng số Zalo khác số trong hồ sơ thì app không tìm được hồ sơ. Khi đó app cho nhân viên nhập **mã nhân viên
và họ tên** để gửi yêu cầu liên kết. App chỉ gửi khi mã và họ tên đúng với hồ sơ. Yêu cầu hiện ở **Link Request** với
trạng thái **Pending** (chờ duyệt).
1. Mở yêu cầu.
2. 🔴 Bấm **Chat on Zalo PC**, nhắn tin hoặc gọi cho số Zalo đã gửi yêu cầu để chắc chắn đúng là nhân viên đó. Lý do: mã
   và tên nhân viên thì đồng nghiệp ai cũng biết, người khác có thể giả danh để xem lương.
3. Đúng người: bấm **Approve** (Phê duyệt). Nhân viên mở lại app là vào được.
4. Không đúng người: bấm **Reject** (Từ chối) → nhập lý do. Nhân viên thấy lý do trên app.

Đầu phiếu có khung cam **Check Before Approving** là cảnh báo của ERP. Đọc trước khi duyệt.

Những điều cần biết:
- Mỗi tài khoản Zalo chỉ có **1 yêu cầu**. Nhân viên gửi lại thì yêu cầu mới thay yêu cầu cũ và quay về Pending.
- Mỗi ngày gửi tối đa **2 lần**.
- Tìm yêu cầu theo số điện thoại Zalo (số này cũng là mã của yêu cầu).
- Nhân viên gõ nhầm mã của người khác: sửa ô **Employee** trên yêu cầu → **Save**, rồi mới duyệt. Chỉ sửa được khi yêu
  cầu còn Pending.
- Duyệt xong, số Zalo được ghi vào ô **Mobile Zalo** của hồ sơ (thay số cũ nếu có).
- Số Zalo đang là số của nhân viên khác thì ERP không cho duyệt.

**Nhân viên đổi sang Zalo mới.** Mỗi mã nhân viên chỉ gắn với **một** tài khoản Zalo. Nhân viên đổi sang Zalo mới có số
khác số trong hồ sơ, trong khi Zalo cũ vẫn gắn với mã đó, thì app báo *"Mã nhân viên này đã có tài khoản trên ứng dụng.
Vui lòng liên hệ phòng Nhân sự."* và không gửi được yêu cầu. Nhân viên sẽ gọi hoặc nhắn cho C&B.
1. Gọi xác nhận đúng là nhân viên đó.
2. Báo IT khoá tài khoản Zalo cũ (gửi mã nhân viên).
3. Nhân viên mở app bằng Zalo mới và gửi lại yêu cầu. C&B duyệt như trên.

Zalo mới có cùng số điện thoại với hồ sơ thì nhân viên vào thẳng được, không cần làm gì.

**3. Nhân viên không cho app đọc số điện thoại**
- Nhân viên **bắt buộc** phải cho app đọc số điện thoại. Không cho thì không vào được app.
- Hướng dẫn nhân viên: mở lại app → bấm nút cho phép đọc số điện thoại → chọn đồng ý khi Zalo hỏi.
- C&B **không** nhập số điện thoại thay cho nhân viên.

**4. Khoá tài khoản**
- Cần khoá tài khoản của ai (mất điện thoại, nghi bị người khác dùng…): báo IT, kèm mã nhân viên và lý do.
- Người ngoài công ty, hoặc người đã nghỉ việc quá hạn được xem, mở app thì ERP tự khoá (ô **Disabled Automatically**).
  Khi người đó đủ điều kiện (ví dụ vào làm lại) thì tài khoản tự mở.
- Người nghỉ việc được xem app thêm số ngày ở **Employee Portal Settings** → **Read-only Days After Leaving**.

⚠ Lưu ý:
- Chỉ **Approve** sau khi đã gọi hoặc nhắn tin xác nhận đúng người.
- Nhân viên đã nghỉ việc nhưng hồ sơ vẫn để **Status** là Active thì vẫn dùng app đầy đủ. Hãy đổi Status thành **Left**.

### 5.3 Employee Portal Settings — Cài đặt Cổng nhân viên

Cài đặt chung của Cổng nhân viên. HR, C&B **chỉ xem**; cần đổi thì báo IT.

**Mở ở đâu:** icon **Employee Portal** → Mini App → **Employee Portal Settings**.

| Tab | Mục | Ý nghĩa |
|---|---|---|
| Mini App Features | **Pay Day of Month** (Ngày trả lương trong tháng) | Ngày điền sẵn ở cột Pay Date của file mẫu |
| | **Resigned on Monthly Template From Day** | Người nghỉ việc từ ngày này đến ngày 25 của kỳ được tính chung trong file tháng (mục 3, bước 3). 0 = tắt |
| | **Show Zero Lines by Default** (Mặc định hiện dòng 0đ) | Tick = phiếu trên app hiện cả khoản 0đ như phiếu giấy. Nhân viên vẫn bật / tắt được |
| | Các ô bật / tắt tính năng (Payslip, Notifications, Attendance…) | IT bật theo từng giai đoạn triển khai |
| Access | **Read-only Days After Leaving** (Hạn chỉ xem sau nghỉ việc) | Số ngày người nghỉ việc còn được xem app, tính từ ngày nghỉ việc |
| | **History (Months)** (Số tháng dữ liệu) | App chỉ hiện dữ liệu (phiếu lương…) của số tháng gần nhất này, tính cả tháng hiện tại. Trên ERP vẫn xem được hết |
| | **Enable Review Mode** | Dành cho người của Zalo kiểm duyệt app; họ chỉ thấy dữ liệu mẫu. Luôn giữ bật |
| Zalo OA & Chat | **Chat with OA** | Nút chat trên app mở chat với Zalo OA của công ty |
| | **Chat Button Text** | Chữ trên nút chat |
| | **Chat Greeting** (Lời chào soạn sẵn) | Câu có sẵn khi nhân viên bấm chat, ví dụ "Xin chào!, Tôi là [Họ tên] - [Mã nhân viên] - [Nhóm]". ERP thay các thẻ trong ngoặc vuông bằng thông tin của người bấm |
| | **OA Introduction** (Lời giới thiệu OA) | Đoạn giới thiệu hiện ở chỗ mời nhân viên quan tâm OA |
| | **Remind to Follow OA on Every Start** | Người chưa quan tâm OA thấy lời nhắc mỗi lần mở app |

### 5.4 FAQ — Câu hỏi thường gặp

**Nhân viên báo không thấy phiếu?**
1. Phiếu đã Published chưa (nháp thì nhân viên không thấy)?
2. Đúng kỳ chưa?
3. Nhân viên vào được app chưa? Xem mục 5.2.
4. Người nghỉ việc đã quá hạn xem chưa? Quá hạn thì in giấy (mục 4.2).

**Làm sao biết ai đã xem phiếu?** Report **Payslip Period Summary**, lọc **Viewed** = **Not Viewed** để có danh sách
chưa xem. Hoặc ô **First Viewed On** trên từng phiếu.

**Lỡ phát hành nhầm?** Thu hồi ngay: nhầm vài phiếu thì thu hồi từng phiếu, nhầm cả kỳ thì thu hồi kỳ (mục 4.1). Nhân
viên đã xem thì ô First Viewed On vẫn còn ghi.

**Có dùng Data Import của ERP được không?** Không (đã tắt cho phiếu lương). Luôn nhập qua **Payslip Upload**, vì ở đó ERP
kiểm tra lỗi và gắn đúng cấu trúc của kỳ.

**Đổi tên khoản lương có phải tải lại file Excel?** Không. ERP nhận cột theo mã ở đầu tiêu đề (mục 2.1). Chỉ khi thêm /
bớt khoản hoặc đổi mã mới phải tải file mẫu mới.

**Muốn kiểm tra lại số đã nhập cả kỳ?** Report **Payslip Detail** → chọn kỳ → menu **⋯** → **Export** ra Excel.
