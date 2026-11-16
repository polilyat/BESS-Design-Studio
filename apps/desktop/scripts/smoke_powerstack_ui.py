"""Check cell-level selection and pack-scoped results in the PowerStack workspace."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


SETUP = r"""
const project = {id:'powerstack', title:'PowerStack QA', kind:'design', role:'owner'};
const parts = [{ id:'powerstack-system', label:'Tủ', kind:'module', position:[0,1.225,0], size:[1.15,2.45,1.61] }];
for (let p = 1; p <= 4; p++) {
  const id = 'pack-' + p, y = .55 + p * .29;
  parts.push({ id, label:'Pack ' + p, kind:'battery-bank', parentId:'powerstack-system', position:[0,y,0], size:[.868,.247,1.415] });
  for (let index = 0; index < 64; index++) {
    const number = String(index+1).padStart(2,'0');
    parts.push({ id:id + '-cell-' + number, label:'Cell ' + number, kind:'cell', parentId:id, cellShape:'box',
      position:[(Math.floor(index/16)-1.5)*.185,y,((index%16)-7.5)*.076], size:[.1747,.205,.0716],
      componentVersion:'v1', cad:{material:'Nhôm',source:'https://www.sungrowpower.com/'} });
  }
}
const cells = parts.filter(({kind}) => kind === 'cell');
const ports = cells.flatMap((part) => ['+','-'].map((polarity) => ({ id:part.id + polarity, partId:part.id,
  label:polarity, polarity:polarity==='+' ? 'positive':'negative', domain:'pack-dc', position:part.position, required:true })));
const wire = { id:'pack-1-link-01', label:'Nối tiếp cell', fromPortId:'pack-1-cell-01+', toPortId:'pack-1-cell-02-',
  domain:'pack-dc', netId:'pack-1:first', routeIds:[] };
