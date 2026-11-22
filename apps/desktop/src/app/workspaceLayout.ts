import { Orientation, type DockviewApi, type SerializedDockview } from 'dockview-react';

export const panelTitles = {
  c1review: 'Tuyến C1 · Kiểm và duyệt',
  explorer: 'Thiết bị', diagram: 'Sơ đồ điện', scene: 'Mô hình 3D', inspector: 'Thuộc tính',
  problems: 'Vấn đề', cables: 'Bảng cáp', standards: 'Quy chuẩn', simulations: 'Mô phỏng', research: 'Hồ sơ áp dụng',
  drawings: 'Bản vẽ', bom: 'BOM', components: 'Kho linh kiện', installation: 'Lắp đặt', agent: 'Chat', knowledge: 'Tri thức',
};

export const dockRegions = {
  'explorer-group': { label: 'Thanh bên trái', panels: ['explorer'], direction: 'left', minimumWidth: 130, maximumWidth: 275, initialWidth: 204 },
  'diagram-group': { label: 'Trình chỉnh sửa', panels: ['diagram', 'drawings', 'installation'], direction: 'left', minimumWidth: 170 },
  'scene-group': { label: 'Vùng xem 3D', panels: ['scene', 'c1review', 'simulations', 'research', 'knowledge', 'components'], direction: 'right', minimumWidth: 220 },
  'inspector-group': { label: 'Thanh bên phải', panels: ['agent', 'inspector', 'standards'], direction: 'right', minimumWidth: 228, maximumWidth: 540, initialWidth: 345 },
  'problems-group': { label: 'Bảng dưới', panels: ['problems', 'cables', 'bom'], direction: 'below', minimumWidth: 300, initialHeight: 178 },
} as const;

export type PanelId = keyof typeof panelTitles;
export type RegionId = keyof typeof dockRegions;
export type WorkspaceMode = 'study' | 'module';

const layoutKey = 'bess-workbench-layout-v2';
const compactPanels: PanelId[] = ['explorer', 'scene', 'agent', 'problems'];
const modulePanels: PanelId[] = ['scene', 'components', 'diagram', 'problems', 'bom', 'simulations', 'explorer', 'agent', 'research', 'knowledge', 'inspector', 'c1review'];
const initialModulePanels: PanelId[] = modulePanels.slice(0, 8);
const defaultsKey = 'bess-workbench-default-regions-v1';
const regionIds = Object.keys(dockRegions) as RegionId[];
const defaultRegions = Object.fromEntries(regionIds.flatMap((region) =>
  dockRegions[region].panels.map((panel) => [panel, region]))) as Record<PanelId, RegionId>;
const moduleRegions: Partial<Record<PanelId, RegionId>> = {
  agent: 'inspector-group', inspector: 'inspector-group',
  problems: 'problems-group', bom: 'problems-group',
};

function getSaved<T>(key: string): T | undefined {
  try { return JSON.parse(localStorage.getItem(key) ?? 'null') ?? undefined; }
  catch { return undefined; }
}

const storageKey = (key: string, mode: WorkspaceMode) => mode === 'module' ? key + '-module' : key;

export function titlesFor(mode: WorkspaceMode): Partial<Record<PanelId, string>> {
  const { components: _, ...studyTitles } = panelTitles;
  return mode === 'module' ? Object.fromEntries(modulePanels.map((id) => [id,
    id === 'explorer' ? 'Tổng quan' : id === 'inspector' ? 'Điều khiển' : panelTitles[id]])) : studyTitles;
}

export function regionOf(panel: PanelId, mode: WorkspaceMode = 'study') {
  const region = getSaved<Partial<Record<PanelId, RegionId>>>(storageKey(defaultsKey, mode))?.[panel];
  if (region && Object.hasOwn(dockRegions, region)) return region;
  if (mode === 'module') return moduleRegions[panel] ?? 'scene-group';
  return defaultRegions[panel];
}

export function setDefaultRegion(panel: PanelId, region: RegionId, mode: WorkspaceMode = 'study') {
  const key = storageKey(defaultsKey, mode);
  const saved = getSaved<Partial<Record<PanelId, RegionId>>>(key);
  localStorage.setItem(key, JSON.stringify({ ...saved, [panel]: region }));
}

