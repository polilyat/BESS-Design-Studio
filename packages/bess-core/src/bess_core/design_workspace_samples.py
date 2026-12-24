"""Optional, fictional training inputs for the An Phú two-frame desktop exercise."""
from .design_workspace import WorkspaceDesign


def an_phu(fixture):
    ready = fixture == "an-phu-ready"
    points = [(-420, 680), (2120, 680), (2120, -680), (1550, -680), (1550, -930)]
    electrical = "P02_DIEN_TU_TUYEN_DEN_TON_HAO.md §2–4, dien_phan_tu.csv B1 (8 phần tử); mô hình 400 A."
    return WorkspaceDesign.model_validate({
        "name": "An Phú · " + ("đủ hồ sơ mẫu" if ready else "thiếu ca nóng"),
        "caseId": "AP-NH-MAU-01", "timeZone": "UTC+07:00",
        "scope": "Diễn tập B0 → B1 · số giả định P02. Duyệt nội bộ cho bộ mẫu; chưa xác minh thiết kế hiện trường.",
        "equipment": [{"id": "R3", "ports": [{"id": "R3.DC+", "xMm": -420, "yMm": 680},
                                             {"id": "R3.DC-", "xMm": -420, "yMm": 360}]},
                      {"id": "PCS-01", "ports": [{"id": "PCS-01.DC+", "xMm": 1550, "yMm": -1050},
                                                 {"id": "PCS-01.DC-", "xMm": 1250, "yMm": -1050}]}],
        "routes": [{"id": "AP-CBL-017", "expectedFromPortId": "R3.DC+", "expectedToPortId": "PCS-01.DC+",
                    "fromPortId": "R3.DC+", "toPortId": "", "points": [{"xMm": x, "yMm": y} for x, y in points],
                    "baseLengthM": 28, "referenceGeometryMm": 4720, "returnLengthM": 27, "tailMm": 120,
                    "currentA": 400, "temperatureC": 60, "conductorMilliohmPerM": .075, "referenceTemperatureC": 20,
                    "temperatureCoefficientPerK": .004, "fixedMilliohm": .280,
                    "ampacityExclusion": "Phạm vi diễn tập P02 chỉ đối chiếu sụt áp và tổn hao. Chọn tiết diện cáp cần hồ sơ lắp đặt riêng.",
                    "source": electrical, "boundary": "Vòng R3 → PCS-01 → R3, 2 dây lõi 60 °C + 4 tiếp xúc"}],
        "cells": [{"id": c, "groupId": "R3"} for c in ("C04", "C07", "C10", "C12")],
        "referenceCircuits": [{"id": "A", "routeId": "AP-CBL-017", "lengthM": 18, "returnLengthM": 17,
                               "currentA": 400, "temperatureC": 60, "conductorMilliohmPerM": .075,
                               "referenceTemperatureC": 20, "temperatureCoefficientPerK": .004,
                               "fixedMilliohm": .280, "source": "dien_phan_tu.csv A · 8 phần tử"}],
        "frameCoverage": "reported-group-extrema",
        "thermalDataKind": "synthetic",
        "requiredEvidenceIds": ["AP-THM-01", "AP-HOT"],
        "frames": [{"time": "15:40", "temperatures": {"C12": 43.1, "C04": 39.3}},
                   {"time": "17:05", "temperatures": {"C10": 42.6, "C07": 37.9}}],
        "thermalSource": "nhiet_khung_cell.csv: AP-THM-01 · AN_PHU_SO_LIEU_AB.xlsx, Cap_Nhiet!A15:E16",
        "thermalBoundary": "R3 · hai khung cực trị cung cấp; loại nhiệt độ cell chưa xác định",
        "profileId": "wide" if ready else "strict",
        "profiles": [{"id": key, "maxC": peak, "maxDeltaK": spread, "version": "P01",
                      "source": "AN_PHU_DIEN_TAP_DESKTOP.md §3 · ngưỡng diễn tập, không phải chuẩn OEM"}
                     for key, peak, spread in (("strict", 42, 4), ("wide", 45, 5))],
        "evidence": [{"id": "AP-THM-01", "label": "Hai khung nhiệt mẫu", "available": True,
                      "source": "nhiet_khung_cell.csv: AP-THM-01, 4 giá trị/2 khung"},
                     {"id": "AP-HOT", "label": "Bằng chứng ca nóng", "available": ready,
                      "source": "Phiếu nghiệm thu giả định READY · chỉ cho diễn tập" if ready else ""}],
    })
