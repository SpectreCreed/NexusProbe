import dagre from "@dagrejs/dagre";

export interface LayoutNodeInput {
  id: string;
  node_type: string;
}

export interface LayoutEdgeInput {
  source: string;
  target: string;
}

export function computeConcentricLayout(
  nodes: LayoutNodeInput[],
  existingPositions?: Map<string, { x: number; y: number }>,
  pivotAnchorId?: string
): Record<string, { x: number; y: number }> {
  const positions: Record<string, { x: number; y: number }> = {};
  const seedNodes = nodes.filter((n) => n.node_type === "seed");
  const pivotNodes = nodes.filter((n) => n.node_type === "pivot");
  const outerNodes = nodes.filter(
    (n) => n.node_type !== "seed" && n.node_type !== "pivot"
  );

  // Preserve existing positions first
  const unpositioned: LayoutNodeInput[] = [];
  for (const n of nodes) {
    const existing = existingPositions?.get(n.id);
    if (existing) {
      positions[n.id] = existing;
    } else {
      unpositioned.push(n);
    }
  }

  // If this is a live delta merge around a pivot anchor, fan out new nodes locally
  if (existingPositions && existingPositions.size > 0 && pivotAnchorId && positions[pivotAnchorId]) {
    const anchor = positions[pivotAnchorId];
    const r = 190;
    unpositioned.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, unpositioned.length);
      positions[n.id] = {
        x: anchor.x + r * Math.cos(angle),
        y: anchor.y + r * Math.sin(angle),
      };
    });
    return positions;
  }

  seedNodes.forEach((n, idx) => {
    if (!positions[n.id]) positions[n.id] = { x: idx * 240, y: 0 };
  });

  const ring1Radius = 250;
  pivotNodes.forEach((n, idx) => {
    if (!positions[n.id]) {
      const angle = (2 * Math.PI * idx) / Math.max(1, pivotNodes.length) - Math.PI / 2;
      positions[n.id] = {
        x: ring1Radius * Math.cos(angle),
        y: ring1Radius * Math.sin(angle),
      };
    }
  });

  const ring2Radius = 470;
  outerNodes.forEach((n, idx) => {
    if (!positions[n.id]) {
      const angle = (2 * Math.PI * idx) / Math.max(1, outerNodes.length) - Math.PI / 2;
      positions[n.id] = {
        x: ring2Radius * Math.cos(angle),
        y: ring2Radius * Math.sin(angle),
      };
    }
  });

  return positions;
}

export function computeDagreLayout(
  nodes: LayoutNodeInput[],
  edges: LayoutEdgeInput[],
  direction: "LR" | "TB" = "LR"
): Record<string, { x: number; y: number }> {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: direction, nodesep: 60, ranksep: 120 });

  for (const n of nodes) {
    g.setNode(n.id, { width: 210, height: 68 });
  }
  for (const e of edges) {
    if (g.hasNode(e.source) && g.hasNode(e.target)) {
      g.setEdge(e.source, e.target);
    }
  }

  dagre.layout(g);

  const positions: Record<string, { x: number; y: number }> = {};
  for (const n of nodes) {
    const pos = g.node(n.id);
    positions[n.id] = pos ? { x: pos.x - 105, y: pos.y - 34 } : { x: 0, y: 0 };
  }
  return positions;
}
