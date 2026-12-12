"use client";

import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  ConfidenceFilter,
  ResultCategory,
  useWorkspaceStore,
} from "@/store/useWorkspaceStore";
import { Search, X } from "lucide-react";

const CATEGORIES: { id: ResultCategory; label: string }[] = [
  { id: "all", label: "All Sections" },
  { id: "breaches", label: "Breaches" },
  { id: "accounts", label: "Accounts" },
  { id: "profiles", label: "Social & Dev" },
  { id: "domain", label: "Domain & DNS" },
  { id: "professional", label: "Professional" },
  { id: "public", label: "Public Records" },
];

const CONFIDENCES: { id: ConfidenceFilter; label: string }[] = [
  { id: "all", label: "Any Confidence" },
  { id: "high", label: "High" },
  { id: "medium", label: "Medium" },
  { id: "low", label: "Low" },
];

export default function ResultFilterBar() {
  const {
    resultQuery,
    setResultQuery,
    resultCategory,
    setResultCategory,
    confidenceFilter,
    setConfidenceFilter,
    resetFilters,
  } = useWorkspaceStore();

  const hasFilters =
    resultQuery.trim() !== "" ||
    resultCategory !== "all" ||
    confidenceFilter !== "all";

  return (
    <div className="rounded-xl border border-white/10 bg-white/[0.02] p-3 space-y-3 print:hidden">
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
        <div className="relative flex-1">
          <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            value={resultQuery}
            onChange={(e) => setResultQuery(e.target.value)}
            placeholder="Filter findings by platform, breach name, domain, or handle..."
            className="pl-8 h-9 text-xs bg-slate-950/60 border-white/10"
          />
        </div>

        <div className="flex items-center gap-1.5">
          {CONFIDENCES.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setConfidenceFilter(c.id)}
              className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border transition-colors ${
                confidenceFilter === c.id
                  ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                  : "text-muted-foreground border-white/10 hover:bg-white/[0.04]"
              }`}
            >
              {c.label}
            </button>
          ))}
          {hasFilters && (
            <Button
              variant="ghost"
              size="sm"
              onClick={resetFilters}
              className="h-8 px-2 text-xs text-muted-foreground hover:text-foreground"
            >
              <X className="w-3.5 h-3.5 mr-1" />
              Reset
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {CATEGORIES.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => setResultCategory(cat.id)}
            className={`px-3 py-1 rounded-full text-xs font-medium border transition-colors ${
              resultCategory === cat.id
                ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                : "text-muted-foreground border-white/10 hover:text-foreground hover:bg-white/[0.04]"
            }`}
          >
            {cat.label}
          </button>
        ))}
      </div>
    </div>
  );
}
