"""Portable reference control for a simulated module, with a single source for both exports."""

import csv
import io


INPUTS = {
    "StartRequest": ("BOOL", "1", "PLC", "Yêu cầu khởi động"),
    "StopRequest": ("BOOL", "1", "PLC", "Yêu cầu dừng"),
    "ResetRequest": ("BOOL", "1", "PLC", "Xác nhận xóa lỗi"),
    "SensorValid": ("BOOL", "1", "BMS", "Cảm biến hợp lệ"),
    "CommunicationOk": ("BOOL", "1", "PLC", "Liên lạc còn hoạt động"),
    "BatteryPermissive": ("BOOL", "1", "BMS", "Giới hạn bảo vệ từ mô hình pin"),
    "RequestedPower": ("LREAL", "W", "EMS", "Yêu cầu công suất xả"),
    "DischargeLimit": ("LREAL", "W", "BMS", "Giới hạn công suất xả"),
    "CoolingRequest": ("BOOL", "1", "BMS", "Yêu cầu làm mát"),
}
OUTPUTS = {
    "State": ("INT", "1", "PLC", "0 Chờ, 1 Vận hành, 2 Lỗi"),
    "Contactor": ("BOOL", "1", "PLC", "Cho phép contactor mô phỏng"),
    "Cooling": ("BOOL", "1", "PLC", "Lệnh làm mát mô phỏng"),
    "Alarm": ("BOOL", "1", "PLC", "Lỗi được giữ đến khi reset"),
    "PowerCommand": ("LREAL", "W", "EMS", "Công suất đã giới hạn"),
}
# Priority is shared by the reference interpreter and ST generator.
TRANSITIONS = (
    (2, ("NOT Healthy",)),
    (0, ("State = 2", "ResetRequest", "NOT StartRequest")),
    (2, ("State = 2",)),
    (0, ("StopRequest",)),
    (1, ("StartRequest",)),
)


def step(state, signals):
    healthy = signals["SensorValid"] and signals["CommunicationOk"] and signals["BatteryPermissive"]
    flags = {**signals, "Healthy": healthy, "State = 2": state == 2}
    for target, conditions in TRANSITIONS:
        if all(not flags[term[4:]] if term.startswith("NOT ") else flags[term] for term in conditions):
            state = target
            break
    active = state == 1
    return {"State": state, "Contactor": active, "Cooling": state != 0 and signals["CoolingRequest"],
            "Alarm": state == 2, "PowerCommand": max(0, min(signals["RequestedPower"], signals["DischargeLimit"]))
            if active else 0.0}


def structured_text():
    lines = ["FUNCTION_BLOCK StudioReferenceControl", "VAR_INPUT"]
    lines.extend(f"    {name} : {kind};" for name, (kind, *_) in INPUTS.items())
    lines.extend(("END_VAR", "VAR_OUTPUT"))
    lines.extend(f"    {name} : {kind};" for name, (kind, *_) in OUTPUTS.items())
    lines.extend(("END_VAR", "VAR", "    Healthy : BOOL;", "END_VAR",
                  "Healthy := SensorValid AND CommunicationOk AND BatteryPermissive;"))
    for index, (target, conditions) in enumerate(TRANSITIONS):
        condition = " AND ".join(f"({part})" for part in conditions)
        lines.extend((f"{'ELSIF' if index else 'IF'} {condition} THEN", f"    State := {target};"))
    lines.extend(("END_IF;", "Contactor := State = 1;", "Cooling := (State <> 0) AND CoolingRequest;",
                  "Alarm := State = 2;", "IF Contactor THEN", "    PowerCommand := MAX(0.0, MIN(RequestedPower, DischargeLimit));",
                  "ELSE", "    PowerCommand := 0.0;", "END_IF;", "END_FUNCTION_BLOCK", ""))
    return "\n".join(lines)


def matlab_function():
    lines = ["function [next, contactor, cooling, alarm, power] = studio_reference_control(state, " + ", ".join(INPUTS) + ")",
             "next = state;", "Healthy = SensorValid && CommunicationOk && BatteryPermissive;"]
    for index, (target, conditions) in enumerate(TRANSITIONS):
        condition = " && ".join(f"({part.replace('NOT ', '~').replace('State = 2', 'state == 2')})" for part in conditions)
        lines.extend((f"{'elseif' if index else 'if'} {condition}", f"    next = {target};"))
    lines.extend(("end", "contactor = next == 1;", "cooling = next ~= 0 && CoolingRequest;", "alarm = next == 2;",
                  "power = 0.0;", "if contactor", "    power = max(0.0, min(RequestedPower, DischargeLimit));", "end", "end", ""))
    return "\n".join(lines)


def control_artifacts():
    default = dict.fromkeys(INPUTS, False) | {"SensorValid": True, "CommunicationOk": True,
        "BatteryPermissive": True, "RequestedPower": 10.0, "DischargeLimit": 5.0}
    vectors = [("Khởi động và giới hạn công suất", {"StartRequest": True}),
               ("Mất liên lạc", {"CommunicationOk": False}), ("Giữ lỗi", {}),
               ("Xóa lỗi khi đã an toàn", {"ResetRequest": True}), ("Khởi động lại", {"StartRequest": True}),
               ("Cảm biến lỗi", {"SensorValid": False, "CoolingRequest": True}),
               ("Xóa lỗi", {"ResetRequest": True}), ("Khởi động", {"StartRequest": True}),
               ("Dừng", {"StopRequest": True})]
    scenarios = []
    state = 0
    for label, overrides in vectors:
        signals = default | overrides
        expected = step(state, signals)
        scenarios.append({"label": label, "state": state, "inputs": signals, "expected": expected})
        state = expected["State"]
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(("Name", "Direction", "Type", "Unit", "Owner", "Description"))
    for direction, signals in (("input", INPUTS), ("output", OUTPUTS)):
        writer.writerows((name, direction, *spec) for name, spec in signals.items())
    return {"structuredText": structured_text(), "matlabFunction": matlab_function(), "ioCsv": table.getvalue(),
            "scenarios": scenarios}


def matlab_test():
    lines = []
    scenarios = control_artifacts()["scenarios"]
    lines.append("controlInputs = [")
    for time, item in enumerate(scenarios):
        lines.append(" ".join(map(str, (time, *[float(value) for value in item["inputs"].values()]))) + ";")
    lines.extend(("];", "controlExpected = ["))
    for item in scenarios:
        lines.append(" ".join(str(float(value)) for value in item["expected"].values()) + ";")
    lines.extend(("];", "controlScansChecked = bess_control_scan(controlInputs, controlExpected);"))
    return "\n".join(lines) + "\n"
