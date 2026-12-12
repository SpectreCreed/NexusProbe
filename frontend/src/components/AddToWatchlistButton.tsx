"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Radar, X } from "lucide-react";
import { toast } from "sonner";

export default function AddToWatchlistButton({
  targetValue,
  targetType = "email",
  lastSearchId,
}: {
  targetValue: string;
  targetType?: string;
  lastSearchId?: string;
}) {
  const [open, setOpen] = useState(false);
  const [cadence, setCadence] = useState("weekly");
  const [alertOn, setAlertOn] = useState("meaningful");
  const [saving, setSaving] = useState(false);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await apiFetch("/api/v1/watchlists", {
        method: "POST",
        body: JSON.stringify({
          target_value: targetValue,
          target_type: targetType,
          cadence,
          alert_on: alertOn,
          last_search_id: lastSearchId,
        }),
      });
      const json = await res.json();
      if (res.status === 409) {
        toast.info("Already monitored on your watchlist.");
        setOpen(false);
        return;
      }
      if (!res.ok) throw new Error(json.detail || "Failed");
      toast.success("Target added to watchlist.");
      setOpen(false);
    } catch (err: any) {
      toast.error(err.message || "Could not add to watchlist.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <Button
        variant="outline"
        size="sm"
        onClick={() => setOpen(true)}
        className="gap-1.5 text-xs"
      >
        <Radar className="w-3.5 h-3.5 text-indigo-400" />
        Monitor
      </Button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm px-4"
          onClick={() => setOpen(false)}
        >
          <form
            onSubmit={handleSave}
            className="w-full max-w-sm rounded-2xl border border-white/15 bg-slate-950 p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold flex items-center gap-2">
                <Radar className="w-4 h-4 text-indigo-400" />
                Monitor Target
              </h3>
              <button type="button" onClick={() => setOpen(false)}>
                <X className="w-4 h-4 text-muted-foreground" />
              </button>
            </div>
            <p className="text-xs font-mono text-indigo-300 truncate">{targetValue}</p>
            <div className="grid grid-cols-2 gap-3 text-xs">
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
                <label className="text-muted-foreground">Alert Trigger</label>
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
              <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={saving} className="bg-indigo-600 hover:bg-indigo-500 text-white">
                {saving ? "Saving..." : "Start Monitoring"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
