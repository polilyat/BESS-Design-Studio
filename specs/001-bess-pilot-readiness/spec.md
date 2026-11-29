# 001 · Đưa pilot BESS từ máy phát triển sang môi trường sử dụng
**Điểm xuất phát.** RC2 Windows 0.9.8, mã ứng dụng 61ce209, hồ sơ bàn giao cf33980. Biên bản RC2 chấp nhận phạm vi pilot cục bộ với dữ liệu tổng hợp. Mục tiêu đợt này là biết chính xác một máy kỹ sư mới có cài, làm việc, cộng tác, khôi phục và bàn giao hồ sơ có thể kiểm chứng được hay không.

| ID | Tác nhân và thao tác | Kết quả nghiệm thu |
|---|---|---|
| FR01 | Kỹ sư cài bản ký trên Windows sạch, mở lần đầu rồi nâng cấp từ bản được hỗ trợ | Đúng publisher, mã build và trạng thái chữ ký. Dự án cũ mở lại, dữ liệu và lịch sử quyết định khớp. Lỗi phục hồi có hướng quay về bản trước. |
| FR02 | Kỹ sư chọn lỗi ERC, mở Bảng cáp, sửa điểm uốn trong CAD qua chat hoặc chuột | Cùng project, cable, port trong bảng/viewer/chat. Với N48, hủy ở CAD 2 giữ nguyên, xác nhận tạo CAD 3, DXF có P1=(2000,1500) mm. |
| FR03 | Kỹ sư xem Tmax, ΔT và thay đổi cơ sở tính | R3 đánh dấu đúng C12 lúc 15:40; ΔT chọn C10/C07 lúc 17:05. Thiếu cell hoặc tiêu chí cho lý do riêng; đổi thiết kế làm mất hiệu lực kết quả liên quan. |
| FR04 | Kỹ sư trưởng trả N48 hoặc duyệt kỹ thuật R3, chủ đầu tư quyết định sau | N48 46 °C/10 K vượt 42 °C/5 K quay bước 7. R3 ghi đúng thứ tự. Trên LAN dùng hai tài khoản có quyền thực; lưu ai, lúc nào, revision nào. |
| FR05 | Hai máy sửa cùng một dự án, hoặc người dùng mở dự án ngoài quyền | Lần ghi cũ nhận xung đột và có thể tải lại; lần ghi trái quyền bị từ chối; cả hai không sửa dữ liệu đã lưu. API và MCP áp dụng cùng quy tắc. |
| FR06 | Người duyệt xuất HTML/JSON/DXF, phục hồi và mở lại hồ sơ | HTML nhúng cùng bản ghi JSON; tọa độ DXF và đơn vị khớp CAD. Bằng chứng và quyết định gắn đúng revision sau phục hồi. |
| FR07 | Kỹ sư khai báo cơ sở OEM | Có mã tài liệu, phiên bản, điều kiện môi trường, đơn vị, phạm vi, người kiểm và sai số cho phép do người có thẩm quyền chốt trước. Thiếu nguồn hiển thị thiếu bằng chứng. |
**Phạm vi quyết định.** Phân biệt pilot cục bộ, pilot nhiều máy và phát hành thương mại. Phiên này không cấp chứng nhận điện/nhiệt và không cấp quyền publish. An Phú, N48, R3 là ca kiểm cho sản phẩm dùng được với dự án khác.
