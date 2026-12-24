# Worker rời cho lượt tính dự án

Hồ sơ cá nhân dùng worker trong tiến trình Studio. Máy chủ mặc định giữ chế độ inline để hỗ trợ cài đặt hiện có. Đặt BESS_WORKSPACE_SOLVER_QUEUE=external trên API và các worker trong triển khai dùng chung. Chạy migration trước khi khởi động. Trong Compose, `agent-worker` nhận ca minh họa và kiểm tệp nhập. Profile `cell-research` bật `pybamm-worker` cho năm ca SciPy, hai ca ngspice và PyBaMM 2S1P. Profile `solvers` bật `openfoam-worker` cho Poiseuille và ca truyền tải nhiệt ngspice → OpenFOAM. Mỗi worker kiểm công cụ trên máy lúc khởi động trước khi nhận ca. Khi nâng cấp, worker mới kiểm các tệp nhập mang mã solver SciPy, ngspice hoặc ngspice–OpenFOAM qua một loại phiếu riêng. Máy có MATLAB/Simscape Battery có thể chạy tiến trình chuyên biệt với lệnh python -m bess_core.server workspace-solver-worker --cases simscape. Ca thực nghiệm, quyền giấy phép và phiên bản engine phải kiểm riêng.

Bản ghi job và phiếu PostgreSQL được ghi cùng giao dịch. Worker giành một phiếu bằng SKIP LOCKED và ghi cùng workerId trong biên nhận. API không chạy solver trong chế độ external. Hủy giữ trạng thái có thẩm quyền trong hồ sơ dự án. Một worker khác đọc lịch hết hạn và đóng phiếu nếu tiến trình cũ mất kết nối. Phiếu quá hạn giữ workerId cũ khi đã bắt đầu. Retry cấp ID mới, giữ retryOf và rootRunId. Phiên bản thiết kế/CAD và kết quả lịch sử vẫn theo hợp đồng v1. Quyền người yêu cầu được kiểm lại lúc worker nhận ca.

Trên Linux có OpenFOAM v2512, nạp môi trường OpenFOAM trước khi khởi động worker. Ca Poiseuille chạy ba lưới bằng `blockMesh`, `checkMesh`, `simpleFoam` và `postProcess`. Worker cũng hỗ trợ launcher `/openfoam/run` hoặc ảnh Docker Poiseuille đã cài sẵn. Ca ghép cần ngspice CLI cùng `buoyantBoussinesqSimpleFoam`, `blockMesh`, `checkMesh` và `postProcess`. Process của API không nhận quyền Docker qua API Studio. Worker OCI có thể dùng OpenFOAM cài trong chính container. Fixture Poiseuille và mạng nhiệt ba cell có phạm vi tham chiếu riêng. Ca solver theo hình học, tải và thiết bị công trình vẫn cần hợp đồng, dữ liệu và benchmark phù hợp trước khi mở claim thương mại.


Kiểm tra đường chạy từ trình duyệt bằng Python có Playwright, sau khi build desktop và nạp môi trường có OpenSCAD cùng các solver bên trên.

```sh
python3 specs/003-commercial-qualification/smoke-portable-jobs.py \
  --assets apps/desktop/dist --core-python packages/bess-core/.venv/bin/python \
  --chromium /usr/bin/chromium --output-dir evidence/portable
```

Mỗi lượt thành công lưu `inputSha256`, mã fixture, phiên bản solver và phiên bản thiết kế/CAD. Script đối chiếu chín tệp JSON tải qua giao diện với manifest của từng lượt rồi kiểm thể tích, kích thước và vị trí khối lắp trong tệp OpenSCAD.
