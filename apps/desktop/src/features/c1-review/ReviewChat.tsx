import { useEffect, useRef, useState } from 'react';
import { number } from '../../desktop';
import type { ReviewFocus } from './C1ReviewPanel';
import { cellName } from './ThermalSection';

export function ReviewChat({ focus }: { focus:ReviewFocus }) {
  const [text,setText]=useState('');
  const [log,setLog]=useState<{question:string;answer:string;rev:number}[]>([]);
  const end=useRef<HTMLDivElement>(null);
  const {saved,selected}=focus, a=saved.analysis;
  const port=a.ports[selected], conflict=a.conflicts.find(item=>item.objectId===selected);
  const thermalMetric=selected==='e38-max'?'Tmax':selected==='e38-delta'?'ΔT':undefined;
  const subject=thermalMetric?'E38 · '+thermalMetric+' · '+cellName(a.thermal.maxCell)+(selected==='e38-delta'?' ↔ '+cellName(a.thermal.minCell):''):
    port?.label??a.obstacles.find(o=>o.id===selected)?.label??selected;
  useEffect(()=>{end.current?.scrollIntoView({block:'nearest'});},[log]);
  function reply(question:string) {
    const query=question.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/đ/g,'d');
    let answer:string;
    if(/nhiet|tmax|delta|δt|pouch/.test(query))answer='Ca E38 tại '+a.thermal.timeS+' s. Tmax '+number(a.thermal.tMaxC)+' °C tại '+a.thermal.maxCell+', ΔT '+number(a.thermal.deltaTK)+' K giữa '+a.thermal.maxCell+' và '+a.thermal.minCell+'. Nguồn '+a.thermal.source+'.';
    else if(/duyet|bao cao|trang thai|bi chan/.test(query))answer=(saved.decision?'Quyết định đã ghi: '+(saved.decision.decision==='approve'?'duyệt concept':'tạm giữ')+'. '+saved.decision.note:!saved.checked?'Cần chạy kiểm trên phiên bản này.':saved.conceptReady?'Đủ điều kiện trình duyệt concept.':'Cần hoàn thành khảo sát và xử lý các mục chưa đạt.')+' Phát hành kỹ thuật cần dữ liệu OEM và xác nhận công trình.';
    else if(/tuyen|chieu dai|sut ap|dien tro/.test(query))answer=a.route.connected?'Tuyến DC dài '+number(a.route.lengthMm)+' mm. Ở '+number(a.electrical.currentA)+' A, sụt áp theo mô hình là '+number(a.electrical.dropV)+' V. '+(a.route.polarityPass?'Đúng cực tính.':'Đấu sai cực.'):'Tuyến đang hở tại đầu PCS.';
    else if(/nguon|doi tuong|cong|toa do|va cham|vi tri/.test(query))answer=subject+' · '+(thermalMetric?a.thermal.source:port?port.point.join(' / ')+' mm. '+port.provenance:conflict?conflict.point.map(v=>number(v)).join(' / ')+' mm. '+conflict.locator:a.registration.locator);
    else answer='Có thể tra tọa độ của đối tượng đang chọn, chiều dài tuyến, kết quả nhiệt hoặc điều kiện duyệt trên bản lưu này.';
    setLog(old=>[...old.slice(-15),{question,answer,rev:saved.revision}]);setText('');
  }
  return <aside className="c1-review c1-chat"><header><div className="c1-eyebrow"><span>Hồ sơ cục bộ</span><span>r{saved.revision}</span></div><h2>Chat kỹ thuật</h2>
    <p>{subject}</p></header>
    <div className="c1-prompts">{['Nguồn của đối tượng?','Điều kiện duyệt?','Kết quả nhiệt?'].map(q=><button className="button" key={q} onClick={()=>reply(q)}>{q}</button>)}</div>
    <div className="c1-log" role="log">{log.map((m,i)=><article key={i}><strong>{m.question}</strong><p>{m.answer}</p><small>Hồ sơ C1 · r{m.rev}</small></article>)}<div ref={end}/></div>
    <form onSubmit={e=>{e.preventDefault();if(text.trim())reply(text.trim());}}><label>Hỏi từ hồ sơ đang lưu<input value={text} onChange={e=>setText(e.target.value)} maxLength={400}/></label><button className="button" disabled={!text.trim()}>Gửi</button></form>
  </aside>;
}
