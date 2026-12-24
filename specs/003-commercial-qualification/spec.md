# 003 · Nghiệm thu công trình mới và chốt phạm vi bản thương mại đầu tiên

**Chốt ngày 29/11/2026.** Bản ứng dụng 0.9.9 tại 5f777e1; checkpoint repo 18a6bbe. Trạng thái: đặc tả cho phiên kế tiếp. Mục tiêu là để một kỹ sư khác làm trên hồ sơ chưa dùng phát triển, biết phần nào có thể bàn giao cho khách và tái lập được quyết định. Kit 002 vẫn giữ đích toàn sản phẩm; 003 triển khai các khoảng trống bằng chứng theo edition.

## Mốc đã nhận

Luồng thiết kế cục bộ đã qua review độc lập. ERC → sửa tuyến CAD → nhiệt mẫu → hai cấp duyệt hoặc trả bước 7 → xuất và khôi phục đã có hồ sơ. Cuối ngày đã trực tiếp đối chiếu HTTP 200 và SHA-256 JavaScript đang phục vụ tại 43189 với served.json; JSON trích từ HTML của north/south khớp file JSON tương ứng. North R9/D4/CAD4 có hai quyết định, south R4/D2/CAD2 có một quyết định. 40/40 desktop ở build này; 361 đạt/45 bỏ qua của phần lõi kế thừa theo source-equivalence đã được reviewer đối chiếu. Portable 57/57 tệp khớp manifest theo reviewer. Đóng nghiệm thu phần mềm cục bộ trong phạm vi đã thử. Chưa chốt phát hành thương mại.

Hồ sơ gốc: D:/Codex-Resources/20-Research/PV-BESS/BESS-Design-Studio-Desktop/QA-commercial-workflow/5f777e131ae6ef82e40d4e32671dd66ffcd5335a/ (review/REVIEW.md, served.json, coverage-224.csv, electrical-ui/). Không ghi kết quả mới đè lên hồ sơ này.

## Backlog và điều kiện ký nhận

| ID | Người nhận việc, đầu vào và thao tác | Bằng chứng phải giao / ca bị chặn |
|---|---|---|
| Q01 Phạm vi | Product owner và kỹ sư trưởng duyệt 224 ID theo công việc, edition và mức ưu tiên. Bắt đầu từ 7 hành động đã chứng minh, 68 đích mở một phần, 149 chưa có đường mở trực tiếp. | Mỗi ID có hành động, đường vào, dữ liệu, lỗi mẫu, owner và ca QA hoặc lý do hoãn. Chốt mẫu số V1 trước khi báo % thương mại mới. |
| Q02 CAD | Kỹ sư độc lập nhận assembly OEM được phép sử dụng. Đặt dung sai trước, nhập, neo cổng, sửa tuyến, đo khoảng hở, xuất STEP/DXF/BOM, mở trong CAD ngoài rồi nhập lại phần tuyên bố hỗ trợ. | Đối chiếu từng ID, số lượng, tọa độ, đơn vị và sai số. Lưu bản gốc, bản giao lại và các bước phải sửa tay. Sai datum, mất cổng hoặc sai hình chiếu phải hiện lỗi. |
| Q03 Điện, nhiệt | Bộ môn chốt điều kiện và tham chiếu trước chạy. Một bài điện sự cố/phối hợp có đường cong và một bài truyền nhiệt có geometry, điều kiện biên, hai mức lưới, điểm đo và sai số OEM. | Giao input, solver/version/license, log, kết quả tham chiếu, sai số và phạm vi. Tái hiện sau đổi CAD; thử thiếu biên, stale, job hỏng. Không dùng ca Poiseuille hay nhiệt mock để đóng benchmark nhiệt BESS. |
| Q04 Twin, tri thức, Chat | Dùng một chuỗi đo có thời gian, một đoạn thiếu mẫu, hai edition tài liệu và hai vai có quyền khác nhau. Từ cell trong replay truy đến bằng chứng OEM rồi preview sửa CAD. | Cùng asset/frame/revision giữa viewer, Chat và báo cáo; chỉ đúng khoảng mất mẫu, mở đúng trang theo quyền. Đổi dự án/hủy/conflict không ghi nhầm; xác nhận chỉ tạo một revision. |
| Q05 Bản ship | Release engineer cài mới và nâng cấp trên Windows sạch bằng gói ký, thử hai tài khoản trên hai máy LAN, ngắt mạng lúc lưu, restore và rollback. | Ghi publisher/hash, build, ma trận quyền, revision, tệp trước/sau và thời gian phục hồi. Thu hồi quyền phải có hiệu lực ở API/MCP và export. |
| Q06 Chốt | Tích hợp hành động V1 còn thiếu, chạy 2 dự án từ trống trên cùng candidate; kiểm biệt lập → đầu-cuối → toàn cục → reviewer độc lập sau đóng băng. | Ma trận claim → build → bằng chứng, số lỗi theo mức độ, tài liệu dùng/vận hành, quyết định phát hành hoặc hoãn. Sai đơn vị, mất dữ liệu, lộ hồ sơ hoặc duyệt sai quyền chặn phát hành. |

## Ước lượng để lập lịch

