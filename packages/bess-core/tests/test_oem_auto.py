import pytest

from bess_core.models import DesignError
from bess_core.server.oem_import import _expected, requested
from bess_core.server.oem_pdf import read_pdf_sources

from test_oem_pdf import _drawings


def test_design_from_attached_drawings_or_explicit_import_selects_oem():
    assert requested("Hãy tạo BESS này từ các bản vẽ đính kèm.")
    assert requested("Tạo hệ thống BESS, đúng mã EVE T231H201. Đọc hồ sơ OEM đính kèm rồi dựng hệ thống.")
    assert requested("Nhập bản vẽ lắp, sơ đồ điện và làm mát OEM.")
    assert not requested("Hãy đọc và tóm tắt hồ sơ OEM đúng mã EVE T231H201 đính kèm.")
    assert not requested("Làm concept tham khảo từ brochure OEM và giữ nguyên thiết kế.")
    assert not requested("Chỉ đọc bản vẽ OEM và cho biết cách dựng BESS.")
    assert not requested("Thiết kế tủ pin với công suất 125 kW.")


def test_user_can_pin_equipment_and_revision_but_not_the_date():
    assert _expected("Dựng đúng mã EVE T231H201 từ hồ sơ OEM, kiểm tra revision.") == ("T231H201", None)
    assert _expected("Dựng đúng mã OEM EVE T231H201 từ hồ sơ đính kèm.") == ("T231H201", None)
    assert _expected("Dựng đúng mã OEM SAMPLE-A, revision phần cứng: R1.") == ("SAMPLE-A", "R1")
    assert _expected("Dựng đúng mã EVE T231H201. Tài liệu phát hành SEP2026.") == ("T231H201", None)


def test_resolves_identity_only_when_all_original_drawing_title_blocks_agree():
    assembly, electrical, cooling = _drawings()
    bundle = read_pdf_sources([assembly, electrical, cooling], model=None, hardware_revision=None)
    assert (bundle.model, bundle.hardware_revision) == ("SAMPLE-A", "R1")

    with pytest.raises(DesignError, match="thiếu sơ đồ làm mát.*chưa xác minh.*revision"):
        read_pdf_sources([assembly, electrical], model="SAMPLE-A", hardware_revision=None)

    old_revision = cooling._replace(data=cooling.data.replace(b"SAMPLE-A | R1", b"SAMPLE-A | R2"))
    with pytest.raises(DesignError, match="revision phần cứng không đồng nhất.*cooling.pdf.*R2"):
        read_pdf_sources([assembly, electrical, old_revision], model=None, hardware_revision=None)

    with pytest.raises(DesignError, match="cooling.pdf.*revision phần cứng R1"):
        read_pdf_sources([assembly, electrical, old_revision], model="SAMPLE-A", hardware_revision="R1")
