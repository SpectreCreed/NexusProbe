"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import {
  History, Search, RefreshCw, Trash2, GitCompare, ExternalLink,
} from "lucide-react";
import { toast } from "sonner";
import { Loader } from "@/components/motion/loader";

const TYPE_FILTERS = ["all", "email", "username", "name", "phone", "domain"] as const;

export default function HistoryPage() {
  const [searches, setSearches] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [queryFilter, setQueryFilter] = useState<string>("");
  const [diffResult, setDiffResult] = useState<any | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const router = useRouter();

  const loadHistory = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (typeFilter !== "all") params.set("target_type", typeFilter);
      if (queryFilter.trim()) params.set("q", queryFilter.trim());
      params.set("limit", "100");
      const res = await apiFetch(`/api/v1/history?${params.toString()}`);
      if (res.ok) {
        const json = await res.json();
        setSearches(json.searches || []);
      }
    } catch {
      toast.error("Failed to load search history.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, [typeFilter]);

  const handleDelete = async (id: string) => {
    const prev = searches;
    setSearches((list) => list.filter((s) => s.id !== id));
    try {
      const res = await apiFetch(`/api/v1/search/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Delete failed");
      toast.success("Search deleted.");
    } catch {
      setSearches(prev);
      toast.error("Could not delete search.");
    }
  };

  const handleRescan = async (item: any) => {
    try {
      const res = await apiFetch("/api/v1/search", {
        method: "POST",
        body: JSON.stringify({
          query: item.target || item.email,
          target_type: item.target_type || "email",
          force_refresh: true,
        }),
      });
      const json = await res.json();
      if (!res.ok || !json.success) throw new Error(json.error || "Re-scan failed");
      router.push(`/dashboard/${json.search_id}`);
    } catch (err: any) {
      toast.error(err.message || "Re-scan failed");
    }
  };

  const handleDiffPrevious = async (id: string) => {
    setDiffLoading(true);
    try {
      const res = await apiFetch(`/api/v1/search/${id}/diff/previous`);
      const json = await res.json();
      if (!res.ok) {
        toast.info(json.detail || "No previous completed scan found for this target.");
        return;
      }
      setDiffResult(json);
    } catch {
      toast.error("Failed to compute scan diff.");
    } finally {
      setDiffLoading(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <History className="w-6 h-6 text-indigo-400" />
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Investigation History</h1>
            <p className="text-xs text-muted-foreground">Filter, re-scan, compare changes, or open past dossiers.</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Input
            value={queryFilter}
            onChange={(e) => setQueryFilter(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && loadHistory()}
            placeholder="Filter by target…"
            className="w-56 h-9 text-xs bg-white/[0.03]"
          />
          <Button size="sm" variant="outline" onClick={loadHistory} className="gap-1.5">
            <Search className="w-3.5 h-3.5" /> Filter
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {TYPE_FILTERS.map((tf) => (
          <button
            key={tf}
            type="button"
            onClick={() => setTypeFilter(tf)}
            className={`px-3 py-1 rounded-full text-xs font-semibold uppercase border transition-colors ${
              typeFilter === tf
                ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
            }`}
          >
            {tf}
          </button>
        ))}
      </div>

      {diffResult && (
        <Card className="border-indigo-500/30 bg-indigo-500/[0.05]">
          <CardContent className="p-5 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <GitCompare className="w-4 h-4 text-indigo-400" />
                <span className="font-semibold text-sm">Scan Diff: {diffResult.target}</span>
                <Badge variant="outline" className="text-[10px]">
                  Risk Δ {diffResult.risk_delta >= 0 ? `+${diffResult.risk_delta}` : diffResult.risk_delta}
                </Badge>
              </div>
              <Button size="sm" variant="ghost" onClick={() => setDiffResult(null)}>Close</Button>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-2.5 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Profiles</p>
                <p className="text-lg font-bold text-emerald-400">+{diffResult.added_profiles?.length ?? 0}</p>
              </div>
              <div className="p-2.5 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Breaches</p>
                <p className="text-lg font-bold text-red-400">+{diffResult.added_breaches?.length ?? 0}</p>
              </div>
              <div className="p-2.5 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Pivots</p>
                <p className="text-lg font-bold text-indigo-400">+{diffResult.added_pivots?.length ?? 0}</p>
              </div>
              <div className="p-2.5 rounded bg-white/[0.03] border border-white/5">
                <p className="text-muted-foreground">Added Public Recs</p>
                <p className="text-lg font-bold text-amber-400">+{diffResult.added_public_records?.length ?? 0}</p>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {loading ? (
        <div className="flex items-center gap-3 text-sm text-muted-foreground py-12 justify-center">
          <Loader variant="scramble" size={24} />
          <span>Loading history…</span>
        </div>
      ) : searches.length === 0 ? (
        <Card className="border-white/5 bg-white/[0.02]">
          <CardContent className="p-8 text-center text-sm text-muted-foreground">
            No matching investigations found.
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-2.5">
          {searches.map((s) => (
            <Card key={s.id} className="border-white/5 bg-white/[0.03] hover:border-white/15 transition-colors">
              <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline" className="text-[10px] uppercase border-indigo-500/30 text-indigo-300">
                      {s.target_type || "email"}
                    </Badge>
                    <span className="font-mono font-semibold text-sm truncate">{s.target || s.email}</span>
                    <Badge variant="outline" className="text-[10px]">
                      {s.status}
                    </Badge>
                    {s.risk_score != null && (
                      <Badge variant="outline" className="text-[10px] border-amber-500/30 text-amber-300">
                        Risk {s.risk_score}
                      </Badge>
                    )}
                  </div>
                  <p className="text-[11px] text-muted-foreground font-mono">
                    {s.created_at ? String(s.created_at).slice(0, 19).replace("T", " ") : ""} • {s.id}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <Button size="sm" variant="outline" onClick={() => router.push(`/dashboard/${s.id}`)} className="gap-1 text-xs">
                    <ExternalLink className="w-3 h-3" /> View
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => handleRescan(s)} className="gap-1 text-xs">
                    <RefreshCw className="w-3 h-3" /> Re-Scan
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={diffLoading || s.status !== "completed"}
                    onClick={() => handleDiffPrevious(s.id)}
                    className="gap-1 text-xs"
                  >
                    <GitCompare className="w-3 h-3" /> Diff
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => handleDelete(s.id)} className="text-red-400 hover:text-red-300">
                    <Trash2 className="w-3.5 h-3.5" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
