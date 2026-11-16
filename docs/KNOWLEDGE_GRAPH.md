# Đồ thị tri thức dự án

Mở **Tri thức** trên thanh bên trái của BESS Design Studio. Chọn một nút để xem thuộc tính, nguồn và các liên kết. Có thể tìm theo tên tiếng Việt, mã linh kiện hoặc số hiệu văn bản, lọc theo loại nút, phóng to, kéo vùng xem và duyệt đồ thị cục bộ từ một đến ba bước. **Mở trong Studio** chọn đúng linh kiện, cổng, tuyến cáp, hồ sơ, revision hoặc kết quả solver. Tài liệu có trong danh mục nội bộ đọc được ngay từ nút. Nguồn HTTPS mở trong trình duyệt mặc định.

Trong Chat dùng `/knowledge Rack 05` hoặc `/knowledge QCVN 06`. LangGraph truy xuất các nút khớp và quan hệ lân cận. Chat có thể trả kết quả tra cứu khi chưa liên kết ChatGPT. Khi dùng ChatGPT, tập con đó là dữ liệu tham chiếu của lượt. Nút kết quả trong Chat mở đồ thị của dự án hiện tại.

## Nguồn và quyền

- Linh kiện, kích thước, tọa độ, cổng, tuyến và chẩn đoán lấy từ revision đang lưu. Mã vật tư và trạng thái vật liệu lấy từ BOM mẫu.
- Thư viện quy chuẩn lấy từ `fixtures/standards.json`. Chủ đề, tài liệu đã chọn và quan hệ tham khảo lấy từ `fixtures/knowledge.json`. Quan hệ theo chủ đề hỗ trợ tìm đường. Trạng thái áp dụng lấy từ hồ sơ của dự án.
- Hồ sơ áp dụng dùng tối đa 20 hồ sơ gần đây, cộng hồ sơ đang được chọn cho rule nếu nằm ngoài danh sách. Nút điều khoản hiển thị số điều và có thể mở nguồn PDF tại trang đã lưu. Kết quả solver gắn với revision và mã băm đã ghi.
- PostgreSQL lưu dữ liệu gốc ở chế độ máy chủ. API dựng đồ thị theo quyền đọc dự án nên dữ liệu dùng chung giữa các desktop. Chế độ cục bộ dùng SQLite hiện có. Mở **Làm mới đồ thị** sau khi chọn hoặc thêm hồ sơ nguồn trong một panel khác để tải lại ngay.

Đồ thị khởi tạo dùng dữ liệu 40HC minh họa và danh mục có chủ đích. Vật liệu OEM chưa khai báo hiển thị **Chưa xác nhận**. Các hồ sơ mới xuất hiện từ luồng tra cứu và rà soát hiện có.

Tham khảo [Obsidian Graph View](https://obsidian.md/help/plugins/graph) và [d3-force](https://d3js.org/d3-force).
