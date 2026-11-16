"""Build the project knowledge graph from records with explicit provenance."""

import json
import re
from collections import defaultdict
from pathlib import Path
from unicodedata import combining, normalize

from .models import DesignError, Snapshot

PART_TOPICS = {"container": "structure", "aux": "structure", "rack": "battery",
               "pack": "battery", "pcs": "electrical"}
RELATIONS = {"has_topic": "gồm chủ đề", "contains": "chứa", "belongs_to": "thuộc chủ đề",
             "from": "từ cổng", "to": "đến cổng", "routes": "đi theo tuyến",
             "cites": "dẫn nguồn", "amends": "sửa đổi", "applies": "đã áp dụng",
             "approved": "đã duyệt", "has_clause": "có điều khoản", "based_on": "căn cứ",
             "checks": "kiểm tra", "runs": "có kết quả mô phỏng", "uses_version": "dùng phiên bản",
             "variant_of": "biến thể của", "reference_candidate": "đầu mối tham chiếu",
             "candidate_mate": "chưa đủ dữ liệu ghép nối",
             "compatible_mate": "tương thích theo dữ liệu đã kiểm", "incompatible_mate": "không tương thích"}


def fold(text: str) -> str:
    return "".join(c for c in normalize("NFD", text.casefold().replace("đ", "d")) if not combining(c))


