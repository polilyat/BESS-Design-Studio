export type EvidenceSelection = {kind:string;id:string;time?:string};
export type Reading = {value:number|null;quality:'good'|'suspect'|'missing'};
export type Binding = {assetId:string;sensorId:string;unit:string};
export type TwinFrame = {timestamp:string;sourceLocator?:string|null;measurements:Record<string,Reading>;simulation:Record<string,Reading>};
export type TwinContext = {binding:Binding;frame:TwinFrame;replay:Replay};
type ReplayData = {
  id:string;label:string;sourceKind:'recorded'|'synthetic';supersedes:string|null;
  sourceVersionId?:string|null;measurementSource:string;simulationSource:string|null;boundary:string;
};
export type ReplayInput = ReplayData & {
  boundProjectId:string;designRevision:number;cadRevision:number;bindings:Binding[];frames:TwinFrame[];
};
export type ReplayMeta = ReplayData & {
  designRevision:number;cadRevision:number;artifactSha256:string;mappingState:'active'|'replaced';stale:boolean;
  receivedAt?:string;runId?:string;sourceSha256?:string;
};
export type Replay = ReplayMeta & {bindings:Binding[];frames:TwinFrame[]};
export type TwinResponse = {projectId:string;revision:number;items:ReplayMeta[];replay:Replay|null};
export type SourceInput = {
  sourceSha256?:string;documentId:string;editionKey:string;edition:string;title:string;publisher:string;locator:string;
  scope:string;license:string;effectiveDate:string;replacesVersionId:string|null;status:'active'|'withdrawn';
  access:'project'|'engineering';exportAllowed:boolean;assetIds:string[];excerpt:string|null;
};
export type SourceSummary = Omit<SourceInput,'excerpt'> & {
  versionId:string;canExport:boolean;validity:'active'|'replaced'|'withdrawn';artifactSha256:string;
  receivedAt:string;receivedBy:string;designRevision:number;cadRevision:number;sourceSha256?:string;studyArtifactSha256?:string;
};
export type OpenedSource = SourceSummary & {
  projectId:string;revision:number;excerpt:string|null;
};
export type SourceList = {projectId:string;revision:number;items:SourceSummary[]};

export type TwinSample = Binding & {
  projectId:string;revision:number;replayId:string;replaySha256:string;timestamp:string;
  designRevision:number;cadRevision:number;runId:string|null;sourceKind:Replay['sourceKind'];
  mappingState:Replay['mappingState'];stale:boolean;boundary:string;measurement:Reading;simulation:Reading;
  measurementSource:string;simulationSource:string|null;
  sampleLocator:string|null;source:Pick<OpenedSource,'versionId'|'edition'|'title'|'publisher'|'license'|'locator'|'artifactSha256'|'validity'> & {sourceSha256:string|null};
};
