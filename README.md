# BESS Design Studio

BESS Design Studio là ứng dụng Windows cho nghiên cứu thiết kế hệ thống lưu trữ điện. Tạo dự án mới rồi mô tả pack pin trong Chat. Mở mô hình 3D, sơ đồ điện, BOM, kết quả mô phỏng và Vấn đề trong các tab riêng.

## Chạy từ mã nguồn

[Khôi phục tài nguyên từ bản cài Windows 0.9.7 và dựng lại](docs/STUDIO_WINDOWS_BUILD.md) nếu checkout đến từ ZIP nguồn thiếu tài nguyên.

Cần Windows x64, Python 3.12 qua uv, Node 22.12 trở lên, Rust MSVC, C++ Build Tools và WebView2. Nếu Cargo đã cài nhưng PowerShell chưa tìm thấy, thêm nó vào PATH của phiên.

```powershell
$env:Path = "$env:USERPROFILE\.cargo\bin;$env:Path"
uv sync --locked --project packages/bess-core
uv run --locked --project packages/bess-core pytest
Set-Location apps/desktop
npm ci
npm run build
npm run tauri dev
```

Để đóng gói Windows, chạy `npm run tauri build -- --bundles nsis -- --locked` trong `apps/desktop`, với dấu `--` thứ hai chuyển `--locked` sang Cargo. Bộ cài nằm trong `src-tauri/target/release/bundle/nsis`. Bản dựng đóng gói Python sidecar, fixture và mã chạy ca. [Máy Windows host và máy khách qua tunnel](docs/STUDIO_REMOTE_WINDOWS.md)

Chế độ máy chủ nội bộ dùng PostgreSQL cho dữ liệu dự án, tài khoản và hội thoại. Xem [khởi động Docker Compose, thiết lập TLS và nhập SQLite](docs/STUDIO_SERVICES.md). Chế độ cục bộ giữ SQLite trong thư mục dữ liệu ứng dụng Windows. Đặt `BESS_STUDIO_DATA_DIR` trước khi mở để dùng hồ sơ thử nghiệm riêng.

Bảng **Tri thức** nối thiết bị, hồ sơ và nguồn theo revision. Xem [cách duyệt và tra cứu đồ thị trong Chat](docs/KNOWLEDGE_GRAPH.md).

Trong chế độ máy chủ nội bộ, **Dự án mới** tạo một thiết kế trống để bắt đầu từ Chat. Bản nháp hiển thị 3D, sơ đồ và BOM từ cùng topology. OpenFOAM đọc hình học và nguồn nhiệt của bản thiết kế để chạy ca làm mát đã đăng ký. [Cách chạy và đọc kết quả Simscape](docs/SIMSCAPE_STUDIO.md)

Để dựng concept hệ thống, thử `Thiết kế container BESS LFP 500 kW, 1,2 MWh, bao bố trí 12 × 3 × 3 m`. Studio chọn bước tra cứu và thiết kế từ yêu cầu. Mở **Luồng xử lý** để xem tiến độ, 3D, bản vẽ, bằng chứng và giả định. Nhánh concept hỗ trợ tủ, container và nhà trạm. [Concept, kho linh kiện và MATLAB PDE](docs/CONCEPT_STUDIO.md) · [Bật tìm nguồn qua MCP](docs/CONCEPT_SEARCH.md)

