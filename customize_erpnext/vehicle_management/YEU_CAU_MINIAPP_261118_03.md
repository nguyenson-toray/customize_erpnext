# Yêu cầu Server → Mini App (lần 3) — 18/11/2026

Server: `erp.tiqn.com.vn:8888` · đã deploy, 109 assert mới + 377 assert cũ đều qua.

**Không có thay đổi breaking.** Bản Mini App đang chạy vẫn dùng bình thường, không phải phát hành
gấp. Các việc dưới đây là để bản kế tiếp:
- biết người dùng là nhân viên nào,
- điền sẵn khi đặt xe,
- hiện màn hình rõ ràng cho người đã nghỉ việc,
- có link Chính sách / Điều khoản cho Zalo review.

Hợp đồng chi tiết: `vehicle_management/API_CONTRACT.md` → mục **"Hồ sơ Zalo + nhân viên + chặn NV
đã nghỉ"**.

---

## Server đã làm gì (app hiện tại hưởng ngay, không cần sửa)

- `decode_phone_token(..., zalo_user_id)`: response vẫn đúng 4 key cũ. Ngoài ra server còn làm thêm:
  - khớp SĐT với hồ sơ nhân viên;
  - lưu tên và ảnh đại diện Zalo.
- `get_user_by_zalo_id`: **thêm** các key sau, key cũ giữ nguyên:
  - `employee`, `employee_name`, `employee_status`
  - `zalo_name`, `zalo_avatar`
  - `avatar_url` (ảnh nhân viên, giống Portal), `initials`
  - `dispatcher_zalo_id`, `dispatcher_name`
  - `allow_unmatched_requests`
- Người dùng **đã khớp nhân viên mà nhân viên đó không còn Active** (sau khi TIQN bật cờ):
  - `get_user_by_zalo_id` trả `null`, giống tài khoản bị disabled;
  - `create_request` và `get_my_requests` trả 403.
  - **Không bao giờ chặn:** tài xế và 3 SĐT reviewer Zalo.
- **Reviewer Zalo** (3 SĐT trong Settings), sau khi cấp quyền SĐT, thấy **nhân viên mẫu**
  `DEMO-0001` "Nguyễn Văn Mẫu" (`employee_status = "Active"`, `avatar_url = null`). Họ test được đủ luồng:
  điền sẵn khi đặt xe, ảnh viết tắt, không bị chặn. Không bao giờ thấy tên hay ảnh nhân viên thật.
  Client **không cần xử lý riêng**: đó là payload bình thường.

---

## 🔴 1. Mở app: gọi `sync_zalo_profile` (POST) — MỘT lần

```js
const { userInfo } = await getUserInfo({ autoRequestPermission: true });
const accessToken  = await getAccessToken();

const me = await post("sync_zalo_profile", {
  access_token: accessToken,
  zalo_user_id: userInfo.id,
});
```

| `me` | Làm gì |
|---|---|
| `null` | Tài khoản bị khoá → màn chờ quản lý, **như hiện nay** |
| `me.blocked === true` | Màn **"Tài khoản không còn hiệu lực"** + hiện `me.message` nguyên văn (mục 3) |
| còn lại | Định tuyến theo `me.role` **như hiện nay** (cùng object với `get_user_by_zalo_id`) |

**Thay đổi so với bản hiện tại:**
- Người mới: server **tự tạo** dòng `TIQN Zalo Role Map` với `role = requester`.
  → **Bỏ** đoạn tự `POST /api/resource/TIQN Zalo Role Map`.
- Server tự lấy tên và ảnh từ Zalo bằng `access_token`.
  → **Đừng gửi** `display_name` hay tên Zalo lên nữa.
- `sync_zalo_profile` thay cho `get_user_by_zalo_id` lúc mở app.
  - `get_user_by_zalo_id` vẫn giữ, dùng khi cần tải lại vai trò giữa phiên.
- ⚠ Chỉ gọi 1 lần khi mở app. Rate limit tính **theo từng tài khoản Zalo**: 30 lần/giờ cho mỗi `zalo_user_id`, không theo IP (cả công ty dùng chung wifi cũng không ảnh hưởng nhau). Vượt mức → HTTP 429.
- `zalo_user_id` là **bắt buộc**; thiếu thì server từ chối.
- ⚠ Nếu `zalo_user_id` gửi lên khác ID mà Zalo trả cho `access_token`, server trả **403** và không ghi gì.
  - Gặp lỗi này thì **báo ngay cho TIQN**. Hai ID này lẽ ra luôn trùng nhau; bên mình cần biết nếu có ngoại lệ.

