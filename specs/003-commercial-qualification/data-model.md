# Mô hình dữ liệu nghiệm thu

| Bản ghi | Khóa và giới hạn | Quan hệ |
|---|---|---|
| Screen.id | ID duy nhất, đúng khóa danh mục 002 và coverage của QA. Hành động, đáp ứng nguồn và commit baseline đi cùng ID | Mỗi ID có một Screen.proposed_scope trong v1, conditional, reference, deferred. Mỗi ID có Screen.scope_reason và Screen.main_evidence. Mục hoãn có điều kiện xét lại, các mục chạy có owner, ca QA, đường vào, đầu vào và nhánh lỗi |
| ScopeDecision | Phiên bản ma trận bằng SHA-256, edition, người và thời điểm quyết định, ID được nhận/hoãn, câu công bố và ngoại lệ | Chữ ký sản phẩm, kỹ thuật và xác nhận cấu hình phát hành cố định mẫu số. Thay đổi phạm vi tạo quyết định kế tiếp |
| Case | ID Q02, Q03-E, Q03-T, Q04, Q05 hoặc Q06, cấu hình ứng viên, người chạy và revision thiết kế/CAD | Gắn bản gốc, quyền, hash, đơn vị, phép đo, độ không đảm bảo, cách tính sai số và bộ dung sai đã chốt trước khi chạy |
| Observation | Mã ca, ID đối tượng, timestamp hoặc điểm tải, đơn vị, giá trị kỳ vọng/thực tế, dung sai và kết quả | Từng claim có ít nhất một ca đạt và một ca âm thích hợp. Tài liệu có edition và locator, nguồn đã thay giữ được lịch sử theo quyền |
| Run | Commit, SHA-256 đầu vào và artifact, lệnh/runner và phiên bản, môi trường, log, thời điểm và kết quả | Chạy lại tạo lượt mới. Revision thay đổi làm kết quả liên quan mất hiệu lực hiện hành. Thiếu đầu vào hoặc thiếu quyền tạo trạng thái bị chặn |
| ReleaseDecision | Edition, mã ứng viên, danh sách claim đạt/hoãn và phát hiện còn mở, danh tính reviewer và người quyết định | Chỉ ra quyết định sau khi ba lớp nghiệm thu liên kết cùng ứng viên. Biên nhận thử tự động chỉ xác nhận những phép kiểm đã thực hiện |

Các trường trên mô tả hồ sơ nghiệm thu. Trạng thái phát hành và chữ ký nằm trong biên bản do người có thẩm quyền lưu. [Hợp đồng bàn giao](contracts/qualification.md)