Đóng chính thức 6/22 task Kit 002 (~27%). Đây là chỉ số checklist. Đánh giá tiến độ tới bản thương mại đầu tiên khoảng 40–50%, điểm giữa ~44%: trọng số khảo sát/CAD 20% × 80%; điện 15% × 50%; nhiệt và solver 20% × 25%; twin/tri thức/Chat 15% × 35%; duyệt/giao nhận 15% × 50%; vận hành/coverage/release 15% × 20%. Đây là điểm trưởng thành do người rà ước lượng; chứng cứ tập trung ở luồng cục bộ. 7/224 = 3,1% có bằng chứng cho đúng hành động danh mục. Không suy % chức năng từ số test.

Ước lượng mới cho V1 có giới hạn edition: Q01 2–4, Q02 3–5, Q03 5–10 cho hai benchmark đầu, Q04 10–20, Q05 2–4 cho lượt kiểm đầu, Q06 cùng lập trình phần thiếu/sửa lỗi/tái kiểm 35–65 ngày công. Tổng 57–108, làm tròn 60–110 ngày công; khoảng 12–22 tuần với một người kỹ thuật toàn thời gian, tuần 5 ngày, có bộ môn và QA hỗ trợ khi cần. Mốc gần nhất Q01–03: 10–19 ngày công khi đầu vào sẵn sàng. Thời gian chờ license, chứng thư, OEM, dữ liệu đo và máy thử tính riêng. Nếu yêu cầu đóng đủ cả 224 hành động hoặc tương đương CAD/solver đa dụng, cần định cỡ lại sau Q01; chưa có tổng lịch bảo vệ được cho phạm vi đó.

## Tiếp tục ở phiên sau

Làm Q01 trước và lấy hồ sơ Q02/Q03 song song. Duy trì 43183 và bản nghiệm thu 43189. Đo lại C/D trước build; cuối ngày D khoảng 4,36 GiB, dưới ngưỡng khởi chạy 4.500 MiB của script RC2. Khi cần build phải thu hồi tài nguyên QA đúng chủ sở hữu hoặc chọn môi trường đủ chỗ. Hôm nay dừng tại đặc tả này.

## Luồng nghiệm thu và tiêu chí thành công

| Luồng | Người dùng và tình huống nghiệm thu độc lập | Tiêu chí |
|---|---|---|
| US1 · P1 · Q01 | Chủ sản phẩm mở ma trận, truy từng thao tác về danh mục và bản QA, chuyển một ID sang hoãn và ghi căn cứ | SC-01. Tập ID khớp cả hai nguồn, không trùng, mọi ID có người phụ trách. Chỉ biên bản có phê duyệt mới cố định mẫu số |
| US2 · P1 · Q02 | Kỹ sư CAD mới nhận assembly OEM, sửa tuyến, mở bản xuất bằng CAD ngoài và nhập lại | SC-02. Mỗi ID, cổng, đơn vị và phép đo trong phạm vi có kết quả so với dung sai đã đăng ký. Ghi cả ca sai datum, mất cổng, sai hình chiếu |
| US3 · P1 · Q03 | Kỹ sư điện và nhiệt chạy từng ca trên dữ liệu cùng revision rồi đối chiếu độc lập | SC-03. Ghi sai số cho từng điểm điện, từng điểm đo nhiệt và hai mức lưới. Ca thiếu biên, sai đơn vị, cũ hoặc job hỏng phải chặn kết luận liên quan |
| US4 · P2 · Q04 | Kỹ sư chọn một đối tượng và thời điểm, tra mẫu đo, edition nguồn rồi xem trước, hủy hoặc xác nhận một sửa đổi | SC-04. Khi thiếu đối tượng hoặc khung giờ, viewer báo đúng lựa chọn thiếu và Chat không nhận số của lựa chọn khác. Mẫu có mặt giữ chất lượng, đơn vị, timestamp và revision. Đổi dự án, sửa đồng thời và xác nhận lặp được kiểm riêng |
| US5 · P2 · Q05 | Quản trị viên triển khai bản ký lên hai máy Windows. Hai tài khoản thử mất mạng, thu hồi quyền, backup và rollback | SC-05. Mỗi hành động có kết quả từ GUI/API/MCP và bản xuất theo quyền. So hash, lịch sử quyết định và revision trước/sau phục hồi |
| US6 · P3 · Q06 | QA chạy hai dự án mới trên cùng ứng viên, rồi reviewer tái lập claim theo bằng chứng | SC-06. Mỗi claim có build, đầu vào, log và giới hạn. Có quyết định riêng cho lỗi sai đơn vị, mất dữ liệu, lộ hồ sơ hoặc sai quyền. Reviewer ký đúng mã ứng viên |

Phạm vi kỹ thuật để tiếp tục là bản V1 triển khai nội bộ trong kế hoạch Q01. Quyết định về edition và 105 ID vẫn chờ chủ sản phẩm, kỹ sư trưởng và người phụ trách phát hành. Các sửa lỗi trong luồng dùng chung có thể được kiểm trên Linux trước khi ký phạm vi và chạy bản Windows.

## Áp dụng trên nhánh tái dựng

Mốc và đường dẫn Windows ở trên ghi nhận lần nghiệm thu trước. Dùng [kế hoạch](plan.md), [ma trận 224 ID](q01-screen-matrix.csv) và [biên nhận](verification.md) cho lần chạy hiện tại. Tám điều kiện ký còn mở nằm trong [tasks.md](tasks.md).