---

## 2. Cấp quyền SĐT: gửi `phone_token` vào cùng endpoint

```js
const { token } = await getPhoneNumber();
const me = await post("sync_zalo_profile", {
  access_token: await getAccessToken(),
  zalo_user_id: userInfo.id,
  phone_token: token,
});
// xử lý `me` y như bảng mục 1 — sau khi có SĐT, me.employee thường đã có giá trị
```

- 🔴 Token dùng **một lần** và hết hạn sau **2 phút**. Gửi ngay sau khi nhận, đừng thử lại cùng một token.
- Có thể dùng `decode_phone_token` như cũ, nhưng `sync_zalo_profile` trả luôn trạng thái mới
  (đã khớp nhân viên chưa, có bị chặn không). Như vậy chỉ cần một lời gọi thay vì hai.
- Nên xin quyền SĐT khi `me.employee` đang trống. Không có SĐT thì server không biết người dùng là ai.

---

## 3. Màn "Tài khoản không còn hiệu lực"

Hiện khi `me.blocked === true`, **hoặc** khi `create_request` / `get_my_requests` trả **403**
(nếu bị chặn giữa phiên).

- Nội dung: `me.message`, nguyên văn (HR sửa được câu này trên server). Với lỗi 403 thì lấy thông điệp trong `_server_messages`.
- **Không** đưa vào màn chọn vai trò.
- **Không** tự tạo dòng Role Map mới.
- **Không** gọi lại liên tục.
- Có thể đặt 1 nút "Thử lại", bấm thì gọi lại `sync_zalo_profile`. Nhân viên đi làm lại sẽ được vào ngay.
- `me.reason`: hiện chỉ có `EMPLOYEE_NOT_ACTIVE`. Giá trị `EMPLOYEE_NOT_MATCHED` dành cho giai đoạn sau. Giao diện **không** cần rẽ nhánh theo `reason`.

---

## 4. Màn tạo yêu cầu xe: điền sẵn nhân viên

Nút "Đặt xe" có hiện hay không: xem **mục 7**.

- `me.employee` trống: để người dùng tự gõ tên như hiện nay. `employee_name` vẫn bắt buộc.
- Server cũng tự điền: gửi `zalo_user_id` mà để trống hai ô trên thì server lấy từ nhân viên đã khớp.
  Giá trị client gửi lên **không bao giờ** bị thay.
- 🔴 Mã nhân viên mới đọc ở `me.employee`, **không** phải `me.employee_id`. `employee_id` là field cũ, giữ để tương thích.

---

## 5. Ảnh đại diện: ảnh nhân viên trước, giống app Portal

```js
const src = me.avatar_url || me.zalo_avatar;   // không có cả hai → hiện me.initials
<Avatar src={src} onError={() => /* rơi về zalo_avatar, rồi initials */} />
```

- `me.avatar_url`: **ảnh nhân viên trên ERP**, chỉ có khi tài khoản đã khớp nhân viên. Cùng
  quy tắc với `avatar_url` của app Portal:
  - URL tuyệt đối, tải trực tiếp không cần header;
  - có `?v=` thay đổi khi HR chụp lại ảnh;
  - `null` khi chưa khớp nhân viên hoặc nhân viên chưa có ảnh.
- 🔴 **Đừng tự ghép tên tệp** kiểu `{employee}.jpg`: đuôi có thể là `.png` hoặc `.jpg`.
- `me.zalo_avatar`: ảnh Zalo (URL `https://` trên CDN Zalo), dùng khi chưa có ảnh nhân viên.
- `me.initials`: chữ viết tắt, dùng khi không có ảnh nào hoặc ảnh tải lỗi.
- `me.display_name`: vẫn là tên hiển thị chính (quản lý có thể đã sửa). `me.zalo_name` chỉ để tham khảo.

## 5b. Nút "Chat với điều hành"

