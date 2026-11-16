# Tra cứu nguồn cho bản concept

Studio tìm tài liệu kỹ thuật bằng từ khóa công khai, chẳng hạn hóa học pin hoặc tên sản phẩm đã công bố. Hồ sơ dự án, dữ liệu địa điểm chi tiết, tệp đính kèm và khóa đăng nhập không được đưa vào truy vấn. Nguồn trên web và bản ghi Crossref chỉ cung cấp dữ liệu đối chiếu. Thông số thiết kế cần căn cứ từ tài liệu gốc hoặc xác nhận của kỹ sư.

Ví dụ `OEM công khai: BAT512110712 hãng victronenergy.com. Biến thể: "Lithium SuperPack 12.8V 100Ah".` gửi mã, biến thể và tên miền công khai để tìm dữ liệu. Thêm `cụm pin OEM` nếu STEP đại diện cho cụm pin. Nếu kỹ sư đã biết dung lượng mỗi cụm, có thể khai báo `1,28 kWh/rack` để tính số vị trí trong bản lắp. Cụm `OEM: SAMPLE900` lưu mã vào brief của dự án.

Studio tìm trang của hãng, theo liên kết trực tiếp tới tài sản, ưu tiên tệp STEP khớp mã chính xác và bỏ qua trường hợp có nhiều ứng viên chưa phân biệt được. Tài liệu gốc có dấu vân tay, vị trí trích dẫn và có thể mở từ hồ sơ linh kiện. Ảnh khớp biến thể được dùng cùng ảnh CAD cận cảnh. Studio ghi lại URL ảnh gốc và URL của ảnh kích thước nhỏ do hãng phát hành nếu dùng ảnh đó để đối chiếu.

## Bật Brave Search MCP

1. Lưu khóa Brave Search API vào `deploy/.state/secrets/brave_search_api_key`. Tệp dùng chung với tích hợp Brave hiện có.
2. Từ thư mục gốc, khởi động worker và [Brave Search MCP](https://github.com/brave/brave-search-mcp-server#configuration) bằng cấu hình bổ sung.

   ```powershell
   docker compose -f compose.yaml -f deploy/containers/concept-search.compose.yaml --profile solvers up -d --build --wait
   ```

   Dùng cùng cặp tệp `-f` trong các lệnh Compose sau. MCP chỉ có kết nối nội bộ với worker và cung cấp tìm web, tìm ảnh. Worker ngoài Compose có thể dùng `BESS_CONCEPT_BRAVE_MCP_URL` trỏ đến endpoint HTTPS và `BESS_CONCEPT_BRAVE_MCP_TOKEN_FILE` hoặc `BESS_CONCEPT_BRAVE_MCP_TOKEN` cho Bearer token.

Nếu Brave MCP chưa cấu hình hoặc gặp lỗi, Studio thử Brave Search API với khóa tra cứu hiện có. Crossref vẫn chạy độc lập. Ảnh tìm được lưu kèm trang nguồn. Tài liệu HTTPS đọc được sẽ có đoạn trích, vị trí và dấu vân tay của nội dung tải về. Tài liệu cần đăng nhập, dùng chuyển hướng hoặc vượt giới hạn vẫn được ghi dưới dạng đầu mối nếu URL hợp lệ.
