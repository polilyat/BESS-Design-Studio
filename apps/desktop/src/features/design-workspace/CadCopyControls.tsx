import { useState } from 'react';
import type { CadInstance, CadModel, CadVector } from './contracts';
import { copyInstanceBranch, instanceBranch } from './cadInstanceTree';

export function CadCopyControls({model,instance,locked,stage}:{model:CadModel;instance:CadInstance;locked:boolean;
  stage:(model:CadModel,id?:string)=>Promise<boolean>}) {
  const [error,setError]=useState('');
  const subtree=instanceBranch(model,instance.id);
  return <details><summary>Nhân bản hoặc gỡ cấu kiện · {instance.id}</summary>
    <fieldset disabled={locked}><form className="dw-fields" onSubmit={event=>{
      event.preventDefault();
      const form=new FormData(event.currentTarget);
      const id=String(form.get('id')??'').trim();
      const offset=['X','Y','Z'].map(a=>Number(form.get(a)??0)) as CadVector;
      try {const next=copyInstanceBranch(model,instance.id,id,offset);setError('');void stage(next,id);}
      catch(failure){setError(failure instanceof Error?failure.message:String(failure));}
    }}>
      <label>Mã gốc bản sao<input name="id" required maxLength={120}/></label>
      {['X','Y','Z'].map(axis=><label key={axis}>Dịch {axis} cục bộ (mm)<input name={axis} type="number" step="any" defaultValue="0"
        required readOnly={!!instance.anchorPortId && axis!=='Z'}/></label>)}
      <button className="button">Nhân bản {subtree.length} cấu kiện</button>
    </form>
    <button className="button" onClick={()=>{
      const ids=new Set(subtree.map(item=>item.id));
      void stage({...model,instances:model.instances.filter(item=>!ids.has(item.id))});
    }}>Gỡ {subtree.length} cấu kiện khỏi bản nháp</button>
    </fieldset>{error&&<p role="alert">{error}</p>}
  </details>;
}
