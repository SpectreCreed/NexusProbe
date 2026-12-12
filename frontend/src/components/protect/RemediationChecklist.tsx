"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import type { RemediationItem, RemediationStatus, RemediationSummary } from "@/types/phaseC";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import {
  ShieldCheck,
  ExternalLink,
  RefreshCw,
  CheckCircle2,
  Circle,
  Clock,
  EyeOff,
} from "lucide-react";
import { toast } from "sonner";

const SEV_STYLE: Record<string, string> = {
  critical: "bg-red-500/20 text-red-300 border-red-500/40",
  high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  medium: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  low: "bg-sky-500/20 text-sky-300 border-sky-500/40",
};

export default function RemediationChecklist({
  initialSummary,
}: {
  initialSummary: RemediationSummary;
}) {
  const [summary, setSummary] = useState<RemediationSummary>(initialSummary);
  const [sevFilter, setSevFilter] = useState<string>("all");
  const [refreshing, setRefreshing] = useState(false);

  const filteredItems = useMemo(() => {
    if (sevFilter === "all") return summary.items;
    return summary.items.filter((it) => it.severity === sevFilter);
  }, [summary.items, sevFilter]);

  const handleStatusChange = async (item: RemediationItem, nextStatus: RemediationStatus) => {
    try {
      const res = await apiFetch(`/api/v1/self-audit/items/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Update failed");
      if (json.summary) setSummary(json.summary);
    } catch {
      toast.error("Could not update remediation status.");
    }
  };

  const handleRegenerate = async () => {
    setRefreshing(true);
    try {
      const res = await apiFetch(`/api/v1/self-audit/${summary.search_id}/generate`, {
        method: "POST",
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Refresh failed");
      if (json.summary) setSummary(json.summary);
      toast.success("Remediation rules re-evaluated.");
    } catch {
      toast.error("Failed to refresh rules.");
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Score Header */}
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-400" />
                <h2 className="text-lg font-bold">
                  Exposure Reduction Score:{" "}
                  <span className="text-emerald-300 font-mono">
                    {summary.exposure_reduction_score}%
                  </span>
                </h2>
              </div>
              <p className="text-xs text-muted-foreground">
                Target: <span className="font-mono text-slate-200">{summary.target}</span> ·{" "}
                {summary.completed_count}/{summary.total_count} tasks resolved ({summary.reclaimed_points}/
                {summary.total_points} pts)
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="outline" className="uppercase text-[10px] border-white/15">
                Remaining Risk: {summary.remaining_risk_level}
              </Badge>
              <Button variant="outline" size="sm" onClick={handleRegenerate} disabled={refreshing}>
                <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${refreshing ? "animate-spin" : ""}`} />
                Re-scan Rules
              </Button>
            </div>
          </div>

          <Progress value={summary.exposure_reduction_score} className="h-2.5" />
        </CardContent>
      </Card>

      {/* Severity Filters */}
      <div className="flex flex-wrap items-center gap-1.5">
        {["all", "critical", "high", "medium", "low"].map((sev) => (
          <button
            key={sev}
            type="button"
            onClick={() => setSevFilter(sev)}
            className={`px-3 py-1 rounded-full text-xs font-medium capitalize border ${
              sevFilter === sev
                ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
            }`}
          >
            {sev}
          </button>
        ))}
      </div>

      {/* Checklist */}
      {filteredItems.length === 0 ? (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            No remediation items match this filter.
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {filteredItems.map((item) => (
            <Card
              key={item.id}
              className={`border-white/10 bg-white/[0.02] transition-opacity ${
                item.status === "done" || item.status === "dismissed" ? "opacity-70" : ""
              }`}
            >
              <CardContent className="p-5 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge className={`border text-[10px] uppercase ${SEV_STYLE[item.severity] || ""}`}>
                        {item.severity}
                      </Badge>
                      <Badge variant="outline" className="text-[10px] border-white/15 uppercase">
                        {item.category}
                      </Badge>
                      <span className="text-[11px] font-mono text-emerald-300">
                        +{item.impact_points} pts
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-slate-100">{item.title}</h3>
                    <p className="text-xs text-muted-foreground">{item.description}</p>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    {[
                      { id: "todo", label: "To Do", icon: Circle },
                      { id: "in_progress", label: "In Progress", icon: Clock },
                      { id: "done", label: "Done", icon: CheckCircle2 },
                      { id: "dismissed", label: "Dismiss", icon: EyeOff },
                    ].map((st) => {
                      const Icon = st.icon;
                      const active = item.status === st.id;
                      return (
                        <button
                          key={st.id}
                          type="button"
                          onClick={() => handleStatusChange(item, st.id as RemediationStatus)}
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium border ${
                            active
                              ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                              : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
                          }`}
                        >
                          <Icon className="w-3 h-3" />
                          {st.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {item.steps.length > 0 && (
                  <ol className="list-decimal list-inside space-y-1 text-xs text-slate-300 bg-black/25 rounded-lg p-3 border border-white/5">
                    {item.steps.map((stepText, idx) => (
                      <li key={idx}>{stepText}</li>
                    ))}
                  </ol>
                )}

                {item.action_url && (
                  <div>
                    {item.action_url.startsWith("/") ? (
                      <Link
                        href={item.action_url}
                        className="inline-flex items-center gap-1 text-xs text-indigo-300 hover:underline"
                      >
                        Open Action Portal →
                      </Link>
                    ) : (
                      <a
                        href={item.action_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-indigo-300 hover:underline"
                      >
                        Open Remediation Guide <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
