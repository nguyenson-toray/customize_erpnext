# Quy trình Lương hợp đồng – Hợp đồng lao động – Phụ lục – In tài liệu 

---

## 1. Khái niệm cần biết

| Khái niệm | Là gì |
|---|---|
| **Thang lương** (Salary Scale) | Bảng bậc lương có ngày hiệu lực. Hiện có **Salary Scale v1** (từ 01/01/2022, **17 bậc**), **chỉ áp cho nhân viên Grade = Worker**. Mỗi bậc gồm lương cơ bản, phụ cấp kỹ thuật, phụ cấp xăng xe, thưởng chuyên cần. Đổi thang = tạo thang lương mới với ngày hiệu lực mới. |
| **SSA** – Phiếu lương hợp đồng (Salary Structure Assignment) | Lương của 1 nhân viên **kể từ một ngày** (From Date). Mỗi lần đổi lương = **1 SSA mới**, SSA cũ giữ làm lịch sử. |
| Nội dung SSA | Bậc lương · 12 khoản in trên hợp đồng (lương cơ bản, PC kỹ thuật, chức vụ, nhà ở, xăng xe, điện thoại, PCCC, an toàn vệ sinh viên, hỗ trợ công đoạn, thưởng chuyên cần, trách nhiệm, hiệu suất) · **Gross HĐ** (tự cộng) · **Lương đóng BHXH** · các khoản ngoài HĐ (KPI…) · Lý do thay đổi, Người đề xuất, Người duyệt. |
| **Lương đóng BHXH** | Tự cộng các khoản được tick **In Insurance Salary** trên *Salary Component* (hiện: lương cơ bản, PC kỹ thuật, chức vụ, PCCC, an toàn vệ sinh viên, hỗ trợ công đoạn, thưởng chuyên cần, thưởng trách nhiệm; **không** gồm nhà ở, xăng xe, điện thoại, thưởng hiệu suất). Chỉ HR Manager đổi được ô tick; đổi chỉ áp cho SSA lưu từ lúc đó. Người có mức đăng ký BHXH khác công thức: tick **Override Insurance Salary** trên SSA rồi nhập tay. |
| **Hợp đồng đầu kỳ** (Opening Contract) | Hợp đồng **đã ký giấy trước khi có hệ thống**, đang hiệu lực khi bắt đầu theo dõi (*Tracking Start Date* = 26/12/2026). Không in, không ký lại; được gắn SSA nháp. Chỉ tạo được bằng công cụ **Initial Contract & SSA** của Administrator (mục 12) — ô *Opening Contract* trên form chỉ đọc. |
| **Hợp đồng lao động** (Labor Contract) | **1 bản ghi = 1 văn bản giấy.** Số văn bản: `Mã NV-HD` (thử việc), `-HD1` (1 năm), `-HD2` (3 năm), `-HD3` (vô thời hạn). |
| **Phụ lục** | Số `PL-Mã NV-YYMM` (tháng hiệu lực). Có 3 loại: **L** = đổi lương · **C** = đổi chức danh/bộ phận · **LC** = cả hai. |
| **Chuỗi hợp đồng** (cố định) | Thử việc **30 hoặc 60 ngày** (theo *Probation Days* của chức danh) → **1 năm** → **3 năm** → **Vô thời hạn**. Mọi ngày đều tính từ **ngày vào làm (DOJ)**. |
| **Trạng thái văn bản** | **Upcoming** (chưa ký) → **Overdue** (đã quá ngày bắt đầu mà chưa ký) → **Signed** (đã ký). Văn bản **Signed bị khoá**: chỉ sửa được *Signed On* và *Scan*. Muốn sửa: chuyển Status về **Upcoming** → **Save** → rồi mới sửa (hệ thống ghi lại người và thời điểm). Hợp đồng đầu kỳ không mở khoá được: sai thì xoá và tạo lại. |
| **Employment Type** trên hồ sơ NV | **Tự cập nhật** theo hợp đồng đã ký đang hiệu lực: khi lưu hợp đồng, và mỗi đêm khi hợp đồng ký trước tới ngày bắt đầu. |
| **Kỳ lương** | Từ ngày **26** đến ngày **25** tháng sau. |

## 2. Nguyên tắc

