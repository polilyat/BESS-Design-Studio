"""Single-file mechanical STEP for the project's declared, Z-up, millimetre CAD model."""
from io import BytesIO
import json
from math import radians
import re
from threading import Lock

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.Message import Message, Message_PrinterOStream
from OCP.Precision import Precision
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.StepBasic import StepBasic_Product
from OCP.StepRepr import StepRepr_NextAssemblyUsageOccurrence
from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool

from .cad_geometry import MAX_STEP_BYTES, MAX_STEP_ENTITIES
from .design_workspace import WorkspaceDesign
from .models import DesignError


_WRITER_LOCK = Lock()


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _step_literal(value):
    # A single ISO 10303-21 escape block also preserves IDs that contain literal STEP control sequences.
    if "\x00" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise DesignError("invalid_step_name", "Tên CAD chứa ký tự Unicode không hỗ trợ trong STEP.")
    if all(" " <= c <= "~" and c != "\\" for c in value):
        content = value.replace("'", "''")
    elif all(ord(c) <= 0xffff for c in value):
        content = "\\X2\\" + value.encode("utf-16-be").hex().upper() + "\\X0\\"
    else:
        content = "\\X4\\" + value.encode("utf-32-be").hex().upper() + "\\X0\\"
    return ("'" + content + "'").encode("ascii")


def _location(xyz, yaw):
    tr = gp_Trsf()
    tr.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), radians(yaw))
    tr.SetTranslationPart(gp_Vec(*xyz))
    return TopLoc_Location(tr)


def _document(snapshot, design):
    cad = design.cad_model
    definitions = {d.id: d for d in cad.definitions} if cad else {}
    instances = {i.id: i for i in cad.instances} if cad else {}
    included = set()
    for instance in instances.values():
        if definitions[instance.definition_id].kind == "part":
            node = instance
            while node.id not in included:
                included.add(node.id)
                if not node.parent_id:
                    break
                node = instances[node.parent_id]
    if not included:
        raise DesignError("empty_step_model", "Cần ít nhất một instance part có hình học cơ khí để xuất STEP.")

    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    root = tool.NewShape()
    project = {k: snapshot[k] for k in ("projectId", "revision", "designRevision", "cadRevision")}
    root_name = f"BESS · {project['projectId']} · D{project['designRevision']} · CAD{project['cadRevision']}"
    products, occurrences = {}, {}

    def product(label, identity, name, metadata):
        token = "product" + str(len(products))
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(token))
        products[token] = (_json(identity), name, _json(metadata))

    metadata = {**project, "unit": "mm", "upAxis": "Z", "scope": "mechanical-parts"}
    if cad.layers:
        metadata["mechanicalLayers"] = [
            {**layer.model_dump(), "occurrenceIds": sorted(i.id for i in instances.values()
                                                          if i.id in included and i.layer_id == layer.id)}
            for layer in cad.layers]
    product(root, ["project", project["projectId"]], root_name, metadata)
    labels, part_labels = {}, {}
    for instance in instances.values():
        if instance.id not in included:
            continue
        definition = definitions[instance.definition_id]
        if definition.id in part_labels:
            labels[instance.id] = part_labels[definition.id]
            continue
        meta = {"definitionId": definition.id, "label": definition.label, "kind": definition.kind}
        if definition.kind == "part":
            if min(definition.size_mm) <= Precision.Confusion_s():
                raise DesignError("invalid_step_geometry", f"{definition.id} · kích thước dưới giới hạn hình học của Open CASCADE.")
            label = tool.AddShape(BRepPrimAPI_MakeBox(*definition.size_mm).Shape(), False)
            part_labels[definition.id] = label
            identity = ["definition", definition.id]
            meta["sizeMm"] = definition.size_mm
        else:
            # Children belong to an occurrence in the Studio model and can differ across uses of an assembly frame.
            label = tool.NewShape()
            identity = ["assembly", instance.id]
            meta["instanceId"] = instance.id
        product(label, identity, definition.id, meta)
        labels[instance.id] = label
    ports = {p.id: p for eq in design.equipment for p in eq.ports}
    for instance in instances.values():
        if instance.id not in included:
            continue
        origin = instance.position_mm
        if instance.anchor_port_id:
            anchor = ports[instance.anchor_port_id]
            origin = [anchor.x_mm, anchor.y_mm, origin[2]]
        occurrence = tool.AddComponent(labels.get(instance.parent_id, root), labels[instance.id], _location(origin, instance.yaw_deg))
        token = "occurrence" + str(len(occurrences))
        TDataStd_Name.Set_s(occurrence, TCollection_ExtendedString(token))
        occurrences[token] = instance.id
    tool.UpdateAssemblies()
    return doc, products, occurrences


