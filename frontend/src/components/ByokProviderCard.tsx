"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { CheckCircle2, AlertTriangle, Trash2, Key, RefreshCw } from "lucide-react";
import { toast } from "sonner";

export interface ByokProviderItem {
  provider: string;
  configured: boolean;
  key_hint?: string | null;
  is_active: boolean;
  last_verified_at?: string | null;
  last_verify_status?: string | null;
  last_verify_message?: string | null;
}

export default function ByokProviderCard({
  item,
  label,
  category,
  onUpdated,
}: {
  item: ByokProviderItem;
  label: string;
  category: "OSINT" | "AI";
  onUpdated: () => void;
}) {
  const [apiKey, setApiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [verifying, setVerifying] = useState(false);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (apiKey.trim().length < 8) {
      toast.error("Key must be at least 8 characters.");
      return;
    }
    setSaving(true);
    try {
      const res = await apiFetch(`/api/v1/settings/byok/${item.provider}`, {
        method: "PUT",
        body: JSON.stringify({ api_key: apiKey.trim() }),
      });
      if (!res.ok) throw new Error("Save failed");
      setApiKey("");
      toast.success(`${label} key encrypted and saved.`);
      onUpdated();
    } catch {
      toast.error(`Could not save ${label} key.`);
    } finally {
      setSaving(false);
    }
  };

  const handleVerify = async () => {
    setVerifying(true);
    try {
      const res = await apiFetch(`/api/v1/settings/byok/${item.provider}/verify`, {
        method: "POST",
      });
      const json = await res.json();
      if (json.valid) {
        toast.success(`${label}: ${json.message}`);
      } else {
        toast.error(`${label}: ${json.message || "Verification failed"}`);
      }
      onUpdated();
    } catch {
      toast.error("Verification failed.");
    } finally {
      setVerifying(false);
    }
  };

  const handleDelete = async () => {
    try {
      const res = await apiFetch(`/api/v1/settings/byok/${item.provider}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Delete failed");
      toast.success(`${label} key removed.`);
      onUpdated();
    } catch {
      toast.error("Could not remove key.");
    }
  };

  return (
    <Card className="border-white/10 bg-white/[0.02]">
      <CardContent className="p-4 space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Key className="w-3.5 h-3.5 text-indigo-400" />
              <span className="text-sm font-bold text-slate-100">{label}</span>
              <Badge variant="outline" className="text-[10px] border-white/10">
                {category}
              </Badge>
            </div>
            <p className="text-[11px] font-mono text-muted-foreground mt-0.5">
              {item.configured ? `Stored: ${item.key_hint}` : "Using server default / unconfigured"}
            </p>
          </div>
          {item.last_verify_status === "valid" && (
            <Badge className="bg-emerald-500/15 text-emerald-300 border-emerald-500/30 border text-[10px]">
              <CheckCircle2 className="w-3 h-3 mr-1" /> Valid
            </Badge>
          )}
          {item.last_verify_status === "invalid" && (
            <Badge className="bg-red-500/15 text-red-300 border-red-500/30 border text-[10px]">
              <AlertTriangle className="w-3 h-3 mr-1" /> Invalid
            </Badge>
          )}
        </div>

        <form onSubmit={handleSave} className="flex gap-2">
          <Input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder={item.configured ? "Rotate key..." : "Paste API key..."}
            className="h-8 text-xs"
          />
          <Button type="submit" size="sm" disabled={saving} className="h-8 text-xs bg-indigo-600 hover:bg-indigo-500 text-white">
            {saving ? "..." : "Save"}
          </Button>
        </form>

        {item.configured && (
          <div className="flex items-center justify-between pt-1">
            <Button variant="outline" size="sm" onClick={handleVerify} disabled={verifying} className="h-7 text-[11px]">
              <RefreshCw className={`w-3 h-3 mr-1 ${verifying ? "animate-spin" : ""}`} />
              Verify Key
            </Button>
            <Button variant="ghost" size="sm" onClick={handleDelete} className="h-7 text-[11px] text-muted-foreground hover:text-red-400">
              <Trash2 className="w-3 h-3 mr-1" /> Remove
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