1. **SSA luôn có trước.** Hợp đồng, phụ lục và phiếu Promotion/Transfer có đổi lương đều phải gắn **SSA đã Submit**.
2. **Lương in trên hợp đồng lấy từ SSA** gắn với hợp đồng. Hợp đồng đã ký thì lương trên đó **không đổi nữa**.
3. **Chỉ tạo hợp đồng mới trong vòng 7 ngày** trước khi hợp đồng cũ hết hạn. Hợp đồng đầu tiên không bị giới hạn.
4. **Đổi lương = SSA mới.** SSA mới tự nạp lương của SSA trước và hiện bảng so sánh *Trước | Mới | Chênh lệch*. Nếu khác SSA trước thì bắt buộc ghi **Lý do** mới Submit được (Người đề xuất / Người duyệt: user bất kỳ, để trống được).
5. **Không huỷ SSA đang gắn hợp đồng đã ký.** Muốn đổi lương thì tạo SSA mới kèm phụ lục.

### Khi nào cần SSA mới, Labor Contract mới?

Hai câu hỏi:
- **Số tiền có đổi không?** (12 khoản lương hoặc lương đóng BH) → có thì tạo **SSA mới**.
- **Lương trên hợp đồng hoặc chức danh có đổi không?** → có thì tạo **Labor Contract** mới:
  - Hợp đồng còn hạn → **Document Type = Appendix**, **Change Type**: **L** = lương, **C** = chức danh, **LC** = cả hai.
  - Hợp đồng đến hạn ký lại → **Document Type = Contract** (loại kế tiếp), gắn luôn SSA lương mới, **không cần Appendix**.

| Tình huống | SSA mới | Labor Contract cần tạo |
|---|---|---|
| Nhân viên mới vào làm | ✔ | **Contract** · 30 Days Probationary Contract |
| Ký lại hợp đồng, lương giữ nguyên | – | **Contract** · loại kế tiếp (1 Year / 3 Year / Indefinite-term) |
| Ký lại hợp đồng, có tăng lương | ✔ (From Date = Start Date của Contract mới) | **Contract** · loại kế tiếp |
| Tăng / giảm lương khi hợp đồng còn hạn | ✔ | **Appendix** · Change Type **L** |
| Đổi chức danh, lương giữ nguyên | – | **Appendix** · Change Type **C** |
| Đổi chức danh và đổi lương | ✔ | **Appendix** · Change Type **LC** |
| Chỉ đổi bộ phận | – | Không tạo |
| Chỉ đổi lương đóng BH | ✔ | Không tạo |

Thiếu Labor Contract cần tạo thì **Contract Compliance Check** báo (*Salary changed without appendix*, *Designation changed without appendix*).

**Giai đoạn đầu — lương còn là SSA nháp mẫu:** Contract kế tiếp và Appendix C (giữ nguyên lương) **vẫn tạo được**, dùng chung SSA nháp của hợp đồng đầu kỳ; sửa SSA nháp thì lương trên các văn bản này cập nhật theo. Nhưng **chưa In và chưa Signed được** (*"SSA-… is still a draft: enter the real salary and submit it before printing."*) cho tới khi HR nhập lương thật và **Submit** SSA.

---

## 3. Quy trình A — Nhân viên mới nhận việc

