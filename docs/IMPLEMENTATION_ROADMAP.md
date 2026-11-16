# Lộ trình triển khai BESS Design Studio

## 1. Lát cắt desktop 40HC

Desktop Windows dùng Tauri/Rust để khởi chạy và trao đổi với Python sidecar qua JSON từng dòng trên stdin/stdout. Giao diện React dùng Dockview cho bố cục, React Flow cho sơ đồ và Three.js cho mô hình 3D. Cây thiết bị, sơ đồ, 3D, bảng cáp và bảng Vấn đề cùng tham chiếu các ID từ một snapshot. Python kiểm tra terminal, miền tín hiệu, cực tính và tuyến; phép đối chiếu độc lập kiểm tra số liệu cáp. SQLite lưu revision, dấu vân tay đầu vào, kết quả kiểm tra và nhật ký thao tác. [Hướng dẫn chạy desktop](../README.md) · [Tauri sidecar](https://v2.tauri.app/develop/sidecar/)

```mermaid
flowchart LR
    UI["React · Dockview · React Flow · Three.js"]
    Host["Tauri/Rust · quản lý sidecar"]
    Core["Python · xem trước · ERC · kiểm cáp"]
    DB[("SQLite · revision · kết quả · audit")]
    Seed["Fixture 40HC · danh mục nguồn"]

    UI <-->|Lệnh và snapshot| Host
    Host <-->|JSON stdin/stdout| Core
    Seed --> Core
    Core <--> DB
```

`get_study` đọc revision hiện tại, `preview_route` đánh giá thay đổi trong bộ nhớ, `apply_design_change` ghi revision mới bằng giao dịch và `get_standards` đọc danh mục nguồn. Yêu cầu ghi mang ID yêu cầu và ID revision dự kiến để phát hiện xung đột và nhận diện lần gửi lặp. [Hồ sơ kỹ thuật và kiến trúc đích](ENGINEERING_WORKSPACE.md) · [Dữ liệu mẫu và phép tính tham chiếu](../fixtures/README.md)

## 2. Nghiệm thu thủ công bản desktop

Mở ứng dụng theo [README](../README.md) và đặt `BESS_STUDIO_DATA_DIR` trỏ tới một thư mục thử nghiệm trống trước khi khởi động. Ghi lại ID revision đầu, kết quả và các mã vấn đề của từng ca.

| Ca | Thao tác | Kết quả mong đợi |
|---|---|---|
| Mở mẫu và chọn dây | Kiểm tra cây có 5 rack × 7 pack, một khoang phụ trợ và PCS ngoài vỏ. Chọn dây Rack 05 → PCS lần lượt trong sơ đồ, 3D và bảng cáp. | Cùng kết nối và tuyến xuất hiện trong Thuộc tính. Chiều dài 2 m, điện trở 3,648 mΩ, sụt áp 0,07296 V, tổn hao 1,4592 W. |
| Xem trước và lưu | Chọn **Nâng tuyến 0,5 m** để xem trước tự động. Kiểm số liệu, chọn **Áp dụng**, đóng và mở lại ứng dụng với cùng thư mục dữ liệu. | Bản xem trước giữ revision hiện tại. Sau khi lưu và mở lại, revision mới có tuyến 3 m, 5,372 mΩ, 0,10744 V và 2,1488 W. |
| Tuyến không hợp lệ | Thêm một điểm dẫn hướng trùng với đầu đi. | Bảng Vấn đề báo `route.coincident-points`. Bản xem trước không hiển thị số liệu điện đã xác minh. |
| Đầu nối không hợp lệ | Trong Thuộc tính, lần lượt chọn đầu đến là **Terminal hở**, cổng PCS DC− và cổng tín hiệu PCS. Chọn vấn đề trong bảng. Sau cùng phục hồi PCS DC+. | Bảng Vấn đề lần lượt hiện `erc.open-connection`, `erc.polarity` và `erc.incompatible-domain` trước khi lưu. Chọn vấn đề làm nổi bật đối tượng liên quan. Sau khi phục hồi đúng terminal, các lỗi này biến mất và tuyến được kiểm lại theo điểm neo. |
| Nguồn quy chuẩn | Mở tab **Quy chuẩn** và tìm TCVN 14499-5-2:2025 và IEC 62933-5-2:2025. | Hai mục giữ riêng phiên bản, phạm vi và đường dẫn chính thức. Tab hiển thị loại bằng chứng cần đối chiếu. |

Các giá trị trong bảng là mốc so sánh của ca tổng hợp. Quy ước tọa độ, nguồn kích thước mẫu và các trường danh mục nằm trong [hướng dẫn fixture](../fixtures/README.md) và [danh mục nguồn](../fixtures/standards.json).

Kết quả ngày 13/11/2026 trên Windows 11 x64: 10 kiểm thử Python đạt. Bản cài NSIS 0.1.0 qua ca chọn dây bằng sơ đồ, 3D và bảng cáp, nhập sai và sửa nhanh, xem trước sai cực, điều hướng bàn phím, lưu rồi khởi động lại. Bản cài cho p95 149,7 ms và tối đa 153,6 ms trên 24 lần đổi tọa độ qua WebView2, đo từ sự kiện nhập đến khi chẩn đoán mới xuất hiện trong DOM. Ca chèn điện trở cũ vào SQLite của revision 3 m cho `route.cable-evidence` và ẩn số liệu điện trở. Phép đo này chỉ áp dụng cho fixture và máy thử.

## 3. Đợt 2: vật lý tương tác và ca kiểm solver

**Cửa 40HC.** Bản lề một bậc tự do tích phân ở 120 Hz với quán tính, mô-men lò xo, giảm chấn và kiểm tra giao nhau giữa các hộp có hướng bằng Three.js. Ca demo cho cửa chạy đến 105° khi không vướng; với vật cản mẫu, cửa dừng sớm và có thể đóng lại. Góc và vật cản chỉ thuộc phiên 3D, không ghi vào revision.

**Ca tham chiếu.** Python core chạy hai worker bên ngoài luồng sửa thiết kế. SQLite lưu kết quả gần nhất của mỗi ca, kèm revision đang mở lúc chạy, phiên bản solver, nguồn và SHA-256 của manifest đầu vào. Revision được giữ để truy vết ngữ cảnh, không dùng làm đầu vào cho hai fixture. Khi ứng dụng đang mở, có thể chuyển về 3D hoặc chỉnh tuyến trong lúc chờ. Mỗi phép kiểm có trạng thái riêng; ca chạy xong vẫn có thể có kiểm tra không đạt hoặc thiếu bằng chứng đo.

| Ca đã chạy trên bản Windows 0.2.0 | Kết quả và phạm vi |
|---|---|
| [PyBaMM · SPMe và nhiệt tập trung, Chen2020](../fixtures/simulation/pybamm.json) | Cell LG M50, 5 A trong 900 s: 1,25 Ah, điện áp cuối 3,7749 V, nhiệt độ cực đại 307,19 K. Ba phép kiểm số đạt, gồm cân bằng điện lượng, cân bằng nhiệt và độ nhạy tính toán. Chưa đối chiếu chuỗi số đo. |
| [OpenFOAM v2512 · kênh Poiseuille](../simulation/openfoam/README.md) | Chạy `simpleFoam` trên ba lưới 10/20/40 ô qua khe. Lưới mịn có sai số L2 0,0856%, vận tốc trung bình sai khác 0,125%. Năm phép kiểm số đạt. Chưa có xác nhận thực nghiệm và không suy rộng cho cold plate. |

[Hướng dẫn chạy](../README.md) · [Kịch bản nghiệm thu Windows](../apps/desktop/scripts/smoke_simulations.py)

## 4. Đợt 3: tra cứu, duyệt và lưu điều khoản theo địa điểm

LangGraph chạy các bước lập kế hoạch, tìm nguồn và chuẩn bị hồ sơ cho người duyệt. SQLite giữ địa điểm, truy vấn, trích đoạn, dấu vết nguồn, phiên bản hồ sơ và nhật ký duyệt. Hồ sơ đang tra cứu được đánh dấu gián đoạn khi ứng dụng khởi động lại. Hai hồ sơ mẫu dùng đầu mối địa phương riêng của Hà Nội và TP.HCM, cùng danh mục trung ương. Brave mở rộng nguồn khi có cấu hình.

Người phụ trách chọn điều khoản trong trích đoạn chính thức, lưu quyết định duyệt rồi xác nhận đưa vào hồ sơ áp dụng. Rà soát lại một mục đã ghi sẽ thu hồi mục đó cho đến lần xác nhận tiếp theo. Với văn bản chỉ có trang công bố, ứng dụng giữ nguồn ở trạng thái tra cứu. Bản PDF Nghị định 347/2026/NĐ-CP có dấu vết trang và SHA-256 của tệp đã tải. Căn cứ cho công trình phụ thuộc vào phân loại, hiệu lực và phạm vi thực tế.

Sign in with ChatGPT dùng trình duyệt hệ thống và lưu phiên với Windows DPAPI. Sau khi cấp quyền gói, người dùng có thể bật gợi ý đọc từ metadata nguồn cho từng lượt. [Luồng đăng nhập và quyền mô hình](CHATGPT_SIGN_IN.md) · [Hướng dẫn tra cứu](../README.md) · [Kịch bản nghiệm thu trên Windows](../apps/desktop/scripts/smoke_research.py)

## 5. Đợt 4: phép kiểm theo địa điểm trên mẫu 40HC

Hồ sơ được chọn và phiên bản quyết định duyệt là đầu vào của phép kiểm theo địa điểm. Nguồn Điều 11 đã duyệt tạo một phép kiểm hồ sơ để người phụ trách bật. Cập nhật tuyến hoặc đầu nối đánh giá lại bằng chứng tại thời điểm xem trước và lưu. Bảng Vấn đề hiển thị trạng thái, đối tượng, điều khoản, nguồn và phiên bản. SQLite lưu dấu vân tay của phương án cùng nhật ký chọn hồ sơ, bật phép kiểm và ghi bằng chứng mẫu. [Phạm vi điều khoản và ca nghiệm thu](SITE_RULES_40HC.md)

## 6. Đợt 5: bản vẽ, BOM và kiểm tra cơ khí 40HC

Bản vẽ hình chiếu, BOM và 3D dùng chung mã vị trí của revision. Mô phỏng theo thứ tự bước lắp và kiểm tra vùng bảo trì bằng hộp bao có thể đưa va chạm vào bảng Vấn đề. Điều khiển mô phỏng và thử đổi thứ tự thao tác trực tiếp trên mẫu 40HC. [Phạm vi và kết quả cần đối chiếu](MECHANICAL_40HC.md)

## 7. Đợt 6: STEP, hồ sơ xuất và giao thể tích CAD

Nhập STEP theo mã vị trí, đồng bộ mesh và hình chiếu với 3D, và đo giao thể tích tĩnh bằng Open CASCADE. Hai biến thể 40HC kiểm cùng cặp PCS và khoang phụ trợ với hai kết quả đối chứng. Xuất PDF vector, DXF và BOM CSV theo cặp phiên bản thiết kế và CAD. [Ca nghiệm thu CAD](CAD_40HC.md)

## 8. Đợt 7: quỹ đạo lắp đặt và vùng bảo trì theo STEP

Kiểm quỹ đạo tịnh tiến từng đoạn với các vật cản đang hiện diện, dừng phát tại điểm chạm đầu tiên và đo giao thể tích vùng bảo trì. Hàng Vấn đề gắn kết quả với bước lắp hoặc vùng thao tác, revision, phiên bản CAD và nguồn STEP. [Ca đối chứng và cách chạy](CAD_MOTION_40HC.md)

## 9. Các đợt tiếp theo

1. **Hình học, bản vẽ và vật lý tương tác.** Tạo hình học kỹ thuật bằng CadQuery/OCCT từ ID và tọa độ trong revision, xuất STEP và GLB, rồi dùng FreeCAD TechDraw cho mặt cắt, kích thước và tờ bản vẽ. Dùng Rapier cho chuyển động tương tác của cửa, pack và thiết bị trong một phiên có đồng hồ riêng. Kiểm vùng quét, đường tháo lắp và vật cản theo từng bước. Chỉ ghi thay đổi thiết kế khi người dùng xác nhận lệnh. Dùng phép kiểm hình học độc lập khi cần bằng chứng kỹ thuật chính xác. Đợt này mở rộng sơ đồ một sợi, đấu dây và liên động từ cùng mô hình terminal, cùng nhánh KiCad ERC cho mạch điều khiển cần kiểm riêng. [CadQuery](https://cadquery.readthedocs.io/en/latest/importexport.html) · [FreeCAD TechDraw](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/TechDraw_Workbench.md) · [Rapier](https://rapier.rs/docs/user_guides/javascript/rigid_bodies/) · [KiCad ERC](https://docs.kicad.org/10.0/en/eeschema/eeschema.html)
2. **Điện–nhiệt và CFD ngoại tuyến.** Thêm hai worker Docker qua hợp đồng job có phiên bản. PyBaMM chạy Thevenin 1RC với chuỗi dòng, SOC và nhiệt độ ban đầu, trả điện áp, nhiệt độ, SOC, công suất sinh nhiệt và lý do dừng. OpenFOAM chạy ca kiểm CFD chuẩn, sau đó chạy ca cold plate nội bộ với miền rắn và chất lỏng, nguồn nhiệt cùng điều kiện biên được khai báo. Giữ tách lỗi thực thi, hội tụ, bảo toàn khối lượng/năng lượng, độ nhạy lưới và bằng chứng xác nhận bằng số đo độc lập. Mỗi kết quả mang revision, nguồn tham số, phiên bản bộ giải và miền sử dụng. Sau khi có môi trường cấp phép, dùng adapter Simscape Battery theo cùng hợp đồng đầu vào/đầu ra và kiểm đối chiếu các đại lượng chung trước khi chọn cho dự án. [PyBaMM Thevenin](https://docs.pybamm.org/en/v25.12.1/source/api/models/equivalent_circuit/thevenin.html) · [OpenFOAM v2512](https://api.openfoam.com/2512/files.html) · [NASA CFD V&V](https://www.grc.nasa.gov/www/wind/valid/tutorial/valassess.html) · [Simscape Battery](https://www.mathworks.com/help/simscape-battery/ug/build-pack-multi-module-cooling-plate.html)
3. **Đề xuất sửa thiết kế từ agent.** Mở rộng LangGraph để tạo đề xuất thao tác có kiểu, chạy kiểm tra, hiển thị diff và chuyển người dùng duyệt. Lệnh được duyệt đi qua cùng cổng sửa đổi với thao tác từ giao diện. [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview)
4. **Áp dụng theo địa điểm và phát hành.** Gắn từng yêu cầu với nguồn, điều khoản, phiên bản, địa điểm, công năng, cấu hình OEM, điều kiện áp dụng và bằng chứng cần thiết. Người phụ trách xác nhận phạm vi, duyệt kết luận trên đúng revision và phê duyệt hồ sơ phát hành. Khi thay đổi ảnh hưởng đến đầu vào của kiểm tra, đưa bằng chứng liên quan về trạng thái cần đánh giá lại. Ca PCCC kiểm danh mục, vị trí, liên động và hồ sơ thử nghiệm theo yêu cầu đã duyệt. Phân tích khói và nhiệt do cháy bằng FDS/Smokeview là một nhánh riêng khi có kịch bản cùng dữ liệu phù hợp. [Danh mục nguồn chính thức](../fixtures/standards.json) · [Quy trình bằng chứng và phê duyệt](../SYSTEM_DESIGN.md#6-hợp-đồng-kỹ-thuật-và-logic-quyết-định) · [NIST FDS/Smokeview](https://pages.nist.gov/fds-smv/)

Trong đợt vật lý, dùng [MuJoCo](https://mujoco.readthedocs.io/en/stable/python.html) cho ca cơ cấu có khớp và đối chiếu chuyển động; dùng [IfcClash](https://docs.ifcopenshell.org/ifcclash.html) khi dự án có dữ liệu IFC phù hợp. Tham khảo [Kit-CAE](https://github.com/NVIDIA-Omniverse/kit-cae) cho lớp xem dữ liệu solver. Trong đợt harness, dùng [Archify](https://github.com/tt-a1i/archify) để cập nhật sơ đồ từ mã nguồn và chạy benchmark RQ1/RQ2 sau khi có workflow hoàn chỉnh.
