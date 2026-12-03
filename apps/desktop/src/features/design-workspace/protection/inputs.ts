import type { Curve, ProtectionInput } from './contracts';

function curve():Curve {
  return {device:'', source:'', edition:'', characteristic:'unknown', interpolation:'tabulated',
    currentUnit:'A', timeUnit:'s', points:[]};
}

export function blank():ProtectionInput {
  return {title:'', basis:'project', circuit:'', faultBasis:'unknown', downstream:curve(), upstream:curve(),
    faults:[], requiredMargin:null, marginUnit:'s', marginSource:''};
}

export function example():ProtectionInput {
  const downstream:Curve = {...curve(), device:'F2', source:'Đặc tuyến tổng hợp F2', edition:'DEMO-1',
    characteristic:'total-clearing', currentUnit:'kA', timeUnit:'ms', interpolation:'log-log',
    points:[{current:1,earliest:120,latest:150},{current:4,earliest:30,latest:50}]};
  const upstream:Curve = {...curve(), device:'Q1', source:'Đặc tuyến tổng hợp Q1', edition:'DEMO-1',
    characteristic:'initial-operation', interpolation:'log-log',
    points:[{current:1000,earliest:0.38,latest:0.5},{current:4000,earliest:0.12,latest:0.18}]};
  return {title:'Ví dụ hai cấp bảo vệ', basis:'synthetic', circuit:'Nguồn → Q1 → F2 → tải mẫu',
    faultBasis:'same-series-current', downstream, upstream, requiredMargin:100, marginUnit:'ms',
    marginSource:'Giả định minh họa DEMO-1', faults:[
      {location:'Nhánh tải mẫu', current:2, currentUnit:'kA', source:'Kịch bản tổng hợp I-01'},
      {location:'Đầu nhánh mẫu', current:4, currentUnit:'kA', source:'Kịch bản tổng hợp I-02'},
    ]};
}
