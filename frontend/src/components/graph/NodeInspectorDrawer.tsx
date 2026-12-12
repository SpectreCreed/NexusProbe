"use client";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ExternalLink,
  X,
  Crosshair,
  RefreshCw,
  CheckCircle2,
  GitBranch,
} from "lucide-react";
import type { GraphEdgeData, GraphNodeData } from "@/components/IdentityGraph";

const PIVOTABLE_TYPES = new Set([
  "email",
  "username",
  "domain",
  "ip",
  "phone",
  "person",
  "organization",
  "seed",
  "pivot",
  "social",
]);

export default function NodeInspectorDrawer({
  node,
  edges,
  allNodes,
  searchId,
  enablePivot,
  isPivoting,
  alreadyPivoted,
  onPivot,
  onSelectNode,
  onClose,
}: {
  node: GraphNodeData;
  edges: GraphEdgeData[];
  allNodes: GraphNodeData[];
  searchId?: string;
  enablePivot?: boolean;
  isPivoting?: boolean;
  alreadyPivoted?: boolean;
  onPivot?: (node: GraphNodeData) => void;
  onSelectNode?: (node: GraphNodeData) => void;
  onClose: () => void;
}) {
  const connectedEdges = edges.filter(
    (e) => e.source === node.id || e.target === node.id
  );
  const nodeMap = new Map(allNodes.map((n) => [n.id, n]));
  const canPivot =
    Boolean(enablePivot && searchId) &&
    PIVOTABLE_TYPES.has(node.node_type) &&
    !alreadyPivoted;

  const sourceSearches: string[] = Array.isArray(node.metadata?.source_search_ids)
    ? node.metadata.source_search_ids
    : [];

  return (
    <div className="w-full md:w-80 border-l border-white/10 bg-slate-950/95 backdrop-blur-xl p-4 flex flex-col gap-4 overflow-y-auto">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          {node.avatar_url && (
            <img
              src={node.avatar_url}
              alt={node.label}
              className="w-9 h-9 rounded-lg object-cover border border-white/10 shrink-0"
            />
          )}
          <div className="min-w-0">
            <Badge variant="outline" className="text-[10px] uppercase mb-1 border-white/15">
              {node.node_type}
            </Badge>
            <h4 className="text-sm font-bold text-slate-100 truncate">{node.label}</h4>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-white/10"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Confidence Bar */}
      <div className="space-y-1">
        <div className="flex items-center justify-between text-xs">
          <span className="text-muted-foreground">Confidence</span>
          <span className="font-mono font-semibold text-slate-200">
            {Math.round(node.confidence * 100)}%
          </span>
        </div>
        <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
          <div
            className="h-full bg-indigo-500 rounded-full"
            style={{ width: `${Math.round(node.confidence * 100)}%` }}
          />
        </div>
      </div>

      {/* Actions */}
      <div className="flex flex-wrap gap-2">
        {enablePivot && searchId && PIVOTABLE_TYPES.has(node.node_type) && (
          alreadyPivoted ? (
            <Badge className="bg-emerald-500/15 text-emerald-300 border-emerald-500/30 border text-xs py-1">
              <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
              Already Pivoted
            </Badge>
          ) : (
            <Button
              size="sm"
              disabled={!canPivot || isPivoting}
              onClick={() => onPivot?.(node)}
              className="w-full bg-indigo-600 hover:bg-indigo-500 text-white text-xs"
            >
              {isPivoting ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 mr-1.5 animate-spin" />
                  Pivoting & Scanning...
                </>
              ) : (
                <>
                  <Crosshair className="w-3.5 h-3.5 mr-1.5" />
                  Pivot & Scan Node
                </>
              )}
            </Button>
          )
        )}

        {node.url && (
          <a
            href={node.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center justify-center gap-1.5 w-full px-3 py-1.5 rounded-lg border border-white/10 bg-white/[0.03] hover:bg-white/[0.06] text-xs text-indigo-300"
          >
            <ExternalLink className="w-3.5 h-3.5" />
            Open External Source
          </a>
        )}
      </div>

      {/* Corroboration across searches */}
      {sourceSearches.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            Corroborated In ({sourceSearches.length} {sourceSearches.length === 1 ? "search" : "searches"})
          </p>
          <div className="flex flex-wrap gap-1">
            {sourceSearches.map((sid) => (
              <Badge key={sid} variant="outline" className="font-mono text-[10px] border-white/10">
                #{sid.slice(0, 8)}
              </Badge>
            ))}
          </div>
        </div>
      )}

      {/* Connected Edges */}
      {connectedEdges.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1">
            <GitBranch className="w-3 h-3" />
            Connections ({connectedEdges.length})
          </p>
          <div className="space-y-1 max-h-40 overflow-y-auto">
            {connectedEdges.map((e) => {
              const otherId = e.source === node.id ? e.target : e.source;
              const other = nodeMap.get(otherId);
              if (!other) return null;
              return (
                <button
                  key={e.id}
                  type="button"
                  onClick={() => onSelectNode?.(other)}
                  className="w-full text-left px-2.5 py-1.5 rounded-lg border border-white/10 bg-white/[0.02] hover:bg-white/[0.06] flex items-center justify-between gap-2 text-xs"
                >
                  <span className="truncate text-slate-200">{other.label}</span>
                  <span className="text-[10px] font-mono text-muted-foreground shrink-0">
                    {e.relationship}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Raw Metadata */}
      {node.metadata && Object.keys(node.metadata).length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            Attributes
          </p>
          <div className="rounded-lg border border-white/10 bg-black/30 p-2.5 space-y-1 text-[11px] font-mono">
            {Object.entries(node.metadata)
              .filter(([k]) => k !== "source_search_ids")
              .slice(0, 12)
              .map(([k, v]) => (
                <div key={k} className="flex justify-between gap-2">
                  <span className="text-muted-foreground truncate">{k}</span>
                  <span className="text-slate-200 truncate max-w-[140px]">
                    {typeof v === "object" ? JSON.stringify(v) : String(v)}
                  </span>
                </div>
              ))}
          </div>
        </div>
      )}
    </div>
  );
}
