# Mốc đầu tiên · màn Kết quả trong chính Studio
**Đầu vào để build.** contracts/demo-result.json là fixture riêng, tái lập được. Tải fixture qua provider đọc kết quả của workspace đang mở. Render hình từ tọa độ và giá trị, có hit-test từng cell/tuyến. Không cần khởi động MATLAB hay OpenFOAM để anh duyệt giao diện. Không nhúng logo hoặc chụp nguyên UI bên thứ ba. Nếu thêm ảnh nền, lưu nguồn, giấy phép và attribution.

**Bố trí desktop đề xuất.** Từ danh mục của dự án mở Kết quả → Điện hoặc Nhiệt. Trái là cây tài sản/tín hiệu có thể thu gọn. Giữa là viewer, dưới là timeline và bảng giá trị; bên phải luôn là Chat. Thanh trên có dự án, revision, ca, nguồn, đơn vị và thời điểm. Khung nhìn 1280×720 phải đọc được chú giải và chat, có thể kéo rộng viewer và dùng bàn phím để chọn frame/cell. Giữ bảng màu Studio hiện hành; màu dữ liệu có legend, giá trị và ký hiệu đạt/vượt để đọc được cả khi khó phân biệt màu. Chọn đối tượng giữ focus, Esc xóa chọn, tooltip và hàng bảng cùng tên.

**Nhiệt.** Mở mặt cắt Z=100 mm với bốn cell ở tâm đã khai báo; nhiệt độ °C, chênh lệch K. X tăng sang phải, Y tăng lên trên. Ca A/B chung camera, mặt cắt, timestamp và thang 30–46 °C. Hiển thị màu rời rạc theo cell cho fixture này. Chế độ field/mesh liên tục chỉ bật khi payload có lưới/trường tương ứng. Bấm Tmax đánh dấu một cell; bấm ΔT đánh dấu cả cực đại và cực tiểu. Khi bằng nhau, chỉ rõ các cell đồng hạng và quy tắc chọn ID đầu theo thứ tự chữ. Phân biệt cực trị tại frame đang chọn với cực trị toàn ca.
 
**Điện.** Cây thiết bị → tuyến F01 → tín hiệu I, ΔV, P_loss. Sơ đồ mini làm nổi tuyến giữa hai terminal. Chart có các trục/ô biểu đồ riêng theo đơn vị, con trỏ thời gian chung, bảng giá trị chính xác; zoom thời gian không sửa dữ liệu. Chọn tín hiệu hoặc hàng bảng cập nhật Chat và viewer. Mở Bảng cáp giữ nguyên project/route. Không có mẫu dòng thì đường cong bị ngắt, không nội suy thành giá trị đã đo.

| Kịch bản bấm | Kết quả nhìn thấy và đối chiếu |
|---|---|
| A, 60 s → Tmax rồi ΔT | 44 °C ở C04; 9 K giữa C04 và C01 (35 °C); hai chỉ tiêu vượt 42 °C/5 K. |
| Giữ 60 s → so B | 40 °C ở C04; 4 K giữa C04 và C01; cả hai đạt. Không đổi góc nhìn hoặc tự co thang màu. |
| Giữ so sánh → 120 s | A 43 °C/5 K; chỉ Tmax vượt. B 41 °C/4 K đạt. Dấu bằng ngưỡng được tính đạt trong fixture này. |
| Chuyển Điện, chọn F01, 120 s | 200 A, nguồn 800 V, sụt 1 V, tổn hao 200 W. Mở Bảng cáp chọn F01. Ở 0 s các giá trị dòng, sụt áp, tổn hao bằng 0. |
| Hỏi Chat “Vì sao A bị chặn ở phút đầu?” | Dẫn đúng case A, 60 s, C01/C04 và hai ngưỡng. “Nâng ngưỡng lên 45” → hỏi chỉ tiêu/đơn vị/phạm vi, cho xem diff, hủy giữ nguyên. |
| Bỏ một cell ở frame B; đổi CAD; ngắt provider | Lần lượt hiện thiếu coverage, kết quả thuộc revision cũ, lỗi có retry. Giữ selection khi retry thành công; không tô đạt khi thiếu dữ liệu. |
| Export và mở lại | Giữ nhãn “Dữ liệu minh họa · chưa chạy solver” trong viewer, chat, export và màn mở lại. Fixture không thể nâng trạng thái bằng chứng OEM. |

**Bằng chứng nghiệm thu UI:** đi từ màn chọn dự án bình thường, bấm đủ từng hàng, lưu ảnh A/B cùng frame và ảnh Chat, kiểm file xuất với fixture. Một video ngắn hoặc chuỗi ảnh kèm ID build, đường mở và profile QA để anh bấm lại. Không ghi đè dịch vụ 43183 đang review.

**Nguồn tham chiếu đã xem:** OpenFOAM mô tả cách hậu xử lý với ParaView; ParaView mô tả slice và comparative views; Simscape Results Explorer tổ chức dữ liệu theo cây model để chọn và vẽ tín hiệu theo thời gian. Phần Studio tự dựng các thao tác tương ứng từ dataset.
- https://www.openfoam.com/documentation/user-guide/7-post-processing/7.1-parafoam
- https://docs.paraview.org/en/latest/UsersGuide/displayingData.html
- https://www.mathworks.com/help/simscape/ref/simscaperesultsexplorer.html
