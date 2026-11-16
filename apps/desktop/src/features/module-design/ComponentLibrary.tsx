import { Box, Boxes, Check, Search } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { errorMessage, request, type CadResult, type Part, type Selection } from '../../desktop';
import { ComponentInspector, dimensions, type LibraryItem } from './ComponentInspector';
import { ComponentThumbnail, type ComponentMesh } from './ComponentThumbnail';
import { materialFamily } from './componentMaterials';
import type { CadReview, CatalogEntry, ComponentDefinition, ConceptDesign, ConceptSource } from './contracts';
import './component-library.css';

const emptyParts: Part[] = [];
const matchText = (value: string) => value.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '').replace(/đ/g, 'd');

export function ComponentLibrary(props: { entries?: ComponentDefinition[] | null; parts?: Part[]; checks?: CadReview['checks'];
  projectId?: string; workflowId?: string; canApprove?: boolean; focus: (selection: Selection) => void; cad?: CadResult;
  sources?: ConceptSource[]; stepAssets?: ConceptDesign['oemStepAssets']; exportDrawing?: (format: 'pdf' | 'dxf') => Promise<void>;
  theme: 'graphite' | 'daylight' }) {
  return <ComponentLibraryView key={props.projectId ?? 'local'} {...props} />;
}

function ComponentLibraryView({ entries, parts = emptyParts, checks, focus, projectId, workflowId, canApprove, cad,
  sources, stepAssets, exportDrawing, theme }: Parameters<typeof ComponentLibrary>[0]) {
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState<'all' | 'project' | 'shared' | 'materials'>('all');
  const [material, setMaterial] = useState('');
  const [catalog, setCatalog] = useState<CatalogEntry[]>();
  const [failure, setFailure] = useState('');
  const [publishing, setPublishing] = useState('');
  const [chosen, choose] = useState('');
  const [modelId, selectModel] = useState<string>();
  const search = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!projectId) return;
    let active = true;
    const timer = setTimeout(() => {
      const remoteQuery = query.trim();
      void request('studio_concept_catalog', { projectId, query: remoteQuery || undefined }).then((response) => {
        if (active) { setCatalog(response.items); setFailure(''); }
      }, (error) => { if (active) setFailure(errorMessage(error)); });
    }, 160);
    return () => { active = false; clearTimeout(timer); };
  }, [projectId, workflowId, query]);

  const allItems = useMemo(() => {
    const list = new Map<string, LibraryItem>();
    for (const definition of entries ?? []) list.set(definition.version, { definition });
    for (const stored of catalog ?? []) {
      const version = stored.definition.version;
      const previous = list.get(version);
      list.set(version, { ...stored, approved: stored.approved || !!previous?.approved, owned: stored.owned || !!previous?.owned });
    }
    return list;
  }, [entries, catalog]);
  const { byVersion, childParts } = useMemo(() => {
    const byVersion = new Map<string, Part[]>();
    const childParts = new Map<string, Part[]>();
    for (const part of parts) {
      if (part.componentVersion) {
        const group = byVersion.get(part.componentVersion) ?? [];
        group.push(part); byVersion.set(part.componentVersion, group);
      }
      if (part.parentId) {
        const siblings = childParts.get(part.parentId) ?? [];
        siblings.push(part); childParts.set(part.parentId, siblings);
      }
    }
    return { byVersion, childParts };
  }, [parts]);

  const model = useMemo(() => {
    const byPart = new Map(cad?.meshes.map((mesh) => [mesh.partId, mesh]));
    const groups = new Map<string, ComponentMesh[]>();
    for (const instances of byVersion.values()) {
      const first = instances[0];
      for (const part of modelId && modelId !== first.id ? [first, ...instances.filter(({ id }) => id === modelId)] : [first]) {
        const components: ComponentMesh[] = [];
        const seen = new Set<string>();
        const pending = [part];
        while (pending.length) {
          const child = pending.pop()!;
          if (seen.has(child.id)) continue;
          seen.add(child.id);
          const mesh = byPart.get(child.id);
          if (mesh?.positions.length && mesh.indices.length) components.push({ part: child, mesh });
          pending.push(...(childParts.get(child.id) ?? []));
        }
        groups.set(part.id, components);
      }
    }
    return groups;
  }, [cad, byVersion, childParts, modelId]);
  const term = matchText(query.trim());
  const materials = useMemo(() => {
    const result = new Map<string, number>();
    for (const { definition } of allItems.values()) {
      const name = materialFamily(definition.material);
      if (name) result.set(name, (result.get(name) ?? 0) + 1);
    }
    return Array.from(result).sort(([a], [b]) => a.localeCompare(b, 'vi'));
  }, [allItems]);
  const listed = Array.from(allItems.values()).filter(({ definition: d, approved, owned }) => {
    if (scope === 'project' && !(owned || byVersion.has(d.version))) return false;
    if (scope === 'shared' && !approved) return false;
    if (scope === 'materials' && (!materialFamily(d.material) || (material && d.material !== material))) return false;
    return !term || matchText([d.name, d.code, d.kind, d.material, d.purpose, d.description].join(' ')).includes(term);
  }).sort((a, b) => {
    const aPart = byVersion.get(a.definition.version)?.[0];
    const bPart = byVersion.get(b.definition.version)?.[0];
    return Number(!!bPart) - Number(!!aPart) || Number(!!bPart && !!childParts.get(bPart.id)?.length) -
      Number(!!aPart && !!childParts.get(aPart.id)?.length) || a.definition.name.localeCompare(b.definition.name, 'vi');
  });
  const selection = allItems.get(chosen);
  const instances = selection ? byVersion.get(selection.definition.version) ?? emptyParts : emptyParts;
  const selectedPart = instances.find(({ id }) => id === modelId) ?? instances[0];
  const childCounts = new Map<string, number>();
  for (const { componentVersion } of selectedPart ? childParts.get(selectedPart.id) ?? [] : []) {
    if (componentVersion) childCounts.set(componentVersion, (childCounts.get(componentVersion) ?? 0) + 1);
  }
  const children = [...childCounts].flatMap(([version, count]) => {
    const item = allItems.get(version);
    return item ? [{ ...item, count }] : [];
  });
  const directChecks = (selection && selectedPart ? checks?.filter((check) => check.partIds.includes(selectedPart.id)
    || !check.partIds.length && check.status !== 'fail' && selection.definition.rules?.includes(check.id)) : []) ?? [];
  const assets = sources?.filter(({ partId, candidateKinds }) =>
    partId ? partId === selectedPart?.id : candidateKinds?.includes(selection?.definition.kind ?? '')) ?? [];
  const exactStep = stepAssets?.find(({ partId }) => partId === selectedPart?.id);

  async function publish(version: string) {
    if (!projectId || publishing) return;
    setPublishing(version); setFailure('');
    try {
      const entry = await request('studio_publish_component', { projectId, version });
      setCatalog((previous) => [...(previous?.filter(({ definition }) => definition.version !== version) ?? []), entry]);
    } catch (error) { setFailure(errorMessage(error)); }
    finally { setPublishing(''); }
  }
  function open(version: string) { choose(version); selectModel(undefined); }
  function close() {
    choose('');
    if (opener.current?.isConnected) opener.current.focus();
    else search.current?.focus();
  }

  return <section className="component-catalog" aria-label="Kho linh kiện" onKeyDown={(event) => {
    if (event.key === 'Escape' && selection) { event.stopPropagation(); close(); }
  }}>
    <header className="component-catalog-header">
      <h2><Boxes size={21} aria-hidden="true" /> Kho linh kiện</h2>
      <label className="component-catalog-search"><Search size={17} aria-hidden="true" />
        <input ref={search} type="search" aria-label="Tìm linh kiện" placeholder="Tìm tên, mã, vật liệu…" maxLength={120}
          value={query} onChange={(event) => setQuery(event.target.value)} /></label>
    </header>
    <div className="component-catalog-tools">
      <nav aria-label="Lọc kho linh kiện">{(['all', 'project', 'shared', 'materials'] as const).map((id) =>
        (projectId || id !== 'shared') && <button type="button" aria-pressed={scope === id} key={id}
          onClick={() => { setScope(id); setMaterial(''); }}>{{ all: 'Tất cả', project: 'Trong bản lắp', shared: 'Kho chung', materials: 'Vật liệu' }[id]}</button>)}</nav>
      <span aria-live="polite">{listed.length} phiên bản</span>
    </div>
    {scope === 'materials' && !!materials.length && <label className="component-material-filter">
      Vật liệu <select value={material} onChange={(event) => setMaterial(event.target.value)}>
        <option value="">Tất cả vật liệu</option>{materials.map(([name, count]) => <option key={name} value={name}>{name} ({count})</option>)}
      </select>
    </label>}
    {failure && <p className="module-error" role="alert">{failure}</p>}
    <div className={'component-workbench' + (selection ? ' has-inspector' : '')}>
      <div className="component-tiles">
        {listed.map(({ definition, approved }) => {
          const first = byVersion.get(definition.version)?.[0];
          return <button type="button" className="component-tile" aria-pressed={chosen === definition.version} key={definition.version}
            onClick={(event) => { opener.current = event.currentTarget; open(definition.version); }}>
            <ComponentThumbnail definition={definition} meshes={first ? model.get(first.id) : undefined} projectId={projectId} />
            <span className="component-tile-facts"><strong>{definition.name}</strong><small>{dimensions(definition)}</small></span>
            <span className="component-tile-code"><span>{definition.code}</span>{approved && <Check size={14} role="img" aria-label="Đã duyệt" />}</span>
          </button>;
        })}
        {!listed.length && <div className="component-empty"><Box size={25} aria-hidden="true" />
          <p>{allItems.size || query ? 'Không có linh kiện phù hợp.' : projectId && !catalog && !failure ? 'Đang tải kho linh kiện…' : 'Kho linh kiện trống.'}</p>
        </div>}
      </div>
      {selection && <ComponentInspector key={selection.definition.version} item={selection} instances={instances} modelId={selectedPart?.id}
        models={selectedPart ? model.get(selectedPart.id) : undefined} selectModel={selectModel} children={children} checks={directChecks}
        sources={assets} step={exactStep} projectId={projectId} canPublish={!!canApprove && (!publishing || publishing === chosen)}
        publishing={publishing === chosen} publish={() => { void publish(chosen); }} choose={open} focus={focus} close={close}
        exportDrawing={exportDrawing} theme={theme} />}
    </div>
  </section>;
}
