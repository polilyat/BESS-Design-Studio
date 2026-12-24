"""Result fields shared by the fixed local solver cases."""


def metric(label, value, unit):
    return {"label": label, "value": float(value), "unit": unit}


def check(key, label, passed, detail):
    status = "insufficient" if passed is None else "pass" if passed else "fail"
    return {"id": key, "label": label, "status": status, "detail": detail}


def series(key, label, xs, ys, x_unit, y_unit):
    return {"id": key, "label": label, "xUnit": x_unit, "yUnit": y_unit,
            "points": [[float(x), float(y)] for x, y in zip(xs, ys, strict=True)]}


def source(title, url):
    return {"title": title, "url": url}
