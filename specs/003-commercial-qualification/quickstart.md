# Chạy lại phép thử và thu biên nhận

Từ gốc repo, ghi commit, phiên bản engine, project ID, revision thiết kế và revision CAD. Với dữ liệu OEM, giữ bản gốc trong kho được phép, ghi SHA-256, nguồn, quyền và đơn vị. Dùng thư mục kết quả và cơ sở dữ liệu riêng cho mỗi lượt.

## Q02 · CAD

1. Kỹ sư xác nhận trước bảng datum, hệ trục, đơn vị, ID part/port, BOM và dung sai từng phép đo của assembly OEM độc lập. Lưu bản bất biến và hash.
2. Nhập assembly, chọn một instance và cặp đầu cực. Ghi ma trận local/world, độ dài tuyến, góc uốn và khoảng hở. Sửa một kích thước rồi hủy, áp dụng, undo/redo và mở lại. Ghi revision ở từng bước.
3. Xuất STEP, DXF và BOM. Mở STEP với FreeCAD, đọc thực thể và đơn vị DXF bằng công cụ độc lập, đối chiếu từng ID, lượng vật tư và kích thước với bảng đã ký. Mở SCAD bằng OpenSCAD, kiểm bounds, kích thước và độ kín khi tệp mô tả một solid. Thử sai datum, thiếu port và đơn vị khác. Ghi cả sai lệch vượt ngưỡng.

## Q03 · Đối chứng điện và nhiệt

| Ca | Đầu vào cần khóa trước | Phép so và ca âm |
|---|---|---|
| Điện | SLD, profile cáp, điện trở nguồn, đặc tuyến đúng mã thiết bị, revision, điều kiện và dung sai do bộ môn duyệt | Chạy ERC, chọn lỗi, mở tuyến, sửa và chạy lại. Ghi dòng, sụt áp, tổn hao, dòng sự cố và thời gian bảo vệ ở từng điểm đã đăng ký. Thử bỏ đặc tuyến và dùng revision cũ. |
| Nhiệt | Hình học, vật liệu, công suất, nhiệt độ/lưu lượng biên, chuỗi đo, vị trí cảm biến và độ không đảm bảo | Giữ điều kiện và thời điểm khi so ít nhất hai lưới. Đối chiếu Tmax, ΔT, nhiệt độ từng điểm, sai lệch và cân bằng năng lượng. Thử thiếu biên, worker lỗi và kết quả cũ. |

Ghi đơn vị, giá trị đo, mô phỏng và chênh lệch cho từng điểm. Sai số RMS bằng căn bậc hai của trung bình bình phương chênh lệch trên các cặp mẫu hợp lệ. Liệt kê các mẫu thiếu, quy tắc đồng bộ thời gian và giới hạn của benchmark. Mỗi phép thay solver phải giữ danh tính engine thực sự chạy, giả thiết và tập đại lượng có thể đối chứng.

## Q01 · Kiểm ma trận

Chạy từ thư mục gốc. Lệnh thứ hai đọc coverage gốc của bản QA Windows. Trên máy khác, dùng đường dẫn tới tệp đã giải nén từ bộ bàn giao.

```sh
python3 specs/002-bess-commercial/check-kit.py
python3 specs/003-commercial-qualification/check-kit.py --coverage specs/003-commercial-qualification/baseline-coverage-5f777e1.csv
```

Ghi SHA-256 của ma trận vào biên bản chốt edition. Cho mỗi ID được nhận, chạy cả hành động, đáp ứng cụ thể và ca âm trên đúng ứng viên. Mã V1-01 thuộc khảo sát, V1-02 thuộc CAD, V1-03 thuộc điện và V1-04 thuộc viewer nhiệt. V1-05 là tri thức, V1-06 là Chat, V1-07 là job, V1-08 là duyệt/giao nhận và V1-09 là khởi động/quản trị. Mỗi ca kèm ID dòng. Ma trận ghi giới hạn riêng cho các ca tham chiếu và ca cần engine ngoài.

## Q04 · Replay, truy nguồn và xác nhận CAD

1. Trong một dự án mới, nạp bộ đo được phép dùng, ghi project ID, revision, sensor, mapping, múi giờ và thời điểm. Thử cả một timestamp vắng và một frame hiện hữu có giá trị thiếu. Chọn lại một mẫu bằng tay, đối chiếu đúng asset, timestamp, đơn vị và số liệu giữa bảng và ngữ cảnh Chat. Thử đổi bộ replay khi còn một phản hồi cũ chưa về.
2. Từ đối tượng đang đọc, mở **Nguồn của …**, đối chiếu trang với tài liệu gốc, sau đó dùng hai danh tính để thử edition đã thay và quyền xuất. Ghi lại edition, locator và lý do từ chối từng trường hợp.
3. Trong Trợ lý, chọn tuyến và điểm giữa, nhập X/Y có đơn vị, đọc diff rồi hủy. So revision và hình học trước/sau. Lặp lại, tạo xung đột từ tài khoản thứ hai rồi thử xác nhận. Trên revision mới, xác nhận và gửi lại cùng đề xuất. Đối chiếu từng quyết định bằng lịch sử và bản xuất.

## Q05 · Máy Windows và LAN

