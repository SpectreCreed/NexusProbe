"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { ShareLinkMetadata } from "@/types/phaseC";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Lock, ShieldAlert, Eye, Clock, ShieldOff } from "lucide-react";

export default function SharedReportViewer({ token }: { token: string }) {
  const [status, setStatus] = useState<"loading" | "passphrase" | "gone" | "not_found" | "ready">("loading");
  const [passphrase, setPassphrase] = useState("");
  const [passError, setPassError] = useState("");
  const [shareMeta, setShareMeta] = useState<ShareLinkMetadata | null>(null);
  const [resourceType, setResourceType] = useState<"search" | "case">("search");
  const [payload, setPayload] = useState<any>(null);

  const fetchShare = async (pass?: string) => {
    try {
      const res = await apiFetch(`/api/v1/public/shares/${encodeURIComponent(token)}`, {
        method: "POST",
        body: JSON.stringify({ passphrase: pass || undefined }),
      });
      if (res.status === 401) {
        setStatus("passphrase");
        if (pass) setPassError("Invalid passphrase.");
        return;
      }
      if (res.status === 410) {
        setStatus("gone");
        return;
      }
      if (res.status === 404) {
        setStatus("not_found");
        return;
      }
      if (!res.ok) {
        setStatus("not_found");
        return;
      }
      const json = await res.json();
      setShareMeta(json.share);
      setResourceType(json.resource_type);
      setPayload(json.payload);
      setStatus("ready");
    } catch {
      setStatus("not_found");
    }
  };

  useEffect(() => {
    fetchShare();
  }, [token]);

  if (status === "loading") {
    return (
      <div className="max-w-3xl mx-auto p-8 text-center text-sm text-muted-foreground">
        Loading shared report...
      </div>
    );
  }

  if (status === "passphrase") {
    return (
      <div className="max-w-md mx-auto p-8">
        <Card className="border-white/10 bg-white/[0.02]">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Lock className="w-4 h-4 text-amber-400" />
              Passphrase Protected Report
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setPassError("");
                fetchShare(passphrase);
              }}
              className="space-y-3"
            >
              <Input
                type="password"
                value={passphrase}
                onChange={(e) => setPassphrase(e.target.value)}
                placeholder="Enter passphrase..."
                required
              />
              {passError && <p className="text-xs text-red-400">{passError}</p>}
              <Button type="submit" className="w-full bg-indigo-600 hover:bg-indigo-500 text-white">
                Unlock Report
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    );
  }

  if (status === "gone") {
    return (
      <div className="max-w-md mx-auto p-8 text-center space-y-3">
        <ShieldOff className="w-10 h-10 text-amber-400 mx-auto" />
        <h1 className="text-lg font-bold">Link Expired or Revoked</h1>
        <p className="text-xs text-muted-foreground">
          This shared report link has expired, been revoked by its owner, or reached its maximum view limit.
        </p>
      </div>
    );
  }

  if (status === "not_found" || !payload) {
    return (
      <div className="max-w-md mx-auto p-8 text-center space-y-3">
        <ShieldAlert className="w-10 h-10 text-red-400 mx-auto" />
        <h1 className="text-lg font-bold">Shared Report Not Found</h1>
      </div>
    );
  }

  const results = payload.results || payload;
  return (
    <div className="max-w-5xl mx-auto p-4 md:p-8 space-y-6">
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge className="bg-indigo-500/15 text-indigo-300 border-indigo-500/30 border text-[10px]">
                <Eye className="w-3 h-3 mr-1" /> Read-Only Share
              </Badge>
              <Badge variant="outline" className="text-[10px] uppercase border-white/15">
                Redaction: {shareMeta?.redaction_mode}
              </Badge>
            </div>
            <h1 className="text-xl font-bold font-mono text-slate-100">
              {shareMeta?.title ||
                (resourceType === "case"
                  ? payload.case?.title
                  : results.target || payload.email || "Shared Report")}
            </h1>
          </div>
          {shareMeta?.expires_at && (
            <div className="text-xs text-muted-foreground flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" />
              Expires {new Date(shareMeta.expires_at).toLocaleString()}
            </div>
          )}
        </CardContent>
      </Card>

      {resourceType === "search" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Card className="border-white/10 bg-white/[0.02]">
            <CardHeader>
              <CardTitle className="text-sm">Risk & Summary</CardTitle>
            </CardHeader>
            <CardContent className="text-xs space-y-2">
              <p>
                Risk Score: <strong>{results.risk?.score ?? 0}/100</strong> ({results.risk?.label ?? "Unknown"})
              </p>
              <p>Breaches: {results.breaches?.length ?? 0}</p>
              <p>Social Profiles: {results.social_profiles?.length ?? 0}</p>
            </CardContent>
          </Card>

          <Card className="border-white/10 bg-white/[0.02]">
            <CardHeader>
              <CardTitle className="text-sm">Breaches</CardTitle>
            </CardHeader>
            <CardContent className="text-xs space-y-1.5">
              {(results.breaches || []).length === 0 ? (
                <p className="text-muted-foreground">None reported.</p>
              ) : (
                (results.breaches || []).slice(0, 15).map((b: any, i: number) => (
                  <div key={i} className="flex justify-between gap-2 border-b border-white/5 pb-1">
                    <span className="font-semibold">{b.name}</span>
                    <span className="text-muted-foreground font-mono">{b.breach_date || "N/A"}</span>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      ) : (
        <Card className="border-white/10 bg-white/[0.02]">
          <CardHeader>
            <CardTitle className="text-sm">Case Summary</CardTitle>
          </CardHeader>
          <CardContent className="text-xs space-y-2">
            <p className="text-muted-foreground">{payload.case?.description || "No description."}</p>
            <p>Linked Searches: {payload.searches?.length ?? 0}</p>
            <p>Analyst Notes: {payload.notes?.length ?? 0}</p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