| Bước | Việc cần làm | Ở đâu |
|---|---|---|
| 1 | Tạo hồ sơ nhân viên: **ngày vào làm**, **chức danh** (chức danh quyết định thử việc 30 hay 60 ngày). NV điền **Phiếu cập nhật thông tin nhân viên** trên trang *Employee Self Update Info* → HR xem, sửa rồi bấm **Sync** vào hồ sơ. | Employee, Employee Self Update Info |
| 2 | Tạo **SSA**: chọn NV, From Date = **ngày vào làm**, chọn **Bậc lương** (các khoản tự điền theo thang lương; sửa khác thang thì chỉ cảnh báo), kiểm tra lương đóng BHXH → **Save → Submit**. Nhiều NV cùng lúc: *Contract Salary Tool* hoặc *Import* file lương (cột Ngày hiệu lực bắt buộc). | Salary Structure Assignment |
| 3 | Trên SSA bấm **Create Labor Contract** → tạo **hợp đồng thử việc** (`-HD`) từ ngày vào làm, gắn sẵn SSA. Cách khác: tạo tay hợp đồng mới → chọn NV là form **tự điền** loại hợp đồng, ngày bắt đầu và ngày kết thúc. (NV vào làm trước 26/12/2026 mà chưa có hợp đồng: báo Administrator chạy *Initial Contract & SSA*.) | SSA → Labor Contract |
| 4 | **In tài liệu**: Print Contract (trên hợp đồng) hoặc Print Contracts (tick nhiều ở danh sách). Tick ① **Hợp đồng** ② **Thỏa thuận xử lý dữ liệu cá nhân** ③ **Phiếu cập nhật thông tin NV** → bấm **Check Data** → sửa chỗ thiếu → in hoặc tải PDF. Chi tiết ở mục 7. | Labor Contract |
| 5 | NV ký → scan, **tên file bắt đầu bằng số văn bản** (vd `TIQN-2614-HD.pdf`) → **Upload Signed Scans** (đánh Signed luôn) hoặc **Mark as Signed** với ngày ký thực tế. | Labor Contract List |

> Thỏa thuận xử lý dữ liệu cá nhân **chỉ ký 1 lần**, đi kèm hợp đồng thử việc.

## 4. Quy trình B — Hợp đồng sắp hết hạn (tái ký / lên giai đoạn kế tiếp)

| Bước | Việc cần làm |
|---|---|
| 1. Theo dõi | Email **thứ Hai 08:00** liệt kê hợp đồng hết hạn trong 7 ngày tới (đổi số ngày ở *Labor Contract Settings > Remind Days Before Expiry*) và văn bản chưa ký. Xem thêm ở *Labor Contract Report*. |
| 2. Hệ thống tự tạo | Job **00:00 mỗi đêm** tạo **hợp đồng kế tiếp** (Upcoming, bắt đầu ngày sau ngày hết hạn) khi đủ 4 điều kiện: hợp đồng hiện tại **đã ký**, NV **còn làm**, sắp hết hạn trong 7 ngày, và **có SSA hiệu lực vào ngày bắt đầu hợp đồng mới**. |
| 3. HR chủ động | Labor Contract List → **Review Expiring Contracts** → khoảng ngày mặc định là tuần hiện tại (đổi được) → **Create Drafts**. Dòng không tạo được có ghi lý do: chưa có SSA, chưa tới 7 ngày, NV nghỉ trước ngày bắt đầu… |
| 4a. Lương giữ nguyên | Hợp đồng mới dùng SSA đang hiệu lực, không phải làm gì thêm. |
| 4b. Lương thay đổi | Tạo **SSA mới**, From Date = ngày bắt đầu hợp đồng mới (tự nạp lương cũ, xem bảng so sánh, ghi Lý do) → **Submit**. Hợp đồng chưa ký **tự chuyển** sang SSA mới. Hoặc từ SSA bấm **Create Labor Contract** → *Next Contract*. |
| 5. In – ký – scan | In hợp đồng (không cần Thỏa thuận) → ký → scan → **Signed**. Quá ngày bắt đầu mà chưa ký thì hợp đồng tự chuyển **Overdue**. |
| Nhân viên nghỉ việc | NV nghỉ trước ngày hợp đồng mới bắt đầu: hệ thống **không tạo** hợp đồng mới. Hợp đồng lỡ tạo trước đó thì HR tự xoá. |

## 5. Quy trình C — Promotion / Transfer (đổi chức danh, bộ phận có thay đổi lương)

Trên phiếu có ô **Change Salary** (đổi lương). Phụ lục cần tạo theo bảng *"Khi nào cần SSA mới, Labor Contract mới?"* (mục 2):

| Phiếu thay đổi | Change Salary | Labor Contract |
|---|---|---|
| Chức danh | ✔ | SSA mới + **Appendix · LC** |
| Chức danh | ✘ | **Appendix · C** (lương giữ nguyên) |
| Chỉ bộ phận | ✔ | SSA mới + **Appendix · LC** |
| Chỉ bộ phận | ✘ | Không tạo — chỉ cập nhật hồ sơ và lịch sử công tác |

