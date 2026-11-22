import pytest

from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer


@pytest.fixture(scope="session")
def pcs_contact_step(tmp_path_factory):
    """Synthetic Z-up, millimetre STEP case for physical contact and zone intrusion."""
    body = BRepPrimAPI_MakeBox(gp_Pnt(-375, -470, -1050), 750, 940, 2100).Shape()
    # With the default PCS placement, the 200 × 200 mm protrusion starts at X = 5.85 m.
    protrusion = BRepPrimAPI_MakeBox(gp_Pnt(-1225, -100, -100), 855, 200, 200).Shape()
    joined = BRepAlgoAPI_Fuse(body, protrusion)
    assert joined.IsDone()
    file = tmp_path_factory.mktemp("cad") / "40hc-pcs-contact.step"
    writer = STEPControl_Writer()
    assert writer.Transfer(joined.Shape(), STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(str(file)) == IFSelect_RetDone
    return file
