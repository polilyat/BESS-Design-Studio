# Biên nhận nghiệm thu trên nhánh tái dựng

## Nguồn và ma trận

Checkpoint `1c5ee435` chứa các kit 001–002 và đặc tả nền 003. Bản ghi lịch sử có nội dung của hợp đồng 003, data model, tiêu chí, checklist, task, script kiểm ma trận, smoke Chromium và script nhận diện Windows. Phần đầu kế hoạch, hướng dẫn thực hiện, ma trận chi tiết và bảng đối chiếu 001–002 được lập lại theo master spec, inventory và coverage cung cấp.

Ma trận hiện hành có SHA-256 `c94227f417893732e137fa9ad03a2aabd5bbc982334fb6c35a86642d7a646de8`. Đề xuất phạm vi gồm 106 mục V1, 12 mục có điều kiện, 2 mục tham chiếu và 104 mục hoãn. Trình kiểm đối chiếu đủ 224 ID, nhóm chức năng, thao tác và phản hồi với danh mục 002, cùng trạng thái, đường mở, tham chiếu chứng cứ và commit của từng dòng với bản QA Windows. Lý do, ca thử và phần chưa chạy nằm trong [biên bản đề xuất Q01](q01-scope-record.md). [Ma trận](q01-screen-matrix.csv) · [Coverage gốc](baseline-coverage-5f777e1.csv)

Bản tái dựng trước đó có SHA-256 `fcab13a487a1c21534b48660a7dc1973cfd8b5bd45bc8571d1a5eba145fe71dd`, đề xuất 208 mục V1, 14 mục có điều kiện, 2 mục tham chiếu và không hoãn mục nào.

Hồ sơ cũ ghi SHA-256 ma trận `2c40f81eebea92f69ee9ff242121e641050385c3d17f57d7df31846f2b390412` và tổng 105 V1, 4 có điều kiện, 2 tham chiếu, 113 hoãn. Dữ liệu chuyển giao chỉ còn tổng theo phạm vi và coverage gốc. Danh sách hoãn hiện hành được xét lại từ đầu theo từng ID, không khôi phục từ danh sách cũ. Q01 cần chốt bằng chữ ký.

## Kết quả phần mềm

Tại commit `804718e`, hồi quy OCR, luồng OEM scan và kiểm C1 cho 11 đạt, 2 bỏ qua ở lần chạy thiếu cấu hình PostgreSQL. Bản sửa truyền input lớn qua tệp tạm. Test tạo trên 2 MB input và cho tiến trình con đọc sau khoảng thăm dò đầu. Lượt chạy dùng Poppler của Debian, Tesseract eng+spa, font DejaVu cho các PDF thử dùng Helvetica không nhúng. Các bài kiểm PostgreSQL thuộc lượt toàn cục với DSN riêng.

Chromium đã đối chiếu 224/224 ID với danh mục gốc trên renderer SHA-256 `bd1ba1ee64d1b2fa2c1d2fc2cbab3935e6f37ddd506af01d09115fab8f3f6d96`. Trong workspace cục bộ, cả 12 nút mở trực tiếp và 67 nút mở nghiệp vụ liên quan đều tới đúng bảng hoặc viewer hiển thị. 145 ID còn thiếu đường mở. Riêng bảng dự án và panel khôi phục mở đúng từ UI-04 và OP-07. Trình kiểm ma trận cũng từ chối cả bảy bản sửa negative control gồm thiếu ID, trùng ID, đổi thao tác, đổi nguồn bằng chứng, scope sai, thiếu đường vào và thiếu tiêu chí chấp nhận. [Chạy lại trên candidate](quickstart.md)

Trong số 145 ID thiếu đường mở ở workspace cục bộ, đã khảo sát nguồn cho 102 ID thuộc AC, UI, KG, RG và WF. Chromium đã thực hiện 16 thao tác trên giao diện Native Studio với bridge IPC và PostgreSQL thử nghiệm. Có 9 thao tác tài khoản/dự án, 2 thao tác bố cục, 3 thao tác đồ thị và 2 thao tác hồ sơ. 86 ID có manh mối từ mã nguồn và 43 ID ngoài lượt khảo sát này. Từng quan sát và điều kiện nằm trong [bảng thao tác native](native-action-matrix.csv) và [biên nhận theo ID](native-catalog-audit.json).

Master spec ghi mốc lịch sử 435/449 core, 45/45 desktop, 10/10 ca. Việc kết luận trên candidate hiện tại cần commit, hash renderer/sidecar, log, JUnit, receipt xuất và kết quả độc lập của lần chạy đó. Kết quả mở đường trong danh mục chỉ chứng minh điều hướng. Trạng thái hành động cần được đối chiếu riêng với từng ca dương/âm trong ma trận.

## Điều kiện nghiệm thu còn mở

| Task | Điều còn thiếu | Người hoặc nguồn quyết định |
|---|---|---|
| T007 | Biên bản edition, danh sách 224 ID đã xét và SHA-256 ma trận | Chủ sản phẩm, kỹ sư trưởng, release |
| T009 | Assembly OEM được phép dùng, bảng datum/port và dung sai đã chốt, receipt round-trip | Chủ hồ sơ và kỹ sư CAD độc lập |
| T011 | Dữ liệu sự cố, đặc tuyến bảo vệ theo thiết bị và sai số từng điểm | Bộ môn điện |
| T012 | Hình học/biên và chuỗi đo công trình, độ không đảm bảo và kết quả đối chứng theo lưới | Bộ môn nhiệt |
| T015 | Replay công trình được phép dùng, mapping, hai edition và tái lập nguồn | Chủ dữ liệu và kỹ sư độc lập |
| T018 | Installer có chữ ký và hai máy Windows sạch, nâng cấp, ngắt LAN, thu hồi và rollback | Release và quản trị viên hiện trường |
| T021 | Thực hiện hành động, phản hồi lưu và ca âm cho từng ID đã được ký Q01 | QA và chủ chức năng |
| T022 | Hai công trình trên cùng bản ship, bộ chứng cứ có hash, review độc lập và quyết định Q06 | Reviewer, kỹ sư trưởng và chủ đầu tư |

[Hợp đồng Q01–Q06](contracts/qualification.md) · [30 task của Kit 001 và 002](cross-kit.md) · [22 task của Kit 003](tasks.md)
