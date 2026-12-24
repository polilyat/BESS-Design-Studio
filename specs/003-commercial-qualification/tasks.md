# Công việc Spec 003

Dấu ở từng dòng giữ trạng thái ghi nhận trong lịch sử Kit 003. Tám ô trống là tám điều kiện ký còn mở. Từng kết quả thử trên bản tái dựng có biên nhận riêng trong [verification.md](verification.md). Các phép thử mẫu và các đợt nghiệm thu công trình có mục công việc riêng.

## 1. Chuẩn bị

- [x] T001 Xác định mốc ứng dụng và hai kho chứng cứ của 001/002 trong plan.md.
- [x] T002 Ghi sáu luồng và tiêu chí SC-01–06 trong spec.md, đối chiếu hiến chương 1.0.

## 2. Hợp đồng dùng chung

- [x] T003 Định nghĩa bản ghi và điều kiện chuyển mốc trong data-model.md và contracts/qualification.md.
- [x] T004 Ghi cách nhận đầu vào, đơn vị, dung sai và bằng chứng ca âm vào quickstart.md.

## 3. US1 · Sản phẩm xét từng ID (P1)

- [x] T005 [US1] Ghép danh mục với baseline theo Screen.id và ghi Screen.proposed_scope cho từng ID trong q01-screen-matrix.csv theo data-model.md.
- [x] T006 [US1] Kiểm tự động danh mục, các cột bắt buộc và baseline đối chiếu trong check-kit.py, thử đầu vào bị đổi hoặc thiếu ID.
- [ ] T007 [US1] Gắn SHA-256 của ma trận được duyệt vào biên bản Q01 (bản đề xuất: q01-scope-record.md) theo contracts/qualification.md, nhận quyết định của chủ sản phẩm, kỹ sư trưởng và release.

## 4. US2 · CAD đối chứng (P1)

- [x] T008 [US2] Chạy hồi quy CAD, STEP/DXF/BOM, so biên nhận với baseline trong verification.md.
- [ ] T009 [US2] Hoàn tất ca OEM độc lập Q02 của quickstart.md, lưu bảng lệch, xuất/nhập lại và bằng chứng ba ca âm.

## 5. US3 · Điện và nhiệt (P1)

- [x] T010 [US3] Chạy lại hồi quy điện và các fixture solver đủ môi trường, dẫn log và giới hạn trong verification.md.
- [ ] T011 [US3] Nộp đối chứng Q03-E của quickstart.md cho ca sự cố và phối hợp từ bộ môn, kèm ca thiếu dữ liệu và revision cũ.
- [ ] T012 [US3] Nộp Q03-T với hai lưới, nhiệt độ đo và chênh lệch từng điểm theo quickstart.md, kèm ca job lỗi.

## 6. US4 · Twin, nguồn và Chat (P2)

- [x] T013 [US4] Tại apps/desktop/src/features/design-workspace/evidence/TwinViewer.tsx gắn con trỏ với đúng asset và thời gian. Kiểm trường hợp thiếu, đổi lựa chọn, trả lời chậm và chọn thủ công.
- [x] T014 [US4] Chạy ca quyền và thay edition trong packages/bess-core/tests/test_design_evidence.py cùng luồng xác nhận, hủy, conflict và tái gửi bằng dữ liệu thử. Ghi lớp kiểm đã chạy trong verification.md.
- [ ] T015 [US4] Theo contracts/qualification.md, tái lập viewer–nguồn–Chat–bản xuất với chuỗi đo thực có quyền và kỹ sư độc lập.

## 7. US5 · Phân phối và khôi phục (P2)

- [x] T016 [US5] Đồng bộ phép kiểm danh mục trong packages/bess-core/tests/test_c1_review.py với contract job. Chạy kiểm quyền và hai cấp duyệt trên PostgreSQL.
- [x] T017 [US5] Chạy kiểm xuất, sao lưu và khôi phục hồ sơ phần mềm trong packages/bess-core/tests/test_workspace_delivery.py, lưu kết quả trong verification.md.
- [ ] T018 [US5] Thực hiện Q05 trên bộ cài ký, hai máy Windows và LAN theo contracts/qualification.md, lưu hash/publisher và bảng quyền trước/sau thu hồi.

## 8. US6 · Ứng viên phát hành (P3)

- [x] T019 [US6] Chẩn đoán và kiểm lại OCR bằng bản vẽ scan tại packages/bess-core/tests/test_oem_scan_workflow.py, giữ kiểm ngưỡng và đồng thuận hai lượt.
- [x] T020 [US6] Build desktop, chạy ba lớp kiểm phần mềm khả dụng và ghi log/giới hạn trong verification.md, đối chiếu kết quả các Kit 001–003.
- [ ] T021 [US6] Khi đã ký Q01, thực hiện từng hành động được nhận trong q01-screen-matrix.csv trên ứng viên, bổ sung đường vào và ca âm còn thiếu theo từng ID.
- [ ] T022 [US6] Đóng băng cùng build cho hai dự án mới, chạy cả hai nhánh đầu–cuối qua môi trường ship, giao reviewer độc lập và lập quyết định Q06 theo contracts/qualification.md.

## Phụ thuộc và bàn giao

T001–T004 định danh đầu vào chung. Sau T005, có thể làm song song phép kiểm hồ sơ, hồi quy CAD, điện/nhiệt, quyền và giao diện twin. T007 chốt mẫu số trước T021. T009, T011–T012, T015 và T018 cần hồ sơ và môi trường ghi trong từng ca. Sau khi có các kết quả theo phạm vi đã ký, T022 đối chiếu claim với cùng mã build. Một ca bị chặn giữ nguyên ô mở và chỉ rõ người hoặc đầu vào đang chờ.

## 9. Đối chiếu sau triển khai

Các mục còn thiếu đã có task mở. T007 chặn mẫu số, T009/T011/T012 chặn claim CAD và điện/nhiệt theo công trình. T015/T018 chặn nghiệm thu dữ liệu thực và bản ship. T021/T022 giữ phần hành động còn thiếu và quyết định phát hành. Xem kết quả kiểm chéo theo từng Kit và build trong [biên nhận](verification.md).
