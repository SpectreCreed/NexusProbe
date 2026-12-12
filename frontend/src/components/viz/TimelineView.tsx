"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { TimelineEvent, TimelineStats } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Clock,
  ExternalLink,
  Search,
  ArrowUpDown,
  ShieldAlert,
  Globe,
  Code2,
  Archive,
  GraduationCap,
  Building2,
  FileText,
  Users,
} from "lucide-react";

const CATEGORY_META: Record<string, { label: string; icon: typeof Clock; color: string }> = {
  domain: { label: "Domain", icon: Globe, color: "text-cyan-400 border-cyan-500/30 bg-cyan-500/10" },
  breach: { label: "Breach", icon: ShieldAlert, color: "text-red-400 border-red-500/30 bg-red-500/10" },
  code: { label: "Code", icon: Code2, color: "text-emerald-400 border-emerald-500/30 bg-emerald-500/10" },
  archive: { label: "Archive", icon: Archive, color: "text-amber-400 border-amber-500/30 bg-amber-500/10" },
  academic: { label: "Academic", icon: GraduationCap, color: "text-teal-400 border-teal-500/30 bg-teal-500/10" },
  corporate: { label: "Corporate", icon: Building2, color: "text-slate-300 border-slate-500/30 bg-slate-500/10" },
  filing: { label: "SEC Filing", icon: FileText, color: "text-purple-400 border-purple-500/30 bg-purple-500/10" },
  social: { label: "Social", icon: Users, color: "text-indigo-400 border-indigo-500/30 bg-indigo-500/10" },
  other: { label: "Other", icon: Clock, color: "text-slate-300 border-white/10 bg-white/5" },
};

const SEV_STYLE: Record<string, string> = {
  critical: "bg-red-500/20 text-red-300 border-red-500/40",
  high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  medium: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  low: "bg-sky-500/20 text-sky-300 border-sky-500/40",
  info: "bg-white/5 text-slate-300 border-white/10",
};

export default function TimelineView({
  searchId,
  caseId,
}: {
  searchId?: string;
  caseId?: string;
}) {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [stats, setStats] = useState<TimelineStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [sortAsc, setSortAsc] = useState(false);

  useEffect(() => {
    const endpoint = caseId
      ? `/api/v1/cases/${caseId}/timeline`
      : searchId
      ? `/api/v1/search/${searchId}/timeline`
      : null;
    if (!endpoint) return;

    let active = true;
    setLoading(true);
    (async () => {
      try {
        const res = await apiFetch(endpoint);
        if (!res.ok) return;
        const json = await res.json();
        if (active) {
          setEvents(json.events || []);
          setStats(json.stats || null);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [searchId, caseId]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = events.filter((ev) => {
      if (category !== "all" && ev.category !== category) return false;
      if (
        q &&
        !ev.title.toLowerCase().includes(q) &&
        !ev.description.toLowerCase().includes(q) &&
        !(ev.entity_label || "").toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
    return sortAsc ? [...list].reverse() : list;
  }, [events, category, query, sortAsc]);

  if (loading) {
    return (
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="py-12 text-center text-sm text-muted-foreground">
          Building chronological timeline...
        </CardContent>
      </Card>
    );
  }

  if (events.length === 0) {
    return (
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="py-12 text-center text-sm text-muted-foreground">
          No dated OSINT events (WHOIS, breaches, GitHub, Wayback, filings) found yet.
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-white/10 bg-white/[0.02] p-3 space-y-3">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search timeline events..."
              className="pl-8 h-9 text-xs bg-slate-950/60 border-white/10"
            />
          </div>
          <button
            type="button"
            onClick={() => setSortAsc((v) => !v)}
            className="inline-flex items-center justify-center gap-1.5 px-3 h-9 rounded-lg border border-white/10 bg-white/[0.03] hover:bg-white/[0.07] text-xs font-medium"
          >
            <ArrowUpDown className="w-3.5 h-3.5" />
            {sortAsc ? "Oldest First" : "Newest First"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setCategory("all")}
            className={`px-3 py-1 rounded-full text-xs font-medium border ${
              category === "all"
                ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
            }`}
          >
            All ({stats?.total ?? events.length})
          </button>
          {Object.entries(stats?.by_category || {}).map(([cat, cnt]) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              className={`px-3 py-1 rounded-full text-xs font-medium border ${
                category === cat
                  ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                  : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
              }`}
            >
              {CATEGORY_META[cat]?.label || cat} ({cnt})
            </button>
          ))}
        </div>
      </div>

      <div className="relative pl-6 border-l border-white/15 space-y-4">
        {filtered.map((ev) => {
          const meta = CATEGORY_META[ev.category] || CATEGORY_META.other;
          const Icon = meta.icon;
          return (
            <div key={ev.id} className="relative">
              <div className="absolute -left-[31px] top-3 w-3 h-3 rounded-full bg-indigo-500 border-2 border-slate-950" />
              <Card className="border-white/10 bg-white/[0.02] hover:border-white/20 transition-colors">
                <CardContent className="p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-indigo-300">
                        {ev.date_precision === "year" || ev.date_precision === "month"
                          ? `~${ev.date_display}`
                          : ev.date_display}
                      </span>
                      <Badge className={`border text-[10px] ${meta.color}`}>
                        <Icon className="w-3 h-3 mr-1" />
                        {meta.label}
                      </Badge>
                      {ev.severity !== "info" && (
                        <Badge className={`border text-[10px] uppercase ${SEV_STYLE[ev.severity] || ""}`}>
                          {ev.severity}
                        </Badge>
                      )}
                      <span className="text-[10px] font-mono text-muted-foreground">
                        via {ev.source_module}
                      </span>
                    </div>
                    <h4 className="text-sm font-semibold text-slate-100">{ev.title}</h4>
                    {ev.description && (
                      <p className="text-xs text-muted-foreground">{ev.description}</p>
                    )}
                  </div>
                  {ev.source_url && (
                    <a
                      href={ev.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs text-indigo-300 hover:underline shrink-0"
                    >
                      Source <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </CardContent>
              </Card>
            </div>
          );
        })}
      </div>
    </div>
  );
}
