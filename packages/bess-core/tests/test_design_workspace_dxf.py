import csv
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import subprocess
from xml.etree import ElementTree

import pytest

from bess_core.models import DesignError
from bess_core.storage.design_workspace import DesignWorkspace


def entities(path):
    lines = path.read_bytes().decode("ascii").splitlines()
    pairs = [(int(code), value) for code, value in zip(lines[::2], lines[1::2], strict=True)]
    assert ((9, "$INSUNITS"), (70, "4")) in list(zip(pairs, pairs[1:]))
    rows = []
    for code, value in pairs[pairs.index((2, "ENTITIES")) + 1:]:
        if code == 0:
            if value == "ENDSEC":
                break
            rows.append({"kind": value})
        else:
            rows[-1].setdefault(code, []).append(value)
    for row in rows:
        row["layer"] = row[8][0]
        if 10 in row and 20 in row:
            row["xy"] = list(zip(map(float, row[10]), map(float, row[20]), strict=True))
        if 1001 in row:
            assert row[1001] == ["BESS_STUDIO"]
            row["data"] = json.loads("".join(row[1000]))
    return rows


def export(api, revision, path):
    file = api("export_design_workspace", {"format": "dxf", "expectedRevision": revision})
    assert file["filename"].endswith(f"-r{revision}.dxf")
    path.write_bytes(file["content"].encode("ascii"))
    return entities(path)


def one(rows, layer):
    result = [r for r in rows if r["layer"] == layer]
    assert len(result) == 1
    return result[0]


def test_dxf_wcs_extents_cover_rotated_prism_xyz_route_and_annotations(tmp_path):
    api = DesignWorkspace(tmp_path / "framing.sqlite", "surveyed-plant").dispatch
    design = api("get_design_workspace", {})["design"]
    design.update(
        equipment=[{"id": "BAT", "ports": [{"id": "P1", "xMm": 1000, "yMm": -1720, "zMm": 70}]},
                   {"id": "PCS", "ports": [{"id": "P2", "xMm": 2000, "yMm": -1720, "zMm": 70}]}],
        routes=[{"id": "feed", "expectedFromPortId": "P1", "expectedToPortId": "P2",
                 "fromPortId": "P1", "toPortId": "P2", "dimensionIntent": "xyz",
                 "points": [{"xMm": 1000, "yMm": -1720, "zMm": 70},
                            {"xMm": 1500, "yMm": -1470, "zMm": 125},
                            {"xMm": 2000, "yMm": -1720, "zMm": 70}],
                 "referenceGeometryMm": 1000, "baseLengthM": 1, "currentA": 20,
                 "temperatureC": 20, "conductorMilliohmPerM": 1,
                 "fixedMilliohm": 0, "source": "Surveyed endpoints"}],
        cadModel={"definitions": [{"id": "cabinet", "kind": "part", "label": "Cabinet", "sizeMm": [1300, 400, 350]}],
                  "instances": [{"id": "cab-a", "definitionId": "cabinet",
                                 "positionMm": [1900, -1400, -90], "yawDeg": 30}]},
    )
    saved = api("save_design_workspace", {"expectedRevision": 0, "design": design})
    path = tmp_path / "framed.dxf"
    rows = export(api, saved["revision"], path)
    raw = path.read_bytes().decode("ascii").splitlines()
    header = list(zip(map(int, raw[::2]), raw[1::2], strict=True))

    def extent(key):
        at = header.index((9, key)) + 1
        codes, values = zip(*header[at:at + 3], strict=True)
        assert codes == (10, 20, 30)
        return tuple(map(float, values))

    lower, upper = extent("$EXTMIN"), extent("$EXTMAX")
    assert lower[0] > 0
    assert (lower[2], upper[2]) == (-90, 260)
    prism = one(rows, "CAD_PART")
    assert prism["data"]["id"] == "cab-a" and prism["data"]["worldYawDeg"] == 30
    assert max(x for x, _ in prism["xy"]) > 2000
    assert upper[0] >= max(x for x, _ in prism["xy"])
    vertices = [row for row in rows if row["layer"] == "CABLE_ROUTE" and row["kind"] == "VERTEX"]
    assert [(row["xy"][0], float(row[30][0])) for row in vertices] == [
        ((1000, -1720), 70), ((1500, -1470), 125), ((2000, -1720), 70)]
    for text in (row for row in rows if row["kind"] == "TEXT"):
        (x, y), = text["xy"]
        height = float(text[40][0])
        assert lower[0] < x < upper[0] and lower[1] < y < upper[1]
        assert lower[1] <= y - height / 2 and upper[1] >= y + height
    title = next(row for row in rows if row["layer"] == "PROJECT_INFO" and "data" in row)
    assert title["data"]["projectId"] == saved["projectId"]
    assert title["data"]["cadRevision"] == saved["cadRevision"] and title["data"]["units"] == "mm"


