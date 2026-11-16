"""Build a mesh from a versioned catalog definition without consulting project CAD."""

from pydantic import ValidationError

from .cad_geometry import mesh, part_shape
from .models import DesignError, Part


def preview_geometry(definition):
    geometry = definition.get("geometry")
    if not geometry:
        return None
    try:
        part = Part.model_validate({
            "id": definition["code"], "label": definition["name"], "kind": definition["kind"],
            "size": definition["sizeM"], "position": [0.0, 0.0, 0.0],
            "cad": {**geometry, "material": definition["material"], "source": "Catalog"},
        })
        return {"partId": part.id, **mesh(part_shape(part))}
    except (KeyError, TypeError, ValidationError, ValueError) as exc:
        raise DesignError("invalid_cad", "Hình học phiên bản linh kiện chưa mở được.") from exc
