# Hướng dẫn cho người điều hành xe

Cập nhật 18/11/2026. Dành cho người điều hành xe trên ERPNext (Desk), có thể kèm Zalo Mini App.

---

## 1. Nắm nhanh

- **Xe và tài xế thuộc công ty đối tác.** TIQN trả tiền theo **số km thực tế của từng chuyến**
  (km kết thúc − km bắt đầu). Vì vậy điều quan trọng nhất là số km của mỗi chuyến phải đúng.
- **Chuyến gán theo XE, không theo người.** Chọn xe là đủ: hệ thống tự hiện tài xế của xe đó.
  Đổi tài xế của một xe thì mọi chuyến của xe đó hiện ngay tài xế mới.
- **Xếp xe = duyệt.** Không có bước "Duyệt" riêng: bấm **Xếp xe** cho một yêu cầu là yêu cầu đó
  đã được duyệt.
- **Chuyến cố định do hệ thống tự tạo, khoảng 15 phút trước giờ chạy.** Lúc 8 giờ sáng sẽ chưa
  thấy chuyến chiều. Không phải lỗi, không cần tạo tay.

### Đội xe hiện tại

| Xe | Biển số | Loại | Chỗ |
|---|---|---|---|
| Bus 1 | 76H 052.14 | Bus | 16 |
| Bus 2 | 76H 052.16 | Bus | 16 |
| Kia | 76H 058.34 | MPV | 7 |

### Quyền cần có

Tài khoản ERPNext của người điều hành phải có role **Vehicle Manager**. Thiếu role này thì
không mở được trang điều hành và các danh sách xe. Nhờ quản trị hệ thống gán.

### Vào đâu

Sidebar **Quản lý xe**:

| Mục | Dùng để |
|---|---|
| **Điều hành xe** | Màn hình làm việc hằng ngày (mục 2). |
| **Chuyến xe** | Danh sách và form chi tiết từng chuyến. |
| **Yêu cầu xe** | Mọi yêu cầu, mọi trạng thái. |
| **Phân vai Zalo** | Ai dùng Mini App với vai trò gì (mục 7). |
| **Phương tiện** (xe) / **Lịch chuyến cố định** | Danh mục xe và lịch đưa đón cố định (mục 5, 6). |
| **Vehicle KM Report** | Báo cáo km để đối soát với đối tác (mục 8). |

---

## 2. Màn hình "Điều hành xe"

```
┌ 🚌 Điều hành xe  [🛠 Đổi trạng thái xe]              [ngày] ⟳ tự làm mới sau 30s ┐
│ [Chờ duyệt] [Đã xếp xe] [Đang chạy] [Hoàn thành]   [Bus 1] [Bus 2] [Kia]         │
├──────────────────────────────────────────────────────────┬───────────────────────┤
│ 📋 Chuyến                               [+ Tạo chuyến]   │ ⏳ Chờ duyệt (n)      │
│  Bus 1          │  Bus 2          │  Kia                 │  thẻ yêu cầu …        │
│  thẻ chuyến …   │  thẻ chuyến …   │  thẻ chuyến …        │  [Xếp xe] [Từ chối]   │
└──────────────────────────────────────────────────────────┴───────────────────────┘
```

- **Ngày** (góc phải): chọn ngày muốn xem. Trang tự làm mới mỗi 30 giây. Bấm ⟳ để làm mới ngay.
- **4 ô số liệu** (bấm vào ô nào thì lọc danh sách theo ô đó):

  | Ô | Đếm gì |
  |---|---|
  | **Chờ duyệt** | Yêu cầu chưa xử lý, **mọi ngày** (yêu cầu hôm qua chưa ai trả lời vẫn còn đây) |
  | **Đã xếp xe** | Chuyến chưa chạy của ngày đang xem |
  | **Đang chạy** | Chuyến tài xế đã check-in, chưa check-out |
  | **Hoàn thành** | Chuyến đã check-out (không tính chuyến hủy) |

- **Thẻ xe**: xanh lá = đang đỗ, xanh dương kèm giờ = đã xếp chuyến trong ngày, cam = đang chạy,
  xám = không sẵn sàng. Bấm vào xe đang bận để lọc danh sách chuyến theo xe đó, bấm lần nữa để bỏ lọc.
- **Danh sách chuyến**: mỗi xe một cột, đọc dọc là biết hôm nay xe đó chạy những gì. Mỗi thẻ có
  giờ, trạng thái, tuyến, tài xế, km và 2 nút **Chi tiết** (mở form chuyến), **Hủy chuyến**.
