import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force';
import type { KnowledgeKind, KnowledgeNode, KnowledgeSnapshot } from './contracts';

export const kinds: Record<KnowledgeKind, [string, string]> = {
  revision: ['Revision', '#8daaff'], topic: ['Chủ đề', '#a68bf1'],
  part: ['Linh kiện', '#61c2ff'], port: ['Cổng', '#63dce7'], connection: ['Mạch và cáp', '#5fdeb9'],
  regulation: ['Văn bản / quy chuẩn', '#efa46a'], standard: ['Tiêu chuẩn', '#ffd572'], clause: ['Điều khoản', '#ec8aa1'],
  document: ['Tài liệu', '#b0d7ec'], dossier: ['Hồ sơ', '#e590cb'], source: ['Nguồn', '#a8c9ac'],
  rule: ['Quy tắc', '#f19570'], issue: ['Vấn đề', '#f76478'], simulation: ['Mô phỏng', '#72ce92'],
  component: ['Định nghĩa linh kiện', '#7baff5'], variant: ['Biến thể', '#c0a4ed'],
  interface: ['Giao diện ghép nối', '#62d7c7'], check: ['Phép kiểm', '#e8be75'],
};

export function localNodes(graph: KnowledgeSnapshot, focus: string, depth: number) {
  const found = new Set([focus]);
  let frontier = new Set([focus]);
  for (let hop = 0; hop < depth; hop++) {
    const next = new Set<string>();
    for (const edge of graph.edges) {
      if (frontier.has(edge.source) && !found.has(edge.target)) next.add(edge.target);
      if (frontier.has(edge.target) && !found.has(edge.source)) next.add(edge.source);
    }
    next.forEach((id) => found.add(id));
    frontier = next;
  }
  return found;
}

export function fold(text: string) {
  return text.toLocaleLowerCase('vi').replaceAll('đ', 'd').normalize('NFD').replace(/\p{M}/gu, '');
}

export function matches(node: KnowledgeNode, query: string) {
  const text = fold([node.label, node.id, node.edition, node.authority, node.detail, node.provenance].filter(Boolean).join(' '));
  return fold(query).trim().split(/\s+/).every((word) => text.includes(word));
}

export function layout(graph: KnowledgeSnapshot) {
  const nodes = graph.nodes.map(({ id }) => ({ id, x: undefined as number | undefined, y: undefined as number | undefined }));
  const edges = graph.edges.map(({ source, target }) => ({ source, target }));
  forceSimulation(nodes).stop()
    .force('links', forceLink(edges).id((node) => (node as { id: string }).id).distance(118).strength(0.45))
    .force('repel', forceManyBody().strength(-240))
    .force('collision', forceCollide(28))
    .force('x', forceX(0).strength(0.035))
    .force('y', forceY(0).strength(0.035))
    .tick(125);
  return new Map(nodes.map(({ id, x, y }) => [id, { x: x ?? 0, y: y ?? 0 }]));
}
