# Biên bản Q01 · Phạm vi BESS Studio V1

**Trạng thái: đề xuất, chưa có người ký.** Ma trận kèm theo: [q01-screen-matrix.csv](q01-screen-matrix.csv), SHA-256 `c94227f417893732e137fa9ad03a2aabd5bbc982334fb6c35a86642d7a646de8`. Đổi ma trận thì phải cập nhật mã này và xin quyết định lại.

Đề xuất này **thu hẹp phạm vi**. Master spec ghi "dùng đủ danh mục 224 ID", còn bản ma trận trước đề xuất 208 mục V1. Ở đây chỉ nhận 106 mục. Kit 002 vẫn giữ đích toàn sản phẩm, các mục hoãn vẫn nằm trong ma trận kèm lý do và điều kiện xét lại.

## V1 là gì

Bản triển khai nội bộ cho một nhóm kỹ sư, dùng trong mạng LAN. Nhóm đưa một công trình thật đi từ khảo sát, bố trí CAD, sơ đồ và bảng cáp, qua kiểm điện và nhiệt, tới hai cấp duyệt và xuất hồ sơ.

Câu công bố đề xuất: "BESS Studio V1 hỗ trợ một nhóm thiết kế, kiểm, duyệt và bàn giao hồ sơ BESS theo phiên bản, trong phạm vi các thao tác đã nghiệm thu." Câu này chỉ dùng được sau Q02 đến Q06. V1 không công bố tự dựng module, tự tra quy chuẩn, hay thay cho phần mềm CAD và CFD chuyên dụng.

Một thao tác được nhận khi thỏa cả ba điều kiện:

1. Thiếu nó thì nhóm không đi hết luồng trên, không đăng nhập hoặc phục hồi được, hoặc không truy được căn cứ của kết quả.
2. Thử được bằng dữ liệu dự án, không chỉ bằng mẫu 40HC giả lập.
3. Chưa có thao tác khác trong V1 làm cùng việc.

Ngoại lệ: UI-19 được giữ vì đã có bằng chứng ở bản 5f777e1. Tên như Rack 05 hay 40HC trong cột `acceptance` là tên mẫu của danh mục; khi nghiệm thu dùng đối tượng cùng loại trong dự án thật.

## Kết quả phân loại

| Nhóm | V1 | Có điều kiện | Tham chiếu | Hoãn |
|---|---:|---:|---:|---:|
| E · Kỹ thuật | 29 | 1 | 2 | 7 |
| ST · Study | 10 | 0 | 0 | 3 |
| WF · Quy trình | 3 | 2 | 0 | 35 |
| CH · Chat | 27 | 0 | 0 | 4 |
| KG · Đồ thị tri thức | 0 | 0 | 0 | 16 |
| RG · Hồ sơ áp dụng | 4 | 0 | 0 | 21 |
| UI · Giao diện | 14 | 0 | 0 | 12 |
| AC · Tài khoản, dự án | 16 | 6 | 0 | 2 |
| OP · Vận hành | 3 | 3 | 0 | 4 |
| **Tổng** | **106** | **12** | **2** | **104** |

Mục có điều kiện chỉ tính vào mẫu số khi điều kiện của nó có thật, ví dụ nhóm có giấy phép Simscape. Mục tham chiếu chỉ kiểm bộ giải còn chạy đúng.

## Hiện trạng trên `main` 4b63df4

Từ bản dựng 3/12 (`974e2cb`) tới `4b63df4`, trong `apps/` chỉ `package.json` thay đổi, nên kết quả khảo sát giao diện ngày 3/12 vẫn áp dụng. Số "7 đã chứng minh, 68 một phần, 149 chưa có đường mở" là của bản 5f777e1. Cột `main_evidence` ghi mức bằng chứng hiện tại, theo mức cao nhất tìm được:

| Mức | Nghĩa | Cả 224 | Trong 106 mục V1 |
|---|---|---:|---:|
| `verified-windows` | Đúng thao tác đã được chứng minh ở bản 5f777e1 | 7 | 7 |
| `observed-linux` | Đã thao tác ngày 3/12 bằng Chromium trên Linux | 16 | 10 |
| `route-direct` | Danh mục mở đúng màn, thao tác chưa có biên nhận | 7 | 7 |
| `route-related` | Danh mục mở màn liên quan | 60 | 29 |
| `code-only` | Thấy trong mã nguồn, chưa chạy | 115 | 42 |
| `gap` | Trong V1 nhưng đọc mã thấy còn thiếu một phần | 11 | 11 |
| `unverified` | Chưa khảo sát | 8 | 0 |

