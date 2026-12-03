# Đối chiếu 30 task của Kit 001 và 002

Cột trạng thái chép theo danh sách task tại checkpoint 1c5ee435. Kiểm trên candidate mới theo yêu cầu từng dòng. Quyết định thương mại nằm ở Q01–Q06.

| Kit / task | Công việc theo bộ gốc | Trạng thái ghi tại baseline | Mốc 003 | Điều cần tái kiểm |
|---|---|---|---|---|
| [001 / T001](../001-bess-pilot-readiness/tasks.md) | (FR01–07) Định danh nền RC2 và trường hợp cần kiểm cho pilot | Đã đánh dấu | Q01 / Q06 | Ghi commit và edition ứng viên. |
| [001 / T002](../001-bess-pilot-readiness/tasks.md) | (FR02–04) Dùng hai dự án riêng, thử bằng chuột trên bản ứng viên | Mở | Q06 | Hai project ID, revision, hai nhánh quyết định và receipt xuất. |
| [001 / T003](../001-bess-pilot-readiness/tasks.md) | (FR01,06) Cài mới, nâng cấp và rollback trên Windows sạch | Mở | Q05 | Cần bộ cài ký trên Windows sạch và so dữ liệu sau rollback. |
| [001 / T004](../001-bess-pilot-readiness/tasks.md) | (FR04, FR05) Dùng hai tài khoản trên hai máy được phép | Mở | Q05 | Hai máy LAN, hai danh tính và quyền đọc/ghi sau khi mất mạng. |
| [001 / T005](../001-bess-pilot-readiness/tasks.md) | (FR03,07) Ghép ca OEM có quyền sử dụng, chốt điều kiện/sai số trước khi so | Mở | Q02 / Q03 | Cần hồ sơ OEM có quyền và dung sai độc lập. |
| [001 / T006](../001-bess-pilot-readiness/tasks.md) | (FR01–07) Sửa từng lỗi đã tái hiện tại module sở hữu | Mở | Q04 / Q06 | Hồi quy riêng rồi chạy end-to-end trên cùng ứng viên. |
| [001 / T007](../001-bess-pilot-readiness/tasks.md) | (FR06) Khôi phục từ bản sao vào profile mới | Mở | Q05 / Q06 | Khôi phục profile sạch và đối chiếu revision, JSON/HTML và tọa độ DXF. |
| [001 / T008](../001-bess-pilot-readiness/tasks.md) | (FR01–07) Kiểm toàn cục trên bản đóng băng | Mở | Q06 | Toàn cục và reviewer độc lập trên ứng viên cuối. |
| [002 / T01](../002-bess-commercial/tasks.md) | Mở từ danh mục dự án tới hai tab kết quả trong desktop hiện hành | Đã đánh dấu | Q03 | Đối chiếu fixture với viewer và báo cáo cùng revision. |
| [002 / T02](../002-bess-commercial/tasks.md) | Render mặt cắt, cell picking, timeline và A/B khóa camera/thang | Đã đánh dấu | Q03 / Q04 | Đối chiếu cell, đơn vị, thang A/B và gap trên cùng frame. |
| [002 / T03](../002-bess-commercial/tasks.md) | Render cây tín hiệu, đồ thị, cursor, SLD, link F01 sang Bảng cáp | Đã đánh dấu | Q03 / Q04 | Từ SLD/chẩn đoán tới tuyến, Chat dùng đúng selection. |
| [002 / T04](../002-bess-commercial/tasks.md) | Chạy checklist results-viewer trên bản có thể mở | Mở | Q03 / Q06 | Receipt thao tác desktop, ảnh và bản xuất đúng ca. |
| [002 / T05](../002-bess-commercial/tasks.md) | Tạo dự án, ánh xạ CSV khảo sát X/Y và cao độ Z tùy chọn, kiểm đơn vị, định vị dòng nguồn, hủy và nhập lại, lưu nháp cá nhân, kiểm quyền và mở dự án cũ | Đã đánh dấu | Q01 | Đối chiếu preview, hủy, lưu nháp và mở lại hồ sơ khảo sát. |
| [002 / T06](../002-bess-commercial/tasks.md) | Thư viện khối hộp tham số và cụm lắp, biến đổi local/world, bắt lưới, ràng buộc cổng, preview/apply, undo/redo và mở lại | Đã đánh dấu | Q02 | Lưu biến đổi, ràng buộc, undo/redo và mở lại cùng instance. |
| [002 / T07](../002-bess-commercial/tasks.md) | Tuyến XYZ có giữ trạng thái thiếu cao độ, mặt cắt và tách cụm, khoảng hở và giao thể tích trên khối hộp tham số, BOM, DXF/STEP theo revision | Đã đánh dấu | Q02 | Đo khoảng hở, BOM, STEP/DXF với dung sai đã ký. |
| [002 / T08](../002-bess-commercial/tasks.md) | Gắn SLD, terminal và Bảng cáp với cùng ID | Mở | Q03-E | Đối chứng ERC/điện áp/ampacity và định vị đúng terminal. |
| [002 / T09](../002-bess-commercial/tasks.md) | Phiên bản hóa result/job API, quota, timeout, cancel/retry, dedup, stale và artifact manifest | Mở | Q03 / Q05 | Kiểm queue/retry/quota và quyền API/MCP cùng revision. |
| [002 / T10](../002-bess-commercial/tasks.md) | Implement adapter Simscape/MATLAB cho phạm vi mô hình đã chọn | Mở | Q03-E | Ghi danh tính native hoặc solver thay thế, hash model, dấu và timebase. |
| [002 / T11](../002-bess-commercial/tasks.md) | Adapter OpenFOAM: chọn geometry, patch/mesh, boundary, heat sources, hội tụ, import field và mapping cell | Mở | Q03-T | Đo sensitivity theo lưới, cân bằng nhiệt, map trường về cell. |
| [002 / T12](../002-bess-commercial/tasks.md) | Chốt tài liệu nhà sản xuất và tolerance với bộ môn, so benchmark và đo độc lập, công bố giới hạn theo study | Mở | Q02 / Q03 | Cần đo độc lập, tài liệu nhà sản xuất và dung sai đã duyệt. |
| [002 / T13](../002-bess-commercial/tasks.md) | Map geometry/asset/sensor, ingest chỉ đọc, quality và timestamp | Mở | Q04 | Xuất cùng asset, sensor, thời điểm, chất lượng và revision. |
| [002 / T14](../002-bess-commercial/tasks.md) | Version hóa kho OEM/tiêu chuẩn theo project, quyền tài liệu và quyền xuất | Mở | Q04 | Đối chiếu locator, quyền, quyền xuất và đổi edition. |
| [002 / T15](../002-bess-commercial/tasks.md) | Tools read/preview/commit có quyền, session context, câu hỏi xác nhận, citation và audit | Mở | Q04 / Q05 | Hủy, confirm một lần, retry, conflict và API/MCP theo vai. |
| [002 / T16](../002-bess-commercial/tasks.md) | Chạy luồng hỏi từ cell nóng đến nguồn, so frame twin, đề xuất sửa CAD, hủy/commit rồi chạy lại | Mở | Q04 / Q06 | Trace cell → nguồn → replay → sửa/hủy → chạy lại. |
| [002 / T17](../002-bess-commercial/tasks.md) | Workflow ký hai cấp, trả về bước 7, hồ sơ đề xuất, export PDF/HTML/JSON/DXF/CSV, restore và lưu lịch sử | Mở | Q05 / Q06 | Đối chiếu hai nhánh ký, trả, restore và hồ sơ theo revision. |
| [002 / T18](../002-bess-commercial/tasks.md) | Cô lập tổ chức/project, quản trị seat và offline, quản lý secret và diagnostic | Mở | Q05 | Thu hồi khi đang đăng nhập; kiểm cô lập dự án và bảo vệ secret. |
| [002 / T19](../002-bess-commercial/tasks.md) | CI, dependency/license inventory, bản ký, migration/rollback, backup và restore, hướng dẫn người dùng/admin/support | Mở | Q05 | Installer/publisher, migration, rollback, backup trên Windows. |
| [002 / T20](../002-bess-commercial/tasks.md) | Đối chiếu từng ID trong screen-inventory.csv với entry point build thật, task và bằng chứng | Mở | Q01 | Ghép 224 ID theo hành động và bằng chứng; ký phạm vi. |
| [002 / T21](../002-bess-commercial/tasks.md) | QA biệt lập → E2E hai dự án → toàn cục trên môi trường ship | Mở | Q05 / Q06 | Hai dự án mới, LAN, cài sạch, tải và accessibility. |
| [002 / T22](../002-bess-commercial/tasks.md) | Đóng băng commit + hash + evidence, reviewer độc lập, sửa rồi kiểm lại trên build mới | Mở | Q06 | Đóng băng hash, lưu phát hiện, review độc lập và ký. |

[Kết quả và tám điều kiện ký](verification.md) · [Ma trận 224 ID](q01-screen-matrix.csv)
