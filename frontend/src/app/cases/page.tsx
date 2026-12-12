"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import type { CasePriority, CaseStatus, CaseSummary } from "@/lib/types";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Briefcase,
  Plus,
  Search,
  Trash2,
  FileText,
  Layers,
  X,
} from "lucide-react";
import { toast } from "sonner";

const STATUS_TABS: { id: string; label: string }[] = [
  { id: "all", label: "All" },
  { id: "open", label: "Open" },
  { id: "in_progress", label: "In Progress" },
  { id: "closed", label: "Closed" },
  { id: "archived", label: "Archived" },
];

const PRIORITY_STYLE: Record<CasePriority, string> = {
  low: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  high: "bg-orange-500/15 text-orange-300 border-orange-500/30",
  critical: "bg-red-500/15 text-red-300 border-red-500/30",
};

export default function CasesPage() {
  const { cases, setCases } = useWorkspaceStore();
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [createOpen, setCreateOpen] = useState(false);

  const [newTitle, setNewTitle] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newPriority, setNewPriority] = useState<CasePriority>("medium");
  const [newTags, setNewTags] = useState("");
  const [creating, setCreating] = useState(false);

  const router = useRouter();

  const loadCases = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (query.trim()) params.set("q", query.trim());
      const res = await apiFetch(`/api/v1/cases?${params.toString()}`);
      if (!res.ok) return;
      const json = await res.json();
      setCases(json.cases || []);
    } catch {
      toast.error("Failed to load cases.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCases();
  }, [statusFilter]);

  const handleCreateCase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) {
      toast.error("Case title is required.");
      return;
    }
    setCreating(true);
    try {
      const tags = newTags
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const res = await apiFetch("/api/v1/cases", {
        method: "POST",
        body: JSON.stringify({
          title: newTitle.trim(),
          description: newDesc.trim(),
          priority: newPriority,
          tags,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Create failed");
      toast.success("Case created.");
      setCreateOpen(false);
      setNewTitle("");
      setNewDesc("");
      setNewTags("");
      router.push(`/cases/${json.case.id}`);
    } catch (err: any) {
      toast.error(err.message || "Could not create case.");
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      const res = await apiFetch(`/api/v1/cases/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Delete failed");
      setCases(cases.filter((c) => c.id !== id));
      toast.success("Case deleted.");
    } catch {
      toast.error("Could not delete case.");
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Briefcase className="w-6 h-6 text-indigo-400" />
            Investigation Cases
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Group related searches, fuse identity graphs, track timelines, and write analyst notes.
          </p>
        </div>
        <Button
          onClick={() => setCreateOpen(true)}
          className="bg-indigo-600 hover:bg-indigo-500 text-white"
        >
          <Plus className="w-4 h-4 mr-1.5" />
          New Case
        </Button>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {STATUS_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setStatusFilter(t.id)}
              className={`px-3 py-1.5 rounded-full text-xs font-medium border ${
                statusFilter === t.id
                  ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                  : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadCases()}
              placeholder="Search cases..."
              className="pl-8 h-9 text-xs bg-white/[0.03] border-white/10"
            />
          </div>
          <Button variant="outline" size="sm" onClick={loadCases}>
            Filter
          </Button>
        </div>
      </div>

      {/* Cases Grid */}
      {loading ? (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            Loading cases...
          </CardContent>
        </Card>
      ) : cases.length === 0 ? (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardContent className="py-12 text-center space-y-3">
            <p className="text-sm text-muted-foreground">
              No investigation cases yet. Create one to group targets and fuse graphs.
            </p>
            <Button onClick={() => setCreateOpen(true)} variant="outline" size="sm">
              <Plus className="w-3.5 h-3.5 mr-1.5" /> Create First Case
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {cases.map((c: CaseSummary) => (
            <Card
              key={c.id}
              className="border-white/10 bg-white/[0.02] hover:border-indigo-500/30 transition-colors flex flex-col justify-between"
            >
              <CardContent className="p-5 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <Link
                    href={`/cases/${c.id}`}
                    className="text-base font-bold text-slate-100 hover:text-indigo-300 transition-colors line-clamp-1"
                  >
                    {c.title}
                  </Link>
                  <button
                    type="button"
                    onClick={() => handleDelete(c.id)}
                    className="text-muted-foreground hover:text-red-400 p-1"
                    title="Delete case"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>

                <p className="text-xs text-muted-foreground line-clamp-2 min-h-[32px]">
                  {c.description || "No description provided."}
                </p>

                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline" className="text-[10px] uppercase border-white/15">
                    {c.status.replace("_", " ")}
                  </Badge>
                  <Badge className={`border text-[10px] uppercase ${PRIORITY_STYLE[c.priority]}`}>
                    {c.priority}
                  </Badge>
                  {(c.tags || []).slice(0, 3).map((tag) => (
                    <Badge key={tag} variant="outline" className="text-[10px] border-white/10 text-indigo-300">
                      #{tag}
                    </Badge>
                  ))}
                </div>

                <div className="pt-2 border-t border-white/10 flex items-center justify-between text-[11px] text-muted-foreground">
                  <span className="flex items-center gap-3">
                    <span className="inline-flex items-center gap-1">
                      <Layers className="w-3 h-3" /> {c.search_count ?? 0} scans
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <FileText className="w-3 h-3" /> {c.note_count ?? 0} notes
                    </span>
                  </span>
                  <Link href={`/cases/${c.id}`} className="text-indigo-300 hover:underline font-medium">
                    Open →
                  </Link>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Create Case Modal */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm px-4"
          onClick={() => setCreateOpen(false)}
        >
          <form
            onSubmit={handleCreateCase}
            className="w-full max-w-md rounded-2xl border border-white/15 bg-slate-950 p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">New Investigation Case</h3>
              <button type="button" onClick={() => setCreateOpen(false)}>
                <X className="w-4 h-4 text-muted-foreground" />
              </button>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Title</label>
              <Input
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="e.g. Acme Corp Phishing Infrastructure"
                required
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Description</label>
              <textarea
                value={newDesc}
                onChange={(e) => setNewDesc(e.target.value)}
                rows={3}
                placeholder="Scope and objectives..."
                className="w-full rounded-lg border border-white/10 bg-white/[0.03] p-2.5 text-xs text-slate-100 outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Priority</label>
                <select
                  value={newPriority}
                  onChange={(e) => setNewPriority(e.target.value as CasePriority)}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2.5 text-xs"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Tags (comma-separated)</label>
                <Input
                  value={newTags}
                  onChange={(e) => setNewTags(e.target.value)}
                  placeholder="phishing, infra"
                  className="h-9 text-xs"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={creating} className="bg-indigo-600 hover:bg-indigo-500 text-white">
                {creating ? "Creating..." : "Create Case"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
