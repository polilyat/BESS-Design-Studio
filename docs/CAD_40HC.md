# Nhập STEP và kiểm tra CAD trên mẫu 40HC

1. Mở **Bản vẽ → Mô hình CAD STEP**. Chọn vị trí trên danh sách, bản vẽ, BOM hoặc 3D.
2. Chọn **Nhập STEP** và mở tệp `.step` hoặc `.stp`. Studio dùng đơn vị khai báo trong STEP, đổi Z-up sang Y-up của workspace, xoay quanh Y và đặt tâm hộp bao sau xoay vào tọa độ vị trí. Có thể nhập lại tệp với góc khác hoặc gỡ liên kết.
3. Bấm một hàng `cad.solid-overlap` trong **Vấn đề** để định vị phần tử và chọn vật cản. Hàng lỗi ghi thể tích giao, tên tệp, SHA-256 và revision.
4. Chọn **Xuất PDF** hoặc **Xuất DXF** ở Bản vẽ, hoặc **Xuất BOM CSV** ở BOM. PDF vector A3 gồm mặt bằng, mặt đứng và mặt bên có ghi tỷ lệ. DXF ghi đơn vị mm và đặt ba hình chiếu ở tỷ lệ 1:1 trong modelspace. BOM CSV UTF-8 chứa định lượng theo nhóm và liên kết nguồn theo vị trí.

Hồ sơ nhận STEP Part 21 tự chứa gồm khối kín đã kiểm tra, tối đa 16 MiB mỗi tệp. Các tệp gốc, tên, mã băm, vị trí và góc xoay được lưu trong cơ sở dữ liệu cục bộ. Phiên bản CAD tăng khi thay liên kết hoặc gỡ mô hình. Bản vẽ xuất mang cả revision thiết kế và phiên bản CAD. Đường cong nhìn thấy được xấp xỉ bằng polyline với độ lệch mục tiêu 0,25 mm. Mỗi hình chiếu xác định cạnh nhìn thấy trong từng phần tử CAD. [CadQuery OCP](https://github.com/CadQuery/OCP/tree/7.9.3.0) · [Phép giao Open CASCADE](https://occt3d.com/dev/doc/refman/html/class_b_rep_algo_a_p_i___common.html)

## Ca đối chứng

| Thao tác | Cặp đánh giá | Kỳ vọng |
| --- | --- | --- |
| **Nạp mẫu có giao nhau** | `pcs-01` với `aux-01`, cả hai có STEP | Hai khối giao nhau 0,004 m³ (4 L); bảng Vấn đề mở được hai đối tượng. |
| **Nạp mẫu không giao nhau** | Cùng cặp, hộp bao vẫn chồng nhau | Hai khối tách nhau, không xuất hiện lỗi giao thể tích. |

Tệp trong `fixtures/cad` là hình học tổng hợp có thể tái tạo bằng `uv run --locked --project packages/bess-core python fixtures/cad/generate.py`. Gói đồ mẫu ưu tiên bảo toàn STEP đã nhập ở hai vị trí. Các vị trí chưa gắn STEP dùng khối hộp minh họa trừ vỏ container, vốn chỉ là đường bao. Bảng trên áp dụng cho bố trí tĩnh. Quỹ đạo lắp và vùng bảo trì có ca kiểm riêng. BOM mô tả các vị trí thiết kế, còn cấu trúc sản xuất nội bộ cần BOM do OEM cung cấp. [Nguồn và công thức đối chứng](../fixtures/cad/README.md) · [Quỹ đạo lắp đặt và vùng bảo trì](CAD_MOTION_40HC.md)

## Kiểm thử desktop Windows

Mở bộ cài thử với `BESS_STUDIO_DATA_DIR` là thư mục trống, và đặt `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` thành `--remote-debugging-port=9346 --remote-debugging-address=127.0.0.1` khi khởi động Studio. Từ thư mục gốc, chọn một thư mục xuất trống rồi chạy hai lượt. Giữ nguyên thư mục dữ liệu khi đóng và mở lại Studio giữa hai lượt.

```powershell
uv run --no-project --python 3.12 --with playwright==1.61.0 --with pywinauto==0.6.9 --with pypdf==7.0.1 python -X utf8 apps/desktop/scripts/smoke_cad.py exercise --output .\cad-qa
uv run --no-project --python 3.12 --with playwright==1.61.0 --with pywinauto==0.6.9 --with pypdf==7.0.1 python -X utf8 apps/desktop/scripts/smoke_cad.py verify --output .\cad-qa
```