- **Cột Chờ duyệt**: yêu cầu xếp theo giờ cần xe, sớm nhất ở trên.

### Trạng thái chuyến

| Nhãn | Nghĩa |
|---|---|
| **Chờ chạy** | Đã tạo, tài xế chưa nhận |
| **Đã xác nhận** | Tài xế đã nhận chuyến |
| **Đang chạy** | Tài xế đã check-in (nhập km bắt đầu) |
| **Hoàn thành** | Tài xế đã check-out (nhập km kết thúc) |
| **Đã hủy** | Đã hủy, kèm lý do |
| **Đổi tuyến** (đỏ) | Tuyến đã đổi khi xe đang chạy, tài xế chưa bấm xác nhận đã biết |

Trạng thái chỉ đi **một chiều**: không đưa được chuyến đã hoàn thành về đang chạy, hay chuyến đã
hủy về chờ chạy. Hủy nhầm thì tạo chuyến mới.

---

## 3. Xử lý yêu cầu xe

Nhân viên gửi yêu cầu từ Zalo Mini App. Thẻ yêu cầu cho biết:

```
CÒN 3 GIỜ 58 PHÚT                      18:29     ← còn bao lâu tới giờ cần xe
🔗 Nguyễn Văn An  EMP001  👤 3                   ← ai, mấy người đi
Toray VSIP → Sân bay Chu Lai                     ← đi đâu
Họp với UBND                                     ← để làm gì
[ Xếp xe ] [ Từ chối ]
```

- Màu dòng đầu: **hổ phách** = bình thường, **cam** = còn ≤ 10 phút, **đỏ** = đã quá giờ.
- 🔗 = có yêu cầu khác cùng tuyến, lệch ≤ 30 phút, nên **cân nhắc cho đi chung một xe**.
- Rê chuột lên thẻ để xem ghi chú.
- Để ý **số người**: Kia chỉ 7 chỗ.

### Xếp xe cho một yêu cầu

1. Bấm **Xếp xe**.
2. Chọn cách xếp:
   - **Tạo chuyến mới** (mặc định): chỉ cần chọn **xe**. Ngày, giờ, điểm đi, điểm đến tự lấy
     theo yêu cầu, tài xế hiện ra để kiểm tra. Có thể sửa giờ nếu đã thoả thuận lại.
   - **Ghép vào chuyến đã có**: chọn một chuyến đang mở cùng ngày (khi người này đi chung xe
     với chuyến có sẵn).
3. Bấm **Xếp xe**. Yêu cầu chuyển sang **Đã xếp xe**, người yêu cầu thấy ngay trên Mini App.

### Gom nhiều yêu cầu vào một chuyến

1. Bấm **+ Tạo chuyến** → chọn **Từ yêu cầu chờ duyệt**.
2. Tick các yêu cầu đi chung (dòng có 🔗 là gợi ý của hệ thống; dòng đỏ/cam là quá giờ/sắp tới giờ).
3. Điểm đi, điểm đến, ngày, giờ tự điền theo yêu cầu **sớm nhất** trong nhóm. Chọn xe.
4. Bấm **Tạo chuyến**. Mọi yêu cầu đã tick cùng sang **Đã xếp xe**.

Nếu các yêu cầu có điểm đến khác nhau, chuyến lấy một điểm đến chính. Các điểm đến phụ được
ghi vào **Ghi chú điều hành** của chuyến để tài xế đọc.

### Từ chối

Bấm **Từ chối**, nhập **lý do** (bắt buộc). Người yêu cầu thấy lý do trên Mini App.

> Phân biệt: **Từ chối** là điều hành không đáp ứng. **Đã hủy** là người yêu cầu tự rút trên
> Mini App. Báo cáo tách riêng hai loại này.

### Người yêu cầu sửa nội dung

Người yêu cầu chỉ sửa được giờ, tuyến, số người khi yêu cầu **còn chờ duyệt**. Đã xếp xe rồi mà
cần đổi thì họ liên hệ điều hành, điều hành sửa trên chuyến (mục 4).

---

## 4. Quản lý chuyến

### Tạo chuyến không có yêu cầu

**+ Tạo chuyến** → **Chuyến mới hoàn toàn**: chọn xe, điểm đi, điểm đến, ngày, giờ. Dùng cho việc
phát sinh mà không ai gửi yêu cầu trước.

### Hủy chuyến

Bấm **Hủy chuyến** trên thẻ, nhập **lý do**. Chuyến đã hoàn thành không hủy được.

