# Quy trình nghiệm thu và review độc lập · BESS Design Studio

Áp dụng cho bản ứng viên giao pilot hoặc phát hành thương mại. Dev hoàn tất thay đổi và tự kiểm. QA nghiệm thu đầu–cuối, biệt lập và toàn cục trên cùng bản ứng viên. Khi hồ sơ của cả ba lớp đã sẵn sàng, một agent độc lập mới nhận việc review code và đánh giá bằng chứng. Chủ sản phẩm chốt phát hành cho phạm vi đã được bộ môn xác nhận. Các mã CAD-01 đến SUP-01 lấy từ [spec, mục 1.4](../SYSTEM_DESIGN.md). Đây là quy trình dùng cho các lần nghiệm thu sau.

## 1. Điểm bàn giao từ dev sang QA

Dev đánh dấu **Sẵn sàng nghiệm thu** khi thay đổi đã tích hợp, build thành công, tự kiểm đường đi chính và bàn giao đủ bốn mục sau:

1. Commit nền và commit ứng viên để đọc đúng diff, mã băm bộ cài, phiên bản core/solver, môi trường và phiên bản dữ liệu thử.
2. Các khả năng xin duyệt, hành vi mong đợi, phạm vi bị tác động và danh sách việc còn mở. Với kết quả vật lý, chốt nguồn đối chứng và dung sai trước khi chấm.
3. Hướng dẫn mở bản build và tái hiện, dữ liệu đầu vào được phép dùng, kết quả CI/tự kiểm có liên kết.
4. Danh tính thử theo vai trò, thư mục dữ liệu riêng và cách đặt lại ca thử. Giữ nguyên cơ sở dữ liệu dự án và gói đã ký.

Trong lúc dev đang sửa, các test nhanh và CI vẫn chạy bình thường. Chỉ tạo yêu cầu review độc lập sau bước 2 dưới đây. Nếu phát hiện lỗi chặn trong quá trình nghiệm thu, QA trả dev ngay với bằng chứng tái hiện, tránh tiếp tục chạy các ca phụ thuộc.

## 2. Ba lớp nghiệm thu

| Lớp | QA thực hiện gì | Bằng chứng để qua |
|---|---|---|
| **Đầu–cuối · Kỹ sư có hoàn thành công việc trên bản cài?** | Tạo hai dự án từ trống với cấu hình khác nhau. Qua UI thật, chọn thiết bị, dựng CAD/điện, định vị lỗi ERC, sửa tuyến, hủy hoặc hoàn tác, lưu và mở lại. Kiểm nhiệt, yêu cầu Chat làm rõ một chỉ dẫn mơ hồ, kiểm nhánh xác nhận và nhánh hủy. Đi đến hai kết thúc: duyệt khi đủ bằng chứng, trả đúng bộ môn khi thiếu. Xuất và mở lại hồ sơ. | Ghi thao tác, kết quả quan sát, ID đối tượng/revision và file xuất. So ít nhất một giá trị điện và một giá trị nhiệt giữa UI, backend và báo cáo. Ảnh hoặc video minh chứng vị trí, thao tác và trạng thái. |
| **Biệt lập · Thành phần có cho đúng kết quả?** | Dùng đầu vào cố định, kho tạm sạch và kết quả tham chiếu độc lập. Kiểm chiều dài/đơn vị CAD, sụt áp và tổn hao, Tmax và ΔT cùng nhóm/cùng thời điểm, xác nhận Chat trên bản sửa cũ, lưu song song và job trả muộn. Chạy ca biên và ca thiếu dữ liệu cho các thành phần chịu tác động. | Với mỗi ca, ghi đầu vào, nguồn đáp số, kết quả mong đợi/thực tế, dung sai và trạng thái. Có thể dẫn lại CI đúng commit/đầu vào nếu đã bao phủ ca đó. Ghi rõ ca dùng mock, ca chạy solver thực và ca có số đo độc lập. |
| **Toàn cục · Bản ứng viên có hoạt động như một sản phẩm?** | Trên cấu hình phát hành đại diện, đối chiếu toàn bộ khả năng xin công bố. Kiểm biên desktop–API/MCP–worker–kho, quyền giữa hai dự án, hai người sửa cùng lúc, kết quả cũ, ngắt/kết nối lại. Diễn tập cài mới, nâng cấp, khôi phục, kiểm gói đã ký sau phục hồi. Đối chiếu giới hạn hiệu năng, quyền phân phối và khả năng hỗ trợ theo phạm vi phát hành. | Ma trận mã khả năng → ca thử → bằng chứng → chủ sở hữu. Ghi cấu hình máy/mạng, mã băm bản cài/gói khôi phục, kết quả đo và lỗi còn mở. Mục ngoài phạm vi phải ghi lý do và thu hẹp câu công bố tương ứng. |

