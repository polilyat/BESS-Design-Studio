# BESS Design Studio · Không gian thiết kế theo dự án

Kỹ sư bắt đầu từ một dự án trống, khai báo thiết bị, đặt cổng, dựng tuyến rồi kiểm thiết kế. Người mở lại dự án phải đọc được cùng mô hình, kết quả, bằng chứng và phiên bản. Các ca An Phú dùng để kiểm hồi quy. Mọi ID, tọa độ, dữ liệu nhiệt và giới hạn trong màn làm việc lấy từ dự án đang mở.


## Bản ứng viên 0.9.8 trên Windows

Trong thanh cạnh bản vẽ, chọn **Trợ lý → Dời điểm neo**, chọn một điểm giữa tuyến rồi nhập tọa độ đích theo mm. Bản xem trước vẽ tuyến đề xuất và liệt kê thay đổi chiều dài, sụt áp, tổn hao. **Áp dụng đề xuất** tạo phiên bản thiết kế/CAD mới. Nếu bản nền đã đổi, ứng dụng mở bản mới và hiển thị tọa độ hiện hành để kỹ sư xem lại. **Chat dự án** nằm cùng thanh bên. Trong **Điều kiện → Cơ sở thiết kế**, kỹ sư ghi nguồn, điều kiện vận hành, phạm vi và mục tiêu chuẩn áp dụng. Báo cáo đọc cùng lịch sử dự án với API.

RC2 được build từ `61ce2099`. Trong cửa sổ desktop, kỹ sư tạo hai dự án từ danh mục trống. Với N48, chọn lỗi trên sơ đồ một sợi mở đúng cổng N-IN và dòng cáp N48-F. Yêu cầu dời P1 tới `X 2 m Y 1,5 m` cho tọa độ (2000, 1500) mm trên bản xem trước và tệp DXF. Hủy giữ CAD 2, còn xác nhận tạo CAD 3. Khi có đủ dữ liệu, N48 vượt ngưỡng nhiệt và được trả về bước 7. R3 đạt kiểm tra, sau đó hai vai diễn tập lần lượt duyệt kỹ thuật và chấp thuận đề xuất. HTML và JSON xuất từ hai công trình khớp từng byte với kết quả của sidecar sau phục hồi. [Biên bản native và tệp thực xuất](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/RC2-Native-61ce2099/README.md)

