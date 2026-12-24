# Hợp đồng bàn giao cho QA và người duyệt

| Mốc | Hồ sơ được nhận | Chấp nhận / xử lý ngoại lệ |
|---|---|---|
| Q01 | Ma trận CSV theo ID, danh mục nguồn, coverage baseline, SHA-256 ma trận và biên bản scope | Kiểm khớp ID, hành động và bằng chứng. Owner chốt edition, kỹ sư trưởng chốt giới hạn, release xác nhận nền tảng. Khi thay ma trận phải dẫn tới biên bản mới |
| Q02 | Assembly, giấy phép dùng, bảng datum/cổng/BOM, dung sai ký trước, xuất STEP/DXF/CSV và biên nhận mở lại trên CAD độc lập | Mọi sai khác gắn ID, tọa độ, đơn vị và revision. Bất kỳ sai khác ngoài dung sai cần được xử lý trước claim round-trip |
| Q03-E/T | Điện có topology, đặc tuyến và dòng/thời gian độc lập. Nhiệt có vật liệu, biên, đầu vào nhiệt, hai lưới, điểm đo có thời gian và độ không đảm bảo | Hồ sơ ghi phương pháp so, điều kiện hoạt động, sai số từng điểm, nguồn và phiên bản solver. Thiếu bằng chứng đánh dấu chờ bộ môn |
| Q04 | Chuỗi đo có gap, mapping theo revision, hai edition có locator, tài khoản có và thiếu quyền, log preview/hủy/confirm | Lưu cùng object/time qua viewer–Chat–bản xuất. Ghi trạng thái thiếu mẫu, conflict và tái gửi lệnh. Hủy không ghi, xác nhận chỉ ghi một lần |
| Q05 | Hash và publisher bộ cài, cấu hình Windows/LAN, hai tài khoản tách biệt, dữ liệu backup | Lưu từng phép kiểm cài/nâng cấp/rollback/mất mạng, kết quả từ chối theo vai, lịch sử và revision phục hồi. Che thông tin xác thực trong log |
| Q06 | Hai ID dự án mới, hai nhánh duyệt/trả, bộ chứng cứ có hash, claim và ca âm, danh sách lỗi theo mức độ | Reviewer tái kiểm trên đúng ứng viên. Điều kiện đóng là quyết định có tên người ký, phạm vi và mã build |

Kiểm phần mềm dùng cùng lớp quyền tại API và MCP. Dùng bộ dữ liệu riêng khi chạy lại để giữ lịch sử gốc. [Phiếu ca và cách chạy](../quickstart.md)
