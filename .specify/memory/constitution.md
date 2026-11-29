# BESS Design Studio · Quy ước phát triển 1.0
Áp dụng từ 29/11/2026 cho desktop, sidecar, dịch vụ Studio và worker. Chủ trì kỹ thuật duyệt thay đổi quy tắc nghiệp vụ; thay đổi phạm vi phát hành cần người phụ trách phát hành chấp thuận.
1. Mỗi số liệu kỹ thuật phải truy ra dự án, phiên bản thiết kế/CAD, ca tính, đơn vị, nguồn và phiên bản quy tắc. Tách giá trị mẫu, giá trị tính và giá trị đã xác minh độc lập.
2. Viewer và Chat dùng chung ngữ cảnh đối tượng. Trước lệnh làm thay đổi thiết kế, hiển thị đối tượng, đơn vị, chênh lệch và ảnh hưởng đến kết quả. Hỏi khi thiếu đầu vào có thể làm thay đổi kết luận. Hủy phải giữ nguyên revision.
3. Desktop dùng hợp đồng IPC có kiểu. Domain Python sở hữu quy tắc kỹ thuật. API, MCP và GUI dùng chung kiểm tra membership, quyền và revision. Token đăng nhập thuộc hồ sơ Windows của người gửi. Worker chỉ chạy fixture đã đăng ký.
4. Quyết định kỹ thuật của kỹ sư trưởng đi trước quyết định của chủ đầu tư. Khi trả hồ sơ, giữ nguyên dấu vết và đưa kỹ sư về đúng đối tượng ở bước 7.
5. Kiểm biệt lập, đầu-cuối và toàn cục theo docs/QUY_TRINH_NGHIEM_THU.md. Reviewer độc lập chỉ nhận gói đã đóng băng. Phát hiện có tác động phải được tái kiểm trên bản sửa.
6. Mỗi agent viết code có worktree riêng. Giữ dữ liệu nguồn và hồ sơ nghiệm thu. Xác định chủ sở hữu trước khi thu hồi dữ liệu tạm. Việc phát hành ra ngoài cần quyết định riêng.
