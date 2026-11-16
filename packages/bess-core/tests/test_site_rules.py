import json
import sqlite3
from pathlib import Path
from time import monotonic, sleep

import pytest

from bess_core import research, site_rules
from bess_core.models import ApplyParams, DesignError, Fixture, PreviewRouteParams
from bess_core.repository import Repository
from bess_core.research_sources import AMENDMENT_ARTICLE, AMENDMENT_PAGE, AMENDMENT_PDF, AMENDMENT_SHA256


SOURCE = {"id": site_rules.SOURCE_ID, "official": True, "status": "fetched", "url": AMENDMENT_PDF,
          "sha256": AMENDMENT_SHA256, "digestScope": "response-body", "page": AMENDMENT_PAGE,
          "excerpt": AMENDMENT_ARTICLE, "fetchedAt": "2026-11-13T09:41:20+00:00"}
SITE = {"country": "Việt Nam", "administrativeArea": "Hà Nội", "facilityType": "BESS dạng container"}
FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "40hc.json"


def prepare(db, monkeypatch, record=SOURCE, site=SITE):
    def collect(_site, _catalog):
        return {"sources": [record, {**SOURCE, "id": "other"}], "queries": [], "warnings": []}

    monkeypatch.setattr(research, "collect_sources", collect)
    dossiers = research.Research(db, [])
    initial = dossiers.start(site)
    deadline = monotonic() + 7
    while monotonic() < deadline:
        dossier = dossiers.get({"dossierId": initial["id"]})
        if dossier["status"] == "reviewable":
            return dossiers, dossier
        sleep(0.02)
    pytest.fail("Expected reviewable dossier")


def dossier_params(dossier, source=site_rules.SOURCE_ID):
    return {"dossierId": dossier["id"], "expectedVersion": dossier["version"], "sourceId": source}


def rule_params(context):
    return {"ruleId": site_rules.RULE_ID, "expectedContextVersion": context["contextVersion"]}


def bind(service, dossier):
    return service.set_dossier({"dossierId": dossier["id"],
                                "expectedContextVersion": service.context()["contextVersion"]})


def approve(dossiers, dossier):
    return dossiers.review({**dossier_params(dossier), "decision": "approved", "clause": "Điều 11"})


def setup_geometry(repo, service):
    current = repo.get_study()
    route = current.routes[0]
    start, end = route.points
    detour = [start, [start[0], start[1] + 0.5, start[2]], [end[0], end[1] + 0.5, end[2]], end]
    data = {"expectedRevisionId": current.revision_id, "routeId": route.id, "waypoints": detour}
    context = service.context(current)
    data["expectedContextVersion"] = context["contextVersion"]
    preview = repo.preview(PreviewRouteParams.model_validate(data))
    operation = {"kind": "reroute", "routeId": route.id, "waypoints": detour}
    request = {"requestId": "reroute", "expectedRevisionId": current.revision_id,
               "expectedContextVersion": context["contextVersion"], "operation": operation}
    return current, preview, request


