# Dựng Studio trên Windows x64

Checkout bằng Git đã có đủ các tệp dữ liệu này. Checkout từ ZIP nguồn 0.9.7 cần 37 tệp dữ liệu đi kèm bản cài cùng phiên bản. Dùng bản cài đã có hoặc thư mục tài nguyên được giữ lại từ bản cài. Chạy từ gốc worktree bằng PowerShell.

```powershell
.\deploy\Restore-StudioBundleResources.ps1 -StudioDirectory '<thu-muc-ban-cai-0.9.7>'
```

Script kiểm SHA-256 của các tài nguyên kế thừa theo `deploy/windows-studio-0.9.7-resources.sha256`. Hai tệp Simscape đi cùng mã nguồn dùng SHA-256 của bản hiện hành tại `deploy/workspace-solver-resources.sha256`. Cài LibreOffice trên máy chạy backend để xuất báo cáo PDF tiếng Việt. Có thể tải bản HTML dùng cùng dữ liệu khi máy thiếu bộ kết xuất.

Máy dựng cần Node.js 22, Python 3.12, uv, Rust x64 MSVC, Visual C++ Build Tools với Windows SDK và WebView2. Bản dựng này đã dùng Rust 1.100.0. Chuẩn bị Python theo lockfile, rồi chạy kiểm thử và đóng gói từ cùng worktree.

```powershell
uv sync --locked --project packages/bess-core --group build --group server
uv run --locked --project packages/bess-core --group build --group server pytest -q
Set-Location apps/desktop
npm ci
node scripts/check-boundaries.mjs
npm run tauri build -- --bundles nsis -- --locked
```

Kiểm thử video cần `ffmpeg.exe` và `ffprobe.exe` trên `PATH`. Kiểm thử tích hợp PostgreSQL cần `BESS_TEST_POSTGRES_DSN` trỏ vào một cơ sở dữ liệu dành riêng cho kiểm thử. Chỉ đặt `BESS_STUDIO_DATA_DIR` và `WEBVIEW2_USER_DATA_FOLDER` tới thư mục trống hoặc hồ sơ thử muốn giữ khi kiểm bản desktop cạnh bản đã cài.

Để dựng ứng viên phát hành dùng song song, thêm `--config ../../deploy/tauri.candidate.conf.json` trước `--bundles` trong lệnh Tauri. Bộ cài dùng tên **BESS Design Studio RC** và mã ứng dụng riêng. Để tạo bản portable, chạy `deploy/New-StudioPortable.ps1` từ gốc với `-ReleaseDirectory apps/desktop/src-tauri/target/release` hoặc thư mục release trong `CARGO_TARGET_DIR`, và `-OutputDirectory <thu-muc-moi>`. Mở `Start-Studio.cmd` để SQLite và WebView2 dùng hồ sơ `profile/` bên cạnh ứng dụng.

Mỗi hồ sơ portable giữ một phiên Studio mở qua `Start-Studio.cmd`. Mở lại cùng launcher khi Studio đang chạy sẽ dùng phiên hiện tại. Bản portable có thư mục `profile/` riêng có thể chạy song song. Để cập nhật launcher cho bản portable đã có, đóng phiên Studio cũ rồi chép hai tệp trong `deploy/portable/` vào thư mục chứa `bess-design-studio.exe`.

## Sao lưu, nâng cấp và quay lui bản portable

Dùng Python 3.12 trở lên với công cụ `studio_profile_recovery.py` trong gói portable. Với bản đã đóng gói trước khi có công cụ này, dùng cùng tệp trong thư mục `deploy/` của checkout. Đóng bản Studio đang dùng trước khi sao lưu. Duy trì đủ dung lượng cho bản sao SQLite tạm và tệp ZIP.

```powershell
$tool = '.\studio_profile_recovery.py'
$bundle = 'D:\StudioBackups\before-upgrade.zip'
$receipt = python $tool backup --profile '.\profile' --bundle $bundle | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Studio backup failed' }
$receipt | ConvertTo-Json | Set-Content -LiteralPath 'D:\StudioBackups\before-upgrade.receipt.json'
python $tool verify --bundle $bundle --sha256 $receipt.sha256
```

Gói giữ danh mục dự án và ghi chú, toàn bộ phiên bản thiết kế/CAD, kết quả đã lưu, lịch sử duyệt kỹ thuật và quyết định chủ đầu tư cục bộ. Gói cũng mang cơ sở dữ liệu kỹ thuật `studio.sqlite3` của các Công cụ Studio cũ nếu hồ sơ có tệp đó. Danh sách các tệp được phép chỉ gồm những cơ sở dữ liệu này. Kết nối tài khoản, token, cấu hình máy và WebView2 nằm ngoài gói. Các tệp HTML, DXF, PDF hoặc gói ký đã lưu ngoài hồ sơ có thể được giữ riêng cùng biên nhận. Sao lưu PostgreSQL theo [hướng dẫn dịch vụ](STUDIO_SERVICES.md).

Giữ SHA-256 từ biên nhận ở nơi đáng tin cậy riêng với gói ZIP. Mã này kiểm sự trùng khớp với bản đã nhận. Kiểm Authenticode của bộ cài chính thức với nhà phát hành mong đợi trước khi phân phối.

Giải nén bản mới vào thư mục riêng. Trước lần mở đầu tiên, phục hồi vào đường dẫn `profile` chưa được tạo dưới thư mục bản mới. Công cụ kiểm SHA-256 ngoài gói, mã của từng CSDL, tính toàn vẹn SQLite và danh mục trước khi đặt hồ sơ vào đích. Đích đã có dữ liệu sẽ bị từ chối.

```powershell
python $tool restore --bundle $bundle --sha256 $receipt.sha256 --profile 'D:\StudioPilot\next\profile'
if ($LASTEXITCODE -ne 0) { throw 'Studio restore failed' }
& 'D:\StudioPilot\next\Start-Studio.cmd'
```

Mở lại dự án và đối chiếu revision, tuyến, ghi chú, kết quả và quyết định đã lưu. Hồ sơ cũ xuất hiện trong **Công cụ Studio → Tuyến C1**. Giữ thư mục phiên bản cũ và gói trước nâng cấp cho đến khi kiểm xong. Khi cần quay lui, đóng bản mới, mở bản cũ cùng hồ sơ gốc, hoặc phục hồi gói trước nâng cấp vào một bản giải nén mới của phiên bản cũ. Giữ riêng hồ sơ đã ghi bằng bản mới để đối chiếu các thay đổi phát sinh sau nâng cấp.

Tài nguyên desktop gồm ca Poiseuille trong `simulation/openfoam/run.py`. Worker OpenFOAM trong Docker Compose dùng thêm `simulation/openfoam/verify_module_heat.py` từ kho mã để kiểm cân bằng nguồn nhiệt của fixture LG M50 2S1P. Xem [hướng dẫn dịch vụ](STUDIO_SERVICES.md) để dựng worker và [giao diện API/MCP của C1](C1_REVIEW_API_MCP.md) để kết nối dự án.
