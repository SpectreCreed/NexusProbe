"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import SettingsNav from "@/components/SettingsNav";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Bell, Plus, Trash2, Send, Copy, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";

export default function AlertsSettingsPage() {
  const [channels, setChannels] = useState<any[]>([]);
  const [deliveries, setDeliveries] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [channelType, setChannelType] = useState<"webhook" | "slack" | "discord" | "email">("webhook");
  const [endpointVal, setEndpointVal] = useState("");
  const [newSigningSecret, setNewSigningSecret] = useState<string | null>(null);

  const load = async () => {
    try {
      const [cRes, dRes] = await Promise.all([
        apiFetch("/api/v1/alerts/channels"),
        apiFetch("/api/v1/alerts/deliveries?limit=30"),
      ]);
      if (cRes.ok) setChannels((await cRes.json()).channels || []);
      if (dRes.ok) setDeliveries((await dRes.json()).deliveries || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setNewSigningSecret(null);
    const config =
      channelType === "email"
        ? { to_email: endpointVal.trim() }
        : channelType === "webhook"
        ? { url: endpointVal.trim() }
        : { webhook_url: endpointVal.trim() };

    try {
      const res = await apiFetch("/api/v1/alerts/channels", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          channel_type: channelType,
          config,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to add channel");
      if (json.signing_secret) setNewSigningSecret(json.signing_secret);
      toast.success("Alert channel created.");
      setName("");
      setEndpointVal("");
      load();
    } catch (err: any) {
      toast.error(err.message || "Could not create channel.");
    }
  };

  const handleTest = async (id: string) => {
    try {
      const res = await apiFetch(`/api/v1/alerts/channels/${id}/test`, { method: "POST" });
      const json = await res.json();
      if (json.delivery?.status === "sent") {
        toast.success("Test ping delivered!");
      } else {
        toast.error(json.delivery?.error_message || "Test ping failed.");
      }
      load();
    } catch {
      toast.error("Test ping failed.");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      const res = await apiFetch(`/api/v1/alerts/channels/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      toast.success("Channel deleted.");
      load();
    } catch {
      toast.error("Could not delete channel.");
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <Bell className="w-6 h-6 text-indigo-400" />
          Alert Channels & Delivery Logs
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Configure SSRF-protected webhooks, Slack, Discord, or SMTP email targets for watchlist diffs.
        </p>
      </div>

      <SettingsNav />

      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-5 space-y-4">
          <h2 className="text-sm font-bold">Add Alert Channel</h2>
          <form onSubmit={handleCreate} className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Channel name (e.g. SOC Slack)"
              required
            />
            <select
              value={channelType}
              onChange={(e) => setChannelType(e.target.value as any)}
              className="h-9 rounded-lg border border-white/10 bg-slate-900 px-3 text-xs"
            >
              <option value="webhook">Webhook (HTTPS + HMAC)</option>
              <option value="slack">Slack Incoming Webhook</option>
              <option value="discord">Discord Webhook</option>
              <option value="email">Email (SMTP)</option>
            </select>
            <Input
              value={endpointVal}
              onChange={(e) => setEndpointVal(e.target.value)}
              placeholder={channelType === "email" ? "soc@company.com" : "https://..."}
              required
            />
            <Button type="submit" className="bg-indigo-600 hover:bg-indigo-500 text-white">
              <Plus className="w-4 h-4 mr-1.5" /> Add Channel
            </Button>
          </form>

          {newSigningSecret && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-300">
                <CheckCircle2 className="w-4 h-4" />
                One-Time Webhook HMAC Signing Secret (X-NexusProbe-Signature)
              </div>
              <div className="flex items-center justify-between gap-2 font-mono bg-black/40 px-3 py-2 rounded">
                <span className="truncate">{newSigningSecret}</span>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(newSigningSecret);
                    toast.success("Secret copied.");
                  }}
                >
                  <Copy className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Channels List */}
      <div className="space-y-2.5">
        {channels.map((ch) => (
          <Card key={ch.id} className="border-white/10 bg-white/[0.02]">
            <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-bold text-slate-100">{ch.name}</span>
                  <Badge variant="outline" className="text-[10px] uppercase border-white/15">
                    {ch.channel_type}
                  </Badge>
                  {ch.last_test_status && (
                    <Badge
                      className={`border text-[10px] ${
                        ch.last_test_status === "sent"
                          ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                          : "bg-red-500/15 text-red-300 border-red-500/30"
                      }`}
                    >
                      Last test: {ch.last_test_status}
                    </Badge>
                  )}
                </div>
                <p className="text-xs font-mono text-muted-foreground">{ch.config_hint}</p>
              </div>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={() => handleTest(ch.id)}>
                  <Send className="w-3.5 h-3.5 mr-1.5" /> Test Ping
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => handleDelete(ch.id)}
                  className="text-muted-foreground hover:text-red-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Delivery Logs */}
      <div className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          Recent Alert Deliveries ({deliveries.length})
        </h2>
        {deliveries.length === 0 ? (
          <p className="text-xs text-muted-foreground">No deliveries logged yet.</p>
        ) : (
          <div className="space-y-2">
            {deliveries.map((d) => (
              <div
                key={d.id}
                className="p-3 rounded-lg border border-white/10 bg-white/[0.02] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
              >
                <div className="flex items-center gap-2">
                  <Badge
                    className={`border text-[10px] uppercase ${
                      d.status === "sent"
                        ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                        : "bg-red-500/15 text-red-300 border-red-500/30"
                    }`}
                  >
                    {d.status}
                  </Badge>
                  <span className="font-mono text-slate-200">{d.event_type}</span>
                  {d.http_status && <span className="font-mono text-muted-foreground">HTTP {d.http_status}</span>}
                </div>
                <span className="text-[11px] text-muted-foreground truncate max-w-md">
                  {d.error_message || new Date(d.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
