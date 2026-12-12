"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { RedactionMode, ShareLinkMetadata } from "@/types/phaseC";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Share2, X, Copy, Lock, Trash2, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";

export default function ShareLinkDialog({
  open,
  resourceType,
  resourceId,
  onClose,
}: {
  open: boolean;
  resourceType: "search" | "case";
  resourceId: string;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<"create" | "active">("create");
  const [title, setTitle] = useState("");
  const [redactionMode, setRedactionMode] = useState<RedactionMode>("partial");
  const [expiresHours, setExpiresHours] = useState(72);
  const [maxViews, setMaxViews] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [createdUrl, setCreatedUrl] = useState<string | null>(null);
  const [shares, setShares] = useState<ShareLinkMetadata[]>([]);
  const [loading, setLoading] = useState(false);

  const loadShares = async () => {
    try {
      const res = await apiFetch(
        `/api/v1/shares?resource_type=${resourceType}&resource_id=${encodeURIComponent(resourceId)}`
      );
      if (!res.ok) return;
      const json = await res.json();
      setShares(json.shares || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (open) {
      setCreatedUrl(null);
      loadShares();
    }
  }, [open, resourceId]);

  if (!open) return null;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await apiFetch("/api/v1/shares", {
        method: "POST",
        body: JSON.stringify({
          resource_type: resourceType,
          resource_id: resourceId,
          title: title.trim() || undefined,
          redaction_mode: redactionMode,
          expires_in_hours: expiresHours,
          max_views: maxViews ? Number(maxViews) : undefined,
          passphrase: passphrase.trim() || undefined,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to create share link");
      setCreatedUrl(json.share_url);
      loadShares();
      toast.success("Share link created.");
    } catch (err: any) {
      toast.error(err.message || "Could not create share link.");
    } finally {
      setLoading(false);
    }
  };

  const handleRevoke = async (id: string) => {
    try {
      const res = await apiFetch(`/api/v1/shares/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      toast.success("Share link revoked.");
      loadShares();
    } catch {
      toast.error("Could not revoke link.");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm px-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-2xl border border-white/15 bg-slate-950 p-5 space-y-4 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold flex items-center gap-2">
            <Share2 className="w-4 h-4 text-indigo-400" />
            Share Read-Only Report
          </h3>
          <button type="button" onClick={onClose}>
            <X className="w-4 h-4 text-muted-foreground" />
          </button>
        </div>

        <div className="flex gap-2 border-b border-white/10 pb-2 text-xs">
          <button
            type="button"
            onClick={() => setTab("create")}
            className={`px-3 py-1.5 rounded-lg font-semibold ${
              tab === "create" ? "bg-indigo-500/20 text-indigo-200" : "text-muted-foreground"
            }`}
          >
            Create Link
          </button>
          <button
            type="button"
            onClick={() => setTab("active")}
            className={`px-3 py-1.5 rounded-lg font-semibold ${
              tab === "active" ? "bg-indigo-500/20 text-indigo-200" : "text-muted-foreground"
            }`}
          >
            Active Links ({shares.length})
          </button>
        </div>

        {tab === "create" ? (
          createdUrl ? (
            <div className="space-y-4 py-2">
              <div className="flex items-center gap-2 text-emerald-300 text-xs font-semibold">
                <CheckCircle2 className="w-4 h-4" />
                One-time Share Link Generated
              </div>
              <div className="flex items-center justify-between gap-2 rounded-lg border border-white/15 bg-black/40 px-3 py-2.5 text-xs font-mono">
                <span className="truncate text-indigo-200">{createdUrl}</span>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    navigator.clipboard.writeText(createdUrl);
                    toast.success("Copied to clipboard.");
                  }}
                >
                  <Copy className="w-3.5 h-3.5" />
                </Button>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Save this link now — for security, NexusProbe stores only a SHA-256 hash and cannot display this token again.
              </p>
              <Button size="sm" variant="outline" onClick={() => setCreatedUrl(null)}>
                Create Another
              </Button>
            </div>
          ) : (
            <form onSubmit={handleCreate} className="space-y-3">
              <div className="space-y-1">
                <label className="text-xs text-muted-foreground">Title (optional)</label>
                <Input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Executive Summary for Client Review"
                  className="h-9 text-xs"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs text-muted-foreground">Server-Side Redaction Mode</label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: "none", label: "None", desc: "Full data" },
                    { id: "partial", label: "Partial", desc: "Masks PII" },
                    { id: "strict", label: "Strict", desc: "Aggregates only" },
                  ].map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setRedactionMode(m.id as RedactionMode)}
                      className={`p-2 rounded-lg border text-left text-xs ${
                        redactionMode === m.id
                          ? "bg-indigo-500/20 border-indigo-500/40 text-indigo-200"
                          : "border-white/10 text-muted-foreground"
                      }`}
                    >
                      <div className="font-semibold">{m.label}</div>
                      <div className="text-[10px] opacity-80">{m.desc}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs text-muted-foreground">Expires In</label>
                  <select
                    value={expiresHours}
                    onChange={(e) => setExpiresHours(Number(e.target.value))}
                    className="w-full h-9 rounded-lg border border-white/10 bg-slate-900 px-2.5 text-xs"
                  >
                    <option value={24}>24 Hours</option>
                    <option value={72}>72 Hours (3 Days)</option>
                    <option value={168}>7 Days</option>
                    <option value={720}>30 Days</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-xs text-muted-foreground">Max Views (optional)</label>
                  <Input
                    type="number"
                    min={1}
                    max={1000}
                    value={maxViews}
                    onChange={(e) => setMaxViews(e.target.value)}
                    placeholder="Unlimited"
                    className="h-9 text-xs"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label className="text-xs text-muted-foreground">Passphrase Protection (optional)</label>
                <Input
                  type="password"
                  value={passphrase}
                  onChange={(e) => setPassphrase(e.target.value)}
                  placeholder="Min 3 characters"
                  className="h-9 text-xs"
                />
              </div>

              <div className="flex justify-end pt-2">
                <Button type="submit" size="sm" disabled={loading} className="bg-indigo-600 hover:bg-indigo-500 text-white">
                  {loading ? "Creating..." : "Generate Share Link"}
                </Button>
              </div>
            </form>
          )
        ) : (
          <div className="max-h-72 overflow-y-auto space-y-2">
            {shares.length === 0 ? (
              <p className="text-xs text-muted-foreground text-center py-6">No share links created yet.</p>
            ) : (
              shares.map((s) => (
                <div
                  key={s.id}
                  className="p-3 rounded-lg border border-white/10 bg-white/[0.02] flex items-center justify-between gap-2 text-xs"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-slate-100 truncate">
                        {s.title || `${s.resource_type} #${s.resource_id.slice(0, 8)}`}
                      </span>
                      <Badge variant="outline" className="text-[10px] uppercase border-white/15">
                        {s.redaction_mode}
                      </Badge>
                      {s.has_passphrase && <Lock className="w-3 h-3 text-amber-400" />}
                    </div>
                    <p className="text-[10px] text-muted-foreground font-mono">
                      Views: {s.view_count}
                      {s.max_views ? `/${s.max_views}` : ""} ·{" "}
                      {s.is_active ? `Expires ${new Date(s.expires_at).toLocaleDateString()}` : "Inactive"}
                    </p>
                  </div>
                  {s.is_active && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleRevoke(s.id)}
                      className="text-muted-foreground hover:text-red-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  )}
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
