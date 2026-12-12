"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { ModuleProgressItem } from "@/store/useWorkspaceStore";
import {
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Clock,
  ChevronDown,
  ChevronUp,
  Activity,
} from "lucide-react";

const STATUS_META: Record<
  string,
  { color: string; icon: typeof CheckCircle2; label: string }
> = {
  running: {
    color: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
    icon: RefreshCw,
    label: "Running",
  },
  completed: {
    color: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    icon: CheckCircle2,
    label: "Done",
  },
  error: {
    color: "bg-red-500/15 text-red-300 border-red-500/30",
    icon: AlertTriangle,
    label: "Error",
  },
  rate_limited: {
    color: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    icon: AlertTriangle,
    label: "Rate Limited",
  },
  queued: {
    color: "bg-white/5 text-muted-foreground border-white/10",
    icon: Clock,
    label: "Queued",
  },
  skipped: {
    color: "bg-white/5 text-muted-foreground border-white/10",
    icon: Clock,
    label: "Skipped",
  },
};

export default function ModuleProgressMatrix({
  modules,
  isScanning,
}: {
  modules: Record<string, ModuleProgressItem>;
  isScanning: boolean;
}) {
  const [expanded, setExpanded] = useState(true);
  const items = Object.values(modules);
  if (items.length === 0) return null;

  const completedCount = items.filter((m) => m.status === "completed").length;
  const runningCount = items.filter((m) => m.status === "running").length;
  const errorCount = items.filter((m) => m.status === "error" || m.status === "rate_limited").length;

  return (
    <Card className="border-white/10 bg-white/[0.02]">
      <CardContent className="py-3.5 px-4 space-y-3">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="w-full flex items-center justify-between text-left"
        >
          <div className="flex items-center gap-2.5">
            <Activity className={`w-4 h-4 ${isScanning ? "text-indigo-400 animate-pulse" : "text-emerald-400"}`} />
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Module Telemetry Matrix
            </span>
            <Badge variant="outline" className="border-white/10 text-[10px] font-mono">
              {completedCount}/{items.length} done
              {runningCount > 0 ? ` · ${runningCount} active` : ""}
              {errorCount > 0 ? ` · ${errorCount} issues` : ""}
            </Badge>
          </div>
          {expanded ? (
            <ChevronUp className="w-4 h-4 text-muted-foreground" />
          ) : (
            <ChevronDown className="w-4 h-4 text-muted-foreground" />
          )}
        </button>

        {expanded && (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2">
            {items.map((m) => {
              const meta = STATUS_META[m.status] || STATUS_META.queued;
              const Icon = meta.icon;
              return (
                <div
                  key={m.module}
                  className={`flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border text-xs ${meta.color}`}
                  title={`${m.module}: ${meta.label}${m.duration_ms ? ` (${m.duration_ms}ms)` : ""}`}
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Icon
                      className={`w-3 h-3 shrink-0 ${m.status === "running" ? "animate-spin" : ""}`}
                    />
                    <span className="truncate font-mono text-[11px]">{m.module}</span>
                  </div>
                  <span className="text-[10px] font-mono opacity-80 shrink-0">
                    {m.status === "completed" && m.findings_count > 0
                      ? `+${m.findings_count}`
                      : m.duration_ms != null
                      ? `${m.duration_ms}ms`
                      : ""}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
