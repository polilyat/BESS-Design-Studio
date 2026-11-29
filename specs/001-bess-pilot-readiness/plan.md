# Kế hoạch kỹ thuật
1. Đọc biên bản RC2 và đối chiếu build đang phục vụ. Lập bảng claim → FR → người chịu trách nhiệm → bằng chứng hiện có → phần thiếu. Chọn việc đầu tiên có thể chạy thực tế; khi thiếu chứng thư/máy/OEM, vẫn làm các phần độc lập.
2. Dùng apps/desktop cho tương tác, packages/bess-core cho domain và storage, deploy cho cài đặt/khôi phục. Tái hiện lỗi qua entry point người dùng trước khi thay đổi. Tách sửa quy tắc và sửa cách trình bày; giữ hợp đồng cũ khi hỗ trợ mở hồ sơ cũ.
3. Đối chiếu API/MCP với revision và membership theo docs/C1_REVIEW_API_MCP.md. Kiểm cả LAN có hai máy, đường truyền gián đoạn sau khi ghi và tải lại để xác định kết quả. Dùng workspace QA riêng.
4. Chạy ba lớp nghiệm thu. Đóng băng commit/bộ cài/sidecar và hash, giao reviewer đọc diff, bằng chứng và kết quả. Nếu sửa, cập nhật hash và tái kiểm tập bị ảnh hưởng.
5. Bàn giao bảng đạt/chặn theo claim, lỗi tái hiện, cách rollback và việc cần người dùng quyết định. Estimate tách thời gian kỹ sư và thời gian chờ máy, chứng thư, tài liệu OEM. Cập nhật sau baseline.
**Ưu tiên thực hiện:** định danh build → hồi quy hai nhánh → cài/nâng cấp/khôi phục → LAN và OEM (có thể độc lập) → review. Bảo toàn phiên 43183 và bản pilot hiện hữu.
