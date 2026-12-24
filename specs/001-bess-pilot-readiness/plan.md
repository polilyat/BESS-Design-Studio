# Kế hoạch kỹ thuật
1. Đọc biên bản RC2 và đối chiếu build đang phục vụ. Lập bảng claim → FR → người chịu trách nhiệm → bằng chứng hiện có → phần thiếu. Chọn việc đầu tiên có thể chạy thực tế; khi thiếu chứng thư/máy/OEM, vẫn làm các phần độc lập.
2. Dùng apps/desktop cho tương tác, packages/bess-core cho domain và storage, deploy cho cài đặt/khôi phục. Tái hiện lỗi qua entry point người dùng trước khi thay đổi. Tách sửa quy tắc và sửa cách trình bày; giữ hợp đồng cũ khi hỗ trợ mở hồ sơ cũ.
3. Đối chiếu API/MCP với revision và membership theo docs/C1_REVIEW_API_MCP.md. Kiểm cả LAN có hai máy, đường truyền gián đoạn sau khi ghi và tải lại để xác định kết quả. Dùng workspace QA riêng.
4. Chạy ba lớp nghiệm thu. Đóng băng commit/bộ cài/sidecar và hash, giao reviewer đọc diff, bằng chứng và kết quả. Nếu sửa, cập nhật hash và tái kiểm tập bị ảnh hưởng.
5. Bàn giao bảng đạt/chặn theo claim, lỗi tái hiện, cách rollback và việc cần người dùng quyết định. Estimate tách thời gian kỹ sư và thời gian chờ máy, chứng thư, tài liệu OEM. Cập nhật sau baseline.
**Ưu tiên thực hiện:** định danh build → hồi quy hai nhánh → cài/nâng cấp/khôi phục → LAN và OEM (có thể độc lập) → review. Bảo toàn phiên 43183 và bản pilot hiện hữu.

## Đối chiếu và ước lượng sau baseline RC2 · 29/11/2026

Bảy yêu cầu FR01–FR07 đều có task trong nhóm T001–T008. T004 bao gồm cả hai người ký của FR04 và xung đột ghi, tải lại, quyền thành viên của FR05. T005 ghi riêng việc kiểm hợp đồng dữ liệu của phần mềm và việc bộ môn đánh giá một bộ số đo thật. T007 quy chiếu đúng phiên bản thiết kế và CAD khi khôi phục. Hợp đồng hiện hành mô tả các bất biến theo đối tượng, chưa định nghĩa tên trường/thang dung sai dùng chung cho mọi thiết bị. Người phụ trách bộ môn chọn dung sai theo phép đo và chốt trước khi xem kết quả.

| Phần việc còn lại ở mốc RC2 | Người phụ trách | Ước tính giờ công | Điều kiện bắt đầu |
| --- | --- | ---: | --- |
| Sửa kết nối MCP tới workspace, tính hiệu lực của kết quả khi đổi biên đo và khai báo cơ sở OEM. Kiểm biệt lập, xây lại ứng viên và hồi quy hai dự án. | Dev, QA desktop và tích hợp | 9–16 | Có thể làm trên máy phát triển. Khoảng ước tính bao gồm một vòng sửa và xem lại. |
| Kiểm bản ký, cài mới, nâng từ bản hỗ trợ và quay lại từ snapshot | Phụ trách phát hành, QA Windows | 4–8 | Đã có Windows sạch cô lập và dịch vụ ký được chủ sở hữu cho phép dùng. |
| Cùng thao tác qua LAN trên hai máy, thử mất phản hồi và đối chiếu hồ sơ ký | QA tích hợp, hai tài khoản dự án | 3–5 | Hai máy được phép và một Studio server chung có cấu hình mạng phù hợp. |
| Đối chiếu một họ thiết bị với dữ liệu chuẩn | Phụ trách nhiệt/điện và người kiểm độc lập | 6–12 | Có quyền sử dụng số đo, định danh thiết bị, điều kiện thử và biên bản chốt dung sai trước khi so. |
| Tổng hợp kết quả máy sạch, LAN, OEM và chốt quyết định trong phạm vi pilot | Phụ trách phát hành và chủ trì kỹ thuật | 2–4 | Đã có kết quả của đúng bộ cài và nguồn dữ liệu. |

Ước tính là giờ công cho một vòng đạt. Các nhóm có thể làm song song. Thời gian lịch chờ cấp chứng thư, máy hoặc hồ sơ OEM chưa xác định. Dữ liệu mẫu R3, N48 và vai ký của profile cục bộ chỉ dùng nghiệm thu hành vi phần mềm. [Nguồn baseline native](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/RC2-Native-61ce2099/README.md) · [Đối chiếu phục hồi và phiên đang chạy](file:///D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-0.9.8/SpecKit-001/frozen-replay.json)
