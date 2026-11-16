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