⚠ **Hủy chuyến có chở người yêu cầu:** các yêu cầu đó chuyển về trạng thái **Đã duyệt** và
**không quay lại cột Chờ duyệt**. Để không bỏ sót người:
1. Vào **Yêu cầu xe**, lọc Trạng thái = **approved** (Đã duyệt).
2. Báo lại người yêu cầu, hoặc xếp lại cho họ trên Zalo Mini App.

### Đổi tuyến, đổi giờ, đổi xe

Bấm **Chi tiết** để mở form chuyến, sửa rồi **Lưu**.

- **Đổi xe**: chọn xe khác. Tài xế của xe mới thấy chuyến. Tài xế xe cũ không còn thấy.
- **Đổi tuyến khi xe đang chạy**: thẻ chuyến hiện nhãn đỏ **Đổi tuyến** cho tới khi tài xế bấm xác
  nhận trên Mini App. Nên gọi điện cho tài xế, đừng chỉ dựa vào nhãn.
- **Ghi chú điều hành**: lời nhắn cho tài xế (đón thêm ai, ghé đâu…).

### Xe không chạy được

Bấm **🛠 Đổi trạng thái xe** → chọn xe → **Không sẵn sàng**. Khi xe chạy lại thì đặt về
**Đang đỗ**.

- Hệ thống **không** tự kéo xe "Không sẵn sàng" về "Sẵn sàng", kể cả khi một chuyến cũ kết thúc.
- Trạng thái **Đang chạy** của xe do hệ thống tự đặt, không chọn tay được.
- Đặt "Không sẵn sàng" **không** tự dời chuyến đã tạo. Chuyến đã có của xe đó phải mở **Chi tiết**
  và đổi sang xe khác (hoặc hủy).

### Số km

Tài xế nhập km bắt đầu (check-in) và km kết thúc (check-out), kèm ảnh đồng hồ, trên Mini App.
Hệ thống chặn:

| Lỗi | Nghĩa |
|---|---|
| Km kết thúc ≤ km bắt đầu | Gõ nhầm số. Đối chiếu ảnh đồng hồ. |
| Km bắt đầu nhỏ hơn km kết thúc của chuyến trước **cùng xe, cùng ngày** | Hai chuyến khai trùng một đoạn đường, tức **trả tiền hai lần**. Xem lại cả hai chuyến. |

Km bắt đầu **lớn hơn** km kết thúc chuyến trước là **bình thường**: xe chạy việc riêng của đối tác
giữa hai chuyến, TIQN không trả đoạn đó.

Sửa km sai: mở **Chi tiết**, sửa **KM đầu / KM cuối**, đối chiếu ảnh đính kèm, **Lưu**. Tổng km
tự tính lại.

---

## 5. Chuyến đưa đón cố định

Danh sách ở **Lịch chuyến cố định**. Hệ thống tự tạo chuyến từ các lịch **Đang hoạt động** vào
những ngày có trong **Ngày trong tuần**, khoảng **15 phút trước giờ xuất phát**. Tài xế cũng có thể
tự bấm tạo sớm trên Mini App. Tạo sớm hay tạo tự động thì mỗi lịch cũng chỉ có **một** chuyến mỗi ngày.

### Lịch hiện tại (thứ Hai – thứ Bảy)

| Lịch | Xe | Giờ | Tuyến |
|---|---|---|---|
| FST-001 / 002 | Bus 1 | 06:30 / 17:15 | Vincom ↔ Công ty Toray |
| FST-003 / 004 | Bus 2 | 06:30 / 17:15 | Dốc Sỏi ↔ Công ty Toray |
| FST-005 / 006 | Kia | 06:30 / 17:15 | Vincom ↔ Công ty Toray |
| FST-007 | Bus 1 | 09:00, về 16:00 | Công ty Toray → Tịnh Khê → Công ty Toray, **luân phiên tuần** với FST-008 (mục 6) |
| FST-008 | Bus 2 | 09:00, về 16:00 | Công ty Toray → Tịnh Khê → Công ty Toray, **luân phiên tuần** với FST-007 (mục 6) |

### Các việc thường gặp

