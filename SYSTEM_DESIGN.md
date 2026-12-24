# BESS Design Studio: thiết kế hệ thống và lộ trình nghiên cứu

Ngày biên soạn: 13/11/2026. Cơ sở: bộ trình bày BESS Design Studio EN/VI 15 slide, phiên bản có lời thuyết trình; nội dung và ghi chú kỹ thuật của các slide 1–15.

## 1. Mục tiêu và phạm vi

BESS Design Studio là môi trường thiết kế BESS có agent hỗ trợ tạo và sửa phương án, nhưng quyền quyết định tính hợp lệ của dữ liệu, kết luận kỹ thuật và phát hành hồ sơ nằm ngoài agent. Đóng góp nghiên cứu là lớp kiểm soát riêng cho BESS: liên kết thay đổi thiết kế với đầu vào điện–nhiệt, theo dõi bằng chứng bị ảnh hưởng và thực hiện phép kiểm tra độc lập.

Điểm xuất phát của nghiên cứu là mô hình sơ bộ container 40HC: năm giá pin, mỗi giá bảy pack, khoang phụ trợ riêng, PCS bên ngoài, bố trí CAD và tính nhiệt tham số tập trung. Đây là cấu hình hình học của concept, không tự xác định công suất, dung lượng, cấu hình nối tiếp/song song, định mức bảo vệ hay thông số làm mát. Các số liệu đó phải lấy từ danh tính linh kiện và dữ liệu kỹ thuật được kiểm tra.

Phạm vi ban đầu:
- Một dòng pack pin có dữ liệu xác định và một tập thay đổi bố trí được hỗ trợ.
- CAD có cấu trúc đối tượng. PyBaMM là backend pin ban đầu. Simscape Battery và Simulink là hướng tích hợp tiếp theo.
- CFD nội bộ ngoại tuyến cho một số trường hợp chọn lọc.
- Sơ đồ điện và hệ thống, bản vẽ chi tiết, bản đồ bảo trì, kế hoạch lắp đặt và hồ sơ PCCC cùng liên kết với revision thiết kế.
- Kiểm tra gia tăng khi chỉnh sửa, lưu nguồn gốc yêu cầu và bằng chứng, kỹ sư rà soát trước khi phát hành hồ sơ.

Chưa đưa vào phạm vi chứng minh ban đầu: thiết kế tự trị mọi loại BESS, chứng nhận an toàn/PCCC, điều khiển một BESS thực đang vận hành, hoặc đồng mô phỏng CFD trực tuyến toàn hệ thống. Unreal, Unity hay Omniverse có thể phục vụ giao diện 3D; kết quả hiển thị hoặc va chạm hình học không thay thế phép tính kỹ thuật.

### 1.1. Trợ lý thiết kế dùng chung CAD, điện và nhiệt

**Yêu cầu sản phẩm · 29/11/2026.** Kỹ sư có thể bắt đầu bằng một mục đích diễn đạt tự nhiên, chẳng hạn “dời rack này để dễ rút pack, xem cáp và nhiệt có còn ổn không”. Chat nằm cạnh viewer. Khi được giao việc, trợ lý đọc dự án, phương án, phiên bản, đối tượng đang chọn, ca tải và bằng chứng liên quan. Khi người dùng nói “rack này”, Chat hiển thị mã rack mà nó đã hiểu và cho phép bấm để định vị hoặc đổi lựa chọn. Kỹ sư có thể bắt đầu từ Chat, bản vẽ CAD, sơ đồ một sợi hoặc kết quả nhiệt rồi tiếp tục cùng công việc.

| Tình huống | Hành vi bắt buộc của trợ lý |
|---|---|
| Mục tiêu và đối tượng đã rõ | Tự tra kho thiết bị, đọc nguồn, đo hình học, định vị trên viewer, so phương án hoặc chạy phép kiểm đã được yêu cầu trong phạm vi quyền. Dẫn kết quả về đúng đối tượng, phiên bản, đơn vị và điều kiện tính. Tận dụng thông tin người dùng đã cung cấp. |
| Có nhiều cách hiểu dẫn đến thiết kế khác nhau | Hỏi ngắn đúng quyết định đang thiếu. Nêu các lựa chọn có ý nghĩa và hệ quả của chúng, cho phép trả lời tự do, chỉ trực tiếp trên CAD hoặc chọn “chưa biết”. Có thể dựng các phương án xem trước để người dùng so sánh. |
| Thiếu dữ liệu kỹ thuật | Chỉ ra đã tra nguồn nào, cần thông số hoặc tài liệu nào và kết luận nào đang phải chờ. Người dùng có thể chỉ nguồn, gửi dữ liệu hoặc cho phép dùng giả định cho một kịch bản. Lưu riêng giả định và kết quả của kịch bản. Tiếp tục những phép kiểm độc lập có đủ đầu vào. |
| Sắp áp dụng thay đổi | Trình bày bản xem trước trên viewer và bảng trước/sau, liệt kê các đối tượng, phép kiểm và hồ sơ bị ảnh hưởng. Cho phép áp dụng, sửa đề xuất hoặc hủy. Xác nhận gắn với nội dung đề xuất và phiên bản nền cụ thể. Nếu người khác đã sửa phần liên quan, hiển thị chênh lệch và lấy lại xác nhận trên bản mới. |
| Người dùng xác nhận hoặc sửa ý | Lưu câu trả lời, người trả lời, đối tượng, phạm vi và phiên bản cùng quyết định. Backend kiểm quyền và thực thi thao tác qua cùng lệnh nghiệp vụ như UI. Câu trả lời xác nhận ý định thiết kế; phiếu duyệt kỹ thuật vẫn cần người có thẩm quyền ký trên đúng gói bằng chứng. |

