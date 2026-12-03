import { useEffect, useRef, useState } from 'react';
import type { WorkspaceCall } from '../contracts';
import { problem } from '../transport';
import type { TwinContext } from './contracts';
import { downloadJSON } from './helpers';

export function TwinSampleExport({context, projectId, revision, call}:{
  context:TwinContext;projectId:string;revision:number;call:WorkspaceCall;
}) {
  const {replay,binding,frame}=context;
  const [error,setError]=useState(''),[busy,setBusy]=useState(false);
  const sequence=useRef(0);
  useEffect(()=>{
    setError(''); setBusy(false);
    return ()=>{sequence.current++;};
  },[replay.artifactSha256,binding.assetId,frame.timestamp,projectId,revision]);
  async function exportSample(){
    const request=++sequence.current;
    setBusy(true);setError('');
    try{
      const sample=await call('export_design_twin_sample',{expectedRevision:revision,replayId:replay.id,
        replaySha256:replay.artifactSha256,assetId:binding.assetId,timestamp:frame.timestamp});
      if(request!==sequence.current)return;
      if(sample.projectId!==projectId||sample.revision!==revision||sample.timestamp!==frame.timestamp||
        sample.assetId!==binding.assetId||sample.replaySha256!==replay.artifactSha256){
        throw Error('Mẫu nhận được không khớp với lựa chọn.');
      }
      downloadJSON(replay.id+'-'+binding.assetId+'.json',sample);
    }catch(e){if(sequence.current===request)setError(problem(e));}
    finally{if(sequence.current===request)setBusy(false);}
  }
  return <>
    <button type="button" className="button" disabled={busy||!replay.sourceVersionId} onClick={()=>void exportSample()}>Xuất mẫu đang chọn</button>
    {!replay.sourceVersionId&&<small>Cần gắn ấn bản nguồn để xuất mẫu.</small>}
    {error&&<p className="dw-warning" role="alert">{error}</p>}
  </>;
}
