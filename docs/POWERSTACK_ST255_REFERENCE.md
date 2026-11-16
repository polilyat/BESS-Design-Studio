# ST255CS‑2H trong Studio

## Bản dựng theo từng cell

Gửi trong Chat “Dựng hệ BESS ST255CS‑2H từ từng cell, chạy bốn pack bằng ca nghiên cứu Bath 280 Ah”. Khi chưa chỉ định bộ dữ liệu, Studio hỏi trước khi chạy Simscape. Mỗi PACK có 64 mã cell, sơ đồ và kết quả điện–nhiệt, BMU riêng. Chọn pack trong **Mô hình 3D** để xem mặt trước, cắt lớp, xuất STEP hoặc mở bản render. Dữ liệu chạy dùng [bộ đo Bath LFP 280 Ah](https://zenodo.org/records/20813753), còn dữ liệu cấu hình Sungrow vẫn 314 Ah.

Mặt kết nối dùng bố trí nhìn thấy trong hình 6‑5 của User Manual và hình 5‑7, 5‑30 trong tài liệu bảo trì của Sungrow. Nguồn xác nhận đầu nối DC, đường nước, đầu nối truyền thông và nắp BMU riêng. Kích thước chế tạo, hình học cụm đầu nối và vị trí đầu cực bên trong vẫn phải đối chiếu bản vẽ đúng mã pack. Bố trí 4 × 16, các lớp vật liệu và bốn kênh song song trong cold plate là hình học tham chiếu. [User Manual](https://info-support.sungrowpower.com/product-materials/b905814c-8472-480b-9c7a-8fb5d6b265d3.pdf) · [Sungrow O&M Guide, bản 08/2025](https://www.memodo.it/mwdownloads/5fa02cb35fdc593a99b39b5a3d5edec9)

Trong **Mô hình 3D**, chọn pack rồi bấm **Render Pack** để chạy bộ công cụ Windows đã cài. Blender tạo GLB và hai ảnh đóng/mở. FreeCAD tạo FCStd từ STEP. Nạp đồng thời GLB và `render.json` vào **Mở bản render** để đối chiếu hash và mã linh kiện. Ngoài Studio, dùng `./simulation/cad/Export-PowerStackVisualization.ps1 -Manifest <CAD.json> -Step <pack.step> -PackId pack-1 -OutputDirectory <thư mục>`.

Kết quả trên bản nháp `c315f8b5fff8` gồm bốn mô phỏng Simscape và 16 kịch bản điều khiển mỗi pack. Ca OpenFOAM cold plate PACK‑1 dùng nhiệt sinh trong đoạn sạc 45–65 s. Lưới 55.104 phần tử cho nhiệt độ đỉnh 28,754 °C. Kiểm độ nhạy chênh áp chưa đạt vì hai mức lưới chênh 18,4% so với ngưỡng 15%. Điều kiện làm mát bằng nước dùng để khảo sát độ nhạy. Hai solver cần số đo đúng cấu hình trước khi đánh giá hiệu suất thực.

## Bản bố trí ban đầu

Dùng dự án thiết kế, nhập yêu cầu dựng ST255CS‑2H ở Chat. Studio khóa revision, ghi nguồn và kho linh kiện rồi lắp mô hình và kiểm lại bằng Open CASCADE. Mở Tổng quan để đọc dữ liệu, Kho linh kiện để xem nguồn từng nhóm, Sơ đồ điện để xem kết nối chức năng, và Vấn đề để xem kiểm chứng.

Đã đọc metadata của `powerstack-st255.glb` qua trình xem 3D. GLB v2 có 111 node, 41 mesh, với các nhóm như rack pin, dây, khoang làm mát, cửa và PCCC. SHA‑256 của phần JSON GLB tại thời điểm khảo sát là `0a171e32b1c2f62fc9d8cdbc576521678c9fa77e2e52438f9ca480382e8418de`. Studio lưu kết quả đối chiếu và liên kết nguồn. Trình xem xác định GLB là mô hình minh họa. Hình học Studio dùng bao tủ và PACK theo kích thước Sungrow, bao các cụm khác dùng để bố trí. [Trình xem](https://baermedia-digital-events.com/sungrow/3d-energy-solutions/#/powerstack-st255)

Hồ sơ chọn ST255CS‑2H 400 V, tài liệu Sungrow `ST255CS-2H-UEN-Ver11-202512`. Bảng 2‑3 và 2‑5 xác nhận cell 3,2 V / 314 Ah và PACK 64S1P. Hình 2‑7 xác nhận các cụm chính. Hình 6‑5 và Bảng 2‑8 xác nhận bốn PACK nối tiếp với PCS. Điều 11.1 ghi 125 kW, 257 kWh và 691,2–934,4 VDC. Các tài liệu khác thị trường hoặc ấn bản có thể khác ở điện áp AC, khối lượng và số tủ ghép song song. [Datasheet](https://info-support.sungrowpower.com/datasheet-materials/b4f56963-dbd2-4c43-8cbc-0808eb4cf083.pdf) · [Manual 12/2025](https://info-support.sungrowpower.com/product-material/db918e16-8407-420b-8964-86e1fab70128.pdf)

Studio dùng tiêu chuẩn để ghi hạng mục và bằng chứng còn thiếu. IEC 62933‑5‑2 cho an toàn hệ BESS, IEC 63056 cho pin ESS, IEC 60664‑1 cho cách điện, và NFPA 855 để đối chiếu công trình khi được áp dụng. Hồ sơ công trình cần địa điểm, quy định được cơ quan có thẩm quyền áp dụng và dữ liệu xác nhận cho cấu hình đặt hàng. [IEC 62933‑5‑2](https://webstore.iec.ch/en/publication/68297) · [IEC 63056](https://webstore.iec.ch/en/publication/29224) · [IEC 60664‑1](https://webstore.iec.ch/en/publication/59671) · [NFPA 855](https://www.nfpa.org/codes-and-standards/nfpa-standard-development-process/855)

Để chạy mô phỏng cần đặc tính cell theo SOC và nhiệt độ, dữ liệu PCS và phụ tải, thông số vòng làm mát, hình học cold plate, cùng dữ liệu thử để đối chiếu. Sơ đồ AC, thủy lực và điều khiển trong Studio thể hiện chức năng ở cấp hệ thống.
