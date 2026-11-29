# Backlog thương mại · giữ nguyên ID khi tách PR
Mỗi dòng chỉ đánh dấu x khi có đường dẫn bằng chứng đúng build. Thêm subtask theo thực tế, ghi phụ thuộc và giữ đường về ca nghiệm thu.

- [x] T01 P03/P04 · Mở từ danh mục dự án tới hai tab kết quả trong desktop hiện hành. Tạo provider cho fixture, gắn nhãn nguồn ở viewer/chat/export. QA A03/A04.
- [x] T02 P04 · Render mặt cắt, cell picking, timeline và A/B khóa camera/thang; xử lý tie, thiếu frame và stale. Chạy cả hai nhánh bằng bàn phím/chuột. QA A04/A11.
- [x] T03 P03/P07 · Render cây tín hiệu, đồ thị, cursor, SLD, link F01 sang Bảng cáp; truyền selection vào Chat, hỏi rõ ngưỡng và hiển thị diff. QA A03/A07.
- [ ] T04 P03/P04/P07 · Chạy checklist results-viewer trên bản có thể mở; so với fixture, lưu ảnh, đường mở, export và phát hiện UI. Giao anh bấm thử mốc M1, nhận phản hồi trước khi đóng UI.
- [ ] T05 P01 · Hoàn thiện tạo dự án/nhập khảo sát, validation đơn vị và quyền, migration dự án đang có. A01.
- [ ] T06 P02 · Dựng thư viện part/assembly, tham số, transform, snap/ràng buộc; preview/apply, undo/redo và mở lại. A02.
- [ ] T07 P02/P09 · Hoàn thiện tuyến 3D, section/explode, clearance/clash, BOM và bản vẽ DXF có revision; xử lý input hỏng và round-trip. A02/A09.
- [ ] T08 P03 · Gắn SLD, terminal và Bảng cáp với cùng ID; ERC, sụt áp, tổn hao, ampacity theo profile nguồn. Cross-check độc lập và chọn lỗi về đúng đối tượng. A03.
- [ ] T09 P08 · Phiên bản hóa result/job API, quota, timeout, cancel/retry, dedup, stale và artifact manifest. Test qua server và MCP theo role. A08.
- [ ] T10 P03/P08 · Implement adapter Simscape/MATLAB cho phạm vi mô hình đã chọn; import log, dấu nạp/xả, tra nguồn và timebase. Mở đúng chart của M1. Kiểm reference ngắn mạch/phối hợp trước mở claim. A03/A08.
- [ ] T11 P04/P08 · Adapter OpenFOAM: chọn geometry, patch/mesh, boundary, heat sources, hội tụ, import field và mapping cell. Kiểm sensitivity và cân bằng năng lượng. A04/A08.
- [ ] T12 P03/P04 · Chốt tài liệu nhà sản xuất và tolerance với bộ môn, so benchmark và đo độc lập, công bố giới hạn theo study. A03/A04.
- [ ] T13 P05 · Map geometry/asset/sensor, ingest chỉ đọc, quality và timestamp; replay và so simulation/measurement, mất frame và lịch sử mapping. A05.
- [ ] T14 P06 · Version hóa kho OEM/tiêu chuẩn theo project, quyền tài liệu và quyền xuất; retrieval có locator; migration khi thay edition. A06.
- [ ] T15 P07 · Tools read/preview/commit có quyền, session context, câu hỏi xác nhận, citation và audit; chống ghi lặp và dùng đề xuất đã stale. A07/A08.
- [ ] T16 P07/P05/P06 · Chạy luồng hỏi từ cell nóng đến nguồn, so frame twin, đề xuất sửa CAD, hủy/commit rồi chạy lại. A05–A08.
- [ ] T17 P09 · Workflow ký hai cấp, trả về bước 7, hồ sơ đề xuất, export PDF/HTML/JSON/DXF/CSV, restore và lưu lịch sử. A09.
- [ ] T18 P10 · Cô lập tổ chức/project, quản trị seat và offline, quản lý secret và diagnostic; kiểm ma trận quyền API/MCP, export và thu hồi quyền. A06/A09/A10.
- [ ] T19 P10 · CI, dependency/license inventory, bản ký, migration/rollback, backup và restore, hướng dẫn người dùng/admin/support. A10.
- [ ] T20 P01–10 · Đối chiếu từng ID trong screen-inventory.csv với entry point build thật, task và bằng chứng. Đánh dấu implemented/partial/blocked/out-of-edition và lý do. A12.
- [ ] T21 P01–10 · QA biệt lập → E2E hai dự án → toàn cục trên môi trường ship. Đo tải, accessibility và retry, LAN hai máy và cài Windows sạch. A01–A12.
- [ ] T22 P01–10 · Đóng băng commit + hash + evidence, reviewer độc lập, sửa rồi kiểm lại trên build mới. Lập release matrix và hồ sơ quyết định theo edition. A12.

## M1 bàn giao duyệt trải nghiệm ngày 29/11/2026

Bản `21ca888d1819e213fc76a044d51381e682061a66` phục vụ trên [localhost:43186](http://localhost:43186/). Mở dự án **R1 · so sánh làm mát A/B**, rồi mở **Nhiệt** hoặc **Điện** trên thanh Kết quả. Dự án R1 thứ hai có một mẫu thiếu để thử nhánh chặn. T04 đã hoàn thành kiểm phần mềm và được reviewer chấp nhận trong phạm vi viewer minh họa. Phần phản hồi giao diện của chủ sản phẩm đang mở. [Hồ sơ M1](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-M1/READOUT.md)

Điểm chạy tiếp là T05 / A01. Backend đã có DesignBasis, bản lưu theo revision và kiểm quyền ở workspace. Phần còn thiếu ở luồng nhập khảo sát là ánh xạ cột tệp hiện trường, nhận diện đơn vị theo đại lượng, báo đúng ô sai, preview có nguồn, lưu nguyên tử và xử lý nhập lặp. Bắt đầu với bảng thiết bị/cổng từ hai dự án, thử hủy và xung đột revision trước khi nối tới CAD. Ước lượng ban đầu 2–4 ngày công cho lát cắt CSV đầu tiên gồm UI, API, lưu/mở lại và QA hai dự án, với giả thiết được chốt một mẫu bảng và một hệ tọa độ cục bộ. T06–T08 ước lượng tiếp sau khi biết độ phức tạp assembly, ràng buộc và phạm vi điện. Solver, hồ sơ OEM và môi trường pilot nhiều máy có điều kiện nghiệm thu riêng.
