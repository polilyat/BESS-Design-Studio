"""Recognize explicit chat commands to run the registered cooling solver."""

import re


RUN = re.compile(r"^(?:hay\s+)?(?:chay|mo phong|run|simulate)\b")
COOLING = re.compile(r"\b(?:lam mat|cooling)\b")
AIR = re.compile(r"\b(?:gio|khong khi|air)\b")
WATER = re.compile(r"\b(?:nuoc|chat long|water|liquid)\b")
DECIMAL = r"(?<![\d.,])(-?\d{1,8}(?:[.,]\d{1,8})?)"
INLET_SPEED = re.compile(rf"{DECIMAL}\s*m/s\b")
TEMPERATURE = re.compile(rf"{DECIMAL}\s*°\s*c\b")
HEAT = re.compile(rf"{DECIMAL}\s*w\b")
PER_CELL_HEAT = re.compile(rf"{DECIMAL}\s*w\s*(?:/\s*(?:cell|pin)\b|(?:moi|per)\s+(?:cell|pin)\b)")


def cooling_command(folded_text: str) -> str | None:
    text = folded_text.strip()
    if re.match(r"^/lam-mat(?:\s|$)", text):
        return text
    if not RUN.match(text) or not COOLING.search(text):
        return None
    air, water = bool(AIR.search(text)), bool(WATER.search(text))
    speed, temperature, heat = INLET_SPEED.findall(text), TEMPERATURE.findall(text), HEAT.findall(text)
    per_cell_heat = PER_CELL_HEAT.findall(text)
    if air == water or len(speed) != 1 or len(temperature) != 1 or heat != per_cell_heat or len(heat) > 1:
        return "/lam-mat"
    mode = "gio" if air else "nuoc"
    return " ".join(["/lam-mat", mode, *(value.replace(",", ".") for value in speed + temperature + heat)])