```js
if (me.dispatcher_zalo_id) openChat({ type: "user", id: me.dispatcher_zalo_id });  // nhãn: me.dispatcher_name
else /* ẩn nút */;
```

- Công ty có **nhiều điều hành**. Server chọn sẵn **một** người để chat: người được quản lý tick
  **Primary Dispatcher**. Nếu người đó không chat được thì server tự chọn điều hành khác.
- `dispatcher_zalo_id` là `id_by_oa`, mở chat được ngay. 🔴 Đừng tự đọc Role Map qua REST để tìm điều hành.
- `null` → **ẩn nút**. Đừng thay bằng `zalo_user_id` của ai: id đó không mở được chat.
- Có trong cả `get_user_by_zalo_id` và `sync_zalo_profile`, với mọi role.

## 6. Link Chính sách bảo mật + Điều khoản sử dụng

```js
const { legal } = await get("get_config");
// legal.privacy_policy_url · legal.terms_url · legal.version ("YYYY-MM-DD" | null)
openWebview({ url: legal.privacy_policy_url });
```

- Đặt ở **màn giới thiệu / trước khi xin quyền SĐT**, và ở màn Tài khoản.
- Lấy URL từ `get_config`, **đừng hardcode**.
- Dùng 2 URL này khi khai báo nộp Zalo review. Trang công khai, không cần đăng nhập.
- Tuỳ chọn: lưu `legal.version` đã đồng ý; khi version đổi thì hỏi người dùng đồng ý lại.
- App **không dùng GPS**; Chính sách bảo mật ghi rõ điều đó. 🔴 Đừng xin quyền vị trí. Nếu sau này cần vị trí thì phải báo TIQN sửa Chính sách **trước** khi nộp review.

---

## 7. Cờ `allow_unmatched_requests`: ẩn / hiện nút "Đặt xe"

TIQN thêm một ô tick trong *Vehicle Management Settings*: **"Allow Requests Without an Employee"**,
mặc định **bật**. Ô này quyết định tài khoản Zalo **chưa khớp nhân viên** có được đặt xe hay không.
**Server chỉ trả dữ liệu; Mini App làm toàn bộ phần hiển thị.** Server không từ chối
`create_request` theo cờ này.

### Đọc ở đâu

| Nguồn | Key |
|---|---|
| `sync_zalo_profile` (lúc mở app, sau khi cấp SĐT) | `me.allow_unmatched_requests` |
| `get_user_by_zalo_id` | `me.allow_unmatched_requests` |
| `get_config` (trước đăng nhập) | `allow_unmatched_requests` |

Ba nơi luôn cùng một giá trị (`true` / `false`). Ưu tiên giá trị trong `me`, vì nó đi cùng
`me.employee` của chính lần gọi đó.

### Quy tắc

```js
const canRequest = me.allow_unmatched_requests || !!me.employee;
```

| `allow_unmatched_requests` | `me.employee` | Nút "Đặt xe" |
|---|---|---|
| `true` (mặc định) | bất kỳ | **Hiện**, như hiện nay. Chưa khớp nhân viên thì người dùng tự gõ tên |
| `false` | có mã | **Hiện**, điền sẵn tên và mã (mục 4) |
| `false` | `null` | **Ẩn** (xem bên dưới) |

- Reviewer Zalo luôn có `me.employee = "DEMO-0001"`, nên luôn thấy nút.
- Tài xế không có màn đặt xe; quy tắc chỉ áp cho màn nào có nút "Đặt xe".
- `me = null` hoặc `me.blocked = true` thì đã ở màn khác (mục 1, mục 3), không xét cờ này.

### Khi nút bị ẩn

- **Không** chỉ làm mất nút. Thay bằng một khối thông báo, gợi ý nội dung:
  > Tài khoản Zalo của bạn chưa được liên kết với hồ sơ nhân viên nên chưa đặt xe được.
  > Vui lòng chia sẻ số điện thoại để hệ thống nhận diện, hoặc liên hệ phòng HR.
- Kèm nút **"Chia sẻ số điện thoại"** → `getPhoneNumber()` → `sync_zalo_profile` có `phone_token`
  (mục 2) → **tính lại `canRequest` từ response mới**. SĐT khớp nhân viên thì nút hiện ngay, không
  cần mở lại app.
