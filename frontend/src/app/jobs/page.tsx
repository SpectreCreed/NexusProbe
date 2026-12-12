"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Cpu, RefreshCw, XCircle, CheckCircle2, Clock, AlertTriangle } from "lucide-react";
import { toast } from "sonner";

interface BackgroundJob {
  id: string;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  progress_current: number;
  progress_total: number;
  payload: Record<string, any>;
  result_ref?: Record<string, any> | null;
  error_message?: string | null;
  created_at: string;
}

const STATUS_STYLE: Record<string, string> = {
  queued: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  running: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  failed: "bg-red-500/15 text-red-300 border-red-500/30",
  cancelled: "bg-amber-500/15 text-amber-300 border-amber-500/30",
};

export default function JobsPage() {
  const [jobs, setJobs] = useState<BackgroundJob[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchJobs = async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/api/v1/jobs?limit=50");
      if (!res.ok) return;
      const json = await res.json();
      setJobs(json?.jobs || []);
    } catch {
      toast.error("Failed to load background jobs.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchJobs();
  }, []);

  const handleCancel = async (jobId: string) => {
    try {
      const res = await apiFetch(`/api/v1/jobs/${jobId}/cancel`, { method: "POST" });
      if (!res.ok) throw new Error("Cancel failed");
      toast.success("Job cancelled.");
      fetchJobs();
    } catch {
      toast.error("Could not cancel job.");
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Cpu className="w-6 h-6 text-indigo-400" />
            Background Jobs Queue
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Persistent ARQ & async task execution history for bulk scans and deep pivots.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={fetchJobs} disabled={loading}>
          <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      {jobs.length === 0 ? (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            {loading ? "Loading jobs..." : "No background jobs recorded yet. Launch a Bulk Scan to see jobs here."}
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {jobs.map((job) => (
            <Card key={job.id} className="border-white/10 bg-white/[0.02]">
              <CardContent className="py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <Badge className={`border text-[10px] uppercase ${STATUS_STYLE[job.status] || ""}`}>
                      {job.status === "completed" && <CheckCircle2 className="w-3 h-3 mr-1" />}
                      {job.status === "running" && <RefreshCw className="w-3 h-3 mr-1 animate-spin" />}
                      {job.status === "queued" && <Clock className="w-3 h-3 mr-1" />}
                      {job.status === "failed" && <AlertTriangle className="w-3 h-3 mr-1" />}
                      {job.status}
                    </Badge>
                    <span className="font-mono text-xs text-slate-200">{job.job_type}</span>
                    <span className="text-xs text-muted-foreground font-mono">#{job.id.slice(0, 8)}</span>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Progress: {job.progress_current} / {job.progress_total || "?"} · Created{" "}
                    {new Date(job.created_at).toLocaleString()}
                  </p>
                  {job.error_message && (
                    <p className="text-xs text-red-400 font-mono">{job.error_message}</p>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  {job.result_ref?.search_id && (
                    <Link
                      href={`/dashboard/${job.result_ref.search_id}`}
                      className="text-xs text-indigo-300 hover:underline px-2 py-1"
                    >
                      View Scan →
                    </Link>
                  )}
                  {(job.status === "queued" || job.status === "running") && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-amber-300 hover:text-amber-200"
                      onClick={() => handleCancel(job.id)}
                    >
                      <XCircle className="w-3.5 h-3.5 mr-1" />
                      Cancel
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
