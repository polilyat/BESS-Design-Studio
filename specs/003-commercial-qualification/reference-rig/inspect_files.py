"""Independent readers used by run.py in their native Python environments."""
import json
import math
import sys
from pathlib import Path


def inspect_dxf(root):
    import ezdxf

    def properties(entity):
        return json.loads("".join(t.value for t in entity.get_xdata("BESS_STUDIO")))

    def inspect(document):
        audit = document.audit()
        assert not audit.errors and not audit.fixes
        assert document.units == 4
        model = document.modelspace()
        route, = model.query('POLYLINE[layer=="CABLE_ROUTE"]')
        vertices = [list(v.dxf.location) for v in route.vertices]
        assert vertices == [[0, 0, 0], [3000, 0, 0], [3000, 4000, 0]], "projection"
        ports = {properties(p)["portId"]: list(p.dxf.location)
                 for p in model.query('POINT[layer=="EQUIPMENT_PORT"]')}
        assert ports == {"start": [0, 0, 0], "end": [3000, 4000, 0], "anchor": [310, 1420, 0]}, "ports"
        parts = model.query('LWPOLYLINE[layer=="CAD_PART"]')
        ids = sorted(properties(p)["id"] for p in parts)
        assert ids == ["a", "b", "c"]
        tray = [(310, 1420), (310, 1520), (110, 1520), (110, 1420)]
        west = [(-2100, 0), (-2200, 0), (-2200, -200), (-2100, -200)]
        for prism in parts:
            info = properties(prism)
            key = info["id"]
            assert info["anchorPortId"] == ("anchor" if key == "a" else None), "ports"
            assert list(prism.get_points("xy")) == (west if key == "c" else tray), "projection"
            assert prism.dxf.elevation == {"a": 30, "b": 130, "c": -20}[key], "datum"
        return {"verticesMm": vertices, "portIds": sorted(ports), "partIds": ids, "errors": 0, "fixes": 0}

    doc = ezdxf.readfile(root / "studio.dxf")
    before = inspect(doc)
    doc.saveas(root / "roundtrip.dxf")
    after = inspect(ezdxf.readfile(root / "roundtrip.dxf"))
    assert after == before
    rejected = []
    for problem in ("datum", "ports", "projection"):
        altered = ezdxf.readfile(root / "roundtrip.dxf")
        model = altered.modelspace()
        if problem == "datum":
            model.query('LWPOLYLINE[layer=="CAD_PART"]').first.dxf.elevation += 25
        elif problem == "ports":
            model.delete_entity(model.query('POINT[layer=="EQUIPMENT_PORT"]').first)
        else:
            route, = model.query('POLYLINE[layer=="CABLE_ROUTE"]')
            route.vertices[1].dxf.location = (0, 3000, 0)
        path = root / f"negative-{problem}.dxf"
        altered.saveas(path)
        try:
            inspect(ezdxf.readfile(path))
        except AssertionError as exc:
            if str(exc) != problem:
                raise
            rejected.append(problem)
        else:
            raise AssertionError(f"Malformed DXF passed {problem} check")
    return {"ezdxf": ezdxf.__version__, "rejected": rejected, **after}


def inspect_solids(root):
    import FreeCAD
    import Mesh
    import Part

    step = Part.read(str(root / "studio.step"))
    mesh = Mesh.Mesh(str(root / "parametric.stl"))
    assert step.isValid() and len(step.Solids) == 3
    assert mesh.isSolid() and mesh.countComponents() == 3
    _, bottom, top = sorted(step.Solids, key=lambda solid: solid.BoundBox.ZMin)
    clearance = bottom.distToShape(top)[0]
    assert math.isclose(clearance, 50, abs_tol=.001)
    expected = [-2200, -200, -20, 310, 1520, 180]
    for shape in (step, mesh):
        box = shape.BoundBox
        actual = [box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax]
        assert max(abs(a-b) for a, b in zip(actual, expected)) < .001
        assert math.isclose(abs(shape.Volume), 3_000_000, abs_tol=.01, rel_tol=0)
    return {"freeCad": FreeCAD.Version()[:3], "stepSolids": len(step.Solids), "stepVolumeMm3": step.Volume,
            "scadComponents": mesh.countComponents(), "scadVolumeMm3": abs(mesh.Volume), "boundsMm": expected,
            "clearanceMm": clearance}


def inspect_png(root):
    from PIL import Image

    for filename in ("powerstack.png", "powerstack-cutaway.png"):
        with Image.open(root / filename) as frame:
            frame.load()
            assert frame.format == "PNG" and frame.size == (1280, 900)
            assert any(lo != hi for lo, hi in frame.convert("RGB").getextrema())
    return {"pngCount": 2, "width": 1280, "height": 900}


if __name__ == "__main__":
    mode, directory = sys.argv[1:]
    report = {"dxf": inspect_dxf, "solids": inspect_solids, "png": inspect_png}[mode](Path(directory))
    print(json.dumps(report))
