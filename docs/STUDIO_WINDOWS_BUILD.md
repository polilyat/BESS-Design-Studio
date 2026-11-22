# Dựng Studio trên Windows x64

Checkout từ ZIP nguồn 0.9.7 cần 37 tệp dữ liệu đi kèm bản cài cùng phiên bản. Dùng bản cài đã có hoặc thư mục tài nguyên được giữ lại từ bản cài. Chạy từ gốc worktree bằng PowerShell.

```powershell
.\deploy\Restore-StudioBundleResources.ps1 -StudioDirectory '<thu-muc-ban-cai-0.9.7>'
```

Script kiểm SHA-256 của từng tệp theo `deploy/windows-studio-0.9.7-resources.sha256`, giữ tệp worktree trùng hash và báo lỗi nếu có tệp mang nội dung khác. Các tệp được xác định theo cấu hình tài nguyên Tauri. Khi bàn giao mã nguồn, giữ tài nguyên bundle ở ngoài commit.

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

Tài nguyên desktop gồm ca Poiseuille trong `simulation/openfoam/run.py`. Worker OpenFOAM trong Docker Compose dùng thêm `simulation/openfoam/verify_module_heat.py` từ kho mã để kiểm cân bằng nguồn nhiệt của fixture LG M50 2S1P. Xem [hướng dẫn dịch vụ](STUDIO_SERVICES.md) để dựng worker và [giao diện API/MCP của C1](C1_REVIEW_API_MCP.md) để kết nối dự án.