Rà soát độc lập đã đóng ba lỗi của RC1 về tiêu chuẩn theo dự án, đơn vị tọa độ và kết luận nhiệt, đồng thời đề nghị chấp nhận RC2 cho pilot cục bộ trong phạm vi này. Bộ cài chưa ký Authenticode. Cài và nâng cấp trên Windows sạch, thử LAN hai máy vật lý và thẩm định bằng dữ liệu OEM vẫn cần kiểm riêng. [Kết luận rà soát](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/REVIEW-RC2.md) · [Mã băm bản Windows](file:///D:/Codex-Resources/40-Code/Environments/BESS-Design-Studio-Local/releases/0.9.8/SHA256-RC2.json)

## Hành trình và trách nhiệm

| Thao tác | Phản hồi cần thấy | Dữ liệu chịu trách nhiệm |
|---|---|---|
| Tạo, mở hoặc chuyển dự án | Dự án trống sẵn sàng nhận thiết bị. Khi chuyển, lựa chọn, nháp và hồ sơ thuộc đúng công trình. | ID dự án, tên, quyền thành viên hoặc chủ sở hữu hồ sơ cục bộ. |
| Chọn thiết bị, cổng, tuyến hay lỗi kết nối | Sơ đồ, mặt bằng, dòng trong bảng và ngữ cảnh Chat cùng chỉ về đối tượng có ID đó. | ID riêng cho thiết bị, cổng và tuyến. Sơ đồ giữ cả cổng kỳ vọng và cổng đang nối. |
| Sửa tuyến | Kéo đỉnh hoặc nhập tọa độ mm, đổi đầu neo, xem chênh lệch, hoàn tác hoặc hủy nháp. Lưu tạo phiên bản. | Tọa độ, đơn vị, chiều dài tham chiếu, điều kiện dây và dòng. Xem trước không ghi đè bản đã lưu. |
| Kiểm điện và nhiệt | Từ lỗi ERC định vị đúng cổng. Với nhiệt, Tmax chỉ đối tượng và thời điểm; ΔT chỉ cặp cùng nhóm và thời điểm. Thiếu dữ liệu ghi nguyên nhân. | Ca tính, đầu vào, nguồn, đơn vị, phạm vi, quy tắc và ngưỡng có phiên bản. Đánh dấu kết quả cũ khi đầu vào liên quan đổi. |
| Duyệt và xuất | Kỹ sư trưởng duyệt hoặc trả đúng việc cho bộ môn. Chủ đầu tư chỉ quyết định trên bản kỹ thuật đã duyệt. Báo cáo và JSON khớp dữ liệu hiển thị. | Lưu loại quyết định, chủ thể, thời điểm, phiên bản và căn cứ. Cùng một hàm xử lý miền cấp kết quả cho UI, API và tệp xuất. |

## Hạ tầng cho vòng phát triển

React/TypeScript duy trì trạng thái chọn và bản nháp. Bản đã lưu do Python quản lý trong phạm vi dự án. Ứng dụng native giữ kênh gọi Tauri, còn bản localhost phục vụ cùng bundle đã build và cùng xử lý miền qua HTTP cùng nguồn. Môi trường localhost dùng hồ sơ SQLite cục bộ. Máy chủ có tài khoản tiếp tục dùng kiểm tra thành viên và quyền theo dự án. Việc ký trong phiên diễn tập một người ghi rõ vai đang thực hiện.

## Nghiệm thu

1. Ghi lại điểm dừng ở bản build cũ bằng thao tác trên localhost.
2. Tạo công trình trống với tên, thiết bị, cổng, tuyến và ngưỡng tự chọn. Sửa, hủy, hoàn tác, lưu, nạp lại và đối chiếu một kết quả với API cùng tệp xuất.
3. Mở công trình khác có ID và điều kiện khác. Kiểm rằng Chat, lựa chọn, kết quả và quyết định không lẫn giữa hai hồ sơ. Thử ghi từ bản cũ để xác minh bảo vệ phiên bản.
4. Chạy ca hồi quy có cổng hở và ca nhiệt thiếu bằng chứng. Kết nối lại, kiểm, chọn Tmax/ΔT, ghi trả hoặc duyệt theo đúng căn cứ của bộ mẫu. Dùng nguồn dữ liệu của mỗi ca để kiểm chứng giá trị, cell và thời điểm.
5. Ghi rõ phần đã thao tác trên bản build, phần chỉ kiểm bằng API và các phần chưa được kiểm trong môi trường nhiều người.

## Chạy bản localhost trên Windows

Trong `apps/desktop`, chạy `npm run build` với các gói đúng phiên bản trong lockfile. Ở thư mục gốc repo, dùng Python 3.12 của môi trường bess-core và chọn thư mục dữ liệu dành riêng cho người dùng.

```powershell
$env:PYTHONPATH = (Resolve-Path 'packages/bess-core/src').Path
python -m bess_core.server.local_workspace --assets apps/desktop/dist --data "$env:LOCALAPPDATA/BESS Design Studio/local-workspaces" --port 43183
```

Mở [workspace cục bộ](http://127.0.0.1:43183/). Cổng chỉ lắng nghe trên máy hiện tại. Mỗi dự án dùng UUID, lịch sử kỹ thuật riêng và nhật ký được phân theo ID. Bản ghi duyệt trên máy cá nhân dùng các vai diễn tập. Máy chủ Studio dùng danh tính đăng nhập và quyền thành viên thật cho từng quyết định.

## Nghiệm thu trên máy Windows ngày 29/11/2026

Bản build trước sửa dừng ở “Chưa mở được workspace” khi chạy ngoài Tauri. Bấm “Thử lại” trả cùng lỗi IPC. Bản build nghiệm thu dùng mã ứng dụng `e79f2d2`. Đã thao tác trên giao diện localhost ở 1280 × 720 và tải tệp bằng chính các nút trong ứng dụng.

| Công trình | Dữ liệu và thao tác | Kết quả quan sát |
|---|---|---|
| Xưởng Bắc | Tạo dự án trống. Nhập BAT-N, PCS-N, cổng, tuyến FEED-N17, dòng 120 A, điều kiện nhiệt và bằng chứng qua biểu mẫu. Chọn lỗi ERC rồi sửa cổng. Kéo điểm neo, hoàn tác, nhập 650 mm, xem chênh lệch, hủy, sửa lại, lưu và nạp lại trang. | Đúng cổng PCS-N-P và dòng FEED-N17. Bản vẽ CAD 2 giữ ba đỉnh (0, 0), (1600, 650), (3200, 700) mm. Đổi điểm uốn làm khung nhiệt trước đó mất hiệu lực. Bộ mẫu cập nhật cho 39,2 °C ở CN-21 và 2 K giữa CN-21 / CN-22 lúc 13:25. Kỹ sư trưởng rồi chủ đầu tư ghi quyết định diễn tập. Hồ sơ 11, thiết kế 3, CAD 2. |
| Phòng thử Tây | Mở dự án riêng, kiểm nhật ký trống. Nạp bộ hồi quy thiếu ca nóng, chọn Tmax và ΔT rồi sửa tuyến về đúng cổng. Chuyển từ 42 °C / 4 K sang 45 °C / 5 K và kiểm lại. | C12 tại 15:40 đạt 43,1 °C. C10 / C07 tại 17:05 chênh 4,7 K. Bằng chứng AP-HOT còn thiếu. Hồ sơ 6 ở bước 7, nút quyết định của chủ đầu tư bị khóa. Lệnh bổ sung đưa về đúng bảng điều kiện và bằng chứng. |
| An Phú B1 | Nạp bộ mẫu đủ hồ sơ. Từ lỗi ERC mở Bảng cáp, nối PCS-01.DC+ và đặt đỉnh cuối tại (1550, −1050) mm. Lưu, tải lại và kiểm. | Chiều dài đi 28 m, điện trở vòng 5,065 mΩ, sụt áp 2,026 V, tổn hao 810,4 W tại 400 A. Hệ thống giữ cơ sở nhiệt khi đoạn nối chỉ đổi cách biểu diễn. Bốn giá trị mẫu đã kiểm bằng quy tắc, số xác minh độc lập bằng 0. Hồ sơ 6 ghi cả hai quyết định diễn tập cho thiết kế 2 / CAD 2. |

Đã tải ba cặp HTML/JSON và so toàn bộ bản ghi nhúng trong HTML với JSON cùng phản hồi API của đúng dự án. Tệp DXF Xưởng Bắc có ba đỉnh, tệp An Phú B1 có năm đỉnh. Đã đọc lại bản vẽ theo đơn vị mm và đối chiếu tọa độ với CAD. Trên màn Phê duyệt có thể đọc đúng báo cáo đã lưu cạnh Chat, quay lại vẫn giữ ý kiến đang soạn. [Hồ sơ và ảnh nghiệm thu](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-2026-11-29)

Mười kiểm thử qua FastAPI và PostgreSQL 16 đã chạy trên cơ sở dữ liệu tạm, gồm phân quyền chéo dự án, xung đột phiên bản, chặn chủ thể tự ký cả hai vai, trả hồ sơ và nhật ký dự án. Phiên diễn tập localhost và máy trạm native có kho cục bộ riêng. Kiểm tra quyền cộng tác dùng các tài khoản riêng trên cùng máy. Bộ nhiệt dùng khung dữ liệu đầu vào; đánh giá CFD hoặc đo tại công trình cần hồ sơ nguồn riêng.

Bản Windows portable khởi động từ hồ sơ mới vào bộ chọn dự án. Đã kiểm bằng chuột trên cửa sổ WebView2, tạo và mở lại dự án, lưu thiết bị/ghi chú, chuyển về Công cụ Studio, rồi mở lại tuyến. Bảng cáp chọn AP-CBL-017 trong viewer cùng ngữ cảnh Chat ngay lần bấm đầu. Tệp DXF B0 tải từ ứng dụng native trùng từng byte với kết quả sidecar. [Chạy Studio trên Windows](file:///D:/Codex-Resources/40-Code/Environments/BESS-Design-Studio-Local/portable/Start-Studio.cmd) · [Biên bản và mã băm native](file:///D:/Codex-Resources/40-Code/Environments/BESS-Design-Studio-Local/native-verification/native-verification.json)

**Điểm còn mở khi đóng gói rộng hơn.** Khi chạy toàn bộ bộ kiểm thử Python trong một tiến trình Windows, OCCT từng dừng ở `BRepMesh_IncrementalMesh`, mã thoát `0xc0000005`. Hai lượt gặp lỗi ở hai phép dựng hình khác nhau. Từng mô-đun liên quan đã chạy riêng thành công. Checkout đối chiếu `f28f86b` cũng hoàn thành một lượt trong một tiến trình. Điều kiện gây lỗi chưa được xác định. Dịch vụ localhost cho tuyến 2D và khung nhiệt vận hành độc lập với phần chia lưới OCCT. [Log lỗi của lượt chạy liên tục](file:///D:/Codex-Resources/40-Code/Environments/BESS-Design-Studio-Local/core-qa.log)

Bộ kiểm thử Python của mã `e79f2d2` đã chạy tuần tự từng tệp, mỗi tệp trong một tiến trình mới. Cả 70 tệp thoát với mã 0, tổng cộng 269 ca đạt và 43 ca bỏ qua. Lượt PostgreSQL phía trên có bộ điều kiện riêng. [Kết quả và mã thoát từng tệp](file:///D:/Codex-Resources/40-Code/Environments/BESS-Design-Studio-Local/core-isolated-qa.txt)

## Đối chiếu phần mềm kỹ thuật

KiCad dùng danh sách vi phạm để đưa người vận hành về vị trí trên sơ đồ. LibreCAD cho phép thay đổi node của polyline. ParaView dùng chung lựa chọn giữa bảng và hình hiển thị. Studio áp dụng các quan hệ này cho cùng ID dự án và đối tượng kỹ thuật. [KiCad, Electrical Rules Checker](https://docs.kicad.org/9.0/en/eeschema/eeschema.html#electrical-rules-checker) · [LibreCAD, công cụ polyline](https://docs.librecad.org/en/latest/ref/tools.html) · [ParaView, Selecting Data](https://docs.paraview.org/en/latest/UsersGuide/selectingData.html)
