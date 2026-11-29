import { useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { MessageSquare, Send } from 'lucide-react';
import type { CaseId, StudySelection, WorkspaceStudy } from './studyTypes';
import { frameThermal, thermalSample } from './thermalStudyMath';
import type { Snapshot, WorkspaceCall } from '../contracts';
import { SourcesViewer } from '../evidence/SourcesViewer';
import { TwinViewer } from '../evidence/TwinViewer';
import '../evidence/evidence.css';

const signals = {currentA:'I',sourceV:'U nguồn',dropV:'ΔV',lossW:'P_loss'};
const units = {currentA:'A',sourceV:'V',dropV:'V',lossW:'W'};
const fold = (s:string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/gi,'d').toLowerCase();
const caption = (s:StudySelection) => s?.signal ? signals[s.signal] + ' · '+s.ids.join(' / ') : s?.ids.join(' / ');
type Turn = {question:string;answer:string};
type Preview = {value:number; metric:''|'maxC'|'deltaK';scope:''|CaseId;unit:''|'°C'|'K'; ready:boolean};

export function StudyChat({study,frameIndex,caseId,selection,mode,stale,chat,snapshot,call,onOpenCable,onOpenCad}:{
  study:WorkspaceStudy;frameIndex:number;caseId:CaseId;selection:StudySelection;mode:'thermal'|'electrical';stale:boolean;chat:ReactNode;
  snapshot:Snapshot;call:WorkspaceCall;onOpenCable:(id:string)=>void;onOpenCad:()=>void;
}){
  const [active,setActive]=useState<'results'|'notes'|'sources'|'replay'>('results');
  const [text,setText]=useState(''),[turns,setTurns]=useState<Turn[]>([]),[preview,setPreview]=useState<Preview|null>(null);
  const conversation=useRef<HTMLDivElement>(null);
  const data=study.data, seconds=data.frameSeconds[frameIndex];
  const evidenceIds=selection?.ids.length?selection.ids:mode==='thermal'?[]:[data.electrical.routeId];
  const correlationTime=new Date(Date.parse(data.timeOrigin)+seconds*1000).toISOString();
  useLayoutEffect(()=>{
    const log=conversation.current;
    if(log)log.scrollTop=log.scrollHeight;
  },[active,turns.length,preview?.ready]);
  function answer(question:string){
    const query=fold(question);
    if (/\b(nguon|tai lieu|trich dan|citation)\b/.test(query)) {
      setActive('sources');
      return 'Đã mở nguồn dự án'+(evidenceIds.length?' cho '+evidenceIds.join(' / '):'')+'. Chọn ấn bản để đọc đúng vị trí.';
    }
    if (/\b(replay|twin|cam bien)\b/.test(query)) {
      setActive('replay');
      return 'Đã mở replay tại '+seconds+' s để đối chiếu cảm biến và mô phỏng.';
    }
    if (/nguong|gioi han/.test(query)&&/nang|doi|tang|ha|giam|dat|sua/.test(query)){
      const values=query.match(/[-+]?\d+(?:[.,]\d+)?/g)??[];
      const destination=query.match(/(?:\blen|\bxuong|\bsang|\bthanh|\bve|\bden|\bbang)\s+([-+]?\d+(?:[.,]\d+)?)/);
      const absolute=destination?.[1]??(values.length===1&&!/\b(them|bot)\b/.test(query)?values[0]:undefined);
      const value=absolute===undefined?NaN:Number(absolute.replace(',','.'));
      setPreview(null);
      if(Number.isFinite(value)) {
        setPreview({value,metric:'',scope:'',unit:'',ready:false});
        return 'Cần xác định chỉ tiêu, đơn vị và ca áp dụng trước khi xem chênh lệch.';
      }
      return 'Bạn muốn đổi chỉ tiêu nào, sang giá trị và đơn vị nào, cho ca nào?';
    }
    if (/^(?:hay |vui long )?(?:tang|giam|ha|doi|dat|sua|dich|chuyen)\b/.test(query)) {
      setPreview(null);
      return 'Bạn muốn thay đổi đối tượng hoặc chỉ tiêu nào? Nêu giá trị, đơn vị và phạm vi áp dụng để xem trước.';
    }
    const specifiedCase=query.match(/(?:\bca|phuong an)\s+([ab])\b/) ?? query.match(/\b([ab])\s+bi chan\b/);
    const targetCase=(specifiedCase?.[1]?.toUpperCase() as CaseId|undefined)??caseId;
    const stamp=query.match(/(\d+)\s*(?:giay|s\b|phut)/);
    const time=/phut dau/.test(query)?60:stamp?Number(stamp[1])*(stamp[0].includes('phut')?60:1):seconds;
    const index=data.frameSeconds.indexOf(time);
    if(index<0)return 'Không có frame tại '+time+' s trong lần chạy này.';
    const ref=' · '+targetCase+' / '+time+' s';
    if(stale)return 'Kết quả thuộc phiên bản thiết kế cũ'+ref+'. Cần kết quả của thiết kế hiện tại trước khi đánh giá.';
    const words=query.split(/\s+/).map(word=>word.replace(/^[([{]+|[.,!?;:)\]}]+$/g,''));
    const mentioned=data.cellIds.filter(id=>words.includes(fold(id)));
    const asksAboutCell=/cell|nhiet do|dang chon/.test(query);
    const asksAboutExtrema=/tmax|delta|δt|chenh lech|cuc tri|bi chan/.test(query);
    if(mode==='thermal'&&!asksAboutExtrema&&(mentioned.length||asksAboutCell&&selection?.kind==='cell')){
      const ids=mentioned.length?mentioned:selection!.ids;
      const readings=ids.map(id=>{
        const value=thermalSample(data,targetCase,index,data.cellIds.indexOf(id));
        return id+' = '+(value===null?'thiếu mẫu':value+' °C');
      });
      return 'Ca '+targetCase+' tại '+time+' s. '+readings.join(', ')+'. Nguồn: '+data.rackId+' · frame '+time+' s.';
    }
    if(/chan|nhiet|tmax|delta|Δt|cell|nong/i.test(query)||mode==='thermal'){
      const f=frameThermal(data,targetCase,index);
      if(f.max===null||f.delta===null||f.sampleCount<f.totalCount)return 'Thiếu dữ liệu cell'+ref+' ('+f.sampleCount+'/'+f.totalCount+'). Chưa đủ cơ sở so ngưỡng.';
      return 'Ca '+targetCase+' tại '+time+' s. Tmax '+f.max+' °C ở '+f.hotIds.join(', ')+' '+(f.max>data.limits.maxC?'vượt':'đạt')+' ngưỡng '+data.limits.maxC+' °C. ΔT '+f.delta+' K giữa '+f.hotIds.join(', ')+' và '+f.coldIds.join(', ')+' '+(f.delta>data.limits.deltaK?'vượt':'đạt')+' ngưỡng '+data.limits.deltaK+' K. Nguồn: '+data.rackId+' · frame '+time+' s.';
    }
    const e=data.electrical, key=selection?.signal;
    if(key){const value=key!=='sourceV'&&e.currentA[index]==null?null:e[key][index];return e.routeId+' · '+signals[key]+' tại '+time+' s: '+(value==null?'thiếu mẫu':value+' '+units[key])+'. Từ '+e.from+' đến '+e.to+'.';}
    return e.routeId+' · '+time+' s · '+e.from+' → '+e.to+'. I = '+(e.currentA[index]??'—')+' A, U nguồn = '+(e.sourceV[index]??'—')+' V.';
  }
  function send(question:string){
    const prompt=question.trim();
    if(!prompt)return;
    const turn={question:prompt,answer:answer(prompt)};
    setTurns(previous=>[...previous,turn]);
    setText('');
  }
  function submit(e:FormEvent){e.preventDefault();send(text);}
  return <aside className="rs-chat" aria-label="Chat cạnh viewer">
    <header><MessageSquare size={17}/><h2>Chat</h2><div className="rs-chat-tabs"><button aria-pressed={active==='results'} onClick={()=>setActive('results')}>Kết quả</button><button aria-pressed={active==='notes'} onClick={()=>setActive('notes')}>Dự án</button></div></header>
    <div className="rs-chat-context" aria-live="polite"><strong>{caption(selection)|| (mode==='thermal'?data.rackId:data.electrical.routeId)}</strong><span>Ca {selection?.caseId??caseId} · {seconds} s</span></div>
    <small className="rs-provenance">{study.sourceLabel}</small>
    <div className="ev-chat-tools" role="group" aria-label="Ngữ cảnh nghiên cứu"><button className="button" aria-pressed={active==='sources'} onClick={()=>setActive('sources')}>Mở nguồn</button>
      <button className="button" aria-pressed={active==='replay'} onClick={()=>setActive('replay')}>Replay</button>
      <button className="button" onClick={()=>mode==='electrical'&&snapshot.design.routes.some(item=>item.id===data.electrical.routeId)?onOpenCable(data.electrical.routeId):onOpenCad()}>Mở để sửa CAD</button></div>
    {active==='sources'?<div className="ev-chat-panel"><SourcesViewer snapshot={snapshot} call={call} assetIds={evidenceIds} canEdit={false}/></div>:
     active==='replay'?<div className="ev-chat-panel"><TwinViewer snapshot={snapshot} call={call} selection={{kind:selection?.kind??'study',id:evidenceIds[0]??'',time:correlationTime}} canEdit={false} preferredReplayId="study-ab"/></div>:
     active==='notes'?chat:<><div className="rs-conversation" role="log" ref={conversation}>{turns.map((t,i)=><article key={i}><p className="rs-question">{t.question}</p><p>{t.answer}</p></article>)}
      {!turns.length&&<button className="rs-prompt" onClick={()=>send(mode==='thermal'?'Vì sao A bị chặn ở phút đầu?':'Đọc tín hiệu đang chọn')}>{mode==='thermal'?'Vì sao A bị chặn ở phút đầu?':'Đọc tín hiệu đang chọn'}</button>}
      {preview&&<form className="rs-preview" onSubmit={e=>{e.preventDefault();setPreview({...preview,ready:true});}}>
        <strong>Đề xuất ngưỡng so thử</strong>
        <label>Chỉ tiêu<select required value={preview.metric} onChange={e=>setPreview({...preview,metric:e.target.value as Preview['metric'],ready:false})}><option value="">Chọn chỉ tiêu</option><option value="maxC">Tmax</option><option value="deltaK">ΔT</option></select></label>
        <label>Đơn vị<select required value={preview.unit} onChange={e=>setPreview({...preview,unit:e.target.value as Preview['unit'],ready:false})}><option value="">Chọn đơn vị</option><option>°C</option><option>K</option></select></label>
        <label>Phạm vi<select required value={preview.scope} onChange={e=>setPreview({...preview,scope:e.target.value as Preview['scope'],ready:false})}><option value="">Chọn ca</option><option value="A">Ca A</option><option value="B">Ca B</option></select></label>
        {preview.metric&&preview.unit&&preview.unit!==(preview.metric==='maxC'?'°C':'K')&&<small role="alert">Đơn vị của Tmax là °C; ΔT dùng K.</small>}
        {preview.ready&&preview.metric&&<output>Ca {preview.scope} · {preview.metric==='maxC'?'Tmax':'ΔT'}: {data.limits[preview.metric]} → {preview.value} {preview.unit} · chỉ xem trước</output>}
        <div><button className="button" disabled={!preview.scope||!preview.metric||preview.unit!==(preview.metric==='maxC'?'°C':'K')}>Xem chênh lệch</button>
        <button type="button" className="button" onClick={()=>{setPreview(null);setTurns(t=>[...t,{question:'Hủy đề xuất',answer:'Đã hủy. Giữ ngưỡng '+data.limits.maxC+' °C / '+data.limits.deltaK+' K.'}]);}}>Hủy</button></div>
      </form>}</div>
      <form className="rs-compose" onSubmit={submit}><label htmlFor="rs-question">Hỏi về kết quả</label><textarea id="rs-question" rows={2} value={text} maxLength={1600} placeholder="Hỏi về cell, tín hiệu hoặc ngưỡng…" onChange={e=>setText(e.target.value)}/><button className="button" disabled={!text.trim()}><Send size={14}/>Gửi</button></form></>}
  </aside>;
}