**Hội thoại minh họa.** Khi kỹ sư chọn R03 rồi bảo “dời rack sang bên cho dễ bảo trì”, trợ lý dựng hai vị trí khả thi và hỏi “Anh muốn giữ nguyên khay cáp hiện tại hay cho phép đổi tuyến để tăng khoảng rút pack? Tôi có thể đặt hai phương án cạnh nhau để anh xem.” Kỹ sư đáp “Giữ khay, thử phương án bên phải”. Trợ lý mở mặt cắt, thể hiện hành trình rút pack, đo lại tuyến và yêu cầu bộ kiểm điện đánh giá các kết nối chịu ảnh hưởng. Nếu vị trí mới có thể cản đường làm mát mà chưa có dữ liệu lưu lượng, Chat hỏi nguồn cho ca nhiệt và vẫn trả kết quả hình học, điện đã có căn cứ. Kỹ sư có thể xem, điều chỉnh hoặc áp dụng đề xuất ngay cạnh viewer.

**Nghiệm thu trên ít nhất hai dự án có cấu hình khác nhau.** Từ một yêu cầu rõ, agent phải tìm đúng đối tượng và thực hiện phép kiểm mà không hỏi lại dữ kiện đã có. Với yêu cầu mơ hồ, đổi câu trả lời phải đổi đúng phương án xem trước. Chọn “chưa biết” phải giữ việc thiếu dữ liệu và người phụ trách. Hủy phải giữ nguyên bản đã lưu. Áp dụng rồi mở lại phải khôi phục đúng thiết kế và quyết định liên quan. Khi thiếu căn cứ nhiệt, Chat, bảng kết quả và báo cáo cùng hiển thị *Chưa đủ cơ sở* cho ca đó. Kiểm lại các tình huống này bằng thao tác thực trên bản build.

### 1.2. Chuẩn kỹ thuật áp dụng cho mọi dự án

