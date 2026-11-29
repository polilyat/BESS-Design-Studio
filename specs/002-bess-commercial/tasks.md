# Backlog thương mại · giữ nguyên ID khi tách PR
Mỗi dòng chỉ đánh dấu x khi có đường dẫn bằng chứng đúng build. Thêm subtask theo thực tế, ghi phụ thuộc và giữ đường về ca nghiệm thu.

- [x] T01 P03/P04 · Mở từ danh mục dự án tới hai tab kết quả trong desktop hiện hành. Tạo provider cho fixture, gắn nhãn nguồn ở viewer/chat/export. QA A03/A04.
- [x] T02 P04 · Render mặt cắt, cell picking, timeline và A/B khóa camera/thang; xử lý tie, thiếu frame và stale. Chạy cả hai nhánh bằng bàn phím/chuột. QA A04/A11.
- [x] T03 P03/P07 · Render cây tín hiệu, đồ thị, cursor, SLD, link F01 sang Bảng cáp; truyền selection vào Chat, hỏi rõ ngưỡng và hiển thị diff. QA A03/A07.
- [ ] T04 P03/P04/P07 · Chạy checklist results-viewer trên bản có thể mở; so với fixture, lưu ảnh, đường mở, export và phát hiện UI. Giao anh bấm thử mốc M1, nhận phản hồi trước khi đóng UI.
- [x] T05 P01 · Tạo dự án, ánh xạ CSV khảo sát X/Y và cao độ Z tùy chọn, kiểm đơn vị, định vị dòng nguồn, hủy và nhập lại, lưu nháp cá nhân, kiểm quyền và mở dự án cũ. [Nghiệm thu A01 hai dự án](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-M2/READOUT.md).
- [x] T06 P02 · Thư viện khối hộp tham số và cụm lắp, biến đổi local/world, bắt lưới, ràng buộc cổng, preview/apply, undo/redo và mở lại. [Nghiệm thu độc lập CAD và Windows](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-M2/review/4fa22f0d/REVIEW.md). [Đối chiếu lớp cao độ trong DXF của 2c441419](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-M2/review/2c441419/REVIEW.md).
- [x] T07 P02/P09 · Tuyến XYZ có giữ trạng thái thiếu cao độ, mặt cắt và tách cụm, khoảng hở và giao thể tích trên khối hộp tham số, BOM, DXF/STEP theo revision. Đạt phạm vi CAD beta A02. Phát hành hồ sơ hai cấp tiếp tục tại T17/A09. [Kiểm độc lập trên bản đóng gói](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-M2/review/a24a25d1/REVIEW.md).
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

## M2 khảo sát và CAD

Bản đóng băng `a24a25d1` bổ sung xuất STEP và sửa ba lỗi tái hiện trên Windows. Bản vẽ lưu được tuyến XYZ đang thiếu cao độ, kết quả điện phụ thuộc giữ trạng thái thiếu dữ liệu. Di chuyển một đỉnh đến cùng vị trí chiếu của đỉnh khác giữ đúng cao độ hoặc yêu cầu xác nhận dữ liệu mơ hồ. Bộ phục hồi nhận cả schema trước khảo sát và schema có nháp cá nhân. Phạm vi A02 là khối hộp quay quanh Z trong hệ trục cục bộ và tuyến polyline. Hồ sơ OEM, kiểm chuẩn solver và môi trường pilot nhiều máy có phép nghiệm thu riêng. [Phiếu M2 và tệp tải từ app](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-M2/READOUT.md)

## Bản tích hợp sau M2 · 29/11/2026

