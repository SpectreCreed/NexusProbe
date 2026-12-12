"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import ScanDiffViewer, { ScanDiffData } from "@/components/diff/ScanDiffViewer";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { GitCompare, RefreshCw } from "lucide-react";
import { toast } from "sonner";

interface HistoryScan {
  id: string;
  email: string;
  status: string;
  created_at?: string;
}

function DiffPageContent() {
  const searchParams = useSearchParams();
  const [scans, setScans] = useState<HistoryScan[]>([]);
  const [baseId, setBaseId] = useState(searchParams.get("base") || "");
  const [compareId, setCompareId] = useState(searchParams.get("compare") || "");
  const [diff, setDiff] = useState<ScanDiffData | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const res = await apiFetch("/api/v1/history?limit=100");
        if (!res.ok) return;
        const json = await res.json();
        const completed = (json.searches || []).filter(
          (s: HistoryScan) => s.status === "completed"
        );
        setScans(completed);
      } catch {
        // ignore
      }
    })();
  }, []);

  const runDiff = async (bId = baseId, cId = compareId) => {
    if (!bId || !cId) {
      toast.error("Select both a Base scan and a Compare scan.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiFetch(
        `/api/v1/diff?base_id=${encodeURIComponent(bId)}&compare_id=${encodeURIComponent(cId)}`
      );
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to compute diff");
      setDiff(json);
    } catch (err: any) {
      toast.error(err.message || "Could not compare scans.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (baseId && compareId) {
      runDiff(baseId, compareId);
    }
  }, []);

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <GitCompare className="w-6 h-6 text-indigo-400" />
          Side-by-Side Scan Diff
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Compare two completed scans to detect newly exposed breaches, accounts, profiles, and risk changes.
        </p>
      </div>

      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="pt-5 flex flex-col md:flex-row items-end gap-4">
          <div className="flex-1 w-full space-y-1.5">
            <label className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
              Base Scan (Older)
            </label>
            <select
              value={baseId}
              onChange={(e) => setBaseId(e.target.value)}
              className="w-full h-10 rounded-lg border border-white/10 bg-slate-950 px-3 text-xs text-slate-100"
            >
              <option value="">Select base scan...</option>
              {scans.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.email} — {s.id.slice(0, 8)} ({s.created_at ? new Date(s.created_at).toLocaleString() : ""})
                </option>
              ))}
            </select>
          </div>

          <div className="flex-1 w-full space-y-1.5">
            <label className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
              Compare Scan (Newer)
            </label>
            <select
              value={compareId}
              onChange={(e) => setCompareId(e.target.value)}
              className="w-full h-10 rounded-lg border border-white/10 bg-slate-950 px-3 text-xs text-slate-100"
            >
              <option value="">Select compare scan...</option>
              {scans.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.email} — {s.id.slice(0, 8)} ({s.created_at ? new Date(s.created_at).toLocaleString() : ""})
                </option>
              ))}
            </select>
          </div>

          <Button
            onClick={() => runDiff()}
            disabled={loading || !baseId || !compareId}
            className="bg-indigo-600 hover:bg-indigo-500 text-white"
          >
            {loading ? <RefreshCw className="w-4 h-4 mr-2 animate-spin" /> : <GitCompare className="w-4 h-4 mr-2" />}
            Compare
          </Button>
        </CardContent>
      </Card>

      {diff && <ScanDiffViewer diff={diff} />}
    </div>
  );
}

export default function DiffPage() {
  return (
    <Suspense fallback={<div className="max-w-6xl mx-auto p-8 text-sm text-muted-foreground">Loading diff tool...</div>}>
      <DiffPageContent />
    </Suspense>
  );
}
