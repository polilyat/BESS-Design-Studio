"""Store immutable replay mappings and edition-specific sources in one project's database."""
from datetime import datetime, timezone
from hashlib import sha256
import json

from ..design_evidence import (
    SourceLookUp, SourceOpen, SourceSave, TwinImport, TwinRead, TwinSampleExport, require_objects, result_study_replay,
)
from ..models import DesignError
from .c1_review import encoded, now, require_revision

SCHEMA = """
CREATE TABLE IF NOT EXISTS design_twin_replay (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    supersedes TEXT UNIQUE REFERENCES design_twin_replay (id) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS design_source_version (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    replaced_by TEXT REFERENCES design_source_version (id) DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX IF NOT EXISTS design_source_versions_by_doc ON design_source_version(document_id);
"""

METHODS = {
    "get_design_twin": TwinRead,
    "export_design_twin_sample": TwinSampleExport,
    "import_design_twin": TwinImport,
    "find_design_sources": SourceLookUp,
    "open_design_source": SourceOpen,
    "save_design_source": SourceSave,
}
READS = {"get_design_twin", "export_design_twin_sample", "find_design_sources", "open_design_source"}


def sha(obj):
    return sha256(encoded(obj).encode("utf-8")).hexdigest()


def study_documents(study):
    if not study:
        return []
    data = study["data"]
    el = data["electrical"]
    references = [
        ("studio-fixture-thermal", "Bộ nhiệt A/B · nguồn minh họa", "thermalC, cellIds, frameSeconds; limits",
         data["cellIds"], "Mẫu nhiệt tổng hợp ở tâm cell; ngưỡng Tmax/ΔT dùng để thử Studio."),
        ("studio-fixture-electrical", "Bộ tín hiệu tuyến · nguồn minh họa", "electrical, frameSeconds",
         [el["routeId"], el["from"], el["to"]], "Mẫu dòng, điện áp và tổn hao tổng hợp theo frame."),
    ]
    if study["fixtureId"] == "results-ab-incomplete":
        references[0] = (*references[0][:4], references[0][4] + " Ca B thiếu một cell tại frame 60 s.")
    rows = []
    for doc, title, locator, ids, excerpt in references:
        item = {"documentId": doc, "editionKey": study["fixtureId"], "edition": "Studio R1",
                "title": title, "publisher": "BESS Design Studio", "sourceKind": "fixture",
                "scope": "Dữ liệu minh họa · chưa chạy solver", "license": "Bộ minh họa tích hợp Studio",
                "locator": "bess_core/study_demo.json · " + locator, "excerpt": excerpt,
                "assetIds": ids, "status": "active", "access": "project", "exportAllowed": True,
                "replacesVersionId": None, "effectiveDate": data["timeOrigin"][:10],
                "receivedAt": data["timeOrigin"], "receivedBy": "Studio",
                "sourceSha256": study["sourceSha256"], "studyArtifactSha256": study["artifactSha256"],
                "designRevision": study["boundDesignRev"],
                "cadRevision": study["boundCadRev"]}
        rows.append((doc + ":" + study["fixtureId"], {**item, "artifactSha256": sha(item)}, None))
    return rows


