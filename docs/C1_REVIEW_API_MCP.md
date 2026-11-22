# Rà soát C1 qua Studio API và MCP

Mỗi phiên MCP cố định vào một dự án Studio. Tất cả yêu cầu đi qua API có xác thực và kiểm tra thành viên. Chế độ desktop dùng SQLite tiếp tục chạy qua native RPC. Để gọi MCP, cần Studio API đang chạy và một phiên đăng nhập Studio có quyền trên dự án.

## Studio API

Gửi `POST /v1/projects/{projectId}/engineering/{method}` với `Content-Type: application/json` và `Authorization: Bearer <Studio session token>`.

| `method` | JSON body | Quyền trong dự án |
|---|---|---|
| `get_c1_review` | `{}` | Xem trở lên |
| `preview_c1_review` | `{expectedRevision, cad, currentA, thermalProfile, survey}` | Xem trở lên |
| `save_c1_review` | `{expectedRevision, cad, currentA, thermalProfile, survey}` | Biên tập trở lên |
| `check_c1_review` | `{expectedRevision}` | Biên tập trở lên |
| `decide_c1_review` | `{expectedRevision, decision, note, expectedDecision}` | Người duyệt hoặc chủ dự án |
| `export_c1_review` | `{expectedRevision, format}` | Xem trở lên |

`thermalProfile` nhận `strict` hoặc `wide`. `survey` nhận các trường chuỗi `site`, `service`, `demand`, `layout`, `equipment`, `pe`, `ambient`. `decision` nhận `approve` hoặc `hold`. Đặt `expectedDecision` bằng `null` khi bản lưu chưa có quyết định, hoặc gửi đúng `{decision, note}` đã đọc khi muốn sửa. Khi nhận `409 revision_conflict`, đọc lại trước khi ghi. `format` nhận `html` hoặc `dxf` và export trả về `{filename, content}`.

`preview_c1_review` dùng cùng đầu vào với lệnh lưu và trả kết quả tính cho bản nháp tại revision nền. Kết quả có `checked: false`, `check: null`, `decision: null`, `conceptReady: false` và `technicalReady: false`. Lệnh xem trước chỉ đọc và trả `409 revision_conflict` nếu revision nền đã thay đổi. MCP cung cấp cùng lệnh dưới dạng công cụ chỉ đọc.

Ví dụ PowerShell đọc, kiểm và lưu báo cáo HTML của cùng revision khi môi trường đã có token Studio. Người chạy cần quyền biên tập để ghi lần kiểm.

```powershell
$c1Api = 'https://studio.example.com/v1/projects/00000000-0000-0000-0000-000000000000/engineering'
$c1Headers = @{ Authorization = "Bearer $env:BESS_STUDIO_MCP_TOKEN" }
$c1Saved = Invoke-RestMethod -Method Post -Uri "$c1Api/get_c1_review" -Headers $c1Headers -ContentType 'application/json' -Body '{}'
$c1Checked = Invoke-RestMethod -Method Post -Uri "$c1Api/check_c1_review" -Headers $c1Headers -ContentType 'application/json' -Body (@{ expectedRevision = $c1Saved.revision } | ConvertTo-Json -Compress)
$c1Report = Invoke-RestMethod -Method Post -Uri "$c1Api/export_c1_review" -Headers $c1Headers -ContentType 'application/json' -Body (@{ expectedRevision = $c1Checked.revision; format = 'html' } | ConvertTo-Json -Compress)
Set-Content -LiteralPath "./c1-review-r$($c1Checked.revision).html" -Encoding utf8 -Value $c1Report.content
```

Thay địa chỉ và UUID bằng dự án đang dùng. Chỉ xuất DXF cho tuyến có đủ hai đầu được nối đúng cực trong C1. DXF có thể ghi xung đột hình học để phục vụ rà soát. Quyết định `approve` duyệt concept mô phỏng. Phát hành kỹ thuật và hiện trường cần bằng chứng công trình và thẩm quyền tương ứng.

## MCP stdio từ bản portable

Dùng đường dẫn đến `bess-core.exe` trong bản portable làm `command` của cấu hình MCP. Ví dụ máy chủ từ xa có chứng chỉ TLS công khai.

```json
{
  "mcpServers": {
    "bess-c1-review": {
      "command": "C:/BESS-Studio/bess-core.exe",
      "args": ["--c1-mcp", "--server", "https://studio.example.com", "--project", "00000000-0000-0000-0000-000000000000"]
    }
  }
}
```

Với máy chủ Studio trên cùng máy, dùng địa chỉ `https://localhost:8443` và thêm `"--ca-file", "C:/BESS-Studio/studio-ca.pem"` nếu sử dụng CA nội bộ. Chỉ địa chỉ loopback được hỗ trợ qua HTTP. Cấp `BESS_STUDIO_MCP_TOKEN` cho tiến trình MCP từ môi trường riêng hoặc kho bí mật của client. Để token ngoài tệp cấu hình chia sẻ, đối số dòng lệnh và log. `initialize` và `tools/list` chạy offline. `tools/call` cần phiên Studio hợp lệ và kết nối được máy chủ.