Mỗi ca có một trạng thái: **Đạt**, **Không đạt**, **Chưa đủ bằng chứng** hoặc **Ngoài phạm vi** kèm lý do. Ca phát hiện đúng một thao tác bị chặn có thể đạt nghiệm thu phần mềm trong khi kết luận kỹ thuật của dự án thử vẫn là *Chưa đủ cơ sở*.

## 3. Agent reviewer chỉ nhận việc sau khi hoàn tất

QA chuyển trạng thái sang **Chờ review độc lập** khi ba lớp đã có biên bản, lỗi chặn đã sửa và kiểm lại, bằng chứng khớp bản ứng viên. Điều phối giao đúng một lượt review cho agent độc lập với tác giả thay đổi. Reviewer dùng quyền chỉ đọc, đánh giá code, test và bằng chứng, trả nhận xét tập trung một lần cho dev. Dev sở hữu mọi bản sửa.

**Nội dung giao reviewer:** “Đọc spec của các mã xin duyệt, diff từ commit nền đến commit ứng viên và ma trận bằng chứng. Lần theo các đường dữ liệu hoặc quyền có thể làm sai kết luận. Ưu tiên lỗi vật lý/đơn vị, sai phiên bản, mất dữ liệu, quyền ký, hồi quy và test có thể đạt giả. Chỉ chạy lại một ca cụ thể khi có mâu thuẫn, thiếu bằng chứng hoặc cần xác minh phát hiện. Kết luận cho đúng mã build.”

Mỗi phát hiện ghi **mức độ · mã khả năng · file/dòng hoặc mã ca · bằng chứng · tác động · điều kiện đóng**. Sai số làm đổi kết luận kỹ thuật, ký sai phiên bản/quyền, rò hoặc mất dữ liệu, hỏng phục hồi hay thiếu bằng chứng bắt buộc đều chặn phạm vi bị ảnh hưởng. Vấn đề nhỏ có thể chuyển tiếp khi có người nhận và điều kiện xử lý. Reviewer trả một trong ba kết luận **Đề nghị chấp nhận**, **Trả sửa**, **Thiếu bằng chứng**.

## 4. Sửa, kiểm lại và chốt

Dev sửa trên commit mới. QA ghi mã phát hiện → bản sửa → các ca bị ảnh hưởng. Chạy lại ca từng lỗi và các luồng tích hợp phụ thuộc. Nếu thay đổi chạm schema, phân quyền, phiên bản kết quả hoặc phương thức đóng gói, mở lại phần nghiệm thu toàn cục liên quan. Bằng chứng dùng lại phải có căn cứ rằng thành phần, đầu vào và phạm vi vẫn phù hợp. Reviewer chỉ rà phần sửa và phạm vi phát sinh sau khi dev hoàn tất lượt mới.

**Chỉ chốt** khi cả ba lớp đủ bằng chứng cho phạm vi xin duyệt, reviewer đề nghị chấp nhận đúng bản cuối, không còn phát hiện chặn, bộ môn xác nhận phạm vi kỹ thuật và chủ sản phẩm duyệt nguyên văn câu được công bố. Nếu thu hẹp phạm vi, cập nhật câu công bố, giới hạn khách sẽ thấy và các ca bị ảnh hưởng trước khi ký. Đổi bản cài sau khi chốt tạo ứng viên mới.

| Phiếu chốt một bản ứng viên | Nội dung cần ghi |
|---|---|
| Phạm vi | Phiên bản, commit nền/đích, hash bộ cài, môi trường, mã khả năng, pilot hay thương mại |
| Bằng chứng | Liên kết biên bản đầu–cuối, biệt lập, toàn cục và các ca chưa đạt/ngoài phạm vi |
| Review | Reviewer độc lập, ngày, kết luận, danh sách phát hiện và bằng chứng đóng từng mục |
| Quyết định | Người phụ trách bộ môn, chủ sản phẩm, ngày, cho giao/trả sửa/giữ lại, giới hạn được công bố |