def test_explicit_rule_and_geometry_lifecycle(tmp_path, monkeypatch):
    db = tmp_path / "site.sqlite3"
    dossiers, dossier = prepare(db, monkeypatch)
    service = site_rules.SiteRules(db)
    repo = Repository(db, Fixture.model_validate_json(FIXTURE.read_bytes()), service)
    context = bind(service, dossier)
    with pytest.raises(DesignError) as blocked:
        service.set_enabled({**rule_params(context), "enabled": True})
    assert blocked.value.code == "site_rule_ineligible"

    reviewed = approve(dossiers, dossier)
    assert service.context()["rules"][0]["state"] == "suspended"
    applied = dossiers.apply(dossier_params(reviewed))
    available = service.context()
    assert available["rules"][0]["state"] == "available"
    with pytest.raises(DesignError) as blocked:
        service.set_enabled({**rule_params(context), "enabled": True})
    assert blocked.value.code == "context_conflict"
    service.set_enabled({**rule_params(available), "enabled": True})

    current, preview, request = setup_geometry(repo, service)
    active = service.context(current)
    issue = service.evaluate(current, active)[0]
    assert issue["verdict"] == "insufficient" and issue["entityId"] == "container-40hc"
    assert issue["regulation"]["sourceId"] == site_rules.SOURCE_ID
    assert issue["regulation"]["dossierVersion"] == applied["version"]
    assert issue["regulation"]["sourcePage"] == 7
    packet = {**rule_params(active), "expectedRevisionId": current.revision_id}
    with pytest.raises(DesignError) as blocked:
        service.record_packet(packet, preview)
    assert blocked.value.code == "site_rule_draft_packet"
    current_packet = service.record_packet(packet, current)
    assert current_packet["rules"][0]["packetState"] == "current"
    assert service.evaluate(current, current_packet) == []
    assert all(issue.rule_id != site_rules.RULE_ID for issue in repo.get_study().issues)
    with pytest.raises(DesignError) as stale_preview:
        setup_params = PreviewRouteParams(expectedRevisionId=current.revision_id, routeId=current.routes[0].id,
                                          waypoints=preview.routes[0].points,
                                          expectedContextVersion=request["expectedContextVersion"])
        repo.preview(setup_params)
    assert stale_preview.value.code == "rule_context_conflict"
    with pytest.raises(DesignError) as stale_apply:
        repo.apply(ApplyParams.model_validate(request))
    assert stale_apply.value.code == "rule_context_conflict"

    candidate = service.context(preview)
    assert preview.revision_id == current.revision_id
    assert candidate["contextVersion"] == current_packet["contextVersion"]
    assert candidate["rules"][0]["packetState"] == "stale"
    assert service.evaluate(preview, candidate)[0]["verdict"] == "insufficient"
    request["expectedContextVersion"] = current_packet["contextVersion"]
    request["requestId"] = "reroute-after-context-refresh"
    live = repo.preview(setup_params.model_copy(update={"expected_context_version": current_packet["contextVersion"]}))
    assert live.site_rule_context["rules"][0]["packetState"] == "stale"
    assert next(issue for issue in live.issues if issue.rule_id == site_rules.RULE_ID).regulation.source_page == 7
    _, committed = repo.apply(ApplyParams.model_validate(request))
    assert service.context(committed)["rules"][0]["packetState"] == "stale"
    with pytest.raises(DesignError) as blocked:
        service.record_packet({**rule_params(candidate), "expectedRevisionId": current.revision_id}, current)
    assert blocked.value.code == "revision_conflict"

    service.record_packet({**rule_params(candidate), "expectedRevisionId": committed.revision_id}, committed)
    reopened = site_rules.SiteRules(db)
    assert reopened.context(committed)["rules"][0]["packetState"] == "current"
    with sqlite3.connect(db) as conn:
        audit = conn.execute("SELECT action, detail_json FROM site_rule_audit ORDER BY sequence").fetchall()
    assert [action for action, detail in audit] == ["bind_dossier", "enable", "record_demo_packet", "record_demo_packet"]
    assert json.loads(audit[-1][1])["evidenceKind"] == "synthetic-demo"


def test_approved_canonical_source_changes_suspend_active_binding(tmp_path, monkeypatch):
    db = tmp_path / "review.sqlite3"
    dossiers, dossier = prepare(db, monkeypatch)
    applied = dossiers.apply(dossier_params(approve(dossiers, dossier)))
    service = site_rules.SiteRules(db)
    active = service.set_enabled({**rule_params(bind(service, applied)), "enabled": True})
    unrelated = dossiers.review({**dossier_params(applied, "other"), "decision": "rejected"})
    refreshed = service.context()
    assert refreshed["contextVersion"] != active["contextVersion"]
    assert refreshed["rules"][0]["state"] == "active"
    rejected = dossiers.review({**dossier_params(unrelated), "decision": "rejected"})
    suspended = service.context()
    assert suspended["contextVersion"] != refreshed["contextVersion"]
    assert suspended["rules"][0]["state"] == "suspended"
    dossiers.apply(dossier_params(approve(dossiers, rejected)))
    available = service.context()
    assert available["rules"][0]["state"] == "available"
    enabled = service.set_enabled({**rule_params(available), "enabled": True})
    assert enabled["rules"][0]["state"] == "active"


@pytest.mark.parametrize("changed", [{"sha256": "a" * 64}, {"digestScope": "response-body-prefix"}, {"page": 8}])
def test_research_approval_cannot_override_registered_provenance(tmp_path, monkeypatch, changed):
    db = tmp_path / "changed.sqlite3"
    dossiers, dossier = prepare(db, monkeypatch, {**SOURCE, **changed})
    service = site_rules.SiteRules(db)
    applied = dossiers.apply(dossier_params(approve(dossiers, dossier)))
    context = bind(service, applied)
    assert context["rules"][0]["state"] == "suspended"
    with pytest.raises(DesignError) as blocked:
        service.set_enabled({**rule_params(context), "enabled": True})
    assert blocked.value.code == "site_rule_ineligible"


def test_vietnam_rule_is_ineligible_outside_vietnam(tmp_path, monkeypatch):
    db = tmp_path / "foreign.sqlite3"
    dossiers, dossier = prepare(db, monkeypatch, site={**SITE, "country": "Canada", "administrativeArea": "Ontario"})
    applied = dossiers.apply(dossier_params(approve(dossiers, dossier)))
    context = bind(site_rules.SiteRules(db), applied)
    assert context["site"]["country"] == "Canada"
    assert context["rules"][0]["state"] == "suspended"
