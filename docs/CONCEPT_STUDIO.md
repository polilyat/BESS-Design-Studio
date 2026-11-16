# Thiết kế concept BESS từ Chat

Mở **Dự án mới** trong Studio kết nối máy chủ rồi mô tả hệ thống. Kích thước bao là rộng × cao × sâu theo mét. Studio nhận câu hỏi cùng lượt khi thiếu loại kiến trúc, tiếp tục tra nguồn công khai trong lúc chờ và ghi các giả định dùng cho bản concept.

- Tủ: `Dựng tủ BESS LFP 100 kW 150 kWh trong bao 2,2 × 2,25 × 2,4 m`.
- Container: `Thiết kế container BESS NMC 300 kW 600 kWh trong bao 12 × 3 × 3 m`.
- Nhà trạm: `Thiết kế BESS trong nhà trạm 500 kW 1,2 MWh, phòng 18 × 4 × 9 m, Hà Nội`.

Trong bản concept, mở **Vấn đề** để chọn một phép kiểm và định vị part, **Mô phỏng** để xem biên nhận công cụ, **Tri thức** để duyệt liên kết, và **Kho linh kiện** để tìm phiên bản. Reviewer hoặc owner có thể duyệt một phiên bản để chia sẻ. Bản lắp vẫn giữ tham chiếu đến phiên bản đã dùng. Thông số có trạng thái giả định tiếp tục được hiển thị như giả định.

## Từ bố trí đến hình học kiểm được

Studio lấy bao lắp đặt và nhu cầu dung lượng để tính số rack, rồi so các phương án theo phần không gian vượt giới hạn, diện tích và vùng thao tác. Có thể yêu cầu `20DV` hoặc `40HC` để chọn kích thước danh nghĩa của vỏ. Hình học vỏ, khung, thanh đứng, ray và mặt pack dùng chung kích thước tham số với bản lắp. Trong **Mô hình 3D**, dùng **Ngoại thất**, **Bên trong** và **Vùng bảo trì** để xem từng lớp. **Tuyến sơ đồ** bật các đường kết nối chức năng. Đường đi dây sau gá, vận chuyển cả cụm từ cổng, liên động và kết luận PCCC cần bằng chứng riêng.

Trong **Kho linh kiện**, chọn ảnh để mở hình học phiên bản, xem chi tiết cấu thành, hồ sơ nguồn, phép kiểm và vật liệu. Các trị số vật liệu có nguồn chỉ hiển thị khi khớp đúng mác vật liệu. Bản vẽ PDF/DXF từ kho là bản vẽ của bản lắp đang mở. Các trạng thái chưa đủ dữ liệu nằm trong **Vấn đề**, theo từng phép kiểm và đối tượng.

## STEP OEM và đối chiếu ảnh

Đính kèm STEP có tên trùng ID chi tiết, ví dụ `rack-01-pack-01-tray.step`. Với URL công khai trỏ trực tiếp tới tệp, có thể ghi `STEP OEM cho rack-01-pack-01-tray: https://example.com/tray.step`. Studio kiểm kích thước theo trục workspace, chỉ gắn hình học phù hợp và lưu SHA-256. Nếu cần xoay hoặc ràng buộc hash, thêm JSON `{"oemStep":[{"partId":"rack-01-pack-01-tray","fileName":"khay.stp","rotationDeg":0}]}` cùng tệp. STEP đã gắn đi vào 3D, bản vẽ và tệp STEP xuất.

Khi dùng ChatGPT và gửi ảnh đúng biến thể, lượt chạy có thể tạo một bản sửa vị trí chi tiết con. Để dùng tọa độ đo, thêm `cadCorrections` vào JSON với mỗi mục gồm `id`, `partId` và `positionM` theo trục X, Y, Z của workspace. Studio chỉ chấp nhận thay đổi khớp đúng ảnh, chi tiết và bằng chứng, rồi kiểm lại hình học và lắp đặt, render và đối chiếu bản mới. Lịch sử giữ bản trước sửa. Linh kiện có đầu nối hoặc STEP đã gắn được giữ cố định.

## Nhập bản vẽ OEM

