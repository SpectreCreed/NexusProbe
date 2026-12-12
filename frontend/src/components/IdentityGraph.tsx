"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  MarkerType,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { toast } from "sonner";
import { apiFetch } from "@/lib/api";
import { streamSearchEvents } from "@/lib/sse";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import CorroboratedEdge from "@/components/graph/CorroboratedEdge";
import NodeInspectorDrawer from "@/components/graph/NodeInspectorDrawer";
import {
  computeConcentricLayout,
  computeDagreLayout,
} from "@/components/graph/graphLayout";

export interface GraphNodeData {
  id: string;
  label: string;
  node_type:
    | "seed"
    | "pivot"
    | "social"
    | "professional"
    | "academic"
    | "corporate"
    | "domain"
    | "email"
    | "username"
    | "ip"
    | "phone"
    | "person"
    | "organization";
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

const edgeTypes = {
  corroborated: CorroboratedEdge,
};

function toFlowNode(
  n: GraphNodeData,
  pos: { x: number; y: number },
  isNew = false
): Node {
  const palette = NODE_COLORS[n.node_type] ?? NODE_COLORS.corporate;
  return {
    id: n.id,
    position: pos,
    data: {
      label: (
        <div className="flex items-center gap-2 text-left">
          {n.avatar_url && (
            <img
              src={n.avatar_url}
              alt={n.label}
              className="w-6 h-6 rounded-full object-cover border border-white/20 shrink-0"
            />
          )}
          <div className="min-w-0">
            <div className="text-[9px] uppercase tracking-wider opacity-75">
              {n.node_type}
            </div>
            <div className="text-xs font-semibold truncate max-w-[150px]">
              {n.label}
            </div>
          </div>
        </div>
      ),
      raw: n,
    },
    style: {
      border: `1.5px solid ${isNew ? "#22d3ee" : palette.border}`,
      background: palette.bg,
      color: palette.text,
      borderRadius: 12,
      padding: "7px 11px",
      minWidth: 150,
      boxShadow: isNew ? "0 0 18px rgba(34, 211, 238, 0.35)" : undefined,
    },
  };
}

function toFlowEdge(e: GraphEdgeData, isNew = false): Edge {
  return {
    id: e.id,
    source: e.source,
    target: e.target,
    type: "corroborated",
    markerEnd: {
      type: MarkerType.ArrowClosed,
      width: 14,
      height: 14,
      color: e.confidence >= 0.8 ? "#10b981" : "#64748b",
    },
    data: {
      relationship: e.relationship,
      confidence: e.confidence,
      isNew,
    },
  };
}

export default function IdentityGraph({
  graph,
  searchId,
  caseId,
  enablePivot = false,
  onGraphDelta,
}: {
  graph?: IdentityGraphData | null;
  searchId?: string;
  caseId?: string;
  enablePivot?: boolean;
  onGraphDelta?: (delta: { nodes: GraphNodeData[]; edges: GraphEdgeData[] }) => void;
}) {
  const {
    graphMinConfidence,
    setGraphMinConfidence,
    graphLayout,
    setGraphLayout,
    hiddenNodeTypes,
    toggleHiddenNodeType,
    pivotInFlightNodeIds,
    setNodePivoting,
  } = useWorkspaceStore();

  const [rawGraph, setRawGraph] = useState<IdentityGraphData>({
    nodes: graph?.nodes || [],
    edges: graph?.edges || [],
  });
  const [selectedNode, setSelectedNode] = useState<GraphNodeData | null>(null);
  const [pivotedIds, setPivotedIds] = useState<Set<string>>(new Set());
  const [newNodeIds, setNewNodeIds] = useState<Set<string>>(new Set());
  const pivotAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setRawGraph({
      nodes: graph?.nodes || [],
      edges: graph?.edges || [],
    });
  }, [graph]);

  useEffect(() => {
    return () => {
      pivotAbortRef.current?.abort();
    };
  }, []);

  const nodeTypeCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const n of rawGraph.nodes) {
      counts[n.node_type] = (counts[n.node_type] || 0) + 1;
    }
    return counts;
  }, [rawGraph.nodes]);

  const filteredData = useMemo(() => {
    const minConf = graphMinConfidence / 100;
    const visNodes = rawGraph.nodes.filter((n) => {
      if (hiddenNodeTypes.includes(n.node_type)) return false;
      if (n.node_type === "seed") return true;
      return (n.confidence ?? 0.5) >= minConf;
    });
    const visIds = new Set(visNodes.map((n) => n.id));
    const visEdges = rawGraph.edges.filter(
      (e) => visIds.has(e.source) && visIds.has(e.target) && (e.confidence ?? 0.5) >= minConf
    );
    return { visNodes, visEdges };
  }, [rawGraph, graphMinConfidence, hiddenNodeTypes]);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const lastPivotAnchorRef = useRef<string | undefined>(undefined);

  useEffect(() => {
    const existingPositions = new Map<string, { x: number; y: number }>();
    for (const n of nodes) {
      existingPositions.set(n.id, n.position);
    }

    const posMap =
      graphLayout === "dagre"
        ? computeDagreLayout(filteredData.visNodes, filteredData.visEdges)
        : computeConcentricLayout(
            filteredData.visNodes,
            lastPivotAnchorRef.current ? existingPositions : undefined,
            lastPivotAnchorRef.current
          );

    setNodes(
      filteredData.visNodes.map((n) =>
        toFlowNode(n, posMap[n.id] || { x: 0, y: 0 }, newNodeIds.has(n.id))
      )
    );
    setEdges(
      filteredData.visEdges.map((e) => toFlowEdge(e, newNodeIds.has(e.target)))
    );
  }, [filteredData, graphLayout, newNodeIds]);

  const handlePivotNode = async (node: GraphNodeData) => {
    if (!searchId) return;
    setNodePivoting(node.id, true);
    lastPivotAnchorRef.current = node.id;

    try {
      const res = await apiFetch(`/api/v1/search/${searchId}/graph-pivot`, {
        method: "POST",
        body: JSON.stringify({
          node_id: node.id,
          node_type: node.node_type,
          value: node.label,
          depth: 1,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        throw new Error(json.detail || json.error || "Pivot failed");
      }

      toast.info(`Pivoting on "${node.label}"...`);
      setPivotedIds((prev) => new Set(prev).add(node.id));

      pivotAbortRef.current?.abort();
      const ctrl = new AbortController();
      pivotAbortRef.current = ctrl;

      await streamSearchEvents(searchId, {
        sinceSeq: 0,
        signal: ctrl.signal,
        onEvent: (ev) => {
          if (ev.event === "graph_delta" && ev.data) {
            const incomingNodes: GraphNodeData[] = ev.data.nodes || [];
            const incomingEdges: GraphEdgeData[] = ev.data.edges || [];
            setRawGraph((prev) => {
              const nodeMap = new Map(prev.nodes.map((n) => [n.id, n]));
              for (const n of incomingNodes) nodeMap.set(n.id, n);
              const edgeMap = new Map(prev.edges.map((e) => [e.id, e]));
              for (const e of incomingEdges) edgeMap.set(e.id, e);
              return {
                nodes: Array.from(nodeMap.values()),
                edges: Array.from(edgeMap.values()),
              };
            });
            setNewNodeIds(new Set(incomingNodes.map((n) => n.id)));
            setTimeout(() => setNewNodeIds(new Set()), 4000);
            onGraphDelta?.({ nodes: incomingNodes, edges: incomingEdges });
          } else if (ev.event === "stage" && ev.data?.stage === "pivot_complete") {
            setNodePivoting(node.id, false);
            toast.success(
              `Pivot complete: +${ev.data.added_nodes ?? 0} nodes, +${ev.data.added_edges ?? 0} edges`
            );
            ctrl.abort();
          } else if (ev.event === "stage" && ev.data?.stage === "pivot_error") {
            setNodePivoting(node.id, false);
            toast.error(ev.data.error || "Pivot failed");
            ctrl.abort();
          }
        },
        onFallbackToPolling: () => {
          setNodePivoting(node.id, false);
        },
      });
    } catch (err: any) {
      setNodePivoting(node.id, false);
      toast.error(err.message || "Could not start pivot scan");
    }
  };

  return (
    <div className="space-y-3">
      {/* Control Bar */}
      <div className="rounded-xl border border-white/10 bg-white/[0.02] p-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {Object.entries(nodeTypeCounts).map(([ntype, cnt]) => {
            const hidden = hiddenNodeTypes.includes(ntype);
            return (
              <button
                key={ntype}
                type="button"
                onClick={() => toggleHiddenNodeType(ntype)}
                className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors ${
                  hidden
                    ? "opacity-45 border-white/10 text-muted-foreground"
                    : "border-indigo-500/30 bg-indigo-500/15 text-indigo-200"
                }`}
              >
                {ntype} ({cnt})
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2 text-xs">
            <span className="text-muted-foreground">Min Confidence:</span>
            <input
              type="range"
              min={0}
              max={95}
              step={5}
              value={graphMinConfidence}
              onChange={(e) => setGraphMinConfidence(Number(e.target.value))}
              className="w-24 accent-indigo-500"
            />
            <span className="font-mono w-9 text-right">{graphMinConfidence}%</span>
          </div>

          <div className="inline-flex rounded-lg border border-white/10 p-0.5 bg-slate-950/60">
            {(["concentric", "dagre"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => {
                  lastPivotAnchorRef.current = undefined;
                  setGraphLayout(mode);
                }}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold capitalize transition-colors ${
                  graphLayout === mode
                    ? "bg-indigo-500/25 text-indigo-200"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Canvas + Inspector Drawer */}
      <div className="h-[600px] w-full rounded-xl overflow-hidden border border-white/10 bg-slate-950/60 flex flex-col md:flex-row">
        <div className="flex-1 h-full min-h-[380px]">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            edgeTypes={edgeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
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
          <NodeInspectorDrawer
            node={selectedNode}
            edges={rawGraph.edges}
            allNodes={rawGraph.nodes}
            searchId={searchId}
            enablePivot={enablePivot}
            isPivoting={Boolean(pivotInFlightNodeIds[selectedNode.id])}
            alreadyPivoted={pivotedIds.has(selectedNode.id)}
            onPivot={handlePivotNode}
            onSelectNode={(n) => setSelectedNode(n)}
            onClose={() => setSelectedNode(null)}
          />
        )}
      </div>
    </div>
  );
}
