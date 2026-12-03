import { useEffect,useRef,useState } from 'react';
import { localRequest,projectPath,problem } from './transport';

type Backup={reference:string;sha256:string;revision:number;byteLength:number};
type Restored=Backup & {projectId:string;designRevision:number;cadRevision:number;decisionCount:number;report:string};

export function LocalRecovery({projectId,revision,locked,visit}:{visit:number;projectId:string;revision:number;locked:boolean}){
  const [backups,setBackups]=useState<Backup[]>([]),[selected,select]=useState('');
  const [restored,setRestored]=useState<Restored>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const panel=useRef<HTMLDetailsElement>(null);
  useEffect(()=>{
    if(visit&&panel.current){panel.current.open=true;panel.current.scrollIntoView({block:'nearest'});}
  },[visit]);
  const rpc=projectPath(projectId)+'/rpc';
  useEffect(()=>{
    let active=true;
    localRequest<Backup[]>(rpc,{method:'list_local_backups',params:{}}).then(rows=>{
      if(active){setBackups(rows);select(rows[0]?.reference??'');}
    },err=>{if(active)setError(problem(err));});
    return ()=>{active=false;};
  },[rpc]);
  async function perform(backup:boolean){
    setBusy(true);setError('');setRestored(undefined);
    try{
      if(backup){
        const row=await localRequest<Backup>(rpc,{method:'backup_local_workspace',params:{expectedRevision:revision}});
        setBackups(old=>[row,...old.filter(item=>item.reference!==row.reference)]);select(row.reference);
      }else{
        const result=await localRequest<Restored>(rpc,{method:'reopen_local_backup',params:{reference:selected}});
        if(result.projectId!==projectId||result.reference!==selected)throw Error('Bản phục hồi khác dự án hoặc biên nhận.');
        setRestored(result);
      }
    }catch(err){setError(problem(err));}finally{setBusy(false);}
  }
  return <details ref={panel}><summary>Sao lưu và phục hồi hồ sơ kỹ thuật</summary><p>Bản sao trên máy bao gồm cơ sở dữ liệu kỹ thuật, lịch sử và chữ ký của dự án đang mở.</p>
    <button className="button" disabled={busy||locked} onClick={()=>void perform(true)}>Sao lưu hồ sơ R{revision}</button>
    {!!backups.length&&<><label>Bản sao kỹ thuật<select value={selected} onChange={e=>{select(e.target.value);setRestored(undefined);}}>
      {backups.map(b=><option key={b.reference} value={b.reference}>R{b.revision} · {b.sha256.slice(0,12)} · {b.byteLength} byte</option>)}</select></label>
      <button className="button" disabled={busy||locked||!selected} onClick={()=>void perform(false)}>Khôi phục và mở bản sao chỉ đọc</button></>}
    {error&&<p role="alert">{error}</p>}
    {restored&&<><p role="status">Đã mở bản phục hồi R{restored.revision} · thiết kế {restored.designRevision} · CAD {restored.cadRevision} · {restored.decisionCount} quyết định</p>
      <iframe sandbox="" title="Báo cáo từ bản phục hồi" srcDoc={restored.report} style={{width:'100%',height:'26rem',border:0}}/></>}
  </details>;
}
