# Kiểm tra tuyến lắp đặt và vùng bảo trì bằng STEP

Studio sử dụng mô hình STEP đã gán vào vị trí của thiết bị trong revision hiện tại. STEP được chuẩn hóa từ Z-up sang hệ Y-up của workspace, đặt tâm hộp bao sau khi xoay tại vị trí thiết bị. Phép tính OCCT dùng milimét. Kết quả trả về mét và mét khối, với thể tích hiển thị ở bảng Vấn đề theo lít. [Quy trình nhập STEP và nguồn mẫu](CAD_40HC.md)

## Cách kiểm tra

- **Bảo trì.** Vùng thao tác là hộp chữ nhật theo kích thước và độ lệch đã khai báo trong fixture. Studio lọc vật cản bằng hộp bao. Khi vật cản có STEP, phép giao solid giữa vùng thao tác và vật cản xác định thể tích chồng lấn. Tiếp xúc biên có thể tích bằng 0 và được cho phép trong phép kiểm vùng này. Vật cản còn dùng hình học minh họa được kiểm bằng hộp bao. Kết quả cộng thể tích giao của từng vật cản STEP với vùng thao tác. [Fixture cơ khí 40HC](../fixtures/40hc-mechanical.json) · [OCCT Common](https://occt3d.com/dev/doc/refman/html/class_b_rep_algo_a_p_i___common.html)
- **Lắp đặt.** Mỗi đoạn tịnh tiến theo một trục với góc thiết bị cố định. Studio kiểm cụm đang di chuyển và các vật cản đã hiện diện trước bước đó. Hộp bao quét lọc cặp cần kiểm. Với cặp có STEP, Studio chia đoạn theo khoảng hở tối thiểu giữa hai solid, kể cả cặp STEP và hộp. Kết quả tách vị trí dừng của tâm cụm khỏi dấu tiếp xúc trên vật cản. Điểm dừng nằm ở đầu khoảng đã khoanh tới tiếp xúc với độ phân giải dọc tuyến 0,1 mm. Các bước sau chờ khi gặp vật cản hoặc khi phép tính OCCT chưa cho đủ cơ sở. [OCCT Distance](https://occt3d.com/dev/doc/refman/html/class_b_rep_extrema___dist_shape_shape.html)
- **Nguồn bằng chứng.** Kết quả gắn với revision, phiên bản CAD và kịch bản. Hàng Vấn đề ghi tên và SHA-256 của STEP liên quan khi phép kiểm dùng STEP. Có thể chọn hàng lỗi để mở vùng thao tác hoặc bước lắp trong 3D. Cần hình học của thiết bị, mặt mở vỏ, dụng cụ, đồ gá và quỹ đạo đã duyệt để lập phương án thi công thực tế. [Mẫu STEP tổng hợp](../fixtures/cad/README.md)

## Ca đối chứng trên fixture

| Ca | Kết quả tham chiếu |
| --- | --- |
| Mẫu PCS có giao và vùng `aux-east-clear` | Vùng X = 5,85–6,19 m cắt mấu PCS dài 0,34 m trong vùng. Tiết diện phần cắt là 0,20 × 0,20 m. Thể tích giao 0,0136 m³ (13,6 L). |
| Mẫu PCS thông và cùng vùng `aux-east-clear` | Hộp bao PCS vẫn phủ vùng theo X. Mặt dưới mấu ở Y = 1,975 m, cách mặt trên vùng 0,075 m. Thể tích giao bằng 0. |
| Mẫu PCS tiếp xúc khi dịch riêng cho kiểm thử vùng | Dịch PCS +0,34 m theo X. Mấu chạm mặt xa X = 6,19 m của vùng, thể tích bằng 0. |
| Lắp Rack trước rồi lắp mẫu PCS có giao | Tâm PCS đi theo −X và chạm AUX ở X = 6,750 m. Điểm tiếp xúc nằm trên mặt X = 5,850 m của AUX. Tại đích X = 6,650 m, giao tĩnh bằng 0,004 m³ (4 L). |
| Lắp mẫu PCS có giao hoặc mẫu thông trước rồi đưa Rack 05 vào | Tâm Rack 05 xuất phát tại X = 8,300 m. Nửa bề rộng theo X là 0,650 m. Hai mẫu PCS đều có mặt phía ngoài tại X = 7,550 m, nên Rack 05 chạm khi tâm đến X = 8,200 m. Bước đặt AUX chờ. |

Khi chưa gán STEP, hồ sơ dùng hộp minh họa. Trong kịch bản lắp PCS trước, mặt ngoài của hộp PCS ở X = 7,025 m nên Rack 05 dừng tại X = 7,675 m. Các con số này dùng để đối chứng phép kiểm phần mềm trên fixture. [Kích thước fixture và ca tiếp xúc](../fixtures/cad/README.md)

## Chạy thử trên desktop

Trong **Bản vẽ → Mô hình CAD STEP**, nạp mẫu 40HC có giao hoặc mẫu thông. Mở **Lắp đặt**, chọn **Rack trước, PCS sau** hoặc **PCS trước · ca va chạm** và phát trình tự. So sánh vị trí dừng, vật cản và các bước chờ. Trong **Bảng Vấn đề**, chọn hàng vùng thao tác để nhìn vùng và thiết bị cản trong 3D.

```powershell
uv run --locked --project packages/bess-core pytest packages/bess-core/tests/test_cad_motion.py packages/bess-core/tests/test_cad_maintenance.py packages/bess-core/tests/test_cad_engineering.py
```

Để lặp lại smoke test desktop, mở Studio với dữ liệu trống và đặt `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` thành `--remote-debugging-port=9347 --remote-debugging-address=127.0.0.1`. Chạy từ thư mục gốc:

```powershell
uv run --no-project --python 3.12 --with playwright==1.61.0 python -X utf8 apps/desktop/scripts/smoke_cad_motion.py
```