**Thứ tự thao tác:**
1. Tạo phiếu **nháp**; đổi lương thì tick **Change Salary**.
2. Nếu đổi lương: bấm **Create Salary Assignment**. SSA mới tự nạp lương cũ, From Date = ngày hiệu lực của phiếu, lý do điền sẵn (vd *"Designation: A → B"*). Sửa lương → xem bảng so sánh → **Save → Submit**.
3. Bấm nút **Create Contract Appendix** trên phiếu nháp để in và ký phụ lục **trước** ngày hiệu lực.
4. Đến ngày hiệu lực: **Submit phiếu** (hệ thống không cho Submit sớm hơn). Để khỏi phải nhớ ngày: tick **Auto Submit on Effective Date** trên phiếu nháp, hệ thống tự Submit lúc 00:20 đúng ngày. Phiếu không tự Submit được (vd SSA chưa Submit) vẫn là nháp, có ghi chú lý do trên phiếu và nằm trong **Contract Compliance Check** (email thứ Hai có dòng tóm tắt số vấn đề) cho tới khi HR xử lý.
5. **Quên bấm Create Contract Appendix?** Khi phiếu được Submit (kể cả Auto Submit), phiếu đổi chức danh hoặc đổi lương mà chưa có phụ lục thì hệ thống **tự tạo** phụ lục (C hoặc LC, trạng thái Upcoming) → HR in và ký ngay. Không tạo được (vd SSA đang hiệu lực còn là nháp) thì phiếu vẫn Submit, phiếu nằm trong **Contract Compliance Check** cho tới khi HR bấm **Create Contract Appendix** trên phiếu.

**Các chốt chặn:**
- Đổi lương mà SSA chưa Submit → không Submit được phiếu.
- Không tick Change Salary nhưng đã có SSA đổi lương đúng ngày đó → hệ thống yêu cầu tick.
- Phiếu nháp đã có phụ lục → không đổi được NV, ngày hay SSA (phải xoá phụ lục trước).
- Huỷ phiếu: phụ lục chưa ký bị xoá theo; phụ lục **đã ký** thì chặn huỷ.

## 6. Quy trình D — Tăng lương giữa chừng (không đổi chức danh)

1. Tạo **SSA mới**, From Date = ngày hiệu lực (tự nạp lương cũ, ghi Lý do) → **Submit**.
2. Trên SSA bấm **Create Labor Contract** → hệ thống đề xuất **Phụ lục lương (L)**, ngày hiệu lực = From Date của SSA.
3. In → ký → scan → Signed.

## 7. In tài liệu — Print Contract / Print Contracts

- **Mở:** nút **Print Contract** trên hợp đồng, hoặc tick nhiều văn bản ở danh sách → **Print Contracts**. Không tick dòng nào thì dialog có ô **Documents** để tìm và chọn nhiều hợp đồng/phụ lục. Chỉ người xem được lương mới in được.
- **Chọn:** *Ngày văn bản* và 3 loại tài liệu:
  - **Hợp đồng / Phụ lục**: mẫu theo loại hợp đồng và ngày hiệu lực. Phụ lục in theo loại: **C** = bổ nhiệm chức danh mới, **L** = bảng lương mới, **LC** = cả hai; luôn ghi số và ngày ký của hợp đồng gốc.
  - **Thỏa thuận xử lý dữ liệu cá nhân**: chỉ với hợp đồng thử việc. Góc trên ghi **mã NV + họ tên**. *Phụ lục 1 – Danh sách dữ liệu cá nhân* nằm ở trang riêng.
  - **Phiếu cập nhật thông tin nhân viên**: chỉ HR in được, NV phải có phiếu Self Update.
- **Check Data:** kiểm tra trước, không tạo file. Hiện *"Đủ dữ liệu"* hoặc bảng **văn bản nào thiếu gì** (vd chưa gắn SSA, thiếu CCCD, chưa có phiếu Self Update).
- **Trang in sửa được:** HR sửa chữ ngay trên trang rồi bấm **Print** (máy in) hoặc **Download PDF**. In nhiều văn bản thì tải về file ZIP, mỗi văn bản 1 PDF.
- **Văn bản thiếu dữ liệu** vẫn để lại trong bảng *Missing* kèm lý do; các văn bản đủ dữ liệu vẫn in bình thường.

## 8. Thang lương — cách dùng

