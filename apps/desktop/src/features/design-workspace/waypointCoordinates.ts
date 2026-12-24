const words = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/đ/g,'d');

type Coordinate = {mm:string; unit:string};
function coordinate(text: string, axis: 'x'|'y'): Coordinate | undefined {
  const pattern=new RegExp('\\b'+axis+'\\s*[:=]?\\s*([+-]?(?:\\d+(?:[.,]\\d+)?|[.,]\\d+))','i');
  const match=pattern.exec(text);
  if(!match) return;
  const tail=text.slice(match.index+match[0].length).trimStart();
  const unit=/^(mm|cm|m)\b/.exec(tail)?.[1]??'';
  const after=tail.slice(unit.length).trimStart();
  const delimiter=/^(?:$|[,;)](?:\s|$)|[xy]\s*[:=]?\s*[+\-.,\d]|va\b|nhe\b)/;
  if(!delimiter.test(after)) throw Error('Tọa độ cần một số và đơn vị mm, cm hoặc m cho mỗi trục. Nhập lại bằng mm bên dưới.');
  const scale=unit==='m'?1000:unit==='cm'?10:1;
  const value=Number(match[1].replace(',','.'))*scale;
  if(!Number.isFinite(value)) throw Error('Tọa độ đích phải là số hữu hạn.');
  return {mm:String(Number(value.toPrecision(15))),unit};
}

export function waypointCoordinates(text: string) {
  const normalized=words(text);
  if(/\b(them|tuong doi|sang trai|sang phai|tang|giam)\b/.test(normalized)){
    throw Error('Đây là dịch chuyển tương đối. Hãy nhập tọa độ đích X và Y trên mặt bằng, theo mm.');
  }
  const x=coordinate(normalized,'x'),y=coordinate(normalized,'y');
  if(x&&y&&(!x.unit&&['m','cm'].includes(y.unit)||!y.unit&&['m','cm'].includes(x.unit))){
    throw Error('Cần làm rõ đơn vị cho cả hai trục. Nhập X và Y đích theo mm.');
  }
  return {x:x?.mm??'',y:y?.mm??''};
}
