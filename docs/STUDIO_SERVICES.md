# Dịch vụ BESS Design Studio

Docker Compose chạy API, worker LangGraph, PostgreSQL, Redis và Caddy. Profile `solvers` thêm worker PyBaMM và OpenFOAM. Trong chế độ kết nối dịch vụ, PostgreSQL lưu tài khoản Studio, hội thoại, trạng thái thực thi, thiết kế, CAD, hồ sơ áp dụng và quyết định duyệt. Redis chỉ truyền tín hiệu `bess:wake`. Chế độ độc lập dùng kho cục bộ trên Windows.

## Khởi động trên Windows

Cần Docker Desktop ở chế độ Linux containers và PowerShell 7. Chạy từ thư mục gốc dự án.

```powershell
pwsh -NoProfile -File deploy/Initialize-StudioServices.ps1
docker compose --profile solvers config --quiet
docker compose --profile solvers up -d --build --wait
docker compose --profile solvers ps
```

Bỏ `--profile solvers` khỏi lệnh `up` nếu chưa cần OpenFOAM. PostgreSQL và Redis chỉ nghe trên mạng dữ liệu riêng. Caddy công bố HTTPS trên `https://localhost:8443`. API và worker truy cập mạng ngoài để tra nguồn công khai. Worker solver chỉ vào mạng dữ liệu, đọc fixture có sẵn trong image và ghi ca tạm dưới `/tmp`. OpenFOAM dùng `simpleFoam` v2512 với bộ từ điển Poiseuille đã xác minh. Để chạy ca nghiên cứu cell PyBaMM dùng bộ tham số Chen2020, đặt `BESS_ENABLE_PYBAMM=true` trong `.env` rồi chạy `docker compose --profile solvers --profile cell-research up -d --build --wait`.

