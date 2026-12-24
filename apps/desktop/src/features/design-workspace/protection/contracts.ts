export type CurrentUnit = 'A'|'kA';
export type TimeUnit = 's'|'ms';
export type Point = { current:number|null; earliest:number|null; latest:number|null };
export type Curve = {
  device:string; source:string; edition:string;
  characteristic:'total-clearing'|'initial-operation'|'unknown'; currentUnit:CurrentUnit; timeUnit:TimeUnit;
  interpolation:'tabulated'|'log-log'; points:Point[];
};
export type Fault = { location:string; current:number|null; currentUnit:CurrentUnit; source:string };
export type ProtectionInput = {
  title:string; basis:'synthetic'|'project'; circuit:string; faultBasis:'same-series-current'|'unknown';
  downstream:Curve; upstream:Curve; faults:Fault[]; requiredMargin:number|null; marginUnit:TimeUnit; marginSource:string;
};
type Status = 'pass'|'fail'|'uncertain'|'insufficient';
export type Row = {
  location:string; currentA:number|null; downstreamS:[number,number]|null; upstreamS:[number,number]|null;
  minimumMarginS:number|null; maximumMarginS:number|null; status:Status; missing:string[];
};
export type Receipt = {
  receiptId:string;
  artifact:{
    format:'bess-protection-study/1'; projectId:string; revision:number; designRevision:number; cadRevision:number;
    inputSha256:string; inputs:ProtectionInput;
    result:{status:Status; requiredMarginS:number|null; rows:Row[]; missing:string[]; scope:string};
  };
};
export type HistoryRow = {receiptId:string; title:string; revision:number; createdAt:string};
type Submission = {expectedRevision:number; study:ProtectionInput};
export type ProtectionCalls = {
  calculate_design_protection:{params:Submission; result:Receipt};
  save_design_protection:{params:Submission; result:Receipt};
  list_design_protection:{params:{offset?:number}; result:HistoryRow[]};
  get_design_protection:{params:{receiptId:string}; result:Receipt};
};