def test_surveyed_prism_drawing_bom_clearance_and_source_match_saved_revision(tmp_path):
    call = DesignWorkspace(tmp_path/"layout.db", "workshop").dispatch
    sheet = {"filename":"field.csv", "sourceVersion":"QA1", "csvText":"e,p,x,y,u\nCabinet,Ref,30,40,cm",
             "siteSurvey":{"coordinateBasis":"G1"}, "expectedRevision":0,
             "mapping":dict(zip(("equipmentId","portId","x","y","unit"),"epxyu"))}
    imported = call("commit_design_survey", sheet)
    design = imported["design"]
    design["equipment"][0]["ports"][0]["xMm"] = 350
    design["cadModel"] = {"definitions":[{"id":"unit","kind":"part","label":"=QA enclosure",
                              "source":"Drawing Rev 2","sizeMm":[100,200,50]}],
                          "instances":[{"id":"cab-a","definitionId":"unit","positionMm":[0,0,10],"yawDeg":90,"anchorPortId":"Ref"},
                                       {"id":"cab-b","definitionId":"unit","positionMm":[380,400,100],"yawDeg":0}]}
    saved = call("save_design_workspace", {"expectedRevision":1, "design":design})
    rev = saved["revision"]
    rows = export(call, rev, tmp_path/"cad.dxf")
    port = one(rows, "EQUIPMENT_PORT_XY_ONLY")
    assert port["data"]["zMm"] is None and port["data"]["projectionOf"] == "EQUIPMENT_PORT"
    history = port["data"]["lastSurveyObservation"]
    assert port["xy"] == [(350,400)] and history["xMm"] == 300 and history["unit"] == "cm"
    assert history["sha256"] == imported["surveyImports"][0]["sha256"]
    assert history["sha256"] in call("export_design_workspace",{"expectedRevision":rev,"format":"html"})["content"]
    shape = next(r for r in rows if r["layer"] == "CAD_PART" and r["data"]["id"] == "cab-a")
    assert shape["xy"] == [(350,400),(350,500),(150,500),(150,400)]
    assert shape[70] == ["1"] and list(map(float, shape[38] + shape[39])) == [10,50]
    assert shape["data"]["worldYawDeg"] == 90 and shape["data"]["anchorPortId"] == "Ref"
    pair = {"expectedRevision":rev,"firstId":"cab-a","secondId":"cab-b"}
    gap = call("measure_design_cad_clearance", pair, "reader", "viewer")
    assert (gap["horizontalMm"],gap["verticalMm"],gap["distanceMm"],gap["clash"]) == (30,40,50,False)
    assert gap["cadRevision"] == saved["cadRevision"] and call("get_design_workspace",{}) == saved
    with pytest.raises(DesignError, match="hai cấu kiện"):
        call("measure_design_cad_clearance", pair | {"secondId":"cab-a"})
    with pytest.raises(DesignError):
        call("measure_design_cad_clearance", pair | {"expectedRevision":1})
    bill = call("export_design_workspace", {"expectedRevision":rev,"format":"bom-csv"})
    assert bill["filename"].endswith("-r2-BOM.csv")
    item, = csv.DictReader(StringIO(bill["content"]))
    assert item["projectId"] == "workshop" and int(item["cadRevision"]) == saved["cadRevision"]
    assert item["label"] == "'=QA enclosure" and item["source"] == "Drawing Rev 2"
    assert int(item["quantity"]) == 2 and json.loads(item["instanceIdsJson"]) == ["cab-a","cab-b"]


def test_generic_plan_export_matches_actual_endpoints_and_revision(tmp_path):
    api = DesignWorkspace(tmp_path / "layout.db", "project-plant").dispatch
    initial = api("import_design_fixture", {"expectedRevision": 0, "fixture": "an-phu-ready"})
    open_route = export(api, 1, tmp_path / "open.dxf")
    assert one(open_route, "CABLE_ROUTE")["xy"][-1] == (1550, -930)
    issue = next(r for r in open_route if r["layer"] == "ERC_ISSUE" and r["kind"] == "POINT")
    assert issue["data"] == {"routeId": "AP-CBL-017", "end": "to", "expectedPortId": "PCS-01.DC+", "actualPortId": ""}
    design = initial["design"]
    design["routes"][0]["toPortId"] = "PCS-01.DC+"
    api("save_design_workspace", {"expectedRevision": 1, "design": design})
    rows = export(api, 2, tmp_path / "connected.dxf")
    assert one(rows, "CABLE_ROUTE")["xy"] == [(-420,680),(2120,680),(2120,-680),(1550,-680),(1550,-930),(1550,-1050)]
    assert not any(r["layer"] == "ERC_ISSUE" for r in rows)
    assert len([r for r in rows if r["layer"] == "ROUTE_ANCHOR"]) == 5
    assert len([r for r in rows if r["layer"] == "EQUIPMENT_PORT"]) == 4
    with pytest.raises(DesignError) as error:
        export(api, 1, tmp_path / "old.dxf")
    assert error.value.code == "revision_conflict"

    other = DesignWorkspace(tmp_path / "other.db", "nhà-máy").dispatch
    design = other("get_design_workspace", {})["design"]
    design.update(equipment=[{"id":"IN","ports":[{"id":"P1","xMm":12,"yMm":24}]},
                             {"id":"OUT","ports":[{"id":"P2","xMm":35,"yMm":50}]}],
                  routes=[{"id":"AUX-2","expectedFromPortId":"P1","expectedToPortId":"P2","fromPortId":"P1","toPortId":"P2",
                           "points":[{"xMm":12,"yMm":24},{"xMm":12,"yMm":50}],"referenceGeometryMm":26,
                           "baseLengthM":1,"currentA":3,"temperatureC":20,"conductorMilliohmPerM":1,"fixedMilliohm":0,
                           "source":"Site input"}])
    saved = other("save_design_workspace", {"expectedRevision":0,"design":design})
    rows = export(other, 1, tmp_path / "other.dxf")
    assert one(rows, "CABLE_ROUTE")["xy"] == [(12,24),(12,50),(35,50)]
    meta = next(r["data"] for r in rows if r["layer"]=="PROJECT_INFO" and "data" in r)
    assert all(meta[k] == saved[k] for k in ("projectId","revision","designRevision","cadRevision"))
    assert meta["units"]=="mm" and meta["plane"]=="XY" and meta["projectId"]=="nhà-máy"
    assert "AP-CBL-017" not in (tmp_path / "other.dxf").read_text("ascii")


