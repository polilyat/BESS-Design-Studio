# BESS Design Studio — đặc tả triển khai và nghiệm thu thương mại
Ngày 03/12/2026. Chủ sản phẩm đã chọn tái dựng trên nhánh riêng từ 1c5ee435. Mục tiêu là sản phẩm dùng được cho nhiều công trình. An Phú là một ca thử. Kit 001 là mốc pilot, 002 quy định toàn bộ sản phẩm và 003 quy định cách chứng minh từng tuyên bố kỹ thuật.

## Phạm vi giao
Bản phát hành phải cho kỹ sư đi từ hồ sơ khảo sát đến đề xuất có thể kiểm tra, mở lại và duyệt. Dùng đủ danh mục specs/002-bess-commercial/screen-inventory.csv gồm 224 ID với tên, màn, thao tác, phản hồi và căn cứ kỹ thuật. Theo dõi cả 224, lập bảng từng ID với vai, điều kiện đầu vào, thao tác, kết quả lưu, phản hồi khi lỗi, tiêu chí nghiệm thu và đường dẫn bằng chứng. Cho phép nhiều thao tác dùng chung viewer khi hợp lý. Mỗi ID chỉ được đánh dấu đã triển khai khi thao tác chính thực hiện được. Việc hoãn sang edition khác cần ghi lý do và quyết định phạm vi.

| Phần | Hành vi cần có để nghiệm thu |
|---|---|
| P01 Khảo sát | Tạo dự án trống, nhập bảng và tài liệu, xem trước ánh xạ, phát hiện thiếu đơn vị/nguồn. Lưu nháp, bổ sung riêng ô lỗi, hủy nhập và mở lại. Lưu hệ tọa độ, múi giờ, revision và nguồn. |
| P02 CAD | Chọn đúng instance/terminal trong cây và viewer, chỉnh kích thước/ràng buộc, snap, local/world, layer, đường cáp, bán kính uốn. Đo khoảng hở, xem clash, tách cụm, cắt mặt, bản vẽ và BOM. Kiểm preview/hủy/undo/redo, save/reopen, STEP/DXF mở bằng công cụ độc lập và sai số theo dung sai duyệt trước. |
| P03 Điện | Từ sơ đồ một sợi chạy ERC, chọn lỗi để focus đúng terminal/tuyến, mở Bảng cáp, sửa và kiểm lại. Hiển thị dòng, sụt áp, tổn hao, ampacity, sự cố và phối hợp bảo vệ khi đủ dữ kiện. Truy về điều kiện lắp, nguồn đặc tuyến, đơn vị và revision. |
| P04 Nhiệt | Nhập tổn hao, vật liệu, tiếp xúc, lưu lượng, nhiệt độ biên, lưới và profile ngưỡng. So sánh A/B trên cùng đại lượng, thang và frame. Tmax/ΔT đánh dấu đúng cell và hiện bài tính. Đổi ngưỡng, chạy lại, lưu cả hai bộ kết quả. Theo dõi hội tụ, cân bằng năng lượng và độ nhạy theo lưới khi áp dụng. |
| P05 Twin | Asset ID nối CAD, mạch, cảm biến và hồ sơ. Replay có chọn thời gian, tua, tạm dừng và so mô phỏng với đo. Cho thấy kênh mất mẫu, sai đơn vị và mapping thiếu. Viewer, Chat và báo cáo cùng frame, asset và revision. |
| P06 Kho tri thức | Nhập và quản lý datasheet/tiêu chuẩn theo edition, hiệu lực, quyền và trang nguồn. Tìm theo thiết bị/điều kiện lắp. Kết luận kỹ thuật liên kết đúng mục áp dụng; khi đổi edition đánh dấu các kết luận cần rà lại. |
| P07 Chat kỹ sư | Giữ Chat cạnh viewer xuyên luồng. Dùng selection, dự án, ca và revision hiện tại. Hỏi đúng trường thiếu khi thiếu dữ liệu hoặc ý định còn mơ hồ, dẫn nguồn, trình preview trước khi sửa. Chấp thuận tạo đúng một revision; hủy, xung đột và đổi dự án bảo toàn dữ liệu. |
| P08 Engine/API/MCP | Hàng đợi nhận input có schema, đơn vị, hash và revision; đăng ký solver, kiểm tra quyền và khả dụng. Theo dõi chờ/chạy/hủy/lỗi/thành công/kết quả cũ. Có timeout, retry và phục hồi. Trả tên engine, phiên bản, tham số, artifact và log. Theo dõi riêng năng lực native/OpenFOAM, PyBaMM, SciPy, ngspice, CAD và MATLAB/Simscape. |
| P09 Duyệt và giao nhận | Kỹ sư gửi phương án; kỹ sư trưởng trả lý do về bước 7 hoặc ký kỹ thuật. Chủ đầu tư chỉ quyết định chuyển sang thiết kế chi tiết sau ký nội bộ. Khóa ký khi thiếu/bị vượt điều kiện. Hồ sơ xuất chứa bản vẽ, kết quả, giả thiết, bằng chứng, người quyết định, revision và lịch sử trả/sửa. |
| P10 Phát hành | Phân quyền theo dự án, lưu và khôi phục DB, xử lý ghi đồng thời, mạng ngắt, nâng cấp và rollback. Gói phát hành có version/hash, publisher, hướng dẫn cài/chẩn đoán/khôi phục. Nghiệm thu Windows và Linux đúng phạm vi hỗ trợ đã công bố. |

