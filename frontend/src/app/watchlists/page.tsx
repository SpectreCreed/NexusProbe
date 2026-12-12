"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Radar,
  Plus,
  Play,
  Pause,
  Trash2,
  RefreshCw,
  AlertTriangle,
  X,
} from "lucide-react";
import { toast } from "sonner";

export default function WatchlistsPage() {
  const [watchlists, setWatchlists] = useState<any[]>([]);
  const [quota, setQuota] = useState({ count: 0, limit: 25 });
  const [loading, setLoading] = useState(true);
  const [addOpen, setAddOpen] = useState(false);
  const [runningId, setRunningId] = useState<string | null>(null);

  const [targetValue, setTargetValue] = useState("");
  const [targetType, setTargetType] = useState("email");
  const [cadence, setCadence] = useState("weekly");
  const [alertOn, setAlertOn] = useState("meaningful");

  const load = async () => {
    setLoading(true);
    try {
      const res = await apiFetch("/api/v1/watchlists");
      if (!res.ok) return;
      const json = await res.json();
      setWatchlists(json.watchlists || []);
      setQuota({ count: json.count || 0, limit: json.limit || 25 });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await apiFetch("/api/v1/watchlists", {
        method: "POST",
        body: JSON.stringify({
          target_value: targetValue.trim(),
          target_type: targetType,
          cadence,
          alert_on: alertOn,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to add watchlist");
      toast.success("Target added to watchlist.");
      setAddOpen(false);
      setTargetValue("");
      load();
    } catch (err: any) {
      toast.error(err.message || "Could not create watchlist.");
    }
  };

  const handleToggleActive = async (wl: any) => {
    try {
      const res = await apiFetch(`/api/v1/watchlists/${wl.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !wl.is_active }),
      });
      if (!res.ok) throw new Error("Update failed");
      load();
    } catch {
      toast.error("Could not update watchlist.");
    }
  };

  const handleRunNow = async (id: string) => {
    setRunningId(id);
    try {
      const res = await apiFetch(`/api/v1/watchlists/${id}/run-now`, { method: "POST" });
      if (!res.ok) throw new Error("Failed");
      toast.success("Watchlist scan queued.");
    } catch {
      toast.error("Could not trigger watchlist run.");
    } finally {
      setRunningId(null);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      const res = await apiFetch(`/api/v1/watchlists/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      toast.success("Watchlist removed.");
      load();
    } catch {
      toast.error("Could not remove watchlist.");
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-4 md:p-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Radar className="w-6 h-6 text-indigo-400" />
            Watchlists & Monitoring
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Automated recurring OSINT scans with diffing and multi-channel alerting.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Badge variant="outline" className="font-mono text-xs border-white/15">
            {quota.count} / {quota.limit} monitored
          </Badge>
          <Link
            href="/settings/alerts"
            className="text-xs text-indigo-300 hover:underline px-2"
          >
            Alert Channels →
          </Link>
          <Button onClick={() => setAddOpen(true)} className="bg-indigo-600 hover:bg-indigo-500 text-white">
            <Plus className="w-4 h-4 mr-1.5" /> Add Target
          </Button>
        </div>
      </div>

      {loading ? (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            Loading watchlists...
          </CardContent>
        </Card>
      ) : watchlists.length === 0 ? (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardContent className="py-12 text-center text-sm text-muted-foreground">
            No targets monitored yet. Add an email, domain, or username to monitor for changes.
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {watchlists.map((wl) => {
            const delta = wl.last_diff_summary?.risk_delta ?? 0;
            return (
              <Card key={wl.id} className="border-white/10 bg-white/[0.02]">
                <CardContent className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-bold text-slate-100">
                        {wl.target_value || wl.email}
                      </span>
                      <Badge variant="outline" className="text-[10px] uppercase border-white/15">
                        {wl.target_type || "email"}
                      </Badge>
                      <Badge variant="outline" className="text-[10px] uppercase border-indigo-500/30 text-indigo-300">
                        {wl.cadence}
                      </Badge>
                      <Badge
                        className={`border text-[10px] ${
                          wl.is_active
                            ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                            : "bg-amber-500/15 text-amber-300 border-amber-500/30"
                        }`}
                      >
                        {wl.is_active ? "Active" : "Paused"}
                      </Badge>
                      {wl.last_checked_at && (
                        <Badge variant="outline" className="text-[10px] font-mono border-white/10">
                          Risk Δ {delta >= 0 ? `+${delta}` : delta}
                        </Badge>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      Trigger: {wl.alert_on?.replace("_", " ")} · Next run:{" "}
                      {wl.next_run_at ? new Date(wl.next_run_at).toLocaleString() : "Pending"}
                    </p>
                    {wl.last_error && (
                      <p className="text-xs text-amber-300 flex items-center gap-1">
                        <AlertTriangle className="w-3.5 h-3.5" />
                        Failures ({wl.consecutive_failures}): {wl.last_error}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleRunNow(wl.id)}
                      disabled={runningId === wl.id}
                    >
                      <RefreshCw className={`w-3.5 h-3.5 mr-1 ${runningId === wl.id ? "animate-spin" : ""}`} />
                      Run Now
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => handleToggleActive(wl)}>
                      {wl.is_active ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleDelete(wl.id)}
                      className="text-muted-foreground hover:text-red-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {addOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm px-4"
          onClick={() => setAddOpen(false)}
        >
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md rounded-2xl border border-white/15 bg-slate-950 p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">Monitor New Target</h3>
              <button type="button" onClick={() => setAddOpen(false)}>
                <X className="w-4 h-4 text-muted-foreground" />
              </button>
            </div>
            <div className="space-y-1">
              <label className="text-xs text-muted-foreground">Target</label>
              <Input
                value={targetValue}
                onChange={(e) => setTargetValue(e.target.value)}
                placeholder="target@example.com"
                required
              />
            </div>
            <div className="grid grid-cols-3 gap-2 text-xs">
              <div className="space-y-1">
                <label className="text-muted-foreground">Type</label>
                <select
                  value={targetType}
                  onChange={(e) => setTargetType(e.target.value)}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2"
                >
                  <option value="email">Email</option>
                  <option value="domain">Domain</option>
                  <option value="username">Username</option>
                  <option value="phone">Phone</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-muted-foreground">Cadence</label>
                <select
                  value={cadence}
                  onChange={(e) => setCadence(e.target.value)}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2"
                >
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="monthly">Monthly</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-muted-foreground">Alert On</label>
                <select
                  value={alertOn}
                  onChange={(e) => setAlertOn(e.target.value)}
                  className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2"
                >
                  <option value="meaningful">Meaningful</option>
                  <option value="risk_increase">Risk Increase</option>
                  <option value="any_change">Any Change</option>
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" size="sm" onClick={() => setAddOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" className="bg-indigo-600 hover:bg-indigo-500 text-white">
                Add Watchlist
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
