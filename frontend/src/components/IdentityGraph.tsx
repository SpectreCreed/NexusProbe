"use client";

import { useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  MarkerType,
  type Node,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ExternalLink, Eye, EyeOff } from "lucide-react";

export interface GraphNodeData {
  id: string;
  label: string;
  node_type: "seed" | "pivot" | "social" | "professional" | "academic" | "corporate" | "domain";
  confidence: number;
  url?: string | null;
  avatar_url?: string | null;
  metadata?: Record<string, any>;
}

export interface GraphEdgeData {
  id: string;
  source: string;
  target: string;
  relationship: string;
  confidence: number;
}

export interface IdentityGraphData {
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
}

const NODE_COLORS: Record<string, { border: string; bg: string; text: string }> = {
  seed: { border: "#6366f1", bg: "rgba(99, 102, 241, 0.18)", text: "#c7d2fe" },
  pivot: { border: "#f59e0b", bg: "rgba(245, 158, 11, 0.15)", text: "#fde68a" },
  social: { border: "#10b981", bg: "rgba(16, 185, 129, 0.14)", text: "#a7f3d0" },
  professional: { border: "#8b5cf6", bg: "rgba(139, 92, 246, 0.16)", text: "#ddd6fe" },
  academic: { border: "#14b8a6", bg: "rgba(20, 184, 166, 0.15)", text: "#99f6e4" },
  corporate: { border: "#64748b", bg: "rgba(100, 116, 139, 0.18)", text: "#cbd5e1" },
  domain: { border: "#06b6d4", bg: "rgba(6, 182, 212, 0.15)", text: "#a5f3fc" },
};

