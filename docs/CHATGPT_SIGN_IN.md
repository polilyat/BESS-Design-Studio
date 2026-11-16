# Sign in with ChatGPT trong BESS Design Studio

Desktop Windows chỉ bắt đầu đăng nhập khi người dùng chọn **Continue with
ChatGPT**. Ứng dụng mở trình duyệt hệ thống và dùng một cổng IPv4 loopback tạm
thời cho OAuth. Mỗi bản cài tạo một ID máy chủ ổn định. OpenAI cấp client ID
trong lần đăng ký đầu tiên. Luồng này không yêu cầu client secret, API key,
URL repo hoặc thư mục Git. OpenAI quyết định loại ứng dụng, tài khoản, gói,
workspace và hạn mức nào đủ điều kiện. [Quickstart](https://developers.openai.com/siwc/quickstart) ·
[Đăng ký và đăng nhập](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)

Sidecar Python trao đổi code với PKCE, kiểm state, nonce, chữ ký RS256,
issuer, audience và thời hạn. Windows DPAPI mã hóa hồ sơ cục bộ theo tài
khoản Windows. Access token, refresh token và ID token chỉ tồn tại trong
tiến trình Python và hồ sơ mã hóa. Đăng xuất dừng yêu cầu mới, xóa thông tin
xác thực và thu hồi refresh token trong tác vụ nền. Ứng dụng báo nếu chưa
xác nhận được việc thu hồi từ OpenAI. [Tài khoản và phiên](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)

Đăng nhập để nhận danh tính và cho phép dùng quyền gói là hai cấp quyền.
Khi người dùng bật tóm tắt ChatGPT cho một lượt nghiên cứu, chỉ bản ghi thư
mục của nguồn chính thức đã lưu được gửi. Địa điểm dự án, trích đoạn, tệp và
dữ liệu thiết kế được giữ tại máy. Sidecar lấy danh mục model của tài khoản,
chọn model khả dụng đầu tiên theo thứ tự OpenAI trả về và đọc stream với
`store: false` và `stream: true`. Tóm tắt chỉ được ghi khi OpenAI báo
`response.completed`. Tóm tắt dùng để đọc hồ sơ nguồn và không thay cho kết
luận áp dụng quy chuẩn hay đánh giá kỹ thuật. [Model và suy luận](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

Trong **Chat dự án**, dán ảnh hoặc liên kết vào ô nhập. Dùng nút kẹp giấy
hoặc kéo tệp vào ô nhập để gửi ảnh, PDF, DOCX, văn bản UTF-8 (TXT, Markdown,
CSV, JSON) và video (MP4, MOV, WebM). Mỗi lượt nhận tối đa 4 tệp, 20 MiB
mỗi tệp và 25 MiB tổng cộng. Tệp gửi được lưu trong PostgreSQL của Studio
theo lượt; người có quyền xem dự án thấy tên và dấu vết tệp trong lịch sử.

Worker Windows của người gửi chuẩn bị tài liệu cho model đã chọn. Ảnh và
PDF được gửi trực tiếp làm đầu vào; DOCX và tệp văn bản được trích văn bản.
Nếu có `ffmpeg` và `ffprobe` trong `PATH`, Studio trích tối đa 4 khung hình
có mốc thời gian từ mỗi video. Chưa có phiên âm. Studio đọc tối đa hai trang
HTML hoặc văn bản tại địa chỉ HTTPS công khai; với PDF, hãy đính kèm tệp.
Lượt tiếp theo dùng câu trả lời trong hội thoại; để phân tích lại tệp gốc,
hãy đính kèm lại hoặc dùng **Thử lại** cho lượt chưa thành công.
[Giới hạn đầu vào của Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)

Triển khai Python đối chiếu mẫu desktop và ranh giới lưu trữ của DevKit.
`@siwc/local` là package Node riêng tư, cần runtime Node và bộ lưu khóa do
ứng dụng cấp. Giấy phép mã DevKit chỉ cấp quyền phi thương mại theo định
nghĩa riêng của giấy phép. BESS dùng giao thức công khai với DPAPI có sẵn,
không đóng gói mã nguồn DevKit. [DevKit và giấy phép](https://github.com/openai/sign-in-with-chatgpt-devkit)

## Kiểm tra

Chạy kiểm thử từ `packages/bess-core` với
`uv run --locked --group build pytest -q tests/test_chatgpt.py`. Bộ kiểm thử
dùng DPAPI và loopback thật trên Windows, khóa ký tổng hợp và phản hồi OpenAI
giả lập.

Để nghiệm thu tài khoản thật, mở desktop và chọn **Continue with ChatGPT**,
tự chọn tài khoản và chấp thuận trong trình duyệt, kiểm tra trạng thái quyền
gói rồi yêu cầu tóm tắt một hồ sơ có nguồn chính thức. Sau khi thử, đăng xuất
và kiểm tra trạng thái thu hồi. Kiểm thử tự động không chứng minh tài khoản
hoặc bản phát hành cụ thể có quyền gọi model.
