import { useEffect, useState } from 'react';
import { CircuitBoard, FolderOpen, FolderPlus, MessageSquareText, Send } from 'lucide-react';
import { ProjectWorkspace } from './ProjectWorkspace';
import type { Project } from './contracts';
import { localRequest, problem, projectPath } from './transport';

type Note = {id:string;text:string;createdAt:string;author:string};
function ProjectChat({id}:{id:string}) {
  const [notes,setNotes] = useState<Note[]>([]);
  const [message,setMessage] = useState('');
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [refresh,setRefresh] = useState(0);
  useEffect(()=>{
    let active=true;
    localRequest<Note[]>(projectPath(id)+'/notes').then(rows=>{if(active)setNotes(rows);}, reason=>{if(active)setError(problem(reason));});
    return ()=>{active=false;};
  },[id,refresh]);
  return <div className="dw-chatbox">
    <header><MessageSquareText size={17}/><h2>Chat dự án</h2></header>
    <small>Nhật ký trao đổi cục bộ</small>
    <div className="dw-messages" role="log">{notes.length ? notes.map(note=><article key={note.id}><b>{note.author}</b><time>{note.createdAt}</time><p>{note.text}</p></article>) : <p>Chưa có trao đổi trong dự án.</p>}</div>
    <form onSubmit={async e=>{
      e.preventDefault(); if(!message.trim() || busy)return;
      setBusy(true);setError('');
      try {await localRequest<Note>(projectPath(id)+'/notes',{text:message.trim()});setMessage('');setRefresh(n=>n+1);}
      catch(reason){setError(problem(reason));}finally{setBusy(false);}
    }}>
      <label>Ghi chú dự án<textarea value={message} onChange={e=>setMessage(e.target.value)} maxLength={4000}/></label>
      <button className="button" disabled={busy||!message.trim()}><Send size={14}/>Gửi ghi chú</button>
    </form>
    {error&&<p role="alert">{error}</p>}
  </div>;
}

export function BrowserHost({onExit,skin}:{onExit?:()=>void;skin?:'daylight'|'graphite'}) {
  const [projects,setProjects] = useState<Project[]>([]);
  const [active,setActive] = useState<Project>();
  const [entry,setEntry] = useState<'review'|'survey'|'equipment'>('equipment');
  const [title,setTitle] = useState('');
  const [busy,setBusy] = useState(true);
  const [error,setError] = useState('');
  const [dirty,setDirty] = useState(false);
  const [refresh,setRefresh] = useState(0);
  function mayLeave() {return !dirty||window.confirm('Bỏ thay đổi chưa lưu để chuyển dự án?');}
  function open(project:Project, tab:'review'|'survey'|'equipment'='equipment') {
    setDirty(false); setEntry(tab);setActive(project);setError('');
    sessionStorage.setItem('bess-open-workspace',project.id);
    if(!onExit){
      const url=new URL(location.href);url.searchParams.set('project',project.id);
      if(tab==='equipment')url.searchParams.delete('tab');else url.searchParams.set('tab',tab);
      history.replaceState(null,'',url);
    }
  }
  function catalog(){
    if(!mayLeave())return;
    setDirty(false);setActive(undefined);sessionStorage.removeItem('bess-open-workspace');
    if(!onExit){const url=new URL(location.href);url.searchParams.delete('project');url.searchParams.delete('tab');history.replaceState(null,'',url);}
  }
  useEffect(()=>{
    let live=true;
    (async()=>{
      try {
        const list=await localRequest<Project[]>('/api/workspaces');
        if(!live)return;setProjects(list);
        const params=new URLSearchParams(location.search);
        const wanted=onExit?null:params.get('project');
        const previous=list.find(p=>p.id===(wanted??sessionStorage.getItem('bess-open-workspace')));
        const tab=params.get('tab');
        if(previous)open(previous,wanted&&(tab==='survey'||tab==='review')?tab:'equipment');
        else if(wanted)setError('Liên kết trỏ tới dự án không có trong danh mục trên máy này.');
      }catch(reason){if(live)setError(problem(reason));}
      finally{if(live)setBusy(false);}
    })();
    return ()=>{live=false;};
  },[refresh]);

  return <div className="studio dw-app" data-skin={skin??(localStorage.getItem('bess-theme')==='graphite'?'graphite':'daylight')}>
    <header className="dw-topbar"><div className="dw-brand"><span><CircuitBoard size={20}/></span>BESS Design Studio</div>
      {active&&<><i/><div className="dw-active-title">{active.title}</div></>}
      <div className="dw-top-actions">{onExit&&<button className="button" onClick={()=>{if(mayLeave())onExit();}}>Công cụ Studio</button>}{active&&<button className="button" disabled={busy} onClick={catalog}><FolderOpen size={15}/>Dự án</button>}</div>
    </header>
    {active?<ProjectWorkspace key={active.id} personal onProjects={catalog} initialTab={entry} project={active} onDirty={setDirty} chat={<ProjectChat id={active.id}/>}/>:
    <main className="dw-landing">
      <header><FolderOpen size={26}/><h1>Dự án thiết kế</h1></header>
      <div className="dw-project-grid"><section><h2>Mở dự án</h2>
        {busy?<p role="status">Đang tải…</p>:projects.length ? <ul>{projects.map(p=><li key={p.id}><button className="dw-project-row" onClick={()=>open(p)}><FolderOpen size={18}/><span><strong>{p.title}</strong><small>{p.id}</small></span></button></li>)}</ul>:<p>Chưa có dự án đã lưu.</p>}
        {error&&<><p role="alert">{error}</p><button className="button" onClick={()=>{setBusy(true);setError('');setRefresh(n=>n+1);}}>Tải lại danh sách</button></>}
      </section><section><h2>Tạo dự án trống</h2>
        <form onSubmit={async e=>{
          e.preventDefault(); if(busy||!title.trim())return;
          setBusy(true);setError('');
          try {const p=await localRequest<Project>('/api/workspaces',{title:title.trim()});setProjects(all=>[...all,p]);setTitle('');open(p);}
          catch(reason){setError(problem(reason));}finally{setBusy(false);}
        }}><label>Tên dự án<input value={title} onChange={e=>setTitle(e.target.value)} required maxLength={200} autoComplete="off"/></label>
        <button className="button primary" disabled={busy||!title.trim()}><FolderPlus size={15}/>Tạo dự án</button></form>
      </section></div>
    </main>}
  </div>;
}
