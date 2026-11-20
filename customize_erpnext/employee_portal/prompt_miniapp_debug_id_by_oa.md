[TIQN Portal] Debug: đã quan tâm OA nhưng ERP không có ID by OA (19/11/2026)

Tài liệu: `customize_erpnext/employee_portal/API_CONTRACT.md`. Các mục cần đọc:
- `set_id_by_oa`;
- `set_oa_follow`;
- bảng "Đối tượng `oa`" (`need_id_by_oa`).

## 1. Hiện tượng
- Tài khoản test: NV TIQN-0148, Zalo "Thái Sơn", điện thoại Android.
- 16:47:18 ngày 19/11, bấm quan tâm OA trong Mini App.
- Trên ERP (TIQN Portal Account):
  - Followed OA = 1: đúng.
  - **ID by OA trống: sai.**

## 2. Server đã kiểm: lỗi không nằm ở server
- 16:47:18, app gọi `set_oa_follow` và server lưu thành công `FOLLOWED`.
  - Request này **không có `id_by_oa`**, hoặc có nhưng rỗng.
  - Nếu app gửi `id_by_oa` sai định dạng, server đã trả `VALIDATION` và không lưu `FOLLOWED`.
- 16:47:39, app gọi `me` và `get_home`. Server trả `oa.need_id_by_oa = true`, nhưng **app không gọi `set_id_by_oa`**.
- Server **chưa từng nhận một lần gọi `set_id_by_oa` nào**, từ bất kỳ máy nào, kể cả localhost.
- Cả 8 tài khoản trên ERP đều chưa có ID by OA.
- Server không tự lấy được ID by OA. Chỉ Mini App đọc được, qua `getUserInfo()`.

## 3. Contract (nhắc lại, không đổi)
- `set_oa_follow` (POST): `{ "action": "FOLLOWED", "id_by_oa": "<chữ số>" }`.
- `set_id_by_oa` (POST): `{ "id_by_oa": "<chữ số>" }`, trả về `{ "ok": true, "data": { "saved": true } }`.
- Quy tắc của `id_by_oa`:
  - Lấy từ `userInfo.idByOA`, chỉ gồm chữ số, tối thiểu 10 chữ số.
  - **Không** gửi `userInfo.id` (ID theo app) vào đây.
  - Tên tham số là `id_by_oa` (snake_case). Không đặt là `idByOA`.
  - Rỗng thì bỏ hẳn khỏi body.
- Khi nào gọi `getUserInfo()` rồi `set_id_by_oa`:
  - sau mỗi lần đăng nhập;
  - **ngay sau khi `followOA()` thành công**;
  - mỗi khi `oa.need_id_by_oa = true`.
- Lỗi khi gửi ID by OA thì bỏ qua, không chặn app. Review Mode giữ như hiện nay.

## 4. Bước 1: rà code
Tìm trong source và trả lời từng câu:
1. Có chỗ nào gọi `set_id_by_oa` không?
2. Lời gọi `set_oa_follow` sau `followOA()` có truyền `id_by_oa` không?
3. Có xử lý `oa.need_id_by_oa` từ `login`, `me`, `get_home` không?
4. `getUserInfo()` được gọi ở đâu?
   - Kết quả có bị lưu vào store/cache lúc khởi động rồi dùng lại không? Nếu có, giá trị này lấy **trước** khi quan tâm, nên `idByOA` rỗng. Sau `followOA()` phải gọi `getUserInfo()` **mới**.
5. Đọc đúng field chưa?
   - Đúng: `const { userInfo } = await getUserInfo(...)`, rồi `userInfo.idByOA`. Chữ "OA" viết hoa.
6. Bản build đang cài trên điện thoại có chứa code này không? Ghi rõ đó là bản development, testing hay production, và số phiên bản.

## 5. Bước 2: thêm log debug tạm
- **Chỉ làm ở bản development/testing, phải xoá trước khi phát hành.**
- Trên điện thoại khó xem console, nên hiện tạm lên màn hình, ví dụ một khối chữ nhỏ ở cuối trang Cá nhân.
- **Không** log token đăng nhập (`X-Portal-Token`).