Bản ứng dụng `37a5c100ebb689bb70e619f28d3bc041ac77f070` mở được tại [Studio cục bộ](http://127.0.0.1:43189/). Hai dự án thử nghiệm đi từ khảo sát đến báo cáo. Hải An có hai quyết định ở R9 / CAD 4. Thuận Bắc thiếu căn cứ dòng cho phép và ca nóng, trả về bước 7 tại R4 / CAD 2. Bản đóng gói Windows sửa lỗi nạp DLL khi xuất PDF. [Biên bản và điều kiện nghiệm thu tiếp](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/READOUT.md)

| Nhóm | Phạm vi có bằng chứng | Tiêu chí đang mở |
|---|---|---|
| T08–T12 | ERC định vị đúng cổng và tuyến, kiểm lại sau sửa CAD. Dòng hai chiều được đối chiếu với phép tính tay. API/MCP, hai worker trên một máy, cancel/retry và bài OpenFOAM Poiseuille đã chạy. | So dòng sự cố và bảo vệ, ca nhiệt có truyền nhiệt và số đo, đối chứng OEM và MATLAB/Simscape đúng cấu hình. |
| T13–T16 | Tua lại theo asset, timestamp và revision, xử lý thiếu mẫu, nguồn theo edition và quyền, Chat hỏi rõ đơn vị, hủy/xác nhận và ghi audit. | Tín hiệu thực, nguồn OEM được cấp quyền và đánh giá nghiệp vụ hội thoại mở rộng. |
| T17–T19 | Hồ sơ hai cấp, xuất theo revision, PDF/HTML/JSON/DXF/BOM, di trú và phục hồi bản sao, kiểm quyền theo vai ở API/PostgreSQL. | Máy Windows sạch và LAN hai máy, chứng thư, vận hành seat/offline theo chính sách đã chốt. |
| T20–T22 | Đã ghi tình trạng của 224 ID trong workspace cục bộ. 7 hành động đặc thù có bằng chứng, 68 mở tới màn liên quan và 149 thiếu đường mở trực tiếp. Hai nhánh đã diễn tập trên app cùng bộ hồ sơ xuất. [Đối chiếu từng ID](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/37a5c100ebb689bb70e619f28d3bc041ac77f070/coverage-224.csv) | Chốt phạm vi các edition, kiểm tải và điểm chạm còn thiếu trước phát hành. |

Vòng 2 bắt đầu bằng dự án mới Đông Hải. Bộ đọc STEP độc lập, phép tính hình hộp quay 30°, DXF và BOM đã so với đầu vào khảo sát đã đăng ký dung sai. [Điều kiện, phép đo và tệp thực xuất](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/1c698c5442a709997769c1aab010f6023ed2e7a3/heldout-cad/READOUT.md)

Lần review độc lập của bản `37a5c10` trả về ba việc. Một tuyến thiếu căn cứ dòng cho phép có thể qua duyệt; kết quả chi tiết của bản xuất lịch sử còn mang nhãn hiện hành; ký hiệu revision thiết kế dễ nhầm với hồ sơ. Bản sửa đã bổ sung khai báo phạm vi từng tuyến, tách hiệu lực lúc ký với hiệu lực hiện tại và ghi nhãn thiết kế riêng. Ca Đông Hải còn tái hiện thiếu khung bao khi mở DXF bằng LibreOffice Draw. [Biên bản review trước sửa](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/37a5c100ebb689bb70e619f28d3bc041ac77f070/review/REVIEW.md)

Bản `8c7f26b` đã được reviewer độc lập chấp nhận cho phạm vi phần mềm cục bộ. Ba phát hiện trên đã đóng. DXF sửa khung bao WCS hiển thị đủ bốn đỉnh bệ Đông Hải, ba điểm tuyến và tám nhãn khi in bằng Draw. Bản `5f777e13` bổ sung khóa hai nút chủ đầu tư trên hồ sơ cũ còn thiếu căn cứ cáp và chạy tại [localhost:43189](http://127.0.0.1:43189/). Hồ sơ Phước Sơn R2 tại máy giữ một lỗi đầu vào, vẫn đọc được 0,72 V và 86,4 W. Dữ liệu thử, ước lượng chuyên môn và điều kiện phát hành được quản lý trong [biên bản bàn giao](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/READOUT.md). [Nghiệm thu độc lập 8c](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/8c7f26be813704ba2b090a2f4a34c92c7ad819b4/review/REVIEW.md) · [Đối chứng hai hồ sơ cũ R4 trên bản sửa](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/5f777e131ae6ef82e40d4e32671dd66ffcd5335a/owner-readiness/owner-review-ui.json)
