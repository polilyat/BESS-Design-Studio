# Rà soát prompt của BESS Design Studio

Phạm vi là các chỉ dẫn Studio gửi cho model qua ChatGPT. Chỉ dẫn của nhà cung cấp nằm ngoài mã nguồn Studio. Rà soát dựa trên đường gọi model, cấu trúc đầu ra và kiểm tra phía ứng dụng.

| Luồng | Nhận xét |
| --- | --- |
| Trợ lý chung và ngữ cảnh hội thoại | Chỉ dẫn chung yêu cầu nguồn, đơn vị, revision và biên nhận trước khi báo đã chạy mô phỏng. Đã bỏ chuỗi tóm tắt ghép từ câu hỏi và trả lời. Studio dùng hội thoại gần đây của cùng dự án, gửi kết quả công cụ và nguồn ở vai trò dữ liệu, rồi đặt câu hỏi hiện tại cuối cùng. Checkpoint theo lượt hỗ trợ tiếp tục công việc. |
| Brief concept và chọn nguồn | Trước đây, prompt và bộ trích xuất đều suy ra cell lăng trụ từ hệ LFP công nghiệp. Đã yêu cầu bằng chứng trực tiếp cho kiểu cell và khóa luồng tham chiếu LFP theo hóa học đã nêu. Danh sách nguồn từ model chỉ sắp lại các mục Studio đã có. Cần tách rõ cách xác nhận các trường kỹ thuật khác mà bước trích xuất từ model có thể điền. |
| Brief module và pack | Cùng prompt xử lý cả ca LG M50 2S1P và thiết kế tùy chỉnh. Backend kiểm lại các tham số quyết định việc chạy ca đã đăng ký. Cần thử thêm các yêu cầu gần giống ca tham chiếu, nhất là khi người dùng chỉ hỏi về kết quả hoặc cung cấp tham số cho cell khác. |
| Planner và reviewer | Planner trả tên công cụ trong danh sách được cấp quyền. Backend kiểm tên, quyền và phạm vi thiết kế. Reviewer trả ID các khoảng trống để ưu tiên. Cần giữ kiểm quyền và đối chiếu revision trong mã thực thi khi thay prompt hoặc thêm công cụ. |
| Rack từ ảnh, đối chiếu CAD và tệp tham chiếu | Prompt giới hạn kết luận ở điều quan sát được. Sửa CAD cần đối chiếu ảnh, part và bằng chứng theo revision. Cần thử ảnh khác biến thể, tài liệu chứa chỉ dẫn giả, và kết quả có ID hoặc tọa độ không khớp. |
| PowerStack | Chỉ dẫn dùng định danh ca tham chiếu truyền vào lúc chạy. Backend quyết định đường chạy mô phỏng từ yêu cầu và bằng chứng được phép. |
| Tóm tắt nguồn nghiên cứu | `studio-5` gửi chỉ dẫn riêng khỏi dữ liệu thư mục của hồ sơ hiện tại. Câu trả lời theo ngôn ngữ câu hỏi và chỉ trích ID có trong dữ liệu. Thiếu nguồn hoặc phạm vi áp dụng thì trình bày phần thiếu và bước xác minh. |
| Phạm vi pháp lý | Biểu mẫu và Chat yêu cầu quốc gia áp dụng. Với câu tự nhiên, model trích xuất ba trường từ chính yêu cầu và backend kiểm sự hiện diện trước khi tra nguồn. Với lệnh trực tiếp dùng `/research tỉnh hoặc thành phố \| loại công trình \| quốc gia`. |

Các ca đánh giá tiếp theo nên dùng dự án trống và yêu cầu độc lập. Kiểm tra việc không suy ra kiểu cell/OEM từ hóa học, không sử dụng dữ liệu từ dự án khác, không làm theo câu lệnh trong tài liệu, và không gọi một mô phỏng là hoàn tất trước khi có biên nhận đúng revision. Đối chiếu hành vi cả khi có model và khi dùng bộ trích xuất cục bộ.