Cần ghi lại:
1. Phiên bản `zmp-sdk`, phiên bản Mini App, môi trường.
2. Kết quả thô của `getUserInfo()` lúc mở app.
   - Ghi field `id`, `idByOA`, `followedOA`.
   - Với mỗi field, ghi rõ 3 trường hợp: không có field, có nhưng rỗng, hay có giá trị (kèm kiểu).
3. Kết quả `followOA()`: thành công, hoặc lỗi kèm mã lỗi.
4. Kết quả `getUserInfo()` gọi lại **ngay sau** `followOA()`: `idByOA`, `followedOA`.
   - Nếu `idByOA` vẫn rỗng, thử lại 1 lần sau khoảng 1–2 giây, ghi cả lần thử lại.
5. Request `set_oa_follow` / `set_id_by_oa`:
   - body gửi đi;
   - response: `ok`, `error.code`, `error.field`, `data.need_id_by_oa`, `data.saved`.

## 6. Bước 3: kiểm cấu hình phía Zalo
- Mini App đã **liên kết với OA `540203620506122131`** trong trang quản lý Mini App chưa?
  - `getUserInfo()` không có cả `followedOA` lẫn `idByOA` thì gần như chắc chắn là chưa liên kết.
- Đối chiếu tài liệu `zmp-sdk` đúng phiên bản đang dùng:
  - `getUserInfo` cần điều kiện hoặc quyền gì để trả `idByOA`, ví dụ người dùng cấp quyền thông tin hay tham số `autoRequestPermission`;
  - có cần nâng phiên bản SDK không.
- Trình giả lập / localhost **không** trả `idByOA`. Phải test trên điện thoại thật.

## 7. Bước 4: test lại
**Cách nhanh nhất:**
- Tài khoản TIQN-0148 đang đúng trạng thái lỗi: đã quan tâm, ERP chưa có ID, `need_id_by_oa = true`.
- Chỉ cần mở Mini App bản đã sửa trên điện thoại. App phải gọi `set_id_by_oa` và nhận `saved: true`.

**Test đủ luồng quan tâm:**
1. Trong Zalo, vào OA và bỏ quan tâm.
2. Nếu app chưa làm phần đồng bộ trạng thái của 1.12, nhờ IT đặt lại Followed OA = 0 trên ERP.
3. Mở Mini App, bấm quan tâm ở thẻ mời hoặc popup nhắc.
4. Xem log debug ở mục 5.
5. Báo IT kiểm TIQN Portal Account → ID by OA. IT sẽ đối chiếu với log server.

## 8. Đọc kết quả

| Log cho thấy | Nguyên nhân | Cách sửa |
|---|---|---|
| `idByOA` có giá trị, nhưng không có request `set_id_by_oa`, hoặc `set_oa_follow` không kèm `id_by_oa` | Code app | Gửi đúng theo mục 3 |
| `idByOA` lúc mở app rỗng, gọi lại sau `followOA()` thì có | Dùng lại kết quả cũ (cache) | Gọi `getUserInfo()` mới sau `followOA()` |
| Không có cả `idByOA` lẫn `followedOA` | Mini App chưa liên kết OA | Liên kết trong trang quản lý Mini App |
| Có `followedOA` nhưng không có `idByOA` | Quyền hoặc phiên bản SDK | Kiểm theo mục 6, báo IT |
| Server trả `VALIDATION`, `field = "id_by_oa"` | Gửi sai giá trị (ví dụ gửi `id`) | Gửi `userInfo.idByOA` |

## 9. Gửi lại cho IT
- Câu trả lời 6 câu ở mục 4.
- Log ở mục 5. Có thể che bớt giữa các ID, nhưng giữ 3 số đầu, 3 số cuối và độ dài.
- Ảnh chụp trang quản lý Mini App, phần liên kết OA.
