"""Reference fixtures exposed by project solver jobs."""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ReferenceCase:
    title: str
    engine: str
    fixture_id: str
    boundary: str
    axis: str


CASES = {
    "illustrative": ReferenceCase("Kết quả mẫu · chưa chạy solver", "simscape", "illustrative-thermal",
                                  "Cặp cell mô phỏng giao diện", "Thời gian từ đầu ca (s)"),
    "simscape": ReferenceCase("Simscape · mạng nhiệt ba cell", "simscape", "simscape-three-pouch-thermal",
                              "Mạng nhiệt mẫu ba cell", "Thời gian từ khi cấp nhiệt (s)"),
    "openfoam": ReferenceCase("OpenFOAM · kênh phẳng Poiseuille", "openfoam", "plane-poiseuille",
                              "Dòng chảy ổn định trong kênh phẳng", "Tọa độ qua khe (m)"),
    "scipy-thermal": ReferenceCase("SciPy · truyền nhiệt khối hộp", "scipy", "scipy-thermal",
                                   "Khối hộp tham chiếu với điều kiện biên nhiệt cố định", "Số nút lưới"),
    "scipy-structural": ReferenceCase("SciPy · biến dạng khối hộp", "scipy", "scipy-structural",
                                      "Đàn hồi tĩnh tuyến tính trên khối hộp tham chiếu", "Số nút lưới"),
    "scipy-3cell": ReferenceCase("SciPy · mạng nhiệt ba cell", "scipy", "scipy-3cell",
                                 "Ba nút nhiệt với tải tham chiếu", "Thời gian từ khi cấp nhiệt (s)"),
    "scipy-coldplate": ReferenceCase("SciPy · tấm làm mát", "scipy", "scipy-coldplate",
                                     "Hai cell và tấm làm mát tham chiếu", "Thời gian từ khi cấp nhiệt (s)"),
    "scipy-64s1p": ReferenceCase("SciPy · mô-đun 64S1P", "scipy", "scipy-64s1p",
                                 "Mô hình tham chiếu gồm 64 cell nối tiếp", "Thời gian từ đầu ca (s)"),
    "ngspice-3s2p": ReferenceCase("ngspice · mạch 3S2P", "ngspice", "ngspice-3s2p",
                                  "Mạch tương đương 3S2P tham chiếu", "Thời gian từ đầu ca (s)"),
    "ngspice-4s2p": ReferenceCase("ngspice · mạch 4S2P", "ngspice", "ngspice-4s2p",
                                  "Mạch tương đương 4S2P tham chiếu", "Thời gian từ đầu ca (s)"),
    "pybamm-2s1p": ReferenceCase("PyBaMM · hai cell 2S1P", "pybamm", "pybamm-2s1p",
                                 "Hai cell nối tiếp theo cấu hình tham chiếu", "Thời gian từ đầu ca (s)"),
    "ngspice-openfoam": ReferenceCase("ngspice → OpenFOAM · tải nhiệt 3S2P", "ngspice-openfoam", "ngspice-openfoam",
                                      "Công suất nhiệt từ mạch 3S2P truyền sang ca CFD tham chiếu", "Trục của từng chuỗi kết quả"),
}
REGISTERED_CASES = (*CASES, "import")
CaseId = Literal[*REGISTERED_CASES]