- Tạo mới **Thang lương**  với **ngày hiệu lực** mới nếu có thay đổi. SSA tự lấy thang lương đang hiệu lực vào From Date của nó.
- Chọn **Bậc lương** trên SSA thì các khoản theo thang tự điền. Sửa khác thang **chỉ cảnh báo**, không chặn. SSA được đánh dấu *On Salary Scale* đúng hoặc sai theo đó.
- Báo cáo, lọc và tải Excel lương đều lọc được theo bậc. File *Download Contract Salary* có sẵn sheet **Thang lương**.

## 9. Lỗi thường gặp và cách xử lý

| Thông báo | Cách xử lý |
|---|---|
| "No Salary Structure Assignment in force on …" | Chưa có SSA (đã Submit) hiệu lực vào ngày đó → tạo hoặc Submit SSA trước. |
| "A new contract can only be created within 7 days…" | Chưa tới 7 ngày trước khi hợp đồng cũ hết hạn → chờ tới ngày được ghi trong thông báo. |
| "Submit Salary Structure Assignment … first" | SSA đang nháp → Submit SSA. |
| "The salary changes compared with … fill in … before submitting." | Lương khác SSA trước → điền Lý do. |
| "… cannot be cancelled: signed document(s) …" | SSA đang gắn hợp đồng đã ký → không huỷ; tạo SSA mới kèm phụ lục. |
| "The file name must start with …" | Đổi tên file scan cho bắt đầu bằng số văn bản. |
| "Reason for Salary Change is required…" (Import) | Dòng đổi lương thiếu Lý do → điền cột Reason. |
| "Insurance salary in IS … differs from the rule…" (Import) | Ô IS khác công thức → ghi **1** vào cột IS_Override nếu cố ý, hoặc xoá ô IS. |
| "Opening contracts are created only by … Initial Contract & SSA" | Hợp đồng đầu kỳ không tạo tay được → báo Administrator. |

## 10. Quy trình E — Tăng lương hàng năm (nhiều NV, mỗi người một mức)

1. **Danh sách SSA → Download Contract Salary** (Current salary, lọc NV nếu cần): file có lương hiện tại của từng người (sheet đầu), kèm sheet **Thang lương** và sheet **Ghi chú** hướng dẫn. Import chỉ đọc sheet đầu.
2. Trong file: điền **mức mới cho từng người** (khoản nào cũng sửa được), **Ngày hiệu lực**, **Lý do** (bắt buộc khi đổi lương), **Người đề xuất**, **Người duyệt** (user bất kỳ, không bắt buộc). Dòng không tăng thì để nguyên — khi Import sẽ tự **Skip**. ⚠ Ô lương để trống = 0.
   - Cột **IS** (lương đóng BH) là công thức. Cột **IS_Override** = ô *Override Insurance Salary* trên SSA: ghi **1** để giữ số tự nhập ở IS; **0 hoặc trống** = theo công thức. Người đang override mà tăng lương: số IS **không tự đổi**, sửa lại nếu cần.
3. **Import Contract Salary** → xem trước từng dòng (Gross cũ → mới, chênh lệch, khoản nào đổi, cảnh báo khoản bị về 0) → Import. **Mọi SSA sau Import đều là NHÁP**:
   - **Create**: tạo **SSA nháp mới**.
   - **Update Draft**: NV đang có **SSA nháp** → ghi đè số tiền, ngày, lý do… vào chính SSA nháp đó, **vẫn là nháp** (hợp đồng gắn với nó tự cập nhật lương) → HR kiểm tra rồi **Submit** (danh sách SSA → tick → Actions → Submit). SSA nháp do Promotion/Transfer tạo thì không ghi đè (sửa trên form).
   - **Skip**: không đổi. **Error**: sửa file rồi Import lại.
   - Xong bấm **Open Imported Drafts** → kiểm tra → **Submit** (tick nhiều → Actions → Submit).
4. **Danh sách SSA → Create Labor Contract** (không tick = mọi SSA còn thiếu văn bản): hệ thống đề xuất **phụ lục lương (L)** cho từng người → Create.
5. **Danh sách Labor Contract → tick các phụ lục → Print Contracts** → in cả đợt → ký → Upload Signed Scans / Mark as Signed.
6. Đối chiếu: **Salary Change Report** lọc theo khoảng ngày hiệu lực; **Contract Compliance Check** báo người nào đổi lương mà chưa có phụ lục.