| Muốn | Làm |
|---|---|
| Đổi giờ chạy | Sửa **Giờ xuất phát** trên lịch. Áp dụng từ chuyến tạo kế tiếp. Chuyến đã tạo thì sửa trên chuyến. |
| Thêm/bớt ngày chạy | Sửa **Ngày trong tuần** (tên ngày tiếng Anh, cách nhau dấu phẩy: `Monday,Tuesday,…`). Để trống = chạy mọi ngày, kể cả Chủ nhật. |
| Nghỉ một ngày (lễ) | Khi chuyến hiện ra (≈ 15 phút trước giờ chạy), bấm **Hủy chuyến**, lý do "Nghỉ lễ". Hoặc bỏ tick **Đang hoạt động** từ hôm trước, **nhớ tick lại** sau ngày nghỉ. |
| Nghỉ dài (Tết) | Bỏ tick **Đang hoạt động** mọi lịch, tick lại ngày đi làm lại. |
| Hôm nay đổi xe cho một chuyến cố định | Mở **Chi tiết** chuyến đó, đổi xe. Hệ thống không tạo lại chuyến cho xe cũ. |
| Đổi hẳn xe chạy một tuyến | Sửa **Phương tiện** trên lịch. |

Thường không cần thay đổi **Mẫu tên chuyến** và **Số chuyến**.

---

## 6. Tuyến Tịnh Khê: Bus 1 và Bus 2 luân phiên theo tuần

Mỗi tuần (thứ Hai – thứ Bảy) **một** xe chạy Công ty Toray → Tịnh Khê lúc **09:00**, về công ty khoảng
**16:00**. Tuần sau đổi sang xe kia.

### Lượt sắp tới

| Tuần (thứ Hai) | Xe chạy Tịnh Khê |
|---|---|
| 16/11/2026 | Bus 1 |
| 23/11/2026 | Bus 2 |
| 30/11/2026 | Bus 1 |
| 07/12/2026 | Bus 2 |
| 14/12/2026 | Bus 1 |
| 21/12/2026 | Bus 2 |
| 28/12/2026 | Bus 1 |
| 04/01/2027 | Bus 2 |

Cứ thế xen kẽ. Hệ thống đếm theo tuần lịch thật, nên qua năm mới vẫn đúng lượt.

### Cách hệ thống biết tới lượt ai

Hai lịch FST-007 (Bus 1) và FST-008 (Bus 2) cùng có:
- **Lặp mỗi (tuần)** = 2: cách một tuần chạy một tuần.
- **Tuần bắt đầu luân phiên**: tuần chạy đầu tiên của xe đó. Bus 1 = 16/11/2026, Bus 2 = 23/11/2026.
  Chọn ngày nào trong tuần thì hệ thống cũng tự lưu thành thứ Hai của tuần đó.

Trong tuần không phải lượt, tài xế xe đó **không thấy** lịch Tịnh Khê trên Mini App và cũng không
tạo được chuyến đó.

### ⚠ Lưu ý khi xếp xe

Xe chạy Tịnh Khê **vắng mặt từ 09:00 tới khoảng 16:00**. Hệ thống **không chặn** việc xếp thêm chuyến
cho xe đó trong khung giờ này. Xem bảng lượt ở trên trước khi xếp Bus 1/Bus 2 cho yêu cầu ban ngày.
Chuyến đưa đón 06:30 và 17:15 của xe đó vẫn chạy bình thường.

### Các việc thường gặp

| Muốn | Làm |
|---|---|
| **Một ngày** đổi xe (xe đến lượt bị hỏng) | Mở **Chi tiết** chuyến Tịnh Khê hôm đó, đổi sang xe kia. Lượt các tuần sau không đổi. |
| **Đổi lượt từ một tuần trở đi** (ví dụ tuần 30/11 muốn Bus 2 chạy) | Sửa **cả hai** lịch: FST-008 (Bus 2) **Tuần bắt đầu luân phiên** = 30/11/2026, FST-007 (Bus 1) = 07/12/2026. |
| Nghỉ Tết vài tuần | Bỏ tick **Đang hoạt động** của FST-007 và FST-008, tick lại khi chạy lại. Lượt vẫn tính theo lịch: sau nghỉ là xe của tuần đó theo bảng trên, **không** phải "xe chưa chạy ở tuần trước Tết". Muốn khác thì đổi lượt như dòng trên. |
| Đổi giờ đi | Sửa **Giờ xuất phát** trên **cả hai** lịch. Giờ về 16:00 chỉ nằm trong tên lịch, đổi thì sửa luôn **Tên Lịch trình**. |
| Thêm xe thứ 3 vào luân phiên | Ba lịch, mỗi lịch **Lặp mỗi (tuần)** = 3, ba **Tuần bắt đầu** liền nhau. Nhờ quản trị hỗ trợ lần đầu. |

🔴 **Luôn sửa cả hai lịch cùng lúc.** Chỉ sửa một lịch thì sẽ có tuần cả hai xe cùng chạy Tịnh Khê,
hoặc tuần không xe nào chạy.