class KnowledgeGraph:
    def __init__(self, catalog: Path):
        self.catalog = json.loads(catalog.read_bytes())
        self.nodes: dict[str, dict] = {}
        self.edges: list[dict] = []

    def add(self, key, kind, label, **properties):
        self.nodes[key] = {"id": key, "kind": kind, "label": label, **properties}
        return key

    def join(self, source, target, relation):
        if source in self.nodes and target in self.nodes and source != target:
            self.edges.append({"id": f"{source}|{relation}|{target}", "source": source,
                               "target": target, "relation": relation, "label": RELATIONS[relation]})

    def project(self, snapshot: Snapshot, standards: list[dict], dossiers: list[dict], simulations: list[dict],
                materials: dict[str, dict]):
        top = self.add("revision:" + snapshot.revision_id, "revision", snapshot.title,
                       detail=f"Revision r{snapshot.revision_number}", target={"type": "revision", "id": snapshot.revision_id})
        for topic in self.catalog["topics"]:
            key = self.add("topic:" + topic["id"], "topic", topic["label"])
            self.join(top, key, "has_topic")
        for doc in self.catalog["documents"]:
            key = self.add("document:" + doc["id"], "document", doc["label"], detail=doc["summary"],
                           provenance=doc.get("path"), url=doc.get("url"), status="reference")
            for topic in doc["topics"]:
                self.join(key, "topic:" + topic, "belongs_to")
        self.design(top, snapshot, materials)
        self.references(standards, dossiers, snapshot.site_rule_context or {})
        self.results(top, snapshot, simulations)
        return {"revisionId": snapshot.revision_id, "rootId": top,
                "nodes": list(self.nodes.values()), "edges": self.edges}

    def design(self, top, snapshot, materials, *, provenance="Fixture 40HC", status="fixture"):
        for part in snapshot.parts:
            bom = materials.get(part.kind, {})
            self.add("part:" + part.id, "part", part.label, detail=part.kind, coordinates=part.position,
                     size=part.size, material=bom.get("material"), partCode=bom.get("code"),
                     provenance=provenance, status=status,
                     target={"type": "part", "id": part.id})
        for part in snapshot.parts:
            key = "part:" + part.id
            self.join("part:" + part.parent_id if part.parent_id else top, key, "contains")
            if part.kind in PART_TOPICS and part.kind != "pack":
                self.join(key, "topic:" + PART_TOPICS[part.kind], "belongs_to")
        for port in snapshot.ports:
            key = self.add("port:" + port.id, "port", port.label, detail=f"{port.domain} · {port.polarity}",
                           coordinates=port.position, status=status, target={"type": "port", "id": port.id})
            self.join("part:" + port.part_id, key, "contains")
        for connection in snapshot.connections:
            key = self.add("connection:" + connection.id, "connection", connection.label, detail=connection.domain,
                           status=status, target={"type": "connection", "id": connection.id})
            self.join(key, "topic:electrical", "belongs_to")
            for side, port in (("from", connection.from_port_id), ("to", connection.to_port_id)):
                if port:
                    self.join(key, "port:" + port, side)
        for route in snapshot.routes:
            key = self.add("route:" + route.id, "connection", route.label, status=status,
                           measurements={k: v for k, v in {"lengthM": route.length_m, "resistanceOhm": route.resistance_ohm,
                                         "voltageDropV": route.voltage_drop_v, "lossW": route.loss_w}.items() if v is not None},
                           target={"type": "route", "id": route.id})
            self.join("connection:" + route.connection_id, key, "routes")

    def references(self, standards, dossiers, context):
        for row in standards:
            kind = "regulation" if row["category"] == "vietnam-regulation" else (
                "document" if row["category"] == "engineering-reference" else "standard")
            self.add("catalog:" + row["id"], kind, row["title"], detail=row["scope"], edition=row["edition"],
                     authority=row["authority"], url=row["url"], evidence=row["evidence"], status="catalog")
        for topic, ids in self.catalog["standards"].items():
            for item in ids:
                self.join("catalog:" + item, "topic:" + topic, "belongs_to")
        self.join("catalog:vn-pccc-decree-amendment", "catalog:vn-pccc-decree", "amends")
        for dossier in dossiers:
            self.dossier(dossier)
        dossier_id = context.get("dossierId")
        for rule in context.get("rules", []):
            key = self.add("rule:" + rule["id"], "rule", rule["label"], detail=rule.get("reason"),
                           status=rule["state"], edition=str(rule["ruleVersion"]), clause=rule["clause"])
            clause = "clause:catalog:" + rule["sourceId"] + ":" + rule["clause"]
            self.add(clause, "clause", rule["clause"], detail=rule["sourceTitle"], url=rule["sourceUrl"],
                     authority=rule.get("authority"), page=rule.get("sourcePage"), status="catalog")
            base = "vn-pccc-decree" if rule["sourceId"] == "vn-pccc-decree-amendment" else rule["sourceId"]
            self.join("catalog:" + base, clause, "has_clause")
            if base != rule["sourceId"]:
                self.join(clause, "catalog:" + rule["sourceId"], "cites")
            self.join(key, clause, "based_on")
            if dossier_id:
                self.join(key, "dossier:" + dossier_id, "based_on")

    def dossier(self, dossier):
        site = dossier["site"]
        key = self.add("dossier:" + dossier["id"], "dossier",
                       " · ".join(filter(None, (site.get("administrativeArea"), site.get("facilityType")))),
                       detail=site.get("country"), status=dossier["status"], edition=f"v{dossier['version']}",
                       target={"type": "research", "id": dossier["id"]})
        for source in dossier.get("sources", []):
            review = source.get("review", {})
            status = "applied" if source.get("appliedAt") else review.get("decision", source.get("status", "catalog"))
            item = self.add(f"source:{dossier['id']}:{source['id']}", "source", source["title"],
                            edition=source.get("edition"), authority=source.get("authority"), status=status,
                            url=source.get("url"), detail=source.get("locator") or source.get("scope"),
                            sha256=source.get("sha256"), page=source.get("page"),
                            target={"type": "source", "id": source["id"], "dossierId": dossier["id"]})
            self.join(key, item, {"approved": "approved", "applied": "applies"}.get(status, "cites"))
            self.join(item, "catalog:" + source["id"], "cites")
            if clause := review.get("clause"):
                clause_id = self.add("clause:" + item + ":" + clause, "clause", clause,
                                     detail=source["title"], status=status, url=source.get("url"),
                                     page=source.get("page"))
                self.join(item, clause_id, "has_clause")

    def results(self, top, snapshot, simulations):
        for issue in snapshot.issues:
            item = self.add("issue:" + issue.id, "issue", issue.rule_id, detail=issue.message,
                            status=issue.verdict, provenance=issue.source)
            for kind in ("part", "port", "route", "connection"):
                self.join(item, kind + ":" + issue.entity_id, "checks")
            self.join(item, "rule:" + issue.rule_id, "based_on")
        for run in simulations:
            if run["studyRevisionId"] != snapshot.revision_id or run["state"] == "running":
                continue
            item = self.add("simulation:" + run["id"], "simulation", run["solver"],
                            detail=run.get("result", {}).get("fixtureId") or run.get("error"),
                            edition=run.get("result", {}).get("solverVersion"), status=run["state"], sha256=run.get("inputSha256"),
                            target={"type": "simulation", "id": run["id"]})
            self.join(top, item, "runs")
            self.join(item, "topic:verification", "belongs_to")
            for i, source in enumerate(run.get("result", {}).get("provenance", [])):
                doc = self.add(f"simulation-source:{run['id']}:{i}", "source", source["title"],
                               url=source["url"], status="reference")
                self.join(item, doc, "cites")


