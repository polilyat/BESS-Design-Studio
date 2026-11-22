# MATLAB và Simscape trong BESS Design Studio

## Bản lắp Topwell 4S2P

Gửi trong Chat khi Studio Windows và `openfoam-worker` đang chạy:

> Dựng module Topwell IFR21700 TWE0501 4S2P có khay, busbar và cách điện. Sau đó chạy Simscape ở SOC ban đầu 70%, xả 4 A trong 120 s ở 25 °C, rồi chạy làm mát bằng gió ở 0,1 m/s, 25 °C.

Studio dựng khối CAD, kiểm hình học và netlist, chạy Simscape rồi ánh xạ công suất nhiệt trung bình theo từng ID cell vào ca OpenFOAM cùng bản nháp. Trong **Kết quả mô phỏng**, hai ca ghi cùng SHA-256 của bản nháp. Mở **BOM bản lắp** để chọn khay, busbar hoặc chi tiết cách điện trong 3D.

Topwell công bố kích thước, dung lượng, khối lượng và điện áp danh nghĩa của cell. Khay, busbar, tấm và vòng cách điện là chi tiết tham chiếu của Studio. Simscape dùng mạch tương đương và giả định nhiệt được ghi trong kết quả. OpenFOAM chạy đối lưu gió từ bề mặt CAD của bản lắp và dùng nguồn nhiệt Simscape theo từng cell. Ca nước cần CAD cold plate và miền chất lỏng. Cần số đo độc lập, thêm thông số tiếp xúc và dung sai lắp ráp trước khi dùng kết quả cho thiết kế sản xuất. [Topwell IFR21700](https://www.topwellpower.com/pages/ifr21700-cell-engineering-reference)

### Bố trí thanh nối và kiểm tra thiết kế

Ba net nối tiếp dùng busbar chữ H, với hai nhánh chạm đầu cực và một nhánh ngang nối chúng. Hai net đầu ra có dải dẫn ra phía ngoài cụm cell. Các nhóm cell đặt xen kẽ cực hướng lên và xuống, cho phép chia busbar trên hai mặt. Dùng **Mặt trên**, **Mặt dưới** và **Hiện khay** trong 3D để kiểm tra cả hai mặt. Bấm một kết nối trong sơ đồ để tìm đúng busbar. [Ví dụ bố trí pack trong COMSOL](https://cds.comsol.com/model/download/1341391/applications.li_battery_pack_designer.pdf?__gda__=1780902776_6071df29ac4f168e7b94327ef673d976&fileExt=.pdf)

Ảnh mặt cắt cho thấy cấu tạo phổ biến gồm vỏ, nắp, cuộn điện cực và vùng tâm. Hình học các lớp, ống hoặc lỗ tâm, van xả và vùng cho phép hàn của đúng mã TWE0501 cần bản vẽ hoặc dữ liệu đo của OEM. Mô hình CAD hiện dùng hình bao cell và nút cực tham chiếu. [Nghiên cứu CT trên các cell trụ thương mại](https://doi.org/10.3390/batteries9060309)

| Cấp thiết kế | Căn cứ và bằng chứng cần giữ |
|---|---|
| Cell và bộ pin công nghiệp/ESS | Đối chiếu phạm vi IEC 62619 và IEC 63056. Lưu báo cáo thử đúng cấu hình, dữ liệu OEM về đầu cực, cách điện, thông khí và phương án bảo vệ đầu ra. [IEC 62619](https://webstore.iec.ch/en/publication/64073) · [IEC 63056](https://webstore.iec.ch/en/publication/29224) |
| Cách điện | Studio đo khoảng cách hình học giữa các busbar khác net và từ busbar tới khay. Để đánh giá theo IEC 60664‑1, cần chốt điện áp làm việc và xung, môi trường, vật liệu, khoảng cách trong không khí, đường rò và cách điện rắn. [IEC 60664‑1](https://webstore.iec.ch/en/publication/59671) |
| Hệ thống cố định | Đối chiếu IEC 62485‑5 cho lắp đặt cố định và TCVN 14499‑5‑2:2025 cho EES điện hóa nối lưới tại Việt Nam. Hồ sơ áp dụng theo công trình xác định điều khoản và bằng chứng cần nộp. [IEC 62485‑5](https://webstore.iec.ch/en/publication/29086) · [Danh mục TCVN 14499](https://tcvn.gov.vn/quyet-dinh-so-2904-qd-bkhcn-cong-bo-tieu-chuan-quoc-gia/25/11/2025/) |

## Module tùy chỉnh từ Chat

1. Tạo **Dự án mới**, nhập `Thiết kế module LFP 4S2P`. Khi Chat hỏi kích thước, nhập `Cell 21 × 70 × 21 mm, khe 3 mm`. Kích thước theo chiều X, Y, Z. Đây là kích thước minh họa do kỹ sư cung cấp.
2. Mở thẻ bản nháp để xem hình học, sơ đồ và **BOM điện**. Chọn cell hoặc nhánh dây trong BOM để tìm vị trí tương ứng. Xuất **BOM CSV** và **Netlist JSON** cùng mã băm. Người duyệt có thể phát hành revision khi đã kiểm tra bản nháp.
3. Khi bật worker `openfoam-worker`, gửi `Chạy làm mát bằng gió ở 0,2 m/s, 25 °C, 0,32 W mỗi cell`, rồi `/lam-mat nuoc 0.04 25 0.32`. Studio đọc tọa độ, kích thước và ID cell từ bản nháp hoặc revision được duyệt. Nếu đã có nguồn nhiệt Simscape trên cùng thiết kế, bỏ giá trị W để dùng công suất trung bình tính từ kết quả đó.
4. Mở kết quả từ Chat để xem chênh áp, lưu lượng, trường nhiệt chất lưu và các phép kiểm hội tụ, cân bằng khối lượng và năng lượng. Mỗi lượt lưu revision lúc chạy, hash đầu vào và nguồn nhiệt.

Compiler dựng các module tối đa 96 cell. Mô hình làm mát chuẩn hỗ trợ tối đa 24 cell trong miền dòng chảy tầng. Ca gió dùng hình bao hộp quanh cell. Ca nước dùng kênh dưới đáy cell với dòng nhiệt đặt tại thành kênh. Hiệu suất sản phẩm cần mô hình vật liệu, tiếp xúc và dữ liệu thực nghiệm phù hợp. [Solver nhiệt OpenFOAM](https://api.openfoam.com/2512/files.html)

## Dự án module 2S1P

1. Mở Studio trên máy Windows có MATLAB, Simulink, Simscape, Simscape Battery và Simscape Electrical. Kiểm tra thư viện điện bằng `load_system('ee_lib')` trong MATLAB. Nếu có nhiều bản cài, đặt `BESS_MATLAB_EXE` tới `matlab.exe` cần dùng trước khi mở Studio.
2. Đăng nhập máy chủ Studio và bấm **Dự án mới**. Nhập “Thiết kế mẫu 2S1P LG M50, xả 2,5 A trong 120 s ở 25 °C”. Khi Chat hỏi, trả lời “SOC ban đầu 80%”. Studio tự đưa bản nháp vào hàng đợi MATLAB trên máy gửi yêu cầu.
3. Mở kết quả từ Chat để xem biểu đồ điện và nhiệt, các phép kiểm, mã băm và nguồn dữ liệu LG M50. Người có quyền duyệt chọn **Phát hành revision** sau khi xem kết quả. Có thể xuất Structured Text, hàm MATLAB và bảng I/O trong phần **Điều khiển tham chiếu**. Các tệp chạy MATLAB lưu trên máy nhận ca dưới `%LOCALAPPDATA%\com.bessdesign.studio\simscape-module\<mã workflow>`.

Ca dùng số đo công khai ở cấp cell. Cần số đo module độc lập để kiểm chứng kết quả ở cấp module. [Bộ dữ liệu LG M50](https://zenodo.org/records/4032561)

Sau khi Simscape hoàn tất, nhập `/kiem-nhiet` trong Chat khi worker OpenFOAM đang chạy. `laplacianFoam` v2512 chạy riêng từng cell trên miền cách nhiệt có cùng thể tích với cell tham chiếu, ở bước 1 s và 0,5 s. Nguồn nhiệt nội suy tuyến tính từ chuỗi Simscape được lấy trung bình trong từng bước. Worker đối chiếu nhiệt tích trữ từ trường nhiệt cuối với năng lượng nguồn tích phân, dùng ngưỡng lớn hơn giữa 1 µJ và 0,001% năng lượng của cell. Báo cáo giữ revision gốc, hash đầu vào Simscape và hash nguồn nhiệt. Ca này kiểm ánh xạ nguồn nhiệt. Các ca đối lưu và dòng chất làm mát cần hình học đường dòng, vật liệu và điều kiện biên.

Gói MATLAB có mô hình điều khiển Simulink rời rạc và bản Structured Text. Lệnh `python simulation/simscape/check_reference_st.py <iec2c> <matiec-lib>` kiểm chuỗi quét trên mã C do MatIEC sinh, khi có trình biên dịch C và `bess_core` trên đường dẫn Python. [MatIEC](https://beremiz.org/doc)

## Ca mẫu nhiệt trong Demo 40HC

1. Mở Studio trên Windows có MATLAB, Simulink, Simscape và Simscape Battery. Studio tìm MATLAB trong PATH hoặc thư mục cài chuẩn. Có thể đặt biến môi trường Windows `BESS_MATLAB_EXE` thành đường dẫn tuyệt đối tới `matlab.exe` rồi mở lại Studio.
2. Đăng nhập máy chủ Studio. Trong Chat nhập `/simscape` hoặc mở **Mô phỏng → Chạy Simscape**. MATLAB chạy nền trên máy đã gửi yêu cầu.
3. Mở thẻ kết quả trong Chat hoặc chọn **Simscape** ở bảng Mô phỏng. Thanh thời gian tô màu ba cell theo kết quả. Kết quả lưu kèm revision đang mở, mã băm của ca, phiên bản MATLAB, bảng kiểm và chuỗi nhiệt.
4. Tệp Simulink, Battery Builder, ảnh và dữ liệu CSV được lưu trên máy chạy dưới `%LOCALAPPDATA%\com.bessdesign.studio\simscape-artifacts\<mã lượt>`. Chế độ cục bộ lưu ca gần nhất trong thư mục `simscape-artifacts` của hồ sơ Studio.

Chạy ca độc lập từ thư mục gốc bằng `uv run --project packages/bess-core python simulation/simscape/run.py --output <thư mục kết quả>`.

MCP `matlab` phục vụ thao tác tương tác từ Codex. Máy chủ MCP của MathWorks đã được đăng ký với phiên MATLAB mới. Khởi động lại Codex để tải cấu hình. Công cụ của MathWorks hỗ trợ kiểm tra toolbox, kiểm tra tệp, đánh giá lệnh và chạy tệp MATLAB. [MATLAB MCP Server](https://github.com/matlab/matlab-mcp-server)

Lượt trong Studio dùng lệnh MATLAB đã đăng ký và tham số fixture có trong mã nguồn. API và LangGraph xếp hàng vào PostgreSQL. Sidecar Windows nhận lượt thuộc người gửi và máy gửi yêu cầu, gia hạn lease, chạy MATLAB trong thư mục tạm và trả chuỗi nhiệt về server. Server kiểm lại hash, đơn vị và lưới thời gian rồi tính lại các kiểm tra trước khi lưu. Docker giữ database, worker LangGraph và các solver hiện có.

## Fixture đang có

`simscape-three-pouch-thermal` dựng module ba pouch bằng Battery Builder, tạo thư viện Simscape Battery và xuất Battery Chart. Ca chạy nhiệt là mạng Simscape ba nhiệt dung, tổn thất ra môi trường và điện trở nhiệt giữa các cell. Nguồn nhiệt được áp vào cell đầu. Hai phép kiểm số xác nhận cân bằng năng lượng và thứ tự nhiệt độ. [Battery Builder và điều kiện biên nhiệt](https://www.mathworks.com/help/simscape-battery/ug/build-battery-module-thermal-effects.html)

Ngày 14/11/2026, ca chạy trên MATLAB R2026b Update 1. Sau 120 s, nhiệt độ ba cell lần lượt là 34,40 °C, 26,55 °C và 25,21 °C. Sai số cân bằng năng lượng là 0,00893 J. Lượt gửi qua Chat, nhận trên Windows và lưu kết quả ở PostgreSQL cho cùng kết quả với lần chạy độc lập.

Để chuyển từ ca fixture sang **lan truyền thermal runaway theo OEM**, cần mô hình cell có dữ liệu calorimetry/ARC, trạng thái sạc, tiếp xúc và vật liệu giữa cell, thông số làm mát và dữ liệu đo độc lập trên module. Hình học pack lấy từ dữ liệu cell và STEP đã nhập, sau đó ánh xạ ID cell, module và rack giữa Studio với Simscape. CFD có thể cung cấp điều kiện biên làm mát ở bước tiếp theo khi đã chốt biến, đơn vị và cách ánh xạ lưới. [Ca thermal runaway của MathWorks](https://www.mathworks.com/help/simscape/ug/lithium-pack-thermal-runaway.html)