export function ensureRegion(api: DockviewApi, id: RegionId) {
  const existing = api.groups.find((group) => group.id === id);
  if (existing) return existing;
  const region = dockRegions[id];
  const neighbor = id === 'scene-group' ? api.getGroup('diagram-group')
    : id === 'diagram-group' ? api.getGroup('scene-group') : undefined;
  return api.addGroup({ id, direction: region.direction, ...(neighbor && { referenceGroup: neighbor.id }),
    constraints: { minimumWidth: region.minimumWidth, maximumWidth: 'maximumWidth' in region ? region.maximumWidth : undefined },
    initialWidth: 'initialWidth' in region ? region.initialWidth : undefined,
    initialHeight: 'initialHeight' in region ? region.initialHeight : undefined });
}

export function openWorkspacePanel(api: DockviewApi, id: PanelId, mode: WorkspaceMode = 'study') {
  const title = titlesFor(mode)[id];
  if (!title) return;
  const existing = api.getPanel(id);
  const group = existing?.group ?? ensureRegion(api, regionOf(id, mode));
  if (!group.api.isVisible) group.api.setVisible(true);
  if (existing) existing.api.setActive();
  else api.addPanel({ id, component: id, title, position: { referenceGroup: group.id }, renderer: rendererOf(id, mode) });
}

function rendererOf(id: PanelId, mode: WorkspaceMode) {
  return (mode === 'module' ? id === 'agent' : id === 'inspector') ? 'always' : undefined;
}

export function defaultLayout(api: DockviewApi, mode: WorkspaceMode = 'study') {
  type GridNode = SerializedDockview['grid']['root'];
  const panels = mode === 'module' ? initialModulePanels : compactPanels;
  const titles = titlesFor(mode);
  const group = (id: RegionId, size: number): GridNode => {
    const { minimumWidth, maximumWidth } = { maximumWidth: undefined, ...dockRegions[id] };
    const views = panels.filter((panel) => regionOf(panel, mode) === id);
    return { type: 'leaf', size, visible: views.length > 0 || id === 'scene-group',
      data: { id, views, activeView: views[0], constraints: { minimumWidth, maximumWidth } } };
  };
  const width = api.width || 1380;
  const height = api.height || 700;
  const left = Math.min(204, Math.round(width * 0.15));
  const right = Math.max(228, Math.min(345, Math.round(width * 0.26)));
  const center = width - left - right;
  const scene = Math.round(center * 0.57);
  const bottom = Math.min(178, Math.round(height * 0.27));
  api.fromJSON({
    activeGroup: 'scene-group',
    panels: Object.fromEntries(panels.map((id) => [id, { id, title: titles[id], contentComponent: id, renderer: rendererOf(id, mode) }])),
    grid: {
      width, height, orientation: Orientation.HORIZONTAL,
      root: { type: 'branch', size: width, data: [
        group('explorer-group', left),
        { type: 'branch', size: center, data: [
          { type: 'branch', size: height - bottom, data: [
            group('diagram-group', center - scene), group('scene-group', scene),
          ] },
          group('problems-group', bottom),
        ] },
        group('inspector-group', right),
      ] },
    },
  });
  persistLayout(api, mode);
}

export function persistLayout(api: DockviewApi, mode: WorkspaceMode = 'study') {
  try { localStorage.setItem(storageKey(layoutKey, mode), JSON.stringify(api.toJSON())); }
  catch { /* Docking remains available even when local storage is unavailable. */ }
}

export function restoreLayout(api: DockviewApi, mode: WorkspaceMode = 'study') {
  const saved = getSaved<SerializedDockview>(storageKey(layoutKey, mode));
  const titles = titlesFor(mode);
  if (saved) {
    try {
      if (Object.entries(saved.panels).every(([id, panel]) => Object.hasOwn(titles, id) && panel.contentComponent === id)) {
        api.fromJSON(saved);
        api.getPanel('agent')?.api.setTitle(panelTitles.agent);
        if (mode === 'module' && !Object.hasOwn(saved.panels, 'components')) {
          const active = api.activePanel;
          openWorkspacePanel(api, 'components', mode);
          active?.api.setActive();
        }
        if (api.groups.length) return;
      }
    } catch { /* Rebuild a usable layout after a damaged local snapshot. */ }
  }
  defaultLayout(api, mode);
}
