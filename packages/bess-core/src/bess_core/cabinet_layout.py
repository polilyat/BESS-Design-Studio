"""Compile a source-dimensioned cabinet with agent-proposed equipment centers."""

from re import fullmatch
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, FiniteFloat

from .cabinet_exterior import CabinetExterior, check_exterior_envelope
from .models import DesignError, Model, Part, Point
from .module_design import blank_module
from .repository import validate_fixture


CabinetSize = Annotated[list[Annotated[FiniteFloat, Field(gt=0, le=100)]], Field(min_length=3, max_length=3)]
PackCount = Annotated[int, Field(ge=1, le=32)]
Equipment = Literal["pcs", "bms", "cooling"]


class CabinetSpec(Model):
    cabinet_size_m: CabinetSize
    pack_size_m: CabinetSize
    pack_count: PackCount
    equipment_sizes_m: dict[Equipment, CabinetSize] = Field(default_factory=dict)
    pack_energy_kwh: Annotated[FiniteFloat, Field(gt=0, le=100_000)] | None = None


class CabinetLayout(Model):
    """Centers measured from the middle of the cabinet floor, with its front at positive Z."""

    pack_positions_m: list[Point] = Field(min_length=1, max_length=32)
    equipment_positions_m: dict[Equipment, Point] = Field(default_factory=dict)


