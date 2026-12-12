"use client";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  GitCompare,
  PlusCircle,
  MinusCircle,
  TrendingUp,
  TrendingDown,
  Minus,
} from "lucide-react";

export interface ScanDiffData {
  base_search_id: string;
  compare_search_id: string;
  target: string;
  risk_score_before: number;
  risk_score_after: number;
  risk_delta: number;
  added_profiles: any[];
  removed_profiles: any[];
  added_breaches: any[];
  removed_breaches: any[];
  added_pivots: any[];
  added_accounts: any[];
  added_public_records: any[];
}

function DiffSection({
  title,
  added,
  removed = [],
  renderItem,
}: {
  title: string;
  added: any[];
  removed?: any[];
  renderItem: (item: any) => string;
}) {
  if (added.length === 0 && removed.length === 0) return null;
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        {title}
      </h4>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 p-3 space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
            <PlusCircle className="w-3.5 h-3.5" />
            Added ({added.length})
          </div>
          {added.length === 0 ? (
            <p className="text-xs text-muted-foreground">None</p>
          ) : (
            <ul className="space-y-1">
              {added.map((it, idx) => (
                <li key={idx} className="text-xs text-emerald-100 font-mono truncate">
                  + {renderItem(it)}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-red-500/20 bg-red-500/5 p-3 space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-red-300">
            <MinusCircle className="w-3.5 h-3.5" />
            Removed ({removed.length})
          </div>
          {removed.length === 0 ? (
            <p className="text-xs text-muted-foreground">None</p>
          ) : (
            <ul className="space-y-1">
              {removed.map((it, idx) => (
                <li key={idx} className="text-xs text-red-100 font-mono truncate">
                  - {renderItem(it)}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ScanDiffViewer({ diff }: { diff: ScanDiffData }) {
  const delta = diff.risk_delta || 0;
  const totalChanges =
    diff.added_profiles.length +
    diff.removed_profiles.length +
    diff.added_breaches.length +
    diff.removed_breaches.length +
    diff.added_pivots.length +
    diff.added_accounts.length +
    diff.added_public_records.length;

  return (
    <Card className="border-white/10 bg-white/[0.02]">
      <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-white/10 pb-4">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2 text-base">
            <GitCompare className="w-4 h-4 text-indigo-400" />
            Scan Comparison: <span className="font-mono text-indigo-300">{diff.target}</span>
          </CardTitle>
          <p className="text-xs text-muted-foreground font-mono">
            Base: {diff.base_search_id.slice(0, 8)} → Compare: {diff.compare_search_id.slice(0, 8)}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Badge variant="outline" className="border-white/15 font-mono text-xs">
            Risk: {diff.risk_score_before} → {diff.risk_score_after}
          </Badge>
          <Badge
            className={`border text-xs font-semibold ${
              delta > 0
                ? "bg-red-500/15 text-red-300 border-red-500/30"
                : delta < 0
                ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                : "bg-white/5 text-muted-foreground border-white/10"
            }`}
          >
            {delta > 0 ? (
              <TrendingUp className="w-3 h-3 mr-1" />
            ) : delta < 0 ? (
              <TrendingDown className="w-3 h-3 mr-1" />
            ) : (
              <Minus className="w-3 h-3 mr-1" />
            )}
            {delta > 0 ? `+${delta}` : delta} Risk Delta
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="pt-5 space-y-5">
        {totalChanges === 0 ? (
          <p className="text-sm text-muted-foreground text-center py-6">
            No differences detected between these two scans.
          </p>
        ) : (
          <>
            <DiffSection
              title="Data Breaches"
              added={diff.added_breaches}
              removed={diff.removed_breaches}
              renderItem={(b) => `${b.name || "Unknown"}${b.breach_date ? ` (${b.breach_date})` : ""}`}
            />
            <DiffSection
              title="Social Profiles"
              added={diff.added_profiles}
              removed={diff.removed_profiles}
              renderItem={(p) => `${p.platform}: ${p.username || p.url}`}
            />
            <DiffSection
              title="Registered Accounts"
              added={diff.added_accounts}
              renderItem={(a) => a.service || "Account"}
            />
            <DiffSection
              title="Discovered Pivots"
              added={diff.added_pivots}
              renderItem={(p) => `[${p.pivot_type}] ${p.value}`}
            />
            <DiffSection
              title="Public Records"
              added={diff.added_public_records}
              renderItem={(r) => `[${r.type}] ${r.label}`}
            />
          </>
        )}
      </CardContent>
    </Card>
  );
}
