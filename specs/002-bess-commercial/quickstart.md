# Bàn giao cho chat chính
Đích là ứng dụng thương mại trong spec.md. Pilot 001 là một mốc đã có tài liệu và bằng chứng. Lấy nhánh này làm chuẩn sản phẩm; tích hợp commit chỉ thêm specs/002-bess-commercial vào nhánh phát triển mới nhất, bảo toàn việc 0.9.9 đang chạy. Không reset worktree hoặc thay thế dữ liệu của phiên 43183.

1. Đọc spec.md, plan.md, data-model.md, contracts/results-viewer.md, contracts/qualification.md và tasks.md. screen-inventory.csv là bản sao nguyên danh mục nguồn D:/Codex-Resources/40-Code/Releases/BESS-Design-Studio/2026-11-22-C1-Engineering/Danh-muc-224-man.csv. Giữ lại ID và wording khi truy vết; edition tiêu chuẩn ghi trong danh mục phải xác minh với nguồn phát hành trước khi áp vào hồ sơ thật.
2. Trong worktree chứa cả kit và code, chạy:
~~~powershell
$env:SPECIFY_FEATURE='002-bess-commercial'
& ./.specify/scripts/powershell/check-prerequisites.ps1 -Json -RequireTasks -IncludeTasks
python specs/002-bess-commercial/check-kit.py
~~~
3. Chạy $speckit-analyze; dùng $bess-production và $speckit-implement cho T01–04 trước, giữ mô hình/mức effort đã chọn. Nếu danh sách skill của chat chưa refresh, mở SKILL.md của worktree. Dùng branch/worktree riêng cho mỗi agent viết code. Không có solver/license vẫn làm được M1.
4. Đi qua entry point thật. Lần giao đầu có URL hoặc lệnh mở bản QA, mô tả ngắn để bấm lại A và B, commit, ảnh, checklist, lỗi còn mở. Giữ Chat cạnh viewer và báo rõ đây là dữ liệu minh họa. Không tính các task sản phẩm là đã đạt chỉ vì check-kit chạy thành công.
5. Sau mỗi lát cắt, ghi task hoàn thành, commit, spec/test liên quan, dữ liệu và hash, claim chấp nhận, phụ thuộc chưa có, estimate còn lại, bước chạy tiếp. Tôn trọng mốc tuần đã thống nhất; nếu chờ máy/license/OEM thì tiếp tục phần độc lập. Bàn giao reviewer sau khi đóng băng theo docs/QUY_TRINH_NGHIEM_THU.md. Publish cần quyết định của chủ sản phẩm.
