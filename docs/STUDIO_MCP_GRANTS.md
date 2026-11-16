# Cấp quyền MCP cho harness Studio

Danh sách mặc định rỗng. Quản trị viên máy chủ có thể cấp quyền từng công cụ đọc qua tệp `deploy/containers/studio-mcp-grants.json`. Mount tệp JSON riêng qua `BESS_STUDIO_MCP_GRANTS_FILE` nếu cần giữ cấu hình ngoài repo. Compose chỉ đưa tệp vào agent worker. Ví dụ dưới đây dùng ID dự án và địa chỉ minh họa.

```json
[
  {
    "alias": "pack-catalog",
    "description": "Tra danh mục hình học cell đã được cấp cho dự án pin thử nghiệm",
    "projectIds": ["dc09b12e-c433-4b9c-86e6-7e26a5ec8dcb"],
    "endpoint": "https://mcp.example.org/mcp",
    "tool": "lookup_cell",
    "readOnly": true,
    "arguments": {"part": "demo-21700"},
    "tokenFile": "/run/secrets/studio_pack_catalog"
  }
]
```

Mỗi grant xác định một endpoint HTTPS, một tên công cụ và toàn bộ tham số. Nếu endpoint cần xác thực, bổ sung một secret riêng vào `agent-worker`; `tokenFile` là đường dẫn trong container. Endpoint công khai không cần thuộc tính `tokenFile`. Sau khi sửa tệp, tạo lại `agent-worker` để container nhận bản mount hiện hành. Xóa grant để thu hồi quyền thực thi mới. Harness kiểm membership và grant cả khi lập kế hoạch lẫn lúc chạy.

Người lập kế hoạch chỉ thấy bí danh `mcp.pack-catalog` và mô tả, rồi chọn bằng tên đó. Máy chủ MCP nhận tham số cố định đã cấp và trả văn bản hoặc JSON làm dữ liệu tham khảo. Không đưa nội dung Chat, tệp đính kèm, bản nháp CAD hay token ChatGPT vào lệnh MCP. Không bật công cụ có thể sửa thiết kế, chạy mã, hoặc chạm vào máy khác; `readOnly` là xác nhận của quản trị viên khi duyệt grant, không phải tính năng cách ly của giao thức. Các MCP đã đăng ký cho Codex desktop dùng cấu hình riêng.

Transport dùng MCP Streamable HTTP với TLS, JSON hoặc SSE và phiên khi máy chủ yêu cầu. Studio gọi đúng endpoint đã cấp, không đi theo redirect, và giới hạn dung lượng phản hồi. [Đặc tả transport MCP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

**Tự kiểm CAD** dùng Open CASCADE trong Studio. Sau khi tạo hoặc chọn bản nháp pack, bước này kiểm lại hình học, kích thước, khe hở, đầu cực và netlist trên đúng revision và mã băm. Chat có thẻ mở thiết kế và ghi trạng thái các phép kiểm. Việc chạy phép kiểm không phát hành revision hay xác nhận đạt tiêu chuẩn khi thiếu bằng chứng.