def test_dxf_reader_can_distinguish_measured_zero_from_unknown_without_xdata(tmp_path):
    call = DesignWorkspace(tmp_path/"survey.sqlite", "elevations").dispatch
    survey = {"expectedRevision":0,"filename":"elevations.csv","sourceVersion":"1",
              "csvText":"e,p,x,y,z,u\nA,measured,1,2,0,m\nA,unknown,3,4,,m",
              "mapping":{"equipmentId":"e","portId":"p","x":"x","y":"y","z":"z","unit":"u"}}
    rev = call("commit_design_survey",survey)["revision"]
    data = export(call,rev,tmp_path/"points.dxf")
    measured,unknown = one(data,"EQUIPMENT_PORT"),one(data,"EQUIPMENT_PORT_XY_ONLY")
    assert measured["xy"]==[(1000,2000)] and float(measured[30][0])==0
    assert unknown["xy"]==[(3000,4000)] and unknown["data"]["zMm"] is None
    assert any("XY ONLY - Z UNKNOWN" in row.get(1,[""])[0] for row in data)


def test_installed_draw_importer_reads_route_vertices(tmp_path):
    draw = shutil.which("soffice") or shutil.which("soffice.com")
    if not draw:
        system = Path("C:/Program Files/LibreOffice/program/soffice.com")
        if not system.is_file():
            pytest.skip("LibreOffice Draw unavailable")
        draw = str(system)
    api = DesignWorkspace(tmp_path / "cad.sqlite", "cad-check").dispatch
    design = api("import_design_fixture", {"expectedRevision":0, "fixture":"an-phu-ready"})["design"]
    design["routes"][0]["toPortId"] = "PCS-01.DC+"
    api("save_design_workspace", {"expectedRevision":1,"design":design})
    drawing = tmp_path / "plan.dxf"
    expected = one(export(api, 2, drawing), "CABLE_ROUTE")["xy"]
    subprocess.run([draw, "-env:UserInstallation=" + (tmp_path/"draw-profile").as_uri(), "--headless",
                    "--convert-to", "svg", "--outdir", str(tmp_path), str(drawing)],
                   check=True, capture_output=True, timeout=45)
    svg = ElementTree.parse(tmp_path/"plan.svg")
    assert "AP-CBL-017" in "".join(svg.getroot().itertext())
    line = next(p for p in svg.iter("{http://www.w3.org/2000/svg}path") if p.get("stroke") == "rgb(0,0,255)")
    # Draw scales/centres DXF to its page and flips Y. Check its imported geometry against each saved point.
    vertices = [(int(x),int(y)) for x,y in re.findall(r"(-?\d+),(-?\d+)", line.attrib["d"])]
    assert len(vertices)==len(expected)
    scale = (vertices[1][0]-vertices[0][0])/(expected[1][0]-expected[0][0])
    assert scale>0
    for (x,y),(px,py) in zip(expected,vertices,strict=True):
        assert abs((x-expected[0][0])*scale - (px-vertices[0][0])) <= 1.1
        assert abs((y-expected[0][1])*scale + (py-vertices[0][1])) <= 1.1


def test_dxf_symbol_records_have_unique_handles_and_table_owners(tmp_path):
    api = DesignWorkspace(tmp_path / "tables.sqlite", "qa").dispatch
    lines = api("export_design_workspace", {"format": "dxf", "expectedRevision": 0})["content"].splitlines()
    tags = list(zip(map(int, lines[::2]), lines[1::2], strict=True))
    records = []
    for code, value in tags[tags.index((2, "TABLES")) + 1:]:
        if code == 0:
            if value == "ENDSEC":
                break
            records.append({0: value})
        else:
            records[-1][code] = value
    handles = []
    for record in records:
        if record[0] == "ENDTAB":
            continue
        handles.append(record[5])
        if record[0] == "TABLE":
            assert record[330] == "0"
            table = record[5]
        else:
            assert record[330] == table
    assert len(set(handles)) == len(handles)