---

## 7. Tài khoản Zalo (Phân vai Zalo)

Ai mở Mini App lần đầu cũng có một dòng ở **Phân vai Zalo** với vai trò **requester** (người yêu cầu).
Điều hành nâng vai trò khi cần:

| Vai trò | Làm gì trên Mini App | Cần điền |
|---|---|---|
| **requester** | Gửi, theo dõi, tự hủy yêu cầu | Không |
| **driver** | Xem chuyến của xe mình, nhận chuyến, check-in/check-out km | **Phương tiện** |
| **dispatcher** | Điều hành trên Mini App như trên Desk | Không |

Các ô cần biết:
- **Tên Hiển thị**: tên in trên mọi chuyến (ví dụ "Mr. Lương"). Tên Zalo thật lưu riêng ở **Zalo Name**.
- **Điều hành chính** (chỉ với dispatcher): người nhận tin nhắn khi tài xế/nhân viên bấm nút chat với điều
  hành trên Mini App. Chỉ một người được tick, tick người mới thì người cũ tự bỏ tick.
- **Tổ trưởng**: hiện thêm tab Báo cáo trên Mini App.
- **Đã tắt**: chặn tài khoản dùng app mà vẫn giữ lịch sử chuyến/yêu cầu. Dùng khi tài xế nghỉ việc.
  **Không xoá** dòng.
- **Employee**: nhân viên tương ứng. Thường tự khớp theo số điện thoại Zalo. Nếu sai hoặc trống thì
  chọn tay, hệ thống sẽ không tự khớp đè lên lựa chọn tay.

**Khớp nhân viên** (nút trên danh sách): khớp lại theo số điện thoại cho mọi dòng **không** chọn nhân
viên bằng tay. Nút hiện bảng thay đổi trước, bấm xác nhận mới ghi.

**Tài xế thay ca**: một xe có thể có nhiều tài khoản driver. Chuyến hiện tên tài xế được tạo tài khoản
sớm nhất (bỏ qua dòng **Đã tắt**). Khi tài xế cũ nghỉ hẳn thì tick **Đã tắt** dòng của họ.

---

## 8. Báo cáo km

**Vehicle KM Report** (KM xe TIQN): lọc theo khoảng ngày, xe, trạng thái. Cột **KM tính tiền**
= km kết thúc − km bắt đầu của từng chuyến, là số dùng để đối soát với đối tác. Dùng nút
Export của ERPNext để xuất Excel.

Trước khi chốt số với đối tác:
- Lọc chuyến **Đang chạy** của các ngày đã qua. Đó là chuyến tài xế quên check-out, nên chưa có km.
- Chuyến **Đã hủy** không tính km.

---

## 9. Câu hỏi thường gặp

**Sáng nay chưa thấy chuyến 17:15?**
Bình thường. Chuyến cố định chỉ được tạo khoảng 15 phút trước giờ chạy.

**Quá 15 phút trước giờ mà chuyến cố định vẫn chưa hiện?**
Kiểm tra lịch: **Đang hoạt động** có tick không, hôm nay có trong **Ngày trong tuần** không, với lịch
Tịnh Khê thì tuần này có đúng lượt xe đó không (mục 6). Nếu đều đúng thì báo quản trị. Trong lúc chờ,
dùng **+ Tạo chuyến → Chuyến mới hoàn toàn**.

**Chọn xe xong hiện "Xe này chưa có tài xế"?**
Chưa có tài khoản driver nào (không **Đã tắt**) được gán xe đó ở **Phân vai Zalo**. Chuyến vẫn tạo được
nhưng không tài xế nào thấy nó trên Mini App. Gán xe cho tài xế ở **Phân vai Zalo**: các chuyến đã tạo
của xe đó tự hiện cho tài xế, không cần tạo lại.

**Tài xế báo không thấy chuyến?**
Kiểm tra trong **Phân vai Zalo**: vai trò = driver, **Phương tiện** đúng, không tick **Đã tắt**. Kiểm tra chuyến
có gán đúng xe đó không.

**Người yêu cầu báo yêu cầu "biến mất"?**
Tra trong **Yêu cầu xe**: có thể đã bị từ chối (xem lý do), người đó đã tự hủy, hoặc chuyến chở họ
đã bị hủy nên yêu cầu về **Đã duyệt** (mục 4).

**Lỡ hủy nhầm chuyến?**
Không khôi phục được. Tạo chuyến mới. Nếu chuyến có chở người yêu cầu thì xếp lại cho họ (mục 4).
