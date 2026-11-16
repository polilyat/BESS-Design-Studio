from pathlib import Path

from bess_core.knowledge import KnowledgeGraph, retrieve
from bess_core.models import Request
from bess_core.rpc import Rpc

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def test_project_graph_uses_revision_and_curated_sources(tmp_path):
    rpc = Rpc(tmp_path / "study.sqlite3", FIXTURES, server=False)
    graph = rpc.dispatch(Request(id=1, method="get_knowledge", params={}))
    nodes = {node["id"]: node for node in graph["nodes"]}
    links = {(edge["source"], edge["relation"], edge["target"]) for edge in graph["edges"]}
    assert len(links) == len(graph["edges"])
    assert all(source in nodes and target in nodes for source, _, target in links)
    assert ("part:rack-05", "contains", "part:rack-05-pack-01") in links
    assert ("catalog:vn-pccc-decree-amendment", "amends", "catalog:vn-pccc-decree") in links
    assert not any(relation in ("approved", "applies") for _, relation, _ in links)
    assert nodes["part:rack-05"]["material"] == "Chưa xác nhận"
    assert retrieve(graph, "/knowledge Rack 05")["hits"][0] == "part:rack-05"
    assert not retrieve(graph, "/knowledge")["hits"]
    doc = rpc.dispatch(Request(id=2, method="get_knowledge_document", params={"nodeId": "document:system-design"}))
    assert "40HC" in doc["text"]


def test_verified_relationships_come_from_the_review_record(tmp_path):
    rpc = Rpc(tmp_path / "study.sqlite3", FIXTURES)
    snapshot = rpc.repository.get_study()
    dossier = {"id": "test-dossier", "version": 3, "status": "reviewable",
               "site": {"country": "Việt Nam", "administrativeArea": "Hà Nội", "facilityType": "BESS"},
               "sources": [{"id": "vn-pccc-decree-amendment", "title": "Nghị định sửa đổi",
                            "review": {"decision": "approved", "clause": "Điều 11"}}]}
    def graph():
        return KnowledgeGraph(FIXTURES / "knowledge.json").project(snapshot, rpc.standards, [dossier], [], {})
    initial = graph()
    source_id = "source:test-dossier:vn-pccc-decree-amendment"
    assert any(edge["target"] == source_id and edge["relation"] == "approved" for edge in initial["edges"])
    assert not any(edge["relation"] == "applies" for edge in initial["edges"])
    dossier["sources"][0]["appliedAt"] = "2026-11-14"
    updated = graph()
    assert any(edge["target"] == source_id and edge["relation"] == "applies" for edge in updated["edges"])