export default function IdentityGraph({ graph }: { graph?: IdentityGraphData | null }) {
  const [showPossible, setShowPossible] = useState(false);
  const [selectedNode, setSelectedNode] = useState<GraphNodeData | null>(null);

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!graph || !graph.nodes?.length) {
      return { flowNodes: [] as Node[], flowEdges: [] as Edge[] };
    }

    const visibleRawNodes = graph.nodes.filter((n) => {
      if (showPossible) return true;
      const bucket = n.metadata?.bucket;
      if (n.node_type === "social" && (bucket === "possible" || n.confidence < 0.4)) {
        return false;
      }
      return true;
    });

    const visibleIds = new Set(visibleRawNodes.map((n) => n.id));
    const seedNodes = visibleRawNodes.filter((n) => n.node_type === "seed");
    const pivotNodes = visibleRawNodes.filter((n) => n.node_type === "pivot");
    const outerNodes = visibleRawNodes.filter(
      (n) => n.node_type !== "seed" && n.node_type !== "pivot"
    );

    const positions: Record<string, { x: number; y: number }> = {};
    seedNodes.forEach((n, idx) => {
      positions[n.id] = { x: idx * 240, y: 0 };
    });

    const ring1Radius = 240;
    pivotNodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, pivotNodes.length) - Math.PI / 2;
      positions[n.id] = {
        x: Math.round(Math.cos(angle) * ring1Radius),
        y: Math.round(Math.sin(angle) * ring1Radius),
      };
    });

    const ring2Radius = 470;
    outerNodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, outerNodes.length) - Math.PI / 2;
      positions[n.id] = {
        x: Math.round(Math.cos(angle) * ring2Radius),
        y: Math.round(Math.sin(angle) * ring2Radius),
      };
    });

    const nodes: Node[] = visibleRawNodes.map((n) => {
      const palette = NODE_COLORS[n.node_type] ?? NODE_COLORS.corporate;
      const pct = Math.round((n.confidence ?? 1) * 100);
      return {
        id: n.id,
        position: positions[n.id] ?? { x: 0, y: 0 },
        data: {
          label: (
            <div className="flex items-center gap-2.5 text-left">
              {n.avatar_url && n.avatar_url.startsWith("http") && (
                <img
                  src={n.avatar_url}
                  alt={n.label}
                  referrerPolicy="no-referrer"
                  onError={(e) => {
                    e.currentTarget.style.display = "none";
                  }}
                  className="w-8 h-8 rounded-full object-cover border border-white/20 shrink-0"
                />
              )}
              <div className="space-y-0.5 min-w-0">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[9px] uppercase tracking-wider opacity-75 font-semibold">
                    {n.node_type}
                  </span>
                  <span className="text-[9px] font-mono opacity-80">{pct}%</span>
                </div>
                <div className="text-xs font-semibold truncate max-w-[155px]">{n.label}</div>
              </div>
            </div>
          ),
          raw: n,
        },
        style: {
          border: `1.5px solid ${palette.border}`,
          background: palette.bg,
          color: palette.text,
          borderRadius: "10px",
          padding: "8px 10px",
          minWidth: "150px",
          backdropFilter: "blur(8px)",
        },
      };
    });

    const edges: Edge[] = (graph.edges || [])
      .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
      .map((e) => {
        const lowConf = e.confidence < 0.4;
        const pct = Math.round((e.confidence ?? 1) * 100);
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          label: `${e.relationship} (${pct}%)`,
          animated: e.confidence >= 0.75,
          markerEnd: { type: MarkerType.ArrowClosed, color: lowConf ? "#64748b" : "#818cf8" },
          style: {
            stroke: lowConf ? "#64748b" : "#818cf8",
            strokeDasharray: lowConf ? "5 4" : undefined,
            strokeWidth: e.confidence >= 0.75 ? 2 : 1.25,
          },
          labelStyle: { fill: "#cbd5e1", fontSize: 10, fontWeight: 500 },
          labelBgStyle: { fill: "#0f172a", fillOpacity: 0.85 },
        };
      });

    return { flowNodes: nodes, flowEdges: edges };
  }, [graph, showPossible]);

  if (!graph || !graph.nodes?.length) {
    return (
      <div className="h-[520px] flex items-center justify-center rounded-xl border border-white/10 bg-white/[0.02] text-sm text-muted-foreground">
        Identity graph will appear once entity resolution completes.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          Showing {flowNodes.length} nodes and {flowEdges.length} connections. Click any node to inspect details.
        </p>
        <button
          type="button"
          onClick={() => setShowPossible((v) => !v)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/10 bg-white/[0.03] hover:bg-white/[0.07] text-xs font-medium transition-colors"
        >
          {showPossible ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
          {showPossible ? "Hide Possible (<40%) Nodes" : "Show Possible (<40%) Nodes"}
        </button>
      </div>

      <div className="h-[600px] w-full rounded-xl overflow-hidden border border-white/10 bg-slate-950/60">
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          fitView
          onNodeClick={(_ev, node) => {
            const raw = (node.data as any)?.raw as GraphNodeData | undefined;
            if (raw) setSelectedNode(raw);
          }}
        >
          <Background gap={20} size={1} color="rgba(255,255,255,0.06)" />
          <Controls />
          <MiniMap
            nodeColor={(n) => {
              const raw = (n.data as any)?.raw as GraphNodeData | undefined;
              return NODE_COLORS[raw?.node_type ?? "corporate"]?.border ?? "#64748b";
            }}
            maskColor="rgba(2, 6, 23, 0.75)"
          />
        </ReactFlow>
      </div>

      {selectedNode && (
        <div className="p-4 rounded-xl border border-white/10 bg-white/[0.03] flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="uppercase text-[10px] px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-semibold">
                {selectedNode.node_type}
              </span>
              <span className="font-semibold text-sm text-slate-100">{selectedNode.label}</span>
              <span className="font-mono text-muted-foreground">
                ({Math.round((selectedNode.confidence ?? 1) * 100)}%)
              </span>
            </div>
            {Array.isArray(selectedNode.metadata?.match_reasons) && selectedNode.metadata!.match_reasons.length > 0 && (
              <p className="text-muted-foreground">
                Signals: {selectedNode.metadata!.match_reasons.join(" · ")}
              </p>
            )}
          </div>
          {selectedNode.url && (
            <a
              href={selectedNode.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-cyan-500/30 bg-cyan-500/10 text-cyan-300 hover:brightness-125 shrink-0"
            >
              Open URL <ExternalLink className="w-3.5 h-3.5" />
            </a>
          )}
        </div>
      )}
    </div>
  );
}
