# Hồ sơ phối hợp thẩm định PCCC cho mẫu 40HC

## Điều khoản và phạm vi

Điều 15 Nghị định 347/2026/NĐ-CP sửa Điều 11 Nghị định 105/2025/NĐ-CP. Điều 11 quy định trách nhiệm phối hợp của cơ quan quản lý chuyên ngành khi được yêu cầu tham gia ý kiến trong phạm vi phụ trách để phục vụ thẩm định thiết kế PCCC. Trích đoạn trong Studio dùng điều khoản **Điều 11** và trang 7 của bản ký Nghị định 347/2026/NĐ-CP. [Bản ký, trang 7](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/9/347_2026_nd-cp_08092026_7-signed.signed.pdf#page=7) · [Hồ sơ văn bản 347/2026/NĐ-CP](https://vanban.chinhphu.vn/?classid=1&docid=219411&pageid=27160) · [Hồ sơ văn bản 105/2025/NĐ-CP](https://vanban.chinhphu.vn/?classid=0&docid=213702&pageid=27160)

Studio dùng điều khoản này làm căn cứ cho **phép kiểm hồ sơ mẫu**. Người phụ trách chọn hồ sơ địa điểm, duyệt và ghi nhận điều khoản rồi bật phép kiểm. Nút **Ghi bộ hồ sơ mẫu** lưu bằng chứng tổng hợp với ID revision và dấu vân tay của bố trí, đầu nối và tuyến cáp. Hồ sơ mẫu chỉ chứng minh luồng kiểm tra của ứng dụng. Phân loại công trình, yêu cầu phối hợp thực tế và kết quả thẩm định cần được xác nhận riêng. [Hợp đồng kỹ thuật và hiệu lực bằng chứng](../SYSTEM_DESIGN.md#6-hợp-đồng-kỹ-thuật-và-logic-quyết-định)

- Khi thiếu hồ sơ mẫu hoặc dấu vân tay của phương án đang xem khác với hồ sơ đã ghi, bảng **Vấn đề** báo **Chưa đủ cơ sở**.
- Khi dấu vân tay khớp, cảnh báo biến mất và tab **Hồ sơ áp dụng** hiển thị hồ sơ mẫu khớp phương án.
- Đổi hồ sơ địa điểm yêu cầu bật lại phép kiểm cho địa điểm mới. Khi quyết định duyệt bị thu hồi, phép kiểm tự tạm dừng.

Mẫu 40HC chỉ có hình học concept và ca cáp tổng hợp. Điều 11 không cung cấp ngưỡng số cho khoảng cách an toàn, đường xe chữa cháy, thoát nạn, cấu kiện chịu lửa hay thiết bị PCCC. Các đánh giá đó cần điều khoản và dữ liệu công trình riêng. [Giới hạn của fixture 40HC](../fixtures/README.md) · [Danh mục nguồn chính thức](../fixtures/standards.json)

## Nghiệm thu thủ công

1. Chạy Studio với một thư mục dữ liệu thử nghiệm trống. Mở mẫu 40HC và ghi lại ID revision. Dùng thông tin địa điểm giả lập, quốc gia Việt Nam, thành phố **Hà Nội** và công năng **BESS container ngoài trời (mẫu)**. Chạy tra cứu rồi kiểm hồ sơ có cổng văn bản Hà Nội. Cổng này dùng tra cứu, không đủ để duyệt điều khoản hoặc ghi áp dụng. [Hướng dẫn khởi chạy](../README.md) · [Cổng văn bản Hà Nội](https://vanban.hanoi.gov.vn/)
2. Mở nguồn `vn-pccc-decree-amendment` và đối chiếu **Điều 11**, trang 7. Thử **Ghi vào hồ sơ áp dụng** trước khi duyệt, rồi thử duyệt bằng số điều khoản ngoài đoạn trích. Cả hai thao tác phải bị từ chối. Duyệt với **Điều 11** và lý do phạm vi của ca thử, sau đó ghi vào hồ sơ. Kiểm nhật ký giữ quyết định, địa điểm, phiên bản hồ sơ, điều khoản và SHA-256 nguồn. Nếu quá trình lấy nguồn thất bại, hồ sơ giữ trạng thái cần đối chiếu và không cho duyệt dựa vào metadata.
3. Chọn **Chọn hồ sơ này cho dự án**, rồi **Bật phép kiểm**. Khi chưa có hồ sơ mẫu, bảng **Vấn đề** hiện **Chưa đủ cơ sở**. Chọn **Ghi bộ hồ sơ mẫu** để xác nhận cảnh báo biến mất. Chọn dây Rack 05 → PCS rồi **Nâng tuyến 0,5 m**. Cảnh báo phải xuất hiện ở bản xem trước và còn sau khi lưu phương án mới.
4. Tạo một hồ sơ khác với cùng công năng nhưng chọn **TP. Hồ Chí Minh**. Kiểm nguồn địa phương dẫn đến hệ thống văn bản của Phòng Cảnh sát PCCC và CNCH TP.HCM. Duyệt điều khoản, trạng thái áp dụng và gói phối hợp của Hà Nội không xuất hiện trong hồ sơ mới. Quay về Hà Nội để xác minh lịch sử vẫn truy lại được. [Hệ thống văn bản PCCC TP.HCM](https://pccc-congan.hochiminhcity.gov.vn/he-thong-van-ban)
5. Trở lại hồ sơ đã duyệt và ghi quyết định từ chối nguồn. Kiểm rằng bản ghi áp dụng mất hiệu lực, lịch sử duyệt còn truy lại được và thao tác ghi áp dụng mới bị chặn cho đến khi có quyết định duyệt hợp lệ.

Nghiệm thu trên bản cài 0.4.0, Windows 11 x64 ngày 13/11/2026. Kịch bản desktop đi qua cả hai địa điểm, kiểm tra tạo và mất hiệu lực của bằng chứng mẫu, rồi mở lại để xác nhận dữ liệu vẫn được lưu. Trên 24 lượt chuyển giữa tuyến 2 m và 3 m, thời gian từ thao tác đến khi cảnh báo xuất hiện hoặc biến mất trong WebView2 đạt p95 183,4 ms và tối đa 185,4 ms. [Kịch bản kiểm thử desktop](../apps/desktop/scripts/smoke_site_rules.py)