## Nền kỹ thuật
Tuân theo AGENTS.md và contracts/data-model của từng kit. Desktop giữ composition ở app, hành vi ở feature, shared IPC có kiểu; domain điện/nhiệt độc lập server/desktop. Dùng optimistic revision, CAD version và kiểm tra thành viên dự án tại API/MCP. Giữ token theo hồ sơ Windows. Mỗi đại lượng có đơn vị, hệ quy chiếu, điều kiện áp dụng và nguồn. Dữ liệu đo, dữ liệu nhà sản xuất, mô phỏng và mẫu minh họa cần nhãn rõ trong UI lẫn file xuất. Dẫn chuẩn theo mã, edition và mục áp dụng. Xác nhận số hiệu trước khi dùng cho hồ sơ khách hàng.

## Thứ tự giao việc
1. Khôi phục nguồn và 37 tài nguyên theo manifest hiện hành; tạo branch và worktree riêng. Đọc các lệnh lịch sử như bằng chứng, kiểm từng thay đổi trước khi áp dụng. Tạo một baseline chạy được và lưu hash.
2. Ưu tiên luồng SLD → ERC → định vị → Bảng cáp → CAD → kiểm điện/nhiệt → duyệt/trả → xuất. Sau đó hoàn thiện thao tác các nhóm còn lại theo ma trận 224. Áp dụng cùng hệ màu và thao tác điều hướng trên desktop.
3. Gắn solver thực vào lệnh người dùng trong app. Với mỗi ca ghi input, phiên bản binary, tham chiếu, sai số, kết quả, vị trí viewer và file xuất. Làm lại các ca trước đây đã ghi nhận theo bộ thử tương ứng. So sánh 10 ca mô phỏng nếu tái dựng được đầy đủ định nghĩa.
4. Nghiệm thu biệt lập từng tính năng → đầu-cuối trên hai dự án mới với cả hai nhánh quyết định → toàn cục cùng một candidate → review sau đóng băng. Ghi cả fail/skip và lý do. Chạy lại sau sửa trên candidate cuối. Gắn từng kết luận với commit và chứng cứ mới.
5. Đóng gói Git bundle có đủ lịch sử nhánh, tài nguyên ngoài Git, spec, matrix, test log, mẫu báo cáo và manifest SHA-256. Clone thử, mở lại dự án, đối chiếu file xuất và bàn giao cho local lưu bản sao.

## Mốc ký
Q01 edition và phạm vi; Q02 round-trip assembly OEM có quyền dùng; Q03 điện và nhiệt có đối chứng độc lập; Q04 twin, tài liệu và quyền trên chuỗi dữ liệu ứng dụng thực; Q05 installer đã ký và hai máy Windows qua LAN; Q06 tái lập toàn bộ trên candidate cuối. Ghi rõ phụ thuộc ngoại kiểm và bằng chứng cần cung cấp. Không tự ký thay kỹ sư trưởng/chủ đầu tư. Khi chưa có OEM, chứng thư hoặc nền thử, làm hết phần phần mềm có thể kiểm và báo riêng điều kiện chờ. Mốc cũ 435/449 core, 45/45 desktop và 10/10 ca là số lịch sử để đối chiếu. Không chuyển điểm pass sang bản tái dựng.

## Tài liệu thực thi
Kèm nguyên thư mục specs/001*, 002*, 003* của baseline, gồm tasks, plan, quickstart, data-model, hợp đồng, CSV và trình check-kit. Khi hai nguồn mô tả khác nhau, giữ nguồn và nêu khác biệt trong biên bản thay vì âm thầm giảm phạm vi.
