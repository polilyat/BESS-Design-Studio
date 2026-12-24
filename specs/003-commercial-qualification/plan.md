# Kế hoạch nghiệm thu Studio

## Phạm vi và người quyết định

Bộ 001 mô tả pilot nhiều máy, 002 mô tả toàn bộ sản phẩm và 003 đối chiếu hành vi trên một edition/công trình cụ thể. Checkpoint nguồn là `1c5ee435`. Hai manifest trong `deploy/` xác định bộ 37 tài nguyên cho phép thử. Coverage Windows đi kèm ma trận thuộc commit `5f777e131ae6ef82e40d4e32671dd66ffcd5335a`. Giữ các revision, số đo và quyền sử dụng của từng lần thử với đúng nguồn.

Ma trận mới ghép từng ID với tên, thao tác, phản hồi, hồ sơ cần nạp, vai chịu trách nhiệm, ca âm, điều kiện chấp nhận và vị trí biên nhận. Đề xuất xét đủ 224 ID, trong đó 104 ID được đề xuất hoãn khỏi V1 kèm lý do ([biên bản đề xuất](q01-scope-record.md)). Các mục tham chiếu dùng ca đăng ký có giới hạn và các mục có điều kiện ghi rõ engine, tài khoản hoặc hệ điều hành cần thiết. Chủ sản phẩm quyết định edition, kỹ sư trưởng xác nhận giới hạn kỹ thuật và release xác nhận cấu hình chạy. Biên bản cần ghi SHA-256 ma trận, danh sách ID nhận/hoãn, lý do, người ký và thời điểm. Cần quyết định mới khi thay đổi danh sách.

Kiểm riêng từng chức năng, sau đó chạy hai dự án trên cùng build. Ca đủ điều kiện đi hết hai cấp duyệt. Ca thiếu điều kiện trở về bước 7 với lý do. Chạy toàn bộ bộ kiểm trên ứng viên đóng băng và chuyển receipt cho reviewer. Đối chiếu 30 task của các kit trước tại [cross-kit.md](cross-kit.md).

## Thiết kế và đầu ra triển khai

Kiểm ma trận bằng Python chuẩn so trực tiếp khóa ID và hành động với danh mục 002. Khi có bản coverage của QA, so cả trạng thái, đường mở, dẫn chứng và commit. Kết quả của phép kiểm là tính toàn vẹn hồ sơ. [Mô hình dữ liệu](data-model.md)

Ở desktop, React và TypeScript quản lý lựa chọn replay theo đối tượng và thời điểm. Python và PostgreSQL tiếp tục xử lý quyền, revision, trạng thái nguồn và commit đề xuất qua các API hiện có. Tái kiểm OCR bằng Poppler, Tesseract và bộ nhận dạng eng+spa. Giữ kiểm hai lượt cho mọi hàng chứa định danh hoặc giá trị kỹ thuật. [Quyết định kỹ thuật](research.md)

Các pha bên dưới có thể bàn giao riêng. Dùng runner hiện có của từng module, một kho PostgreSQL tạm cho lượt toàn cục và dữ liệu thử riêng cho hai dự án. Ghi build/hashes và lưu biên nhận theo hợp đồng. Đầu vào OEM có giới hạn sử dụng ở lại kho do bộ môn quản lý. [Hợp đồng nghiệm thu](contracts/qualification.md) · [Công việc theo luồng](tasks.md)