## 11. Báo cáo & Dashboard

| Công cụ | Dùng để | Ai xem |
|---|---|---|
| **Contract Compliance Check** | Danh sách vấn đề cần xử lý, mỗi dòng có "Cần làm gì": không có hợp đồng, hợp đồng đang hiệu lực chưa ký, chưa ký quá 30 ngày, **đổi lương không có phụ lục L**, **đổi chức danh không có phụ lục C**, Employment Type lệch hợp đồng, Signed thiếu scan, Auto Submit lỗi, văn bản gắn SSA nháp. Email thứ Hai có 1 dòng tóm tắt số vấn đề. | HR |
| **Salary Change Report** | Mỗi lần đổi lương: lương cũ → mới, chênh lệch, %, khoản nào đổi, bậc, lý do, người duyệt, nguồn (Promotion / Transfer / tay hoặc Import), phụ lục kèm theo. | Chỉ người xem được lương |
| **Dashboard Labor Contract** | Thẻ số: hợp đồng sắp hết hạn chưa có hợp đồng kế tiếp ký, văn bản chưa ký, văn bản quá hạn (Overdue: đã qua ngày bắt đầu mà chưa ký), SSA nháp còn lại. Số vấn đề tuân thủ xem ở Contract Compliance Check. Biểu đồ: cơ cấu loại hợp đồng, số hợp đồng hết hạn theo tháng, số văn bản ký theo tháng. Không có số tiền. | HR |

> Nhân viên trong **Attendance Calculation Setting > Exclude Employees** (vd giám đốc nhà máy, chuyên gia) không được theo dõi hợp đồng: không tạo, không nhắc, không báo cáo.

## 12. Khởi tạo dữ liệu mẫu — Initial Contract & SSA (chỉ Administrator)

Dùng **một lần** ở giai đoạn đầu để có dữ liệu mẫu cho HR làm theo; **tắt** khi HR đã nhập đủ dữ liệu thật (*Labor Contract Settings > Enable Initial Contract & SSA*).

- **Ở đâu:** Labor Contract List → menu **⋯ → Initial Contract & SSA** (chỉ Administrator thấy, chỉ khi đang bật).
- **Chọn ngày** (mặc định hôm nay): hợp đồng đầu kỳ của mỗi NV = hợp đồng **đang hiệu lực vào ngày đó**, tính từ ngày vào làm.
- **3 lựa chọn:**
  - **Tạo SSA nháp mẫu cho người chưa có** (mặc định): NV chưa có hợp đồng → tạo SSA nháp mẫu (nếu chưa có) rồi tạo hợp đồng. Không xoá gì.
  - **Xoá hết & tạo lại**: xoá hợp đồng đầu kỳ + SSA nháp mẫu rồi tạo lại. **Giữ**: SSA đã Submit, SSA nháp HR đã sửa, NV đã nghỉ, NV đã có văn bản khác. Có file sao lưu.
  - **Chỉ tạo hợp đồng cho người đã có SSA**: không tạo SSA.
- **SSA mẫu:** là **NHÁP**, From Date = ngày bắt đầu hợp đồng, số tiền hợp lý theo **Employee Grade** (Worker = một bậc của thang lương). HR mở từng SSA → nhập lương thật (hoặc Download → sửa → Import, xem mục 10) → **Submit**.

## 13. Tìm ở đâu (sidebar)

| Sidebar | Mục |
|---|---|
| **Payroll** › TIQN | Labor Contract · Labor Contract Template · Labor Contract Settings · Salary Scale · Contract Salary Tool · Contract Salary Report · Salary Change Report · Contract Compliance Check · Labor Contract Report · Labor Contract Timeline · Labor Contract Dashboard |
| **HR Setup** | Labor Contract Dashboard (dưới HR Overview) · Labor Contract (TIQN Employee) · Labor Contract Report, Labor Contract Timeline, Contract Compliance Check (TIQN Reports) |
| **Payroll** | Salary Structure Assignment (danh sách SSA: Download / Import Contract Salary, Create Labor Contract) · Salary Component (ô In Insurance Salary) |
