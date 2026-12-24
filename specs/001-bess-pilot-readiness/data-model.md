# Dữ liệu và các bất biến
| Đối tượng | Khóa và thông tin phải ghi nhận | Điều kiện kiểm |
|---|---|---|
| Dự án / thiết kế | project ID, design revision, CAD revision | Mọi lựa chọn trên UI và truy vấn đều đúng dự án |
| Tuyến / cổng / điểm uốn | cable ID, port ID, vertex, tọa độ và đơn vị | Chuẩn hóa mm khi xuất DXF; giữ chiều và dấu |
| Kết quả điện/nhiệt | đối tượng, case, mốc thời gian, giá trị, đơn vị, ngưỡng, nguồn, revision | Tmax tại một cell; ΔT từ hai cell cùng frame; chỉ so ngưỡng của dự án |
| Cơ sở OEM | tài liệu và phiên bản, điều kiện áp dụng, phép đo, sai số, người duyệt | Chỉ nâng trạng thái xác minh khi có bằng chứng độc lập |
| Quyết định | chủ thể, vai trò, thời gian, lý do, revision và bằng chứng | Nội bộ duyệt trước; trả hồ sơ mở vòng sửa và bảo lưu lịch sử |
| Bản phát hành | commit, bundle hash, publisher, Windows, cài mới/nâng cấp, kết quả phục hồi | Bằng chứng gắn chính xác với bộ cài đã thử |
Đây là hợp đồng cần quan sát. Trước khi viết migration, ánh xạ các trường này sang schema hiện hành và kiểm bằng một hồ sơ cũ.
