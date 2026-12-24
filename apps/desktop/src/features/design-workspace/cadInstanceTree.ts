import type { CadInstance, CadModel, CadVector } from './contracts';

export function instanceBranch(model:CadModel, rootId:string):CadInstance[] {
  const children=new Map<string,CadInstance[]>();
  for (const item of model.instances) {
    if (!item.parentId) continue;
    const group=children.get(item.parentId)??[];
    group.push(item);
    children.set(item.parentId,group);
  }
  const root=model.instances.find(item=>item.id===rootId);
  const branch=root?[root]:[];
  const seen=new Set([rootId]);
  for(const parent of branch) for(const child of children.get(parent.id)??[]) {
    if(seen.has(child.id)) throw Error('Cây cụm lắp có vòng lặp.');
    seen.add(child.id); branch.push(child);
  }
  return branch;
}

export function copyInstanceBranch(model:CadModel, rootId:string, newId:string, offset:CadVector):CadModel {
  const branch=instanceBranch(model,rootId);
  const root=branch[0];
  if (!root) throw Error('Chọn cấu kiện để tạo bản sao.');
  if (root.anchorPortId && (offset[0] || offset[1])) throw Error('Cổng neo khóa độ dịch X/Y.');
  const occupied=new Set(model.instances.map(i=>i.id));
  const ids=new Map<string,string>();
  for (const item of branch) {
    const id=item===root?newId:newId+'/'+item.id;
    if (!id.trim() || id.length>120 || occupied.has(id)) throw Error('Mã bản sao trống, trùng hoặc dài hơn 120 ký tự: '+id);
    occupied.add(id);ids.set(item.id,id);
  }
  const copies=branch.map(item=>({...item,id:ids.get(item.id)!,
    parentId:item===root ? item.parentId : ids.get(item.parentId!)!,
    positionMm:item===root ? item.positionMm.map((n,i)=>n+offset[i]) as CadVector : [...item.positionMm] as CadVector}));
  return {...model,instances:[...model.instances,...copies]};
}
