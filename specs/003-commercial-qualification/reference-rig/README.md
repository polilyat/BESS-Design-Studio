# Kiểm tra CAD và tổn hao tuyến bằng công cụ độc lập

Chạy từ gốc repo bằng môi trường Python của bess-core. Tham số `--output` nhận thư mục kết quả. Máy Linux cần Blender, FreeCAD cùng thư viện Python, OpenSCAD và ngspice. Tham số `--dxf-python` chỉ đến Python có ezdxf và Pillow để đọc bản vẽ và giải mã ảnh.

```sh
python specs/003-commercial-qualification/reference-rig/run.py \
  --output /tmp/bess-reference-rig \
  --dxf-python /path/to/python-with-ezdxf-and-pillow
```

Ca tổng hợp đặt ba khay 100 × 200 × 50 mm và neo một khay vào cổng. Hai khay thẳng đứng có khoảng hở 50 mm. Tuyến dài 5 m ở phiên bản đầu. Sau khi chèn điểm gấp, hai đoạn dài 3 m và 4 m. Ở 10 A, với 2 mΩ/m và tiếp xúc 1 mΩ, tổng điện trở là 15 mΩ, sụt áp 0,150 V và công suất tổn hao 1,50 W. Netlist ngspice được viết từ các hằng số này độc lập với kết quả Studio.

Chương trình lưu biên nhận SHA-256 cho STEP, DXF, OpenSCAD, BOM và snapshot, rồi đọc lại chúng. Dung sai kiểm hình học STEP và STL tham số là 0,001 mm cho kích thước và 0,01 mm³ cho thể tích. Hai lượt audit DXF phải có 0 lỗi và 0 mục sửa. Kiểm tra đối chứng tạo ba bản riêng bị lệch cao độ, mất cổng hoặc sai hình chiếu. Trình đọc phải phát hiện đúng lỗi đã cài trong từng bản. Hai gói Blender chứa GLB và hai ảnh PNG mỗi gói. Biên nhận `rig-receipt.json` ghi thể tích lưới kín. Với lưới hở của pack, biên nhận ghi trạng thái thiếu bằng chứng tính thể tích. Hồ sơ này dùng hình học và dây dẫn tổng hợp. Nghiệm thu OEM cần assembly và số đo của công trình có quyền sử dụng.
