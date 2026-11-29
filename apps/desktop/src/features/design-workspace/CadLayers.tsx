import { useState, type FormEvent } from 'react';
import type { CadLayer, CadModel } from './contracts';

// A saved lock still protects this revision while an unlock is being previewed.
export function protectedCadBranches(model?: CadModel, saved?: CadModel) {
  const branches = new Map<string, string>();
  for (const source of [saved, model]) {
    if (!source?.layers?.length) continue;
    const locked = new Set(source.layers.filter(layer => layer.locked).map(layer => layer.id));
    const parents = new Map(source.instances.map(item => [item.id, item.parentId]));
    for (const item of source.instances) {
      if (!item.layerId || !locked.has(item.layerId)) continue;
      let id: string | null | undefined = item.id;
      while (id && !branches.has(id)) {
        branches.set(id, item.layerId);
        id = parents.get(id);
      }
    }
  }
  return branches;
}

type Props = {
  model: CadModel; saved?: CadModel; disabled: boolean;
  stage: (model: CadModel) => Promise<boolean>;
};

export function CadLayers({ model, saved, disabled, stage }: Props) {
  const [error,setError] = useState('');
  const layers = model.layers ?? [];
  const savedLocked = new Set(saved?.layers?.filter(layer => layer.locked).map(layer => layer.id));
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form=event.currentTarget, data=new FormData(form);
    const id=String(data.get('layerId')??'').trim(), label=String(data.get('layerLabel')??'').trim();
    if (!id || !label || layers.some(layer=>layer.id===id)) {
      setError('Nhập mã lớp mới và tên lớp.');return;
    }
    setError('');
    if (await stage({...model,layers:[...layers,{id,label,locked:false}]})) form.reset();
  }
  function toggle(layer: CadLayer) {
    setError('');
    void stage({...model,layers:layers.map(item=>item.id===layer.id?{...item,locked:!item.locked}:item)});
  }
  return <details className="dw-cad-library"><summary>Lớp CAD ({layers.length})</summary>
    <fieldset disabled={disabled}>
      <form className="dw-fields" onSubmit={event=>void create(event)}>
        <label>Mã lớp<input name="layerId" required maxLength={120}/></label>
        <label>Tên lớp<input name="layerLabel" required maxLength={120}/></label>
        <button className="button" type="submit">Thêm lớp</button>
      </form>
      {!!layers.length&&<ul className="dw-cad-layers">{layers.map(layer=>{
        const count=model.instances.filter(item=>item.layerId===layer.id).length;
        return <li key={layer.id}><span><b>{layer.label}</b> · {layer.id} · {count} cấu kiện</span>
          <button type="button" className="button" onClick={()=>toggle(layer)}>{layer.locked?'Mở khóa':'Khóa'} lớp {layer.id}</button>
          {!layer.locked && savedLocked.has(layer.id) && <small>Lưu phiên bản để áp dụng mở khóa.</small>}
          {!layer.locked && !savedLocked.has(layer.id) && !count && <button type="button" className="button"
            onClick={()=>void stage({...model,layers:layers.filter(item=>item.id!==layer.id)})}>Gỡ lớp {layer.id}</button>}
        </li>;
      })}</ul>}
    </fieldset>
    {error&&<p role="alert">{error}</p>}
  </details>;
}