Mở dự án thiết kế trong Studio Windows, chọn Codex trong Chat và đính kèm ba bản vẽ gốc gồm bản vẽ lắp, sơ đồ điện có PE và sơ đồ làm mát. Ví dụ, gửi “Hãy dựng thiết bị từ các bản vẽ OEM đính kèm và kiểm tra đấu nối, PE.” Studio Agent tự gọi công cụ đọc và nhập hồ sơ. Studio nhận PDF và ảnh tĩnh PNG, JPEG, WebP. Nếu biết mã thiết bị hoặc revision phần cứng, ghi chúng trong yêu cầu để Studio đối chiếu. Khi thiếu dữ liệu, **Luồng xử lý** ghi rõ tệp, trang hoặc chi tiết thiếu. Có thể dừng lượt từ Chat.

Khi chưa có bản vẽ, yêu cầu Studio tự tìm bản vẽ lắp, sơ đồ điện có PE và sơ đồ làm mát theo mã thiết bị. Nếu có trang sản phẩm hoặc cổng tài liệu chính thức của hãng, đưa liên kết đó vào yêu cầu để Studio xác định phạm vi nguồn được phép nhập. Studio chỉ tải và nhập bộ bản vẽ được công khai, lưu URL và SHA-256 của tài liệu gốc. Trang quảng bá hoặc tài liệu yêu cầu quyền truy cập được ghi lại trong kết quả tra nguồn.

Với bảng kê phân cách bằng `|`, trang chứa dữ liệu cần cùng khung tên `OEM | assembly | MÃ_THIẾT_BỊ | REVISION_PHẦN_CỨNG | SỐ_BẢN_VẼ`. Dùng `electrical` hoặc `cooling` cho hai loại còn lại. Mỗi hàng nằm trên một dòng. Trang scan có bảng kê thêm `ROWS | n`, trong đó `n` là số dòng dữ liệu trên trang. Tọa độ và kích thước theo mét trong cùng hệ trục Studio. Cột `cad` dùng hình học `PartCad` của Studio với `material`, `source` và `base`, có thể kèm `additions` và `cutouts`. Dùng `-` cho nhóm phi vật lý hoặc trường tùy chọn trống.

```text
PART | id | nhãn | loại | x,y,z | rộng,cao,sâu | id-cha | cellShape | cad-JSON
PORT | id | id-chi-tiết | nhãn | miền | vai-trò | x,y,z | true-hoặc-false
WIRE | id | nhãn | id-cổng-đầu | id-cổng-cuối | miền
PE | id-cổng-bắt-buộc-nối-PE
CABLE | điện-trở-suất-Ω·m | tiết-diện-m² | điện-trở-tiếp-xúc-Ω | dòng-A
ROUTE | id | id-dây | nhãn | x,y,z;x,y,z
COOLANT | id | nhãn | id-cổng-outlet | id-cổng-inlet | coolant
```

Bản vẽ lắp cung cấp `PART` và `PORT`. Sơ đồ điện cung cấp `WIRE`, `PE` và một dòng `CABLE`; `ROUTE` tùy chọn và chỉ dùng khi có tọa độ tuyến. Điểm tham chiếu tiếp địa có loại `protective-earth-reference`. Dùng `battery-series` cho jumper nối tiếp giữa hai thiết bị, `dc` cho nhánh DC còn lại và `pe` cho PE. Sơ đồ làm mát cung cấp `COOLANT`.

Với bản scan và PDF chỉ có ảnh, Studio OCR hai lượt trên ảnh gốc. Codex và OCR cần cùng xác nhận mã thiết bị, revision phần cứng, loại và số bản vẽ. Ngoài bảng kê `|`, Studio đọc khung tên và nhãn kỹ thuật. Mỗi trang ghi rõ loại bản vẽ, `MODEL`, `HARDWARE REVISION`, `DRAWING NO` và số lượng của từng loại chú thích. Ví dụ dưới đây minh họa các nhãn. Dùng nhãn đúng loại bản vẽ của trang.

```text
DRAWING TYPE: ASSEMBLY
MODEL: SAMPLE-A
HARDWARE REVISION: HW-A
DRAWING NO: ASSY-123
PART COUNT: 1
PORT COUNT: 1
PART PACKA TYPE = pack CENTER MM = 0, 0, 0 SIZE MM = 400, 400, 400 SHAPE = BOX MATERIAL = STEEL
PORT PIN-A PART = PACKA DOMAIN = dc ROLE = positive POSITION MM = 200, 0, 0 REQUIRED = YES
WIRE W-A FROM = PIN-A TO = PIN-B DOMAIN = dc
PE FRAME-PE
CABLE RESISTIVITY = 1.68e-8 AREA = 0.00001 CONTACT = 0.0002 CURRENT = 10
COOLANT LINE-A FROM = PUMP-OUT TO = PACK-IN
```