| Thao tác | Bằng chứng cần thu |
|---|---|
| Cài mới, nâng cấp từ bản được hỗ trợ | OS/WebView2, commit, hash NSIS, publisher và kết quả xác minh chữ ký. So hai project ID, schema, quyết định, tệp xuất trước/sau |
| Kỹ sư trưởng và chủ đầu tư ký từ hai máy | Ghi project ID, actor, role, expected revision, kết quả đọc/ghi và mã lỗi qua GUI/API/MCP. Thử thứ tự đảo, tài khoản ngoài dự án và thu hồi quyền đọc/xuất |
| Ngắt LAN lúc lưu, kết nối lại, gửi lại | Ghi revision đã đọc, mất phản hồi trước hay sau commit, revision sau tải lại và số quyết định |
| Backup, restore vào profile sạch, rollback | Ghi thời gian phục hồi thực đo, hash dữ liệu và bản xuất theo revision, quyền truy cập và lịch sử sau mở lại |

## Q06 · Chạy bộ kiểm phần mềm trên VM

Cần 37 tài nguyên đã đối chiếu theo hai manifest trong deploy, môi trường Python đã cài các nhóm dev/server/battery theo uv.lock và các phụ thuộc desktop theo package-lock.json. Thử trên PostgreSQL tạm theo cấu hình CI trong .github/workflows/studio-ci.yml. Chạy riêng các worker OpenFOAM trên VM dùng Docker VFS để dành đủ dung lượng cho rootfs.

```sh
(cd apps/desktop && npm ci && node scripts/check-boundaries.mjs && npm run build && node --test tests/*.test.ts)
(cd packages/bess-core && uv run --no-sync pytest -q -ra)
python3 specs/003-commercial-qualification/smoke-workflows.py --assets apps/desktop/dist --core-python packages/bess-core/.venv/bin/python --chromium /usr/bin/chromium
```

Lệnh cuối dùng Python có Playwright. Nó tạo server loopback ở cổng trống và ba dự án tạm, sau đó tự dọn. Một dự án thử replay và truy nguồn, hai dự án còn lại thực hiện các quyết định bằng trình duyệt và so JSON với phần hồ sơ nhúng trong HTML. Ca nhận dạng dùng Poppler Debian, Tesseract eng+spa có cấu hình TSV và DejaVu Sans khi dựng bản vẽ thử từ Helvetica chưa nhúng. Trên VM, đặt PATH để dùng pdftoppm của Debian và dùng [Fontconfig của bộ thử](contracts/ocr-test-fonts.conf) qua biến FONTCONFIG_FILE của tiến trình kiểm thử.

Để mở hồ sơ Q06 trên bản ship, ghi hai dự án mới từ dữ liệu độc lập, thực hiện nhánh đạt/trả, khóa commit và SHA-256 của gói ký, lưu ma trận claim → ca → log → lỗi → kết luận. Người review kiểm lại bằng gói đã khóa rồi người phụ trách phát hành ghi quyết định. [Kết quả của lượt VM](verification.md)

### Định danh hai máy và bộ cài Q05

Release cung cấp trước SHA-256 của ứng viên và thumbprint của chứng thư nhà phát hành. Trên mỗi máy Windows, chạy lệnh dưới đây và lưu JSON ở hai vị trí riêng. Script đọc chữ ký Authenticode qua Windows, đối chiếu chứng thư và mã băm rồi ghi phiên bản hệ điều hành, WebView2 và mã máy theo từng bản build. Hai biên nhận cần cùng SHA-256/chứng thư và hai mã máy khác nhau. Các phép cài, nâng cấp, mất LAN, thu hồi quyền và rollback ở bảng Q05 vẫn cần kết quả thao tác.

```powershell
.\specs\003-commercial-qualification\collect-windows-identity.ps1 -Installer $Installer -ExpectedSha256 $ReleaseHash -ExpectedSignerThumbprint $ReleaseSigner
```

### Kiểm đường mở của 224 ID

Từ gốc repo, chạy lệnh dưới đây bằng Python có Playwright. Thay đường dẫn Chromium theo máy. Script tạo project thử riêng, so ID, tên màn và hành động với danh mục 002, rồi mở từng nút trên renderer đã build. Nó kiểm trạng thái bảng/viewer sau mỗi lần điều hướng và lưu hash JavaScript lấy qua HTTP. Tra một ID tại `screens.<ID>` trong JSON. Muốn ký hành động cụ thể, thực hiện ca dương và ca âm tương ứng của ma trận.

```sh
python3 specs/003-commercial-qualification/catalog-audit.py --assets apps/desktop/dist --core-python packages/bess-core/.venv/bin/python --chromium /usr/bin/chromium --output evidence/catalog-audit.json
```

### Kiểm thao tác trên giao diện Native Studio

Dùng Python có các phụ thuộc của core, server và Playwright. Trỏ `BESS_TEST_POSTGRES_DSN` tới một database thử nghiệm độc lập. Trình kiểm tạo tài khoản thử, đọc và ghi qua Desktop và Studio API, kiểm mã dùng một lần rồi chuyển dự án qua giao diện. Trên Linux, Chromium gọi bridge IPC trong tiến trình kiểm thử. Phiên được giữ trong bộ nhớ; các phép thử Windows/WebView2 và lưu thông tin xác thực Windows thuộc Q05.

```sh
python3 specs/003-commercial-qualification/native-catalog-audit.py --assets apps/desktop/dist --chromium /usr/bin/chromium --output evidence/native-catalog-audit.json
```

[Đối chiếu 145 ID](native-action-matrix.csv) · [Biên nhận hành động Native Studio](native-catalog-audit.json)
