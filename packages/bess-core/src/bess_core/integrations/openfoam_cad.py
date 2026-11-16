"""Build a forced-air fluid mesh around closed CAD-derived surfaces."""

from collections import Counter
from itertools import pairwise
import math
import re
import struct

from ..models import DesignError


CASE = "module-cad-forced-air-v1"
MODEL = "cad-air-convection"
MAX_TRIANGLES = 24000
BACKGROUND_STEP_M = .0056
MAX_BACKGROUND_CELLS = 24000


def _triangles(surface):
    positions = surface["positions"]
    indices = surface["indices"]
    points = list(zip(positions[::3], positions[1::3], positions[2::3], strict=True))
    return ((points[a], points[b], points[c]) for a, b, c in zip(indices[::3], indices[1::3], indices[2::3], strict=True))


def _normal(points):
    a, b, c = points
    u, v = (tuple(y - x for x, y in zip(a, point)) for point in (b, c))
    return tuple(u[i] * v[j] - u[j] * v[i] for i, j in ((1, 2), (2, 0), (0, 1)))


def validate_surfaces(raw, heated):
    """Weld face seams before checking closure and outward winding."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= 80:
        raise DesignError("invalid_cooling", "Ca gió CAD cần từ 1 đến 80 khối đặc đã kiểm.")
    used = set()
    result = []
    triangles = 0
    for surface in raw:
        if not isinstance(surface, dict) or set(surface) != {"partId", "positions", "indices"}:
            raise DesignError("invalid_cooling", "Mỗi bề mặt CAD cần ID, tọa độ và chỉ mục tam giác.")
        part, coordinates, indices = (surface[key] for key in ("partId", "positions", "indices"))
        if (not isinstance(part, str) or not part or len(part) > 120 or part in used
                or not isinstance(coordinates, list) or not 12 <= len(coordinates) <= MAX_TRIANGLES * 9 or len(coordinates) % 3
                or not isinstance(indices, list) or len(indices) < 12 or len(indices) % 3
                or not all(type(x) in (float, int) and math.isfinite(x) and abs(x) <= 12 for x in coordinates)
                or not all(type(i) is int and 0 <= i < len(coordinates) // 3 for i in indices)):
            raise DesignError("invalid_cooling", "Bề mặt CAD chứa tọa độ hoặc chỉ mục không hợp lệ.")
        triangles += len(indices) // 3
        if triangles > MAX_TRIANGLES:
            raise DesignError("invalid_cooling", "Tổng số tam giác CAD vượt giới hạn mô phỏng.")
        edges = Counter()
        volume = []
        for triangle in _triangles(surface):
            a, b, c = points = tuple(tuple(round(x, 10) for x in pt) for pt in triangle)
            normal = _normal(points)
            if math.hypot(*normal) < 1e-15:
                raise DesignError("invalid_cooling", f"Bề mặt CAD {part} có tam giác suy biến.")
            edges.update(pairwise((a, b, c, a)))
            volume.append(sum(x * y for x, y in zip(a, normal)) / 6)
        if math.fsum(volume) <= 0 or any(count != 1 or edges[(b, a)] != 1 for (a, b), count in edges.items()):
            raise DesignError("invalid_cooling", f"Bề mặt CAD {part} cần kín, hướng pháp tuyến ra ngoài.")
        used.add(part)
        result.append(surface)
    if not set(heated) <= used:
        raise DesignError("invalid_cooling", "Thiếu bề mặt CAD cho ít nhất một cell phát nhiệt.")
    return sorted(result, key=lambda surface: surface["partId"])


def mesh_case(work, geometry, corners, neighbors, foam_vector, foam_file, run):
    """Snap the background mesh to one wall patch per CAD solid."""
    directory = work / "constant/triSurface"
    directory.mkdir(parents=True)
    parts = {part["partId"]: f"heated{i}" for i, part in enumerate(geometry["parts"])}
    surfaces = {}
    for i, surface in enumerate(geometry["cadSurfaces"]):
        label = parts.get(surface["partId"], f"solid{i}")
        surfaces[label] = surface["partId"]
        with (directory / f"{label}.stl").open("wb") as file:
            file.write(b"Studio BRep CAD".ljust(80, b" "))
            file.write(struct.pack("<I", len(surface["indices"]) // 3))
            for triangle in _triangles(surface):
                normal = _normal(triangle)
                normal_length = math.hypot(*normal)
                file.write(struct.pack("<12fH", *(value / normal_length for value in normal),
                                       *(x for point in triangle for x in point), 0))
    origin, maximum = geometry["boundsM"]
    # Target <= 1.4 mm near cells and <= 0.7 mm near thin separate parts.
    counts = background_counts(origin, maximum)
    vertices = [tuple((lo, hi)[j] for lo, hi, j in zip(origin, maximum, indices)) for indices in corners]
    faces = [foam_vector(order) for _, order in neighbors]
    foam_file(work / "system/blockMeshDict", "dictionary", f"""
        scale 1;
        vertices ({' '.join(map(foam_vector, vertices))});
        blocks (hex (0 1 2 3 4 5 6 7) {foam_vector(counts)} simpleGrading (1 1 1));
        boundary (inlet {{type patch; faces ({faces[0]});}}
                  outlet {{type patch; faces ({faces[1]});}}
                  walls {{type wall; faces ({' '.join(faces[2:])});}});
    """)
    library = "".join(f"{name}.stl {{type triSurfaceMesh; name {name};}}" for name in surfaces)
    refinement = []
    for name, part in surfaces.items():
        level = 3 if part.startswith(("busbar-", "washer-")) else 2
        refinement.append(f"{name} {{level ({level} {level}); patchInfo {{type wall;}}}}")
    seed = [origin[0] + (maximum[0] - origin[0]) / counts[0] * 1.3,
            *(lo + (hi - lo) * .423 for lo, hi in zip(origin[1:], maximum[1:]))]
    foam_file(work / "system/snappyHexMeshDict", "dictionary", f"""
        castellatedMesh true;
        snap true;
        addLayers false;
        geometry {{{library}}}
        castellatedMeshControls {{
            maxLocalCells 350000;
            maxGlobalCells 350000;
            minRefinementCells 0;
            nCellsBetweenLevels 2;
            features ();
            refinementSurfaces {{ {' '.join(refinement)} }}
            resolveFeatureAngle 45;
            refinementRegions {{}}
            locationInMesh {foam_vector(seed)};
            allowFreeStandingZoneFaces true;
        }}
        snapControls {{
            nSmoothPatch 4; tolerance 1.5; nSolveIter 45; nRelaxIter 5;
            nFeatureSnapIter 10; implicitFeatureSnap true; explicitFeatureSnap false;
            multiRegionFeatureSnap false;
        }}
        addLayersControls {{}}
        meshQualityControls {{
            maxNonOrtho 68; maxBoundarySkewness 3.9; maxInternalSkewness 3.9; maxConcave 80;
            minVol 1e-15; minTetQuality 1e-9; minArea -1; minTwist 0.02; minDeterminant 0.001;
            minFaceWeight 0.02; minVolRatio 0.01; minTriangleTwist -1; nSmoothScale 4; errorReduction 0.75;
        }}
        mergeTolerance 1e-6;
    """)
    run(work, "blockMesh", timeout=10)
    run(work, "snappyHexMesh", "-overwrite", timeout=150)
    checked = run(work, "checkMesh", timeout=20)
    count = re.search(r"\bcells:\s+(\d+)", checked)
    if "Mesh OK." not in checked or not count or not 0 < int(count[1]) <= 350000:
        failed = "; ".join(line.strip() for line in checked.splitlines() if "Failed" in line or "***" in line)
        raise DesignError("solver_failed", "Lưới CAD chưa đạt checkMesh. " + failed)
    face_areas = patch_face_areas(work, surfaces | {"inlet": "cửa vào"})
    return int(count[1]), face_areas, surfaces


def background_counts(origin, maximum):
    counts = [max(4, math.ceil((hi - lo) / BACKGROUND_STEP_M)) for lo, hi in zip(origin, maximum)]
    if math.prod(counts) > MAX_BACKGROUND_CELLS:
        raise DesignError("invalid_cooling", "Miền bao CAD quá lớn cho cấu hình lưới module hiện tại.")
    return counts


def _list_body(path):
    raw = path.read_text()
    return raw[raw.index("\n(", raw.index("FoamFile")) + 2:raw.rindex(")")]


def patch_face_areas(work, surfaces):
    """Measure the actual wall patches after snapping and mesh removal."""
    mesh_folder = work / "constant/polyMesh"
    boundary = dict(re.findall(r"\b(\w+)\s*\{([^{}]*)\}", _list_body(mesh_folder / "boundary")))
    faces = re.findall(r"\d+\s*\(([^)]*)\)", _list_body(mesh_folder / "faces"))
    points = [tuple(map(float, values.split())) for values in re.findall(r"\(([^)]*)\)", _list_body(mesh_folder / "points"))]
    areas = {}
    for name, part_id in surfaces.items():
        patch = boundary.get(name, "")
        count = re.search(r"nFaces\s+(\d+);", patch)
        start = re.search(r"startFace\s+(\d+);", patch)
        if not count or not start or not int(count[1]):
            raise DesignError("solver_failed", f"Lưới CAD không giữ được mặt tiếp xúc chất lưu của {part_id}.")
        first = int(start[1])
        vectors = []
        for face in faces[first:first + int(count[1])]:
            a, *remaining = (points[int(i)] for i in face.split())
            normals = [_normal((a, b, c)) for b, c in pairwise(remaining)]
            vectors.append(math.hypot(*(math.fsum(axis) for axis in zip(*normals))) / 2)
        if len(vectors) != int(count[1]) or not all(area > 0 and math.isfinite(area) for area in vectors):
            raise DesignError("solver_failed", f"Mặt tiếp xúc CAD của {part_id} không có diện tích hợp lệ.")
        areas[name] = vectors
    return areas