Để dựng thiết kế từ hồ sơ OEM, đính kèm bản vẽ PDF hoặc ảnh scan và mô tả thiết bị cần dựng trong Chat. Studio Agent tự chọn công cụ nhập và đối chiếu hồ sơ. [Định dạng hồ sơ và điều kiện kiểm tra](docs/CONCEPT_STUDIO.md#nhập-bản-vẽ-oem)

Thử nhập `Lập kế hoạch dựng pack 4S2P dùng cell trụ Topwell IFR21700 TWE0501, đường kính 21,7 × cao 70,8 mm, khe 3 mm, khay và busbar chữ H có cách điện. Tự kiểm CAD rồi tóm tắt revision.` Mở **Luồng xử lý** trong Chat để xem các bước đã chạy và mở bản nháp hoặc kiểm tra CAD. [Cấp quyền MCP theo dự án](docs/STUDIO_MCP_GRANTS.md)

## Thử ca cáp và bảng Vấn đề ở chế độ cục bộ

1. Mở bộ dữ liệu cục bộ 40HC và chọn dây nối giữa rack 05 và PCS trên sơ đồ hoặc 3D. Bộ dữ liệu này dùng cho kiểm thử cục bộ.
2. Tạo bản xem trước bằng hai điểm gấp `(4.5, 1.75, 1.2)` và `(6.5, 1.75, 1.2)` theo mét. Chiều dài tăng từ 2 m lên 3 m với hai terminal giữ nguyên. Điện trở, sụt áp và tổn hao dự kiến là 5,372 mΩ, 0,10744 V và 2,1488 W.
3. Nhập một điểm trùng đầu tuyến để kiểm tra chẩn đoán hình học. Dùng cổng sai cực hoặc cổng tín hiệu để thử chẩn đoán sơ đồ rồi chọn lại cổng DC phù hợp.
4. Lưu tuyến hợp lệ, đóng và mở ứng dụng để xác minh revision cùng kết quả được lưu.

Để lặp lại kiểm thử giao diện trên WebView2, mở ứng dụng với thư mục dữ liệu trống và đặt `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9337 --remote-debugging-address=127.0.0.1` cho tiến trình thử nghiệm. Từ thư mục gốc, chạy:

```powershell
uv run --no-project --python 3.12 --with playwright==1.61.0 python -X utf8 apps/desktop/scripts/smoke_windows.py exercise
# Đóng và mở lại ứng dụng, giữ nguyên thư mục dữ liệu thử nghiệm.
uv run --no-project --python 3.12 --with playwright==1.61.0 python -X utf8 apps/desktop/scripts/smoke_windows.py verify
```

Tab **Quy chuẩn** đọc danh mục metadata công khai. Kết luận cho công trình thật cần điều khoản áp dụng, thông số OEM và bằng chứng được xác nhận.

## Cửa 3D và ca kiểm solver

- Trong **Mô hình 3D**, bấm cửa hoặc nút **Mở cửa**/**Đóng cửa**. Bật **Vật cản mẫu** khi cửa đã đóng để thử va chạm. Mô hình bản lề chỉ thay đổi phiên xem 3D.
- Trong **Mô phỏng**, chọn **Chạy PyBaMM**. Cần uv trong PATH; lần đầu có thể tải Python 3.12 và thư viện đã khóa. Studio dùng môi trường pin riêng trong thư mục dữ liệu.
- Để chọn **Chạy OpenFOAM**, cần uv và Docker Engine Linux x64 đang hoạt động. Nạp đúng image trước khi chạy:

  ```powershell
  docker pull --platform linux/amd64 opencfd/openfoam-default@sha256:33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319
  ```

Tab hiển thị biểu đồ, từng phép kiểm, nguồn và mã băm đầu vào. Lượt kết thúc gần nhất của mỗi solver được lưu trong SQLite. Hai ca tham chiếu độc lập với thiết kế 40HC: [fixture PyBaMM](fixtures/simulation/pybamm.json) · [ca OpenFOAM](simulation/openfoam/README.md).

## Bản vẽ, BOM và lắp đặt 40HC

Mở **Bản vẽ** hoặc **BOM** và chọn một vị trí để tìm cùng đối tượng trong 3D. Mở **Lắp đặt** để chọn kịch bản, thử đổi thứ tự hoặc phát từng bước. Bấm chẩn đoán va chạm trong bảng **Vấn đề** để hiện vật cản và vùng thao tác. [Ba kịch bản và kết quả tham chiếu](docs/MECHANICAL_40HC.md)

Trong **Bản vẽ → Mô hình CAD STEP**, chọn vị trí thiết bị, đặt góc quay và chọn **Nhập STEP**. Thử hai mẫu 40HC để đối chiếu giao thể tích PCS và khoang phụ trợ trong bảng **Vấn đề**. Xuất **PDF** hoặc **DXF** từ Bản vẽ và **CSV** từ BOM. Studio lưu bản sao STEP, mã băm và liên kết vị trí cục bộ trong SQLite. [Quy ước nhập, xuất và ca nghiệm thu CAD](docs/CAD_40HC.md)

Sau khi nạp STEP, mở **Lắp đặt** để phát quỹ đạo. Studio dùng hình học STEP đang gán để tìm tiếp xúc đầu tiên và đo phần lấn vào vùng bảo trì. Bấm hàng lỗi trong **Vấn đề** để mở điểm dừng hoặc vùng thao tác trong 3D. [Ca đối chứng quỹ đạo và bảo trì](docs/CAD_MOTION_40HC.md)

## Hồ sơ quy chuẩn và PCCC theo địa điểm

Mở **Hồ sơ áp dụng**, nhập mã quốc gia, tỉnh hoặc thành phố và loại công trình, rồi chọn **Tra cứu quy chuẩn và PCCC**. Với Việt Nam, Studio kiểm tra nguồn từ danh mục chính thức và các cổng địa phương đã cấu hình. Đặt `BRAVE_SEARCH_API_KEY` trong môi trường trước khi mở Studio nếu muốn tìm thêm qua Brave. Truy vấn gửi từ khóa kỹ thuật và bộ lọc miền chính thức. Công cụ lưu URL gốc, thời điểm lấy nguồn, đoạn trích nếu có và dấu vết kiểm tra vào SQLite.

Chọn nguồn, mở văn bản trong trình duyệt và đối chiếu điều khoản. Dùng **Duyệt điều khoản** để ghi quyết định, rồi dùng **Ghi vào hồ sơ áp dụng** để đưa điều khoản đã duyệt vào hồ sơ của địa điểm đó. Cổng danh mục hoặc nguồn thiếu điều khoản chỉ dùng để tra cứu.

Với Điều 11 có nguồn PDF chính thức, chọn hồ sơ cho dự án rồi bật phép kiểm phối hợp PCCC. Trên mẫu 40HC, nút **Ghi bộ hồ sơ mẫu** lưu dấu vân tay của phương án. Khi đổi bố trí, đầu nối hoặc tuyến, bảng **Vấn đề** hiển thị cảnh báo kèm điều khoản, cơ quan ban hành, trang và liên kết tới nguồn. [Phạm vi phép kiểm và ca nghiệm thu](docs/SITE_RULES_40HC.md)

Mở **Tài khoản liên kết** trên thanh trên rồi chọn **Tiếp tục với ChatGPT**. Studio mở trình duyệt mặc định và lưu thông tin kết nối qua Windows DPAPI. Dùng **Kiểm tra mô hình** để xem danh sách OpenAI trả về cho tài khoản đang dùng. Trong **Hồ sơ áp dụng**, bật tùy chọn gợi ý đọc để gửi metadata của nguồn chính thức đã lấy cho ChatGPT. [Đăng nhập desktop theo tài liệu OpenAI](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [Xác định mô hình có quyền truy cập](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

[Hồ sơ kỹ thuật](docs/ENGINEERING_WORKSPACE.md) · [Ca tham chiếu](SYSTEM_DESIGN.md#7-ca-kiểm-thử-cáp-dc) · [Kiến trúc, nghiệm thu và lộ trình](docs/IMPLEMENTATION_ROADMAP.md)
