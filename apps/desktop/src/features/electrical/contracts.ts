export type ElectricalNetlist = {
  schemaVersion: 1;
  studyId: string;
  revisionId: string;
  sha256: string;
  components: {
    id: string; label: string; kind: string; parentId: string | null;
    terminalIds: string[]; position: number[]; size: number[];
  }[];
  terminals: {
    id: string; componentId: string; label: string; polarity: string; domain: string; netId: string | null;
  }[];
  nets: { id: string; label: string; terminals: string[]; connectionIds: string[]; complete: boolean }[];
  wires: { id: string; label: string; fromPortId: string | null; toPortId: string | null; domain: string;
    netId: string; routeIds: string[] }[];
  bom: { code: string; description: string; quantity: number; unit: string; partIds: string[];
    netIds: string[]; connectionIds: string[] }[];
};