Các khung tên tiếng Tây Ban Nha có thể dùng `TIPO DE PLANO`, `MODELO`, `REVISIÓN DE HARDWARE` và `NÚMERO DE PLANO`. Dùng `PART COUNT`, `PORT COUNT`, `WIRE COUNT`, `PE COUNT` hoặc `COOLANT COUNT` theo từng loại bản vẽ. `ROUTE COUNT` đi cùng tuyến dây 3D; `CABLE COUNT` có thể ghi kèm dòng thông số cáp.

Studio kiểm va chạm tĩnh, cổng, dây, PE và hướng dòng làm mát rồi lưu bản nháp kèm SHA-256, số bản vẽ và vị trí từng dòng nguồn. Bản nháp ghi rõ các dây thiếu tuyến 3D và chờ duyệt. Nét vẽ thiếu nhãn đầu nối hoặc hình chiếu thiếu tọa độ, kích thước hay vật liệu cần hồ sơ bổ sung. Lượt nhập dừng trước mô phỏng.

## Tự chọn Simscape và OpenFOAM

Gửi cấu hình cụm pin đã xác nhận trong trường `systemSimulation` của JSON đính kèm. Ví dụ này là ca concept minh họa 3S2P, dùng kích thước, điện áp, nhiệt dung và hệ số nhiệt do kỹ sư giả định. Studio kiểm cấu hình có nằm trong bao CAD của cụm pin hay không trước khi chạy.

```json
{
  "systemSimulation": {
    "partId": "rack-01-pack-01-bank-1",
    "seriesCells": 3,
    "parallelCells": 2,
    "cellSizeM": [0.035, 0.06, 0.035],
    "cellGapM": 0.01,
    "electrical": {"capacityAh": 3.4, "openCircuitV": 3.5, "resistanceOhm": 0.03,
      "cellMassKg": 0.07, "specificHeatJKgK": 1000, "ambientCoefficientWM2K": 7.5,
      "currentA": 4, "durationS": 10, "initialSoc": 0.7, "ambientK": 298.15},
    "cooling": {"fluid": "air", "inletVelocityMS": 0.06, "inletTemperatureC": 25}
  }
}
```

Có `electrical` thì xếp hàng Simscape. Có `cooling` thì dùng `heatWPerCell` đã xác nhận hoặc nhiệt do Simscape tính sau khi các phép kiểm số đạt. OpenFOAM cần worker trong profile `solvers`. Ca đã đăng ký mô phỏng cụm tối đa 24 cell, trong miền làm mát chảy tầng. Kết quả giữ trạng thái thiếu bằng chứng đo độc lập khi chưa có đối chứng.

## Chạy MATLAB PDE trên một part

Trong lượt dựng hoặc cập nhật concept, đính kèm JSON do kỹ sư xác nhận. Ví dụ bên dưới dùng ID mẫu `rack-01-pack-01-tray` và số liệu minh họa, cần thay bằng dữ liệu của part cần kiểm. Kiểm ID trong workspace 3D hoặc kho linh kiện. Ca hỗ trợ khối hộp đồng nhất, trục đặt tải xác định và hai mặt đối diện. Vật liệu và điều kiện biên lấy từ tài liệu đính kèm có SHA-256. Nếu thiếu giới hạn chấp nhận, kết quả vẫn lưu số đo và báo chưa đủ cơ sở chấm giới hạn đó.

```json
{
  "partAnalysis": [
    {
      "partId": "rack-01-pack-01-tray",
      "analysis": "thermalSteady",
      "axis": "y",
      "material": {"conductivityWmK": 15},
      "load": {"fixedTemperatureK": 293.15, "loadedTemperatureK": 313.15},
      "limits": {"maxTemperatureK": 323.15}
    }
  ]
}
```

Ca `structuralStatic` dùng `youngsModulusPa`, `poissonRatio`, `pressurePa` và có thể kèm `maxDisplacementM` hoặc `maxStressPa`. Máy Windows gửi lượt cần MATLAB và Partial Differential Equation Toolbox có license. Máy đó cũng nhận các tác vụ Blender/FreeCAD nếu đã cài công cụ. Để kiểm nguồn và điều khoản công trình, dùng quy trình [Hồ sơ áp dụng](SITE_RULES_40HC.md). Để tra nguồn rộng hơn, xem [Brave Search MCP](CONCEPT_SEARCH.md).
