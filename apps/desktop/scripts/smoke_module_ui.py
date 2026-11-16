"""Exercise the reference and Chat-created module workspaces with the Studio IPC contract."""

import argparse
import csv
from hashlib import sha256
import re

from playwright.sync_api import expect, sync_playwright
from smoke_chat_ui import docking


MOCK = r"""
() => {
  const legacy = { id: 'legacy', title: 'Thiết kế tham chiếu', kind: 'module', role: 'owner' };
  const design = { id: 'design', title: 'Thiết kế QA', kind: 'design', role: 'owner' };
  let project = JSON.parse(sessionStorage.getItem('module-test-project')) ?? legacy;
  const projects = () => sessionStorage.getItem('module-test-created') ? [legacy, design] : [legacy];
  const counts = window.projectTestCalls = {};
  let state = JSON.parse(sessionStorage.getItem('module-test-state')) ?? { revisionId: 'r0', workflow: null };
  const fixtureResult = {
    solver: 'simscape', solverVersion: 'R2026b', fixtureId: 'simscape-lg-m50-2s1p',
    provenance: [{ title: 'Chen et al.', url: 'https://zenodo.org/records/4032561' }],
    runtime: { moduleBlock: 'bess_lgm50_lib/Module2S1P', breakerBlock: 'ee_lib/Switches & Breakers/Circuit Breaker' },
    metrics: [{ label: 'Điện áp module', value: 7.85, unit: 'V' }],
    checks: [{ id: 'module', label: 'Đối chiếu thực nghiệm cấp module', status: 'insufficient', detail: 'Cần số đo độc lập.' }],
    series: [{ id: 'module-voltage', label: 'Điện áp module', xUnit: 's', yUnit: 'V', points: [[0, 7.9], [120, 7.85]] }],
  };
  const cooling = { fluid: 'air', solverVersion: 'v2512', revisionId: 'r0', inputSha256: 'a'.repeat(64),
    thermalModel: 'cell-box-convection', inletVelocityMS: .2, inletTemperatureC: 25, outletTemperatureC: 26.8,
    peakFluidTemperatureC: 42, pressureDropPa: .217, inletMassKgS: .001, outletMassKgS: .001, heatW: 1.28,
    massResidualFraction: 0.000001, energyResidualFraction: 0.001, meshCells: 600,
    heatSource: 'Kỹ sư nhập', checks: [{ id: 'mass', status: 'pass', detail: 'Cân bằng lưu lượng' }],
    geometry: { boundsM: [[-.04, -.01, -.03], [.04, .08, .03]] } };
  function packDraft() {
    const cells = [[-0.012, -0.012], [-0.012, 0.012], [0.012, -0.012], [0.012, 0.012]];
    const parts = cells.map(([x, z], i) => ({ id: 'cell-' + (i + 1), label: 'LFP QA', kind: 'cell',
      position: [x, 0.033, z], size: [0.02, 0.066, 0.02], cellShape: 'cylinder' }));
    const ports = parts.flatMap((part) => ['negative', 'positive'].map((polarity) => ({
      id: part.id + '-' + polarity, partId: part.id, label: polarity === 'positive' ? '+' : '−', polarity,
      domain: 'battery-series', position: part.position, required: true,
    })));
    const wire = { id: 'series-1-to-1', label: 'Nối tiếp nhóm 1–2', fromPortId: ports[1].id,
      toPortId: ports[4].id, domain: 'battery-series', netId: 'series-1', routeIds: [] };
    const hash = 'f'.repeat(64);
    const snapshot = { revisionId: 'r0', revisionNumber: 0, title: project.title, studyId: project.id,
      parts, ports, connections: [wire], routes: [], issues: [], electricalRules: [
        { id: 'erc.short-circuit', label: 'Hai cực chung mạng dây', tags: ['Chập mạch', 'Pin', 'Dây dẫn'], status: 'pass', issueCount: 0 },
        { id: 'erc.protective-earth', label: 'Liên tục tới điểm PE', tags: ['Tiếp địa'], status: 'insufficient', issueCount: 0 },
      ] };
    const netlist = { schemaVersion: 1, studyId: project.id, revisionId: 'r0', sha256: hash,
      components: parts.map((part) => ({ ...part, parentId: null,
        terminalIds: ports.filter((p) => p.partId === part.id).map((p) => p.id) })),
      terminals: ports.map((p) => ({ ...p, componentId: p.partId, netId: wire.fromPortId === p.id || wire.toPortId === p.id ? 'series-1' : null })),
      nets: [{ id: 'series-1', label: wire.label, terminals: [wire.fromPortId, wire.toPortId], connectionIds: [wire.id], complete: true }],
      wires: [wire], bom: [
        { code: 'cell-qa', description: 'LFP QA', quantity: 4, unit: 'cái', partIds: parts.map((p) => p.id), netIds: ['series-1'], connectionIds: [] },
        { code: 'wire-series-1', description: 'Nhánh dây · Nối tiếp nhóm 1–2', quantity: 1, unit: 'nhánh', partIds: [], netIds: ['series-1'], connectionIds: [wire.id] },
      ] };
    return { id: 'pack-draft', kind: 'pack', revisionId: 'r0', draftHash: hash, status: 'proposed', isDraft: true,
      requirements: { seriesCells: 2, parallelCells: 2, cellLabel: 'LFP QA', cellSizeMm: [20, 66, 20], gapMm: 4, cellShape: 'cylinder' }, snapshot,
      review: { version: 1, attempts: [{ raisedRoutes: false, failed: ['cad.routes'] }, { raisedRoutes: true, failed: [] }],
        checks: [{ id: 'cad.solid', label: 'Khối CAD và kích thước', status: 'pass', detail: 'Đã đo 4 cell.', partIds: [] },
          { id: 'simscape.inputs', label: 'Mô phỏng điện–nhiệt', status: 'insufficient', detail: 'Cần số đo.', partIds: [] }] },
      netlist, bomCsv: 'code,description,quantity\ncell-qa,LFP QA,4\n',
      coolingRuns: [{ id: 'air-run', result: cooling }] };
  }
  const connection = () => ({ serverUrl: 'https://localhost:8443', user: { id: 'engineer', username: 'engineer', admin: false }, projectId: project?.id ?? null });
  const save = () => sessionStorage.setItem('module-test-state', JSON.stringify(state));
  let published = false;
  let oldWorkflow = JSON.parse(sessionStorage.getItem('module-test-old'));
  Object.defineProperty(window, '__TAURI_INTERNALS__', { value: {
    async invoke(command, { method, params }) {
      if (command !== 'bess_request') throw Error('Unexpected command: ' + command);
      counts[method] = (counts[method] ?? 0) + 1;
      switch (method) {
        case 'studio_connection': return { ...connection(), projects: projects() };
        case 'studio_projects': return projects();
        case 'studio_create_project':
          if (params.title !== design.title) throw Error('Expected the given title for the new design');
          sessionStorage.setItem('module-test-legacy-state', JSON.stringify(state));
          project = design;
          state = { revisionId: 'r0', workflow: null };
          oldWorkflow = null;
          sessionStorage.removeItem('module-test-old');
          save();
          sessionStorage.setItem('module-test-created', 'true');
          sessionStorage.setItem('module-test-project', JSON.stringify(project));
          return { ...connection(), project };
        case 'studio_select_project':
          project = projects().find(({ id }) => id === params.projectId);
          if (!project) throw Error('Unexpected project');
          state = JSON.parse(sessionStorage.getItem(project.id === 'legacy' ? 'module-test-legacy-state' : 'module-test-state'));
          sessionStorage.setItem('module-test-project', JSON.stringify(project));
          return { ...connection(), projects: projects() };
        case 'studio_get_module':
          if (params.projectId !== project.id) throw Error('Expected project scope');
          if (params.workflowId) return { revisionId: state.revisionId, workflow: params.workflowId === state.workflow?.id
            ? structuredClone(state.workflow) : { ...oldWorkflow, stale: true } };
          oldWorkflow = JSON.parse(sessionStorage.getItem('module-test-old')) ?? oldWorkflow;
          if (oldWorkflow) state.history = [{ ...oldWorkflow, updatedAt: '2026-11-14' }];
          return structuredClone(state);
        case 'studio_change_module':
          if (params.projectId !== project.id || params.expectedRevisionId !== state.revisionId) throw Error('Expected revision scope');
          if (params.action === 'propose') {
            if (params.requirements.initialSoc !== .8) throw Error('Expected fractional SOC');
            if (state.workflow?.status === 'completed') {
              oldWorkflow = state.workflow;
              sessionStorage.setItem('module-test-old', JSON.stringify(oldWorkflow));
            }
            state.workflow = { id: oldWorkflow ? 'second' : 'first', revisionId: state.revisionId, status: 'proposed', requirements: params.requirements };
          } else if (params.action === 'approve') {
            state.revisionId = state.revisionId === 'r0' ? 'r1' : 'r2';
            Object.assign(state.workflow, { revisionId: state.revisionId, status: 'approved', caseHash: 'f'.repeat(64) });
          } else {
            state.workflow.status = 'queued';
            setTimeout(() => { Object.assign(state.workflow, { status: 'completed', result: fixtureResult }); save(); }, 600);
          }
          save();
          return structuredClone(state);
        case 'get_revision': {
          if (params.projectId !== project.id) throw Error('Expected project-scoped revision');
          const parts = [-0.0125, 0.0125].map((x, i) => ({
            id: 'cell-' + (i + 1), label: 'Cell ' + (i + 1), kind: 'cell', position: [x, 0.035, 0], size: [0.021, 0.070, 0.021],
          }));
          return { revisionId: params.revisionId, revisionNumber: 1, title: project.title, studyId: project.id,
            parts, ports: [], connections: [], routes: [], issues: [] };
        }
        case 'get_cad': return { revisionId: params.expectedRevisionId, meshes: [], assets: [] };
        case 'studio_concept_catalog': return { items: (state.workflow?.components ?? [])
          .filter(({ name }) => !params.query || name.toLocaleLowerCase().includes(params.query.toLocaleLowerCase()))
          .map((definition) => ({ definition, approved: published, owned: true })) };
        case 'studio_publish_component': {
          const [definition] = state.workflow.components;
          if (params.projectId !== project.id || params.version !== definition.version) throw Error('Missing catalog scope');
          published = true;
          return { definition, approved: true, owned: true };
        }
        case 'studio_concept_knowledge':
          if (params.projectId !== project.id || params.workflowId !== state.workflow.id ||
              params.expectedRevisionId !== state.revisionId || params.draftHash !== state.workflow.draftHash) throw Error('Missing draft scope');
          return { rootId: 'cell-1', revisionId: state.revisionId, workflowId: state.workflow.id, draftHash: state.workflow.draftHash,
            nodes: [{ id: 'cell-1', kind: 'part', label: 'Cell concept', target: { type: 'part', id: 'cell-1' } }], edges: [] };
        case 'studio_export_concept': {
          if (params.projectId !== project.id || params.workflowId !== state.workflow.id || params.format !== 'pdf' ||
              params.expectedRevisionId !== state.revisionId || params.draftHash !== state.workflow.draftHash) throw Error('Missing export scope');
          const content = 'BESS concept PDF fixture';
          const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(content));
          const sha256 = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
          return { filename: 'concept.pdf', encoding: 'base64', content: btoa(content), sha256 };
        }
        case 'get_chatgpt': return { state: 'connected', accounts: [{ id: 'qa', name: 'Profile QA', active: true,
          connected: true, planUsageEnabled: true }], connected: true, planUsageEnabled: true };
        case 'list_chatgpt_models': return [{ slug: 'gpt-6.1-sol', displayName: 'GPT-6.1 Sol' }];
        case 'studio_chat': return { messages: state.workflow?.kind === 'pack'
          ? [{ seq: 1, role: 'assistant', text: 'Đã tạo bản nháp 2S2P.', runId: 'run-pack' }] : [],
          activeRun: null, latestSeq: 0, nextBeforeSeq: null };
        case 'studio_send':
          if (project.kind !== 'design' || !params.text.includes('2S2P')) throw Error('Expected generic pack prompt');
          state.workflow = packDraft();
          save();
          return { id: 'run-pack', status: 'completed' };
        case 'studio_get_module_controls': return { structuredText: '', matlabFunction: '', ioCsv: '', scenarios: [] };
        case 'studio_get_cooling':
          if (params.projectId !== project.id || params.runId !== 'air-run') throw Error('Expected selected cooling run');
          return { id: 'air-run', workflowId: 'pack-draft', result: { ...cooling,
            fieldSamples: [{ positionM: [0, .07, 0], temperatureC: 25 }, { positionM: [.04, .05, 0], temperatureC: 42 }] } };
        case 'studio_events': return state.workflow?.kind === 'pack' ? [
          { seq: 1, runId: 'run-pack', kind: 'artifact', data: { type: 'module', id: 'pack-draft', label: 'Mở bản thiết kế' } },
          { seq: 2, runId: 'run-pack', kind: 'artifact', data: { type: 'module', id: 'pack-draft', panel: 'problems', label: 'Mở CAD và kết quả tự kiểm' } },
          { seq: 3, runId: 'run-pack', kind: 'artifact', data: { type: 'cooling', id: 'air-run', workflowId: 'pack-draft', label: 'Xem kết quả gió thử' } },
          { seq: 4, runId: 'run-pack', kind: 'completed', data: { text: 'Đã tạo bản nháp 2S2P.' } },
        ].filter(({ seq }) => seq > params.afterSeq) : [];
        default: throw Error('Unexpected IPC: ' + method);
      }
    },
  }});
}
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:1420/")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.add_init_script(f"({MOCK})();")
        page.goto(args.url)
        def tab(name: str):
            return page.get_by_role("tab", name=name, exact=True)

        expect(page.get_by_role("button", name="Mẫu tham khảo")).to_have_count(0)
        expect(page.get_by_role("heading", name="Thiết kế tham chiếu")).to_be_visible()
        expect(page.get_by_text("DỮ LIỆU GIẢ LẬP", exact=True)).to_have_count(0)
        tab("Tổng quan").click()

        soc = page.get_by_label("SOC ban đầu (%)")
        propose = page.get_by_role("button", name="Tạo đề xuất")
        soc.fill("20.01")
        propose.click()
        expect(page.get_by_role("region", name="Yêu cầu và phê duyệt").get_by_role("alert")).to_contain_text("SOC cuối ca từ 20%")
        soc.fill("80")
        propose.click()
        page.get_by_role("button", name="Duyệt thiết kế").click()
        tab("Mô hình 3D").click()
        expect(page.get_by_test_id("container-scene")).to_be_visible()
        tab("Tổng quan").click()
        page.get_by_role("button", name="Chạy Simscape", exact=True).click()
        tab("Mô phỏng").click()
        result = page.get_by_test_id("result-simscape")
        expect(result).to_contain_text("Chưa đủ cơ sở", timeout=12_000)
        result.get_by_text("Nguồn và dấu vết lần chạy").click()
        expect(result.get_by_text("ee_lib/Switches & Breakers/Circuit Breaker")).to_be_visible()
        page.reload()
        tab("Mô phỏng").click()
        expect(result).to_be_visible(timeout=12_000)

        expect(page.get_by_role("textbox", name="Tin nhắn cho agent")).to_be_visible()
        tab("Tổng quan").click()
        page.get_by_role("button", name="Sửa yêu cầu").click()
        propose.click()
        page.get_by_role("button", name="Duyệt thiết kế").click()
        page.get_by_label("Hồ sơ thiết kế").select_option("first")
        tab("Mô phỏng").click()
        expect(page.get_by_text("Kết quả thuộc revision r1.", exact=False)).to_be_visible()
        expect(result).to_be_visible()
        account = page.get_by_role("button", name="Quản lý tài khoản", exact=True)
        account.click()
        account_menu = page.get_by_role("region", name="Quản lý tài khoản", exact=True)
        expect(account_menu.get_by_text("Profile QA")).to_be_visible()
        expect(account_menu.get_by_role("combobox")).to_have_count(0)
        account.click()
        model_calls = page.evaluate("projectTestCalls.list_chatgpt_models")
        manager = page.get_by_role("button", name="Quản lý dự án", exact=True)
        manager.click()
        page.get_by_label("Tên dự án mới").fill("Thiết kế QA")
        page.get_by_role("button", name="Tạo dự án mới").click()
        expect(page.get_by_role("heading", name="Thiết kế QA")).to_be_visible()
        assert page.evaluate("projectTestCalls.studio_select_project ?? 0") == 0
        prompt = page.get_by_role("textbox", name="Tin nhắn cho agent")
        expect(prompt).to_be_focused()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.get_by_label("SOC ban đầu (%)")).to_have_count(0)
        prompt.fill("Thiết kế module 2S2P dùng cell LFP QA, kích thước 20 x 66 x 20 mm")
        for project_id, title in (("legacy", "Thiết kế tham chiếu"), ("design", "Thiết kế QA")):
            manager.click()
            page.get_by_label("Dự án đã lưu").select_option(project_id)
            page.get_by_role("button", name="Mở dự án", exact=True).click()
            expect(page.get_by_role("heading", name=title)).to_be_visible()
            expect(page.get_by_role("combobox", name="Mô hình ChatGPT")).to_have_value("gpt-6.1-sol")
        assert page.evaluate("projectTestCalls.get_chatgpt") == 1
        assert page.evaluate("projectTestCalls.list_chatgpt_models") == model_calls == 1
        expect(prompt).to_have_value("Thiết kế module 2S2P dùng cell LFP QA, kích thước 20 x 66 x 20 mm")
        page.reload()
        expect(prompt).to_have_value("Thiết kế module 2S2P dùng cell LFP QA, kích thước 20 x 66 x 20 mm")
        page.get_by_role("button", name="Gửi tin nhắn").click()
        tab("Tổng quan").click()
        expect(page.get_by_role("heading", name="Module 2S2P")).to_be_visible(timeout=12_000)
        expect(page.get_by_text("Trụ tham chiếu", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Mở bản thiết kế")).to_be_visible()
        page.get_by_role("button", name="Mở CAD và kết quả tự kiểm").click()
        expect(tab("Vấn đề")).to_have_attribute("aria-selected", "true")
        page.get_by_text("Kiểm tra bản CAD", exact=False).click()
        expect(page.get_by_text("Chưa đủ cơ sở", exact=False)).to_be_visible()
        tab("BOM").click()
        bom = page.get_by_role("region", name="BOM điện")
        cells = bom.get_by_role("row", name="LFP QA 4 cái", exact=False)
        cells.get_by_text("4 vị trí").click()
        cells.get_by_role("button", name="cell-3", exact=True).click()
        tab("Sơ đồ điện").click()
        node = page.locator('.react-flow__node[data-id="cell-3"]')
        expect(node).to_have_class(re.compile(r"\bselected\b"))
        tab("BOM").click()
        wire = bom.get_by_role("row", name="Nhánh dây", exact=False)
        wire.get_by_text("1 nhánh", exact=True).last.click()
        wire.get_by_role("button", name="series-1-to-1", exact=True).click()
        expect(wire).to_have_class("selected")
        tab("Sơ đồ điện").click()
        expect(page.locator(".react-flow__edge.selected")).to_have_count(1)
        tab("BOM").click()
        with page.expect_download() as download:
            bom.get_by_role("button", name="BOM CSV").click()
        with download.value.path().open(encoding="utf-8-sig", newline="") as stream:
            row = next(csv.DictReader(stream))
        assert row == {"code": "cell-qa", "description": "LFP QA", "quantity": "4"}
        tab("Mô hình 3D").click()
        model = page.get_by_test_id("container-scene")
        diagram = page.locator(".react-flow")
        model_size = model.bounding_box()
        assert model_size and model_size["height"] > 350
        tab("Sơ đồ điện").click()
        expect(model).to_be_hidden()
        expanded = diagram.bounding_box()
        assert expanded and expanded["width"] > 700
        tab("Mô hình 3D").click()
        expect(model).to_be_visible()
        for label in ("Dấu vết netlist", "Nguồn nhiệt và dấu vết lần chạy", "Gửi ca làm mát từ Chat"):
            expect(page.get_by_text(label, exact=True)).to_have_count(0)
        page.get_by_role("button", name="Xem kết quả gió thử").click()
        expect(tab("Mô phỏng")).to_have_attribute("aria-selected", "true")
        expect(page.get_by_text("Điểm mẫu trên lưới", exact=False)).to_be_visible()
        expect(page.get_by_text("Nhiệt độ chất lưu · 3D", exact=True)).to_be_visible()
        expect(page.get_by_role("region", name="Kết quả mô phỏng").get_by_role("alert")).to_have_count(0)
        page.evaluate("""() => {
          const state = JSON.parse(sessionStorage.getItem('module-test-state'));
          state.workflow.snapshot.parts.push({id:'tray',kind:'tray',label:'Khay',position:[0,-.002,0],size:[.07,.004,.07]});
          state.workflow.selfCheck = {revisionId: state.workflow.revisionId, workflowId: state.workflow.id,
            draftHash: state.workflow.draftHash, description:'Kết quả chạy lại trên bản nháp hiện hành.',
            counts: {pass: 0, fail: 1, insufficient: 1}, checks:[
              {id:'standards.insulation', label:'Phối hợp cách điện', status:'insufficient',
                detail:'Khoảng cách 2,4 mm; cần đo đường rò.', partIds:[]},
              {id:'cad.overlap', label:'Va chạm CAD', status:'fail', detail:'Hai chi tiết giao nhau.', partIds:[]},
            ]};
          const previous = structuredClone(state.workflow);
          previous.id = 'pack-previous';
          previous.coolingRuns[0].result.peakFluidTemperatureC = 45;
          previous.coolingRuns[0].result.heatSource = 'Simscape, SHA-256 ' + 'b'.repeat(64);
          state.workflow.coolingRuns[0].result.heatSource = 'Simscape, SHA-256 ' + 'c'.repeat(64);
          state.comparisonWorkflowId = previous.id;
          sessionStorage.setItem('module-test-old', JSON.stringify(previous));
          sessionStorage.setItem('module-test-state', JSON.stringify(state));
        }""")
        page.reload()
        tab("Vấn đề").click()
        rules = page.get_by_role("table", name="Quy tắc kiểm tra sơ đồ điện")
        expect(rules.get_by_role("row", name=re.compile("Chập mạch"))).to_contain_text("Đạt")
        expect(rules.get_by_role("row", name=re.compile("Tiếp địa"))).to_contain_text("Thiếu dữ liệu")
        expect(page.get_by_role("region", name="Phối hợp cách điện")).to_contain_text("Chưa đủ cơ sở")
        expect(page.get_by_text("Kết quả chạy lại trên bản nháp hiện hành.")).to_be_visible()
        tab("Tổng quan").click()
        expect(page.get_by_role("button", name="Phát hành revision")).to_have_count(0)
        tab("Mô phỏng").click()
        comparison = page.get_by_role("region", name="So sánh với bản trước")
        peak = comparison.get_by_role("row", name="Nhiệt độ chất lưu cao nhất · OpenFOAM", exact=False)
        expect(peak).to_contain_text("45 °C")
        expect(peak).to_contain_text("-3 °C")
        comparison.get_by_role("button", name="Mở bản trước").click()
        expect(page.get_by_label("Hồ sơ thiết kế")).to_have_value("pack-previous")
        expect(comparison).to_have_count(0)
        page.get_by_label("Hồ sơ thiết kế").select_option("")
        tab("BOM").click()
        expect(page.get_by_role("region", name="BOM bản lắp")).to_be_visible()
        tab("Mô hình 3D").click()
        page.get_by_role("button", name="Mặt dưới", exact=True).click()
        page.get_by_role("checkbox", name="Hiện khay").uncheck()
        page.get_by_text("Mặt cắt nguyên lý của cell trụ", exact=True).click()
        expect(page.get_by_role("img", name=re.compile("Sơ đồ mặt cắt cell trụ"))).to_be_visible()
        docking(page)
        concept_flow(page)
        browser.close()
    print("Module UI smoke passed")


def concept_flow(page) -> None:
    page.evaluate("""() => {
      const state = JSON.parse(sessionStorage.getItem('module-test-state'));
      const draft = state.workflow;
      draft.requirements = { layout: 'concept' };
      draft.concept = { brief: { architecture: 'station', powerKw: 60, capacityKwh: 120 },
        assumptions: ['Bố trí concept thử nghiệm.'], selectedVariant: 'rows-1',
        variants: [{ id: 'rows-1', label: 'Một hàng', requiredSizeM: [2, 2, 3], fits: true }],
        selectionReason: 'Chọn phương án vừa không gian.',
        layout: { maintenance: [{ id: 'service', partId: 'cell-1', label: 'Vùng thao tác',
          positionM: [0, 0.05, .15], sizeM: [.1, .1, .15] }], installation: [] },
      };
      const version = 'd'.repeat(64);
      draft.snapshot.parts[0].label = 'Cell concept';
      draft.snapshot.parts[0].componentVersion = version;
      draft.components = [{ code: 'cell-qa', kind: 'cell', version, name: 'Cell concept',
        material: 'Giả định', sizeM: [.02,.066,.02], provenance: {kind: 'assumption', name: 'Concept'} }];
      draft.conceptAnalysis = [{ id: 'fea-1', partId: 'cell-1', type: 'structuralStatic', status: 'insufficient', error: 'Chưa có tải.' }];
      sessionStorage.setItem('module-test-state', JSON.stringify(state));
    }""")
    page.reload()
    def tab(name: str):
        return page.get_by_role("tab", name=name, exact=True)

    tab("Tổng quan").click()
    expect(page.get_by_role("heading", name="BESS trong nhà trạm")).to_be_visible()
    expect(page.get_by_text("Chọn phương án vừa không gian.")).to_be_visible()
    tab("Mô hình 3D").click()
    tree = page.get_by_role("complementary", name="Cây lắp ráp")
    tree.get_by_role("button", name="Cell concept").click()
    expect(tree.get_by_role("button", name="Cell concept")).to_have_attribute("aria-pressed", "true")
    zones = page.get_by_role("button", name="Vùng bảo trì")
    zones.click()
    expect(zones).to_have_attribute("aria-pressed", "true")
    with page.expect_download() as download:
        page.get_by_role("button", name="Xuất PDF").click()
    assert sha256(download.value.path().read_bytes()).hexdigest() == sha256(b"BESS concept PDF fixture").hexdigest()
    tab("Kho linh kiện").click()
    catalog = page.get_by_role("region", name="Kho linh kiện")
    catalog.get_by_role("searchbox", name="Tìm linh kiện").fill("concept")
    catalog.get_by_text("Cell concept", exact=False).first.click()
    catalog.get_by_role("button", name="Duyệt vào kho chung").click()
    expect(catalog.get_by_role("img", name="Đã duyệt", exact=True)).to_be_visible()
    page.get_by_role("navigation").get_by_role("button", name="Tri thức", exact=True).click()
    graph = page.get_by_role("region", name="Đồ thị tri thức")
    graph.get_by_role("button", name="Cell concept", exact=True).click()
    graph.get_by_role("button", name="Mở trong Studio").click()
    expect(tree.get_by_role("button", name="Cell concept")).to_have_attribute("aria-pressed", "true")
    tab("Mô phỏng").click()
    page.get_by_role("button", name="Ứng suất và biến dạng", exact=False).click()
    expect(page.get_by_text("Chưa có tải.", exact=True)).to_be_visible()


if __name__ == "__main__":
    main()