**Quyết định sản phẩm · 29/11/2026.** Mỗi dự án có một hồ sơ cơ sở thiết kế khóa phiên bản. Hồ sơ ghi địa điểm, loại hệ thống, chế độ vận hành, điểm đấu nối/đo đếm, yêu cầu chủ đầu tư, giới hạn của đúng cấu hình thiết bị và danh mục tiêu chuẩn áp dụng. Dùng IEC 62933-3-1:2025 làm nguồn tham chiếu về quy hoạch và đánh giá hiệu năng hệ lưu trữ nối lưới. Với hệ điện hóa nối lưới, dùng IEC 62933-5-2:2025 để xác định các yêu cầu an toàn hệ thống cần xem xét. Bộ môn xác nhận phạm vi, ấn bản và điều khoản áp dụng cùng quy định địa phương. Mỗi ngưỡng dùng để duyệt phải có nguồn, đơn vị, điều kiện đo và người chấp thuận. Trang giới thiệu của tiêu chuẩn chỉ dùng để xác định phạm vi. [IEC 62933-3-1](https://webstore.iec.ch/en/publication/75427) · [IEC 62933-5-2](https://webstore.iec.ch/en/publication/68297)

| Bộ môn | Hợp đồng đầu vào và đầu ra | Điều kiện nghiệm thu |
|---|---|---|
| CAD | Mỗi cụm, thiết bị, cổng và tuyến có ID ổn định. Ghi đơn vị nguồn, mốc tọa độ, chiều trục, phép biến đổi, dung sai và phiên bản CAD. STEP dùng cho trao đổi hình học, DXF cho bản vẽ có đơn vị và PDF cho hồ sơ đọc. | Mở lại bản xuất, đối chiếu một kích thước có mốc, một cổng và mã phiên bản. Kiểm hành trình tháo lắp trên hình học có mức chi tiết phù hợp. Đổi bố cục ký hiệu trên sơ đồ chỉ làm thay đổi tờ vẽ. |
| Điện | Ghi topology, cổng/cực tính, dây đi và về, phương thức lắp, ca tải, điểm đo, chiều công suất và kỳ tích phân. Trả riêng kết quả ERC, sụt áp, tổn hao, khả năng tải dòng và các kiểm tra bảo vệ áp dụng. | Đối chiếu với ca giải tích độc lập và thử cả đầu nối hở, sai đơn vị, thiếu điều kiện lắp. ERC đạt chỉ đóng các yêu cầu về kết nối đã được kiểm. |
| Nhiệt | Ghi điều kiện đầu/biên, tải theo thời gian, nguồn nhiệt, mô hình và miền hiệu lực. Tmax kèm đối tượng và thời điểm. ΔT trong nhóm lấy hai cực trị cùng thời điểm, ghi cả hai đối tượng. | Kiểm ánh xạ đối tượng, cân bằng năng lượng, độ nhạy số theo mô hình và dữ liệu đối chiếu độc lập phù hợp với kết luận. Dữ liệu thử giao diện, kết quả mô phỏng và số đo thực địa mang nhãn nguồn riêng. |
| Liên bộ môn | Một kết quả lưu dự án, đối tượng, revision thiết kế/CAD, kịch bản, nguồn đầu vào, phiên bản bộ tính và quy tắc, giá trị, đơn vị, giới hạn và bằng chứng. Dùng hệ SI, giữ đơn vị nguồn và quy đổi tường minh ở giao diện nhập/xuất. | UI, API và hồ sơ xuất truy xuất cùng bản ghi. Xét ngưỡng trước khi làm tròn hiển thị. Đổi đầu vào đánh dấu các kết quả phụ thuộc. Kết luận từng yêu cầu dùng Đạt, Không đạt hoặc Chưa đủ cơ sở. |

Phụ trách bộ môn duyệt dữ liệu và dung sai trong phạm vi được giao. Agent được tra nguồn, hỏi người dùng và dẫn tới đối tượng cần sửa theo mục 1.1. Một xác nhận hội thoại về giả định chỉ áp dụng cho kịch bản đã ghi. Gói trình kỹ sư trưởng giữ nguyên phiên bản tiêu chí, các bằng chứng và quyết định bộ môn để có thể mở lại sau khi dự án thay đổi. [BIPM, hệ SI](https://www.bipm.org/en/publications/si-brochure) · [Hồ sơ bản vẽ và kiểm tra kỹ thuật](docs/ENGINEERING_WORKSPACE.md)

### 1.3. Hạ tầng coding, tích hợp và phát hành

| Phần | Quyết định triển khai và quy tắc bắt buộc |
|---|---|
| Desktop | Windows x64, React + TypeScript + Vite, Tauri/Rust làm cầu nối native, Dockview ghép workspace, Three.js cho viewer và React Flow cho sơ đồ. Đăng ký panel trong `apps/desktop/src/app`. Mỗi feature xuất public entry point, sở hữu hành vi và kiểm thử của mình. UI dùng chung và kiểu IPC ở `shared`. Chat, CAD, sơ đồ và Bảng cáp chia sẻ lựa chọn theo ID/phiên bản. |
| Lõi và tích hợp | Python `bess_core` sở hữu quy tắc và kết luận kỹ thuật. Giữ entry point sidecar. Adapter lưu trữ ở `storage`, solver ở `integrations`, API và điều phối ở `server`. Dùng OCCT qua adapter cho hình học và PyBaMM cho ca pin đã đăng ký. Backend khác phải khai báo dữ liệu vào/ra, đơn vị, phiên bản, miền sử dụng và ca đối chiếu trước khi dùng cho hồ sơ. |
| Giao tiếp và dữ liệu | Một kho có thẩm quyền trên từng dự án: SQLite cho standalone, PostgreSQL cho dự án chia sẻ. IPC, Studio API và MCP đi qua cùng lệnh nghiệp vụ, schema có phiên bản và kiểm quyền theo dự án. Lệnh ghi kiểm revision nền và phiên bản CAD khi liên quan. Trả xung đột kèm revision hiện tại để người dùng xem lại. Worker chỉ chạy fixture đã đăng ký, ghi kết quả vào đúng revision gửi đi dù thiết kế mới đã được lưu. Token ChatGPT ở trong hồ sơ Windows của người gửi. |
| Môi trường dev | Mỗi coding agent dùng worktree sạch riêng. Cài frontend bằng `npm ci`, Python bằng uv với `uv.lock`, Rust dùng `Cargo.lock` và build khóa phiên bản. Chạy stack chia sẻ bằng Compose. Dữ liệu test có định danh riêng. Dừng lượt cũ trước khi chạy bản thay thế, sau khi xác minh lượt mới chỉ dọn tài nguyên tạm thuộc lượt cũ. Bảo toàn dữ liệu nguồn, cơ sở dữ liệu dự án và lịch sử duyệt. |
| Tích hợp liên tục | Trên pull request, chạy kiểm tra biên module, TypeScript/build và pytest với PostgreSQL theo workflow hiện có. Tiêu chí bổ sung cho thay đổi lõi gồm kiểm schema/đơn vị, ca tính độc lập, lưu rồi mở lại, xung đột revision và kết quả worker về muộn. Khi thay đổi kho dữ liệu phải kiểm cả migration từ phiên bản đang hỗ trợ và khôi phục từ bản sao. [Workflow CI hiện có](.github/workflows/studio-ci.yml) |
| Nghiệm thu bản phát hành | Build bộ cài Windows, ghi phiên bản app/core/solver, mã nguồn và mã băm bộ cài. Trên bản đóng gói, tạo hai dự án từ trống với cấu hình khác nhau, thao tác CAD–điện–nhiệt qua UI thật, thử hủy/hoàn tác, lưu và mở lại, kiểm cả nhánh duyệt và trả. Đối chiếu đối tượng, số liệu, đơn vị và revision với API và tệp xuất. Kiểm cài mới, nâng cấp, sao lưu/khôi phục. Trước khi phân phối ra ngoài, kiểm chữ ký bộ cài, quyền truy cập dự án, bảo vệ bí mật và phương án quay lại phiên bản tương thích dữ liệu. [Quy trình build Windows](docs/STUDIO_WINDOWS_BUILD.md) · [Dịch vụ và khôi phục](docs/STUDIO_SERVICES.md) |

Phiếu nghiệm thu phân biệt kết quả của CI, kết quả thao tác trên bản cài và bằng chứng kiểm chứng mô hình vật lý. Mỗi mục ghi bản build, môi trường, dữ liệu, kết quả mong đợi/thực tế và người kiểm. Các tiêu chí trong mục này là điều kiện giao sản phẩm; trạng thái đạt được ghi khi có lượt kiểm tương ứng.

### 1.4. Khả năng được phép công bố theo bản phát hành

Mỗi bản ứng viên đi qua [quy trình nghiệm thu đầu–cuối, biệt lập, toàn cục và review độc lập](docs/QUY_TRINH_NGHIEM_THU.md) trước khi chốt các khả năng được công bố.

**Sổ công bố · 29/11/2026.** Manifest desktop và cấu hình Tauri cùng ghi phiên bản **0.9.7**. Khi xét phát hành, khóa thêm commit, SHA-256 bộ cài và phiên bản engine. Bảng dưới ghi các khả năng đề nghị đánh giá cho phiên bản này. Trạng thái ban đầu của cả bảy dòng là **chờ duyệt công bố**. Bằng chứng lịch sử trong bảng được giới hạn đúng phiên bản và môi trường đã thử. [Manifest desktop](apps/desktop/package.json) · [Cấu hình Tauri](apps/desktop/src-tauri/tauri.conf.json) · [Biên bản 0.8.0 và mã băm bộ cài đã thử](docs/STUDIO_08_ACCEPTANCE.md)

| Mã và câu công bố đề nghị | Phạm vi và bằng chứng đang có | Bằng chứng cần gắn cho đúng build trước khi duyệt | Người chịu trách nhiệm |
|---|---|---|---|
| CAD-01 · Kỹ sư tạo dự án từ trống, chỉnh tuyến và mở lại đúng thiết kế | Windows x64. Biên bản 0.8.0 ghi nhận sửa một tuyến trên fixture 40HC. [Kịch bản workspace nhiều dự án](docs/DESIGN_WORKSPACE.md#nghiệm-thu) | Hai dự án độc lập có cấu hình khác nhau. Ghi thao tác tạo/sửa/hủy/lưu, mở lại, đối chiếu ID, kích thước và revision trên bản xuất. | Chủ trì CAD và QA desktop |
| EL-01 · Kiểm kết nối, tính sụt áp và tổn hao trong miền công bố | Đối chứng một dây ở mục 7. Kết luận khả năng tải dòng và bảo vệ có đầu vào riêng. | Ca đã biết đáp số với dung sai định trước, một lỗi đầu nối, một ca thiếu dữ liệu. Đối chiếu UI, backend và báo cáo trên từng ca. | Phụ trách điện |
| TH-01 · Hiển thị và truy nguyên Tmax, ΔT theo đối tượng và thời điểm | Mô hình có ánh xạ đối tượng. Biên bản 0.8.0 ghi nhận kiểm số trên hai fixture. | Với khả năng hiển thị, đối chiếu cell/thời điểm và đơn vị với dữ liệu nguồn. Muốn công bố độ chính xác dự báo, mở dòng công bố riêng cho từng họ thiết bị với miền tải, điều kiện biên, sai số cho phép và số đo độc lập. | Phụ trách nhiệt |
| AI-01 · Trợ lý tra nguồn, hỏi rõ ý định và đề xuất sửa theo ngữ cảnh | Phạm vi gồm dữ liệu dự án và công cụ được cấp. 0.8.0 ghi nhận hội thoại với tài khoản đã liên kết. | Thử trên tài khoản mới các nhánh hỏi, xác nhận, hủy và đổi revision. Kiểm luồng dữ liệu đi ra ngoài, phương án khi ngắt kết nối và quyền sử dụng dịch vụ trong mô hình phân phối chọn cho khách. | Chủ trì agent và phụ trách dữ liệu |
| REV-01 · Nhóm kỹ thuật cùng thẩm tra và ký đúng gói hồ sơ | 0.8.0 đã thử hai hồ sơ Windows trên cùng máy. | Dùng hai máy với vai trò khác nhau, sửa đồng thời, trả hồ sơ rồi duyệt lại. Đối chiếu quyền, mã gói ký và bản xuất sau khi mở lại. | Chủ trì kỹ thuật và QA tích hợp |
| OPS-01 · Khách cài, nâng cấp và phục hồi được dự án | Có quy trình Windows và biên bản phục hồi kho tạm ở 0.8.0. [Hướng dẫn kiểm chữ ký bộ cài](docs/STUDIO_REMOTE_WINDOWS.md) | Bộ cài có chữ ký, cài sạch, nâng từ bản hỗ trợ và diễn tập phục hồi trên bản ứng viên. So mã băm hồ sơ, lịch sử duyệt và quyền sau phục hồi. | Phụ trách phát hành và vận hành |
| SUP-01 · Khách được hỗ trợ khi phát hiện kết quả sai | Phạm vi cam kết ghi theo phiên bản, loại triển khai, kênh liên hệ và thời gian hỗ trợ. | Có người trực được chỉ định. Diễn tập từ lỗi solver đến danh sách dự án/gói ký bị ảnh hưởng, thông báo mẫu, cách khôi phục và bằng chứng sau sửa. Đối chiếu quyền phân phối thư viện, bộ số liệu và tài liệu OEM đưa vào bộ cài. | Chủ sản phẩm và phụ trách hỗ trợ |

**Cách chuyển trạng thái.** Ở mốc *ứng viên*, QA ghi kết quả thực tế, cấu hình, phiên bản dữ liệu, liên kết biên bản và mã băm bộ cài cho từng dòng. Ở mốc *pilot*, chủ sản phẩm duyệt phạm vi cho nhóm khách xác định, ghi ai nhận hỗ trợ và các giới hạn khách phải biết. Ở mốc *thương mại*, người chịu trách nhiệm từng dòng xác nhận bằng chứng, sau đó chủ sản phẩm duyệt nguyên văn câu được dùng và phạm vi được bán. Ghi họ tên người duyệt, ngày, build và liên kết bằng chứng ngay trên dòng phiên bản đó. Câu còn thiếu căn cứ tiếp tục ở trạng thái chờ hoặc được thu hẹp phạm vi rồi duyệt lại.

**Khi phát hành bản kế tiếp**, tạo bản ghi mới cho các dòng liên quan và giữ lịch sử phê duyệt. Thay engine, mô hình, bộ dữ liệu, cách quy đổi hay phạm vi hỗ trợ phải đánh giá lại các công bố chịu ảnh hưởng. Nếu phát hiện sai số trên bản đã bán, phụ trách bộ môn truy các gói hồ sơ liên quan, chủ sản phẩm tạm thu hồi câu công bố và phụ trách hỗ trợ liên hệ khách theo phạm vi ảnh hưởng.

## 2. Trạng thái thực hiện và cách đọc gói tài nguyên

Bộ slide mô tả cả concept hiện có lẫn phương pháp nghiên cứu đề xuất. Không dùng hình minh họa hoặc công thức trên slide làm bằng chứng rằng một solver đã chạy. Danh mục tài nguyên và nhật ký xây dựng đi kèm gói ZIP mới là nơi xác định file nào thực sự tồn tại, phiên bản nào đã được kiểm và bước nào tái lập được.

| Thành phần | Trạng thái theo bộ trình bày |
|---|---|
| Concept CAD 40HC và tính nhiệt tập trung | Điểm xuất phát được trình bày; đối chiếu file nguồn trong manifest |
| Ca cáp DC với giá trị tham chiếu | Bộ dữ liệu phân tích tổng hợp, không phải số đo C1 |
| Lớp hợp đồng kỹ thuật, quản lý bằng chứng | Kiến trúc/phương pháp đề xuất |
| Ghép Simscape–CFD ngoại tuyến | Hướng triển khai; cần tham số, kiểm tra giao diện và xác nhận |
| Thử nghiệm agent có/không lớp kiểm soát | Thiết kế đánh giá, chưa phải kết quả thực nghiệm |
| Xác nhận bằng số đo độc lập, phê duyệt kỹ sư | Các mốc bằng chứng cần đạt |

Tài liệu này ghi lại cơ sở lựa chọn, giả định và logic kiểm chứng có thể kiểm tra được; không thay thế nhật ký chạy công cụ hoặc hồ sơ thiết kế chi tiết.

## 3. Câu hỏi nghiên cứu

**RQ1: Lớp kiểm soát có phát hiện ánh xạ sai, vi phạm yêu cầu và bằng chứng không còn phù hợp không?**

Các bộ kiểm tra nhận cùng một tập phương án cố định gồm ca hợp lệ, có lỗi và ngoài phạm vi. Đánh giá ở cấp từng trường ánh xạ và từng yêu cầu: sai số ánh xạ, tỷ lệ bỏ sót vi phạm, chặn nhầm và chuyển đúng trường hợp cần rà soát.

**RQ2: Lớp kiểm soát có cải thiện khả năng hoàn thành nhiệm vụ thiết kế theo đánh giá độc lập không?**

So sánh ba nhánh: quy trình lập trình sẵn; agent tham chiếu dựa trên COSMO; cùng agent đó có thêm lớp kiểm soát. Hai nhánh agent giữ nguyên mô hình, cấu hình, công cụ và ngân sách tài nguyên tương ứng. Cặp có/không lớp kiểm soát đo tác động bổ sung của lớp này; so với script chỉ cho phép kết luận ở cấp hệ thống.

Không thêm câu hỏi nghiên cứu về hiệu suất tính toán. Thời gian, tài nguyên và số lần thử vẫn được ghi để bảo đảm điều kiện đánh giá minh bạch.

## 4. COSMO-inspired baseline

COSMO-Agent được dùng làm nguồn tham khảo cho tác tử thiết kế CAD–CAE tham số. Baseline chuyển dụng phải giữ các phép kiểm tra công cụ và ràng buộc vốn có, không tạo một đối thủ cố tình yếu bằng cách tháo bỏ chúng. Khi chưa xác minh khả năng sử dụng mã, trọng số và thiết lập huấn luyện gốc, gọi rõ là **COSMO-inspired**, không tuyên bố tái lập chính sách nguyên bản.

Agent chỉ đề xuất thay đổi trong một action schema được cấp phép. Agent không được sửa yêu cầu, dung sai chấm điểm, bộ kiểm tra độc lập, registry hợp đồng hoặc trạng thái hiệu lực của bằng chứng. Khi một lỗi sửa được xuất hiện, agent nhận chẩn đoán và đề xuất lần sửa tiếp theo. Trường hợp thiếu dữ liệu hoặc tác động chưa được mô hình hóa phải được chuyển rà soát thay vì tự suy diễn.

## 5. Kiến trúc sản phẩm

```text
Yêu cầu + thư viện linh kiện + cấu hình cơ sở được kiểm soát
                         |
                  Agent đề xuất thay đổi
                         |
        Kiểm tra trước: quyền, schema, dữ liệu, phạm vi
                         |
        Phiên bản thiết kế ứng viên trong môi trường cô lập
                         |
          CAD -> bộ chuyển đổi điện/nhiệt -> solver
                         |
       Kiểm tra sau độc lập + đồ thị phụ thuộc bằng chứng
                  /             |              \
          Lỗi sửa được     Thiếu cơ sở      Đủ bằng chứng
              |                |                 |
          Trả agent         Rà soát         Kỹ sư phê duyệt
                                                 |
                                           Phát hành hồ sơ
```

Các dịch vụ đề xuất:
1. **Design registry:** ID linh kiện, phiên bản hình học, danh tính vật liệu, topology và tham số có đơn vị.
2. **Requirements/contract registry:** yêu cầu bắt buộc, điều kiện áp dụng, nguồn, người duyệt và phiên bản; không cho agent ghi trực tiếp.
3. **Action gateway:** kiểm quyền, schema, tập thao tác cho phép và điều kiện trước; thực thi giao dịch có thể hoàn tác.
4. **Adapters:** chuyển dữ liệu CAD sang đầu vào solver với truy xuất từng trường và kiểm đơn vị.
5. **Simulation workers:** công việc cô lập, cấu hình và phiên bản công cụ cố định, giới hạn thời gian/tài nguyên, log đầy đủ.
6. **Independent validators:** tham chiếu giải tích hoặc triển khai độc lập; tránh dùng cùng hàm lỗi cho cả ánh xạ và kiểm tra.
7. **Evidence store:** dữ liệu đầu vào/đầu ra, mã băm, phiên bản adapter/model, điều kiện chạy, phạm vi và quan hệ phụ thuộc.
8. **Review/release service:** hiển thị kết luận từng yêu cầu, yêu cầu phê duyệt có danh tính, phát hành phiên bản bất biến.

Đây là phân rã triển khai được đề xuất, không phải danh sách dịch vụ đã vận hành. Giai đoạn nguyên mẫu có thể chạy trong một ứng dụng với các ranh giới quyền và dữ liệu tách biệt trước khi phân tách thành dịch vụ.

Python core sở hữu dữ liệu thiết kế, hợp đồng kỹ thuật và kết luận. LangGraph điều phối agent. Tauri và React hiển thị 3D, sơ đồ, hồ sơ và bảng Vấn đề. Cùng một ID linh kiện liên kết các hình biểu diễn, kiểm tra, thao tác bảo trì và công việc lắp đặt. [Thiết kế hồ sơ và kiểm tra kỹ thuật](docs/ENGINEERING_WORKSPACE.md)

## 6. Hợp đồng kỹ thuật và logic quyết định

Một hợp đồng cần có: đối tượng và revision; điều kiện trước; phép ánh xạ; điều kiện sau; miền tham số; sai số/dung sai; mô hình bị ảnh hưởng; bằng chứng bắt buộc; hành động khi thất bại. Thay đổi rack phải làm mất hiệu lực đúng các kết quả phụ thuộc như tuyến cáp hoặc đường làm mát, không xóa mọi kết quả một cách mù quáng.

Tách bốn trạng thái:
- **Thực thi:** hoàn thành / lỗi / chưa chạy.
- **Bằng chứng:** đủ điều kiện / không phù hợp / còn thiếu.
- **Kết luận từng yêu cầu:** ĐẠT / KHÔNG ĐẠT / CHƯA ĐỦ CƠ SỞ.
- **Phát hành:** chỉ sau khi mọi kiểm tra bắt buộc đạt và kỹ sư phê duyệt.

Với bằng chứng j:

`eligible(j) = scope_applicable ∧ provenance_current ∧ numerical_checks_pass`

Với yêu cầu i, chỉ dùng bằng chứng đủ điều kiện và bao phủ đủ yêu cầu để kết luận. Tổng hợp: nếu có vi phạm được xác nhận thì KHÔNG ĐẠT; nếu không có vi phạm được xác nhận nhưng thiếu bằng chứng bắt buộc thì CHƯA ĐỦ CƠ SỞ; chỉ khi mọi yêu cầu bắt buộc đạt mới là ĐẠT. Luôn lưu vector kết luận, không chỉ một cờ tổng hợp. Solver lỗi hoặc bằng chứng lỗi không tự chứng minh thiết kế vi phạm vật lý.

## 7. Ca kiểm thử cáp DC

Mô hình điện trở một dây dẫn:

`R(T) = ρref[1 + α(T − Tref)] L/A + ΣRc`

`Vdrop = I R` ; `Pcable = I² R`

Bộ dữ liệu tổng hợp trên slide giữ cố định: đồng `ρ20 = 1,724 × 10⁻⁸ Ω·m`, `A = 10 mm² = 10⁻⁵ m²`, `T = 20 °C`, `ΣRc = 0,20 mΩ`, `I = 20 A`.

| Phiên bản | L | R tham chiếu | Vdrop | Pcable |
|---|---:|---:|---:|---:|
| r0 | 2 m | 3,648 mΩ | 0,07296 V | 1,4592 W |
| r1 | 3 m | 5,372 mΩ | 0,10744 V | 2,1488 W |

Ca lỗi chủ động giữ R ánh xạ ở 3,648 mΩ khi L đã tăng lên 3 m. Phép tính tham chiếu độc lập phát hiện sai lệch và loại bằng chứng đó. Chưa có ngưỡng vật lý bị chứng minh vi phạm nên kết luận là CHƯA ĐỦ CƠ SỞ, không phải tự động KHÔNG ĐẠT. Sau sửa, chạy lại điện áp rơi, tổn hao và các mô hình nhiệt nhận nguồn nhiệt cáp. Mạch hoàn chỉnh phải bổ sung dây về và các nhánh khác; ca này không kiểm ampacity, bó cáp hay mọi tác động nhiệt.

## 8. PyBaMM, Simscape Battery và CFD nội bộ

PyBaMM là backend pin đầu tiên cho các ca phân tích điện–nhiệt. Phiên tương tác dùng mô hình pin tương đương và mạng nhiệt tập trung trong miền đã khai báo. Cả hai cần dữ liệu dòng theo thời gian, SOC ban đầu, nhiệt độ, đặc tính pin và tham số linh kiện có nguồn. Giao diện phân tích giữ nguyên ID đối tượng, đơn vị, điều kiện biên và provenance để bổ sung Simscape Battery + Simulink khi có backend được cấp phép và bộ ca đối chiếu.

CFD ngoại tuyến mô tả miền khí trong container, kênh chất làm mát kín, vật rắn và tiếp xúc nhiệt phù hợp với bài toán. Không dùng luồng khí bên ngoài vỏ làm hình thay thế cho trao đổi nhiệt bên trong pack/container.

| Trao đổi | Quy định |
|---|---|
| Đầu vào CFD | Q̇ [W], T biên [K], lưu lượng khối lượng [kg/s] hoặc áp suất [Pa] theo điều kiện biên thích hợp |
| Đầu ra rút gọn | Rth [K/W], h [W/(m²·K)], bản đồ Δp [Pa] |
| Metadata | ID miền/biên, chiều truyền, đơn vị, miền nội suy, revision, phiên bản solver/adapter |
| Điều kiện sử dụng | Chỉ trong miền đã kiểm tra; ngoài miền chuyển rà soát |

Không áp lưu lượng và áp suất một cách tùy ý lên cùng biên. Mỗi đường truyền nhiệt do đúng một mô hình đảm nhiệm để tránh tính trùng. Kiểm cân bằng năng lượng, hội tụ và độ nhạy lưới trước khi dùng kết quả rút gọn. Có thể lặp ngoại tuyến giữa trường hợp vận hành và CFD; đồng mô phỏng trực tuyến là bước phát triển sau.

## 9. Ranh giới năng lượng

M1 đo nhánh AC chính hai chiều qua PCS và phụ tải phụ ở phía sau M1. M2 chỉ đo phụ tải cấp bằng nguồn riêng ngoài M1. Hai nhóm tải không giao nhau.

`Eaux = ∫(Ppump + Pfan + Pchiller + PBMS + Pcontrols) dt`

Cần quy ước dấu, điểm đo và thời gian tích phân nhất quán. Khi so sánh chu trình sạc–nghỉ–xả, trạng thái đầu/cuối phải tương đương hoặc phải hạch toán thay đổi năng lượng lưu trữ. Tách tổn thất pin/cáp/PCS, điện làm mát, tải chờ và tự xả. Công suất nhiệt lấy ra không đồng nhất với điện cấp cho chiller. Tự xả theo nhiệt độ cần dữ liệu nhận dạng riêng; không đánh đồng tự xả, điện chờ và lão hóa theo thời gian.

## 10. Kiểm thử và bằng chứng

Ba lớp xác nhận cần tách riêng:
1. **Ánh xạ:** hình học biết trước, kiểm thử đơn vị, tham chiếu giải tích độc lập.
2. **Quy trình:** lỗi cài có chủ đích, thử quyền bảo vệ, vô hiệu hóa bằng chứng, khôi phục/hoàn tác và audit.
3. **Dự đoán vật lý:** số đo độc lập dành riêng cho kiểm thử, độ bất định cảm biến và dung sai theo điều kiện thử.

Trước khi chấm RQ1/RQ2, đóng băng tập ca, nhãn lỗi, ngưỡng, đơn vị chấm và phương án khả thi tham chiếu. Tách dữ liệu hiệu chỉnh, pilot và test; chia theo họ thiết kế/mẫu lỗi để giảm rò rỉ. Ghi mọi lần thử, can thiệp và kết quả. Có đối chứng không làm gì và từ chối mọi thay đổi để phát hiện việc “an toàn” chỉ bằng cách không giải quyết nhiệm vụ. Xác định số mẫu/lần lặp theo độ chính xác ước lượng và nguồn lực pilot, không tự chọn con số để làm đẹp kết quả.

## 11. Lộ trình và điều kiện chuyển giai đoạn

| Mốc | Công việc | Bằng chứng ra khỏi mốc |
|---|---|---|
| G0 | Chốt dòng pack, topology, miền vận hành, yêu cầu và nguồn dữ liệu | Cấu hình cơ sở có phiên bản và danh sách ca được hỗ trợ |
| G1 | Triển khai hợp đồng cáp, sơ đồ điện, bảng Vấn đề và quyền thao tác | Ánh xạ, tính liên kết giữa các view, kiểm tra gia tăng và thử quyền đạt |
| G2 | Dựng mô hình điện–nhiệt và ghép CFD ngoại tuyến với PyBaMM. Bổ sung bản vẽ chi tiết, bảo trì, lắp đặt và hồ sơ PCCC | Kiểm hội tụ, bảo toàn, miền áp dụng, va chạm trên tuyến thao tác và sự nhất quán của hồ sơ |
| G3 | Đánh giá bộ kiểm tra và nhiệm vụ agent | Kết quả RQ1/RQ2 trên tập ca đã đóng băng |
| G4 | Xác nhận dự đoán bằng dữ liệu đo độc lập | Sai số, độ bất định và giới hạn áp dụng được xác định |
| G5 | Rà soát hồ sơ bởi kỹ sư | Bằng chứng còn hiệu lực và phê duyệt cho đúng phạm vi |

G3 có thể đi trước G4 nhưng không được dùng kết quả phần mềm để tuyên bố độ chính xác vật lý. Mốc triển khai gần nhất là hợp đồng cáp và tập ca nhỏ cố định, trước thử nghiệm agent sửa thiết kế theo vòng lặp.

## 12. Tài liệu nền tảng được viện dẫn trong PPTX

- COSMO-Agent, preprint: https://arxiv.org/html/2605.20190v1
- AgentSpec, ICSE 2026: https://doi.org/10.1145/3744916.3764546
- AiiDA và provenance: https://doi.org/10.1038/s41597-020-00638-4
- Meyer, Design by Contract (1992): https://doi.org/10.1109/2.161279
- MathWorks, pack multi-module cooling plate: https://www.mathworks.com/help/simscape-battery/ug/build-pack-multi-module-cooling-plate.html
- ENERGETIC D2.1, mô hình đa vật lý gồm làm mát: https://energeticproject.eu/wp-content/uploads/2024/06/D2.1-Benchmark-of-multiphysics-models-of-battery-systems-including-cooling.pdf
- Schimpe et al. (2018), hạch toán năng lượng BESS: https://doi.org/10.1016/j.apenergy.2017.10.129
- Calearo et al. (2022): https://doi.org/10.1016/j.est.2022.105538
- Mohammadi et al. (2025), khảo sát đánh giá agent: https://doi.org/10.1145/3711896.3736570
- Zhu et al. (2025), xây dựng benchmark agent: https://proceedings.nips.cc/paper_files/paper/2025/file/f316275b44ee2de533102913828a8107-Paper-Datasets_and_Benchmarks_Track.pdf

Danh mục trên được kế thừa từ tài liệu thảo luận, không phải tuyên bố rằng gói ZIP đã sao chép toàn văn mọi nguồn. Khi triển khai, khóa phiên bản công cụ, kiểm tra giấy phép và bổ sung hồ sơ yêu cầu theo địa điểm lắp đặt, thiết bị thực và quy định áp dụng.
