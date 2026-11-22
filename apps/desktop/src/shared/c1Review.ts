export type Point = [number, number, number];
export type Box = { x0:number; x1:number; y0:number; y1:number; z0:number; z1:number };
export type C1Cad = { routeFrame:string; rackOffset:number; moduleOffset:number; p1Y:number; p2Y:number; targetPort:string; wallOpening:boolean };
export type Survey = Partial<Record<'site'|'service'|'demand'|'layout'|'equipment'|'pe'|'ambient', string>>;
export type Decision = { decision:'approve'|'hold'; note:string };
export type C1Changes = { cad:C1Cad; survey:Survey; currentA:number; thermalProfile:'strict'|'wide' };
export type C1Analysis = {
  frameId:string; registration:{source:string; locator:string; maxResidualMm:number; physicalVerified:boolean};
  equipment:Record<string,Box>; obstacles:{id:string; label:string; locator:string; boxes:Box[]}[];
  ports:Record<string,{id:string;label:string;point:Point;provenance:string}>;
  route:{vertices:Point[];vertexIds:string[];connected:boolean;polarityPass:boolean;lengthMm:number|null};
  rules:{id:string;label:string;objectId:string;sourceId?:string;pass:boolean;value?:number;min?:number;unit?:string}[];
  conflicts:{objectId:string;point:Point;segmentIds:string[];locator:string}[];
  electrical:{currentA:number;resistanceMilliOhm:number|null;dropV:number|null;lossW:number|null};
  thermal:{profile:string;tMaxC:number;deltaTK:number;maxLimitC:number;deltaLimitK:number;maxPass:boolean;deltaPass:boolean;source:string;maxCell:string;minCell:string;temperatureC:Record<string,number>;timeS:number};
  geometryPass:boolean;conceptEligible:boolean;technicalReady:boolean;
};
export type C1Review = C1Changes & { revision:number;analysis:C1Analysis;checked:boolean;decision:Decision|null;conceptReady:boolean;technicalReady:false };