def compile_cabinet(study_id, title, spec: CabinetSpec, layout: CabinetLayout, *, source: dict,
                    exterior: CabinetExterior | None = None, exterior_source: dict | None = None):
    from .concept_design import _check, _component, _edges, _verify

    name, url, digest = (source.get(key) for key in ("name", "url", "sha256"))
    try:
        if (not isinstance(name, str) or not name.strip()
                or not fullmatch(r"[0-9a-f]{64}", digest if isinstance(digest, str) else "")):
            raise ValueError
        if url is None and source.get("origin") == "attachment":
            source_link = {}
        else:
            address = urlsplit(url) if isinstance(url, str) else None
            if (not address or address.scheme != "https" or not address.hostname
                    or address.username is not None or address.password is not None):
                raise ValueError
            source_link = {"url": url}
    except ValueError:
        raise DesignError("cabinet_layout_source", "Thiếu nguồn đã đối chiếu và SHA-256 của tài liệu.") from None
    if len(layout.pack_positions_m) != spec.pack_count:
        raise DesignError("cabinet_layout_count", f"Kế hoạch phải đặt đúng {spec.pack_count} pack theo nguồn đã đối chiếu.")
    if layout.equipment_positions_m.keys() != spec.equipment_sizes_m.keys():
        raise DesignError("cabinet_layout_equipment",
                          "Kế hoạch phải đặt đủ thiết bị có kích thước đã đối chiếu. Bổ sung nguồn trước khi thêm thiết bị khác.")

    design = blank_module(study_id, title)
    entries = {}
    page = source.get("page")
    basis = "Bao ngoài theo bảng thông số đã đối chiếu" + (f", trang {page}." if page else ".")
    kind = "oem-reference" if source.get("origin") == "manufacturer" else "reference"
    provenance = {"kind": kind, "name": name, "sha256": digest, "dimensionBasis": basis, **source_link}
    shell_provenance = {**provenance, "dimensionBasis": "Tấm hiển thị bao ngoài; chiều dày minh họa."}
    visual_basis = "Tỷ lệ chi tiết và màu sắc ước lượng từ ảnh tham chiếu."
    if exterior is not None:
        visual_source = exterior_source or {}
        visual_digest = visual_source.get("sha256")
        if (visual_source.get("id") != exterior.reference_id
                or not isinstance(visual_digest, str) or not fullmatch(r"[0-9a-f]{64}", visual_digest)):
            raise DesignError("cabinet_exterior_source", "Thiếu ảnh hoặc trang tài liệu khớp nguồn lập phương án ngoại thất.")
        check_exterior_envelope(exterior, spec.cabinet_size_m)
        visual_name = visual_source.get("name") or visual_source.get("title") or exterior.reference_id
        shell_provenance = {"kind": "reference", "name": visual_name, "sha256": visual_digest, "dimensionBasis": visual_basis}
        if visual_source.get("url"):
            shell_provenance["url"] = visual_source["url"]

    def part(identifier, label, kind, position, size, *, solid=True, shell=False, material="Chưa xác minh",
             parent="concept-site", features=None):
        version, cad = _component(entries, kind, label, kind, size, material, (), solid=solid, features=features,
                                  provenance=shell_provenance if shell else provenance)
        if cad is not None:
            cad["source"] = shell_provenance["dimensionBasis"] if shell and exterior else (
                "Tấm hiển thị bao tủ" if shell else f"Bao ngoài theo {name}"
            )
        value = Part.model_validate({"id": identifier, "label": label, "kind": kind, "position": position, "size": size,
                                     "parentId": parent if solid else None, "componentVersion": version, "cad": cad})
        design.parts.append(value)
        return value

    w, h, d = spec.cabinet_size_m
    root = part("concept-site", "Bao ngoài tủ BESS", "concept-container", [0.0, h / 2, 0.0], spec.cabinet_size_m, solid=False)
    exterior_ids = []
    if exterior is not None:
        for item, identifier, position, parent in exterior.solids():
            features = {"cutouts": [{"shape": cut.shape, "offset": cut.offset_m, "size": cut.size_m}
                                    for cut in item.cutouts]} if item.cutouts else None
            if item.profile != "box":
                shape = "front-cylinder" if item.profile == "front-round" else item.profile
                features = {"base": {"shape": shape, "offset": [0.0, 0.0, 0.0], "size": item.size_m}}
            material = "Sơn phủ tham chiếu " + item.finish_hex.upper()
            if item.ink_hex:
                material += " ink=" + item.ink_hex.upper()
            if item.texture:
                material += " texture=" + item.texture
            part(identifier, item.text or item.label, "enclosure-" + item.kind, position, item.size_m,
                 shell=True, material=material, parent=parent, features=features)
            exterior_ids.append(identifier)
    else:
        # shortcut: symbolic front-open panels expose the packs in envelope-only studies.
        t = min(0.001, min(spec.cabinet_size_m) / 20)
        part("shell-floor", "Mặt đáy bao tủ", "enclosure-wall", [0.0, t / 2, 0.0], [w, t, d], shell=True)
        part("shell-roof", "Mặt nóc bao tủ", "enclosure-roof", [0.0, h - t / 2, 0.0], [w, t, d], shell=True)
        for side, sign in (("left", -1), ("right", 1)):
            part("shell-" + side, "Mặt bên bao tủ", "enclosure-wall", [sign * (w - t) / 2, h / 2, 0.0],
                 [t, h - 2 * t, d], shell=True)
        part("shell-back", "Mặt sau bao tủ", "enclosure-wall", [0.0, h / 2, -(d - t) / 2],
             [w - 2 * t, h - 2 * t, t], shell=True)
    for index, center in enumerate(layout.pack_positions_m, 1):
        pack = part(f"cabinet-pack-{index:02d}", "Bao pack pin", "module", center, spec.pack_size_m)
        pack.label = f"Pack {index:02d} · bao ngoài"
    equipment = {"pcs": ("Bao PCS", "pcs"), "bms": ("Bao BMS", "controller-rack"), "cooling": ("Bao cụm làm mát", "cooling")}
    for key, size in sorted(spec.equipment_sizes_m.items()):
        label, kind = equipment[key]
        part("cabinet-" + key, label, kind, layout.equipment_positions_m[key], size)

    validate_fixture(design)
    checks = [check for check in _verify(design, _edges(root.position, root.size), (), (), (), None)
              if check["id"].startswith("cad.")]
    for check in checks:
        if check["status"] != "pass":
            code = {"cad.fit": "cabinet_layout_fit", "cad.clash": "cabinet_layout_clash"}.get(check["id"], "cabinet_layout_geometry")
            labels = {item.id: item.label for item in design.parts}
            detail = ", ".join(labels[key] for key in check["partIds"])
            raise DesignError(code, f"{check['label']} · {detail or check['detail']}. Hãy điều chỉnh tọa độ và giữ nguyên kích thước đã đối chiếu.",
                              partIds=check["partIds"])
    checks.extend([
        _check("cabinet.pack-count", "Số pack", "pass", f"Đã bố trí đủ {spec.pack_count} pack theo tài liệu."),
        _check("concept.topology", "Đấu nối và tiếp địa bảo vệ", "insufficient", "Thiếu sơ đồ đấu nối, cổng và tuyến PE đã xác minh."),
        _check("concept.coolant", "Đường làm mát", "insufficient", "Thiếu sơ đồ ống và dữ liệu cổng, lưu lượng, chất lỏng và tải nhiệt."),
        _check("data.specification", "Chi tiết lắp đặt", "insufficient", "Thiếu bản vẽ lắp, thông số cơ khí, dung sai và dữ liệu bảo trì."),
    ])
    variant = {"id": "evidence-layout", "label": "Bố trí bao thiết bị", "fits": True,
               "requiredSizeM": root.size, "footprintM2": w * d}
    review = {"version": 1, "attempts": [{"variantId": variant["id"], "failed": []}], "checks": checks, "variants": [variant],
              "selectedVariant": variant["id"],
              "selectionReason": "Tọa độ do agent đề xuất, giữ nguyên số pack và kích thước đã đối chiếu.",
              "assumptions": ["Vỏ mở phía trước để xem bố trí, chiều dày tấm vỏ chỉ để hiển thị.",
                              "Bao thiết bị dựa trên tài liệu, vị trí là đề xuất CAD. Chưa xác minh lắp ráp hoặc đấu nối."],
              "layout": {"maintenance": [], "installation": [], "evidenceBound": True},
              "reusedComponents": []}
    if exterior is not None:
        checks.append(_check("cabinet.exterior", "Lắp ghép vỏ tủ", "pass",
                             f"Đã kiểm {len(exterior_ids)} chi tiết vỏ, giữ nguyên bao ngoài.", exterior_ids))
        review["assumptions"][0] = visual_basis + " Cần bản vẽ cơ khí để xác minh kích thước chi tiết và vật liệu."
        review["exterior"] = {"plan": exterior.model_dump(by_alias=True, exclude_none=True), "partIds": exterior_ids,
                              "reference": {key: visual_source[key] for key in ("id", "name", "title", "url", "sha256", "page")
                                            if key in visual_source}}
    facts = [{"name": "Bao ngoài tủ", "value": " × ".join(f"{value:g}" for value in root.size) + " m", "basis": basis, **source_link},
             {"name": "Số pack", "value": str(spec.pack_count), "basis": basis, **source_link}]
    if spec.pack_energy_kwh is not None:
        facts.append({"name": "Tổng năng lượng danh định theo số pack", "value": f"{spec.pack_count * spec.pack_energy_kwh:g} kWh",
                      "basis": "Tổng từ thông số pack công bố", **source_link})
    return design, review, list(entries.values()), facts
