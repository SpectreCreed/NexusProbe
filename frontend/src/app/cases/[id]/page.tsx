"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import type { CaseNote, CaseStatus, CaseSummary } from "@/lib/types";
import IdentityGraph, { type IdentityGraphData } from "@/components/IdentityGraph";
import TimelineView from "@/components/viz/TimelineView";
import GeoInfraMap from "@/components/viz/GeoInfraMap";
import CaseNotesEditor from "@/components/cases/CaseNotesEditor";
import AttachSearchModal from "@/components/cases/AttachSearchModal";
import ShareLinkDialog from "@/components/share/ShareLinkDialog";
import ReportBuilderModal from "@/components/reports/ReportBuilderModal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  ArrowLeft,
  Briefcase,
  Download,
  FolderPlus,
  Network,
  Clock,
  MapPin,
  FileText,
  Layers,
  Trash2,
  ExternalLink,
  Share2,
} from "lucide-react";
import { toast } from "sonner";

type WorkspaceTab = "overview" | "graph" | "timeline" | "geo" | "notes";

export default function CaseWorkspacePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id: caseId } = use(params);
  const [caseData, setCaseData] = useState<CaseSummary | null>(null);
  const [searches, setSearches] = useState<any[]>([]);
  const [notes, setNotes] = useState<CaseNote[]>([]);
  const [mergedGraph, setMergedGraph] = useState<IdentityGraphData | null>(null);
  const [graphStats, setGraphStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<WorkspaceTab>("overview");
  const [attachOpen, setAttachOpen] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);

  const loadWorkspace = async () => {
    setLoading(true);
    try {
      const [caseRes, graphRes] = await Promise.all([
        apiFetch(`/api/v1/cases/${caseId}`),
        apiFetch(`/api/v1/cases/${caseId}/graph`),
      ]);
      if (caseRes.ok) {
        const json = await caseRes.json();
        setCaseData(json.case);
        setSearches(json.searches || []);
        setNotes(json.notes || []);
      }
      if (graphRes.ok) {
        const gjson = await graphRes.json();
        setMergedGraph(gjson.graph || null);
        setGraphStats(gjson.graph?.stats || null);
      }
    } catch {
      toast.error("Failed to load case workspace.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadWorkspace();
  }, [caseId]);

  const handleStatusChange = async (nextStatus: CaseStatus) => {
    try {
      const res = await apiFetch(`/api/v1/cases/${caseId}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      if (!res.ok) throw new Error("Failed");
      const json = await res.json();
      setCaseData(json.case);
      toast.success(`Status updated to ${nextStatus.replace("_", " ")}`);
    } catch {
      toast.error("Could not update status.");
    }
  };

  const handleDetach = async (searchId: string) => {
    try {
      const res = await apiFetch(`/api/v1/cases/${caseId}/searches/${searchId}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Failed");
      toast.success("Search detached.");
      loadWorkspace();
    } catch {
      toast.error("Could not detach search.");
    }
  };

  if (loading) {
    return (
      <div className="max-w-6xl mx-auto p-8 text-sm text-muted-foreground">
        Loading case workspace...
      </div>
    );
  }

  if (!caseData) {
    return (
      <div className="max-w-6xl mx-auto p-8 space-y-4">
        <p className="text-sm text-red-400">Case not found.</p>
        <Link href="/cases" className="text-xs text-indigo-300 hover:underline">
          ← Back to Cases
        </Link>
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-1.5">
          <Link
            href="/cases"
            className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> All Cases
          </Link>
          <div className="flex flex-wrap items-center gap-2.5">
            <Briefcase className="w-5 h-5 text-indigo-400" />
            <h1 className="text-2xl font-bold tracking-tight">{caseData.title}</h1>
            <select
              value={caseData.status}
              onChange={(e) => handleStatusChange(e.target.value as CaseStatus)}
              className="h-7 rounded-md border border-white/15 bg-slate-900 px-2 text-xs font-medium"
            >
              <option value="open">Open</option>
              <option value="in_progress">In Progress</option>
              <option value="closed">Closed</option>
              <option value="archived">Archived</option>
            </select>
          </div>
          {caseData.description && (
            <p className="text-xs text-muted-foreground max-w-2xl">{caseData.description}</p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setShareOpen(true)}>
            <Share2 className="w-3.5 h-3.5 mr-1.5" />
            Share Case
          </Button>
          <Button variant="outline" size="sm" onClick={() => setReportOpen(true)}>
            <FileText className="w-3.5 h-3.5 mr-1.5" />
            Custom Report
          </Button>
          <Button variant="outline" size="sm" onClick={() => setAttachOpen(true)}>
            <FolderPlus className="w-3.5 h-3.5 mr-1.5" />
            Attach Search
          </Button>
          <a
            href={`/api/v1/cases/${caseId}/export`}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-500/30 bg-indigo-500/15 text-indigo-200 hover:bg-indigo-500/25 text-xs font-medium"
          >
            <Download className="w-3.5 h-3.5" />
            Export Dossier (JSON)
          </a>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-white/10 pb-3">
        {[
          { id: "overview", label: `Overview & Scans (${searches.length})`, icon: Layers },
          { id: "graph", label: `Merged Graph (${graphStats?.node_count ?? 0})`, icon: Network },
          { id: "timeline", label: "Timeline", icon: Clock },
          { id: "geo", label: "Geo & Infra Map", icon: MapPin },
          { id: "notes", label: `Analyst Notes (${notes.length})`, icon: FileText },
        ].map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as WorkspaceTab)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold border transition-colors ${
                active
                  ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                  : "bg-white/[0.02] text-muted-foreground border-white/10 hover:text-foreground"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {tab === "overview" && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Card className="border-white/10 bg-white/[0.02]">
              <CardContent className="p-4">
                <p className="text-xs text-muted-foreground">Linked Scans</p>
                <p className="text-2xl font-bold text-slate-100">{searches.length}</p>
              </CardContent>
            </Card>
            <Card className="border-white/10 bg-white/[0.02]">
              <CardContent className="p-4">
                <p className="text-xs text-muted-foreground">Fused Graph Nodes</p>
                <p className="text-2xl font-bold text-indigo-300">{graphStats?.node_count ?? 0}</p>
              </CardContent>
            </Card>
            <Card className="border-white/10 bg-white/[0.02]">
              <CardContent className="p-4">
                <p className="text-xs text-muted-foreground">Cross-Scan Corroborated</p>
                <p className="text-2xl font-bold text-emerald-300">
                  {graphStats?.corroborated_nodes ?? 0}
                </p>
              </CardContent>
            </Card>
            <Card className="border-white/10 bg-white/[0.02]">
              <CardContent className="p-4">
                <p className="text-xs text-muted-foreground">Analyst Notes</p>
                <p className="text-2xl font-bold text-amber-300">{notes.length}</p>
              </CardContent>
            </Card>
          </div>

          {searches.length === 0 ? (
            <Card className="border-white/10 bg-white/[0.02]">
              <CardContent className="py-10 text-center space-y-3">
                <p className="text-sm text-muted-foreground">
                  No searches attached yet. Attach existing OSINT scans to fuse their graphs, timelines, and locations.
                </p>
                <Button variant="outline" size="sm" onClick={() => setAttachOpen(true)}>
                  <FolderPlus className="w-3.5 h-3.5 mr-1.5" /> Attach Search
                </Button>
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-2.5">
              {searches.map((s) => (
                <Card key={s.id} className="border-white/10 bg-white/[0.02]">
                  <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm font-semibold text-slate-100">
                          {s.results?.target || s.email}
                        </span>
                        <Badge variant="outline" className="text-[10px] uppercase border-white/15">
                          {s.results?.target_type || "email"}
                        </Badge>
                        <Badge variant="outline" className="text-[10px] border-white/10">
                          {s.status}
                        </Badge>
                      </div>
                      <p className="text-[11px] font-mono text-muted-foreground">
                        Scan #{s.id.slice(0, 8)} · Added {s.added_at ? new Date(s.added_at).toLocaleString() : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Link
                        href={`/dashboard/${s.id}`}
                        className="inline-flex items-center gap-1 text-xs text-indigo-300 hover:underline px-2 py-1"
                      >
                        Open Report <ExternalLink className="w-3 h-3" />
                      </Link>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => handleDetach(s.id)}
                        className="text-muted-foreground hover:text-red-400"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "graph" && <IdentityGraph graph={mergedGraph} caseId={caseId} />}
      {tab === "timeline" && <TimelineView caseId={caseId} />}
      {tab === "geo" && <GeoInfraMap caseId={caseId} />}
      {tab === "notes" && (
        <CaseNotesEditor caseId={caseId} notes={notes} onNotesChange={setNotes} />
      )}

      <AttachSearchModal
        open={attachOpen}
        mode="attach-search-to-case"
        caseId={caseId}
        onClose={() => setAttachOpen(false)}
        onAttached={loadWorkspace}
      />
      <ShareLinkDialog
        open={shareOpen}
        resourceType="case"
        resourceId={caseId}
        onClose={() => setShareOpen(false)}
      />
      <ReportBuilderModal
        open={reportOpen}
        resourceType="case"
        resourceId={caseId}
        onClose={() => setReportOpen(false)}
      />
    </div>
  );
}
