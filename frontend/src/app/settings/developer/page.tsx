"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import SettingsNav from "@/components/SettingsNav";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Key, Plus, Copy, Trash2, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";

const AVAILABLE_SCOPES = [
  "scans:read",
  "scans:write",
  "watchlists:read",
  "watchlists:write",
  "alerts:read",
  "alerts:write",
];

export default function DeveloperSettingsPage() {
  const [keys, setKeys] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["scans:read", "scans:write", "watchlists:read"]);
  const [expiresDays, setExpiresDays] = useState<string>("90");
  const [mintedKey, setMintedKey] = useState<string | null>(null);

  const load = async () => {
    try {
      const res = await apiFetch("/api/v1/developer/api-keys");
      if (!res.ok) return;
      setKeys((await res.json()).api_keys || []);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    load();
  }, []);

  const toggleScope = (s: string) => {
    setScopes((prev) =>
      prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]
    );
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setMintedKey(null);
    try {
      const res = await apiFetch("/api/v1/developer/api-keys", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          scopes,
          expires_in_days: expiresDays ? Number(expiresDays) : undefined,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to create API key");
      setMintedKey(json.api_key);
      setName("");
      toast.success("API key created.");
      load();
    } catch (err: any) {
      toast.error(err.message || "Could not create API key.");
    }
  };

  const handleRevoke = async (id: string) => {
    try {
      const res = await apiFetch(`/api/v1/developer/api-keys/${id}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed");
      toast.success("API key revoked.");
      load();
    } catch {
      toast.error("Could not revoke API key.");
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-8 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <Key className="w-6 h-6 text-indigo-400" />
          Developer API Keys
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          Mint scoped personal API keys for programmatic access to /api/v1/* via X-API-Key.
        </p>
      </div>

      <SettingsNav />

      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-5 space-y-4">
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Key name (e.g. CI Pipeline)"
                className="sm:col-span-2"
                required
              />
              <select
                value={expiresDays}
                onChange={(e) => setExpiresDays(e.target.value)}
                className="h-9 rounded-lg border border-white/10 bg-slate-900 px-3 text-xs"
              >
                <option value="30">Expires in 30 days</option>
                <option value="90">Expires in 90 days</option>
                <option value="365">Expires in 1 year</option>
                <option value="">Never expires</option>
              </select>
            </div>

            <div className="flex flex-wrap gap-2">
              {AVAILABLE_SCOPES.map((s) => (
                <label
                  key={s}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-white/10 bg-white/[0.02] text-xs cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={scopes.includes(s)}
                    onChange={() => toggleScope(s)}
                    className="accent-indigo-500"
                  />
                  <span className="font-mono">{s}</span>
                </label>
              ))}
            </div>

            <Button type="submit" disabled={scopes.length === 0} className="bg-indigo-600 hover:bg-indigo-500 text-white">
              <Plus className="w-4 h-4 mr-1.5" /> Mint API Key
            </Button>
          </form>

          {mintedKey && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 space-y-2 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-300">
                <CheckCircle2 className="w-4 h-4" />
                Copy Your New API Key Now (Shown Once Only)
              </div>
              <div className="flex items-center justify-between gap-2 font-mono bg-black/40 px-3 py-2 rounded">
                <span className="truncate">{mintedKey}</span>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(mintedKey);
                    toast.success("API key copied.");
                  }}
                >
                  <Copy className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="space-y-2.5">
        {keys.map((k) => (
          <Card key={k.id} className="border-white/10 bg-white/[0.02]">
            <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold text-slate-100">{k.name}</span>
                  <span className="font-mono text-xs text-indigo-300">{k.key_prefix}...</span>
                  <Badge
                    className={`border text-[10px] ${
                      k.revoked_at
                        ? "bg-red-500/15 text-red-300 border-red-500/30"
                        : "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                    }`}
                  >
                    {k.revoked_at ? "Revoked" : "Active"}
                  </Badge>
                </div>
                <div className="flex flex-wrap gap-1">
                  {(k.scopes || []).map((sc: string) => (
                    <Badge key={sc} variant="outline" className="text-[10px] font-mono border-white/10">
                      {sc}
                    </Badge>
                  ))}
                </div>
              </div>
              {!k.revoked_at && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => handleRevoke(k.id)}
                  className="text-muted-foreground hover:text-red-400"
                >
                  <Trash2 className="w-3.5 h-3.5 mr-1" /> Revoke
                </Button>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-4 space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Quick Start (cURL)
          </h3>
          <pre className="text-[11px] font-mono bg-black/40 p-3 rounded-lg border border-white/10 overflow-x-auto text-slate-300">
{`curl -H "X-API-Key: nxp_live_YOUR_KEY" http://localhost:8000/api/v1/watchlists`}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
