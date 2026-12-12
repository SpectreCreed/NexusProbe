"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ShieldCheck, ArrowRight, Search } from "lucide-react";
import { toast } from "sonner";

export default function ProtectHubPage() {
  const [email, setEmail] = useState("");
  const [recent, setRecent] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const router = useRouter();

  useEffect(() => {
    (async () => {
      try {
        const res = await apiFetch("/api/v1/history?limit=15");
        if (!res.ok) return;
        const json = await res.json();
        setRecent((json.searches || []).filter((s: any) => s.status === "completed"));
      } catch {
        // ignore
      }
    })();
  }, []);

  const handleSelfAuditScan = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = email.trim();
    if (!q) return;
    setLoading(true);
    try {
      const res = await apiFetch("/api/v1/search", {
        method: "POST",
        body: JSON.stringify({ query: q }),
      });
      const json = await res.json();
      if (!res.ok || !json.search_id) throw new Error(json.error || "Scan failed");
      router.push(`/dashboard/${json.search_id}`);
    } catch (err: any) {
      toast.error(err.message || "Could not start self-audit scan.");
      setLoading(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto p-4 md:p-8 space-y-6">
      <div className="space-y-2">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs font-semibold">
          <ShieldCheck className="w-3.5 h-3.5" />
          Self-Audit Mode
        </div>
        <h1 className="text-2xl font-bold tracking-tight">Protect My Footprint</h1>
        <p className="text-sm text-muted-foreground">
          Run a self-audit or pick a completed scan to generate a prioritized remediation checklist and track your Exposure Reduction Score.
        </p>
      </div>

      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-5">
          <form onSubmit={handleSelfAuditScan} className="flex flex-col sm:flex-row gap-3">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
              <Input
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Enter your email, domain, or username to audit..."
                className="pl-9"
              />
            </div>
            <Button type="submit" disabled={loading} className="bg-indigo-600 hover:bg-indigo-500 text-white">
              {loading ? "Starting Scan..." : "Scan & Audit"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {recent.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Or Open Remediation Plan for a Completed Scan
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {recent.map((s) => (
              <Link
                key={s.id}
                href={`/protect/${s.id}`}
                className="p-4 rounded-xl border border-white/10 bg-white/[0.02] hover:border-indigo-500/40 flex items-center justify-between gap-2 transition-colors"
              >
                <div className="min-w-0">
                  <p className="text-sm font-mono font-semibold text-slate-100 truncate">
                    {s.email || s.target}
                  </p>
                  <p className="text-[11px] text-muted-foreground font-mono">
                    #{s.id.slice(0, 8)}
                  </p>
                </div>
                <ArrowRight className="w-4 h-4 text-indigo-400 shrink-0" />
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