const snapshot = { parts, ports, connections:[wire], routes:[], issues:[], title:project.title, studyId:project.id, revisionId:'r0',revisionNumber:1 };
const netlist = { schemaVersion:1, studyId:project.id,revisionId:'r0',sha256:'f'.repeat(64),
  components:parts.map((part) => ({...part,terminalIds:ports.filter(({partId})=>partId===part.id).map(({id})=>id)})),
  terminals:ports.map((port)=>({...port,componentId:port.partId})),
  nets:[{id:wire.netId,label:wire.label,terminals:[wire.fromPortId,wire.toPortId],connectionIds:[wire.id],complete:true}],
  wires:[wire],
  bom:[{code:'cell',description:'Cell LFP',partIds:cells.map(({id})=>id),quantity:256,unit:'cái',netIds:[],connectionIds:[]}]
};
const workflow = {id:'wf', kind:'pack',revisionId:'r0',status:'proposed',isDraft:true,requirements:{layout:'st255cs-2h'},draftHash:'f'.repeat(64),snapshot,netlist,
  pipeline:{steps:[{id:'cad',role:'cad',status:'completed',label:'Kiểm CAD và topology'}]},
  packRuns:[1,2,3,4].map((n)=>({id:'run-'+n,packId:'pack-'+n,status:'completed',result:{solver:'simscape',solverVersion:'R2026b',
    fixtureId:'research',provenance:[],checks:[],metrics:[{label:'Nhiệt độ cao nhất',value:25+n,unit:'°C'}],series:[],
    thermalCells:cells.filter((part)=>part.parentId==='pack-'+n),
    heatExchange:{timeS:[0,120],parts:cells.filter((part)=>part.parentId==='pack-'+n)
      .map((part)=>({partId:part.id,temperatureC:[25,25+n]}))},
    controls:{scenarios:['Quá áp'],scans:[[0,0,0,1,0]]}
  }})),
  cht:{packId:'pack-1', fieldSamples:[{positionM:[0,.75,0],temperatureC:25}],pressureDropPa:12}
};
Object.defineProperty(window,'__TAURI_INTERNALS__',{value:{async invoke(command,{method,params}) {
  if (command !== 'bess_request') throw Error(command);
  switch (method) {
    case 'studio_connection': return {serverUrl:'https://localhost:8443',user:{id:'engineer',username:'engineer'},projectId:project.id};
    case 'studio_projects': return [project];
    case 'studio_get_module': return {revisionId:'r0',workflow};
    case 'get_cad': return {revisionId:'r0',cadVersion:1,assets:[],meshes:[]};
    case 'get_chatgpt': return {state:'connected',connected:true,planUsageEnabled:true,accounts:[{id:'oauth',active:true,oauthStatus:'connected'}],activeAccountId:'oauth'};
    case 'chatgpt_models': return [{slug:'gpt-6.1-sol',displayName:'GPT-6.1 Sol'}];
    case 'studio_chat': return {messages:[],activeRun:null,latestSeq:0,nextBeforeSeq:null};
    case 'studio_events': return [];
    case 'studio_render_status': return window.packRendered ? {status:'completed',folder:'C:/Render'} : {status:'idle'};
    case 'studio_render_powerstack':
      if (params.packId !== 'pack-1') throw Error('Expected pack scope');
      window.packRendered = true;
      return {queued:true};
    case 'studio_export_module_step':
      if (params.packId !== 'pack-1') throw Error('Expected pack scope');
      return {filename:'pack-1.step',encoding:'base64',content:btoa('ISO-10303-21;')};
    default: throw Error(method);
  }
}}});
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:1420/")
    parser.add_argument("--render", type=Path, help="Directory with a Blender GLB and receipt for this fixture")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page.add_init_script(SETUP)
        page.goto(args.url)

        def tab(name):
            page.get_by_role("tab", name=name, exact=True).click()

        tab("Mô hình 3D")
        assembly = page.get_by_role("complementary", name="Cây lắp ráp")
        assembly.get_by_role("button", name="Pack 2 · 64S1P", exact=True).click()
        expect(page.get_by_label("Cụm lắp ráp")).to_have_value("pack-2")
        assembly.get_by_role("button", name="Cell 64", exact=True).click()
        expect(page.locator(".module-part-source")).to_contain_text("pack-2-cell-64")
        page.get_by_role("button", name="Mặt cắt", exact=True).click()
        expect(page.get_by_label("Vị trí mặt cắt")).to_be_visible()
        page.get_by_role("button", name="Tách lớp", exact=True).click()
        page.get_by_role("button", name="Nhiệt độ cell", exact=True).click()
        expect(page.get_by_label("Thời điểm trường nhiệt")).to_be_visible()
        tab("Sơ đồ điện")
        expect(page.get_by_label("Phạm vi sơ đồ")).to_have_value("pack-2")
        expect(page.locator(".react-flow__node")).to_have_count(64)
        tab("BOM")
        page.get_by_text("256 vị trí", exact=True).click()
        page.get_by_role("button", name="pack-4-cell-22", exact=True).click()
        tab("Mô hình 3D")
        expect(page.get_by_label("Cụm lắp ráp")).to_have_value("pack-4")
        expect(page.locator(".module-part-source")).to_contain_text("pack-4-cell-22")
        page.get_by_role("button", name="Trường nhiệt CFD", exact=True).click()
        expect(page.get_by_label("Cụm lắp ráp")).to_have_value("pack-1")
        expect(page.get_by_role("button", name="Trường nhiệt CFD", exact=True)).to_have_attribute("aria-pressed", "true")
        with page.expect_download() as download:
            page.get_by_role("button", name="STEP", exact=True).click()
        assert download.value.suggested_filename == "pack-1.step"
        page.get_by_role("button", name="Render Pack 1", exact=True).click()
        expect(page.get_by_text("Đã tạo bản render", exact=True)).to_be_visible()
        expect(page.get_by_text("C:/Render", exact=True)).to_be_visible()
        if args.render:
            with TemporaryDirectory() as directory:
                receipt = Path(directory) / "render.json"
                receipt.write_text(json.dumps({"draftHash": "wrong"}))
                page.get_by_role("button", name="Mở bản render", exact=True).click()
                picker = page.get_by_label("Tệp render Blender")
                render = page.get_by_role("region", name="Bản render Blender")
                picker.set_input_files([args.render / "powerstack.glb", receipt])
                expect(render.get_by_role("alert")).to_have_text("Tệp render không khớp bản nháp đang mở.")
                picker.set_input_files([args.render / "powerstack.glb", args.render / "render.json"])
                expect(render.locator("canvas")).to_be_visible()
                expect(render.get_by_text("chi tiết · PBR", exact=False)).to_be_visible()
                render.get_by_role("button", name="Về mô hình CAD", exact=True).click()
        tab("Mô phỏng")
        pack = page.get_by_role("region", name="Mô phỏng từng pack")
        expect(pack.get_by_text("Làm mát cold plate · OpenFOAM", exact=True)).to_be_visible()
        pack.get_by_label("Pack mô phỏng", exact=True).select_option("run-3")
        expect(pack.get_by_text("28 °C", exact=True)).to_be_visible()
        expect(pack.get_by_text("Quá áp", exact=True)).to_be_visible()
        expect(pack.get_by_text("Làm mát cold plate · OpenFOAM", exact=True)).to_have_count(0)
        browser.close()
    print("PowerStack UI smoke passed")


if __name__ == "__main__":
    main()
