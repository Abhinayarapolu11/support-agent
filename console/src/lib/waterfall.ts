// Turn a flat span list into the nested waterfall the trace drawer shows.
import type { Span } from "./types";

export interface SpanNode {
  span: Span;
  depth: number;
  children: SpanNode[];
}

export function buildTree(spans: Span[]): SpanNode[] {
  const nodes = new Map<string, SpanNode>(spans.map((s) => [s.span_id, { span: s, depth: 0, children: [] }]));
  const roots: SpanNode[] = [];
  for (const span of [...spans].sort((a, b) => a.start_ms - b.start_ms)) {
    const node = nodes.get(span.span_id)!;
    const parent = span.parent_id ? nodes.get(span.parent_id) : undefined;
    if (parent && parent !== node) parent.children.push(node);
    else roots.push(node);
  }
  const setDepth = (node: SpanNode, depth: number) => {
    node.depth = depth;
    node.children.forEach((child) => setDepth(child, depth + 1));
  };
  roots.forEach((root) => setDepth(root, 0));
  return roots;
}

/** Pre-order list (parent, then its children) for rendering rows. */
export function flatten(roots: SpanNode[]): SpanNode[] {
  const out: SpanNode[] = [];
  const walk = (node: SpanNode) => {
    out.push(node);
    node.children.forEach(walk);
  };
  roots.forEach(walk);
  return out;
}

/** Display name: step spans are stored as "step:<name>". */
export function spanLabel(span: Span): string {
  return span.name.startsWith("step:") ? span.name.slice(5) : span.name;
}