Vậy 23 trên 224 thao tác đã từng được chạy. Danh mục trong workspace thiết kế còn 145 ID không có đường mở, nhưng phần lớn có màn trong Công cụ Studio. Lần lập biên bản này chỉ đọc mã và biên nhận cũ, **không chạy lại ứng dụng**. Các thao tác đã chứng minh vẫn phải chạy lại trên candidate Windows.

## Phần còn phải làm cho V1

11 mục `gap`, xếp theo ước đoán khối lượng từ lớn tới nhỏ:

| ID | Còn thiếu |
|---|---|
| E25, E28 | Nhập STEP và dấu vết tệp trong workspace thiết kế. Hiện nút Nhập STEP chỉ có ở mẫu 40HC |
| ST-10, E18 | Đọc lại phiên bản cũ rồi quay về bản hiện hành. Hiện chỉ xuất được phiên bản cũ |
| CH-29, CH-30 | Thẻ kết quả trong Chat mở đúng Job mô phỏng và Kiểm tra của workspace |
| E17, ST-09, RG-21 | Từ kết luận bấm thẳng tới nguồn. Hiện nguồn chỉ là dòng chữ |
| UI-26 | Báo khi người khác vừa lưu phiên bản mới. Hiện phải tự bấm Mở lại |
| ST-05 | Lọc vấn đề theo mức độ trong bảng Kiểm tra |

Số này có thể tăng khi chạy thật 71 mục `route-related` và `code-only`.

## Vì sao hoãn

| Lý do | Số ID | Xét lại khi |
|---|---:|---|
| Dựng module và concept | 30 | Có mẫu đối chứng độc lập |
| Tra quy chuẩn tự động | 23 | Có người phụ trách pháp lý. V1 cho kỹ sư tự khai tiêu chuẩn theo ấn bản |
| Đồ thị tri thức | 17 | Số nguồn vượt khả năng đọc theo danh sách |
| Tinh chỉnh bố cục | 11 | Người dùng thử báo vướng |
| Chỉ có dữ liệu mẫu 40HC | 9 | Có dữ liệu từ dự án thật |
| PowerStack | 6 | Có dự án dùng và dữ liệu được phép dùng |
| Màn vận hành chỉ đọc | 4 | Quản trị viên cần xem trong ứng dụng |
| Nhiều tài khoản ChatGPT | 2 | Có người cần |
| Netlist cấp pack | 1 | Có dự án cần |
| Trùng thao tác | 1 | E18 không đủ dùng |

Lý do riêng của từng ID nằm ở cột `scope_reason`. Mã của các mục hoãn không bị xóa; người phát hành cần quyết định ẩn hay ghi nhãn thử nghiệm.

## Bốn lựa chọn chủ sản phẩm cần chốt

| Lựa chọn | Đề xuất | Nếu chọn khác |
|---|---|---|
| Máy chủ LAN hay một máy | Máy chủ LAN, vì hai cấp duyệt cần hai tài khoản thật | Một máy: phần tài khoản và quản trị giảm, nhưng duyệt chỉ là diễn tập và không có Chat AI |
| Chat AI | Nhận 27 thao tác Chat | Hoãn: V1 còn 79 mục, và Q04 phải viết lại vì đang yêu cầu Chat |
| Nhập STEP của nhà sản xuất | Nhận E25 và E28 | Hoãn: giảm phần làm mới lớn nhất, nhưng Q02 phải bỏ bước nhập assembly OEM |
| Module, concept, PowerStack | Hoãn 36 mục | Nhận: cần thêm mẫu đối chứng cho từng luồng và định cỡ lại lịch |

## Quyết định

| Vai | Người | Quyết định | Thời điểm |
|---|---|---|---|
| Chủ sản phẩm | | | |
| Kỹ sư trưởng | | | |
| Phát hành | | | |

T007 còn mở cho tới khi đủ quyết định. [Hợp đồng Q01](contracts/qualification.md) · [Công việc](tasks.md)