- Phần **lịch sử yêu cầu** (`get_my_requests`) vẫn hiện bình thường. Cờ chỉ ẩn việc *tạo mới*.

### Lúc nào tính lại

- Mỗi lần nhận `me` mới: lúc mở app, sau khi cấp SĐT, sau nút "Thử lại".
- **Đừng lưu `canRequest` lâu dài** (localStorage hay cache qua nhiều phiên). TIQN có thể đổi cờ
  bất cứ lúc nào, và HR có thể gán nhân viên cho tài khoản trên Desk.
- Đang mở màn đặt xe mà cờ vừa đổi: không cần xử lý. Server vẫn nhận yêu cầu; cờ áp từ lần nhận `me` sau.

---

## Tóm tắt việc cho Mini App

| | Việc | Mức |
|---|---|---|
| 1 | Mở app: `sync_zalo_profile`; bỏ tự POST tạo Role Map | nên làm |
| 2 | Cấp SĐT: gửi `phone_token` vào `sync_zalo_profile` | nên làm |
| 3 | Màn "Tài khoản không còn hiệu lực" (`blocked` / 403) | 🔴 cần trước khi TIQN bật chặn hẳn |
| 4 | Điền sẵn `employee_name` / `employee_id_display` từ `me` | nên làm |
| 5 | Ảnh đại diện: `avatar_url` (ảnh NV) → `zalo_avatar` → `initials` | nên làm |
| 5b | Chat với điều hành qua `me.dispatcher_zalo_id`; `null` → ẩn nút | nên làm |
| 6 | Link Chính sách / Điều khoản từ `get_config` | 🔴 cần cho Zalo review |
| 7 | Ẩn nút "Đặt xe" khi `!allow_unmatched_requests && !employee`; thay bằng thông báo + nút chia sẻ SĐT | 🔴 cần trước khi TIQN tắt cờ |
| — | `get_user_by_zalo_id`, `decode_phone_token`, mọi endpoint chuyến / yêu cầu | **không đổi** |

## Checklist tự kiểm

1. Tài khoản Zalo mới mở app:
   - `sync_zalo_profile` trả `role: "requester"`, `blocked: false`;
   - Desk có dòng Role Map mới, có Zalo Name và ảnh.
2. Cấp SĐT trùng `Cell Number` của một nhân viên:
   - `me.employee` có mã, `me.employee_status = "Active"`;
   - nhân viên đã có ảnh trên ERP → `me.avatar_url` có giá trị và màn hình hiện ảnh nhân viên.
3. Cấp SĐT không thuộc nhân viên nào:
   - `me.employee = null`, `me.employee_status = "Not Matched"`, vẫn vào app bình thường.
4. Màn tạo yêu cầu điền sẵn tên và mã nhân viên. Yêu cầu tạo ra có `employee_id_display` đúng.
5. Kiểm màn bị chặn (TIQN hỗ trợ): TIQN tạm gán một nhân viên đã nghỉ vào tài khoản test.
   - Kết quả đúng: `blocked: true`, màn thông báo hiện `message`, `get_my_requests` trả 403.
   - Sau đó TIQN trả lại như cũ.
6. Tài xế và 3 SĐT reviewer: không bao giờ thấy màn bị chặn.
   - Reviewer cấp SĐT xong thấy `DEMO-0001` "Nguyễn Văn Mẫu" và màn đặt xe điền sẵn tên đó.
7. Link Chính sách / Điều khoản mở được trong `openWebview`.
8. Bấm "Chat với điều hành" thì mở đúng người được tick Primary Dispatcher; `dispatcher_zalo_id = null` thì không thấy nút.
9. Cờ `allow_unmatched_requests` (TIQN tạm tắt để kiểm):
   - tài khoản chưa khớp nhân viên: không thấy nút "Đặt xe", thấy thông báo và nút chia sẻ SĐT;
   - chia sẻ SĐT khớp nhân viên → nút "Đặt xe" hiện ngay, không cần mở lại app;
   - tài khoản đã khớp và reviewer: vẫn thấy nút;
   - lịch sử yêu cầu vẫn xem được.
10. Bản Mini App **cũ** (chưa sửa) vẫn đăng nhập, đặt xe, chạy chuyến bình thường.
