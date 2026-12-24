# Lộ trình theo lát cắt sản phẩm
001 là hồ sơ pilot đã chạy. 002 là đặc tả đích. Trước khi nhận việc, đọc git log và quickstart của cả hai feature; ghi commit đang tích hợp và hash của bản đang thử riêng biệt. Dùng lại thay đổi MCP/OEM đã tích hợp ở 9675f19; tái kiểm khi gói ứng viên thay đổi.

| Mốc | Thứ tự và phụ thuộc | Bằng chứng ra mốc |
|---|---|---|
| M1 duyệt trải nghiệm | T01–04 trước. Fixture + viewer + Chat + kiểm bằng chuột; song song đo baseline repo. | Anh mở được app, bấm A/B và đường cong, xem trạng thái nguồn, phản hồi và chọn thay đổi UI. |
| M2 mô hình thiết kế | T05–08. Project, linh kiện, tọa độ và revision trước parametric CAD/điện. | Dự án mới từ khảo sát đến bản vẽ/BOM/SLD, lưu và mở lại sau sửa. |
| M3 kết quả vật lý | T09–12 sau hợp đồng M1/M2. Adapters, worker, bộ benchmark độc lập và độ tin cậy theo từng phạm vi. | Cùng UI đọc được kết quả engine thật có provenance; giới hạn áp dụng và sai số được ký. |
| M4 tri thức, twin và trợ lý | T13–16 dùng ID, quyền và provenance từ M2/M3. Có thể làm trước retrieval và twin replay bằng fixture. | Một người khác truy được nguồn và phát lại đúng thời điểm; đề xuất qua Chat có diff/confirm. |
| M5 bàn giao thương mại | T17–22. Có thể chuẩn bị CI, máy thử và migration từ M1. | Gói ký, hồ sơ nghiệm thu từng claim, tài liệu người dùng/quản trị, quy trình hỗ trợ, phục hồi và quyết định go/hold. |

**Kiến trúc triển khai.** Giữ composition/Dockview tại apps/desktop/src/app. Các feature cad, electrical, scene, simulation, knowledge, chat và design-workspace trao đổi selection qua public contract. Tauri IPC và HTTP/MCP dùng cùng service nghiệp vụ. Python core quản trị đơn vị, revision và quy tắc; storage lưu snapshot, audit và manifest artifact. Server chịu membership/job. Adapter chỉ chuẩn hóa I/O và gọi công cụ có license ở worker thích hợp. Không đưa SDK solver vào renderer. Khi làm từng lát cắt, kiểm source/callers hiện tại trước khi tạo module mới.

**Đưa vào vận hành.** Desktop có profile local dùng thử; dịch vụ chia sẻ có danh tính thật, ranh giới tenant/project, DB và artifact store có backup nhất quán. CI dựng từ dependency lock, test domain/adapter/API/UI, tạo installer có hash và danh sách dependency/license. Môi trường dev, QA và release có kho dữ liệu riêng. Ghi log có correlation ID; loại token/nội dung hồ sơ khỏi diagnostic mặc định. Admin có thể xuất chẩn đoán có chọn lọc và xóa dữ liệu theo chính sách tenant. Kênh cập nhật xác minh chữ ký; cài lỗi phục hồi nguyên dữ liệu và mở bản trước.

**Quản lý các quyết định chưa chốt.** Chủ sản phẩm chốt SKU, thị trường, ngôn ngữ, offline grace, hỗ trợ và retention. Chủ trì kỹ thuật chốt edition/điều khoản áp dụng, fidelity, dữ liệu OEM, dung sai và máy chuẩn cho hiệu năng. Ghi decision ID, chủ sở hữu, giả thiết tạm và claim bị ảnh hưởng. Mock có thể triển khai ngay. Estimate theo từng mốc sau khi đo baseline; tách thời gian lập trình, chờ license/máy và thời gian thẩm định.