def _write(snapshot, design):
    doc, products, occurrences = _document(snapshot, design)
    Message.DefaultMessenger_s().RemovePrinters(Message_PrinterOStream.get_type_descriptor_s())
    writer = STEPCAFControl_Writer()
    # The installed OCCT wrapper exposes the STEP output unit as a process-wide parameter.
    old_unit = Interface_Static.CVal_s("write.step.unit")
    try:
        if not Interface_Static.SetCVal_s("write.step.unit", "MM") or not writer.Transfer(doc):
            raise DesignError("step_transfer_failed", "Open CASCADE chưa chuyển được toàn bộ hình học sang STEP.")
    finally:
        Interface_Static.SetCVal_s("write.step.unit", old_unit)
    model = writer.Writer().Model()
    if model.NbEntities() > MAX_STEP_ENTITIES:
        raise DesignError("step_export_too_large", "Mô hình vượt giới hạn thực thể STEP hỗ trợ.")
    # OCCT wraps long text inside string literals, including within ISO escapes and doubled quotes.
    # Let it write short internal tokens and serialize just those text attributes after native transfer.
    text_fields = {}
    def attribute(value):
        token = f"BESStext{len(text_fields)}"
        text_fields[f"'{token}'".encode("ascii")] = _step_literal(value)
        return TCollection_HAsciiString(token)

    for i in range(1, model.NbEntities() + 1):
        entry = model.Value(i)
        if isinstance(entry, StepBasic_Product):
            data = products.pop(entry.Name().ToCString(), None)
            if data is None:
                raise DesignError("step_tree_mismatch", "Không đối chiếu được định nghĩa part hoặc assembly trong STEP.")
            entry.SetId(attribute(data[0]))
            entry.SetName(attribute(data[1]))
            entry.SetDescription(attribute(data[2]))
        elif isinstance(entry, StepRepr_NextAssemblyUsageOccurrence):
            name = occurrences.pop(entry.Name().ToCString(), None)
            if name is None:
                raise DesignError("step_tree_mismatch", "Không đối chiếu được instance trong STEP.")
            entry.SetId(attribute(name))
            entry.SetName(attribute(name))
    if products or occurrences:
        raise DesignError("step_tree_mismatch", "Cây STEP chưa chứa đủ các part và instance đã khai báo.")
    stream = BytesIO()
    if writer.WriteStream(stream) != IFSelect_RetDone:
        raise DesignError("step_write_failed", "Open CASCADE không ghi được tệp STEP.")
    payload = re.sub(rb"'BESStext[0-9]+'", lambda match: text_fields.pop(match[0]), stream.getvalue())
    if text_fields:
        raise DesignError("step_tree_mismatch", "STEP chưa ghi đủ thuộc tính định danh.")
    if len(payload) > MAX_STEP_BYTES:
        raise DesignError("step_export_too_large", "Tệp STEP vượt giới hạn kích thước hỗ trợ.")
    return payload.decode("ascii")


def export_workspace_step(snapshot):
    """Export one saved design. The dispatcher owns membership and expected-revision checks."""
    try:
        data = snapshot["design"]
        if (not isinstance(snapshot["projectId"], str) or not 0 < len(snapshot["projectId"]) <= 512
                or any(type(snapshot[k]) is not int or snapshot[k] < 0 for k in ("revision", "designRevision", "cadRevision"))):
            raise ValueError
        design = WorkspaceDesign.model_validate({"equipment": data.get("equipment", []), "cadModel": data.get("cadModel")})
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise DesignError("invalid_step_model", "Thiếu mô hình cơ khí hoặc định danh phiên bản cho STEP.") from error
    try:
        with _WRITER_LOCK:
            return _write(snapshot, design)
    except Exception as error:
        # OCP exposes its native Standard_* exceptions as separate Python exception types.
        if isinstance(error, (RuntimeError, ValueError)) or type(error).__module__.startswith("OCP."):
            raise DesignError("step_transfer_failed", "Open CASCADE không chuyển được hình học hoặc thuộc tính của mô hình.") from error
        raise
