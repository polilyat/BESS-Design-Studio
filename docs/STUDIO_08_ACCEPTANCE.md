# Nghiệm thu BESS Design Studio 0.8.0

| Hạng mục | Kết quả |
|---|---|
| Windows NSIS x64 | Cài thử vào thư mục tạm. Sidecar đóng gói trả lời lệnh `studio_connection`. |
| Hai phiên Windows | Hai WebView2 với hồ sơ và tài khoản khác nhau trên cùng máy đọc cùng thiết kế qua HTTPS. Editor lưu từ r0 sang r1, viewer tự cập nhật và đọc lại được cùng hội thoại sau reload. |
| ChatGPT | Broker Windows dùng phiên ChatGPT đã liên kết để gọi `gpt-6.1-sol` ở mức `high`. Hai lượt qua Compose hoàn tất, nhận delta và lượt sau trả lại đúng mã thử của lượt đầu. Dùng hồ sơ OAuth có sẵn cho kịch bản này. |
| Hà Nội | Tra cứu từ Chat tạo thẻ mở hồ sơ có nguồn, chờ người có quyền duyệt. |
| Solver | PyBaMM 26.10.1.1 trên fixture Chen2020 LG M50 và OpenFOAM v2512 trên ca plane Poiseuille chạy qua Compose. Kết quả truy xuất theo lượt và revision, có SHA-256 đầu vào. PyBaMM đạt 3 kiểm tra số, OpenFOAM đạt 5. Cả hai thiếu xác nhận bằng số đo độc lập. |
| PostgreSQL | 90 kiểm thử Python đạt, 1 bỏ qua. Bao gồm xung đột revision, cô lập dự án, thu hồi phiên sau đổi mật khẩu, gửi lặp, phát lại sự kiện và từ chối lease cũ. |
| Nhập SQLite | Chạy preview và sao lưu, nhập bản sao 0.7.2 chứa 2 STEP và 2 kết quả solver. Số bản ghi và SHA-256 khớp, chạy lần hai trả `already_imported`. |
| Khôi phục | Khởi động lại PostgreSQL và worker. Tắt Redis vẫn xử lý lượt mới và đọc sự kiện theo cursor. Sao lưu và khôi phục được sang cơ sở dữ liệu tạm. |
| Dockview và cáp 40HC | Kéo Chat vào nhóm 3D, reload giữ vị trí, reset trả Chat sang phải. Ca cáp từ 2 m lên 3 m đạt p95 152,2 ms trên 24 lần đo trong lần dựng đầu và mở lại đúng r1. |

SHA-256 bộ cài Windows `df7c5ce01e4706162740ddebab82d0c5786c140d34824ed1923ece9c7daef423`.

Bài kiểm tra Windows chạy trên một máy với hai hồ sơ và gateway loopback. Còn cần đo trên hai máy thật qua LAN và kiểm luồng cấp quyền OAuth lần đầu trong tài khoản Studio mới. Bộ chọn công cụ hỗ trợ các lệnh trực tiếp và một tập ý định kỹ thuật, trong đó `/research tỉnh hoặc thành phố | loại công trình | quốc gia` nhận địa điểm ngoài các thành phố có sẵn. Nghiệp vụ phiên bản và kiểm tra fixture dùng dữ liệu kỹ thuật của Studio.
