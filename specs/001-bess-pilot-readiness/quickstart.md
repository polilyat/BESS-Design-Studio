# Bắt đầu từ chat chính
Worktree D:/BESS-Work-Scratch/spec-kit-bess. Nguồn BESS cf33980; CLI 1.4.5 lấy từ github/spec-kit tại commit 6ba8beefff8d6408cadd62038e92d459093e33a8. CLI riêng tại D:/Codex-Resources/40-Code/Environments/bess-spec-kit/Scripts/specify.exe. Không cần chạy lại init. Khi chuyển checkout, đặt biến trong phiên PowerShell như ví dụ.

~~~powershell
Set-Location D:/BESS-Work-Scratch/spec-kit-bess
$env:SPECIFY_FEATURE = '001-bess-pilot-readiness'
& ./.specify/scripts/powershell/check-prerequisites.ps1 -Json -RequireTasks -IncludeTasks
~~~

**Lệnh giao cho chat chính**  
Làm việc trong worktree ở trên. Đọc constitution, spec, plan, data-model, contracts, tasks và research của feature 001. Chạy $speckit-analyze để đối chiếu; dùng $bess-production cùng $speckit-implement để làm từng task đủ điều kiện. Nếu skill chưa hiển thị trong chat đã mở, đọc trực tiếp SKILL.md tương ứng trong .agents/skills của worktree rồi thực hiện. Giữ chat cạnh viewer và giữ phiên 43183. Khi gặp lỗi có thể sửa, sửa rồi tái kiểm. Khi thiếu điều kiện bên ngoài, ghi rõ bằng chứng còn thiếu và làm tiếp phần độc lập. Trước mốc dừng 30% hạn mức tuần còn lại, ghi task cuối đã xác minh, diff, lệnh chạy lại và task kế tiếp. Hoàn tất ba lớp nghiệm thu rồi mới mời reviewer. Báo riêng phần đạt, phần chưa thử, điều kiện để chốt pilot và estimate còn lại. Không publish từ lệnh bàn giao này.

**Nhật ký cho mỗi lần chạy**  
Ngày/giờ và máy | commit + hash | FR/task | dữ liệu và revision | thao tác | kỳ vọng | thực tế | tệp bằng chứng | đạt/lỗi/bị chặn | người thực hiện. Đặt bằng chứng thử mới trong thư mục QA riêng; giữ nguyên gói RC2 để đối chiếu.

**Gỡ kit khi cần**  
CLI nằm riêng trong môi trường bess-spec-kit. Worktree và nhánh chứa tài liệu/skills, không có dịch vụ thường trú. Trước khi gỡ worktree hoặc môi trường, kiểm git status và lưu công việc mới.
