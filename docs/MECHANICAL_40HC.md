# Bản vẽ, BOM và kiểm tra cơ khí 40HC

**Bản vẽ** dựng mặt bằng, mặt đứng và mặt bên từ vị trí tâm và kích thước bao của revision hiện tại. Chọn một chi tiết để xem hình chiếu riêng, kích thước theo mét và mã vị trí. Mã này dùng chung với mô hình 3D, cây thiết bị và các vị trí trong BOM. BOM nhóm 43 đối tượng thành một vỏ 40HC, năm rack, 35 pack, một khoang phụ trợ và một PCS. Vật liệu được đánh dấu chưa xác nhận. [Tham chiếu kích thước và trục tọa độ](../fixtures/README.md)

Mở **Lắp đặt** để chọn kịch bản và phát từng bước hoặc cả trình tự. Đổi thứ tự bằng các nút lên/xuống để chạy lại phép kiểm. 3D hiển thị những cụm đã lắp và cụm đang di chuyển. Khi gặp va chạm, mô phỏng dừng ở tiếp xúc đầu tiên. Các bước sau chờ xử lý bước bị chặn. Kịch bản và thứ tự thử thuộc phiên xem.

| Kịch bản | Kết quả để đối chiếu |
|---|---|
| **Rack trước, PCS sau** | Rack 05 và bảy pack đi vào từ +X, sau đó là khoang phụ trợ và PCS. Ba bước hoàn thành. |
| **PCS trước · ca va chạm** | PCS chặn Rack 05. Tâm rack dừng tại X = 7,675 m. Bước đặt khoang phụ trợ chờ. |
| **Không gian bảo trì · ca va chạm** | Vùng thao tác mở rộng của khoang phụ trợ chồng lên PCS. Bấm hàng va chạm trong **Vấn đề** để nhìn vùng này trong 3D. |

Kích thước vùng thao tác và tuyến lắp do fixture quy định. Phép kiểm so sánh các hộp bao, quét cụm tịnh tiến từng trục với hướng cố định và dùng mô hình vỏ có mặt đầu mở cho ca lắp. Kết quả phục vụ so sánh trình tự minh họa. Hồ sơ chế tạo và phương án thi công cần hình học OEM, kích thước cửa, đồ gá và dữ liệu bảo trì thực tế. [Fixture 40HC cơ khí](../fixtures/40hc-mechanical.json)

Kịch bản nghiệm thu desktop kiểm topbar, chọn chi tiết trên bản vẽ và BOM, phát đủ ba bước, đổi thứ tự để tính lại va chạm và mở vùng bảo trì từ bảng Vấn đề. Nó chạy trên một cửa sổ thử nghiệm WebView2 có bật CDP cục bộ. [Kịch bản kiểm thử Windows](../apps/desktop/scripts/smoke_mechanical.py)
