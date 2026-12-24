# Tasks · pilot nhiều máy
Dấu [x] chỉ đi cùng bằng chứng cho đúng build. Các ca đã có của RC2 là baseline đối chiếu.
- [X] T001 (FR01–07) Định danh nền RC2 và trường hợp cần kiểm cho pilot. Ứng viên mới có biên nhận riêng khi đóng băng.
- [ ] T002 (FR02–04) Dùng hai dự án riêng, thử bằng chuột trên bản ứng viên; ghi đúng project ID/revision/cell/port và hai nhánh quyết định. Lưu ảnh và tệp xuất.
- [ ] T003 (FR01,06) Cài mới, nâng cấp và rollback trên Windows sạch; đối chiếu publisher, phiên bản, dữ liệu trước/sau, quyết định và tệp xuất. Tách trạng thái khi thiếu chứng thư hoặc máy.
- [ ] T004 (FR04, FR05) Dùng hai tài khoản trên hai máy được phép. Thử quyền ký, truy cập ngoài dự án, xung đột, tải lại và mất phản hồi sau giao dịch qua API và MCP.
- [ ] T005 (FR03,07) Ghép ca OEM có quyền sử dụng, chốt điều kiện/sai số trước khi so. Ghi kết quả chưa xác minh nếu thiếu tài liệu.
- [ ] T006 (FR01–07) Sửa từng lỗi đã tái hiện tại module sở hữu. Chạy kiểm biệt lập đúng lỗi, sau đó E2E cả nhánh đạt/chặn.
- [ ] T007 (FR06) Khôi phục từ bản sao vào profile mới; so HTML/JSON và tọa độ DXF với revision đã xuất. Đo dung lượng, thu hồi tài nguyên QA đã được thay thế.
- [ ] T008 (FR01–07) Kiểm toàn cục trên bản đóng băng; giao reviewer độc lập sau khi đủ kết quả. Chốt phạm vi được nghiệm thu, claim bị chặn và điều kiện test lại.

## Nhật ký nền RC2

Ngày 29/11/2026, giờ Việt Nam, máy Tran_Long chạy Windows 11 build 26200. Codex phụ trách tích hợp, QA Windows kiểm gói, QA tích hợp kiểm API/MCP và QA bộ môn kiểm cơ sở nhiệt. Khi bắt đầu T001 còn 61% hạn mức tuần. Mốc dừng 30% áp dụng ở thời điểm đó đã được người dùng gỡ sau lượt kiểm M2. Bộ cài 0.9.8 từ mã ứng dụng `61ce2099` có SHA-256 `7a441a0aac9bb38678a0a7fef3a9c5894b84f82a1757967cc424fc4101aa11e7`. Mã JavaScript ở cổng 43183 khớp bản giao. [Định danh và phục hồi đã chạy](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/SpecKit-001/frozen-replay.json)

| Task | Đã quan sát trên 0.9.8 | Bằng chứng / điều kiện làm tiếp |
| --- | --- | --- |
| T002, T007 | Bằng chứng thao tác native của đúng hai dự án được đối chiếu lại theo hash. Tại lượt mới, khôi phục 3 SQLite vào một profile mới. R3 hồ sơ 6 và N48 hồ sơ 10 khớp nguyên lịch sử và bốn tệp HTML/JSON. N48 CAD 3 hồ sơ 5 có P1 ở (2000, 1500) mm trong DXF. Đã thu hồi profile thử 114.688 byte. | [19 ảnh và bản xuất native](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/RC2-Native-61ce2099/README.md) · [Lệnh đối chiếu có thể chạy lại](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/SpecKit-001/qualify_frozen.py) |
| T003 | Sidecar 0.9.7 ghi hồ sơ C1 r1, RC2 mở được, hai tệp HTML/DXF khớp byte. Sau khi RC2 ghi r2, khôi phục bản sao r1 vào profile riêng và mở được bằng 0.9.7. Bộ cài RC2 chưa ký, Windows Sandbox trên máy hiện tại đang tắt. | QA Windows cần máy sạch và bộ cài ký đúng kênh `com.bessdesign.studio.candidate`. [Biên bản và hướng dẫn](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/SpecKit-001/windows/T003-windows-run-card.md) |
| T004 | Hai tài khoản trên cùng một máy. API từ chối ghi ngoài quyền, lưu từ revision cũ, ký sai thứ tự và dùng lại cùng danh tính. Ca mất phản hồi sau khi lưu đọc lại được R5, hai quyết định. MCP đóng gói chỉ liệt kê sáu công cụ C1 và từ chối `get_design_workspace`. | Sửa MCP rồi thử lại trên phần mềm đóng gói. Phép thử vật lý còn cần máy thứ hai. [Từng kết quả](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/SpecKit-001/lan/result.json) |
| T005, T006 | Khi thiếu hồ sơ OEM có khai báo, RC2 chặn. Đánh dấu có tệp và ghi câu chữ bất kỳ lại làm dòng minh chứng hiện Đạt. Đổi ranh giới đo và giữ nguyên nguồn/khung cũng làm phép kiểm nhiệt báo Đạt trên cơ sở cũ. | Cần sửa hai hành vi và tái kiểm trên ứng viên mới. Thẩm định OEM vật lý cần bộ môn và bộ đo được phép sử dụng. [Tái hiện bằng sidecar đóng gói](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/SpecKit-001/oem/rc2-fr07-receipt.json) |

**Điểm chạy tiếp.** Giữ phiên RC2 tại 43183. Ứng viên mới dùng số 0.9.9, cùng kênh candidate. Sau khi tích hợp các sửa đổi, cần ghi commit và hash mới, chạy T002/T006/T007 trên ứng viên đó, rồi xét T008 theo phạm vi đã thử. [Ước lượng và người phụ trách](plan.md)
