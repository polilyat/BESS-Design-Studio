# Rà soát C1 và workspace thiết kế qua Studio API và MCP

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

## Workspace thiết kế dùng chung

Cùng phiên MCP có các công cụ workspace với tên và JSON schema khớp phương thức Studio API. Chọn dự án bằng `--project`. Studio lấy danh tính từ phiên đăng nhập và kiểm tra quyền cho mỗi yêu cầu.

| Công cụ | Thao tác | Quyền trong dự án |
|---|---|---|
| `get_design_workspace` | Đọc bản mới nhất hoặc bản lưu theo `revision`. | Xem trở lên |
| `preview_design_workspace`, `export_design_workspace` | Xem trước bản nháp hoặc xuất JSON, HTML, DXF theo `expectedRevision`. | Xem trở lên |
| `save_design_workspace`, `check_design_workspace`, `import_design_fixture` | Lưu, kiểm hoặc nạp bộ mẫu đã đăng ký vào thiết kế trống. | Biên tập trở lên |
| `preview_design_assistant_waypoint`, `confirm_design_assistant_waypoint`, `record_design_assistant_waypoint_input` | Xem trước hoặc xác nhận thay đổi điểm uốn, hay ghi nhận kích thước còn thiếu. Token xác nhận thuộc về tài khoản tạo đề xuất và revision đã xem. | Biên tập trở lên |
| `decide_design_workspace` | Ghi `approve` hoặc `return` cho thẩm tra kỹ thuật, `accept` hoặc `decline` cho quyết định đầu tư sau thẩm tra. | Người duyệt hoặc chủ dự án thẩm tra. Chủ dự án quyết định đầu tư và phải khác tài khoản đã duyệt kỹ thuật. |

Các thao tác ghi yêu cầu `expectedRevision`. Khi MCP trả `isError` với mã `revision_conflict` và `actualRevision`, dùng `get_design_workspace` để đọc lại trước khi ghi. Nếu kết nối mất sau khi gửi lệnh, đọc lại phiên bản và lịch sử quyết định để xác định lệnh đã ghi thành công hay chưa.