class DesignEvidence:
    def __init__(self, conn, project_id, saved, actor, role):
        self.conn = conn
        self.project_id = project_id
        self.saved = saved
        self.actor = actor
        self.role = role

    def dispatch(self, params):
        if isinstance(params, TwinRead):
            return self.read_twin(params.replay_id)
        if isinstance(params, SourceLookUp):
            return self.find_sources(params)
        if isinstance(params, SourceOpen):
            return self.open_source(params)
        require_revision(params, self.saved["revision"])
        if isinstance(params, TwinSampleExport):
            return self.export_sample(params)
        if isinstance(params, TwinImport):
            return self.import_twin(params)
        return self.save_source(params)

    def read_twin(self, replay_id=None):
        imported = [json.loads(row[0]) for row in self.conn.execute(
            "SELECT payload FROM design_twin_replay ORDER BY id").fetchall()]
        fixture = result_study_replay(self.saved.get("resultStudy"))
        datasets = imported
        if fixture:
            datasets.append({**fixture, "artifactSha256": sha(fixture)})
        historic = {item["supersedes"] for item in datasets if item["supersedes"]}
        # An edition can become restricted after the replay was imported.
        readable_ids = {key for key, source, _, policy in self.document_rows() if self.readable(source, policy)}
        datasets = [item for item in datasets if not item.get("sourceVersionId") or item["sourceVersionId"] in readable_ids]
        for item in datasets:
            item["mappingState"] = "replaced" if item["id"] in historic else "active"
            item["stale"] = (item["designRevision"], item["cadRevision"]) != (
                self.saved["designRevision"], self.saved["cadRevision"])
        datasets.sort(key=lambda item: (item.get("receivedAt", ""), item["id"]), reverse=True)
        selection = next((r for r in datasets
                          if r["id"] == replay_id or replay_id is None and r["mappingState"] == "active"), None)
        if replay_id is not None and selection is None:
            raise DesignError("unknown_replay", "Không tìm thấy bộ replay trong dự án.")
        return {
            "projectId": self.project_id, "revision": self.saved["revision"],
            "items": [{k: v for k, v in item.items() if k not in {"bindings", "frames"}} for item in datasets],
            "replay": selection,
        }

    def import_twin(self, params):
        if (params.bound_project_id, params.design_revision, params.cad_revision) != (
            self.project_id, self.saved['designRevision'], self.saved['cadRevision'],
        ):
            raise DesignError('replay_revision_conflict', 'Bộ replay cần đúng dự án, phiên bản thiết kế và CAD hiện tại.')
        require_objects([item.asset_id for item in params.bindings], self.saved)
        if params.id == "study-ab":
            raise DesignError("reserved_replay", "Mã study-ab được dành cho bộ minh họa tích hợp.")
        payload = params.model_dump(by_alias=True, exclude={"expected_revision"})
        if params.source_version_id:
            source = self.open_source(SourceOpen.model_validate({"versionId": params.source_version_id}))
            if source["assetIds"] and not {item.asset_id for item in params.bindings} <= set(source["assetIds"]):
                raise DesignError("replay_source_scope", "Ấn bản nguồn chưa gắn với các đối tượng trong replay.")
        else:
            # Preserve stored digests for legacy, source-unbound imports.
            payload.pop("sourceVersionId")
        for frame in payload["frames"]:
            if frame.get("sourceLocator") is None:
                frame.pop("sourceLocator", None)
        digest = sha(payload)
        existing = self.conn.execute("SELECT payload FROM design_twin_replay WHERE id=?", (params.id,)).fetchone()
        if existing:
            if json.loads(existing[0])["artifactSha256"] != digest:
                raise DesignError("replay_conflict", "Mã replay đã thuộc một bộ dữ liệu khác.")
            return self.read_twin(params.id)
        if params.supersedes and (
            not self.conn.execute("SELECT id FROM design_twin_replay WHERE id=?", (params.supersedes,)).fetchone()
            or self.conn.execute("SELECT id FROM design_twin_replay WHERE supersedes=?", (params.supersedes,)).fetchone()
        ):
            raise DesignError("replay_mapping_conflict", "Ánh xạ trước đã thay đổi hoặc không thuộc dự án này.")
        payload.update({"artifactSha256": digest, "designRevision": self.saved["designRevision"],
                        "cadRevision": self.saved["cadRevision"], "receivedAt": now(), "receivedBy": self.actor})
        self.conn.execute("INSERT INTO design_twin_replay (id,payload,supersedes) VALUES (?,?,?)",
                          (params.id, encoded(payload), params.supersedes))
        return self.read_twin(params.id)

    def export_sample(self, params):
        try:
            replay = self.read_twin(params.replay_id)["replay"]
        except DesignError as exc:
            if exc.code != "unknown_replay":
                raise
            raise DesignError("forbidden", "Replay không tồn tại hoặc tài khoản không có quyền mở.") from exc
        if replay["artifactSha256"] != params.replay_sha256:
            raise DesignError("replay_conflict", "SHA-256 replay đã thay đổi.")
        binding = next((item for item in replay["bindings"] if item["assetId"] == params.asset_id), None)
        frame = next((item for item in replay["frames"] if item["timestamp"] == params.timestamp), None)
        if not binding or not frame:
            raise DesignError("unknown_replay_sample", "Không có mẫu tại đúng đối tượng và thời điểm đã chọn.")
        edition = replay.get("sourceVersionId")
        if not edition:
            raise DesignError("forbidden", "Cần gắn ấn bản nguồn có quyền xuất với mẫu đã chọn.")
        source = self.open_source(SourceOpen.model_validate({"versionId": edition, "export": True}))
        if source["assetIds"] and params.asset_id not in source["assetIds"]:
            raise DesignError("forbidden", "Đối tượng nằm ngoài phạm vi ấn bản nguồn.")
        missing = {"value": None, "quality": "missing"}
        source_fields = ("versionId", "edition", "title", "publisher", "license", "locator", "artifactSha256", "validity")
        return {
            "projectId": self.project_id, "revision": self.saved["revision"],
            "replayId": replay["id"], "replaySha256": replay["artifactSha256"],
            "designRevision": replay["designRevision"], "cadRevision": replay["cadRevision"],
            "runId": replay.get("runId"), "sourceKind": replay["sourceKind"],
            "mappingState": replay["mappingState"], "stale": replay["stale"], "boundary": replay["boundary"],
            "timestamp": params.timestamp, **binding,
            "measurement": frame["measurements"].get(binding["sensorId"], missing),
            "simulation": frame["simulation"].get(binding["assetId"], missing),
            "measurementSource": replay["measurementSource"], "simulationSource": replay["simulationSource"],
            "sampleLocator": frame.get("sourceLocator"),
            "source": {key: source[key] for key in source_fields} | {"sourceSha256": source.get("sourceSha256")},
        }

    def document_rows(self):
        rows = [(key, json.loads(payload), replacement) for key, payload, replacement in self.conn.execute(
            "SELECT id,payload,replaced_by FROM design_source_version ORDER BY id").fetchall()]
        rows.extend(study_documents(self.saved.get("resultStudy")))
        policies = {item["documentId"]: item for _, item, replaced in rows if replaced is None}
        return [(key, item, replacement, policies[item["documentId"]]) for key, item, replacement in rows]

    def readable(self, item, current):
        return self.role != "viewer" or item["access"] == current["access"] == "project"

    def find_sources(self, params):
        items = []
        for key, item, replacement, current in self.document_rows():
            if not self.readable(item, current) or not params.include_historical and (replacement or item["status"] != "active"):
                continue
            if params.asset_ids and item["assetIds"] and not set(item["assetIds"]).intersection(params.asset_ids):
                continue
            summary = {k: v for k, v in item.items() if k != "excerpt"}
            if replacement and current["status"] == "withdrawn":
                summary["validity"] = "withdrawn"
            else:
                summary["validity"] = "replaced" if replacement else current["status"]
            summary["versionId"] = key
            summary["canExport"] = self.can_export(item, current)
            items.append(summary)
        items.sort(key=lambda item: (item["documentId"], item["effectiveDate"], item["versionId"]))
        return {"projectId": self.project_id, "revision": self.saved["revision"], "items": items}

    @staticmethod
    def can_export(item, current):
        return item["exportAllowed"] and current["exportAllowed"] and current["status"] != "withdrawn"

    def open_source(self, params):
        for key, item, replaced, current in self.document_rows():
            if key != params.version_id or not self.readable(item, current):
                continue
            can_export = self.can_export(item, current)
            if params.export and not can_export:
                raise DesignError("forbidden", "Quyền sử dụng hiện tại không cho phép xuất phiên bản này.")
            validity = "withdrawn" if current["status"] == "withdrawn" else "replaced" if replaced else "active"
            return {"projectId": self.project_id, "revision": self.saved["revision"], "versionId": key,
                    **item, "validity": validity, "canExport": can_export}
        raise DesignError("forbidden", "Nguồn không tồn tại hoặc tài khoản hiện tại không có quyền mở.")

    def save_source(self, params):
        require_objects(params.asset_ids, self.saved)
        if params.effective_date > datetime.now(timezone.utc).date().isoformat():
            raise DesignError("source_not_effective", "Ngày hiệu lực chưa tới. Chỉ đăng ký các bản đã có hiệu lực.")
        if params.document_id.startswith("studio-fixture-"):
            raise DesignError("reserved_source", "Mã studio-fixture- được dành cho nguồn minh họa tích hợp.")
        key = params.document_id + ":" + params.edition_key
        item = params.model_dump(by_alias=True, exclude={"expected_revision"})
        if item.get("sourceSha256") is None:
            item.pop("sourceSha256", None)
        digest = sha(item)
        rows = self.document_rows()
        duplicate = next((old for version, old, _, _ in rows if version == key), None)
        if duplicate and duplicate["artifactSha256"] != digest:
            raise DesignError("source_edition_conflict", "Mã tài liệu và phiên bản đã gắn với một nội dung khác.")
        if duplicate:
            return self.open_source(SourceOpen.model_validate({"versionId": key}))
        latest = next(((version, old) for version, old, replaced, _ in rows
                       if old["documentId"] == params.document_id and not replaced), None)
        if (latest[0] if latest else None) != params.replaces_version_id:
            raise DesignError("source_edition_conflict", "Chọn phiên bản trước đang hiện hành để lưu bản thay thế.")
        if latest:
            previous = latest[1]
            if self.role not in {"owner", "reviewer"} and (
                previous["access"] == "engineering" and params.access == "project"
                or not previous["exportAllowed"] and params.export_allowed
            ):
                raise DesignError("forbidden", "Cần quyền duyệt để mở rộng quyền xem hoặc quyền xuất nguồn.")
            if params.effective_date < previous["effectiveDate"]:
                raise DesignError("source_date_conflict", "Ngày hiệu lực của bản mới không được trước bản thay thế.")
        item.update({"receivedAt": now(), "receivedBy": self.actor, "artifactSha256": digest,
                     "designRevision": self.saved["designRevision"], "cadRevision": self.saved["cadRevision"]})
        self.conn.execute("INSERT INTO design_source_version (id,document_id,payload) VALUES (?,?,?)",
                          (key, params.document_id, encoded(item)))
        if latest:
            self.conn.execute("UPDATE design_source_version SET replaced_by=? WHERE id=?", (key, latest[0]))
        return self.open_source(SourceOpen.model_validate({"versionId": key}))
