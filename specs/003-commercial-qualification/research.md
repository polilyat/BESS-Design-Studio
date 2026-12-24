# Căn cứ chọn phương án

| Quyết định cần đưa ra | Bằng chứng hoặc lựa chọn đã xem | Áp dụng cho 003 |
|---|---|---|
| Edition | QA 0.9.9 đã có luồng hai cấp cục bộ. Hai tài khoản qua PostgreSQL và MCP có test tự động. Một máy ký ngoài sẽ cần hợp đồng giao nhận chữ ký khác | Dùng mô hình Studio riêng để soạn ma trận. Chờ người có thẩm quyền ký phạm vi trước khi tính tỷ lệ |
| Bằng chứng cho một màn hình | Danh mục 002 mô tả hành động và phản hồi. Coverage của reviewer mô tả cái thực sự quan sát được trên một commit cụ thể | Ghép theo ID. Giữ cả trạng thái cũ và phạm vi dự kiến, kèm vai và ca âm. Việc mở được panel chỉ chứng minh đường vào |
| Chất lượng bằng chứng vật lý | PyBaMM LG M50, Poiseuille và cân bằng năng lượng có đầu vào tái lập. Hồ sơ mẫu không có đường cong bảo vệ hoặc phép đo nhiệt độc lập của công trình mới | Gắn nhãn tham chiếu cho từng ca, ghi dung sai trước chạy. Chỉ bộ môn kết luận trong phạm vi đã đối chứng |
| Liên kết replay | Replay lưu timestamp, asset, sensor, đơn vị và hash. Một khoảng mất mẫu khác với một frame hiện hữu có chất lượng missing | Khi yêu cầu đích danh, tra đúng binding và timestamp, cho phép kỹ sư chủ động chọn mẫu khác. Cả viewer và Chat dùng cùng con trỏ đọc |
| Phân quyền và giao nhận | Dịch vụ đã kiểm membership và phiên bản. Môi trường Linux chỉ chạy được kiểm phần mềm và hồi quy PostgreSQL | So danh mục MCP với cả C1, workspace và job solver. Giữ phép kiểm thu hồi, installer ký và rollback trên hai máy tại Q05 |

Xem [bằng chứng Cloud và giới hạn](plan.md), [biên bản 001](../001-bess-pilot-readiness/tasks.md) và [backlog 002](../002-bess-commercial/tasks.md).
