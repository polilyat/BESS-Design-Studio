# Studio trên hai máy Windows

Máy host chạy Docker Compose, Cloudflared và phiên Studio Windows đã đăng nhập. Máy khách cài Studio và dùng URL HTTPS của tunnel. Một tài khoản Studio có thể dùng ở hai máy. Máy khách có thể gửi tác vụ Codex và các ca native đã đăng ký về thiết bị Windows đã ghép cho tài khoản đó. Token ChatGPT nằm trong hồ sơ Windows của máy host.

## Mở Studio trên hai máy

1. Trên host, mở Studio bằng địa chỉ local đã lưu, `https://localhost:8443`, trong đúng hồ sơ Windows có tài khoản Codex. Giữ Studio mở khi máy khách gửi ca native hoặc Codex. Docker xử lý các ca OpenFOAM đã đăng ký trên host.
2. Trên máy thứ hai, cài bản Windows mới, dùng `https://bess-app-api.playitsquare.com` và đăng nhập cùng tài khoản Studio. Trình soạn chat có thể dùng mô hình host khi máy khách chưa có mô hình Codex cục bộ được cấp quyền.
3. Giữ Docker và Cloudflared chạy trên host. Máy khách nhận trạng thái cấu hình và kết quả tác vụ qua API. File chương trình CAD/MATLAB trên host vẫn dùng bộ cài và thư mục cấu hình của host.

## Chạy dịch vụ

Với route Cloudflare Tunnel `http://localhost:8443`, dùng cấu hình Compose thêm `deploy/containers/tunnel-origin.compose.yaml`. HAProxy chỉ lắng nghe loopback. Kết nối HTTPS nội bộ tiếp tục tới Caddy TLS. HTTP từ Cloudflared đi tới listener riêng trong Docker. Máy khác luôn kết nối qua HTTPS công khai. [Cloudflare Tunnel protocols](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/protocols/)

Giữ `deploy/.state/host-worker.json` trên host. File định tuyến chứa ID người dùng Studio, thiết bị Windows, hồ sơ Codex, tên mô hình và tùy chọn `nativeSolvers`. Lấy các ID từ phiên đang chạy của chính người đó. Không sao chép hồ sơ hoặc token Codex sang máy khách. Khi đổi tài khoản, hồ sơ hoặc thiết bị host, cập nhật cấu hình ghép trước khi chạy lại API.

```powershell
docker compose -f compose.yaml -f deploy/containers/tunnel-origin.compose.yaml up -d --wait
curl.exe --fail http://localhost:8443/health
curl.exe --fail https://bess-app-api.playitsquare.com/health
```

Để build installer cho máy khách, đặt `BESS_STUDIO_SERVER_URL=https://bess-app-api.playitsquare.com` trong môi trường build rồi chạy lệnh Tauri trong README. Nếu Studio đã lưu địa chỉ ở máy khách, đổi địa chỉ trong mục tài khoản Studio.

## Phát hành trên Windows bật Smart App Control

Ký bộ cài và chương trình bằng chứng chỉ ký mã từ nhà cung cấp được Windows tin cậy. Với chứng chỉ đã có trong kho Windows của người build, đặt `BESS_SIGNING_THUMBPRINT` và `BESS_SIGNING_TIMESTAMP_URL` theo chứng chỉ và máy chủ timestamp RFC 3161 của nhà cung cấp. Chạy từ `apps/desktop`.

```powershell
if (-not $env:BESS_SIGNING_THUMBPRINT -or -not $env:BESS_SIGNING_TIMESTAMP_URL) {
    throw 'Thiếu cấu hình chứng chỉ ký mã hoặc máy chủ timestamp.'
}
$studioSigningConfig = Join-Path $env:TEMP "bess-tauri-signing-$PID.json"
@{ bundle = @{ windows = @{
    certificateThumbprint = $env:BESS_SIGNING_THUMBPRINT
    digestAlgorithm = 'sha256'
    timestampUrl = $env:BESS_SIGNING_TIMESTAMP_URL
    tsp = $true
} } } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $studioSigningConfig -Encoding ascii
$env:BESS_STUDIO_SERVER_URL = 'https://bess-app-api.playitsquare.com'
npm run tauri build -- --bundles nsis --config $studioSigningConfig -- --locked
```

Nếu dùng Microsoft Artifact Signing Public Trust, dùng `bundle.windows.signCommand` với lệnh ký của nhà cung cấp và `%1` làm đường dẫn tệp. Kiểm tra chữ ký Authenticode của installer, `bess-design-studio.exe`, `bess-core.exe` và trình gỡ cài đặt. Thử cài, mở Studio và kết nối máy chủ trên Windows Sandbox đang bật Smart App Control trước khi gửi bộ cài. [Hướng dẫn Microsoft về ký mã](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/code-signing-for-smart-app-control) · [Cấu hình ký Windows của Tauri](https://v2.tauri.app/distribute/sign/windows/)
