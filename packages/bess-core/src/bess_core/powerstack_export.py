"""Neutral STEP and 3D viewport artifacts built from the same reference solids."""

from math import pi

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
from OCP.IFSelect import IFSelect_RetDone
from OCP.Message import Message, Message_PrinterOStream
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFDoc import XCAFDoc_DocumentTool

from .cad_geometry import mesh
from .powerstack_verify import _local_solids, _move


def detailed_meshes(snapshot):
    """Produce exact procedural meshes; tessellate each distinct local solid once."""
    parts = [part for part in snapshot.parts if part.cad]
    shapes, keys, invalid = _local_solids(parts)
    if invalid:
        raise ValueError(f"Không tạo được hình học CAD cho {invalid[0]}.")
    meshes = []
    tessellations = {key: mesh(shape) for key, shape in shapes.items()}
    for part in parts:
        local = tessellations[keys[part.id]]
        positions = [round(value + part.position[i % 3], 8) for i, value in enumerate(local["positions"])]
        meshes.append({"partId": part.id, "positions": positions, "indices": local["indices"]})
    return {"revisionId": snapshot.revision_id, "cadVersion": 0, "assets": [], "meshes": meshes,
            "projections": {view: {} for view in ("front", "top", "right")}, "issues": [],
            "checkedPairs": 0, "candidatePairs": 0, "cadPairs": 0, "contacts": 0}


def neutral_step(design, output, pack_id=None):
    """Write named mechanical CAD solids in millimetres and Z up, for FreeCAD or inspection."""
    from .powerstack_pack import PACKS

    if pack_id is not None and pack_id not in PACKS:
        raise ValueError("Unknown PowerStack PACK ID.")
    parts = [part for part in design.parts if part.cad and part.kind != "coolant-channel"
             and (pack_id is None or part.id.startswith(f"{pack_id}-"))]
    solids, keys, invalid = _local_solids(parts)
    if not parts or invalid:
        raise ValueError("STEP export requires valid mechanical geometry.")
    write_solids(((part.id, _move(solids[keys[part.id]], part.position)) for part in parts), output)


def write_solids(parts, output):
    """Write named Y-up solids to an exchange file in millimetres and Z up."""
    rotate = gp_Trsf()
    rotate.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), pi / 2)
    document = TDocStd_Document(TCollection_ExtendedString("BESS Design Studio"))
    tool = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    for part_id, placed in parts:
        shape = BRepBuilderAPI_Transform(placed, rotate, False).Shape()
        label = tool.AddShape(shape, False)
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(part_id))
    Message.DefaultMessenger_s().RemovePrinters(Message_PrinterOStream.get_type_descriptor_s())
    writer = STEPCAFControl_Writer()
    if not writer.Transfer(document) or writer.Write(str(output)) != IFSelect_RetDone:
        raise ValueError("Open CASCADE could not write the STEP artifact.")
