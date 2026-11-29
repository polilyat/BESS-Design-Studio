# BESS Design Studio · Không gian thiết kế theo dự án

Kỹ sư bắt đầu từ một dự án trống, khai báo thiết bị, đặt cổng, dựng tuyến rồi kiểm thiết kế. Người mở lại dự án phải đọc được cùng mô hình, kết quả, bằng chứng và phiên bản. Các ca An Phú dùng để kiểm hồi quy. Mọi ID, tọa độ, dữ liệu nhiệt và giới hạn trong màn làm việc lấy từ dự án đang mở.

## Hành trình và trách nhiệm

| Thao tác | Phản hồi cần thấy | Dữ liệu chịu trách nhiệm |
|---|---|---|
| Tạo, mở hoặc chuyển dự án | Dự án trống sẵn sàng nhận thiết bị. Khi chuyển, lựa chọn, nháp và hồ sơ thuộc đúng công trình. | ID dự án, tên, quyền thành viên hoặc chủ sở hữu hồ sơ cục bộ. |
| Chọn thiết bị, cổng, tuyến hay lỗi kết nối | Sơ đồ, mặt bằng, dòng trong bảng và ngữ cảnh Chat cùng chỉ về đối tượng có ID đó. | ID riêng cho thiết bị, cổng và tuyến. Sơ đồ giữ cả cổng kỳ vọng và cổng đang nối. |
| Sửa tuyến | Kéo đỉnh hoặc nhập tọa độ mm, đổi đầu neo, xem chênh lệch, hoàn tác hoặc hủy nháp. Lưu tạo phiên bản. | Tọa độ, đơn vị, chiều dài tham chiếu, điều kiện dây và dòng. Xem trước không ghi đè bản đã lưu. |
| Kiểm điện và nhiệt | Từ lỗi ERC định vị đúng cổng. Với nhiệt, Tmax chỉ đối tượng và thời điểm; ΔT chỉ cặp cùng nhóm và thời điểm. Thiếu dữ liệu ghi nguyên nhân. | Ca tính, đầu vào, nguồn, đơn vị, phạm vi, quy tắc và ngưỡng có phiên bản. Đánh dấu kết quả cũ khi đầu vào liên quan đổi. |
| Duyệt và xuất | Kỹ sư trưởng duyệt hoặc trả đúng việc cho bộ môn. Chủ đầu tư chỉ quyết định trên bản kỹ thuật đã duyệt. Báo cáo và JSON khớp dữ liệu hiển thị. | Lưu loại quyết định, chủ thể, thời điểm, phiên bản và căn cứ. Cùng một hàm xử lý miền cấp kết quả cho UI, API và tệp xuất. |

## Hạ tầng cho vòng phát triển

React/TypeScript duy trì trạng thái chọn và bản nháp. Bản đã lưu do Python quản lý trong phạm vi dự án. Ứng dụng native giữ kênh gọi Tauri, còn bản localhost phục vụ cùng bundle đã build và cùng xử lý miền qua HTTP cùng nguồn. Môi trường localhost dùng hồ sơ SQLite cục bộ. Máy chủ có tài khoản tiếp tục dùng kiểm tra thành viên và quyền theo dự án. Việc ký trong phiên diễn tập một người ghi rõ vai đang thực hiện.

## Nghiệm thu

1. Ghi lại điểm dừng ở bản build cũ bằng thao tác trên localhost.
2. Tạo công trình trống với tên, thiết bị, cổng, tuyến và ngưỡng tự chọn. Sửa, hủy, hoàn tác, lưu, nạp lại và đối chiếu một kết quả với API cùng tệp xuất.
3. Mở công trình khác có ID và điều kiện khác. Kiểm rằng Chat, lựa chọn, kết quả và quyết định không lẫn giữa hai hồ sơ. Thử ghi từ bản cũ để xác minh bảo vệ phiên bản.
4. Chạy ca hồi quy có cổng hở và ca nhiệt thiếu bằng chứng. Kết nối lại, kiểm, chọn Tmax/ΔT, ghi trả hoặc duyệt theo đúng căn cứ của bộ mẫu. Dùng nguồn dữ liệu của mỗi ca để kiểm chứng giá trị, cell và thời điểm.
5. Ghi rõ phần đã thao tác trên bản build, phần chỉ kiểm bằng API và các phần chưa được kiểm trong môi trường nhiều người.

## Chạy bản localhost trên Windows

Trong `apps/desktop`, chạy `npm run build` với các gói đúng phiên bản trong lockfile. Ở thư mục gốc repo, dùng Python 3.12 của môi trường bess-core và chọn thư mục dữ liệu dành riêng cho người dùng.

```powershell
$env:PYTHONPATH = (Resolve-Path 'packages/bess-core/src').Path
python -m bess_core.server.local_workspace --assets apps/desktop/dist --data "$env:LOCALAPPDATA/BESS Design Studio/local-workspaces" --port 43183
```

Mở [workspace cục bộ](http://127.0.0.1:43183/). Cổng chỉ lắng nghe trên máy hiện tại. Mỗi dự án dùng UUID, lịch sử kỹ thuật riêng và nhật ký được phân theo ID. Bản ghi duyệt trên máy cá nhân dùng các vai diễn tập. Máy chủ Studio dùng danh tính đăng nhập và quyền thành viên thật cho từng quyết định.

## Đối chiếu phần mềm kỹ thuật

KiCad dùng danh sách vi phạm để đưa người vận hành về vị trí trên sơ đồ. LibreCAD cho phép thay đổi node của polyline. ParaView dùng chung lựa chọn giữa bảng và hình hiển thị. Studio áp dụng các quan hệ này cho cùng ID dự án và đối tượng kỹ thuật. [KiCad, Electrical Rules Checker](https://docs.kicad.org/9.0/en/eeschema/eeschema.html#electrical-rules-checker) · [LibreCAD, công cụ polyline](https://docs.librecad.org/en/latest/ref/tools.html) · [ParaView, Selecting Data](https://docs.paraview.org/en/latest/UsersGuide/selectingData.html)
