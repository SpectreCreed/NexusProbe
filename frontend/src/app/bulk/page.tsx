"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Layers, Upload, Play, Download, ExternalLink } from "lucide-react";
import { Loader } from "@/components/motion/loader";
import { toast } from "sonner";

export default function BulkScanPage() {
  const [mode, setMode] = useState<"paste" | "csv">("paste");
  const [textInput, setTextInput] = useState("");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [defaultType, setDefaultType] = useState<string>("auto");
  const [forceRefresh, setForceRefresh] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [batch, setBatch] = useState<any | null>(null);

  useEffect(() => {
    if (!batch?.batch_id || batch.status === "completed" || batch.status === "failed") {
      return;
    }
    const id = setInterval(async () => {
      try {
        const res = await apiFetch(`/api/v1/bulk/${batch.batch_id}`);
        if (res.ok) {
          const json = await res.json();
          setBatch(json);
        }
      } catch {
        // ignore transient poll errors
      }
    }, 2000);
    return () => clearInterval(id);
  }, [batch?.batch_id, batch?.status]);

  const handleStart = async () => {
    setSubmitting(true);
    try {
      let res: Response;
      if (mode === "csv") {
        if (!csvFile) {
          toast.error("Please select a CSV file.");
          setSubmitting(false);
          return;
        }
        const form = new FormData();
        form.append("file", csvFile);
        form.append("target_type", defaultType);
        form.append("force_refresh", String(forceRefresh));
        res = await apiFetch("/api/v1/bulk", { method: "POST", body: form });
      } else {
        const lines = textInput
          .split(/\r?\n/)
          .map((l) => l.trim())
          .filter(Boolean);
        if (lines.length === 0) {
          toast.error("Enter at least one target.");
          setSubmitting(false);
          return;
        }
        res = await apiFetch("/api/v1/bulk", {
          method: "POST",
          body: JSON.stringify({
            targets: lines.map((t) => ({ target: t, target_type: defaultType })),
            force_refresh: forceRefresh,
          }),
        });
      }

      const json = await res.json();
      if (!res.ok) throw new Error(json.error || json.detail || "Failed to start batch");
      setBatch(json);
      toast.success(`Batch started (${json.total} targets).`);
    } catch (err: any) {
      toast.error(err.message || "Bulk scan failed");
    } finally {
      setSubmitting(false);
    }
  };

  const progressPct = batch && batch.total > 0
    ? Math.round(((batch.completed + batch.failed) / batch.total) * 100)
    : 0;

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      <div className="flex items-center gap-3">
        <Layers className="w-6 h-6 text-indigo-400" />
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Bulk Multi-Target Investigation</h1>
          <p className="text-xs text-muted-foreground">
            Run up to 100 mixed targets (emails, usernames, names, phones, domains) concurrently.
          </p>
        </div>
      </div>

      <Card className="border-white/5 bg-white/[0.03]">
        <CardContent className="p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setMode("paste")}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${
                  mode === "paste"
                    ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                    : "bg-white/[0.02] text-muted-foreground border-white/10"
                }`}
              >
                Paste Targets
              </button>
              <button
                type="button"
                onClick={() => setMode("csv")}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border inline-flex items-center gap-1.5 ${
                  mode === "csv"
                    ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                    : "bg-white/[0.02] text-muted-foreground border-white/10"
                }`}
              >
                <Upload className="w-3.5 h-3.5" /> Upload CSV
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs">
              <select
                value={defaultType}
                onChange={(e) => setDefaultType(e.target.value)}
                className="h-8 rounded-md bg-slate-900 border border-white/10 px-2.5 text-xs"
              >
                <option value="auto">Auto-Detect Type</option>
                <option value="email">Email</option>
                <option value="username">Username</option>
                <option value="name">Full Name</option>
                <option value="phone">Phone</option>
                <option value="domain">Domain</option>
              </select>

              <label className="inline-flex items-center gap-1.5 cursor-pointer text-muted-foreground">
                <input
                  type="checkbox"
                  checked={forceRefresh}
                  onChange={(e) => setForceRefresh(e.target.checked)}
                  className="rounded border-white/20"
                />
                Bypass Cache
              </label>
            </div>
          </div>

          {mode === "paste" ? (
            <textarea
              rows={6}
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder={"alice@example.com\n@torvalds\n+1 415 555 0199\nstripe.com"}
              className="w-full rounded-xl bg-slate-950/60 border border-white/10 p-3 text-sm font-mono focus:outline-none focus:border-indigo-500/50"
            />
          ) : (
            <div className="border border-dashed border-white/15 rounded-xl p-6 text-center space-y-2">
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
                className="text-xs"
              />
              <p className="text-xs text-muted-foreground">
                CSV with <code>target</code> (and optional <code>target_type</code>) column.
              </p>
            </div>
          )}

          <div className="flex justify-end">
            <Button onClick={handleStart} disabled={submitting} className="gap-2">
              {submitting ? <Loader variant="scramble" size={16} labels={{ scramble: "WAIT" }} /> : <Play className="w-4 h-4" />}
              Start Batch Scan
            </Button>
          </div>
        </CardContent>
      </Card>

      {batch && (
        <Card className="border-white/5 bg-white/[0.03]">
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span>Batch Progress</span>
                <Badge variant="outline" className="text-xs uppercase">{batch.status}</Badge>
                <span className="text-xs font-mono text-muted-foreground">
                  {batch.completed + batch.failed}/{batch.total} ({progressPct}%)
                </span>
              </div>
              <div className="flex gap-2">
                <a
                  href={`/api/v1/bulk/${batch.batch_id}/export?format=json`}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/10 bg-white/[0.03] hover:bg-white/[0.07] text-xs"
                >
                  <Download className="w-3.5 h-3.5" /> JSON
                </a>
                <a
                  href={`/api/v1/bulk/${batch.batch_id}/export?format=csv`}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/10 bg-white/[0.03] hover:bg-white/[0.07] text-xs"
                >
                  <Download className="w-3.5 h-3.5" /> CSV
                </a>
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {batch.items?.map((item: any, idx: number) => (
              <div
                key={`${item.target}-${idx}`}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-lg bg-white/[0.02] border border-white/5 text-xs"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <Badge variant="outline" className="text-[10px] uppercase">{item.target_type}</Badge>
                  <span className="font-mono font-semibold truncate">{item.target}</span>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <Badge variant="outline" className="text-[10px]">{item.status}</Badge>
                  {item.risk_score != null && (
                    <span className="text-amber-300 font-mono">Risk {item.risk_score}</span>
                  )}
                  <span className="text-muted-foreground">Verified: {item.verified_profiles_count}</span>
                  <span className="text-muted-foreground">Breaches: {item.breaches_count}</span>
                  {item.search_id && (
                    <Link
                      href={`/dashboard/${item.search_id}`}
                      className="inline-flex items-center gap-1 text-indigo-300 hover:underline"
                    >
                      Dossier <ExternalLink className="w-3 h-3" />
                    </Link>
                  )}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