def retrieve(graph, query):
    """Return matching records and real links from the first two hops."""
    query = re.sub(r"^/(?:knowledge|graph)\b", "", fold(query)).strip()
    terms = {word for word in re.findall(r"\w+", query)
             if word not in {"cho", "cua", "cac", "tim", "ve", "tra", "va", "mo", "la", "gi", "trong",
                             "graph", "knowledge", "do", "thi", "tri", "thuc"} and len(word) > 1}
    ranks = []
    for node in graph["nodes"]:
        label = set(re.findall(r"\w+", fold(" ".join(filter(None, (node["label"], node["id"], node.get("edition")))))))
        details = set(re.findall(r"\w+", fold(node.get("detail") or "")))
        title = fold(node["label"])
        score = 4 * len(terms & label) + len(terms & details)
        if query and query in (title, fold(node["id"])):
            score += 30
        elif len(terms) > 1 and terms <= label:
            score += 8
        if score:
            ranks.append((score, node["id"]))
    hits = [key for _, key in sorted(ranks, key=lambda item: (-item[0], item[1]))[:5]]
    adjacency = defaultdict(list)
    for edge in graph["edges"]:
        adjacency[edge["source"]].append(edge["target"])
        adjacency[edge["target"]].append(edge["source"])
    found = dict.fromkeys(hits)
    frontier = hits
    for _ in range(2):
        next_frontier = []
        for node in frontier:
            for neighbor in adjacency[node]:
                if neighbor not in found and len(found) < 22:
                    found[neighbor] = None
                    next_frontier.append(neighbor)
        frontier = next_frontier
    by_id = {node["id"]: node for node in graph["nodes"]}
    records = [by_id[key] for key in found]
    lines = []
    for key in hits:
        node = by_id[key]
        detail = " · ".join(filter(None, (node.get("edition"), node.get("material"), node.get("detail"))))
        lines.append(f"• {node['label']} [{key}]" + (f" · {detail}" if detail else ""))
    description = ("Tìm thấy trong Tri thức dự án:\n" + "\n".join(lines)
                   if hits else "Chưa tìm thấy mục phù hợp. Ví dụ: /knowledge Rack 05 hoặc /knowledge QCVN 06.")
    return {"description": description, "hits": hits, "nodes": records,
            "edges": [edge for edge in graph["edges"] if edge["source"] in found and edge["target"] in found]}


def source_url(graph, node_id):
    for node in graph["nodes"]:
        if node["id"] == node_id and node.get("url"):
            return node["url"], node.get("page")
    raise DesignError("unknown_source", "Nút này không có địa chỉ nguồn trực tuyến.")