Đặt `BESS_STUDIO_SERVER_URL=https://localhost:8443` trong `.env` ở thư mục gốc (xem `.env.example`). Desktop dùng giá trị này để điền ô **Địa chỉ máy chủ** trước lần đăng nhập đầu tiên. Sau khi đăng nhập, địa chỉ đã lưu trong hồ sơ được ưu tiên. Khởi động lại Vite hoặc dựng lại desktop sau khi đổi mặc định. [Cấu hình môi trường Vite](https://vite.dev/guide/env-and-mode.html)

### Chứng chỉ

Caddy tạo CA riêng cho cụm trong volume `gateway_data`. Sao chép chứng chỉ gốc từ chính cụm vừa khởi động, kiểm tra dấu vân tay rồi nhập vào kho người dùng Windows nếu máy dùng desktop này. Sau khi nhập, mở lại Studio để luồng HTTP native dùng trust store mới.

```powershell
docker compose cp gateway:/data/caddy/pki/authorities/local/root.crt deploy/.state/studio-root.crt
Get-FileHash -Algorithm SHA256 -LiteralPath deploy/.state/studio-root.crt
Import-Certificate -CertStoreLocation Cert:\CurrentUser\Root -FilePath (Resolve-Path deploy/.state/studio-root.crt).Path
curl.exe --fail --ssl-revoke-best-effort --cacert deploy/.state/studio-root.crt https://localhost:8443/health
```

Giữ volume `gateway_data` để giữ CA sau khi nâng cấp. Cấu hình mạng LAN có chủ đích dùng `BESS_BIND_IP` là IP giao diện máy chủ và `BESS_TLS_HOST` là tên DNS hoặc IP mà máy khách dùng để kết nối. `BESS_TLS_PORT` đổi cổng ngoài. Các máy khách cần chứng chỉ gốc của cùng cụm và địa chỉ HTTPS tương ứng. Cấu hình tường lửa để giới hạn những máy có thể kết nối.

Để chỉ tin cậy CA trong kết nối Studio, lưu chứng chỉ gốc dưới tên `studio-ca.pem` trong `%LOCALAPPDATA%\com.bessdesign.studio` hoặc thư mục hồ sơ chỉ định bởi `BESS_STUDIO_DATA_DIR`. Các yêu cầu tới OpenAI tiếp tục dùng kho chứng chỉ mặc định của Windows.

### Tài khoản và vận hành

Mã khởi tạo quản trị nằm tại `deploy/.state/secrets/studio_bootstrap`. Trong menu **Tài khoản → Studio**, chọn **Kích hoạt** để tạo mật khẩu cho tài khoản `admin`. Quyền quản trị máy chủ độc lập với quyền dự án. Khi chọn **Dự án mới**, tài khoản tạo dự án được cấp vai trò `owner`. Trong **Quản trị tài khoản**, dùng **Tạo mã kích hoạt** để mời thành viên vào dự án hiện tại hoặc tạo mã đặt lại mật khẩu. Mỗi người dùng liên kết ChatGPT trong hồ sơ Windows của mình.

Quyền `viewer` cho phép đọc. Quyền `editor` cho phép gửi chat và sửa thiết kế. Quyền `reviewer` và `owner` cho phép duyệt nguồn và áp dụng điều khoản. Chat phát lại sự kiện từ PostgreSQL khi kết nối lại. Mỗi lượt dùng quyền ChatGPT của người gửi và có thể chờ desktop của người đó kết nối lại.

Để bật tìm kiếm Brave, lưu khóa vào tệp UTF-8 `deploy/.state/secrets/brave_search_api_key` rồi khởi động lại `api` và `agent-worker`. Tệp rỗng dùng danh mục nguồn có sẵn. Giữ nguyên quyền riêng của thư mục `.state`.

Để xem lỗi triển khai, dùng `docker compose --profile solvers logs --tail 100 migrate api agent-worker gateway`. PostgreSQL, Redis, API và gateway có health check. Dùng `docker compose --profile solvers up -d --build --wait` sau khi nâng cấp. Compose chờ `migrate` thành công trước khi khởi động API và các worker. `docker compose --profile solvers down` gỡ container và giữ các volume dữ liệu.

## Nhập kho thiết kế cục bộ

Nhập trước khi mở thiết kế hoặc khởi tạo fixture trong dự án đích. Đóng Studio cục bộ và tạo bản sao SQLite nhất quán, gồm dữ liệu đã được checkpoint từ WAL. Chạy migration trong container cùng mạng với PostgreSQL. Lệnh chỉ gắn snapshot vào container ở chế độ đọc. UUID bên dưới là mã dự án 40HC tích hợp.

```powershell
pwsh -NoProfile -File deploy/Initialize-StudioServices.ps1
docker compose up -d --wait postgres redis
docker compose build migrate
docker compose run --rm --no-deps migrate
$snapshot = (Resolve-Path 'D:\Backups\studio-snapshot.sqlite3').Path
docker compose run --rm --no-deps --volume "${snapshot}:/tmp/studio-snapshot.sqlite3:ro" migrate python -m bess_core.storage.migrate --source /tmp/studio-snapshot.sqlite3 --project-id 40cc0000-0000-4000-8000-000000000001
docker compose --profile solvers up -d --build --wait
```

Để sao lưu SQLite và kiểm tra danh sách bảng, số bản ghi và mã băm trước khi đưa dữ liệu lên máy chủ, chạy `uv run --project packages/bess-core --group server python -m bess_core.storage.migrate --source <studio.sqlite3> --backup <snapshot.sqlite3> --preview`. Tùy chọn `--backup` tạo một bản sao nhất quán và yêu cầu đường dẫn chưa tồn tại. Importer đối chiếu SHA-256 và số bản ghi giữa hai kho. Chạy lại cùng snapshot trả `already_imported`. Nếu dự án đã có dữ liệu kỹ thuật hoặc đã nhập snapshot khác, importer dừng để bảo toàn dự án hiện hành. Lịch sử tra cứu cũ đi cùng từng hồ sơ. Giữ bản sao SQLite trong suốt quá trình đối chiếu revision, hồ sơ và kết quả.

Lịch sử rà soát C1 đi cùng bản nhập, gồm từng revision, dấu kiểm và quyết định. Bản xem trước và bản nhập đối chiếu cùng mã băm. Kho trước C1 và kho chỉ có bảng C1 trống cho cùng mã băm khi phần dữ liệu còn lại giống nhau.

Biên nhận phối hợp bảo vệ được chuyển cùng dự án có UUID trùng với nguồn. Importer kiểm tra mã băm đầu vào, mã băm biên nhận và revision trước khi tạo schema đích. Với lịch sử job solver hoặc bản nháp khảo sát gắn với tài khoản cục bộ, bản xem trước liệt kê bảng, số dòng và lý do chặn. Giữ bản sao hồ sơ, xuất kết quả job và tạo lại job hoặc bản nháp dưới tài khoản LAN tương ứng.

## Sao lưu và kiểm tra khôi phục

```powershell
pwsh -NoProfile -File deploy/Backup-StudioDatabase.ps1 -CheckRestore
```

Script xuất `pg_dump` định dạng custom, kiểm tra danh mục archive, khôi phục vào cơ sở dữ liệu tạm riêng khi có `-CheckRestore`, rồi ghi dump và SHA-256 vào `deploy/.state/backups`. Dùng `-Destination` khi lưu vào kho backup đã bảo vệ. Sao lưu `deploy/.state/secrets` riêng và mã hóa. Giữ riêng các kho thiết kế SQLite của chế độ độc lập và volume `gateway_data` nếu cần khôi phục toàn bộ môi trường. Redis giữ tín hiệu tạm thời.

Khi khôi phục vào một cụm mới, khởi tạo secret trước rồi chạy `docker compose up -d --wait postgres redis`. Sao chép bản dump vào container PostgreSQL, khôi phục trên cơ sở dữ liệu `bess_studio` mới chỉ có schema mặc định và role `bess_app`, dùng `pg_restore --single-transaction`, rồi chạy Compose với đúng phiên bản ứng dụng. Kiểm tra đăng nhập, lịch sử và trạng thái tác vụ trước khi chuyển desktop sang cụm mới.

```powershell
$dump = 'D:\Backups\bess-studio.dump'
Get-FileHash -Algorithm SHA256 -LiteralPath $dump
docker compose cp $dump postgres:/tmp/studio-restore.dump
docker compose exec -T postgres pg_restore -U postgres -d bess_studio --single-transaction /tmp/studio-restore.dump
docker compose exec -T postgres rm -f /tmp/studio-restore.dump
docker compose --profile solvers up -d --build --wait
```

[Docker Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/) · [Caddy TLS](https://caddyserver.com/docs/caddyfile/directives/tls) · [PostgreSQL `pg_dump`](https://www.postgresql.org/docs/17/app-pgdump.html) · [Nguồn fixture OpenFOAM](../simulation/openfoam/README.md)
